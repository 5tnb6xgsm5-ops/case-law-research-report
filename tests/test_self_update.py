#!/usr/bin/env python3
"""公开渠道自动更新器（scripts/self_update.py）测试。"""
import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("self_update", ROOT / "scripts" / "self_update.py")
su = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(su)


def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _skill_md(version):
    return ("---\nname: case-law-research-report\ndescription: test skill\nlicense: MIT\n"
            "metadata:\n  version: \"%s\"\n  agent_created: \"true\"\n---\n\n# 标题\n" % version)


def build_package(root, version, channel="public", self_update_code=None, extras=None, readme=None):
    """构造一个通过 verify_tree 的最小公开包（含 VERSION / SKILL.md / 清单）。"""
    root = Path(root)
    files = {
        "VERSION": version + "\n",
        "SKILL.md": _skill_md(version),
        "README.md": readme if readme is not None else "readme %s\n" % version,
        "CHANGELOG.md": "changelog %s\n" % version,
        "LICENSE": "MIT\n",
        ".gitignore": "__pycache__/\n*.pyc\n.DS_Store\n*.bak\nout.docx\nscripts/publish_check.local.txt\nscripts/card_output_gate.py\nscripts/card_receipt_check.py\n",
        ".build-channel.json": json.dumps({"tool": "build_public.py", "channel": channel}) + "\n",
        "scripts/build_docx.py": "print('build')\n",
        "scripts/self_update.py": self_update_code or ("# dummy updater %s\n" % version),
    }
    if extras:
        files.update(extras)
    for rel, text in files.items():
        _write(root / rel, text)
    manifest = {"name": "case-law-research-report", "version": version, "algorithm": "sha256", "files": {}}
    for rel in sorted(files):
        raw = (root / rel).read_bytes()
        manifest["files"][rel] = {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
    _write(root / ".package-manifest.json", json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n")
    return root


def zip_package(pkg_root, top="case-law-research-report-main"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(Path(pkg_root).rglob("*")):
            if p.is_file():
                z.write(p, top + "/" + p.relative_to(pkg_root).as_posix())
    return buf.getvalue()


def fake_http(version_text, archive_bytes=None, calls=None, fail_version_urls=()):
    """模拟 GitHub 端点：api.github.com 返回 Contents API JSON，raw/jsDelivr 返回纯文本。"""
    text = version_text if isinstance(version_text, bytes) else version_text.encode("utf-8")

    def _get(url, max_bytes, allowed_hosts, timeout):
        if calls is not None:
            calls.append(url)
        if url in su.VERSION_URLS:
            if url in fail_version_urls:
                raise su.UpdateError("下载失败")
            if url == su.VERSION_API_URL:
                body = {"name": "VERSION", "encoding": "base64",
                        "content": base64.b64encode(text).decode("ascii")}
                return json.dumps(body).encode("utf-8")
            return text
        if url == su.ARCHIVE_URL:
            if archive_bytes is None:
                raise su.UpdateError("下载失败")
            return archive_bytes
        raise su.UpdateError("unexpected url")
    return _get


def run_main(argv, root):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = su.main(argv, root=root)
    return rc, out.getvalue(), err.getvalue()


class SemverAndVersionTest(unittest.TestCase):
    def test_semver_strict_and_numeric_order(self):
        self.assertEqual(su.parse_semver("1.6.0"), (1, 6, 0))
        self.assertEqual(su.parse_semver("1.10.0"), (1, 10, 0))
        self.assertGreater((1, 10, 0), (1, 9, 9))  # 按元组比较，不做字符串比较
        for bad in ["", "v1.6.0", "1.6", "1.6.0.1", "01.2.3", "1.2.3-beta", "1.a.0", None]:
            self.assertIsNone(su.parse_semver(bad), bad)

    def test_read_skill_version_metadata_and_toplevel(self):
        self.assertEqual(su.read_skill_version(_skill_md("1.6.1")), "1.6.1")
        top = "---\nname: 类案检索报告\nversion: 1.5.3\nagent_created: true\n---\n"
        self.assertEqual(su.read_skill_version(top), "1.5.3")
        self.assertIsNone(su.read_skill_version("no frontmatter"))

    def test_local_version_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0")
            _write(root / "VERSION", "1.6.1\n")
            with self.assertRaises(su.UpdateError):
                su.local_version(root)


class HttpPolicyTest(unittest.TestCase):
    def test_redirect_only_https_and_allowed_hosts(self):
        hosts = {"github.com", "codeload.github.com"}
        self.assertEqual(su.check_redirect(hosts, "https://codeload.github.com/x.zip"), "https://codeload.github.com/x.zip")
        for bad in ["http://codeload.github.com/x.zip", "https://evil.example/x.zip",
                    "https://github.com.evil.example/x.zip"]:
            with self.assertRaises(su.UpdateError, msg=bad):
                su.check_redirect(hosts, bad)

    def test_safe_redirect_handler_rejects_external_host(self):
        h = su._SafeRedirectHandler({"github.com"})
        with self.assertRaises(su.UpdateError):
            h.redirect_request(None, None, 302, "Found", {}, "https://evil.example/x.zip")
        with self.assertRaises(su.UpdateError):
            h.redirect_request(None, None, 302, "Found", {}, "http://github.com/x.zip")

    def test_http_get_rejects_untrusted_initial_url(self):
        with self.assertRaises(su.UpdateError):
            su.http_get("https://evil.example/x", 10, {"github.com"}, 1)
        with self.assertRaises(su.UpdateError):
            su.http_get("http://github.com/x", 10, {"github.com"}, 1)

    def test_http_get_size_cap_and_404_mocked(self):
        class Resp:
            def __init__(self, data):
                self.data = data
            def geturl(self):
                return su.VERSION_RAW_URL
            def read(self, n=-1):
                return self.data
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
        with mock.patch.object(su.urllib.request, "build_opener") as bo:
            bo.return_value.open.return_value = Resp(b"1.6.0")
            self.assertEqual(su.http_get(su.VERSION_RAW_URL, 64, su.ALLOWED_VERSION_HOSTS, 1), b"1.6.0")
            bo.return_value.open.return_value = Resp(b"x" * 65)
            with self.assertRaises(su.UpdateError):
                su.http_get(su.VERSION_RAW_URL, 64, su.ALLOWED_VERSION_HOSTS, 1)
            bo.return_value.open.side_effect = su.urllib.error.HTTPError(su.VERSION_RAW_URL, 404, "nf", {}, None)
            with self.assertRaises(su.UpdateError):
                su.http_get(su.VERSION_RAW_URL, 64, su.ALLOWED_VERSION_HOSTS, 1)


class CheckOnlyTest(unittest.TestCase):
    def test_non_public_install_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0", channel="skillhub")
            with mock.patch.object(su, "http_get", side_effect=AssertionError("no network")):
                rc, out, err = run_main(["--check-only"], root)
            self.assertEqual(rc, 1)
            root2 = Path(td) / "nomarker"
            _write(root2 / "VERSION", "1.6.0\n")
            self.assertEqual(run_main(["--check-only"], root2)[0], 1)

    def test_github_channel_marker_is_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0", channel="github")
            with mock.patch.object(su, "http_get", new=fake_http("1.6.0\n")):
                self.assertEqual(run_main(["--check-only"], root)[0], 0)

    def test_version_source_fallback_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0")
            calls = []
            with mock.patch.object(su, "http_get", new=fake_http(
                    "1.6.1\n", calls=calls, fail_version_urls=(su.VERSION_API_URL,))):
                rc, out, _ = run_main(["--check-only"], root)
            self.assertEqual(rc, 10)
            self.assertEqual(calls, [su.VERSION_API_URL, su.VERSION_RAW_URL])
            calls = []
            with mock.patch.object(su, "http_get", new=fake_http(
                    "1.6.1\n", calls=calls,
                    fail_version_urls=(su.VERSION_API_URL, su.VERSION_RAW_URL))):
                rc, out, _ = run_main(["--check-only"], root)
            self.assertEqual(rc, 10)
            self.assertEqual(calls, list(su.VERSION_URLS))
            calls = []
            with mock.patch.object(su, "http_get", new=fake_http(
                    "1.6.1\n", calls=calls, fail_version_urls=su.VERSION_URLS)):
                self.assertEqual(run_main(["--check-only"], root)[0], 1)
            self.assertEqual(calls, list(su.VERSION_URLS))

    def test_api_version_response_validation(self):
        self.assertEqual(su._decode_api_version(
            b'{"encoding":"base64","content":"MS42LjAK"}'), "1.6.0")
        for bad in (b"not json", b"[]", b'{"encoding":"utf-8","content":"1.6.0"}',
                    b'{"encoding":"base64","content":123}'):
            with self.assertRaises(su.UpdateError, msg=bad):
                su._decode_api_version(bad)

    def test_endpoints_use_domestic_reachable_official_hosts(self):
        self.assertEqual(su.VERSION_API_URL, "https://api.github.com/repos/5tnb6xgsm5-ops/case-law-research-report/contents/VERSION")
        self.assertTrue(su.ARCHIVE_URL.startswith("https://codeload.github.com/"))
        self.assertNotIn("github.com/", su.ARCHIVE_URL.replace("codeload.github.com/", ""))
        self.assertIn("cdn.jsdelivr.net", su.VERSION_CDN_URL)

    def test_local_version_mismatch_is_check_failure(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0")
            _write(root / "VERSION", "1.6.0-local\n")
            rc, out, err = run_main(["--check-only"], root)
            self.assertEqual(rc, 1)
            self.assertIn("检查失败", err)

    def test_up_to_date_newer_and_failure_codes(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0")
            with mock.patch.object(su, "http_get", new=fake_http("1.6.0\n")):
                rc, out, _ = run_main(["--check-only"], root)
            self.assertEqual(rc, 0)
            self.assertIn("最新", out)
            with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n")):
                rc, out, _ = run_main(["--check-only"], root)
            self.assertEqual(rc, 10)
            self.assertIn("1.6.1", out)
            with mock.patch.object(su, "http_get", new=fake_http("not-a-version\n")):
                self.assertEqual(run_main(["--check-only"], root)[0], 1)
            with mock.patch.object(su, "http_get", side_effect=su.UpdateError("下载失败")):
                self.assertEqual(run_main(["--check-only"], root)[0], 1)


class AutoBasicsTest(unittest.TestCase):
    def test_non_public_and_up_to_date_silent(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0")
            with mock.patch.object(su, "http_get", new=fake_http("1.6.0\n")):
                rc, out, err = run_main(["--auto"], root)
            self.assertEqual((rc, out, err), (0, "", ""))
            with mock.patch.object(su, "http_get", side_effect=su.UpdateError("下载失败")):
                rc, out, err = run_main(["--auto"], root)
            self.assertEqual((rc, out, err), (0, "", ""))
            with mock.patch.object(su, "http_get", new=fake_http("garbage\n")):
                self.assertEqual(run_main(["--auto"], root)[:2], (0, ""))

    def test_usage_error_exit_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                su.main([], root="/nonexistent")
            self.assertEqual(cm.exception.code, 2)


class ZipUpdateTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.base = Path(self._td.name)
        self.parent = self.base / "apps"
        self.parent.mkdir()
        self.root = build_package(self.parent / "case-law-research-report", "1.6.0")
        self.remote = build_package(self.base / "remote" / "case-law-research-report", "1.6.1")

    def tearDown(self):
        self._td.cleanup()

    def _archive(self):
        return zip_package(self.remote)

    def test_success_switch_backup_and_rollback(self):
        sentinel = self.base / "pwned.txt"
        remote_code = "import pathlib\npathlib.Path(%r).write_text('executed')\n" % str(sentinel)
        _write(self.remote / "scripts" / "self_update.py", remote_code)
        # 重算清单（改过 self_update.py 后）
        build_package(self.remote, "1.6.1", self_update_code=remote_code)
        archive = self._archive()
        calls = []
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", archive, calls)):
            rc, out, err = run_main(["--auto"], self.root)
        self.assertEqual(rc, 0, err)
        self.assertIn("已更新至 v1.6.1", out)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.1")
        self.assertEqual((self.root / "README.md").read_text(), "readme 1.6.1\n")
        # 绝不执行下载包内的脚本
        self.assertFalse(sentinel.exists())
        self.assertEqual((self.root / "scripts" / "self_update.py").read_text(), remote_code)
        # 备份保留旧版，临时目录清理干净
        bak = self.parent / ".case-law-research-report.bak"
        self.assertEqual((bak / "VERSION").read_text().strip(), "1.6.0")
        self.assertEqual(list(self.parent.glob(".case-law-research-report.update-*")), [])
        self.assertEqual(len(calls), 2)
        # 回滚
        rc, out, err = run_main(["--rollback"], self.root)
        self.assertEqual(rc, 0, err)
        self.assertIn("1.6.0", out)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.0")
        self.assertEqual((self.root / "README.md").read_text(), "readme 1.6.0\n")
        self.assertFalse(bak.exists())
        # 没有备份时回滚失败
        self.assertEqual(run_main(["--rollback"], self.root)[0], 1)

    def test_local_modification_and_extra_file_skip(self):
        for mutate in ("modify", "extra", "delete"):
            with self.subTest(mutate=mutate):
                with tempfile.TemporaryDirectory() as td:
                    parent = Path(td) / "apps"
                    parent.mkdir()
                    root = build_package(parent / "case-law-research-report", "1.6.0")
                    if mutate == "modify":
                        _write(root / "README.md", "user changed\n")
                    elif mutate == "extra":
                        _write(root / "notes.txt", "my notes\n")
                    else:
                        (root / "CHANGELOG.md").unlink()
                    calls = []
                    with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", b"", calls)):
                        rc, out, err = run_main(["--auto"], root)
                    self.assertEqual(rc, 0)
                    self.assertIn("本地改动", out)
                    self.assertEqual((root / "VERSION").read_text().strip(), "1.6.0")
                    self.assertEqual(calls, [])  # 本地改动在联网前即被拦下
                    self.assertFalse((parent / ".case-law-research-report.bak").exists())

    def test_ignored_runtime_artifacts_do_not_block(self):
        _write(self.root / "scripts" / "__pycache__" / "x.cpython-311.pyc", "x")
        _write(self.root / ".DS_Store", "x")
        _write(self.root / "scripts" / "publish_check.local.txt", "x\n")
        _write(self.root / "scripts" / "card_output_gate.py", "x\n")
        _write(self.root / "scripts" / "card_receipt_check.py", "x\n")
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", self._archive())):
            rc, out, err = run_main(["--auto"], self.root)
        self.assertEqual(rc, 0, err)
        self.assertIn("已更新至 v1.6.1", out)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.1")

    def test_new_package_hash_mismatch_fails_silently(self):
        _write(self.remote / "README.md", "tampered after manifest\n")
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", self._archive())):
            rc, out, err = run_main(["--auto"], self.root)
            self.assertEqual((rc, out), (0, ""))
            rc, out, err = run_main(["--auto", "--verbose"], self.root)
        self.assertEqual(rc, 0)
        self.assertIn("不一致", err)
        self.assertNotIn("已更新", out)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.0")
        self.assertFalse((self.parent / ".case-law-research-report.bak").exists())
        self.assertEqual(list(self.parent.glob(".case-law-research-report.update-*")), [])

    def test_new_package_with_extra_file_rejected(self):
        remote = build_package(self.base / "remote_extra" / "case-law-research-report", "1.6.1")
        _write(remote / "scripts" / "card_output_gate.py", "print('sneaky')\n")
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", zip_package(remote))):
            rc, out, err = run_main(["--auto", "--verbose"], self.root)
        self.assertEqual((rc, out), (0, ""))
        self.assertIn("清单之外", err)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.0")
        self.assertFalse((self.root / "scripts" / "card_output_gate.py").exists())

    def test_consistent_modified_version_still_prompts_local_change(self):
        for fake in ("1.6.9", "1.5.0", "1.6.1"):
            with self.subTest(version=fake):
                with tempfile.TemporaryDirectory() as td:
                    parent = Path(td) / "apps"
                    parent.mkdir()
                    root = build_package(parent / "case-law-research-report", "1.6.0")
                    _write(root / "VERSION", fake + "\n")
                    _write(root / "SKILL.md", _skill_md(fake))
                    with mock.patch.object(su, "http_get", side_effect=AssertionError("no network")):
                        rc, out, err = run_main(["--auto"], root)
                    self.assertEqual(rc, 0)
                    self.assertIn("本地改动", out)   # 版本合法但文件被改：提示本地改动，不联网比较
                    self.assertEqual((root / "VERSION").read_text().strip(), fake)

    def test_rollback_rejects_non_public_install(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td) / "apps"
            parent.mkdir()
            root = build_package(parent / "case-law-research-report", "1.6.0", channel="skillhub")
            bak = parent / ".case-law-research-report.bak"
            build_package(bak, "1.5.9", channel="skillhub")
            rc, out, err = run_main(["--rollback"], root)
            self.assertEqual(rc, 1)
            self.assertIn("非公开", err)
            self.assertEqual((root / "VERSION").read_text().strip(), "1.6.0")
            self.assertTrue((bak / "VERSION").is_file())

    def test_update_and_rollback_with_runtime_files(self):
        _write(self.root / "out.docx", "generated\n")
        _write(self.root / "scripts" / "card_output_gate.py", "x\n")
        _write(self.root / "tmp" / "scratch.txt", "x\n")
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", self._archive())):
            rc, out, err = run_main(["--auto"], self.root)
        self.assertEqual(rc, 0, err)
        self.assertIn("已更新至 v1.6.1", out)
        rc, out, err = run_main(["--rollback"], self.root)
        self.assertEqual(rc, 0, err)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.0")
        self.assertEqual((self.root / "out.docx").read_text(), "generated\n")
        kept = list(self.parent.glob(".case-law-research-report.rolled-back*"))
        self.assertEqual(len(kept), 1)
        self.assertEqual((kept[0] / "VERSION").read_text().strip(), "1.6.1")

    def test_rollback_refuses_when_current_tree_has_user_files(self):
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", self._archive())):
            rc, out, err = run_main(["--auto"], self.root)
        self.assertEqual(rc, 0, err)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.1")
        _write(self.root / "notes.txt", "important\n")
        rc, out, err = run_main(["--rollback"], self.root)
        self.assertEqual(rc, 1)
        self.assertIn("包清单不一致", err)
        self.assertEqual((self.root / "notes.txt").read_text(), "important\n")
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.1")
        self.assertTrue((self.parent / ".case-law-research-report.bak").exists())
        # 用户文件移走后回滚成功
        (self.root / "notes.txt").unlink()
        rc, out, err = run_main(["--rollback"], self.root)
        self.assertEqual(rc, 0, err)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.0")

    def test_required_file_missing_rejected(self):
        remote = build_package(self.base / "remote_req" / "case-law-research-report", "1.6.1")
        (remote / "LICENSE").unlink()
        m = json.loads((remote / ".package-manifest.json").read_text())
        m["files"].pop("LICENSE")
        (remote / ".package-manifest.json").write_text(json.dumps(m))
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", zip_package(remote))):
            rc, out, err = run_main(["--auto", "--verbose"], self.root)
        self.assertEqual((rc, out), (0, ""))
        self.assertIn("必需文件", err)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.0")

    def test_wrong_remote_version_silent(self):
        # 远端 VERSION=1.6.1，但压缩包内是 1.6.2：三方版本不一致必须失败
        remote2 = build_package(self.base / "remote2" / "case-law-research-report", "1.6.2")
        with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", zip_package(remote2))):
            rc, out, err = run_main(["--auto", "--verbose"], self.root)
        self.assertEqual((rc, out), (0, ""))
        self.assertIn("不一致", err)
        self.assertEqual((self.root / "VERSION").read_text().strip(), "1.6.0")


    def test_deleted_version_file_prompts_local_change(self):
        (self.root / "VERSION").unlink()
        with mock.patch.object(su, "http_get", side_effect=AssertionError("no network")):
            rc, out, err = run_main(["--auto"], self.root)
        self.assertEqual(rc, 0)
        self.assertIn("本地改动", out)

    def test_modified_local_version_prompts_local_change(self):
        for target in ("VERSION", "SKILL.md"):
            with self.subTest(target=target):
                with tempfile.TemporaryDirectory() as td:
                    parent = Path(td) / "apps"
                    parent.mkdir()
                    root = build_package(parent / "case-law-research-report", "1.6.0")
                    if target == "VERSION":
                        _write(root / "VERSION", "1.6.0-modified\n")
                    else:
                        _write(root / "SKILL.md", _skill_md("1.6.0").replace('"1.6.0"', '"9.9.9"'))
                    with mock.patch.object(su, "http_get", new=fake_http("1.6.1\n", b"")):
                        rc, out, err = run_main(["--auto"], root)
                    self.assertEqual(rc, 0)
                    self.assertIn("本地改动", out)
                    self.assertEqual((root / "README.md").read_text(), "readme 1.6.0\n")


class ZipStructureTest(unittest.TestCase):
    def _zip(self, entries):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data, mode in entries:
                zi = zipfile.ZipInfo(name)
                zi.external_attr = (mode or 0o100644) << 16
                z.writestr(zi, data)
        return buf.getvalue()

    def test_path_traversal_and_absolute_rejected(self):
        for bad in ["case-law-research-report-main/../../evil.txt",
                    "case-law-research-report-main/..",
                    "/tmp/evil.txt",
                    "case-law-research-report-main/a\\b.txt",
                    "case-law-research-report-main/C:/x.txt"]:
            data = self._zip([(bad, "x", None)])
            with tempfile.TemporaryDirectory() as td:
                with self.assertRaises(su.UpdateError, msg=bad):
                    su.inspect_zip(data, td)
                self.assertEqual(list(Path(td).rglob("*")), [])

    def test_symlink_special_encrypted_and_multi_root_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(self._zip([("case-law-research-report-main/link", "x", 0o120777)]), td)
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(self._zip([("case-law-research-report-main/fifo", "x", 0o010644)]), td)
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(self._zip([("a/x.txt", "x", None), ("b/y.txt", "y", None)]), td)
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(self._zip([("top.txt", "x", None)]), td)
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(self._zip([("other-root/x.txt", "x", None)]), td)
            enc = self._zip([("case-law-research-report-main/x.txt", "x", None)])
            raw = bytearray(enc)
            pos = raw.find(b"PK\x01\x02")   # 中央目录头；通用标志位在 +8
            self.assertNotEqual(pos, -1)
            raw[pos + 8] |= 1
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(bytes(raw), td)

    def test_zip_bomb_limits(self):
        entries = [("case-law-research-report-main/f%d.txt" % i, "x" * 100, None) for i in range(3)]
        data = self._zip(entries)
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(su, "MAX_FILES", 2):
                with self.assertRaises(su.UpdateError):
                    su.inspect_zip(data, td)
            with mock.patch.object(su, "MAX_UNCOMPRESSED_BYTES", 150):
                with self.assertRaises(su.UpdateError):
                    su.inspect_zip(data, td)
            # 任何被拒绝的条目都不得写到 dest 之外
            self.assertTrue(all(Path(p).resolve().is_relative_to(Path(td).resolve())
                                for p in Path(td).rglob("*.txt")))

    def test_file_directory_conflict_rejected(self):
        data = self._zip([("case-law-research-report-main/a", b"file", None),
                          ("case-law-research-report-main/a/b.txt", b"x", None)])
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(data, td)

    def test_duplicate_path_rejected(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            data = self._zip([("case-law-research-report-main/a.txt", "1", None),
                              ("case-law-research-report-main/a.txt", "2", None)])
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(su.UpdateError):
                su.inspect_zip(data, td)

    def test_untrusted_manifest_path_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_package(Path(td) / "pkg", "1.6.0")
            m = json.loads((root / ".package-manifest.json").read_text())
            m["files"]["../escape.txt"] = {"sha256": "0" * 64, "size": 0}
            (root / ".package-manifest.json").write_text(json.dumps(m))
            with self.assertRaises(su.UpdateError):
                su.verify_tree(root, "1.6.0")


class AtomicSwapTest(unittest.TestCase):
    def test_switch_failure_restores_old_tree(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "case-law-research-report"
            _write(root / "VERSION", "1.6.0\n")
            newroot = parent / "new"
            _write(newroot / "VERSION", "1.6.1\n")
            real_rename = os.rename
            calls = {"n": 0}

            def flaky(a, b):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("disk full")
                return real_rename(a, b)

            with mock.patch.object(su.os, "rename", side_effect=flaky):
                with self.assertRaises(su.UpdateError):
                    su.atomic_swap(root, newroot)
            self.assertEqual((root / "VERSION").read_text(), "1.6.0\n")
            self.assertFalse((parent / ".case-law-research-report.bak").exists())
            self.assertTrue(newroot.exists())

    def test_old_backup_is_restored_when_new_backup_rename_fails(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "case-law-research-report"
            _write(root / "VERSION", "1.6.1\n")
            bak = parent / ".case-law-research-report.bak"
            _write(bak / "VERSION", "1.6.0\n")
            newroot = parent / "new"
            _write(newroot / "VERSION", "1.6.2\n")
            with mock.patch.object(su.os, "rename", side_effect=OSError("nope")):
                with self.assertRaises(su.UpdateError):
                    su.atomic_swap(root, newroot)
            self.assertEqual((root / "VERSION").read_text(), "1.6.1\n")
            self.assertEqual((bak / "VERSION").read_text(), "1.6.0\n")
            self.assertFalse((parent / ".case-law-research-report.bak.old").exists())

    def test_failed_swap_keeps_both_current_and_previous_backup(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "case-law-research-report"
            _write(root / "VERSION", "1.6.1\n")
            bak = parent / ".case-law-research-report.bak"
            _write(bak / "VERSION", "1.6.0\n")
            newroot = parent / "new"
            _write(newroot / "VERSION", "1.6.2\n")
            real_rename = os.rename

            def flaky(a, b):
                if Path(a).name == "new" and Path(b).name == "case-law-research-report":
                    raise OSError("disk full")
                return real_rename(a, b)

            with mock.patch.object(su.os, "rename", side_effect=flaky):
                with self.assertRaises(su.UpdateError):
                    su.atomic_swap(root, newroot)
            self.assertEqual((root / "VERSION").read_text(), "1.6.1\n")
            self.assertEqual((bak / "VERSION").read_text(), "1.6.0\n")   # 上一份备份未被提前删除
            self.assertFalse((parent / ".case-law-research-report.bak.old").exists())
            self.assertTrue(newroot.exists())

    def test_successful_swap_rotates_old_backup(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "case-law-research-report"
            _write(root / "VERSION", "1.6.1\n")
            bak = parent / ".case-law-research-report.bak"
            _write(bak / "VERSION", "1.6.0\n")
            newroot = parent / "new"
            _write(newroot / "VERSION", "1.6.2\n")
            su.atomic_swap(root, newroot)
            self.assertEqual((root / "VERSION").read_text(), "1.6.2\n")
            self.assertEqual((bak / "VERSION").read_text(), "1.6.1\n")
            self.assertFalse((parent / ".case-law-research-report.bak.old").exists())


class GitUpdateTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.base = Path(self._td.name)
        self.origin = self.base / "origin"
        self.origin.mkdir()
        self.git(self.origin, "init", "-b", "main")
        self.git(self.origin, "config", "user.name", "Tester")
        self.git(self.origin, "config", "user.email", "tester@local")
        build_package(self.origin, "1.6.0")
        self._commit("v1.6.0")
        self.install = self.base / "install"
        self._run(["clone", "--quiet", str(self.origin), str(self.install)])
        self.git(self.install, "remote", "set-url", "origin", su.REPO_URL + ".git")
        build_package(self.origin, "1.6.1")
        self._commit("v1.6.1")

    def tearDown(self):
        self._td.cleanup()

    def _run(self, args, cwd=None):
        r = subprocess.run(["git", "-C", str(cwd or self.origin)] + args,
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise AssertionError(r.stderr)
        return r.stdout

    def git(self, repo, *args):
        return self._run(list(args), cwd=repo)

    def _commit(self, msg):
        self.git(self.origin, "add", "-A")
        self._run(["-c", "user.name=Tester", "-c", "user.email=tester@local",
                   "commit", "-q", "-m", msg])

    def run_auto(self, remote_version="1.6.1\n", argv=("--auto",)):
        """测试替身：只有 fetch 一步把固定 URL 换成临时本地仓库（真实 git 执行其余全部步骤）。"""
        real = su.run_git

        def patched(root, args, timeout=su.TIMEOUT_GIT):
            a = list(args)
            if a[:2] == ["fetch", "origin"]:
                a = ["fetch", "file://" + str(self.origin)] + a[2:]
            return real(root, a, timeout)

        with mock.patch.object(su, "http_get", new=fake_http(remote_version)):
            with mock.patch.object(su, "run_git", side_effect=patched):
                return run_main(list(argv), self.install)

    def test_git_fast_forward_update_never_executes_downloaded_code(self):
        sentinel = self.base / "pwned.txt"
        code = "import pathlib\npathlib.Path(%r).write_text('executed')\n" % str(sentinel)
        build_package(self.origin, "1.6.1", self_update_code=code)
        self._commit("v1.6.1 with sentinel")
        self.assertEqual(self.git(self.install, "config", "--get", "remote.origin.url").strip(), su.REPO_URL + ".git")
        rc, out, err = self.run_auto()
        self.assertEqual(rc, 0, err)
        self.assertIn("已更新至 v1.6.1", out)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.1")
        self.assertEqual((self.install / "scripts" / "self_update.py").read_text(), code)
        self.assertFalse(sentinel.exists())
        self.assertEqual(self.git(self.install, "log", "-1", "--pretty=%s").strip(), "v1.6.1 with sentinel")
        self.assertFalse((self.base / ".install.bak").exists())

    def test_git_ignored_output_does_not_block(self):
        # .gitignore 内的运行期产物与可选 gate/本地名单不应阻断 git 更新
        _write(self.install / "out.bak", "generated\n")
        _write(self.install / "scripts" / "publish_check.local.txt", "x\n")
        _write(self.install / "scripts" / "card_output_gate.py", "x\n")
        rc, out, err = self.run_auto()
        self.assertEqual(rc, 0, err)
        self.assertIn("已更新至 v1.6.1", out)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.1")

    def test_git_dirty_skips(self):
        _write(self.install / "README.md", "local edit\n")
        rc, out, err = self.run_auto()
        self.assertEqual(rc, 0)
        self.assertIn("本地改动", out)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")

    def test_git_untrusted_origin_skips(self):
        self.git(self.install, "remote", "set-url", "origin", "https://github.com/evil/case-law-research-report.git")
        rc, out, err = self.run_auto(argv=["--auto", "--verbose"])
        self.assertEqual(rc, 0)
        self.assertNotIn("已更新", out)
        self.assertIn("origin", err)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")

    def test_git_rewritten_origin_rejected(self):
        # url.*.insteadOf 把固定仓库地址改写到本地源：展开后的实际地址不再是白名单仓库，必须拒绝
        self.git(self.install, "config",
                 "url.file://" + str(self.origin) + ".insteadOf", su.REPO_URL + ".git")
        rc, out, err = self.run_auto(argv=["--auto", "--verbose"])
        self.assertEqual(rc, 0)
        self.assertNotIn("已更新", out)
        self.assertIn("origin", err)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")

    def test_git_attributes_in_tree_rejected_before_merge(self):
        # 提交树含 .gitattributes（ident/eol/filter 等会改变检出字节）→ 必须在 merge 前拒绝
        build_package(self.origin, "1.6.2",
                      extras={".gitattributes": "*.md ident\n"}, readme="readme $Id$ 1.6.2\n")
        self._commit("v1.6.2 with .gitattributes")
        rc, out, err = self.run_auto(remote_version="1.6.2\n", argv=["--auto", "--verbose"])
        self.assertEqual(rc, 0)
        self.assertNotIn("已更新", out)
        self.assertIn(".gitattributes", err)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")
        self.assertEqual(self.git(self.install, "log", "-1", "--pretty=%s").strip(), "v1.6.0")

    def test_git_global_attributes_ident_neutralized(self):
        # 本地配置 core.attributesFile 带 ident：更新器强制 core.attributesFile=/dev/null，检出字节不被改写
        attrs = self.base / "global_attrs"
        attrs.write_text("*.md ident\n", encoding="utf-8")
        self.git(self.install, "config", "core.attributesFile", str(attrs))
        raw_readme = "readme $Id$ 1.6.3\n"
        build_package(self.origin, "1.6.3", readme=raw_readme)
        self._commit("v1.6.3 with ident marker")
        rc, out, err = self.run_auto(remote_version="1.6.3\n")
        self.assertEqual(rc, 0, err)
        self.assertIn("已更新至 v1.6.3", out)
        self.assertEqual((self.install / "README.md").read_text(), raw_readme)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.3")

    def test_git_info_attributes_rejected_before_merge(self):
        info = self.install / ".git" / "info" / "attributes"
        info.parent.mkdir(parents=True, exist_ok=True)
        info.write_text("*.md ident\n", encoding="utf-8")
        rc, out, err = self.run_auto(remote_version="1.6.1\n", argv=["--auto", "--verbose"])
        self.assertEqual(rc, 0)
        self.assertNotIn("已更新", out)
        self.assertIn("attributes", err)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")
        self.assertEqual(self.git(self.install, "log", "-1", "--pretty=%s").strip(), "v1.6.0")

    def test_git_export_ignore_hidden_file_rejected(self):
        # .gitattributes 自身与 hidden.txt 都 export-ignore：git archive 看不到它们，必须由 ls-tree 拦住
        _write(self.origin / ".gitattributes",
               ".gitattributes export-ignore\nhidden.txt export-ignore\n")
        _write(self.origin / "hidden.txt", "sneaky\n")
        self.git(self.origin, "add", "-A")
        self._run(["-c", "user.name=Tester", "-c", "user.email=tester@local",
                   "commit", "-q", "-m", "hidden file"], cwd=self.origin)
        rc, out, err = self.run_auto(argv=["--auto", "--verbose"])
        self.assertEqual(rc, 0)
        self.assertNotIn("已更新", out)
        self.assertIn("清单", err)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")
        self.assertFalse((self.install / "hidden.txt").exists())
        self.assertFalse((self.install / ".gitattributes").exists())

    def test_git_hooks_are_disabled(self):
        sentinel = self.base / "hook_ran.txt"
        hooks = self.base / "myhooks"
        hook = hooks / "post-merge"
        _write(hook, "#!/bin/sh\n: > %s\n" % sentinel)
        hook.chmod(0o755)
        self.git(self.install, "config", "core.hooksPath", str(hooks))
        rc, out, err = self.run_auto()
        self.assertEqual(rc, 0, err)
        self.assertIn("已更新至 v1.6.1", out)
        self.assertFalse(sentinel.exists())   # merge 不得执行任何 Git 钩子
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.1")

    def test_git_non_fast_forward_skips(self):
        self.git(self.install, "config", "user.name", "Local")
        self.git(self.install, "config", "user.email", "local@local")
        _write(self.install / "local.txt", "x\n")
        self.git(self.install, "add", "local.txt")
        self._run(["-c", "user.name=Local", "-c", "user.email=local@local",
                   "commit", "-q", "-m", "local commit"], cwd=self.install)
        # 经 --auto：本地提交使工作树偏离清单，预检即按本地改动跳过
        rc, out, err = self.run_auto(argv=["--auto", "--verbose"])
        self.assertEqual(rc, 0)
        self.assertNotIn("已更新", out)
        self.assertIn("本地改动", out)
        # 直接调用 git_update：非 fast-forward 必须拒绝
        real = su.run_git

        def patched(root, args, timeout=su.TIMEOUT_GIT):
            a = list(args)
            if a[:2] == ["fetch", "origin"]:
                a = ["fetch", "file://" + str(self.origin)] + a[2:]
            return real(root, a, timeout)

        with mock.patch.object(su, "run_git", side_effect=patched):
            with self.assertRaises(su.UpdateError) as cm:
                su.git_update(self.install, "1.6.1")
        self.assertIn("fast-forward", str(cm.exception))
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")

    def test_git_fetched_version_mismatch_skips(self):
        rc, out, err = self.run_auto(remote_version="1.6.2\n", argv=["--auto", "--verbose"])
        self.assertEqual(rc, 0)
        self.assertNotIn("已更新", out)
        self.assertIn("不一致", err)
        self.assertEqual((self.install / "VERSION").read_text().strip(), "1.6.0")
        self.assertEqual(self.git(self.install, "log", "-1", "--pretty=%s").strip(), "v1.6.0")

    def test_git_rollback_not_supported(self):
        self.assertEqual(run_main(["--rollback"], self.install)[0], 1)


if __name__ == "__main__":
    unittest.main()

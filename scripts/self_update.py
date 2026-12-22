#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公开分发安装（GitHub 渠道 / public 渠道构建产物）的调用前自动更新器。

用法（在 skill 根目录执行，SKILL.md 的 Step 0 调用 --auto）：
  python3 scripts/self_update.py --auto [--verbose]
  python3 scripts/self_update.py --check-only [--verbose]
  python3 scripts/self_update.py --rollback [--verbose]

退出码：
  --auto        0 已最新 / 更新成功 / 所有预期软失败；2 参数错误
  --check-only  0 已最新；10 有新版；1 检查失败；2 参数错误
  --rollback    0 恢复成功；1 恢复失败；2 参数错误

安全约定：
  * 仅对 .build-channel.json 标明公开发布渠道（public / github）且 tool=build_public.py
    的构建产物生效；本地源目录、skillhub 渠道不生效。
  * 远端地址写死（owner/repo 固定），不提供 --url / --repo / --root 等参数；仅 HTTPS，
    重定向只允许 GitHub 官方域名。
  * 版本只接受稳定 semver X.Y.Z，按整数元组比较，只升不降。
  * 版本发现：依次尝试 api.github.com（Contents API）→ raw.githubusercontent.com →
    cdn.jsdelivr.net（同一固定仓库）；归档下载只走 codeload.github.com（GitHub 官方归档
    主机，不经过 github.com 网页）。
  * git 安装：要求 origin 为固定仓库（含展开重写规则后的实际地址）、工作区干净、当前在
    main；所有 git 调用清掉 GIT_* 环境变量、禁用钩子并强制 core.autocrlf=false /
    core.attributesFile=/dev/null（防检出字节被改写）；拒绝提交树里的 .gitattributes 与
    非空 .git/info/attributes；git fetch origin main 后先校验 FETCH_HEAD 的版本与清单
    （ls-tree 列提交树 + cat-file 读原始 blob 到临时目录校验，不用受属性转换影响的
    git archive），再只做 --ff-only；不执行 reset/checkout 等改写工作区的命令。
  * 非 git 安装：先按 .package-manifest.json 校验当前文件未被改动；下载 main.zip
    到同级临时目录，校验 zip 结构（唯一顶层目录、无路径穿越、
    无符号链接/特殊文件、文件数与解压体积上限）并解压；校验 VERSION、SKILL.md 元数据与
    清单三方版本一致、逐文件 sha256；全部通过后在最后一刻原子切换（旧目录改名备份，
    失败立即恢复）；同级保留最近一个旧版本备份供 --rollback。
  * 只使用标准库；不执行、不导入、不运行下载包内的任何脚本或安装钩子。
  * --auto 失败静默（仅 --verbose 输出原因）；本地有改动时跳过并一句话提示。
"""
import argparse
import base64
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

REPO = "5tnb6xgsm5-ops/case-law-research-report"
REPO_URL = "https://github.com/" + REPO
# 版本查询按国内可达性排序：API（api.github.com）→ raw → jsDelivr CDN（都指向同一固定仓库）
VERSION_API_URL = "https://api.github.com/repos/%s/contents/VERSION" % REPO
VERSION_RAW_URL = "https://raw.githubusercontent.com/%s/main/VERSION" % REPO
VERSION_CDN_URL = "https://cdn.jsdelivr.net/gh/%s@main/VERSION" % REPO
VERSION_URLS = (VERSION_API_URL, VERSION_RAW_URL, VERSION_CDN_URL)
# 归档直接走 codeload（GitHub 官方归档主机），不经过 github.com 网页
ARCHIVE_URL = "https://codeload.github.com/%s/zip/refs/heads/main" % REPO
ORIGIN_URLS = {REPO_URL, REPO_URL + ".git"}
ALLOWED_VERSION_HOSTS = {"api.github.com", "raw.githubusercontent.com", "cdn.jsdelivr.net"}
ALLOWED_ARCHIVE_HOSTS = {"codeload.github.com", "objects.githubusercontent.com"}

MARKER_NAME = ".build-channel.json"
VERSION_NAME = "VERSION"
MANIFEST_NAME = ".package-manifest.json"
PACKAGE_NAME = "case-law-research-report"
PUBLIC_CHANNELS = {"public", "github"}
REQUIRED_FILES = (VERSION_NAME, "SKILL.md", MANIFEST_NAME, "README.md", "CHANGELOG.md",
                  "LICENSE", "scripts/self_update.py", "scripts/build_docx.py")
SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
ZIP_ROOT_RE = re.compile(r"^case-law-research-report(-main|-[0-9a-f]{7,40})?$")

MAX_VERSION_BYTES = 64
MAX_VERSION_JSON_BYTES = 4096
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_FILES = 2000
TIMEOUT_VERSION = 5
TIMEOUT_DOWNLOAD = 30
TIMEOUT_GIT = 20
# 运行期产物：不属于用户改动，也不算包文件（其余任何清单外文件一律视为本地改动）
IGNORED_LOCAL_FILES = {".DS_Store", "out.docx",
                       "scripts/publish_check.local.txt",
                       "scripts/card_output_gate.py", "scripts/card_receipt_check.py"}
IGNORED_LOCAL_BASENAMES = {".DS_Store", "out.docx"}   # 任意目录层级都算运行期产物
IGNORED_LOCAL_SUFFIXES = {".pyc", ".pyo", ".bak"}
IGNORED_LOCAL_DIRS = {"__pycache__", ".workbuddy"}
IGNORED_ROOT_DIRS = {"tmp"}   # .gitignore 的 /tmp/ 仅根目录


class UpdateError(Exception):
    """更新过程中的预期失败（--auto 下静默，--verbose 打印原因）。"""


class DirtyTree(UpdateError):
    """本地文件与包清单不一致（有改动/额外文件/缺失）：跳过更新，不覆盖。"""


# ---------------------------------------------------------------- 版本

def parse_semver(text):
    """稳定 semver X.Y.Z → (int, int, int)；不合法返回 None。"""
    t = (text or "").strip()
    if len(t) > 32 or not SEMVER_RE.match(t):
        return None
    return tuple(int(x) for x in t.split("."))


def read_skill_version(text):
    """读 SKILL.md frontmatter 的版本：优先 metadata.version，回退顶层 version。"""
    if not text or not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end == -1:
        return None
    fm = text[4:end]
    in_meta = False
    for ln in fm.splitlines():
        if re.match(r"^metadata:\s*$", ln):
            in_meta = True
            continue
        if in_meta:
            if not ln[:1].isspace():
                in_meta = False
            else:
                v = re.match(r'^\s+version:\s*["\']?([^"\'\s]+)', ln)
                if v:
                    return v.group(1)
                continue
    m = re.search(r'^version:\s*["\']?([^"\'\s]+)', fm, re.M)
    return m.group(1) if m else None


def _read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise UpdateError("文件缺失或无法读取")


def local_version(root):
    """核对本地 VERSION 与 SKILL.md 版本一致且为合法 semver，返回版本字符串。"""
    root = Path(root)
    v = _read_text(root / VERSION_NAME).strip()
    if parse_semver(v) is None:
        raise UpdateError("本地 VERSION 不是合法 semver")
    sv = read_skill_version(_read_text(root / "SKILL.md"))
    if sv != v:
        raise UpdateError("本地 VERSION 与 SKILL.md 版本不一致")
    return v


# ---------------------------------------------------------------- HTTP

def check_redirect(allowed_hosts, newurl):
    """校验重定向目标：必须 HTTPS 且主机在允许列表内。"""
    p = urllib.parse.urlsplit(newurl)
    allowed = set(h.lower() for h in allowed_hosts)
    if p.scheme != "https" or not p.hostname or p.hostname.lower() not in allowed:
        raise UpdateError("拒绝跳转到未授权地址")
    return newurl


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts):
        self.allowed_hosts = set(h.lower() for h in allowed_hosts)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_redirect(self.allowed_hosts, newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check_url(url, allowed_hosts):
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https" or not p.hostname or p.hostname.lower() not in allowed_hosts:
        raise UpdateError("拒绝访问未授权地址")


def http_get(url, max_bytes, allowed_hosts, timeout):
    """HTTPS GET，限制响应大小与重定向主机；失败抛 UpdateError（不含 URL 细节）。"""
    allowed = set(h.lower() for h in allowed_hosts)
    _check_url(url, allowed)
    opener = urllib.request.build_opener(_SafeRedirectHandler(allowed))
    req = urllib.request.Request(url, headers={
        "User-Agent": "case-law-research-report-self-update/1",
        "Accept": "*/*",
    })
    try:
        with opener.open(req, timeout=timeout) as resp:
            _check_url(resp.geturl(), allowed)
            data = resp.read(max_bytes + 1)
    except UpdateError:
        raise
    except (urllib.error.URLError, urllib.error.HTTPError, http.client.HTTPException,
            OSError, ssl.SSLError, ValueError) as exc:
        raise UpdateError("下载失败（%s）" % type(exc).__name__)
    if len(data) > max_bytes:
        raise UpdateError("响应超出大小上限")
    return data


def _decode_api_version(data):
    """解析 GitHub Contents API 的 VERSION 响应（base64 content）。"""
    try:
        obj = json.loads(data.decode("utf-8"))
        if not isinstance(obj, dict) or obj.get("encoding") != "base64":
            raise UpdateError("远端版本响应格式不合法")
        content = obj.get("content")
        if not isinstance(content, str):
            raise UpdateError("远端版本响应格式不合法")
        raw = base64.b64decode(content.replace("\n", "").replace("\r", ""))
        return raw.decode("utf-8").strip()
    except UpdateError:
        raise
    except Exception:
        raise UpdateError("远端版本响应解析失败")


def read_remote_version():
    """按顺序尝试多个固定镜像取 VERSION；任一成功即返回合法 semver。"""
    for url in VERSION_URLS:
        try:
            if url == VERSION_API_URL:
                data = http_get(url, MAX_VERSION_JSON_BYTES, ALLOWED_VERSION_HOSTS, TIMEOUT_VERSION)
                text = _decode_api_version(data)
            else:
                data = http_get(url, MAX_VERSION_BYTES, ALLOWED_VERSION_HOSTS, TIMEOUT_VERSION)
                try:
                    text = data.decode("utf-8").strip()
                except UnicodeDecodeError:
                    raise UpdateError("远端 VERSION 编码非法")
            if parse_semver(text) is not None:
                return text
        except UpdateError:
            continue
    raise UpdateError("远端版本获取失败")


# ---------------------------------------------------------------- 包校验

def _safe_rel(rel):
    if not isinstance(rel, str) or not rel or "\\" in rel or rel.startswith("/") or ":" in rel:
        return False
    return all(part not in ("", ".", "..") for part in rel.split("/"))


def _no_dup_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _load_manifest(root, exc=UpdateError):
    try:
        raw = (Path(root) / MANIFEST_NAME).read_text(encoding="utf-8")
        data = json.loads(raw, object_pairs_hook=_no_dup_pairs)
    except (OSError, UnicodeDecodeError, ValueError):
        raise exc("包清单缺失或损坏")
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict) or not files:
        raise exc("包清单格式不合法")
    for rel, meta in files.items():
        if not _safe_rel(rel) or not isinstance(meta, dict):
            raise exc("包清单路径不合法")
        if not isinstance(meta.get("size"), int) or not isinstance(meta.get("sha256"), str):
            raise exc("包清单条目格式不合法")
    return data


def verify_tree(root, expect_version, allow_git=False, exc=UpdateError,
                allow_extra=False, ignore_runtime=False):
    """校验目录：VERSION / SKILL.md / 清单版本三方一致，逐文件 size+sha256，无清单外文件。

    ignore_runtime=True 只用于「本地安装是否被用户改动」的判断（放过 out.docx/缓存等运行期
    文件）；校验新下载包时必须为 False，任何清单外文件（包括 __pycache__、gate 脚本）都拒绝。
    """
    root = Path(root)
    v = _read_text(root / VERSION_NAME).strip()
    if parse_semver(v) is None or v != expect_version:
        raise exc("包内 VERSION 与目标版本不一致")
    if read_skill_version(_read_text(root / "SKILL.md")) != expect_version:
        raise exc("SKILL.md 版本与目标版本不一致")
    data = _load_manifest(root, exc)
    if data.get("name") != PACKAGE_NAME or data.get("version") != expect_version:
        raise exc("包清单版本或包名不一致")
    if data.get("algorithm") != "sha256":
        raise exc("包清单算法不受支持")
    files = data["files"]
    for req in REQUIRED_FILES:
        if req != MANIFEST_NAME and req not in files:
            raise exc("包清单缺少必需文件")
    for rel, meta in files.items():
        p = root / rel
        if p.is_symlink() or not p.is_file():
            raise exc("包内缺少清单登记的文件")
        try:
            raw = p.read_bytes()
        except OSError:
            raise exc("包内文件无法读取")
        if len(raw) != meta["size"] or hashlib.sha256(raw).hexdigest() != meta["sha256"]:
            raise exc("包内文件与清单不一致")
    if allow_extra:
        return data
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur = Path(dirpath)
        rel_dir = cur.relative_to(root)
        if allow_git and not rel_dir.parts and ".git" in dirnames:
            dirnames.remove(".git")
        if allow_git and rel_dir.parts and rel_dir.parts[0] == ".git":
            dirnames[:] = []
            continue
        for d in list(dirnames):
            if (cur / d).is_symlink():
                raise exc("包内包含符号链接")
            if ignore_runtime and (d in IGNORED_LOCAL_DIRS
                                   or (not rel_dir.parts and d in IGNORED_ROOT_DIRS)):
                dirnames.remove(d)
        for fn in filenames:
            p = cur / fn
            if p.is_symlink():
                raise exc("包内包含符号链接")
            rel = p.relative_to(root).as_posix()
            if rel == MANIFEST_NAME:
                continue
            if ignore_runtime and (rel in IGNORED_LOCAL_FILES or fn in IGNORED_LOCAL_BASENAMES
                                   or p.suffix in IGNORED_LOCAL_SUFFIXES):
                continue
            if rel not in files:
                raise exc("存在清单之外的文件")
    return data


def check_local_clean(root):
    """非 git 安装：当前目录必须与包清单完全一致，否则视为本地改动。"""
    try:
        v = local_version(root)
        verify_tree(root, v, allow_git=False, exc=DirtyTree, ignore_runtime=True)
    except DirtyTree:
        raise
    except UpdateError as exc:
        raise DirtyTree(str(exc))
    return v


# ---------------------------------------------------------------- zip 解包（公共校验）

def inspect_zip(data, dest):
    """检查 main.zip 并解压到 dest（不含顶层目录）。拒绝路径穿越/符号链接/特殊文件/炸弹。"""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError):
        raise UpdateError("压缩包损坏")
    dest = Path(dest)
    total = 0
    count = 0
    roots = set()
    seen = set()
    with zf:
        for info in zf.infolist():
            name = info.filename
            if info.flag_bits & 0x1:
                raise UpdateError("压缩包含加密项")
            if "\\" in name or name.startswith("/") or ":" in name:
                raise UpdateError("压缩包路径不合法")
            parts = [p for p in name.split("/") if p != ""]
            if not parts or any(p in (".", "..") for p in parts):
                raise UpdateError("压缩包路径不合法")
            roots.add(parts[0])
            mode = (info.external_attr >> 16) & 0o170000
            if mode and mode not in (0o040000, 0o100000):
                raise UpdateError("压缩包含符号链接或特殊文件")
            if info.is_dir():
                continue
            if len(parts) < 2:
                raise UpdateError("压缩包缺少唯一顶层目录")
            count += 1
            if count > MAX_FILES:
                raise UpdateError("压缩包文件数超限")
            rel = "/".join(parts[1:])
            if not _safe_rel(rel) or rel in seen:
                raise UpdateError("压缩包路径重复或不合法")
            seen.add(rel)
            total += info.file_size
            if total > MAX_UNCOMPRESSED_BYTES:
                raise UpdateError("压缩包解压体积超限")
            target = dest / rel
            written = 0
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    while True:
                        chunk = src.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > info.file_size or total - info.file_size + written > MAX_UNCOMPRESSED_BYTES:
                            raise UpdateError("压缩包解压体积超限")
                        out.write(chunk)
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError, ValueError):
                raise UpdateError("压缩包解压失败")
    if len(roots) != 1:
        raise UpdateError("压缩包须有唯一顶层目录")
    root_name = next(iter(roots))
    if not ZIP_ROOT_RE.match(root_name):
        raise UpdateError("压缩包顶层目录名不符")
    return True


# ---------------------------------------------------------------- 切换与备份

def backup_path(root):
    root = Path(root)
    return root.parent / ("." + root.name + ".bak")


def atomic_swap(root, newroot):
    """旧目录改名备份 → 新目录改名正式目录；第二步失败立即恢复旧目录。"""
    root = Path(root)
    newroot = Path(newroot)
    bak = backup_path(root)
    old_bak = root.parent / ("." + root.name + ".bak.old")
    if old_bak.exists() or old_bak.is_symlink():
        if old_bak.is_symlink() or not old_bak.is_dir():
            raise UpdateError("备份路径异常")
        shutil.rmtree(old_bak)
    if bak.exists() or bak.is_symlink():
        if bak.is_symlink() or not bak.is_dir():
            raise UpdateError("备份路径异常")
        try:
            os.rename(str(bak), str(old_bak))   # 旧备份先挪开，等新备份成功后再删
        except OSError:
            raise UpdateError("无法轮换旧备份")
    try:
        os.rename(str(root), str(bak))
    except OSError:
        if old_bak.exists():
            try:
                os.rename(str(old_bak), str(bak))
            except OSError:
                pass
        raise UpdateError("无法切换到新版本（旧目录改名失败）")
    try:
        os.rename(str(newroot), str(root))
    except OSError:
        restored = False
        try:
            os.rename(str(bak), str(root))
            restored = True
        except OSError:
            pass
        if old_bak.exists():
            try:
                os.rename(str(old_bak), str(bak))   # 恢复上一份备份
            except OSError:
                pass
        if restored:
            raise UpdateError("切换到新版本失败，已恢复旧版")
        raise UpdateError("切换到新版本失败，旧版保留在备份目录，需手工恢复")
    if old_bak.exists():
        shutil.rmtree(old_bak, ignore_errors=True)


# ---------------------------------------------------------------- 更新流程

def is_public_install(root):
    root = Path(root)
    try:
        data = json.loads((root / MARKER_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    channel = data.get("channel") if isinstance(data, dict) else None
    return (isinstance(data, dict) and data.get("tool") == "build_public.py"
            and isinstance(channel, str) and channel in PUBLIC_CHANNELS)


def run_git(root, args, timeout=TIMEOUT_GIT):
    # 清掉外部 GIT_* 环境变量（GIT_DIR/GIT_CONFIG_* 等），禁用交互提示与 Git 钩子：
    # 下载包内即使带 hook 脚本，也不会被 merge/fetch 触发。
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        return subprocess.run(["git", "-C", str(root),
                               "-c", "core.hooksPath=" + os.devnull,
                               "-c", "core.autocrlf=false",
                               "-c", "core.attributesFile=" + os.devnull]
                              + list(args), capture_output=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        raise UpdateError("git 调用失败")


def _git_text(root, args, binary=False):
    r = run_git(root, args)
    if r.returncode != 0:
        raise UpdateError("git 命令失败")
    if binary:
        return r.stdout
    try:
        return r.stdout.decode("utf-8", "strict")
    except UnicodeDecodeError:
        raise UpdateError("git 输出编码非法")


def origin_ok(url):
    u = (url or "").strip().rstrip("/")
    if "@" in urllib.parse.urlsplit(u).netloc:
        return False
    if u.endswith(".git"):
        u = u[:-4]
    return u == REPO_URL


def git_update(root, remote_version):
    """git 安装：固定 origin、干净、main 分支、先校验 FETCH_HEAD 再 --ff-only。"""
    root = Path(root)
    url = _git_text(root, ["config", "--get", "remote.origin.url"]).strip()
    if not origin_ok(url):
        raise UpdateError("origin 不是受信任仓库")
    # 展开 url.*.insteadOf 等重写规则后的实际地址也必须仍是固定仓库（防来源被改写到别处）
    effective = _git_text(root, ["ls-remote", "--get-url", "origin"]).strip()
    if not origin_ok(effective):
        raise UpdateError("origin 被重写规则改写到其他地址")
    if _git_text(root, ["rev-parse", "--abbrev-ref", "HEAD"]).strip() != "main":
        raise UpdateError("当前不在 main 分支")
    if _git_text(root, ["-c", "status.showUntrackedFiles=normal", "status", "--porcelain"]).strip():
        raise DirtyTree("工作区有未提交改动")
    if run_git(root, ["fetch", "origin", "main"]).returncode != 0:
        raise UpdateError("git fetch 失败")
    fetched_v = _git_text(root, ["show", "FETCH_HEAD:" + VERSION_NAME]).strip()
    if fetched_v != remote_version:
        raise UpdateError("远端分支版本与 VERSION 不一致")
    fetched_skill = _git_text(root, ["show", "FETCH_HEAD:SKILL.md"])
    if read_skill_version(fetched_skill) != remote_version:
        raise UpdateError("远端 SKILL.md 版本与 VERSION 不一致")
    if run_git(root, ["merge-base", "--is-ancestor", "HEAD", "FETCH_HEAD"]).returncode != 0:
        raise UpdateError("无法 fast-forward")
    # 预检直接读 Git 对象：ls-tree 列提交树（普通文件/可执行文件、路径合法），再用
    # cat-file blob 把原始 blob 写进临时目录走同一套 verify_tree。不用 git archive——
    # archive 会执行 export-ignore / export-subst 等属性转换，内容可能与 merge 检出的
    # 工作树不同；这里校验的是即将被检出的原始 blob，且失败发生在 merge 之前。
    raw = _git_text(root, ["ls-tree", "-r", "-z", "FETCH_HEAD"], binary=True)
    entries = {}
    for rec in raw.split(b"\0"):
        if not rec:
            continue
        meta, sep, name_b = rec.partition(b"\t")
        try:
            mode, typ, sha = meta.decode("ascii").split()
            path = name_b.decode("utf-8")
        except (UnicodeDecodeError, ValueError):
            raise UpdateError("提交树条目格式异常")
        if typ != "blob" or mode not in ("100644", "100755") or not _safe_rel(path):
            raise UpdateError("提交树包含非普通文件或非法路径")
        if path.rsplit("/", 1)[-1] == ".gitattributes":
            # 属性文件会改变检出内容（ident/filter/eol 等），使预检与 merge 后字节不一致
            raise UpdateError("提交树包含 .gitattributes，无法保证检出内容与清单一致")
        entries[path] = sha
    # 本地 .git/info/attributes 也可能改变检出内容（不在提交树里，需单独检查）
    info_attr = root / ".git" / "info" / "attributes"
    try:
        if info_attr.is_file():
            active = [ln for ln in info_attr.read_text(encoding="utf-8", errors="replace").splitlines()
                      if ln.strip() and not ln.strip().startswith("#")]
            if active:
                raise UpdateError("本地 .git/info/attributes 非空，无法保证检出内容与清单一致")
    except OSError:
        raise UpdateError("无法读取 .git/info/attributes")
    tmp = Path(tempfile.mkdtemp(prefix="." + root.name + ".prefetch-", dir=str(root.parent)))
    try:
        try:
            for path, sha in entries.items():
                data = _git_text(root, ["cat-file", "blob", sha], binary=True)
                target = tmp / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        except OSError:
            raise UpdateError("预检临时文件写入失败")
        manifest = verify_tree(tmp, remote_version)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if set(entries) != (set(manifest["files"].keys()) | {MANIFEST_NAME}):
        raise UpdateError("提交树文件与包清单不一致")
    r = run_git(root, ["merge", "--ff-only", "FETCH_HEAD"])
    if r.returncode != 0:
        raise UpdateError("fast-forward 合并失败")
    # 合并前已按原始 blob 做过完整校验；这里只做只读复核（运行时缓存/生成物除外，
    # 清单内文件哈希仍逐一核对），不执行 reset/checkout 等命令。
    verify_tree(root, remote_version, allow_git=True, ignore_runtime=True)
    return remote_version


def zip_update(root, remote_version):
    """非 git 安装：本地清单校验 → 下载 main.zip → 校验解压 → 原子切换。"""
    root = Path(root)
    check_local_clean(root)
    data = http_get(ARCHIVE_URL, MAX_ARCHIVE_BYTES, ALLOWED_ARCHIVE_HOSTS, TIMEOUT_DOWNLOAD)
    parent = root.parent
    tmp = Path(tempfile.mkdtemp(prefix="." + root.name + ".update-", dir=str(parent)))
    try:
        newroot = tmp / "new"
        newroot.mkdir()
        inspect_zip(data, newroot)
        verify_tree(newroot, remote_version)
        check_local_clean(root)   # 下载窗口内若出现本地改动，切换前再拦一次
        atomic_swap(root, newroot)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return remote_version


def rollback(root):
    """非 git 安装：用同级备份目录恢复上一版本；仅 public/github 构建产物可回滚。"""
    root = Path(root)
    if not is_public_install(root):
        raise UpdateError("非公开发布构建产物，不提供回滚")
    if (root / ".git").exists():
        raise UpdateError("git 安装不使用文件备份；请用 git 自身历史")
    bak = backup_path(root)
    if bak.is_symlink() or not bak.is_dir():
        raise UpdateError("没有可回滚的备份")
    try:
        cur = local_version(root)
        verify_tree(root, cur, exc=DirtyTree, ignore_runtime=True)
    except DirtyTree:
        raise UpdateError("当前版本目录与包清单不一致，已取消回滚（未删除任何文件）")
    except UpdateError as exc:
        raise UpdateError("当前版本目录校验失败，已取消回滚：%s" % exc)
    try:
        v = local_version(bak)
        verify_tree(bak, v, ignore_runtime=True)
    except UpdateError as exc:
        raise UpdateError("备份目录校验失败：%s" % exc)
    # 被替换的当前目录改名保留（不删除，用户文件与运行期产物都留在里面），重名时递增后缀
    base_name = "." + root.name + ".rolled-back"
    failed = root.parent / base_name
    n = 1
    while failed.exists() or failed.is_symlink():
        if failed.is_symlink() or not failed.is_dir():
            raise UpdateError("回滚保留路径异常")
        failed = root.parent / (base_name + ".%d" % n)
        n += 1
    try:
        os.rename(str(root), str(failed))
    except OSError:
        raise UpdateError("无法切换目录（当前版本改名失败）")
    try:
        os.rename(str(bak), str(root))
    except OSError:
        try:
            os.rename(str(failed), str(root))
        except OSError:
            pass
        raise UpdateError("回滚失败，已尝试恢复当前版本")
    return v


# ---------------------------------------------------------------- CLI

def cmd_auto(root, verbose=False):
    if not is_public_install(root):
        if verbose:
            print("非公开发布构建产物，跳过自动更新", file=sys.stderr)
        return 0
    try:
        try:
            lv = local_version(root)
        except UpdateError as exc:
            print("检测到本地改动，已跳过自动更新（未覆盖任何文件）")
            if verbose:
                print("跳过原因：%s" % exc, file=sys.stderr)
            return 0
        # 版本文件合法也可能被改过（例如同时把 VERSION 与 SKILL.md 改成同一版本）：
        # 动手前先用包清单核对本地文件，有改动一律提示并跳过（不覆盖、不下结论「已是最新」）。
        try:
            verify_tree(root, lv, allow_git=(root / ".git").exists(),
                        exc=DirtyTree, ignore_runtime=True)
        except DirtyTree as exc:
            print("检测到本地改动，已跳过自动更新（未覆盖任何文件）")
            if verbose:
                print("跳过原因：%s" % exc, file=sys.stderr)
            return 0
        rv = read_remote_version()
        if parse_semver(rv) <= parse_semver(lv):
            if verbose:
                print("已是最新版本 v%s" % lv, file=sys.stderr)
            return 0
        try:
            if (root / ".git").exists():
                git_update(root, rv)
            else:
                zip_update(root, rv)
        except DirtyTree as exc:
            print("检测到本地改动，已跳过自动更新（未覆盖任何文件）")
            if verbose:
                print("跳过原因：%s" % exc, file=sys.stderr)
            return 0
        print("已更新至 v%s，下次调用使用新版" % rv)
        return 0
    except Exception as exc:  # 自动更新失败不阻断主流程
        if verbose:
            print("自动更新未完成：%s" % exc, file=sys.stderr)
        return 0


def cmd_check(root, verbose=False):
    if not is_public_install(root):
        print("非公开发布构建产物，不提供自动更新")
        return 1
    try:
        lv = local_version(root)
        rv = read_remote_version()
    except UpdateError as exc:
        print("检查失败：%s" % exc, file=sys.stderr)
        return 1
    if parse_semver(rv) > parse_semver(lv):
        print("发现新版本 v%s（当前 v%s）" % (rv, lv))
        return 10
    print("已是最新版本 v%s" % lv)
    return 0


def cmd_rollback(root, verbose=False):
    try:
        v = rollback(root)
    except UpdateError as exc:
        print("回滚失败：%s" % exc, file=sys.stderr)
        return 1
    print("已回滚至 v%s（被替换的版本已改名保留，未删除）" % v)
    return 0


def main(argv=None, root=None):
    ap = argparse.ArgumentParser(description="公开渠道安装的调用前自动更新器")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--auto", action="store_true", help="检查并在有新版时自动更新（失败静默）")
    g.add_argument("--check-only", action="store_true", help="只检查是否有新版（有则退出码 10）")
    g.add_argument("--rollback", action="store_true", help="用同级备份恢复上一版本")
    ap.add_argument("--verbose", action="store_true", help="打印诊断信息")
    args = ap.parse_args(argv)
    root = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    if args.check_only:
        return cmd_check(root, args.verbose)
    if args.rollback:
        return cmd_rollback(root, args.verbose)
    return cmd_auto(root, args.verbose)


if __name__ == "__main__":
    sys.exit(main())

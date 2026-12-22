#!/usr/bin/env python3
"""P0/P1 修复的回归测试（对应 2026-12-21 审查清单逐项的正反例）。"""
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
QC = ROOT / "scripts" / "qc_check.py"
HAS_DOCX = importlib.util.find_spec("docx") is not None


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if (ROOT / "scripts" / "build_public.py").exists():   # 发布包不含该脚本，相关用例自动跳过
    build_public = _load("build_public", "scripts/build_public.py")
else:
    build_public = None
qc_mod = _load("qc_check", "scripts/qc_check.py")
publish_check = _load("publish_check", "scripts/publish_check.py")
if HAS_DOCX:
    build_docx = _load("build_docx", "scripts/build_docx.py")
    sim_paginate = _load("sim_paginate", "scripts/sim_paginate.py")
else:  # 公共环境未装 python-docx 时，相关用例跳过
    build_docx = sim_paginate = None

CARD = """| {head} | 甲诉乙金融借款合同纠纷案 |
|---|---|
| 案号 | 某县人民法院（2024）浙0000民初0001号 |
| 裁判时间 | 2024年1月1日 |
| 基本事实 | 甲与乙签订借款合同，乙出具承诺书。 |
| 法院认为 | 「承诺书对责任性质约定不明确的，不构成共同债务人。」 |
| 裁判结果 | 驳回对乙按共同还款责任承担责任的请求。 |
| 其他备注 | 区分点：文本差异。 |
"""

BASE = """## 一、检索结论

### （一）争议焦点一：承诺书性质
**结论：应认定为保证。**
类案中，某县人民法院（2024）浙0000民初0001号（见案例一）认定约定不明不构成共同债务人。依《担保制度解释》第三十六条第三款，本案应认定为保证。

**综上，本案应按上述顺序审查。**

## 二、类案概要

### （一）争议焦点一：承诺书性质
**裁判要点**：约定不明不构成共同债务人。

""" + CARD.format(head="案例一") + """

## 四、其他说明

1. 测试用说明。
"""


def run_qc(md_text, extra=(), docx=None):
    with tempfile.TemporaryDirectory() as td:
        md = Path(td) / "r.md"
        md.write_text(md_text, encoding="utf-8")
        args = [sys.executable, str(QC), str(md)]
        if docx:
            args.append(str(docx))
        args += list(extra)
        r = subprocess.run(args, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


def ensure_mini_docx(dest):
    """优先用仓库自带 mini docx；发布包（SkillHub 包不含二进制）时用管线现场生成。"""
    packaged = ROOT / "examples" / "mini" / "report.docx"
    if packaged.exists():
        return packaged
    steps = [["scripts/build_docx.py", "examples/mini/report.md", str(dest)],
             ["scripts/postfix_cards.py", str(dest)],
             ["scripts/add_cover.py", str(dest), "examples/mini/meta.json"]]
    for step in steps:
        r = subprocess.run([sys.executable, *step], cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stdout + r.stderr)
    return Path(dest)


@unittest.skipUnless(HAS_DOCX, "需安装 python-docx")
class CleanTextTest(unittest.TestCase):
    def test_clean_text_never_mutates_symbols_or_quotes(self):
        for s in ["阿某·某某", "和／或", "A→B", '原告称"是"', "it's"]:
            self.assertEqual(build_docx.clean_text(s), s)

    def test_clean_text_strips_only_verify_tags(self):
        self.assertEqual(build_docx.clean_text("[北大法宝·已核实] 某案"), "某案")
        self.assertEqual(
            build_docx.clean_text("（引文所涉规范核验来源：北大法宝）正文"), "正文")


class QCTextRulesTest(unittest.TestCase):
    def test_forbidden_symbols_fail_outside_quote_row(self):
        code, out = run_qc(BASE.replace("应认定为保证。", "应认定为保证→驳回。"))
        self.assertEqual(code, 1, out)
        self.assertIn("禁用符号", out)
        code, out = run_qc(BASE.replace("应认定为保证。", "和／或"))
        self.assertEqual(code, 1, out)
        self.assertIn("禁用符号", out)

    def test_ascii_quote_fails(self):
        code, out = run_qc(BASE.replace("应认定为保证。", '应认定为"保证"。'))
        self.assertEqual(code, 1, out)
        self.assertIn("ASCII 直引号", out)

    def test_quote_row_is_exempt(self):
        md = BASE.replace("不构成共同债务人。」", "和／或 阿某·某某 系引用原文。」")
        code, out = run_qc(md)
        self.assertEqual(code, 0, out)

    def test_card_numbering_order_must_follow_document(self):
        md = (BASE.replace("（见案例一）", "（见案例一）（见案例二）")
              + "\n" + CARD.format(head="案例二"))
        # 把案例二提到案例一之前（正文与卡片同时调换顺序），编号乱序仍应报错
        i1, i2 = md.index("| 案例一 |"), md.index("| 案例二 |")
        block1, block2 = md[i1:i2], md[i2:]
        swapped = md[:i1] + block2.rstrip("\n") + "\n\n" + block1.rstrip("\n") + "\n"
        code, out = run_qc(swapped)
        self.assertEqual(code, 1, out)
        self.assertIn("出现顺序", out)

    def test_missing_card_number_fails(self):
        md = (BASE.replace("（见案例一）", "（见案例一）（见案例三）")
              .replace("| 案例一 |", "| 案例一 |", 1)
              + "\n" + CARD.format(head="案例三"))
        code, out = run_qc(md)
        self.assertEqual(code, 1, out)
        self.assertIn("出现顺序", out)

    def test_duplicate_card_number_fails(self):
        md = BASE.replace("## 四、其他说明", CARD.format(head="案例一") + "\n## 四、其他说明")
        code, out = run_qc(md)
        self.assertEqual(code, 1, out)
        self.assertIn("卡片编号重复", out)

    def test_reverse_section_number_must_follow_issue_count(self):
        mini = (ROOT / "examples" / "mini" / "report.md").read_text(encoding="utf-8")
        code, out = run_qc(mini)
        self.assertEqual(code, 0, out)                      # 2 争点 →（三）正确
        bad = mini.replace("### （三）反面案例", "### （五）反面案例")
        code, out = run_qc(bad)
        self.assertEqual(code, 1, out)
        self.assertIn("反面节序号应为（三）", out)

    def test_m0_missing_other_notes_fails(self):
        md = BASE.split("## 四、其他说明")[0]
        code, out = run_qc(md)
        self.assertEqual(code, 1, out)
        self.assertIn("其他说明", out)

    def test_m1_mode_skips_m0_only_checks(self):
        m1 = "## 内部评估\n\n检索关键词：承诺书、借新还旧。\n\n主流观点认为应认定为保证，有利不利比例约 7 比 3。\n"
        code, out = run_qc(m1)
        self.assertEqual(code, 1, out)          # 默认 m0：过程词/缺结论段/缺其他说明 → FAIL
        code, out = run_qc(m1, extra=["--mode", "m1"])
        self.assertEqual(code, 0, out)          # m1：跳过 M0 检查 → PASS


@unittest.skipUnless(HAS_DOCX, "需安装 python-docx")
class QCLegacyTableTest(unittest.TestCase):
    def _docx_with_four_col_tables(self, td):
        from docx import Document
        d = Document()
        d.add_table(rows=2, cols=4)
        d.add_table(rows=2, cols=4)
        p = Path(td) / "legacy.docx"
        d.save(str(p))
        return p

    def test_legacy_four_col_table_fails_without_flag(self):
        with tempfile.TemporaryDirectory() as td:
            docx = self._docx_with_four_col_tables(td)
            code, out = run_qc(BASE, docx=docx)
            self.assertEqual(code, 1, out)
            self.assertIn("旧版四列反面表", out)

    def test_legacy_four_col_table_allowed_with_flag(self):
        with tempfile.TemporaryDirectory() as td:
            docx = self._docx_with_four_col_tables(td)
            code, out = run_qc(BASE, extra=["--allow-legacy"], docx=docx)
            self.assertEqual(code, 0, out)
            self.assertIn("--allow-legacy", out)

    def test_docx_pipe_residue_fails(self):
        from docx import Document
        with tempfile.TemporaryDirectory() as td:
            d = Document()
            tb = d.add_table(rows=7, cols=2)
            tb.rows[0].cells[0].text = "案例一"
            tb.rows[1].cells[0].text = "案号"
            tb.rows[1].cells[1].text = "某法院（2024）浙0000民初0001号 | 残留"
            p = Path(td) / "pipe.docx"
            d.save(str(p))
            code, out = run_qc(BASE, docx=p)
            self.assertEqual(code, 1, out)
            self.assertIn("docx 残留", out)
            self.assertIn("|", out)


@unittest.skipUnless(HAS_DOCX, "需安装 python-docx")
class PostfixKeepNextTest(unittest.TestCase):
    def test_reverse_intro_gets_keep_with_next(self):
        from docx import Document
        with tempfile.TemporaryDirectory() as td:
            d = Document(str(ensure_mini_docx(Path(td) / "mini.docx")))
            hits = [p for p in d.paragraphs if "以下案例系本次检索发现的相反裁判" in p.text]
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0].paragraph_format.keep_with_next)
        heads = [p for p in d.paragraphs if "反面案例及其区分" in p.text]
        self.assertEqual(len(heads), 1)
        self.assertTrue(heads[0].paragraph_format.keep_with_next)


@unittest.skipUnless(HAS_DOCX, "需安装 python-docx")
class SimPaginateTest(unittest.TestCase):
    def _run(self, path):
        buf = io.StringIO()
        with redirect_stdout(buf):
            sim_paginate.main(str(path))
        return buf.getvalue()

    def test_explicit_page_break_starts_new_page(self):
        from docx import Document
        from docx.enum.text import WD_BREAK
        with tempfile.TemporaryDirectory() as td:
            d = Document()
            d.add_paragraph("第一页正文内容")
            pb = d.add_paragraph()
            pb.add_run().add_break(WD_BREAK.PAGE)
            d.add_paragraph("第二页正文内容")
            p = Path(td) / "two.docx"
            d.save(str(p))
            out = self._run(p)
            self.assertIn("pages: 2", out)

    def test_no_entry_is_counted_twice(self):
        with tempfile.TemporaryDirectory() as td:
            out = self._run(ensure_mini_docx(Path(td) / "mini.docx"))
        for line in out.splitlines():
            if line.startswith("P") and " :: " in line:
                entries = line.split(" :: ", 1)[1].replace(" ...", "").split("; ")
                entries = [e for e in entries if e != "空"]   # 空段落可重复出现
                self.assertEqual(len(entries), len(set(entries)), line)

    def test_metrics_read_from_docx(self):
        from docx import Document
        self.assertAlmostEqual(sim_paginate.CELL_W, 394.4)
        self.assertAlmostEqual(sim_paginate.PAD, 2.0)
        with tempfile.TemporaryDirectory() as td:
            d = Document(str(ensure_mini_docx(Path(td) / "mini.docx")))
        cards = [t for t in d.tables if len(t.columns) == 2]
        cols, mar = sim_paginate.table_metrics(cards[0])
        self.assertAlmostEqual(cols[0], 65.0, delta=0.2)       # 1300 twips
        self.assertAlmostEqual(cols[1], 405.2, delta=0.2)      # 8104 twips
        self.assertAlmostEqual(mar["top"], 1.0, delta=0.05)
        self.assertAlmostEqual(mar["bottom"], 1.0, delta=0.05)
        self.assertAlmostEqual(cols[1] - mar["left"] - mar["right"], 394.4, delta=0.2)


@unittest.skipUnless(build_public is not None, "发布包不含 build_public.py")
class BuildPublicTest(unittest.TestCase):
    def _mk(self, root, rel, text="x"):
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_collect_files_is_whitelist(self):
        with tempfile.TemporaryDirectory() as td:
            for rel in ["SKILL.md", "README.md", "CHANGELOG.md", "AUTHORS.md", "LICENSE",
                        ".gitignore", "references/a.md", "templates/t.md",
                        "scripts/qc_check.py", "tests/t.py", "examples/e.md", "assets/a.png",
                        "junk.txt", "secrets/voucher.pdf", "scripts/build_public.py",
                        "scripts/publish_check.local.txt", "notes/leak.md"]:
                self._mk(td, rel)
            got = {str(p) for p in build_public.collect_files(td)}
            for keep in ["SKILL.md", "references/a.md", "templates/t.md",
                         "scripts/qc_check.py", "tests/t.py", "examples/e.md", "assets/a.png"]:
                self.assertIn(keep, got)
            for drop in ["junk.txt", "secrets/voucher.pdf", "scripts/build_public.py",
                         "scripts/publish_check.local.txt", "notes/leak.md"]:
                self.assertNotIn(drop, got)

    def test_non_built_dir_is_never_cleared(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            keep = self._mk(out, "keep.txt", "别删我")
            with self.assertRaises(SystemExit):
                build_public.prepare_out_dir(out)
            self.assertTrue(keep.exists())
            # 哪怕长得像技能目录（有 SKILL.md / scripts/qc_check.py），没有构建标记也拒清空
            self._mk(out, "SKILL.md", "x")
            self._mk(out, "scripts/qc_check.py", "x")
            with self.assertRaises(SystemExit):
                build_public.prepare_out_dir(out, force=True, yes=True)
            self.assertTrue(keep.exists())

    def test_built_dir_requires_force_and_yes_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            self._mk(out, "SKILL.md", "x")
            self._mk(out, "old.txt", "old")
            self._mk(out, ".git/HEAD", "ref: refs/heads/main")
            self._mk(out, build_public.MARKER_NAME, '{"tool": "build_public.py"}')
            with self.assertRaises(SystemExit):
                build_public.prepare_out_dir(out)                    # 无 --force
            with mock.patch.object(sys, "stdin", io.StringIO("")):   # 非交互、无 --yes
                with self.assertRaises(SystemExit):
                    build_public.prepare_out_dir(out, force=True)
            self.assertTrue((out / "old.txt").exists())              # 两次被拒都没删东西
            build_public.prepare_out_dir(out, force=True, yes=True)
            self.assertFalse((out / "old.txt").exists())
            self.assertTrue((out / ".git" / "HEAD").exists())

    def test_public_channel_converts_frontmatter(self):
        raw = ("---\nname: 类案检索报告\ndescription: test desc\nversion: 1.5.0\n"
               "agent_created: true\n---\n\n# 正文\n")
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src"
            self._mk(src, "SKILL.md", raw)
            self._mk(src, "README.md", "x")
            out = Path(td) / "out"
            build_public.stage(src, out, "public")
            txt = (out / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("name: case-law-research-report", txt)
            self.assertIn("metadata:", txt)
            self.assertIn('  version: "1.5.0"', txt)
            self.assertIn("license: MIT", txt)
            self.assertIn('  agent_created: "true"\n---\n', txt)   # 结束分隔线必须在
            self.assertTrue(txt.startswith("---\n"))
            self.assertNotIn("\nversion: 1.5.0", txt)     # 顶层 version 已移入 metadata
            self.assertTrue(txt.endswith("# 正文\n"))
            self.assertTrue((out / build_public.MARKER_NAME).is_file())


class PublishCheckGitTest(unittest.TestCase):
    def test_git_log_failure_is_not_pass(self):
        script_src = ROOT / "scripts" / "publish_check.py"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            (root / ".git").mkdir(parents=True)
            (root / "scripts").mkdir(parents=True)
            (root / "scripts" / "publish_check.py").write_bytes(script_src.read_bytes())
            fakebin = Path(td) / "fakebin"
            fakebin.mkdir()
            git = fakebin / "git"
            git.write_text("#!/bin/sh\necho 'fatal: bad object' >&2\nexit 128\n", encoding="utf-8")
            git.chmod(0o755)
            env = dict(os.environ, PATH=str(fakebin) + os.pathsep + os.environ.get("PATH", ""))
            r = subprocess.run([sys.executable, str(root / "scripts" / "publish_check.py")],
                               capture_output=True, text=True, env=env)
            out = r.stdout + r.stderr
            self.assertEqual(r.returncode, 1, out)
            self.assertIn("git 历史扫描失败", out)

    def test_git_log_commit_headers_not_scanned_as_pii(self):
        script_src = ROOT / "scripts" / "publish_check.py"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "repo"
            (root / ".git").mkdir(parents=True)
            (root / "scripts").mkdir(parents=True)
            (root / "scripts" / "publish_check.py").write_bytes(script_src.read_bytes())
            fakebin = Path(td) / "fakebin"
            fakebin.mkdir()
            git = fakebin / "git"
            git.write_text(
                "#!/bin/sh\n"
                "echo 'commit 0123456789abcdef0123456789abcdef01234567'\n"
                "echo 'Author: Committer <committer@local>'\n"
                "echo 'Date: Mon Jan 1 00:00:00 2026 +0800'\n"
                "echo ''\n"
                "echo 'diff --git a/README.md b/README.md'\n"
                "echo '+++ b/README.md'\n"
                "echo '+hello world'\n"
                "exit 0\n", encoding="utf-8")
            git.chmod(0o755)
            env = dict(os.environ, PATH=str(fakebin) + os.pathsep + os.environ.get("PATH", ""))
            r = subprocess.run([sys.executable, str(root / "scripts" / "publish_check.py")],
                               capture_output=True, text=True, env=env)
            out = r.stdout + r.stderr
            self.assertEqual(r.returncode, 0, out)
            self.assertNotIn("✗", out)
            self.assertIn("发布前自检通过", out)


class PublishEmailPatternTest(unittest.TestCase):
    def test_email_pattern_ignores_decorator_attr_and_matches_real_email(self):
        pat = dict(publish_check.PII_PATTERNS)["邮箱"]
        self.assertIsNone(pat.search("+@unittest.skipUnless(importlib.util.find_spec(\"docx\"), \"x\")"))
        self.assertIsNotNone(pat.search("联系 " + "someone" + "@" + "school.edu.cn"))


class ChineseNumeralTest(unittest.TestCase):
    def test_cn_to_int(self):
        for text, n in {"一": 1, "十": 10, "十一": 11, "二十": 20,
                        "二十三": 23, "九十九": 99}.items():
            self.assertEqual(qc_mod.cn_to_int(text), n)
        self.assertIsNone(qc_mod.cn_to_int("十十"))
        self.assertIsNone(qc_mod.cn_to_int("二一"))

    def test_int_to_cn(self):
        self.assertEqual(qc_mod.int_to_cn(4), "四")
        self.assertEqual(qc_mod.int_to_cn(10), "十")
        self.assertEqual(qc_mod.int_to_cn(21), "二十一")
        self.assertEqual(qc_mod.int_to_cn(99), "九十九")

    def test_numbering_beyond_twenty(self):
        labels = ["案例" + qc_mod.int_to_cn(i) for i in range(1, 23)]
        self.assertEqual(qc_mod.check_numbering(labels, "案例"), [])


class PublishUsernameTest(unittest.TestCase):
    def test_username_boundary(self):
        self.assertFalse(publish_check.has_username("acct7xless and family", "acct7x"))
        self.assertTrue(publish_check.has_username("/" + "Users/acct7x/project", "acct7x"))
        self.assertTrue(publish_check.has_username("C:\\" + "Users\\acct7x\\app", "acct7x"))
        self.assertFalse(publish_check.has_username("acct7xless user", "acct7x"))


@unittest.skipUnless(HAS_DOCX, "需安装 python-docx")
class PostfixIdempotentTest(unittest.TestCase):
    def test_run_twice_does_not_duplicate_nodes(self):
        from docx import Document
        from docx.oxml.ns import qn
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "o.docx"
            subprocess.run([sys.executable, "scripts/build_docx.py", "examples/mini/report.md", str(out)],
                           cwd=ROOT, check=True, capture_output=True)
            subprocess.run([sys.executable, "scripts/postfix_cards.py", str(out)],
                           cwd=ROOT, check=True, capture_output=True)
            tags = ["w:shd", "w:cantSplit", "w:tblHeader", "w:tblLayout"]
            def counts():
                body = Document(str(out)).element.body
                return {t: len(body.findall(".//" + qn(t))) for t in tags}
            c1 = counts()
            subprocess.run([sys.executable, "scripts/postfix_cards.py", str(out)],
                           cwd=ROOT, check=True, capture_output=True)
            c2 = counts()
            self.assertEqual(c1, c2)
            self.assertTrue(all(v > 0 for v in c1.values()), c1)


@unittest.skipUnless(HAS_DOCX, "需安装 python-docx")
class AddCoverTest(unittest.TestCase):
    def test_empty_docx_and_repeat_refused(self):
        from docx import Document
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "empty.docx"
            Document().save(str(p))
            meta = {"plaintiff": "甲", "defendants": "乙", "cause": "测试纠纷案"}
            mp = Path(td) / "meta.json"
            mp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
            r = subprocess.run([sys.executable, "scripts/add_cover.py", str(p), str(mp)],
                               cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r2 = subprocess.run([sys.executable, "scripts/add_cover.py", str(p), str(mp)],
                                cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(r2.returncode, 0)
            self.assertIn("已有封面", (r2.stdout or "") + (r2.stderr or ""))


@unittest.skipUnless(HAS_DOCX, "需安装 python-docx")
class TuneLayoutTest(unittest.TestCase):
    def _mini(self, td):
        out = Path(td) / "mini.docx"
        steps = [["scripts/build_docx.py", "examples/mini/report.md", str(out)],
                 ["scripts/postfix_cards.py", str(out)],
                 ["scripts/add_cover.py", str(out), "examples/mini/meta.json"]]
        for s in steps:
            subprocess.run([sys.executable, *s], cwd=ROOT, check=True, capture_output=True)
        return out

    def test_expand_tighten_and_break_before(self):
        from docx import Document
        from docx.oxml.ns import qn
        with tempfile.TemporaryDirectory() as td:
            out = self._mini(td)
            r = subprocess.run([sys.executable, "scripts/tune_layout.py", str(out),
                                "--expand", "案例一", "--tighten-reverse", "--break-before", "案例二"],
                               cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            d = Document(str(out))
            cards = {t.rows[0].cells[0].text.strip(): t for t in d.tables if len(t.columns) == 2}
            t1 = cards["案例一"]
            self.assertAlmostEqual(t1.rows[1].cells[1].paragraphs[0].runs[0].font.size.pt, 12.0)
            self.assertAlmostEqual(
                t1.rows[1].cells[1].paragraphs[0].paragraph_format.line_spacing.pt, 18.0)
            self.assertAlmostEqual(t1.columns[0].width.twips, 1783, delta=2)
            self.assertAlmostEqual(t1.columns[1].width.twips, 7621, delta=2)
            tr = cards["反面案例一"]
            self.assertAlmostEqual(
                tr.rows[1].cells[1].paragraphs[0].paragraph_format.line_spacing.pt, 12.0)
            prev = cards["案例二"]._tbl.getprevious()
            self.assertEqual(prev.tag, qn("w:p"))
            self.assertTrue(prev.xpath('.//w:br[@w:type="page"]'))
            r2 = subprocess.run([sys.executable, "scripts/tune_layout.py", str(out),
                                 "--break-before", "案例二"],
                                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
            self.assertIn("already present", r2.stdout)
            body = Document(str(out)).element.body
            page_brs = [b for b in body.findall(".//" + qn("w:br")) if b.get(qn("w:type")) == "page"]
            self.assertEqual(len(page_brs), 2)        # 封面 1 个 + 案例二前 1 个
            rq = subprocess.run([sys.executable, "scripts/qc_check.py", "examples/mini/report.md", str(out)],
                                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(rq.returncode, 0, rq.stdout + rq.stderr)


if __name__ == "__main__":
    unittest.main()

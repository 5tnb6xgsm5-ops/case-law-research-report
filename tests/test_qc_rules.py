#!/usr/bin/env python3
"""核心规则正反例：从 SKILL.md / references 抽取，防止「文档要求什么，脚本漏什么」。"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QC = ROOT / "scripts" / "qc_check.py"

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


class QCRulesTest(unittest.TestCase):
    def test_baseline_pass(self):
        code, out = run_qc(BASE)
        self.assertEqual(code, 0, out)
        self.assertIn("card-evidence: SKIPPED", out)

    def test_unused_card_fails(self):
        code, out = run_qc(BASE + "\n" + CARD.format(head="案例二"))
        self.assertEqual(code, 1, out)
        self.assertIn("有卡未被结论引用", out)

    def test_missing_conclusion_fails(self):
        code, out = run_qc(BASE.replace("**结论：应认定为保证。**", "应认定为保证。"))
        self.assertEqual(code, 1, out)
        self.assertIn("缺「**结论：」", out)

    def test_missing_landing_fails(self):
        code, out = run_qc(BASE.replace("依《担保制度解释》第三十六条第三款，本案应认定为保证。", "本案亦应如此处理。"))
        self.assertEqual(code, 1, out)
        self.assertIn("落点", out)

    def test_court_reasoning_with_verify_mark_fails(self):
        code, out = run_qc(BASE.replace("不构成共同债务人。」", "不构成共同债务人。[北大法宝·已核实]」"))
        self.assertEqual(code, 1, out)
        self.assertIn("法院认为含核验标记", out)

    def test_strict_case_number_variants_fail(self):
        for case_no in ["(2024)浙0000民初1号", "〔2024〕浙0000民初1号", "（1999）浙0000民初1号"]:
            code, out = run_qc(BASE + "\n另见 " + case_no + "。", extra=["--strict-cards"])
            self.assertEqual(code, 1, "%s 应被 strict 拦截：%s" % (case_no, out))
        code, out = run_qc(BASE + "\n[公报案例·已核实]", extra=["--strict-cards"])
        self.assertEqual(code, 1, out)

    def test_default_non_strict_pass_and_discloses(self):
        code, out = run_qc(BASE)
        self.assertEqual(code, 0, out)
        self.assertIn("SKIPPED", out)

    @unittest.skipUnless(importlib.util.find_spec("docx"), "需安装 python-docx")
    def test_docx_tbl_overlap_fails(self):
        from docx import Document
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        with tempfile.TemporaryDirectory() as td:
            docx = Path(td) / "t.docx"
            subprocess.run([sys.executable, str(ROOT / "scripts" / "build_docx.py"),
                            str(ROOT / "examples" / "mini" / "report.md"), str(docx)],
                           check=True, capture_output=True)
            d = Document(str(docx))
            for tb in d.tables:
                el = OxmlElement("w:tblOverlap")
                el.set(qn("w:val"), "overlap")
                tb._tbl.tblPr.append(el)
            d.save(str(docx))
            code, out = run_qc((ROOT / "examples" / "mini" / "report.md").read_text(encoding="utf-8"), docx=docx)
            self.assertEqual(code, 1, out)
            self.assertIn("tblOverlap", out)


if __name__ == "__main__":
    unittest.main()

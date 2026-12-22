#!/usr/bin/env python3
"""开箱验收：示例 md → docx → 机检 应能独立跑通（验证公共环境可运行）。"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "mini"


@unittest.skipUnless(importlib.util.find_spec("docx"), "需安装 python-docx")
class PipelineSmokeTest(unittest.TestCase):
    def test_sample_builds_and_passes_qc(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.docx"
            steps = [
                ["scripts/build_docx.py", str(SAMPLE / "report.md"), str(out)],
                ["scripts/postfix_cards.py", str(out)],
                ["scripts/add_cover.py", str(out), str(SAMPLE / "meta.json")],
            ]
            for step in steps:
                r = subprocess.run([sys.executable, *step], cwd=ROOT,
                                   capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = subprocess.run([sys.executable, "scripts/qc_check.py",
                                str(SAMPLE / "report.md"), str(out)],
                               cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("QC: PASS", r.stdout)
            self.assertNotIn("[WARN]", r.stdout)  # mini 是干净示例，不应有任何 WARN

    @unittest.skipUnless((ROOT / "examples" / "sample" / "report.docx").exists(),
                         "发布包不含 sample 的二进制 docx 时跳过")
    def test_standard_sample_qc_clean(self):
        """标准示例（examples/sample）必须 QC PASS 且 0 WARN。"""
        r = subprocess.run([sys.executable, "scripts/qc_check.py",
                            str(ROOT / "examples" / "sample" / "report.md"),
                            str(ROOT / "examples" / "sample" / "report.docx")],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("QC: PASS", r.stdout)
        self.assertNotIn("[WARN]", r.stdout)
        self.assertIn("cards=11 reverse=2", r.stdout)


if __name__ == "__main__":
    unittest.main()

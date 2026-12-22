#!/usr/bin/env python3
import hashlib
import importlib.util
import json
import os
import tempfile
import sys
import unittest

sys.dont_write_bytecode = True  # 防止 import qc_check 时在 scripts/ 下生成 .pyc
from datetime import datetime
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "scripts" / "qc_check.py"
spec = importlib.util.spec_from_file_location("qc_check", MODULE)
qc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qc)


def _requires_gate():
    """依赖可选扩展 card_output_gate.py 的测试；未安装该扩展时跳过。"""
    return unittest.skipUnless(
        qc.resolve_card_gate(), "需可选的 card_output_gate.py（设置 TIANTONG_CARD_GATE）")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class CardEvidenceQCTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.evidence = self.root / "card-evidence"
        self.evidence.mkdir()
        self.today = datetime.now().date().isoformat()
        self.snapshot = "a" * 64
        self.report_text = "Draft\n保证人不知道借新还旧时不承担责任 [card:2023-16-2-104-001-h1@v1]"
        self.report = self.root / "report.md"
        self.report.write_text(self.report_text, encoding="utf-8")
        self.claim = {"claim_id": "c1", "text": "保证人不知道借新还旧时不承担责任",
                      "card_id": "2023-16-2-104-001-h1", "case_no": "2023-16-2-104-001",
                      "verification_id": "v1"}
        self.case_file = self.evidence / "case.pdf"
        self.case_file.write_bytes(b"official case")
        self.record = {
            "verification_id": "v1", "card_id": "2023-16-2-104-001-h1",
            "case_no": "2023-16-2-104-001", "court_case_no": "（2023）沪01民终1号",
            "case_title": "方某诉上海某集团有限公司保证合同纠纷案",
            "authority_source": "官方PDF", "locator": "要旨第1段", "checked_at": self.today,
            "reviewer_role": "independent", "evidence_path": "case.pdf",
            "evidence_sha256": hashlib.sha256(self.case_file.read_bytes()).hexdigest(), "result": "pass",
            "level": "proposition_verified", "card_status": "verified", "validity": "有效",
            "snapshot_sha256": self.snapshot, "session_id": "s1", "flow_id": "f1",
            "proposition_consistency": {"status": "pass"},
            "facts_outcome_match": {"status": "pass"}, "sibling_branch": {"status": "pass"},
            "subsequent_status": {"status": "pass"}, "current_law": {"status": "pass"},
        }
        (self.evidence / "card-verification.jsonl").write_text(
            json.dumps(self.record, ensure_ascii=False) + "\n", encoding="utf-8")
        self.receipt = {
            "session_id": "s1", "flow_id": "f1", "actual_capabilities": ["card_search"],
            "calls": [{"query": {"words": ["借新还旧"]}, "started_at": self.today,
                       "ended_at": self.today, "exit_code": 0}],
            "snapshot": {"sha256": self.snapshot}, "event_log_path": "events.jsonl",
        }
        (self.evidence / "card-receipt.json").write_text(json.dumps(self.receipt), encoding="utf-8")
        event = {"session_id": "s1", "flow_id": "f1", "actual_capability": "card_search",
                 "exit_code": 0, "event_valid": True, "snapshot": {"sha256": self.snapshot},
                 "query": {"words": ["借新还旧"]}, "started_at": self.today, "ended_at": self.today}
        (self.evidence / "events.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def manifest(self, stage="draft"):
        result = {
            "answer_path": str(self.report), "stage": stage, "card_usage": "used",
            "render_mode": "freeform", "author_id": "worker-a", "claims": [self.claim],
            "session_id": "s1", "flow_id": "f1", "snapshot": {"sha256": self.snapshot},
            "precedence": {"manifest_created_at": "2026-12-19T08:00:00",
                           "answer_rendered_at": "2026-12-19T08:00:01",
                           "session_id": "s1", "flow_id": "f1"},
            "source_coverage": {"answer_sha256": sha(self.report_text), "mode": "independent_full",
                                "status": "complete", "unmapped_claims": 0, "unknown_source": 0,
                                "outside_evidence_pack": 0, "reviewer_id": "verifier-b",
                                "reviewed_at": self.today},
        }
        if stage == "draft":
            result.update({"draft_unissued": True, "draft_label": "Draft"})
        return result

    def save_manifest(self, manifest):
        path = self.evidence / "answer_manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        mtime = self.report.stat().st_mtime
        os.utime(path, (mtime - 1, mtime - 1))
        return path

    def test_no_cards_needs_no_evidence(self):
        self.assertEqual(qc.check_card_evidence("纯法条报告", None), [])

    def test_case_numbers_without_evidence_pass_by_default(self):
        text = "类案中，某县人民法院（2024）浙0000民初1号（见案例一）认定……"
        self.assertEqual(qc.check_card_evidence(text, None), [])
        self.assertTrue(qc.check_card_evidence(text, None, strict=True))

    def test_card_marker_without_evidence_fails(self):
        errors = qc.check_card_evidence("[card:x@v1]", None)
        self.assertTrue(errors)

    @_requires_gate()
    def test_valid_internal_draft_passes(self):
        self.save_manifest(self.manifest())
        self.assertEqual(qc.check_card_evidence(self.report_text, self.evidence, self.report, "draft"), [])

    @_requires_gate()
    def test_missing_matching_event_fails(self):
        self.save_manifest(self.manifest())
        (self.evidence / "events.jsonl").write_text("", encoding="utf-8")
        errors = qc.check_card_evidence(self.report_text, self.evidence, self.report, "draft")
        self.assertTrue(any("有效 card_search" in e for e in errors))

    @_requires_gate()
    def test_external_without_signoff_fails(self):
        (self.evidence / "answer_manifest.json").write_text(
            json.dumps(self.manifest(stage="external"), ensure_ascii=False), encoding="utf-8")
        errors = qc.check_card_evidence(self.report_text, self.evidence, self.report, "external")
        self.assertTrue(any("responsible_signoff" in e for e in errors))

    @_requires_gate()
    def test_other_report_cannot_reuse_evidence_pack(self):
        self.save_manifest(self.manifest())
        errors = qc.check_card_evidence("[card:other@fake]", self.evidence, self.report, "draft")
        self.assertTrue(any("字节不一致" in e for e in errors))

    @_requires_gate()
    def test_manifest_stage_cannot_be_self_reported(self):
        self.save_manifest(self.manifest(stage="draft"))
        errors = qc.check_card_evidence(self.report_text, self.evidence, self.report, "external")
        self.assertTrue(any("stage 不一致" in e for e in errors))

    @_requires_gate()
    def test_receipt_and_manifest_snapshots_must_match(self):
        self.receipt["snapshot"]["sha256"] = "b" * 64
        (self.evidence / "card-receipt.json").write_text(json.dumps(self.receipt), encoding="utf-8")
        self.save_manifest(self.manifest())
        errors = qc.check_card_evidence(self.report_text, self.evidence, self.report, "draft")
        self.assertTrue(any("快照不一致" in e for e in errors))

    @_requires_gate()
    @_requires_gate()
    def test_not_applicable_external_still_requires_signoff(self):
        text = "Draft\n未使用争点卡的纯法条分析"
        self.report.write_text(text, encoding="utf-8")
        manifest = self.manifest(stage="external")
        manifest.pop("responsible_signoff", None)
        manifest.update({"card_usage": "not_applicable", "reason": "未使用争点卡", "claims": []})
        self.save_manifest(manifest)
        errors = qc.check_card_evidence(text, self.evidence, self.report, "external")
        self.assertTrue(any("responsible_signoff" in e for e in errors))

    def test_not_applicable_cannot_skip_caller_stage(self):
        manifest = self.manifest()
        manifest.update({"card_usage": "not_applicable", "reason": "未使用争点卡", "claims": []})
        self.save_manifest(manifest)
        errors = qc.check_card_evidence(self.report_text, self.evidence, self.report, None)
        self.assertTrue(any("--stage" in e for e in errors))

    def test_unmarked_case_proposition_needs_evidence_in_staged_flow(self):
        errors = qc.check_card_evidence("（2023）沪01民终1号已确立规则 [入库案例·已核实]",
                                        None, stage="external", strict=True)
        self.assertTrue(errors)

    @_requires_gate()
    def test_duplicate_calls_cannot_reuse_one_event(self):
        self.receipt["calls"] = [self.receipt["calls"][0], dict(self.receipt["calls"][0])]
        (self.evidence / "card-receipt.json").write_text(json.dumps(self.receipt), encoding="utf-8")
        self.save_manifest(self.manifest())
        errors = qc.check_card_evidence(self.report_text, self.evidence, self.report, "draft")
        self.assertTrue(any("唯一匹配" in e for e in errors))

    @_requires_gate()
    def test_not_applicable_external_docx_is_also_signed(self):
        from docx import Document
        text = "未使用争点卡的纯法条分析"
        self.report.write_text(text, encoding="utf-8")
        docx_path = self.root / "report.docx"
        document = Document()
        document.add_paragraph(text)
        document.save(docx_path)
        manifest = self.manifest(stage="external")
        manifest.update({"card_usage": "not_applicable", "reason": "未使用争点卡", "claims": []})
        manifest["responsible_signoff"] = {"signed": True, "signer_id": "signer-legal",
                                           "signed_at": self.today, "answer_sha256": sha(text)}
        self.save_manifest(manifest)
        errors = qc.check_card_evidence(text, self.evidence, self.report, "external", docx_path)
        self.assertTrue(any("DOCX" in e for e in errors))
        manifest["responsible_signoff"]["docx_sha256"] = hashlib.sha256(docx_path.read_bytes()).hexdigest()
        self.save_manifest(manifest)
        self.assertEqual(qc.check_card_evidence(text, self.evidence, self.report, "external", docx_path), [])

    def test_not_applicable_only_needs_manifest_and_reason(self):
        # not_applicable：不建 verification/receipt，但 manifest 仍须满足 draft 的基本字段
        (self.evidence / "card-verification.jsonl").unlink()
        (self.evidence / "card-receipt.json").unlink()
        text = "Draft\n未使用争点卡的纯法条分析"
        self.report.write_text(text, encoding="utf-8")
        manifest = self.manifest()
        manifest.update({"card_usage": "not_applicable", "reason": "未使用争点卡", "claims": []})
        self.save_manifest(manifest)
        self.assertEqual(qc.check_card_evidence(text, self.evidence, self.report, "draft"), [])


if __name__ == "__main__":
    unittest.main()

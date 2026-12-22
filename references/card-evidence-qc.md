# 争点卡证据 QC

仅当上游使用争点卡时启用。本 skill 无内置检索工具；上游检索/核验流水线负责卡片检索与命题核验。

## 随报告附带的证据文件

在报告同目录或工作目录的 `card-evidence/` 下准备：

- `answer_manifest.json`：stage、claims、snapshot、render_mode、source_coverage。
- `card-verification.jsonl`：逐命题核验记录。
- `card-receipt.json`：session_id、flow_id、actual_capabilities、calls、snapshot、event_log_path。
- 事件日志 JSONL：与 receipt 同 session/flow/snapshot 的有效 card_search 调用。
- M0：responsible_signoff 绑定当前成稿 SHA-256。
- M1：draft_unissued=true，且报告含 Draft/内部审核标识。

未使用争点卡时，manifest 写 `card_usage=not_applicable` 和理由，不强制建立上述记录。

> 可选扩展：机检依赖 `card_output_gate.py` / `card_receipt_check.py`（可用环境变量 `TIANTONG_CARD_GATE`、`TIANTONG_CARD_RECEIPT_CHECK` 指定路径，或放 `scripts/` 同目录（与 qc_check.py 同目录）；变量名沿用上游接口约定，不代表与天同官方有关联）。未使用争点卡流水线时不需要它们，常规 QC 不受影响。

## 机检

```bash
python3 scripts/qc_check.py report.md out.docx --card-evidence card-evidence/ --stage draft
# M0 正式对外改为 --stage external；stage 由调用方指定，不信任 manifest 自报
```

证据目录存在或报告含 `[card:` 标记时，qc 必须找到并解析上述文件。缺文件、无有效检索事件、verification 缺项、自由文本未做全量来源覆盖、M0 未签发或 M1 未标 Draft，均为 FAIL。

该检查不替代原有七要素、生效/未撤销/无风险三查、全文通读和 DOCX 版式检查。

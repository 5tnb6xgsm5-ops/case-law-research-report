# mini 示例：当前规范的最小可复现样例（全部虚构）

- 2 争点、2 张类案卡、1 张反面案例卡（七要素两列卡），全部人物、法院、案号、金额、引文均为虚构，不含任何真实案件信息。
- 这是默认 Showcase 与冒烟测试夹具；`qc_check.py` 应输出 `QC: PASS` 且无程序性备注/旧版反面表 WARN。
- `examples/sample/` 是标准完整示例（定稿版式：11 张类案卡＋2 张反面七要素卡）。

复现（在 skill 根目录执行，输出文件写到当前目录）：

```bash
python3 scripts/build_docx.py examples/mini/report.md out.docx
python3 scripts/postfix_cards.py out.docx
python3 scripts/add_cover.py out.docx examples/mini/meta.json
python3 scripts/qc_check.py examples/mini/report.md out.docx
python3 scripts/sim_paginate.py out.docx
```

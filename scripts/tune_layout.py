#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""手工版式微调（默认管线之外的定点调整，可重复执行、幂等）。

用法：
  python3 scripts/tune_layout.py out.docx --list
  python3 scripts/tune_layout.py out.docx --expand 案例五
  python3 scripts/tune_layout.py out.docx --tighten-reverse
  python3 scripts/tune_layout.py out.docx --break-before 案例十一
  # 可叠加多个操作：--expand 案例五 --tighten-reverse --break-before 案例十一

规则（references/03-layout.md §二 / §九）：
  --expand 卡片名       整卡放大：全卡 12pt 仿宋、18pt 固定行距、上下单元格边距 2pt、
                        首列 1783 / 正文列 7621 twips；全卡统一（行距≥1.4 倍）。
  --tighten-reverse    反面卡压紧：行距 12pt 固定、上下单元格边距 0（字号仍 8.5pt，1.41 倍）。
  --break-before 卡片名 在指定卡片前插入分页符（1pt 空段承载；已有分页符则跳过）。
每次改完请重跑 qc_check.py 与 sim_paginate.py，并在 WPS/Word 实看改动页与最后两页。
"""
import argparse
import sys

from docx import Document
from docx.enum.text import WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Twips
from docx.text.paragraph import Paragraph


def card_name(tb):
    return tb.rows[0].cells[0].text.strip() if tb.rows else ""


def find_card(doc, name):
    for tb in doc.tables:
        if card_name(tb) == name:
            return tb
    names = "、".join(n for n in (card_name(t) for t in doc.tables) if n)
    raise SystemExit("未找到卡片：%s（现有卡片：%s）" % (name, names))


def set_cell_margins_tb(tb, top_twips=None, bottom_twips=None):
    """设置表格级上下单元格边距（twips），已有节点就改值，不追加重复节点。"""
    tblPr = tb._tbl.tblPr
    tcm = tblPr.find(qn("w:tblCellMar"))
    if tcm is None:
        tcm = OxmlElement("w:tblCellMar")
        tblPr.append(tcm)
    for side, val in (("top", top_twips), ("bottom", bottom_twips)):
        if val is None:
            continue
        el = tcm.find(qn("w:" + side))
        if el is None:
            el = OxmlElement("w:" + side)
            tcm.append(el)
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")


def expand_card(doc, name, font_pt=12.0, line_pt=18.0, margin_tb_twips=40,
                col0_twips=1783, col1_twips=7621):
    """整卡放大：字号、行距、单元格上下边距、两列列宽全卡统一。"""
    tb = find_card(doc, name)
    if len(tb.columns) != 2:
        raise SystemExit("%s 不是两列案例卡，不能整卡放大" % name)
    for row in tb.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                pf = p.paragraph_format
                pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                pf.line_spacing = Pt(line_pt)
                pf.space_before = Pt(0)
                pf.space_after = Pt(0)
                for r in p.runs:
                    r.font.size = Pt(font_pt)
    set_cell_margins_tb(tb, margin_tb_twips, margin_tb_twips)
    for i, tw in enumerate((Twips(col0_twips), Twips(col1_twips))):
        for cell in tb.columns[i].cells:
            cell.width = tw
        tb.columns[i].width = tw
    print("expanded: %s (font %.1fpt / line %.1fpt / col %d:%d twips)"
          % (name, font_pt, line_pt, col0_twips, col1_twips))


def tighten_reverse(doc, line_pt=12.0):
    """反面卡压紧：行距 12pt 固定、上下单元格边距 0（字号不动）。"""
    n = 0
    for tb in doc.tables:
        if card_name(tb).startswith("反面案例"):
            for row in tb.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        pf = p.paragraph_format
                        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
                        pf.line_spacing = Pt(line_pt)
            set_cell_margins_tb(tb, 0, 0)
            n += 1
    print("tightened reverse:", n)
    return n


def para_has_page_break(p):
    return bool(p._p.xpath('.//w:br[@w:type="page"]'))


def break_before(doc, name):
    """在指定卡片表前插入分页符（1pt 空段承载）；已有则跳过。"""
    tb = find_card(doc, name)
    tbl_el = tb._tbl
    prev = tbl_el.getprevious()
    if prev is not None and prev.tag == qn("w:p") and para_has_page_break(Paragraph(prev, tb._parent)):
        print("break-before: already present before", name)
        return False
    pel = OxmlElement("w:p")
    tbl_el.addprevious(pel)
    p = Paragraph(pel, tb._parent)
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(1)
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    p.add_run().add_break(WD_BREAK.PAGE)
    print("break-before: inserted before", name)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="类案检索报告 docx 手工版式微调")
    ap.add_argument("docx")
    ap.add_argument("--list", action="store_true", help="列出全部卡片表标题")
    ap.add_argument("--expand", action="append", default=[], metavar="卡片名",
                    help="整卡放大（可多次）")
    ap.add_argument("--expand-font", type=float, default=12.0)
    ap.add_argument("--expand-line", type=float, default=18.0)
    ap.add_argument("--expand-margin-tb", type=int, default=40, help="上下单元格边距，twips（默认 40＝2pt）")
    ap.add_argument("--expand-col0", type=int, default=1783, help="首列宽 twips")
    ap.add_argument("--expand-col1", type=int, default=7621, help="正文列宽 twips")
    ap.add_argument("--tighten-reverse", action="store_true", help="反面案例卡压紧（12pt / 边距 0）")
    ap.add_argument("--break-before", action="append", default=[], metavar="卡片名",
                    help="在指定卡片前插分页符（可多次）")
    args = ap.parse_args(argv)

    doc = Document(args.docx)
    if args.list:
        for tb in doc.tables:
            nm = card_name(tb)
            if nm:
                print(nm)
    if not (args.expand or args.tighten_reverse or args.break_before):
        if not args.list:
            ap.print_help()
            return 2
        return 0
    for nm in args.expand:
        expand_card(doc, nm, args.expand_font, args.expand_line,
                    args.expand_margin_tb, args.expand_col0, args.expand_col1)
    if args.tighten_reverse:
        tighten_reverse(doc)
    for nm in args.break_before:
        break_before(doc, nm)
    doc.save(args.docx)
    return 0


if __name__ == "__main__":
    sys.exit(main())

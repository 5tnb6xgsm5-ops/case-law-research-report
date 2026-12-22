# -*- coding: utf-8 -*-
"""按版式规则粗略模拟分页，用于发现 keepNext 造成的页底大空白，指导版式参数。

用法：python3 scripts/sim_paginate.py report.docx [report.docx 为 md→docx 的产物]
说明：仅作预警，实际分页以 WPS / Word 打开为准。
页面可用高/宽从 DOCX 的页面设置读取；卡片列宽与单元格边距从每张表的
tblGrid / tblCellMar 读取（缺省 8104twips 内容宽 ≈ 394.4pt、上下边距合计 2pt）。
同名环境变量（PAGE_H / BODY_W / CELL_W / LS / TFS / TLS / BFS / PAD）可覆盖默认值。
显式分页符（w:br[@w:type="page"]）会被识别为换页。
"""
import os, sys, unicodedata
from docx import Document
from docx.oxml.ns import qn

ENV = lambda k, d: float(os.environ.get(k, d))
PAGE_H = ENV('PAGE_H', 751.7)
BODY_W = ENV('BODY_W', 475.3)
CELL_W = ENV('CELL_W', 394.4)   # 正文列内容宽（8104twips − 左右单元格边距 2×108twips）
LS = ENV('LS', 21.0)
TFS = ENV('TFS', 8.5)
TLS = ENV('TLS', 13.0)
BFS = ENV('BFS', 12.0)
PAD = ENV('PAD', 2.0)           # 单元格上下边距合计（2×20twips = 2pt）

def w(ch, fs):
    ea = unicodedata.east_asian_width(ch)
    if ea in ('W','F','A','N'):
        return fs * (1.0 if (ea in 'WF' or ord(ch)>0x2e7f) else 0.55)
    return fs*0.55

def wrap_lines(text, width_pt, fs):
    lines, cur = 0, 0.0
    for para in text.split("\n"):
        cur = 0.0; lines += 1
        for ch in para:
            cw = w(ch, fs)
            if cur + cw > width_pt + 0.01:
                lines += 1; cur = cw
            else:
                cur += cw
    return max(1, lines)

def cell_h(text, fs=TFS, line=TLS, width=CELL_W, pad=PAD):
    return wrap_lines(text, width, fs) * line + pad

def table_metrics(tb):
    """读 DOCX 实际列宽与单元格边距（twips→pt）；缺失时回落默认值。"""
    grid = tb._tbl.find(qn('w:tblGrid'))
    gws = []
    if grid is not None:
        for gc in grid.findall(qn('w:gridCol')):
            wv = gc.get(qn('w:w'))
            gws.append(int(wv) / 20.0 if wv else None)
    cols = []
    for i, col in enumerate(tb.columns):
        pt = col.width.pt if col.width is not None else None
        if pt is None and i < len(gws):
            pt = gws[i]
        cols.append(pt if pt is not None else CELL_W + 10.8)
    mar = {'top': 0.0, 'bottom': 0.0, 'left': 5.4, 'right': 5.4}  # 左右默认 108 twips
    tblPr = tb._tbl.tblPr
    tcm = tblPr.find(qn('w:tblCellMar')) if tblPr is not None else None
    if tcm is not None:
        for side in ('top', 'bottom', 'left', 'right'):
            el = tcm.find(qn('w:' + side))
            if el is not None:
                wv = el.get(qn('w:w'))
                if wv is not None and el.get(qn('w:type')) in (None, 'dxa'):
                    mar[side] = int(wv) / 20.0
    return cols, mar

def card_height(tb):
    if len(tb.columns) != 2: return None
    cols, mar = table_metrics(tb)
    pad = mar['top'] + mar['bottom']
    left = max(1.0, cols[0] - mar['left'] - mar['right'])
    right = max(1.0, cols[1] - mar['left'] - mar['right'])
    h = 0
    for r in tb.rows:
        l = cell_h(r.cells[0].text, width=left, pad=pad)
        rr = cell_h(r.cells[1].text, width=right, pad=pad)
        h += max(l, rr)
    return h

def is_card(tb):
    import re
    return len(tb.columns)==2 and re.match(r"^(?:反面)?案例", tb.rows[0].cells[0].text.strip() or "") is not None

def para_h(p, body_w=None):
    t = p.text.strip()
    if not t: return 8
    # 标题行
    runs_h = max((r.font.size.pt if r.font.size else BFS) for r in p.runs) if p.runs else BFS
    fs = runs_h
    # 行距（exact）
    ls = p.paragraph_format.line_spacing
    ls = ls.pt if hasattr(ls,'pt') else LS
    n = wrap_lines(t, body_w or BODY_W, fs)
    h = n*ls + (p.paragraph_format.space_before.pt if p.paragraph_format.space_before else 0) \
        + (p.paragraph_format.space_after.pt if p.paragraph_format.space_after else 0)
    return h

def main(path):
    d = Document(path)
    # 按文档顺序遍历 body 元素
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    s0 = d.sections[0]
    page_h = (s0.page_height.pt - s0.top_margin.pt - s0.bottom_margin.pt) if s0.page_height else PAGE_H
    body_w = (s0.page_width.pt - s0.left_margin.pt - s0.right_margin.pt) if s0.page_width else BODY_W
    body = d.element.body
    items = []
    ti = 0
    for child in body.iterchildren():
        if child.tag == qn('w:p'):
            items.append(('p', Paragraph(child, d)))
        elif child.tag == qn('w:tbl'):
            items.append(('t', d.tables[ti])); ti += 1
    pages = 1; used = 0.0; log = [[]]
    def skip(v, label):
        nonlocal pages, used, log
        h = v
        if used + h > page_h + 0.01:
            pages += 1; used = 0.0; log.append([])
        log[-1].append((label, round(h)))
        used += h
    def page_break():
        nonlocal pages, used, log
        if log[-1] or used > 0.01:
            pages += 1; used = 0.0; log.append([])
    def has_break(p):
        return bool(p._p.xpath('.//w:br[@w:type="page"]'))
    def collect_chain(i):
        """从 i 起收集 keepNext 链（段落 + 紧随其后的卡片表），返回 (高度, 标签, 下一个待处理下标)。"""
        j = i; unit = 0.0; labels = []; last = i - 1
        while j < len(items) and items[j][0] == 'p':
            pp = items[j][1]; tt = pp.text.strip()
            if not tt: break
            unit += para_h(pp, body_w); labels.append(tt[:14]); last = j
            if not pp.paragraph_format.keep_with_next: break
            j += 1
        next_i = last + 1
        if next_i == j and j < len(items) and items[j][0] == 't' and is_card(items[j][1]):
            tb = items[j][1]; unit += card_height(tb)
            labels.append("TABLE:" + tb.rows[0].cells[0].text.strip()); next_i = j + 1
        return unit, labels, next_i
    i = 0
    while i < len(items):
        kind, obj = items[i]
        if kind == 'p':
            p = obj; t = p.text.strip()
            if has_break(p):
                page_break()
                if not t:
                    i += 1; continue
            if not t:
                skip(8, "空"); i += 1; continue
            if p.paragraph_format.keep_with_next:
                unit, labels, next_i = collect_chain(i)
                skip(unit, " | ".join(labels)); i = next_i; continue
            skip(para_h(p, body_w), t[:16]); i += 1
        else:
            tb = obj
            if is_card(tb):
                ch = card_height(tb); skip(ch, "TABLE:"+tb.rows[0].cells[0].text.strip()); i += 1
            else:
                # 4列表：逐行可断
                cols, mar = table_metrics(tb)
                pad = mar['top'] + mar['bottom']
                for r in tb.rows:
                    h = max(cell_h(r.cells[c].text,
                                   width=max(1.0, cols[c] - mar['left'] - mar['right']),
                                   pad=pad) for c in range(len(r.cells)))
                    skip(h, "ROW")
                i += 1
    print("pages:", pages)
    for k, entries in enumerate(log, 1):
        blank = page_h - sum(h for _,h in entries)
        print(f"P{k:>2} blank={blank:6.1f}pt ({blank/page_h*100:4.0f}%) :: " + "; ".join(l for l,_ in entries[:6]) + (" ..." if len(entries)>6 else ""))

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("用法：python3 scripts/sim_paginate.py <report.docx>")
        sys.exit(2)
    main(sys.argv[1])

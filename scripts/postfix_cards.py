# -*- coding: utf-8 -*-
"""把本 skill 体例的两列表格（案例卡片）调成：窄左列 + 宽右列、首行浅蓝底居中、垂直居中。"""
import sys, re
from docx import Document
from docx.shared import Cm, Pt, Twips
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

LABELS = {"案例一","案例二","案例三","案例四","案例五","案例六","案例七","案例八",
          "案例九","案例十","案例十一","案例十二","案例十三","案例十四","案例十五",
          "案号","裁判时间","基本事实","法院认为","裁判结果","其他备注"}

def shade(cell, color="DCE6F1"):
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn('w:shd')):
        tcPr.remove(old)
    shd = OxmlElement('w:shd'); shd.set(qn('w:val'),'clear'); shd.set(qn('w:color'),'auto'); shd.set(qn('w:fill'),color)
    tcPr.append(shd)

def _ensure(parent, tag):
    el = parent.find(qn(tag))
    if el is None:
        el = OxmlElement(tag); parent.append(el)
    return el

def set_fixed_layout(tblPr):
    el = _ensure(tblPr, 'w:tblLayout')
    el.set(qn('w:type'), 'fixed')

def unfloat(tb):
    """清除 WPS 拖动/文字环绕留下的绝对定位，恢复内联居中。"""
    tblPr = tb._tbl.tblPr
    for tag in ("w:tblpPr", "w:tblOverlap"):
        el = tblPr.find(qn(tag))
        if el is not None:
            tblPr.remove(el)
    if tblPr.find(qn("w:jc")) is None:
        jc = OxmlElement("w:jc"); jc.set(qn("w:val"), "center")
        ref = tblPr.find(qn("w:tblW"))
        if ref is not None: ref.addnext(jc)
        else: tblPr.insert(0, jc)

def keep_rows(tb, whole=True):
    """行内不断页（cantSplit）；whole=True 时整表不跨页（所有行含末行都加 keepNext）。
    表头行加 tblHeader；节点均先查后补，重复执行不叠加。"""
    for row in tb.rows:
        trPr = row._tr.get_or_add_trPr()
        if trPr.find(qn('w:cantSplit')) is None:
            trPr.append(OxmlElement('w:cantSplit'))
    if whole:
        for row in tb.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True
    # 表头跨页重复（反面长表用）
    hdr = tb.rows[0]._tr.get_or_add_trPr()
    if hdr.find(qn('w:tblHeader')) is None:
        hdr.append(OxmlElement('w:tblHeader'))

def keep_headings(doc):
    import re
    paras = doc.paragraphs
    for i, p in enumerate(paras):
        t = p.text.strip()
        if t.startswith("裁判要点") or re.match(r"^（[一二三四五六七八九十]+）", t):
            p.paragraph_format.keep_with_next = True
            # 反面部分：标题后的首个非空「引言」段也须 keepNext（标题→引言→首卡联动）
            if re.match(r"^（[一二三四五六七八九十]+）反面案例", t):
                for q in paras[i + 1:]:
                    if q.text.strip():
                        q.paragraph_format.keep_with_next = True
                        break

def fix(path):
    d = Document(path)
    n = 0
    for tb in d.tables:
        unfloat(tb)
        # 兼容旧稿：四列「反面案例及其区分」对照表（新稿已改为七要素两列反面案例卡）
        if len(tb.columns) == 4 and tb.rows[0].cells[0].text.strip() == "案号":
            tblPr = tb._tbl.tblPr
            set_fixed_layout(tblPr)
            tb.autofit = False
            tb.alignment = WD_TABLE_ALIGNMENT.CENTER
            widths = (Cm(2.7), Cm(2.9), Cm(6.1), Cm(4.9))
            for i, w in enumerate(widths):
                for cell in tb.columns[i].cells:
                    cell.width = w
                tb.columns[i].width = w
            for row in tb.rows:
                for cell in row.cells:
                    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                    for p in cell.paragraphs:
                        p.paragraph_format.space_before = Pt(0)
                        p.paragraph_format.space_after = Pt(0)
            keep_rows(tb, whole=False)
            for c in tb.rows[0].cells:
                shade(c)
                for p in c.paragraphs:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for r in p.runs: r.bold = True
            n += 1
            continue
        if len(tb.columns) != 2: continue
        first = tb.rows[0].cells[0].text.strip()
        if first not in LABELS and not re.match(r"^(?:反面)?案例[一二三四五六七八九十]+$", first): continue
        n += 1
        # fixed layout
        tblPr = tb._tbl.tblPr
        set_fixed_layout(tblPr)
        tb.autofit = False
        tb.alignment = WD_TABLE_ALIGNMENT.CENTER
        left, right = Twips(1300), Twips(8104)
        # 默认行距/边距（2026-12-16）：8.5pt + 13pt固定行距 + 上下1pt
        tcm = tblPr.find(qn("w:tblCellMar"))
        if tcm is None:
            tcm = OxmlElement("w:tblCellMar"); tblPr.append(tcm)
        for side, w in (("top","20"),("bottom","20")):
            el = tcm.find(qn("w:"+side))
            if el is None:
                el = OxmlElement("w:"+side); tcm.append(el)
            el.set(qn("w:w"), w); el.set(qn("w:type"), "dxa")
        for i, w in enumerate((left, right)):
            for cell in tb.columns[i].cells:
                cell.width = w
            tb.columns[i].width = w
        for row in tb.rows:
            for i, cell in enumerate(row.cells):
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                for p in cell.paragraphs:
                    p.paragraph_format.space_before = Pt(0)
                    p.paragraph_format.space_after = Pt(0)
        # 首行：浅蓝底、居中
        for c in tb.rows[0].cells:
            shade(c)
            for p in c.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for r in p.runs: r.bold = True
        # 左列：居中加粗
        for row in tb.rows[1:]:
            p = row.cells[0].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for r in p.runs: r.bold = True
        keep_rows(tb, whole=True)
    keep_headings(d)
    d.save(path)
    print("fixed cards:", n)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法：python3 scripts/postfix_cards.py <out.docx>")
        sys.exit(2)
    fix(sys.argv[1])

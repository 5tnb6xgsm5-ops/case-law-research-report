# -*- coding: utf-8 -*-
"""为 docx 插入封面：python3 add_cover.py out.docx meta.json"""
import sys, json
from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

def setfont(run, name, size, bold=False):
    run.font.name = name; run.font.size = Pt(size); run.font.bold = bold
    rpr = run._element.get_or_add_rPr(); rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts'); rpr.append(rf)
    for a in ('w:eastAsia','w:ascii','w:hAnsi'):
        rf.set(qn(a), name)

def has_cover(d):
    """已有封面判定：文档前部存在 26pt 黑体标题（本脚本 add_cover 的封面产物）。"""
    for p in d.paragraphs[:40]:
        for r in p.runs:
            if (r.font.size is not None and abs(r.font.size.pt - 26.0) < 0.1
                    and (r.font.name or "") == "黑体"):
                return True
    return False


def add_cover(path, meta):
    d = Document(path)
    if has_cover(d):
        raise SystemExit("add_cover: 文档已有封面（检测到 26pt 黑体封面标题），拒绝重复插入；"
                         "请从 md 重新生成，或先删除原封面段落再运行")
    paras = d.paragraphs
    first = paras[0] if paras else d.add_paragraph()
    C, L, R = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.RIGHT
    TL = meta.get('top_left') or []
    lines = []
    for t in TL: lines.append((t, "仿宋", 10.5, False, L, 0, 0))
    lines.append(("", "仿宋", 12, False, C, 20 if TL else 0, 0))
    lines += [("", "仿宋", 12, False, C, 55, 0),
              (meta['plaintiff'], "仿宋", 16, True, C, 0, 4),
              (meta.get('vs', "与"), "仿宋", 16, True, C, 0, 4),
              (meta['defendants'], "仿宋", 16, True, C, 0, 4),
              (meta['cause'], "仿宋", 16, True, C, 0, 0),
              ("", "仿宋", 12, False, C, 65, 0),
              (meta.get('title', "类案检索报告"), "黑体", 26, True, C, 0, 0),
              ("", "仿宋", 12, False, C, 150, 0),
              (meta.get('submitter', ""), "仿宋", 14, False, C, 0, 4),
              (meta.get('date_cn', ""), "仿宋", 14, False, C, 0, 0)]
    for text, fnt, size, bold, align, sb, sa in lines:
        p = first.insert_paragraph_before("")
        p.alignment = align
        p.paragraph_format.space_before = Pt(sb); p.paragraph_format.space_after = Pt(sa)
        p.paragraph_format.line_spacing = Pt(size + 10)
        if text:
            r = p.add_run(text); setfont(r, fnt, size, bold)
    p = first.insert_paragraph_before(""); p.add_run().add_break(WD_BREAK.PAGE)
    d.save(path); print("cover added:", path)

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法：python3 scripts/add_cover.py <out.docx> <meta.json>")
        sys.exit(2)
    add_cover(sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8")))

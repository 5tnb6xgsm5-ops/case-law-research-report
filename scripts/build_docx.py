#!/usr/bin/env python3
"""类案检索报告 md → docx。
用法：python3 scripts/build_docx.py <input.md> <output.docx>
对外版自动剔除「检索计划声明」与「流程回执」两节，并净化 [xx·已核实] 标记。
依赖：python-docx
"""
import re, sys
from docx import Document
from docx.shared import Pt, Cm, Twips, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

FONT_BODY = "仿宋"
FONT_HEAD = "黑体"


def set_run_font(run, name, size, bold=False):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts'); rpr.append(rf)
    for a in ('w:eastAsia', 'w:ascii', 'w:hAnsi'):
        rf.set(qn(a), name)


def para(doc, text, size=12, font=FONT_BODY, bold=False, align=None,
         indent_chars=2, line_pt=21, left_chars=0, space_after=0):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(line_pt)
    pf.space_after = Pt(space_after)
    if align is not None:
        p.alignment = align
    # 首行缩进（字符单位）
    ind = OxmlElement('w:ind')
    if indent_chars:
        ind.set(qn('w:firstLineChars'), str(indent_chars * 100))
    if left_chars:
        ind.set(qn('w:leftChars'), str(left_chars * 100))
    p._p.get_or_add_pPr().append(ind)
    add_runs(p, text, size, font, bold)
    return p


def add_runs(p, text, size, font, bold_all=False):
    """按 ** 拆分，奇数段加粗；处理行内换行"""
    text = clean_text(text)
    parts = text.split("**")
    for i, seg in enumerate(parts):
        if not seg:
            continue
        sub = seg.split("\n")
        for j, s in enumerate(sub):
            if j:
                br = p.add_run(); br.add_break()
            if s:
                r = p.add_run(s)
                set_run_font(r, font, size, bold_all or bool(i % 2))


def flush_table(doc, rows):
    if not rows:
        return
    parsed = []
    for r in rows:
        cells = [c.strip() for c in r.strip().strip('|').split('|')]
        parsed.append(cells)
    if len(parsed) >= 2 and re.match(r'^[\s:\-|]+$', ''.join(parsed[1])):
        parsed.pop(1)  # 去掉分隔行
    if not parsed:
        return
    ncol = max(len(r) for r in parsed)
    tb = doc.add_table(rows=0, cols=ncol)
    tb.style = 'Table Grid'
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for row in parsed:
        cells = tb.add_row().cells
        for i in range(ncol):
            txt = row[i] if i < len(row) else ''
            cell = cells[i]
            cell.text = ''
            p = cell.paragraphs[0]
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            p.paragraph_format.line_spacing = Pt(13.0)
            add_runs(p, txt, 8.5, FONT_BODY, bold_all=False)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def clean_text(s):
    """对外文书净化：只剥离研究溯源标注（[XX·已核实] 等）与规范核验来源括注。
    不做任何语义字符替换——正文与「法院认为」引文一字不改。
    排版符号（→、／、ASCII 直引号等）不在 build 时静默改写，由 qc_check.py
    报错后回到 md 源文件改正。
    """
    s = re.sub(r'（引文所涉规范核验来源：[^）]*）', '', s)
    s = re.sub(r'[ \t]*\[(?:本地KB|北大法宝|元典|WebSearch|IMA|企查查|案卷|CITE NEEDED|裁判文书|公报案例|入库案例|典型案例|指导案例)[^\]]*\][ \t]*', '', s)
    s = re.sub(r'[ \t]{2,}', ' ', s)
    return s.strip()


def build(src, dst):
    lines = open(src, encoding='utf-8').read().split('\n')
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Twips(900)
    sec.left_margin = sec.right_margin = Twips(1200)

    tbl = []
    skip = False
    for raw in lines:
        line = raw.rstrip()
        # 剔除工作稿专用的流程声明与流程回执
        if line.startswith('> 检索计划：') or line.startswith('> 检索模式：') or line.startswith('> 工作稿说明：'):
            continue
        if line.startswith('## 流程回执'):
            skip = True
            continue
        if skip:
            continue
        if line.startswith('### 通道片段文件'):
            continue

        if line.strip().startswith('|'):
            tbl.append(line)
            continue
        elif tbl:
            flush_table(doc, tbl); tbl = []

        s = line.strip()
        if not s:
            continue
        if s == '---':
            continue
        if s.startswith('#### '):
            para(doc, s[5:], size=12, bold=True, indent_chars=0, space_after=4)
        elif s.startswith('### '):
            para(doc, s[4:], size=12, bold=True, indent_chars=0, space_after=4)
        elif s.startswith('## '):
            para(doc, s[3:], size=14, font=FONT_HEAD, bold=True, indent_chars=0, space_after=6)
        elif s.startswith('# '):
            para(doc, s[2:], size=22, font=FONT_HEAD, align=WD_ALIGN_PARAGRAPH.CENTER,
                 indent_chars=0, line_pt=30, space_after=10)
        elif s.startswith('> '):
            para(doc, s[2:], size=12, indent_chars=0, left_chars=2, line_pt=20)
        elif re.match(r'^[-*] ', s):
            para(doc, s[2:], size=12, indent_chars=0, left_chars=2, line_pt=20)
        else:
            para(doc, s, size=12, indent_chars=2, line_pt=21)
    if tbl:
        flush_table(doc, tbl)
    doc.save(dst)
    print("saved:", dst)


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print('用法：python3 scripts/build_docx.py <input.md> <output.docx>')
        sys.exit(2)
    build(sys.argv[1], sys.argv[2])

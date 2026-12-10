from __future__ import annotations

import argparse
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


TITLE = "科研复刻Agent部署端Worker真实训练验收文档"
SUBTITLE = "MNIST CNN 端到端真实复现 · 任务 rt_48e3545f29dd44ef"
TASK_ID = "rt_48e3545f29dd44ef"


def set_cell_shading(cell, fill: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), fill)
    properties.append(shading)


def set_cell_padding(cell, top: int = 90, start: int = 100, bottom: int = 90, end: int = 100) -> None:
    properties = cell._tc.get_or_add_tcPr()
    margins = OxmlElement("w:tcMar")
    for side, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        margins.append(node)
    properties.append(margins)


def set_repeat_table_header(row) -> None:
    properties = row._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    properties.append(repeat)


def set_font(run, *, bold: bool | None = None, code: bool = False) -> None:
    run.font.name = "Consolas" if code else "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "SimSun")
    run.font.size = Pt(10 if code else 12)
    if bold is not None:
        run.bold = bold
    if code:
        run.font.color.rgb = RGBColor(0x9C, 0x27, 0x35)


def add_inline(paragraph, text: str) -> None:
    token = re.compile(r"(\*\*.*?\*\*|`[^`]+`)")
    cursor = 0
    for match in token.finditer(text):
        if match.start() > cursor:
            set_font(paragraph.add_run(text[cursor:match.start()]))
        value = match.group(0)
        if value.startswith("**"):
            set_font(paragraph.add_run(value[2:-2]), bold=True)
        else:
            set_font(paragraph.add_run(value[1:-1]), code=True)
        cursor = match.end()
    if cursor < len(text):
        set_font(paragraph.add_run(text[cursor:]))


def add_page_number(paragraph) -> None:
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)


def setup_document() -> Document:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.8)
    section.bottom_margin = Inches(0.72)
    section.left_margin = Inches(0.82)
    section.right_margin = Inches(0.82)

    styles = doc.styles
    for style_name in ("Normal", "Title", "Heading 1", "Heading 2", "Heading 3"):
        style = styles[style_name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "SimSun")
        style.font.color.rgb = RGBColor(0, 0, 0)
    styles["Normal"].font.size = Pt(12)
    styles["Normal"].paragraph_format.line_spacing = 1.08
    styles["Normal"].paragraph_format.space_after = Pt(5)
    styles["Title"].font.size = Pt(19)
    styles["Title"].font.bold = True
    styles["Title"].paragraph_format.space_after = Pt(7)
    styles["Heading 1"].font.size = Pt(15)
    styles["Heading 1"].font.bold = True
    styles["Heading 1"].paragraph_format.space_before = Pt(12)
    styles["Heading 1"].paragraph_format.space_after = Pt(5)
    styles["Heading 1"].paragraph_format.keep_with_next = True
    styles["Heading 2"].font.size = Pt(13)
    styles["Heading 2"].font.bold = True
    styles["Heading 2"].paragraph_format.space_before = Pt(9)
    styles["Heading 2"].paragraph_format.space_after = Pt(4)
    styles["Heading 2"].paragraph_format.keep_with_next = True
    styles["Heading 3"].font.size = Pt(12)
    styles["Heading 3"].font.bold = True
    styles["Heading 3"].paragraph_format.space_before = Pt(7)
    styles["Heading 3"].paragraph_format.space_after = Pt(3)
    styles["Heading 3"].paragraph_format.keep_with_next = True

    title_style = styles["Title"]
    for border in title_style.element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = header.add_run("ReproDuty · Deployment Worker Acceptance")
    run.font.name = "Times New Roman"
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x70, 0x70, 0x70)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run(f"科研复刻Agent验收报告 · {TASK_ID} · 第 ")
    run.font.name = "Times New Roman"
    run.font.size = Pt(9)
    add_page_number(footer)
    run = footer.add_run(" 页")
    run.font.name = "Times New Roman"
    run.font.size = Pt(9)
    return doc


def add_cover(doc: Document) -> None:
    for _ in range(4):
        doc.add_paragraph()
    title = doc.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.add_run(TITLE)
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run(SUBTITLE)
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "SimSun")
    run.font.size = Pt(13)
    run.font.color.rgb = RGBColor(0x50, 0x65, 0x75)
    doc.add_paragraph()
    summary = doc.add_table(rows=4, cols=2)
    summary.alignment = WD_TABLE_ALIGNMENT.CENTER
    summary.autofit = True
    rows = [
        ("最终结论", "复现成功"),
        ("测试集准确率", "0.9862"),
        ("执行位置", "部署端 Windows 电脑"),
        ("验收日期", "2026-12-11"),
    ]
    for index, (key, value) in enumerate(rows):
        summary.cell(index, 0).text = key
        summary.cell(index, 1).text = value
        set_cell_shading(summary.cell(index, 0), "EAF2F8")
        for cell in summary.rows[index].cells:
            set_cell_padding(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            for paragraph in cell.paragraphs:
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in paragraph.runs:
                    set_font(run, bold=cell == summary.cell(index, 0))
    note = doc.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = note.add_run("ECS 仅作为控制面与飞书入口，训练与评估在部署端电脑执行")
    run.font.size = Pt(10)
    run.font.color.rgb = RGBColor(0x70, 0x70, 0x70)
    doc.add_page_break()


def add_markdown_table(doc: Document, rows: list[str], docs_root: Path) -> None:
    parsed = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in rows
    ]
    if len(parsed) >= 2 and all(re.fullmatch(r":?-{3,}:?", cell) for cell in parsed[1]):
        parsed.pop(1)
    table = doc.add_table(rows=len(parsed), cols=len(parsed[0]))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = True
    for row_index, values in enumerate(parsed):
        for column_index, value in enumerate(values):
            cell = table.cell(row_index, column_index)
            cell.text = ""
            set_cell_padding(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            paragraph = cell.paragraphs[0]
            add_inline(paragraph, value)
            for run in paragraph.runs:
                run.font.size = Pt(9.5)
                if row_index == 0:
                    run.bold = True
            if row_index == 0:
                set_cell_shading(cell, "DCE6F1")
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            elif column_index > 0 and re.fullmatch(r"[-+0-9.,% siB]+", value):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if table.rows:
        set_repeat_table_header(table.rows[0])
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_markdown(doc: Document, path: Path, docs_root: Path) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    in_code = False
    code_lines: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("```"):
            if in_code:
                paragraph = doc.add_paragraph()
                paragraph.paragraph_format.left_indent = Inches(0.2)
                paragraph.paragraph_format.space_after = Pt(5)
                run = paragraph.add_run("\n".join(code_lines))
                set_font(run, code=True)
                code_lines = []
                in_code = False
            else:
                in_code = True
            index += 1
            continue
        if in_code:
            code_lines.append(line)
            index += 1
            continue
        if not line.strip():
            index += 1
            continue
        if line.startswith("# "):
            # The cover already contains the title.
            index += 1
            continue
        if line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=1)
            index += 1
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=2)
            index += 1
            continue
        image_match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", line.strip())
        if image_match:
            caption, relative = image_match.groups()
            image_path = docs_root / relative
            if image_path.is_file():
                paragraph = doc.add_paragraph()
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph.paragraph_format.keep_with_next = True
                paragraph.add_run().add_picture(str(image_path), width=Inches(6.1))
                cap = doc.add_paragraph()
                cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = cap.add_run(caption)
                run.font.name = "Times New Roman"
                run._element.rPr.rFonts.set(qn("w:eastAsia"), "SimSun")
                run.font.size = Pt(9)
                run.font.color.rgb = RGBColor(0x60, 0x60, 0x60)
                run.italic = True
            index += 1
            continue
        if line.lstrip().startswith("|"):
            table_lines: list[str] = []
            while index < len(lines) and lines[index].lstrip().startswith("|"):
                table_lines.append(lines[index])
                index += 1
            add_markdown_table(doc, table_lines, docs_root)
            continue
        if line.startswith("> "):
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.left_indent = Inches(0.3)
            add_inline(paragraph, line[2:].strip())
            for run in paragraph.runs:
                run.italic = True
            index += 1
            continue
        list_match = re.match(r"^\s*[-*]\s+(.*)$", line)
        if list_match:
            paragraph = doc.add_paragraph(style="List Bullet")
            add_inline(paragraph, list_match.group(1))
            index += 1
            continue
        number_match = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if number_match:
            paragraph = doc.add_paragraph(style="List Number")
            add_inline(paragraph, number_match.group(1))
            index += 1
            continue
        paragraph = doc.add_paragraph()
        add_inline(paragraph, line.strip())
        index += 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("markdown", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    docs_root = args.markdown.parent
    doc = setup_document()
    add_cover(doc)
    add_markdown(doc, args.markdown, docs_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(args.output)
    print(args.output)


if __name__ == "__main__":
    main()

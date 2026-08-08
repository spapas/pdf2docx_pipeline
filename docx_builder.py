"""
ΤΟΠΙΚΟ βήμα, καθόλου API. Παίρνει λίστα από Page(blocks=[...]) και
χτίζει ένα πραγματικό .docx. Καθαρά ντετερμινιστικό: το ίδιο JSON input
δίνει πάντα το ίδιο docx output.
"""

from __future__ import annotations
from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

from schema import Page, Block

ALIGN_MAP = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
}
SIZE_MAP = {"small": 9, "normal": 11, "large": 14, "xlarge": 18}


def _set_cell_borders(cell, size: int = 4):
    """python-docx δεν έχει native API για borders σε table cells — χρειάζεται
    χειροκίνητο XML. Αυτό είναι το τυπικό workaround."""
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:color"), "000000")
        borders.append(el)
    tc_pr.append(borders)


def _add_paragraph(doc, block: Block):
    p = doc.add_paragraph()
    p.alignment = ALIGN_MAP.get(block.align, WD_ALIGN_PARAGRAPH.LEFT)
    run = p.add_run(block.text)
    run.bold = block.bold
    run.italic = block.italic
    run.underline = block.underline
    run.font.size = Pt(SIZE_MAP.get(block.size, 11))
    return p


def _add_table(doc, block: Block, page_width_in: float = 6.5):
    n_cols = max(
        (len(row) for row in block.rows),
        default=len(block.header_row or []),
    )
    if block.header_row:
        n_cols = max(n_cols, len(block.header_row))
    n_rows = len(block.rows) + (1 if block.header_row else 0)
    if n_cols == 0 or n_rows == 0:
        return

    table = doc.add_table(rows=n_rows, cols=n_cols)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT

    # πλάτη στηλών
    if block.col_widths_ratio and len(block.col_widths_ratio) == n_cols:
        widths = [Inches(page_width_in * r) for r in block.col_widths_ratio]
    else:
        widths = [Inches(page_width_in / n_cols)] * n_cols
    for col, w in zip(table.columns, widths):
        for cell in col.cells:
            cell.width = w

    r = 0
    if block.header_row:
        for c, text in enumerate(block.header_row):
            cell = table.cell(0, c)
            cell.text = text
            cell.paragraphs[0].runs[0].bold = True
            _set_cell_borders(cell)
        r = 1

    for row in block.rows:
        c = 0
        for cell_data in row:
            cell = table.cell(r, c)
            cell.text = cell_data.text
            if cell.paragraphs[0].runs:
                cell.paragraphs[0].runs[0].bold = cell_data.bold
            cell.paragraphs[0].alignment = ALIGN_MAP.get(cell_data.align, WD_ALIGN_PARAGRAPH.LEFT)
            _set_cell_borders(cell)
            c += max(cell_data.col_span, 1)
        r += 1


def build_docx(pages: list[Page], out_path: str, page_width_in: float = 6.5) -> None:
    doc = Document()
    for section in doc.sections:
        section.left_margin = Inches(0.5)
        section.right_margin = Inches(0.5)
        section.top_margin = Inches(0.5)
        section.bottom_margin = Inches(0.5)

    for i, page in enumerate(pages):
        for block in page.blocks:
            if block.type == "heading":
                _add_paragraph(doc, block)
            elif block.type == "paragraph":
                _add_paragraph(doc, block)
            elif block.type == "table":
                _add_table(doc, block, page_width_in=page_width_in)
            elif block.type == "spacer":
                doc.add_paragraph()
        if i < len(pages) - 1:
            doc.add_page_break()

    doc.save(out_path)

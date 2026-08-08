from __future__ import annotations

from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from .models import Manifest, TextBlock


def _safe_font(name: str) -> tuple[str, bool, bool]:
    lowered = name.lower()
    bold = "bold" in lowered or "black" in lowered
    italic = "italic" in lowered or "oblique" in lowered
    if "courier" in lowered or "mono" in lowered:
        return "Courier New", bold, italic
    if "times" in lowered or "serif" in lowered:
        return "Times New Roman", bold, italic
    return "Arial", bold, italic


def _dxa(points: float) -> int:
    return max(1, round(points * 20))


def _set_table_geometry(table, widths_pt: list[float], indent_pt: float, borders: bool) -> None:
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tbl_pr.append(layout)
    layout.set(qn("w:type"), "fixed")
    total = sum(_dxa(width) for width in widths_pt)
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(total))
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:type"), "dxa")
    tbl_ind.set(qn("w:w"), str(_dxa(indent_pt)))
    borders_el = tbl_pr.find(qn("w:tblBorders"))
    if borders_el is None:
        borders_el = OxmlElement("w:tblBorders")
        tbl_pr.append(borders_el)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        node = borders_el.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders_el.append(node)
        node.set(qn("w:val"), "single" if borders else "nil")
        node.set(qn("w:sz"), "6" if borders else "0")
        node.set(qn("w:color"), "000000")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths_pt:
        column = OxmlElement("w:gridCol")
        column.set(qn("w:w"), str(_dxa(width)))
        grid.append(column)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            cell.width = Pt(widths_pt[min(index, len(widths_pt) - 1)])
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:type"), "dxa")
            tc_w.set(qn("w:w"), str(_dxa(widths_pt[min(index, len(widths_pt) - 1)])))
            margins = tc_pr.find(qn("w:tcMar"))
            if margins is None:
                margins = OxmlElement("w:tcMar")
                tc_pr.append(margins)
            for side, value in (("top", 55), ("bottom", 55), ("start", 75), ("end", 75)):
                margin = margins.find(qn(f"w:{side}"))
                if margin is None:
                    margin = OxmlElement(f"w:{side}")
                    margins.append(margin)
                margin.set(qn("w:w"), str(value))
                margin.set(qn("w:type"), "dxa")


def _shade(cell, color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shading = tc_pr.find(qn("w:shd"))
    if shading is None:
        shading = OxmlElement("w:shd")
        tc_pr.append(shading)
    shading.set(qn("w:fill"), color)


def _clear_cell(cell) -> None:
    for paragraph in list(cell.paragraphs):
        paragraph._element.getparent().remove(paragraph._element)


def _block_alignment(block: TextBlock, bordered: bool) -> WD_ALIGN_PARAGRAPH:
    if block.role in {"value", "visual"}:
        return WD_ALIGN_PARAGRAPH.CENTER
    if bordered and block.role in {"heading", "label"} and len(block.source_text) < 60:
        return WD_ALIGN_PARAGRAPH.CENTER
    return WD_ALIGN_PARAGRAPH.LEFT


def _add_block(cell, block: TextBlock, bordered: bool) -> None:
    paragraph = cell.add_paragraph()
    paragraph.alignment = _block_alignment(block, bordered)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.0
    run = paragraph.add_run(block.translated_text or block.source_text)
    font_name, font_bold, font_italic = _safe_font(block.font_name)
    run.font.name = font_name
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:ascii"), font_name)
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:hAnsi"), font_name)
    run.font.size = Pt(max(7.0, min(block.font_size, 16.0)))
    run.font.bold = font_bold or block.role == "heading"
    run.font.italic = font_italic


def _fill_cell(cell, block_ids: list[str], block_map: dict[str, TextBlock], bordered: bool) -> None:
    _clear_cell(cell)
    blocks = sorted((block_map[block_id] for block_id in block_ids), key=lambda block: (block.bbox.top, block.bbox.x0))
    if not blocks:
        paragraph = cell.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
    else:
        for block in blocks:
            _add_block(cell, block, bordered)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    if bordered and blocks and all(block.role in {"heading", "label"} for block in blocks):
        _shade(cell, "D9D9D9")


def _add_spacer(document: Document, points: float) -> None:
    if points <= 1.0:
        return
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(max(0.0, points - 1.0))
    paragraph.paragraph_format.line_spacing = Pt(1)
    run = paragraph.add_run(" ")
    run.font.size = Pt(1)


def _add_semantic_table(document: Document, element: dict[str, Any], block_map: dict[str, TextBlock], page_left: float) -> None:
    x_coords = element["x_coords"]
    y_coords = element["y_coords"]
    rows = max(1, len(y_coords) - 1)
    columns = max(1, len(x_coords) - 1)
    widths = [max(6.0, x_coords[index + 1] - x_coords[index]) for index in range(columns)]
    table = document.add_table(rows=rows, cols=columns)
    _set_table_geometry(table, widths, max(0.0, x_coords[0] - page_left), element.get("borders", True))
    claimed: set[tuple[int, int]] = set()
    for descriptor in sorted(
        element["cells"],
        key=lambda cell: (cell["row_start"], cell["col_start"], -(cell["row_end"] - cell["row_start"]), -(cell["col_end"] - cell["col_start"])),
    ):
        row_start = descriptor["row_start"]
        row_end = max(row_start + 1, descriptor["row_end"])
        col_start = descriptor["col_start"]
        col_end = max(col_start + 1, descriptor["col_end"])
        coordinates = {(row, col) for row in range(row_start, row_end) for col in range(col_start, col_end)}
        if coordinates & claimed:
            continue
        claimed.update(coordinates)
        cell = table.cell(row_start, col_start)
        if row_end - row_start > 1 or col_end - col_start > 1:
            cell = cell.merge(table.cell(row_end - 1, col_end - 1))
        _fill_cell(cell, descriptor.get("block_ids", []), block_map, element.get("borders", True))


def _flow_boundaries(blocks: list[TextBlock], left: float, right: float) -> list[float]:
    if len(blocks) <= 1:
        return [left, right]
    centers = [(block.bbox.x0 + block.bbox.x1) / 2 for block in blocks]
    boundaries = [left]
    for previous, current in zip(centers, centers[1:]):
        boundaries.append((previous + current) / 2)
    boundaries.append(right)
    return boundaries


def _add_flow_row(document: Document, element: dict[str, Any], block_map: dict[str, TextBlock], left: float, right: float) -> None:
    blocks = sorted((block_map[block_id] for block_id in element["block_ids"]), key=lambda block: block.bbox.x0)
    boundaries = _flow_boundaries(blocks, left, right)
    table = document.add_table(rows=1, cols=len(blocks))
    widths = [boundaries[index + 1] - boundaries[index] for index in range(len(blocks))]
    _set_table_geometry(table, widths, 0.0, False)
    for cell, block in zip(table.rows[0].cells, blocks):
        _fill_cell(cell, [block.id], block_map, False)


def build_native_docx(manifest: Manifest, layout: dict[str, Any], output_path: Path) -> Path:
    """Build a DOCX using only native Word paragraphs, tables, cells and borders."""
    document = Document()
    if document.paragraphs:
        initial = document.paragraphs[0]
        initial._element.getparent().remove(initial._element)
    block_map = {block.id: block for block in manifest.all_blocks()}
    for page_index, (page, layout_page) in enumerate(zip(manifest.pages, layout["pages"])):
        section = document.sections[-1]
        section.page_width = Pt(page.width)
        section.page_height = Pt(page.height)
        section.top_margin = Pt(29.0)
        section.bottom_margin = Pt(28.0)
        section.left_margin = Pt(31.2)
        section.right_margin = Pt(max(31.2, page.width - 564.12))
        section.header_distance = Pt(0)
        section.footer_distance = Pt(0)
        content_left = 31.2
        content_right = page.width - max(31.2, page.width - 564.12)
        cursor = 29.0
        for element in layout_page["elements"]:
            top = float(element["bbox"][1])
            _add_spacer(document, min(36.0, max(0.0, top - cursor)))
            if element["kind"] == "table":
                _add_semantic_table(document, element, block_map, content_left)
            else:
                _add_flow_row(document, element, block_map, content_left, content_right)
            cursor = max(cursor, float(element["bbox"][3]))
        if page_index < len(manifest.pages) - 1:
            document.add_page_break()

    core = document.core_properties
    core.title = "Translated fully editable document"
    core.subject = f"Native semantic PDF translation to {manifest.target_language}"
    core.comments = "Generated without raster page backgrounds, VML overlays or fixed-height rows"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(output_path)
    return output_path

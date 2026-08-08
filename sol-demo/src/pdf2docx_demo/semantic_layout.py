from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

import pdfplumber

from .io_utils import write_json
from .models import BBox, Manifest, RunConfig, TextBlock


def _inside(block: TextBlock, bbox: tuple[float, float, float, float], tolerance: float = 1.5) -> bool:
    cx = (block.bbox.x0 + block.bbox.x1) / 2
    cy = (block.bbox.top + block.bbox.bottom) / 2
    x0, top, x1, bottom = bbox
    return x0 - tolerance <= cx <= x1 + tolerance and top - tolerance <= cy <= bottom + tolerance


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    x0 = max(a[0], b[0])
    top = max(a[1], b[1])
    x1 = min(a[2], b[2])
    bottom = min(a[3], b[3])
    if x1 <= x0 or bottom <= top:
        return 0.0
    intersection = (x1 - x0) * (bottom - top)
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return intersection / max(smaller, 1.0)


def _nearest(value: float, values: list[float]) -> int:
    return min(range(len(values)), key=lambda index: abs(values[index] - value))


def _table_element(table, page_blocks: list[TextBlock], assigned: set[str], element_id: str) -> dict[str, Any]:
    bboxes = []
    for row in table.rows:
        bboxes.extend(cell for cell in row.cells if cell is not None)
    unique = sorted(set(tuple(float(v) for v in cell) for cell in bboxes), key=lambda b: (b[1], b[0]))
    x_coords = sorted({table.bbox[0], table.bbox[2], *(v for cell in unique for v in (cell[0], cell[2]))})
    y_coords = sorted({table.bbox[1], table.bbox[3], *(v for cell in unique for v in (cell[1], cell[3]))})
    cells = []
    for bbox in unique:
        block_ids = [block.id for block in page_blocks if block.id not in assigned and _inside(block, bbox)]
        assigned.update(block_ids)
        cells.append(
            {
                "row_start": _nearest(bbox[1], y_coords),
                "row_end": _nearest(bbox[3], y_coords),
                "col_start": _nearest(bbox[0], x_coords),
                "col_end": _nearest(bbox[2], x_coords),
                "bbox": list(bbox),
                "block_ids": block_ids,
            }
        )
    return {
        "id": element_id,
        "kind": "table",
        "bbox": [float(v) for v in table.bbox],
        "x_coords": x_coords,
        "y_coords": y_coords,
        "cells": cells,
        "borders": True,
    }


def _ruled_regions(page, occupied: list[tuple[float, float, float, float]]) -> list[tuple[float, float, float, float, list[float]]]:
    groups: dict[tuple[int, int], list[float]] = defaultdict(list)
    for line in page.lines:
        if abs(float(line["x1"]) - float(line["x0"])) > 0.7 or float(line["height"]) < 35:
            continue
        key = (round(float(line["top"])), round(float(line["bottom"])))
        groups[key].append(float(line["x0"]))
    result = []
    for (top, bottom), raw_x in groups.items():
        x_coords = sorted({round(x, 2) for x in raw_x})
        if len(x_coords) < 3:
            continue
        bbox = (x_coords[0], float(top), x_coords[-1], float(bottom))
        if any(_overlap(bbox, other) > 0.3 for other in occupied):
            continue
        result.append((*bbox, x_coords))
    return result


def _ruled_element(
    bbox: tuple[float, float, float, float],
    x_coords: list[float],
    page_blocks: list[TextBlock],
    assigned: set[str],
    element_id: str,
) -> dict[str, Any]:
    cells = []
    for col in range(len(x_coords) - 1):
        cell_bbox = (x_coords[col], bbox[1], x_coords[col + 1], bbox[3])
        block_ids = [block.id for block in page_blocks if block.id not in assigned and _inside(block, cell_bbox)]
        assigned.update(block_ids)
        cells.append(
            {
                "row_start": 0,
                "row_end": 1,
                "col_start": col,
                "col_end": col + 1,
                "bbox": list(cell_bbox),
                "block_ids": block_ids,
            }
        )
    return {
        "id": element_id,
        "kind": "table",
        "bbox": list(bbox),
        "x_coords": x_coords,
        "y_coords": [bbox[1], bbox[3]],
        "cells": cells,
        "borders": True,
    }


def _container_elements(page, page_blocks, assigned, occupied, page_number: int) -> list[dict[str, Any]]:
    elements = []
    rectangles = sorted(page.rects, key=lambda rect: (float(rect["top"]), float(rect["x0"])))
    for index, rect in enumerate(rectangles, 1):
        bbox = tuple(float(rect[key]) for key in ("x0", "top", "x1", "bottom"))
        if float(rect["width"]) < page.width * 0.65 or float(rect["height"]) < 35:
            continue
        if any(_overlap(bbox, other) > 0.3 for other in occupied):
            continue
        contained = [block for block in page_blocks if block.id not in assigned and _inside(block, bbox)]
        if not contained:
            continue
        visual = [block for block in contained if block.role == "visual"]
        split = min((block.bbox.x0 for block in visual), default=bbox[2])
        x_coords = [bbox[0], max(bbox[0] + 36, split - 8), bbox[2]] if visual else [bbox[0], bbox[2]]
        x_coords = sorted(set(x_coords))
        cells = []
        for col in range(len(x_coords) - 1):
            cell_bbox = (x_coords[col], bbox[1], x_coords[col + 1], bbox[3])
            block_ids = [block.id for block in contained if _inside(block, cell_bbox)]
            assigned.update(block_ids)
            cells.append(
                {
                    "row_start": 0,
                    "row_end": 1,
                    "col_start": col,
                    "col_end": col + 1,
                    "bbox": list(cell_bbox),
                    "block_ids": block_ids,
                }
            )
        elements.append(
            {
                "id": f"p{page_number:03d}-container-{index:03d}",
                "kind": "table",
                "bbox": list(bbox),
                "x_coords": x_coords,
                "y_coords": [bbox[1], bbox[3]],
                "cells": cells,
                "borders": True,
            }
        )
        occupied.append(bbox)
    return elements


def _flow_elements(page_blocks: list[TextBlock], assigned: set[str], page_number: int) -> list[dict[str, Any]]:
    remaining = [block for block in page_blocks if block.id not in assigned]
    rows: list[list[TextBlock]] = []
    for block in sorted(remaining, key=lambda item: (item.bbox.top, item.bbox.x0)):
        for row in reversed(rows[-8:]):
            if abs(row[0].bbox.top - block.bbox.top) <= max(2.5, block.font_size * 0.4):
                row.append(block)
                break
        else:
            rows.append([block])
    elements = []
    for index, row in enumerate(rows, 1):
        row.sort(key=lambda block: block.bbox.x0)
        bbox = (
            min(block.bbox.x0 for block in row),
            min(block.bbox.top for block in row),
            max(block.bbox.x1 for block in row),
            max(block.bbox.bottom for block in row),
        )
        elements.append(
            {
                "id": f"p{page_number:03d}-flow-{index:03d}",
                "kind": "flow",
                "bbox": list(bbox),
                "block_ids": [block.id for block in row],
                "borders": False,
            }
        )
        assigned.update(block.id for block in row)
    return elements


def extract_semantic_layout(config: RunConfig, manifest: Manifest) -> dict[str, Any]:
    pages = []
    with pdfplumber.open(config.input_pdf) as pdf:
        for page_model, pdf_page in zip(manifest.pages, pdf.pages):
            assigned: set[str] = set()
            tables = pdf_page.find_tables(
                table_settings={
                    "vertical_strategy": "lines",
                    "horizontal_strategy": "lines",
                    "snap_tolerance": 3,
                    "join_tolerance": 3,
                    "edge_min_length": 5,
                }
            )
            elements = []
            occupied = [tuple(float(v) for v in table.bbox) for table in tables]
            for index, table in enumerate(tables, 1):
                elements.append(
                    _table_element(table, page_model.blocks, assigned, f"p{page_model.number:03d}-table-{index:03d}")
                )
            for index, ruled in enumerate(_ruled_regions(pdf_page, occupied), 1):
                bbox = ruled[:4]
                elements.append(
                    _ruled_element(bbox, ruled[4], page_model.blocks, assigned, f"p{page_model.number:03d}-ruled-{index:03d}")
                )
                occupied.append(bbox)
            elements.extend(_container_elements(pdf_page, page_model.blocks, assigned, occupied, page_model.number))
            elements.extend(_flow_elements(page_model.blocks, assigned, page_model.number))
            expected_ids = {block.id for block in page_model.blocks}
            if assigned != expected_ids:
                missing = sorted(expected_ids - assigned)
                unexpected = sorted(assigned - expected_ids)
                raise RuntimeError(
                    f"Semantic layout coverage failed on page {page_model.number}: "
                    f"missing={missing}, unexpected={unexpected}"
                )
            elements.sort(key=lambda element: (element["bbox"][1], element["bbox"][0]))
            pages.append(
                {
                    "number": page_model.number,
                    "width": page_model.width,
                    "height": page_model.height,
                    "elements": elements,
                    "assigned_block_ids": sorted(assigned),
                }
            )
    layout = {
        "mode": "native-semantic-only",
        "raster_backgrounds_allowed": False,
        "source_pdf": str(Path(manifest.source_pdf)),
        "pages": pages,
    }
    write_json(config.run_dir / "05-layout/semantic-layout.json", layout)
    return layout

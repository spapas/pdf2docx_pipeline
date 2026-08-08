from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from lxml import etree

from .io_utils import find_executable, write_json
from .models import Manifest, RunConfig
from .translation_rules import missing_protected_tokens


NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def structural_qa(config: RunConfig, manifest: Manifest, docx_path: Path) -> dict:
    with ZipFile(docx_path) as package:
        zip_error = package.testzip()
        package_names = package.namelist()
        xml = package.read("word/document.xml")
        root = etree.fromstring(xml)
        all_text = "\n".join(root.xpath("//w:t/text()", namespaces=NS))
    document = Document(docx_path)
    blocks = manifest.all_blocks()
    missing_in_docx = [
        block.id for block in blocks if (block.translated_text or block.source_text) not in all_text
    ]
    token_failures = {}
    layout_warnings = {}
    for block in blocks:
        missing = missing_protected_tokens(block.source_text, block.translated_text or block.source_text)
        if missing:
            token_failures[block.id] = missing
        if block.warnings:
            layout_warnings[block.id] = block.warnings
    demo_markers = len(re.findall(r"⟦[A-Z]+ DEMO⟧", all_text))
    embedded_media = [name for name in package_names if name.startswith("word/media/")]
    vml_shapes = root.xpath("//*[local-name()='shape' or local-name()='pict']")
    drawing_objects = root.xpath("//*[local-name()='drawing']")
    fixed_row_heights = root.xpath("//w:trHeight[@w:hRule='exact']", namespaces=NS)
    native_tables = root.xpath("//w:tbl", namespaces=NS)
    raster_free = not embedded_media and not vml_shapes and not drawing_objects
    result = {
        "zip_valid": zip_error is None,
        "sections": len(document.sections),
        "pages_expected": len(manifest.pages),
        "blocks_expected": len(blocks),
        "text_nodes": len(root.xpath("//w:t", namespaces=NS)),
        "native_tables": len(native_tables),
        "embedded_media": embedded_media,
        "vml_or_picture_shapes": len(vml_shapes),
        "drawing_objects": len(drawing_objects),
        "fixed_height_rows": len(fixed_row_heights),
        "raster_free": raster_free,
        "missing_translations_in_docx": missing_in_docx,
        "protected_token_failures": token_failures,
        "blocks_with_warnings": layout_warnings,
        "offline_demo_markers": demo_markers,
        "pass": (
            zip_error is None
            and not missing_in_docx
            and not token_failures
            and raster_free
            and not fixed_row_heights
            and bool(native_tables)
        ),
    }
    write_json(config.run_dir / "07-qa/structural.json", result)
    return result


def render_docx_if_available(config: RunConfig, docx_path: Path) -> dict:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    out_dir = config.run_dir / "07-qa/final-render"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not soffice:
        result = {"available": False, "reason": "LibreOffice/soffice not found"}
        write_json(config.run_dir / "07-qa/render.json", result)
        return result
    subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_path)],
        check=True,
        capture_output=True,
    )
    pdf_path = out_dir / f"{docx_path.stem}.pdf"
    pdftoppm = find_executable("pdftoppm")
    images = []
    if pdftoppm and pdf_path.exists():
        subprocess.run(
            [pdftoppm, "-png", "-r", str(config.render_dpi), str(pdf_path), str(out_dir / "page")],
            check=True,
            capture_output=True,
        )
        images = [str(p.resolve()) for p in sorted(out_dir.glob("page-*.png"))]
    result = {
        "available": pdf_path.exists(),
        "pdf": str(pdf_path.resolve()) if pdf_path.exists() else None,
        "images": images,
    }
    write_json(config.run_dir / "07-qa/render.json", result)
    return result

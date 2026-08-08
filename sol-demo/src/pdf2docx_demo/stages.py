from __future__ import annotations

import statistics
import subprocess
from collections import defaultdict
from pathlib import Path

import pdfplumber
from pypdf import PdfReader

from .io_utils import find_executable, sha256_file, write_json
from .models import BBox, Manifest, Page, RunConfig, TextBlock
from .translators import OpenAIVisionExtractor, Translator


def inspect_pdf(config: RunConfig) -> Manifest:
    reader = PdfReader(config.input_pdf)
    pages: list[Page] = []
    with pdfplumber.open(config.input_pdf) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            char_count = len(page.chars)
            pages.append(
                Page(
                    number=number,
                    width=float(page.width),
                    height=float(page.height),
                    chars=char_count,
                    text_layer=char_count >= 25,
                )
            )
    metadata = {str(k).lstrip("/"): str(v) for k, v in (reader.metadata or {}).items() if v is not None}
    manifest = Manifest(
        source_pdf=str(config.input_pdf.resolve()),
        source_sha256=sha256_file(config.input_pdf),
        source_language=config.source_language,
        target_language=config.target_language,
        pages=pages,
        metadata=metadata,
    )
    write_json(config.run_dir / "01-inspect/manifest.json", manifest.to_dict())
    return manifest


def render_pages(config: RunConfig, manifest: Manifest) -> list[str]:
    out_dir = config.run_dir / "02-render/pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    pdftoppm = find_executable("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("pdftoppm not found. Install Poppler or set POPPLER_BIN.")
    prefix = out_dir / "page"
    subprocess.run(
        [pdftoppm, "-png", "-r", str(config.render_dpi), str(config.input_pdf), str(prefix)],
        check=True,
        capture_output=True,
    )
    images = sorted(out_dir.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
    if len(images) != len(manifest.pages):
        raise RuntimeError(f"Rendered {len(images)} pages; expected {len(manifest.pages)}")
    for page, image in zip(manifest.pages, images):
        page.image = str(image.resolve())
    write_json(config.run_dir / "02-render/render.json", {"dpi": config.render_dpi, "images": [str(p) for p in images]})
    return [str(p) for p in images]


def _split_visual_line(words: list[dict], median_size: float) -> list[list[dict]]:
    if not words:
        return []
    words = sorted(words, key=lambda item: item["x0"])
    chunks = [[words[0]]]
    for word in words[1:]:
        previous = chunks[-1][-1]
        gap = float(word["x0"]) - float(previous["x1"])
        threshold = max(30.0, median_size * 4.0)
        if gap > threshold:
            chunks.append([word])
        else:
            chunks[-1].append(word)
    return chunks


def _role(text: str, font_size: float, median_size: float, top: float, page_height: float) -> str:
    stripped = text.strip()
    if top > page_height * 0.92:
        return "footer"
    if font_size >= median_size * 1.35:
        return "heading"
    if stripped.endswith(":") or (len(stripped) < 55 and stripped.isupper()):
        return "label"
    if stripped.startswith("[") and stripped.endswith("]"):
        return "visual"
    if not any(ch.isalpha() for ch in stripped):
        return "value"
    return "body"


def extract_blocks(config: RunConfig, manifest: Manifest) -> None:
    vision = OpenAIVisionExtractor(config.model) if config.translator == "openai" else None
    with pdfplumber.open(config.input_pdf) as pdf:
        for page_model, pdf_page in zip(manifest.pages, pdf.pages):
            words = pdf_page.extract_words(
                x_tolerance=2,
                y_tolerance=2,
                use_text_flow=True,
                keep_blank_chars=False,
                extra_attrs=["fontname", "size"],
            )
            if not words:
                if vision and page_model.image:
                    page_model.blocks = vision.extract(
                        Path(page_model.image), page_model.number, page_model.width, page_model.height
                    )
                else:
                    page_model.blocks = []
                continue
            sizes = [float(word.get("size") or 9.0) for word in words]
            median_size = statistics.median(sizes) if sizes else 9.0
            lines: list[list[dict]] = []
            for word in sorted(words, key=lambda item: (round(float(item["top"]), 1), float(item["x0"]))):
                tolerance = max(2.0, median_size * 0.35)
                for line in reversed(lines[-8:]):
                    if abs(float(line[0]["top"]) - float(word["top"])) <= tolerance:
                        line.append(word)
                        break
                else:
                    lines.append([word])
            blocks: list[TextBlock] = []
            index = 1
            for line in lines:
                for chunk in _split_visual_line(line, median_size):
                    chunk.sort(key=lambda item: item["x0"])
                    text = " ".join(str(item["text"]) for item in chunk).strip()
                    if not text:
                        continue
                    size = max(float(item.get("size") or median_size) for item in chunk)
                    bbox = BBox(
                        min(float(item["x0"]) for item in chunk),
                        min(float(item["top"]) for item in chunk),
                        max(float(item["x1"]) for item in chunk),
                        max(float(item["bottom"]) for item in chunk),
                    )
                    blocks.append(
                        TextBlock(
                            id=f"p{page_model.number:03d}-b{index:04d}",
                            page=page_model.number,
                            source_text=text,
                            bbox=bbox,
                            font_name=str(chunk[0].get("fontname") or "Arial"),
                            font_size=size,
                            role=_role(text, size, median_size, bbox.top, page_model.height),
                        )
                    )
                    index += 1
            page_model.blocks = sorted(blocks, key=lambda b: (b.bbox.top, b.bbox.x0))
            small_marks = [
                rect
                for rect in pdf_page.rects
                if rect.get("fill") and float(rect["width"]) <= 8 and float(rect["height"]) <= 8
            ]
            if len(small_marks) >= 30:
                visual_bbox = BBox(
                    min(float(rect["x0"]) for rect in small_marks),
                    min(float(rect["top"]) for rect in small_marks),
                    max(float(rect["x1"]) for rect in small_marks),
                    max(float(rect["bottom"]) for rect in small_marks),
                )
                if visual_bbox.width <= 140 and visual_bbox.height <= 140:
                    page_model.blocks.append(
                        TextBlock(
                            id=f"p{page_model.number:03d}-visual-qr",
                            page=page_model.number,
                            source_text="[QR Code]",
                            bbox=visual_bbox,
                            font_name="Arial",
                            font_size=9.0,
                            role="visual",
                        )
                    )
                    page_model.blocks.sort(key=lambda block: (block.bbox.top, block.bbox.x0))
    write_json(config.run_dir / "03-extract/manifest.json", manifest.to_dict())


def translate_blocks(config: RunConfig, manifest: Manifest, translator: Translator) -> None:
    translator.translate(manifest.all_blocks(), config.target_language)
    write_json(config.run_dir / "04-translate/manifest.json", manifest.to_dict())

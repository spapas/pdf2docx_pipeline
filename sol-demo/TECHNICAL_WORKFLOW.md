# Technical workflow: native semantic reconstruction

## 01 — Inspect PDF

`pypdf` reads the PDF object graph and metadata. `pdfplumber` records page dimensions and text-layer coverage. Binary parsing and geometry are deterministic.

Output: `01-inspect/manifest.json`.

## 02 — Render a diagnostic preview

Poppler renders source pages for human inspection and scan-only OCR. These PNGs are QA inputs only. They are never passed to the DOCX writer and the QA gate rejects any embedded Word media.

Output: `02-render/pages/page-N.png`.

## 03 — Extract text and visual semantics

For text PDFs, `pdfplumber.extract_words()` returns text, font data and PDF coordinates. Words are grouped into stable blocks. Small dense vector rectangles are classified as a QR-like visual and represented as `[QR Code]`, which is translated into the target language.

For scan-only pages, the OpenAI vision adapter returns normalized text boxes through a Pydantic schema. OCR does not imply raster output; recovered text still enters the native semantic model.

Output: `03-extract/manifest.json`.

## 04 — Translate and review

Each block is sent with a stable ID, role, page, neighboring context, protected tokens and a capacity hint. The first structured LLM pass translates it. A second independent pass reviews completeness, terminology, names, grammar and protected-token fidelity.

Code rejects missing, duplicate or unexpected IDs and validates dates, amounts, emails, URLs, IBAN-like values and identifiers.

Output: `04-translate/manifest.json`.

## 05 — Reconstruct the semantic layout

The layout detector reads PDF vector lines and rectangles and builds a native layout graph:

1. `pdfplumber.find_tables()` discovers bordered tables.
2. Real cell bounding boxes become explicit grid coordinates.
3. Cells spanning multiple coordinate intervals become Word merges.
4. Long parallel vertical rules form native detail tables even when a PDF omits some horizontal rules.
5. Large vector containers become bordered native tables.
6. Remaining blocks become borderless flow rows or paragraphs.
7. Every source block must be assigned exactly once.

Output: `05-layout/semantic-layout.json`.

## 06 — Build the DOCX

`python-docx` and targeted OOXML create:

- `w:tbl`, `w:tr` and `w:tc` structures;
- explicit DXA table/grid/cell widths;
- real horizontal and vertical cell merges;
- cell borders, padding and shading;
- normal editable paragraphs and runs;
- dynamic row heights.

No page image, VML shape, overlay or fixed-height row is created. When translated text wraps, Word grows the row and moves subsequent content.

Output: `<input>.<target>.docx`.

## 07 — QA

The structural gate opens the DOCX as ZIP/XML and verifies:

- package integrity;
- presence of every translated block;
- protected-token preservation;
- at least one native table for structured forms;
- zero `word/media/*` entries;
- zero VML `shape`/`pict` nodes;
- zero DrawingML objects;
- zero exact-height rows.

If LibreOffice is available, the result is rendered for visual inspection. Rendering creates external QA artifacts only and does not modify the DOCX.

Output: `07-qa/structural.json`, `07-qa/render.json` and optional QA pages.

## 08 — Report

The static HTML report shows stage events, metrics, artifacts, diagnostic source previews, every translation slot and the raster-free QA result.

Output: `index.html`.

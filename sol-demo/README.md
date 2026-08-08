# PDF → translated fully editable DOCX

This project demonstrates an observable, quality-first translation pipeline that reconstructs a PDF as **native Word content only**.

## Hard invariant: no raster mode

The final DOCX may contain:

- normal Word paragraphs and runs;
- native Word tables, rows, cells and merged cells;
- native cell borders and shading;
- headers, footers, sections and page breaks;
- editable textual descriptions such as `[QR Code]` in the target language.

It may not contain:

- a screenshot of a PDF page;
- a masked or graphics-only page background;
- VML overlay text boxes;
- absolutely positioned text over an image;
- fixed-height rows that can clip a longer translation;
- a silent raster/hybrid fallback.

If semantic reconstruction is not possible, the run must fail or request review. It must never flatten the page.

Diagnostic PNGs are generated for OCR and visual QA only. A structural QA gate verifies that none are packaged in the DOCX.

## Quick start

```powershell
cd demo
python -m pip install -e .
pdf2docx-demo ..\invoice.pdf --target el --translator demo --run-dir runs\invoice-native
```

The offline `demo` translator exposes the pipeline without pretending to perform production translation. Untranslated language blocks are marked with `⟦EL DEMO⟧`.

For an actual translation and vision fallback:

```powershell
python -m pip install -e ".[openai]"
$env:OPENAI_API_KEY="..."
pdf2docx-demo ..\bigger.pdf --target el --translator openai --model gpt-5.6-sol --run-dir runs\bigger-native
```

Only `--layout semantic` exists. Raster and hybrid choices are intentionally absent.

## Output tree

```text
runs/<run>/
├── index.html
├── events.jsonl
├── stages.json
├── 01-inspect/manifest.json
├── 02-render/pages/*.png             diagnostic only
├── 03-extract/manifest.json
├── 04-translate/manifest.json
├── 05-layout/semantic-layout.json
├── 06-docx/final-manifest.json
├── 07-qa/structural.json
└── <input>.<language>.docx
```

## Architecture

```text
PDF object model
      │
      ├── text/fonts/bounding boxes
      ├── vector lines and rectangles
      └── scan-only page → vision OCR fallback
      │
      ▼
semantic layout graph
      ├── tables / rows / cells / merges
      ├── flow rows / paragraphs
      ├── headers / footers
      └── visual placeholders
      │
      ▼
LLM translation + independent review
      │
      ▼
deterministic protected-token validation
      │
      ▼
native DOCX reconstruction
      │
      ▼
OOXML raster-free gate + render QA
```

## Code versus LLM

| Concern | Code | LLM |
|---|---:|---:|
| PDF metadata and page geometry | yes | no |
| Vector line/rectangle extraction | yes | no |
| Native table grid and merge inference | yes | optional ambiguity review |
| Text-layer extraction | yes | no |
| Scan-only OCR/layout recovery | optional local OCR | vision fallback |
| Translation and terminology | validation only | yes |
| Names, bilingual collapse and semantic roles | guardrails | yes |
| Dates, amounts, IDs and IBAN preservation | yes | no |
| DOCX tables, cells, borders and styles | yes | no |
| Structural QA | yes | no |
| Visual readability review | render/diff | optional reviewer |

The LLM returns structured records with stable block IDs. It never writes OOXML and never receives authority to move or delete identifiers.

## Handling longer translations

Rows have no exact height. Word is allowed to wrap cell text and grow the row automatically. Subsequent rows move down normally. The implementation does not shrink all text to force the original PDF page count; readability and editability take priority.

The user can therefore edit:

- cell text and paragraphs;
- column widths and row heights;
- borders and shading;
- merged cells;
- typography and alignment;
- page breaks and section geometry.

## Semantic layout artifact

`05-layout/semantic-layout.json` records every native element before DOCX construction:

- element kind and bounding box;
- source grid coordinates;
- row/column spans;
- merged-cell geometry;
- stable text block IDs;
- the explicit `raster_backgrounds_allowed: false` invariant.

This makes layout decisions inspectable and lets a reviewer repair only the affected table or slot.

## Structural QA gate

The run fails QA if the DOCX contains:

- anything under `word/media/`;
- VML `shape`/`pict` elements;
- DrawingML objects;
- exact-height table rows;
- missing translated blocks;
- lost protected tokens;
- no native Word tables.

## OpenAI API integration

The OpenAI adapter uses Responses API structured outputs with Pydantic for translation, independent review and scan-only vision extraction. See the official documentation for [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [text generation](https://developers.openai.com/api/docs/guides/text), and [PDF/file inputs](https://developers.openai.com/api/docs/guides/file-inputs).

## Production extensions

- stronger table topology repair for broken or implied borders;
- native Word drawing shapes for vector diagrams;
- document-family templates for recurring invoices/forms;
- translation memory and approved terminology;
- ELOT 743 transliteration and nominative-name normalization;
- page/slot review UI;
- rendered visual regression and overlap detection;
- explicit human approval for low-confidence legal or financial content.

## Tests

```powershell
python -m unittest discover -s tests -v
```

Tests assert protected-token behavior, native Word tables, editable text, absence of embedded media/VML, and absence of fixed-height rows.

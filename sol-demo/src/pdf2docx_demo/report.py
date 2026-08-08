from __future__ import annotations

import html
import json
from pathlib import Path

from .io_utils import relative_to
from .models import Manifest, RunConfig, StageResult


def _href(path: str | Path, report_dir: Path) -> str:
    return relative_to(Path(path), report_dir)


def _stage_card(stage: StageResult, report_dir: Path) -> str:
    artifacts = "".join(
        f'<li><a href="{html.escape(_href(path, report_dir))}">{html.escape(Path(path).name)}</a></li>'
        for path in stage.artifacts
    )
    metrics = html.escape(json.dumps(stage.metrics, ensure_ascii=False, indent=2))
    warnings = "".join(f"<li>{html.escape(item)}</li>" for item in stage.warnings)
    return f"""
    <section class="stage" id="{html.escape(stage.name)}">
      <div class="stage-head"><span class="status {stage.status}">{stage.status}</span><h2>{html.escape(stage.name)}</h2></div>
      <p>{html.escape(stage.summary)}</p>
      <details><summary>Metrics</summary><pre>{metrics}</pre></details>
      <details><summary>Artifacts</summary><ul>{artifacts or '<li>None</li>'}</ul></details>
      {f'<div class="warning"><ul>{warnings}</ul></div>' if warnings else ''}
    </section>"""


def build_report(
    config: RunConfig,
    manifest: Manifest,
    stages: list[StageResult],
    docx_path: Path,
    qa: dict,
) -> Path:
    report_path = config.run_dir / "index.html"
    page_cards = []
    for page in manifest.pages:
        source = _href(page.image, config.run_dir) if page.image else ""
        page_cards.append(
            f"""
            <article class="page-card">
              <h3>Page {page.number}</h3>
              <figure><figcaption>Diagnostic source preview — QA/OCR only, never embedded in DOCX</figcaption>{f'<img src="{html.escape(source)}">' if source else '<em>Unavailable</em>'}</figure>
              <p>{len(page.blocks)} blocks · {page.chars} PDF characters · text layer: {page.text_layer}</p>
            </article>"""
        )
    rows = []
    for block in manifest.all_blocks():
        warning = "; ".join(block.warnings)
        rows.append(
            "<tr>"
            f"<td>{html.escape(block.id)}</td><td>{block.page}</td><td>{html.escape(block.role)}</td>"
            f"<td>{html.escape(block.source_text)}</td><td>{html.escape(block.translated_text)}</td>"
            f"<td>{block.confidence:.2f}</td><td>{html.escape(warning)}</td></tr>"
        )
    stage_html = "".join(_stage_card(stage, config.run_dir) for stage in stages)
    qa_json = html.escape(json.dumps(qa, ensure_ascii=False, indent=2))
    docx_href = html.escape(_href(docx_path, config.run_dir))
    report_path.write_text(
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PDF → translated DOCX pipeline report</title>
<style>
:root{{--ink:#172033;--muted:#607086;--panel:#fff;--bg:#f4f7fb;--accent:#2f67d8;--ok:#16794a;--warn:#a25a00}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 Inter,Segoe UI,Arial,sans-serif}}
header{{padding:40px max(24px,calc((100vw - 1280px)/2));background:linear-gradient(135deg,#112040,#285fc7);color:white}}
header h1{{margin:0 0 8px;font-size:34px}} header p{{max-width:850px;margin:0;opacity:.9}}
main{{max-width:1280px;margin:auto;padding:28px}} .hero{{display:grid;grid-template-columns:2fr 1fr;gap:18px}}
.panel,.stage,.page-card{{background:var(--panel);border:1px solid #dfe6ef;border-radius:14px;padding:18px;box-shadow:0 4px 18px #18345c0c}}
.download{{display:inline-block;padding:10px 16px;border-radius:9px;background:var(--accent);color:white;text-decoration:none;font-weight:700}}
.timeline{{display:grid;gap:12px;margin:22px 0}} .stage-head{{display:flex;align-items:center;gap:10px}} .stage-head h2{{margin:0}}
.status{{font-size:12px;font-weight:800;text-transform:uppercase;padding:4px 8px;border-radius:99px;background:#e9eef6}} .status.ok{{background:#dcf5e8;color:var(--ok)}} .status.warning{{background:#fff0d5;color:var(--warn)}}
pre{{white-space:pre-wrap;background:#111a2a;color:#dce8ff;padding:14px;border-radius:8px;overflow:auto}}
.pages{{display:grid;gap:18px}} .compare{{display:grid;grid-template-columns:1fr 1fr;gap:12px}} figure{{margin:0}} figcaption{{font-weight:700;margin-bottom:6px}} img{{display:block;width:100%;height:auto;border:1px solid #d9e1eb}}
.table-wrap{{overflow:auto;max-height:700px;border:1px solid #dfe6ef;border-radius:10px}} table{{border-collapse:collapse;width:100%;background:white}} th,td{{padding:8px;border-bottom:1px solid #e5eaf1;text-align:left;vertical-align:top}} th{{position:sticky;top:0;background:#eaf0fa;z-index:2}} td:nth-child(4),td:nth-child(5){{min-width:280px}}
.warning{{background:#fff4dc;border-left:4px solid #e28b00;padding:8px 12px;margin-top:12px}} details{{margin-top:8px}} summary{{cursor:pointer;font-weight:700}}
@media(max-width:800px){{.hero,.compare{{grid-template-columns:1fr}} main{{padding:14px}}}}
</style></head>
<body><header><h1>Observable PDF → native editable DOCX</h1><p>Raster page backgrounds are forbidden. The DOCX is reconstructed from native Word tables, cells, borders and paragraphs; diagnostic PNGs are never embedded.</p></header>
<main>
<section class="hero"><div class="panel"><h2>Run</h2><p><strong>Input:</strong> {html.escape(config.input_pdf.name)}<br><strong>Target:</strong> {html.escape(config.target_language)}<br><strong>Translator:</strong> {html.escape(config.translator)}<br><strong>Model:</strong> {html.escape(config.model)}</p><a class="download" href="{docx_href}">Download generated DOCX</a></div><div class="panel"><h2>Result</h2><p><strong>QA pass:</strong> {qa.get('pass')}<br><strong>Pages:</strong> {len(manifest.pages)}<br><strong>Blocks:</strong> {len(manifest.all_blocks())}</p><details><summary>Full QA JSON</summary><pre>{qa_json}</pre></details></div></section>
<h2>Pipeline timeline</h2><div class="timeline">{stage_html}</div>
<h2>Diagnostic source previews</h2><div class="pages">{''.join(page_cards)}</div>
<h2>Source → translation slots</h2><div class="table-wrap"><table><thead><tr><th>ID</th><th>Page</th><th>Role</th><th>Source</th><th>Translation</th><th>Confidence</th><th>Warnings</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
</main></body></html>""",
        encoding="utf-8",
    )
    return report_path

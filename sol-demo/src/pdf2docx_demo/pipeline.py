from __future__ import annotations

import json
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Iterator

from .docx_writer import build_native_docx
from .io_utils import write_json
from .models import Manifest, RunConfig, StageResult
from .qa import render_docx_if_available, structural_qa
from .report import build_report
from .semantic_layout import extract_semantic_layout
from .stages import extract_blocks, inspect_pdf, render_pages, translate_blocks
from .translators import build_translator


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ObservablePipeline:
    def __init__(self, config: RunConfig) -> None:
        self.config = config
        self.config.run_dir.mkdir(parents=True, exist_ok=True)
        self.stages: list[StageResult] = []
        self.event_path = self.config.run_dir / "events.jsonl"
        self.event_path.write_text("", encoding="utf-8")

    def _event(self, event: str, stage: str, payload: dict | None = None) -> None:
        record = {"time": _now(), "event": event, "stage": stage, "payload": payload or {}}
        with self.event_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"[{record['time']}] {event.upper():8s} {stage}")

    @contextmanager
    def stage(self, name: str, summary: str) -> Iterator[dict]:
        started = _now()
        tick = perf_counter()
        state = {"artifacts": [], "metrics": {}, "warnings": []}
        self._event("start", name)
        try:
            yield state
            status = "warning" if state["warnings"] else "ok"
        except Exception as exc:
            self._event("error", name, {"error": str(exc)})
            state["warnings"].append(traceback.format_exc())
            status = "error"
            result = StageResult(
                name=name,
                status=status,
                summary=summary,
                started_at=started,
                ended_at=_now(),
                artifacts=state["artifacts"],
                metrics={**state["metrics"], "duration_seconds": round(perf_counter() - tick, 3)},
                warnings=state["warnings"],
            )
            self.stages.append(result)
            write_json(self.config.run_dir / "stages.json", self.stages)
            raise
        result = StageResult(
            name=name,
            status=status,
            summary=summary,
            started_at=started,
            ended_at=_now(),
            artifacts=state["artifacts"],
            metrics={**state["metrics"], "duration_seconds": round(perf_counter() - tick, 3)},
            warnings=state["warnings"],
        )
        self.stages.append(result)
        write_json(self.config.run_dir / "stages.json", self.stages)
        self._event("finish", name, {"status": status, "metrics": result.metrics})

    def run(self) -> tuple[Manifest, Path, Path]:
        config = self.config
        with self.stage("01 Inspect PDF", "Read metadata, geometry and text-layer coverage deterministically.") as step:
            manifest = inspect_pdf(config)
            step["artifacts"].append(str(config.run_dir / "01-inspect/manifest.json"))
            step["metrics"] = {
                "pages": len(manifest.pages),
                "pages_with_text_layer": sum(page.text_layer for page in manifest.pages),
                "source_sha256": manifest.source_sha256,
            }

        with self.stage("02 Render source preview", "Render diagnostic PNGs for OCR and visual QA; never embed them in the DOCX.") as step:
            images = render_pages(config, manifest)
            step["artifacts"].extend(images)
            step["artifacts"].append(str(config.run_dir / "02-render/render.json"))
            step["metrics"] = {"images": len(images), "dpi": config.render_dpi}

        with self.stage("03 Extract layout blocks", "Extract words and PDF-space geometry; use vision only for scan-only pages.") as step:
            extract_blocks(config, manifest)
            step["artifacts"].append(str(config.run_dir / "03-extract/manifest.json"))
            empty_pages = [page.number for page in manifest.pages if not page.blocks]
            if empty_pages:
                step["warnings"].append(
                    f"No blocks on pages {empty_pages}. Use --translator openai for vision OCR or add a local OCR adapter."
                )
            step["metrics"] = {
                "blocks": len(manifest.all_blocks()),
                "empty_pages": empty_pages,
                "roles": _role_counts(manifest),
            }

        with self.stage("04 Translate", "Translate semantic slots and validate protected identifiers.") as step:
            translator = build_translator(config.translator, config.model)
            translate_blocks(config, manifest, translator)
            step["artifacts"].append(str(config.run_dir / "04-translate/manifest.json"))
            warnings = sum(bool(block.warnings) for block in manifest.all_blocks())
            if config.translator == "demo":
                step["warnings"].append(
                    "Offline demo translator is intentionally not production translation; use --translator openai."
                )
            step["metrics"] = {
                "translator": translator.name,
                "model": config.model if translator.name == "openai" else None,
                "translated_blocks": len(manifest.all_blocks()),
                "blocks_with_warnings": warnings,
            }

        with self.stage("05 Reconstruct semantic layout", "Detect native tables, cells, merges, borders and flow rows from PDF vectors.") as step:
            layout = extract_semantic_layout(config, manifest)
            layout_path = config.run_dir / "05-layout/semantic-layout.json"
            step["artifacts"].append(str(layout_path))
            step["metrics"] = {
                "layout_mode": layout["mode"],
                "native_elements": sum(len(page["elements"]) for page in layout["pages"]),
                "raster_backgrounds_allowed": layout["raster_backgrounds_allowed"],
            }

        with self.stage("06 Build native DOCX", "Create only native Word paragraphs, tables, cells, merges and borders.") as step:
            if config.layout != "semantic":
                raise ValueError("Raster and hybrid layouts are forbidden; use --layout semantic")
            docx_path = config.run_dir / f"{config.input_pdf.stem}.{config.target_language}.docx"
            build_native_docx(manifest, layout, docx_path)
            write_json(config.run_dir / "06-docx/final-manifest.json", manifest.to_dict())
            step["artifacts"].extend([str(docx_path), str(config.run_dir / "06-docx/final-manifest.json")])
            step["metrics"] = {
                "editable_text_blocks": len(manifest.all_blocks()),
                "native_tables": sum(
                    element["kind"] == "table" for page in layout["pages"] for element in page["elements"]
                ),
                "page_background_images": 0,
                "pages": len(manifest.pages),
                "layout_mode": config.layout,
            }

        with self.stage("07 QA", "Validate OOXML, translation coverage, protected tokens and optional final rendering.") as step:
            qa = structural_qa(config, manifest, docx_path)
            render = render_docx_if_available(config, docx_path)
            step["artifacts"].extend(
                [str(config.run_dir / "07-qa/structural.json"), str(config.run_dir / "07-qa/render.json")]
            )
            if render.get("pdf"):
                step["artifacts"].append(render["pdf"])
            step["artifacts"].extend(render.get("images", []))
            if not render.get("available"):
                step["warnings"].append(render.get("reason", "Final visual renderer unavailable"))
            if qa.get("offline_demo_markers"):
                step["warnings"].append(f"{qa['offline_demo_markers']} offline demo markers remain")
            step["metrics"] = {"structural_pass": qa["pass"], "visual_render": render.get("available", False)}

        with self.stage("08 Report", "Generate a self-contained, step-by-step HTML inspection report.") as step:
            report_path = build_report(config, manifest, self.stages, docx_path, qa)
            step["artifacts"].append(str(report_path))
            step["metrics"] = {"report": str(report_path.resolve())}
        # Rebuild once so the report includes its own stage card.
        report_path = build_report(config, manifest, self.stages, docx_path, qa)
        return manifest, docx_path, report_path


def _role_counts(manifest: Manifest) -> dict[str, int]:
    counts: dict[str, int] = {}
    for block in manifest.all_blocks():
        counts[block.role] = counts.get(block.role, 0) + 1
    return counts

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .models import RunConfig
from .pipeline import ObservablePipeline


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="pdf2docx-demo",
        description="Observable PDF -> translated editable DOCX pipeline",
    )
    result.add_argument("input_pdf", type=Path)
    result.add_argument("--target", default="el", help="ISO-like target language code")
    result.add_argument("--source", default="auto", help="Source language or auto")
    result.add_argument("--translator", choices=["demo", "identity", "openai"], default="demo")
    result.add_argument("--model", default=os.getenv("OPENAI_MODEL", "gpt-5.6-sol"))
    result.add_argument("--run-dir", type=Path, default=None)
    result.add_argument("--dpi", type=int, default=144)
    result.add_argument("--layout", choices=["semantic"], default="semantic")
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    input_pdf = args.input_pdf.resolve()
    if not input_pdf.exists():
        raise SystemExit(f"Input PDF not found: {input_pdf}")
    run_dir = (args.run_dir or Path("runs") / f"{input_pdf.stem}-{args.target}-{args.translator}").resolve()
    config = RunConfig(
        input_pdf=input_pdf,
        run_dir=run_dir,
        source_language=args.source,
        target_language=args.target,
        translator=args.translator,
        model=args.model,
        render_dpi=args.dpi,
        layout=args.layout,
    )
    _, docx, report = ObservablePipeline(config).run()
    print(f"\nDOCX : {docx.resolve()}")
    print(f"REPORT: {report.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

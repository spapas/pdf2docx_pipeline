from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class BBox:
    """PDF-space bounding box, in points, origin at top-left."""

    x0: float
    top: float
    x1: float
    bottom: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.bottom - self.top)


@dataclass(slots=True)
class TextBlock:
    id: str
    page: int
    source_text: str
    bbox: BBox
    font_name: str = "Arial"
    font_size: float = 9.0
    role: str = "body"
    translated_text: str = ""
    confidence: float = 1.0
    protected_tokens: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Page:
    number: int
    width: float
    height: float
    chars: int
    text_layer: bool
    image: str | None = None
    blocks: list[TextBlock] = field(default_factory=list)


@dataclass(slots=True)
class Manifest:
    source_pdf: str
    source_sha256: str
    source_language: str
    target_language: str
    pages: list[Page]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Manifest":
        pages: list[Page] = []
        for raw_page in data["pages"]:
            blocks = []
            for raw_block in raw_page.get("blocks", []):
                raw_block = dict(raw_block)
                raw_block["bbox"] = BBox(**raw_block["bbox"])
                blocks.append(TextBlock(**raw_block))
            raw_page = dict(raw_page)
            raw_page["blocks"] = blocks
            pages.append(Page(**raw_page))
        return cls(
            source_pdf=data["source_pdf"],
            source_sha256=data["source_sha256"],
            source_language=data["source_language"],
            target_language=data["target_language"],
            pages=pages,
            metadata=data.get("metadata", {}),
        )

    def all_blocks(self) -> list[TextBlock]:
        return [block for page in self.pages for block in page.blocks]


@dataclass(slots=True)
class StageResult:
    name: str
    status: str
    summary: str
    started_at: str
    ended_at: str
    artifacts: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class RunConfig:
    input_pdf: Path
    run_dir: Path
    source_language: str = "auto"
    target_language: str = "el"
    translator: str = "demo"
    model: str = "gpt-5.6-sol"
    render_dpi: int = 144
    layout: str = "semantic"

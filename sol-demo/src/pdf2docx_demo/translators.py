from __future__ import annotations

import base64
import json
import os
from abc import ABC, abstractmethod
from pathlib import Path

from pydantic import BaseModel, Field

from .models import BBox, TextBlock
from .translation_rules import TRANSLATION_POLICY, missing_protected_tokens, protected_tokens


class Translator(ABC):
    name: str

    @abstractmethod
    def translate(self, blocks: list[TextBlock], target_language: str) -> None:
        """Mutate blocks with translated_text, confidence, warnings."""


class IdentityTranslator(Translator):
    name = "identity"

    def translate(self, blocks: list[TextBlock], target_language: str) -> None:
        for block in blocks:
            block.translated_text = block.source_text
            block.protected_tokens = protected_tokens(block.source_text)


class DemoTranslator(Translator):
    """Offline adapter that makes the pipeline inspectable without pretending to be MT."""

    name = "demo"
    GLOSSARY = {
        "Είδος Παραστατικού": "Είδος παραστατικού",
        "Παραστατικό": "Αριθμός παραστατικού",
        "Ημερομηνία": "Ημερομηνία",
        "Σελίδα": "Σελίδα",
        "Στοιχεία Πελάτη": "Στοιχεία πελάτη",
        "Στοιχεία Παραστατικού": "Στοιχεία παραστατικού",
        "INVOICE": "ΤΙΜΟΛΟΓΙΟ",
        "Document Type": "Τύπος εγγράφου",
        "Customer Details": "Στοιχεία πελάτη",
        "Remarks": "Παρατηρήσεις",
        "Code": "Κωδικός",
        "Description": "Περιγραφή",
        "Quantity": "Ποσότητα",
        "Total Amount": "Συνολικό ποσό",
        "[QR Code]": "[Κωδικός QR]",
    }

    def translate(self, blocks: list[TextBlock], target_language: str) -> None:
        for block in blocks:
            block.protected_tokens = protected_tokens(block.source_text)
            exact = self.GLOSSARY.get(block.source_text.strip())
            if exact:
                block.translated_text = exact
                block.confidence = 0.95
            elif not any(ch.isalpha() for ch in block.source_text):
                block.translated_text = block.source_text
                block.confidence = 1.0
            else:
                block.translated_text = f"⟦{target_language.upper()} DEMO⟧ {block.source_text}"
                block.confidence = 0.0
                block.warnings.append("Offline demo marker: no machine translation was performed")


class SegmentIn(BaseModel):
    id: str
    page: int
    role: str
    source: str
    protected_tokens: list[str]
    max_chars_hint: int
    context_before: str = ""
    context_after: str = ""


class SegmentOut(BaseModel):
    id: str
    translation: str
    confidence: float = Field(ge=0.0, le=1.0)
    notes: list[str] = Field(default_factory=list)


class TranslationBatch(BaseModel):
    segments: list[SegmentOut]


class ReviewIn(BaseModel):
    id: str
    source: str
    draft_translation: str
    protected_tokens: list[str]
    context_before: str = ""
    context_after: str = ""


class ReviewOut(BaseModel):
    id: str
    approved: bool
    corrected_translation: str
    confidence: float = Field(ge=0.0, le=1.0)
    issues: list[str] = Field(default_factory=list)


class ReviewBatch(BaseModel):
    segments: list[ReviewOut]


class OpenAITranslator(Translator):
    name = "openai"

    def __init__(self, model: str, batch_size: int = 30) -> None:
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is required for --translator openai")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("Install the optional dependency: pip install -e '.[openai]'") from exc
        self.client = OpenAI()
        self.model = model
        self.batch_size = batch_size

    def translate(self, blocks: list[TextBlock], target_language: str) -> None:
        for offset in range(0, len(blocks), self.batch_size):
            batch = blocks[offset : offset + self.batch_size]
            payload = []
            for local_index, block in enumerate(batch):
                block.protected_tokens = protected_tokens(block.source_text)
                payload.append(
                    SegmentIn(
                        id=block.id,
                        page=block.page,
                        role=block.role,
                        source=block.source_text,
                        protected_tokens=block.protected_tokens,
                        max_chars_hint=max(len(block.source_text), int(block.bbox.width / max(block.font_size * 0.5, 1))),
                        context_before=batch[local_index - 1].source_text if local_index else "",
                        context_after=batch[local_index + 1].source_text if local_index + 1 < len(batch) else "",
                    ).model_dump()
                )
            response = self.client.responses.parse(
                model=self.model,
                reasoning={"effort": "high"},
                input=[
                    {
                        "role": "developer",
                        "content": TRANSLATION_POLICY.format(target_language=target_language),
                    },
                    {
                        "role": "user",
                        "content": "Translate the JSON segments. Return every id exactly once.\n"
                        + json.dumps(payload, ensure_ascii=False),
                    },
                ],
                text_format=TranslationBatch,
            )
            parsed = response.output_parsed
            if parsed is None:
                raise RuntimeError("Model returned no parsed structured output")
            by_id = {item.id: item for item in parsed.segments}
            expected = {block.id for block in batch}
            if set(by_id) != expected:
                raise RuntimeError(f"LLM id mismatch: expected {sorted(expected)}, got {sorted(by_id)}")
            for block in batch:
                item = by_id[block.id]
                block.translated_text = item.translation
                block.confidence = item.confidence
                block.warnings.extend(item.notes)
                missing = missing_protected_tokens(block.source_text, item.translation)
                if missing:
                    block.warnings.append(f"Missing protected tokens: {missing}")
        self._review(blocks, target_language)

    def _review(self, blocks: list[TextBlock], target_language: str) -> None:
        """Independent structured second pass; corrections remain slot-addressable."""
        for offset in range(0, len(blocks), self.batch_size):
            batch = blocks[offset : offset + self.batch_size]
            payload = []
            for local_index, block in enumerate(batch):
                payload.append(
                    ReviewIn(
                        id=block.id,
                        source=block.source_text,
                        draft_translation=block.translated_text,
                        protected_tokens=block.protected_tokens,
                        context_before=batch[local_index - 1].source_text if local_index else "",
                        context_after=batch[local_index + 1].source_text if local_index + 1 < len(batch) else "",
                    ).model_dump()
                )
            response = self.client.responses.parse(
                model=self.model,
                reasoning={"effort": "high"},
                input=[
                    {
                        "role": "developer",
                        "content": (
                            f"You are the independent QA reviewer for translations into {target_language}. "
                            "Check semantic completeness, terminology, names, grammar, protected-token fidelity, "
                            "and fit-conscious concision. Return every id exactly once. If the draft is correct, "
                            "copy it unchanged into corrected_translation. Never alter identifiers or amounts."
                        ),
                    },
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                text_format=ReviewBatch,
            )
            parsed = response.output_parsed
            if parsed is None:
                raise RuntimeError("Review model returned no parsed structured output")
            by_id = {item.id: item for item in parsed.segments}
            if set(by_id) != {block.id for block in batch}:
                raise RuntimeError("LLM review id mismatch")
            for block in batch:
                item = by_id[block.id]
                block.translated_text = item.corrected_translation
                block.confidence = min(block.confidence, item.confidence)
                if not item.approved:
                    block.warnings.extend(f"Reviewer: {issue}" for issue in item.issues)
                missing = missing_protected_tokens(block.source_text, block.translated_text)
                if missing:
                    block.warnings.append(f"Reviewer output missing protected tokens: {missing}")


class VisionLine(BaseModel):
    text: str
    x0: float = Field(ge=0, le=1)
    top: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)
    bottom: float = Field(ge=0, le=1)
    role: str = "body"
    visual_description: str | None = None


class VisionPage(BaseModel):
    lines: list[VisionLine]


class OpenAIVisionExtractor:
    """Optional OCR/layout fallback for pages with no useful PDF text layer."""

    def __init__(self, model: str) -> None:
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is required for vision extraction")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("Install the optional dependency: pip install -e '.[openai]'") from exc
        self.client = OpenAI()
        self.model = model

    def extract(self, image_path: Path, page: int, width: float, height: float) -> list[TextBlock]:
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        response = self.client.responses.parse(
            model=self.model,
            reasoning={"effort": "high"},
            input=[
                {
                    "role": "developer",
                    "content": (
                        "Perform faithful OCR and layout analysis. Return one line per visible text line, "
                        "normalized bounding boxes, semantic role, and square-bracket descriptions for "
                        "signatures, stamps, QR codes, logos, and other non-text marks. Do not translate."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": f"Analyze source page {page}."},
                        {
                            "type": "input_image",
                            "image_url": f"data:image/png;base64,{encoded}",
                            "detail": "original",
                        },
                    ],
                },
            ],
            text_format=VisionPage,
        )
        parsed = response.output_parsed
        if parsed is None:
            raise RuntimeError("Vision model returned no parsed output")
        blocks = []
        for index, line in enumerate(parsed.lines, 1):
            text = line.text
            if line.visual_description:
                text = f"{text} [{line.visual_description}]".strip()
            blocks.append(
                TextBlock(
                    id=f"p{page:03d}-v{index:04d}",
                    page=page,
                    source_text=text,
                    bbox=BBox(line.x0 * width, line.top * height, line.x1 * width, line.bottom * height),
                    role=line.role,
                    confidence=0.75,
                )
            )
        return blocks


def build_translator(name: str, model: str) -> Translator:
    if name == "openai":
        return OpenAITranslator(model=model)
    if name == "identity":
        return IdentityTranslator()
    if name == "demo":
        return DemoTranslator()
    raise ValueError(f"Unknown translator: {name}")

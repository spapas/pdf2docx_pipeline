from __future__ import annotations
import os
from pathlib import Path

import anthropic

from schema import Page, Block, PAGE_BLOCKS_JSON_SCHEMA
from providers.base import VisionProvider
from providers._common import TOOL_NAME, SYSTEM_PROMPT, TOOL_DESCRIPTION, b64_image, ocr_hint_text, fix_prompt_text

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")


class AnthropicProvider(VisionProvider):
    name = "anthropic"

    def __init__(self, model: str | None = None):
        self.client = anthropic.Anthropic()
        self.model = model or MODEL
        self.tool_def = {
            "name": TOOL_NAME,
            "description": TOOL_DESCRIPTION,
            "input_schema": PAGE_BLOCKS_JSON_SCHEMA,
            # grammar-constrained sampling: εγγυάται σχηματική εγκυρότητα
            # στο επίπεδο του ίδιου του API, όχι μόνο εκπαιδευμένη συμπεριφορά.
            "strict": True,
        }

    def _call(self, image_path, user_text: str) -> Page:
        img_b64, media_type = b64_image(image_path)
        message = self.client.messages.create(
            model=self.model,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=[self.tool_def],
            tool_choice={"type": "tool", "name": TOOL_NAME},
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": img_b64}},
                    {"type": "text", "text": user_text},
                ],
            }],
        )
        tool_use = next(b for b in message.content if b.type == "tool_use")
        blocks = [Block.from_dict(b) for b in tool_use.input["blocks"]]
        return Page(blocks=blocks, source_image=str(image_path))

    def extract_page_blocks(self, image_path, ocr_draft_text: str) -> Page:
        return self._call(image_path, ocr_hint_text(ocr_draft_text))

    def fix_page_blocks(self, image_path, previous_blocks_json: dict, diff_note: str) -> Page:
        return self._call(image_path, fix_prompt_text(diff_note, previous_blocks_json))

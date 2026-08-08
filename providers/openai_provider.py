"""
OpenAI provider. Χρησιμοποιεί Chat Completions με function calling
(tool_choice σε συγκεκριμένη function) -- εννοιολογικά ταυτόσημο με το
Anthropic tool_choice:{"type":"tool", ...}, αλλά ΔΙΑΦΟΡΕΤΙΚΟ shape στο
response: το OpenAI επιστρέφει τα arguments σαν JSON STRING, όχι σαν
ήδη-parsed dict (το Anthropic SDK κάνει αυτό το parsing για σένα).
Γι' αυτό εδώ κάνουμε ρητό json.loads(), κάτι που ΔΕΝ χρειάστηκε στο
anthropic_provider.py.

ΣΗΜΕΙΩΣΗ για strict mode: το OpenAI Structured Outputs (strict:true)
απαιτεί το JSON Schema να έχει additionalProperties:false παντού και
ΟΛΑ τα πεδία "required" (προαιρετικά πεδία δηλώνονται με nullable type,
όχι με απουσία από το required array). Το δικό μας PAGE_BLOCKS_JSON_SCHEMA
(schema.py) δεν είναι ακόμα διαμορφωμένο έτσι, οπότε ΕΔΩ τρέχουμε ΧΩΡΙΣ
strict:true (best-effort, όχι grammar-guaranteed). Αν θες την πλήρη
εγγύηση, προσάρμοσε το schema και βάλε strict:true + additionalProperties:false.
"""

from __future__ import annotations
import json
import os

from openai import OpenAI

from schema import Page, Block, PAGE_BLOCKS_JSON_SCHEMA
from providers.base import VisionProvider
from providers._common import TOOL_NAME, SYSTEM_PROMPT, TOOL_DESCRIPTION, b64_image, ocr_hint_text, fix_prompt_text

MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")  # έλεγξε το τρέχον state-of-the-art στο platform.openai.com/docs/models


class OpenAIProvider(VisionProvider):
    """
    Base για OpenAI-compatible chat-completions APIs. Το OpenAI SDK
    δέχεται custom base_url, οπότε το ίδιο SDK/κλάση χρησιμεύει και για
    DeepSeek και OpenRouter (βλ. deepseek_provider.py, openrouter_provider.py)
    -- αυτά ΔΕΝ έχουν δικό τους SDK, μιλάνε το ίδιο "OpenAI-compatible"
    πρωτόκολλο, οπότε δεν έχει νόημα να ξαναγράψουμε την _call() τρεις φορές.
    """
    name = "openai"

    def __init__(self, model: str | None = None, base_url: str | None = None, api_key: str | None = None):
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.model = model or MODEL
        self.tool_def = {
            "type": "function",
            "function": {
                "name": TOOL_NAME,
                "description": TOOL_DESCRIPTION,
                "parameters": PAGE_BLOCKS_JSON_SCHEMA,
            },
        }

    def _call(self, image_path, user_text: str) -> Page:
        img_b64, media_type = b64_image(image_path)
        response = self.client.chat.completions.create(
            model=self.model,
            max_tokens=4096,
            tools=[self.tool_def],
            tool_choice={"type": "function", "function": {"name": TOOL_NAME}},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{img_b64}"}},
                        {"type": "text", "text": user_text},
                    ],
                },
            ],
        )
        tool_call = response.choices[0].message.tool_calls[0]
        args = json.loads(tool_call.function.arguments)  # <- εδώ κάνουμε το parsing ΕΜΕΙΣ
        blocks = [Block.from_dict(b) for b in args["blocks"]]
        return Page(blocks=blocks, source_image=str(image_path))

    def extract_page_blocks(self, image_path, ocr_draft_text: str) -> Page:
        return self._call(image_path, ocr_hint_text(ocr_draft_text))

    def fix_page_blocks(self, image_path, previous_blocks_json: dict, diff_note: str) -> Page:
        return self._call(image_path, fix_prompt_text(diff_note, previous_blocks_json))

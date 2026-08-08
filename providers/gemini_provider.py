"""
Google Gemini provider, μέσω του νέου ενοποιημένου SDK `google-genai`.

ΣΗΜΕΙΩΣΗ σχεδίασης (κάτι που δεν ήξερα πριν το ελέγξω): παλαιότερα το
Gemini function calling δεχόταν μόνο το δικό του "OpenAPI-style" Schema
object (types.Schema, με ΚΕΦΑΛΑΙΑ types όπως "OBJECT"/"STRING"). Το
τρέχον SDK έχει `FunctionDeclaration.parameters_json_schema`, που δέχεται
απευθείας το κανονικό JSON Schema μας (PAGE_BLOCKS_JSON_SCHEMA) χωρίς
καμία μετατροπή. Το ελέγξαμε live στο SDK πριν το γράψουμε -- η
τεκμηρίωση εξελίσσεται γρήγορα, οπότε αν κάτι εδώ σπάσει, πρώτο βήμα
είναι `python -c "from google.genai import types; print(types.FunctionDeclaration.model_fields)"`
για να δεις τι δέχεται η δική σου εγκατεστημένη έκδοση.

Το tool_choice εδώ λέγεται function_calling_config.mode="ANY" +
allowed_function_names -- εννοιολογικά ίδιο με το Anthropic tool_choice
{"type":"tool", ...} και το OpenAI tool_choice {"type":"function", ...}.
"""

from __future__ import annotations
import os
from pathlib import Path

from google import genai
from google.genai import types

from schema import Page, Block, PAGE_BLOCKS_JSON_SCHEMA
from providers.base import VisionProvider
from providers._common import TOOL_NAME, SYSTEM_PROMPT, TOOL_DESCRIPTION, ocr_hint_text, fix_prompt_text

MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")  # έλεγξε το τρέχον στο ai.google.dev/gemini-api/docs/models


class GeminiProvider(VisionProvider):
    name = "gemini"

    def __init__(self, model: str | None = None):
        self.client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
        self.model = model or MODEL
        self.function_decl = types.FunctionDeclaration(
            name=TOOL_NAME,
            description=TOOL_DESCRIPTION,
            parameters_json_schema=PAGE_BLOCKS_JSON_SCHEMA,
        )

    def _call(self, image_path, user_text: str) -> Page:
        image_bytes = Path(image_path).read_bytes()
        media_type = "image/png" if str(image_path).lower().endswith("png") else "image/jpeg"

        response = self.client.models.generate_content(
            model=self.model,
            contents=[
                types.Content(role="user", parts=[
                    types.Part.from_bytes(data=image_bytes, mime_type=media_type),
                    types.Part.from_text(text=user_text),
                ]),
            ],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                tools=[types.Tool(function_declarations=[self.function_decl])],
                tool_config=types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(
                        mode="ANY",
                        allowed_function_names=[TOOL_NAME],
                    )
                ),
            ),
        )
        call = response.candidates[0].content.parts[0].function_call
        blocks = [Block.from_dict(b) for b in call.args["blocks"]]
        return Page(blocks=blocks, source_image=str(image_path))

    def extract_page_blocks(self, image_path, ocr_draft_text: str) -> Page:
        return self._call(image_path, ocr_hint_text(ocr_draft_text))

    def fix_page_blocks(self, image_path, previous_blocks_json: dict, diff_note: str) -> Page:
        return self._call(image_path, fix_prompt_text(diff_note, previous_blocks_json))

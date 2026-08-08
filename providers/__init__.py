"""
Factory: επιστρέφει το κατάλληλο VisionProvider βάσει ονόματος.

    from providers import get_provider
    provider = get_provider("anthropic")   # ή "openai", "gemini", "deepseek", "openrouter"
    page = provider.extract_page_blocks(image_path, ocr_draft_text)

Η επιλογή του provider ΔΕΝ αλλάζει τίποτα στο υπόλοιπο pipeline
(docx_builder.py, verify.py) -- όλοι επιστρέφουν το ίδιο Page/Block
σχήμα (schema.py).
"""

from __future__ import annotations
from providers.base import VisionProvider

_REGISTRY = {
    "anthropic": "providers.anthropic_provider.AnthropicProvider",
    "openai": "providers.openai_provider.OpenAIProvider",
    "gemini": "providers.gemini_provider.GeminiProvider",
    "deepseek": "providers.deepseek_provider.DeepSeekProvider",
    "openrouter": "providers.openrouter_provider.OpenRouterProvider",
}


def get_provider(name: str, model: str | None = None) -> VisionProvider:
    if name not in _REGISTRY:
        raise ValueError(
            f"Άγνωστο provider '{name}'. Διαθέσιμα: {sorted(_REGISTRY)}. "
            f"(Σημείωση: το 'opencode' δεν είναι hosted model API -- δες README.md § OpenCode.)"
        )
    module_path, class_name = _REGISTRY[name].rsplit(".", 1)
    import importlib
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    return cls(model=model)

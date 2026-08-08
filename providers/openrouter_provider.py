"""
OpenRouter provider.

Το OpenRouter δεν είναι δικό του μοντέλο -- είναι ένα ενιαίο,
OpenAI-compatible endpoint που δρομολογεί σε δεκάδες providers
(OpenAI, Anthropic, Google, Meta, Mistral, κ.ά.) με ένα μόνο API key.
Χρήσιμο όταν θες να δοκιμάσεις γρήγορα διαφορετικά μοντέλα χωρίς να
ανοίγεις λογαριασμό σε κάθε provider ξεχωριστά.

ΠΡΟΣΟΧΗ: όχι όλα τα μοντέλα που δρομολογεί το OpenRouter υποστηρίζουν
ΚΑΙ εικόνα ΚΑΙ forced tool/function calling ταυτόχρονα -- αυτό εξαρτάται
από το underlying μοντέλο, όχι από το OpenRouter καθαυτό. Διάλεξε ρητά
ένα μοντέλο που ξέρεις ότι τα κάνει και τα δύο (π.χ. κάτι στην οικογένεια
GPT-4o/GPT-5, Claude, ή Gemini μέσω OpenRouter) -- δες τη λίστα με
δυνατότητες ανά μοντέλο στο openrouter.ai/models (φίλτρο "tools" + "vision").
"""

from __future__ import annotations
import os

from providers.openai_provider import OpenAIProvider

BASE_URL = "https://openrouter.ai/api/v1"
MODEL = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o")  # ΠΡΕΠΕΙ να υποστηρίζει vision + tools, βλ. openrouter.ai/models


class OpenRouterProvider(OpenAIProvider):
    name = "openrouter"

    def __init__(self, model: str | None = None):
        super().__init__(
            model=model or MODEL,
            base_url=BASE_URL,
            api_key=os.environ.get("OPENROUTER_API_KEY"),
        )

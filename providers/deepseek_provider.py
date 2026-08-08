"""
DeepSeek provider.

ΣΗΜΑΝΤΙΚΗ, ΕΙΛΙΚΡΙΝΗΣ ΣΗΜΕΙΩΣΗ (έλεγξα, δεν υποθέτω): η υποστήριξη
εικόνας (vision) στο επίσημο, hosted DeepSeek API είναι αβέβαιη/πρόσφατη
και οι πηγές που βρήκα διαφωνούν -- κάποιες λένε ότι το V4 έχει πλέον
multimodal δυνατότητες, άλλες λένε ότι το δημόσιο hosted API παραμένει
ΜΟΝΟ ΚΕΙΜΕΝΟ και ότι το vision είναι ακόμα σε research/gray-test φάση.
Το πράγμα αλλάζει γρήγορα -- ΕΛΕΓΞΕ ο ίδιος το επίσημο docs
(https://api-docs.deepseek.com) πριν βασιστείς σε αυτό.

Γι' αυτό ο κώδικας εδώ ΔΟΚΙΜΑΖΕΙ να στείλει εικόνα με το ίδιο content
block format του OpenAI (image_url/base64) -- αν το API σου απορρίψει
το αίτημα, θα πάρεις καθαρό error από το ίδιο το DeepSeek, όχι σιωπηλή
αποτυχία. Αν σου βγάλει σφάλμα περί μη υποστηριζόμενου content type,
οι πρακτικές εναλλακτικές είναι:
  1. Χρησιμοποίησε DeepSeek μέσω OpenRouter αντί για το native API του
     (το OpenRouter μπορεί να δρομολογήσει σε vision-capable variant).
  2. Χρησιμοποίησε άλλο provider (Anthropic/OpenAI/Gemini) για το βήμα
     εξαγωγής εικόνας, και κράτησε το DeepSeek για αμιγώς κειμενικά
     βήματα (π.χ. μετάφραση κειμένου, όχι ανάγνωση layout από εικόνα).
"""

from __future__ import annotations
import os

from providers.openai_provider import OpenAIProvider

BASE_URL = "https://api.deepseek.com"
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")  # έλεγξε τρέχοντα μοντέλα στο api-docs.deepseek.com


class DeepSeekProvider(OpenAIProvider):
    name = "deepseek"

    def __init__(self, model: str | None = None):
        super().__init__(
            model=model or MODEL,
            base_url=BASE_URL,
            api_key=os.environ.get("DEEPSEEK_API_KEY"),
        )

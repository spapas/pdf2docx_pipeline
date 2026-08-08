from __future__ import annotations

import re


# IDs, dates, money, percentages, URLs, email addresses, IBAN/BIC-like values.
PROTECTED_RE = re.compile(
    r"(?:https?://\S+|www\.\S+|[\w.+-]+@[\w.-]+\.\w+|"
    r"\b(?:IBAN|BIC|VAT|QR|PO|P\.O\.)\b|"
    r"\b[A-Z]{2}\d{2}(?:[\s*]?[A-Z0-9]){8,}\b|"
    r"\b\d{1,4}[./-]\d{1,2}[./-]\d{1,4}\b|"
    r"\b\d+(?:[.,]\d+)*(?:\s?%|\s?€|\s?EUR|\s?GB|\s?MB)?\b)"
)


def protected_tokens(text: str) -> list[str]:
    return list(dict.fromkeys(match.group(0) for match in PROTECTED_RE.finditer(text)))


def missing_protected_tokens(source: str, translated: str) -> list[str]:
    return [token for token in protected_tokens(source) if token not in translated]


TRANSLATION_POLICY = """
Translate each segment into {target_language}. Preserve meaning, legal/financial
precision, identifiers, dates, amounts, URLs, IBAN/BIC values, and placeholders.

Greek-specific rules:
- Greek personal names written in Latin characters must be restored to Greek.
- Foreign personal names remain in Latin characters.
- Images and non-text marks are described in square brackets in Greek.
- If parallel source languages repeat the same content, emit only one Greek version.
- Do not translate or mutate protected tokens supplied with each segment.
- Keep the translation concise enough to fit the source bounding box, without
  dropping legally or financially material content.
""".strip()


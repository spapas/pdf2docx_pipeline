"""
Κοινό interface που πρέπει να υλοποιεί κάθε provider backend.

Το docx_builder.py και το verify.py ΔΕΝ ξέρουν καν ότι υπάρχουν πολλαπλοί
providers -- δουλεύουν πάνω στο ίδιο Page/Block schema (schema.py)
ανεξάρτητα από ποιος το παρήγαγε. Αυτό είναι το ίδιο ενδιάμεσο σχήμα
που εξηγήσαμε στην αρχή -- εδώ αποδεικνύεται γιατί άξιζε: η προσθήκη
4 νέων providers δεν άγγιξε ΚΑΘΟΛΟΥ το docx_builder.py ή το verify.py.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from pathlib import Path

from schema import Page


class VisionProvider(ABC):
    name: str = "base"

    @abstractmethod
    def extract_page_blocks(self, image_path: str | Path, ocr_draft_text: str) -> Page:
        """Μία κλήση: εικόνα σελίδας + OCR hint -> Page(blocks=[...])."""
        raise NotImplementedError

    @abstractmethod
    def fix_page_blocks(self, image_path: str | Path, previous_blocks_json: dict, diff_note: str) -> Page:
        """Δεύτερη κλήση, μόνο για σελίδες που απέτυχαν τον τοπικό οπτικό έλεγχο."""
        raise NotImplementedError

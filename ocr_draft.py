"""
ΤΟΠΙΚΟ βήμα, καθόλου API. Παίρνει ένα πρόχειρο κείμενο με tesseract.

ΣΗΜΑΝΤΙΚΟ: αυτό το κείμενο ΔΕΝ είναι αξιόπιστο (ειδικά σε ελληνικά με
τόνους, χειρόγραφα, θολές φωτοτυπίες). Δεν το εμπιστευόμαστε ως πηγή
αλήθειας — το στέλνουμε στο Claude μαζί με την εικόνα σαν βοηθητικό hint.

ΠΡΟΣΟΧΗ #1 (bug που βρέθηκε στη δοκιμή, εδώ διορθωμένο):
Το tesseract binary ΔΕΝ κάνει exit με σφάλμα όταν λείπει ένα language
pack (π.χ. 'ell' για ελληνικά) — τυπώνει προειδοποίηση στο stderr,
υποβαθμίζει αθόρυβα σε αναγνώριση μόνο με λατινικό αλφάβητο, και βγαίνει
με exit code 0. Το pytesseract βλέπει "επιτυχία" και δεν πετάει καμία
Python exception. Γι' αυτό ελέγχουμε ρητά τα εγκατεστημένα language packs
ΠΡΙΝ καλέσουμε το tesseract, αντί να βασιζόμαστε σε exceptions.

ΠΡΟΣΟΧΗ #2 (Windows-specific):
Το pytesseract ΔΕΝ διαβάζει απαραίτητα το ίδιο PATH που βλέπει το
PowerShell/CMD σου — ειδικά αν το IDE/terminal σου ανοίχτηκε ΠΡΙΝ
προσθέσεις το tesseract.exe στο PATH (τα Windows δεν ενημερώνουν ήδη
ανοιχτές διεργασίες). Αντί να παλεύουμε με το PATH, δίνουμε ρητό path
στο tesseract.exe μέσω env var ή γνωστών default install locations.
"""

from __future__ import annotations
import os
import shutil
import sys
import pytesseract
from PIL import Image
from pathlib import Path

# Γνωστά default install paths του επίσημου Windows installer
# (https://github.com/UB-Mannheim/tesseract/wiki)
_WINDOWS_DEFAULT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


def _resolve_tesseract_cmd() -> str | None:
    """
    Σειρά προτεραιότητας:
      1. Env var TESSERACT_CMD (ρητή επιλογή του χρήστη — πάντα κερδίζει)
      2. Ό,τι βρίσκει ήδη το shutil.which (δηλαδή δουλεύει το PATH κανονικά)
      3. Γνωστά default Windows install paths, σαν τελευταία γραμμή άμυνας
    Επιστρέφει None αν δεν βρεθεί πουθενά (θα αφήσουμε το pytesseract να
    πετάξει το δικό του, ήδη σαφές, TesseractNotFoundError).
    """
    env_cmd = os.environ.get("TESSERACT_CMD")
    if env_cmd and Path(env_cmd).is_file():
        return env_cmd

    found = shutil.which("tesseract")
    if found:
        return found

    if sys.platform == "win32":
        for candidate in _WINDOWS_DEFAULT_PATHS:
            if Path(candidate).is_file():
                return candidate

    return None


_resolved = _resolve_tesseract_cmd()
if _resolved:
    pytesseract.pytesseract.tesseract_cmd = _resolved


class MissingLanguagePack(RuntimeError):
    pass


def _installed_languages() -> set[str]:
    return set(pytesseract.get_languages(config=""))


def ocr_draft(image_path: str | Path, lang: str = "ell+eng") -> str:
    requested = set(lang.split("+"))
    installed = _installed_languages()
    missing = requested - installed

    if missing:
        raise MissingLanguagePack(
            f"Λείπουν τα language packs: {sorted(missing)}. "
            f"Εγκατεστημένα: {sorted(installed)}.\n"
            f"Windows: κατέβασε τα .traineddata από "
            f"https://github.com/tesseract-ocr/tessdata και βάλ' τα στον "
            f"φάκελο tessdata δίπλα στο tesseract.exe.\n"
            f"Debian/Ubuntu: sudo apt install "
            f"{' '.join('tesseract-ocr-' + l for l in sorted(missing))}\n"
            f"Χωρίς αυτό, το tesseract ΔΕΝ θα κάνει crash — θα επιστρέψει "
            f"σιωπηλά λανθασμένο κείμενο."
        )

    img = Image.open(image_path)
    return pytesseract.image_to_string(img, lang=lang)


if __name__ == "__main__":
    print(f"tesseract_cmd σε χρήση: {pytesseract.pytesseract.tesseract_cmd}")
    print(ocr_draft(sys.argv[1]))

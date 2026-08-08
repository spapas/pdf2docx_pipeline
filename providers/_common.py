"""
Κοινός κώδικας που χρησιμοποιούν όλα τα providers -- κυρίως ώστε να μη
γράφω το ίδιο base64-encoding και το ίδιο system prompt 5 φορές.
"""

from __future__ import annotations
import base64
from pathlib import Path

TOOL_NAME = "emit_page_blocks"

SYSTEM_PROMPT = """Είσαι εξειδικευμένο εργαλείο εξαγωγής layout εγγράφων.
Λαμβάνεις την εικόνα μιας σελίδας (πιθανώς σκαναρισμένη φωτοτυπία) και
ένα πρόχειρο, αναξιόπιστο OCR κείμενο ως βοήθημα.

Κανόνες:
- Διάβασε το κείμενο ΑΠΟ ΤΗΝ ΕΙΚΟΝΑ, όχι από το OCR draft — το draft
  μπορεί να έχει λάθη ειδικά σε τόνους, μικρά γράμματα, χειρόγραφα.
- Αναπαρήγαγε τη ΔΟΜΗ: ό,τι είναι πίνακας (γραμμές/στήλες με σαφή
  ευθυγράμμιση) γίνεται block type "table", όχι paragraph με κενά.
- Διατήρησε τη σειρά ανάγνωσης από πάνω προς τα κάτω, αριστερά προς τα δεξιά.
- Μην προσθέτεις κείμενο που δεν υπάρχει. Αν κάτι είναι δυσανάγνωστο,
  γράψε "[δυσανάγνωστο]" στη θέση του.
- Απάντησε ΜΟΝΟ μέσω του εργαλείου emit_page_blocks.
"""

TOOL_DESCRIPTION = (
    "Καταγράφει το layout και το κείμενο μιας σελίδας εγγράφου ως "
    "διαρθρωμένη λίστα από blocks (heading/paragraph/table/spacer), "
    "με τη σειρά εμφάνισής τους στη σελίδα από πάνω προς τα κάτω."
)


def b64_image(path: str | Path) -> tuple[str, str]:
    """Επιστρέφει (base64_data, media_type)."""
    data = Path(path).read_bytes()
    media_type = "image/png" if str(path).lower().endswith("png") else "image/jpeg"
    return base64.standard_b64encode(data).decode("utf-8"), media_type


def ocr_hint_text(ocr_draft_text: str) -> str:
    return (
        "Πρόχειρο OCR κείμενο (μπορεί να έχει λάθη, χρησιμοποίησέ το "
        "μόνο ως βοήθημα, εμπιστέψου την εικόνα):\n\n" + ocr_draft_text
    )


def fix_prompt_text(diff_note: str, previous_blocks_json: dict) -> str:
    return (
        "Η προηγούμενη εξαγωγή σου γι' αυτή τη σελίδα δεν ταίριαζε "
        f"οπτικά με το πρωτότυπο: {diff_note}\n\n"
        "Προηγούμενο JSON:\n" + str(previous_blocks_json) + "\n\n"
        "Διόρθωσε και ξαναστείλε ΟΛΟΚΛΗΡΗ τη σελίδα μέσω του εργαλείου."
    )


def json_schema_to_openapi_schema(schema: dict) -> dict:
    """
    Το Gemini function-calling δεν δέχεται καθαρό JSON Schema (draft-07) —
    θέλει ένα υποσύνολο του OpenAPI 3.0 schema, με ΚΕΦΑΛΑΙΑ type strings
    ("OBJECT", "STRING", "ARRAY"...) αντί για πεζά ("object", "string"...).
    Αυτό κάνει αναδρομική μετατροπή του δικού μας PAGE_BLOCKS_JSON_SCHEMA
    (schema.py) σε αυτή τη μορφή, ώστε να μην κρατάμε δύο ξεχωριστά,
    χειρόγραφα schema συγχρονισμένα.
    """
    if not isinstance(schema, dict):
        return schema

    out = {}
    for key, value in schema.items():
        if key == "type" and isinstance(value, str):
            out[key] = value.upper()
        elif key == "properties" and isinstance(value, dict):
            out[key] = {k: json_schema_to_openapi_schema(v) for k, v in value.items()}
        elif key == "items":
            out[key] = json_schema_to_openapi_schema(value)
        else:
            out[key] = value
    return out

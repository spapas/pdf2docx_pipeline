"""
Το ενδιάμεσο "block schema".

Κάθε σελίδα περιγράφεται σαν λίστα από blocks. Αυτό είναι ό,τι ζητάμε
από το Claude να επιστρέψει (μέσω tool use, όχι ελεύθερο κείμενο) και
ό,τι διαβάζει ο docx_builder για να χτίσει το πραγματικό .docx.

Κρατάμε το schema ΣΚΟΠΙΜΑ απλό: αρκετό για τυπικά διοικητικά/οικονομικά
έγγραφα (επιστολές, φόρμες, πίνακες με ετικέτα/τιμή), όχι γενικευμένο
σε βαθμό DTP. Αν χρειαστεί κάτι πιο σύνθετο (π.χ. εικόνες, πολλαπλές
στήλες με ελεύθερη ροή κειμένου), το επεκτείνεις προσθέτοντας νέο block type
τόσο εδώ όσο και στο docx_builder.py.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal, Optional

Align = Literal["left", "center", "right"]

# ---- Το JSON schema που στέλνουμε στο Claude ως tool input_schema ----
# (βλ. vision_extract.py — αυτό γίνεται tool_choice ώστε το μοντέλο να
# ΑΝΑΓΚΑΣΤΕΙ να απαντήσει σε αυτή τη μορφή, όχι σε πεζό κείμενο.)
PAGE_BLOCKS_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "blocks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": ["heading", "paragraph", "table", "spacer"],
                    },
                    # heading / paragraph
                    "text": {"type": "string"},
                    "align": {"type": "string", "enum": ["left", "center", "right"]},
                    "bold": {"type": "boolean"},
                    "italic": {"type": "boolean"},
                    "underline": {"type": "boolean"},
                    "size": {"type": "string", "enum": ["small", "normal", "large", "xlarge"]},
                    # table
                    "header_row": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "rows": {
                        "type": "array",
                        "items": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "text": {"type": "string"},
                                    "bold": {"type": "boolean"},
                                    "align": {"type": "string", "enum": ["left", "center", "right"]},
                                    "col_span": {"type": "integer"},
                                },
                                "required": ["text"],
                            },
                        },
                    },
                    "col_widths_ratio": {
                        "type": "array",
                        "items": {"type": "number"},
                        "description": "Σχετικά πλάτη στηλών, πρέπει να αθροίζουν σε 1.0",
                    },
                },
                "required": ["type"],
            },
        }
    },
    "required": ["blocks"],
}


@dataclass
class TableCellData:
    text: str = ""
    bold: bool = False
    align: Align = "left"
    col_span: int = 1


@dataclass
class Block:
    type: Literal["heading", "paragraph", "table", "spacer"]
    text: str = ""
    align: Align = "left"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    size: Literal["small", "normal", "large", "xlarge"] = "normal"
    header_row: Optional[list[str]] = None
    rows: list[list[TableCellData]] = field(default_factory=list)
    col_widths_ratio: Optional[list[float]] = None

    @staticmethod
    def from_dict(d: dict) -> "Block":
        rows = []
        for row in d.get("rows", []):
            rows.append([TableCellData(**cell) for cell in row])
        return Block(
            type=d["type"],
            text=d.get("text", ""),
            align=d.get("align", "left"),
            bold=d.get("bold", False),
            italic=d.get("italic", False),
            underline=d.get("underline", False),
            size=d.get("size", "normal"),
            header_row=d.get("header_row"),
            rows=rows,
            col_widths_ratio=d.get("col_widths_ratio"),
        )


@dataclass
class Page:
    blocks: list[Block] = field(default_factory=list)
    source_image: Optional[str] = None  # για debugging/verify

import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

from pdf2docx_demo.docx_writer import build_native_docx
from pdf2docx_demo.models import BBox, Manifest, Page, TextBlock
from pdf2docx_demo.translation_rules import missing_protected_tokens, protected_tokens


class CoreTests(unittest.TestCase):
    def test_protected_tokens_are_detected(self):
        text = "Pay 2,750.00 EUR by 05/08/2026 to IBAN DE76 6509 3020 0049 7530 02."
        tokens = protected_tokens(text)
        self.assertIn("2,750.00 EUR", tokens)
        self.assertIn("05/08/2026", tokens)
        self.assertTrue(missing_protected_tokens(text, "Καταβολή 2,750.00 EUR στις 05/08/2026"))

    def test_native_docx_has_no_raster_or_vml_and_rows_can_grow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            block = TextBlock(
                id="p001-b0001",
                page=1,
                source_text="Invoice",
                translated_text="Πολύ μακροσκελής μεταφρασμένη περιγραφή που επιτρέπεται να αναδιπλωθεί σε πολλές γραμμές",
                bbox=BBox(72, 80, 240, 105),
                font_size=12,
                font_name="Arial-BoldMT",
                role="heading",
            )
            manifest = Manifest(
                source_pdf="fixture.pdf",
                source_sha256="0" * 64,
                source_language="en",
                target_language="el",
                pages=[Page(1, 595.0, 842.0, 7, True, blocks=[block])],
            )
            layout = {
                "mode": "native-semantic-only",
                "raster_backgrounds_allowed": False,
                "pages": [
                    {
                        "number": 1,
                        "width": 595.0,
                        "height": 842.0,
                        "elements": [
                            {
                                "id": "fixture-table",
                                "kind": "table",
                                "bbox": [31.2, 80.0, 564.12, 120.0],
                                "x_coords": [31.2, 564.12],
                                "y_coords": [80.0, 120.0],
                                "cells": [
                                    {
                                        "row_start": 0,
                                        "row_end": 1,
                                        "col_start": 0,
                                        "col_end": 1,
                                        "bbox": [31.2, 80.0, 564.12, 120.0],
                                        "block_ids": [block.id],
                                    }
                                ],
                                "borders": True,
                            }
                        ],
                    }
                ],
            }
            output = root / "fixture.el.docx"
            build_native_docx(manifest, layout, output)
            with ZipFile(output) as package:
                names = package.namelist()
                root_xml = etree.fromstring(package.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            self.assertIn("Πολύ μακροσκελής", root_xml.xpath("string(//w:document)", namespaces=ns))
            self.assertGreaterEqual(len(root_xml.xpath("//w:tbl", namespaces=ns)), 1)
            self.assertEqual([], [name for name in names if name.startswith("word/media/")])
            self.assertEqual(0, len(root_xml.xpath("//*[local-name()='pict' or local-name()='shape']")))
            self.assertEqual(0, len(root_xml.xpath("//w:trHeight[@w:hRule='exact']", namespaces=ns)))


if __name__ == "__main__":
    unittest.main()

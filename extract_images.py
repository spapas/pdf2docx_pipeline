"""
ΤΟΠΙΚΟ βήμα, καθόλου API. PDF -> μία εικόνα PNG ανά σελίδα.

Χρησιμοποιεί PyMuPDF (fitz) αντί για pdftoppm/poppler ώστε να μη χρειάζεται
εξωτερικό binary — πιο φορητό cross-platform.
"""

from __future__ import annotations
import pymupdf as fitz
from pathlib import Path


def pdf_to_images(pdf_path: str | Path, out_dir: str | Path, dpi: int = 150) -> list[Path]:
    """Επιστρέφει λίστα με paths εικόνων, μία ανά σελίδα, με τη σειρά του PDF."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    zoom = dpi / 72.0  # το PDF user-space είναι 72 dpi εξ ορισμού
    matrix = fitz.Matrix(zoom, zoom)

    paths = []
    doc = fitz.open(pdf_path)
    try:
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=matrix)
            out_path = out_dir / f"page-{i:03d}.png"
            pix.save(out_path)
            paths.append(out_path)
    finally:
        doc.close()
    return paths


if __name__ == "__main__":
    import sys
    imgs = pdf_to_images(sys.argv[1], "extracted_images")
    print(f"Εξήχθησαν {len(imgs)} σελίδες:")
    for p in imgs:
        print(" ", p)

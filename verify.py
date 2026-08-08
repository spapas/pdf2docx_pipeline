"""
ΤΟΠΙΚΟ βήμα, καθόλου API. Αυτό αντικαθιστά το "άσε το Claude να ξανακοιτάξει
αν ταιριάζει" — το κάνουμε ντετερμινιστικά με pixel diff, και καλούμε το
API για δεύτερη γνώμη ΜΟΝΟ αν η ομοιότητα πέσει κάτω από ένα threshold.

Ροή:
  .docx --(libreoffice --headless)--> .pdf --(PyMuPDF)--> εικόνες
  εικόνες αυτές vs τις αρχικές εικόνες σελίδων --(numpy mean abs diff)--> score
"""

from __future__ import annotations
import subprocess
import tempfile
from pathlib import Path

import pymupdf as fitz
import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity as ssim


def render_docx_to_images(docx_path: str | Path, dpi: int = 150) -> list[Path]:
    docx_path = Path(docx_path)
    tmp_dir = Path(tempfile.mkdtemp(prefix="verify_"))

    subprocess.run(
        ["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_dir), str(docx_path)],
        check=True, capture_output=True,
    )
    pdf_path = tmp_dir / (docx_path.stem + ".pdf")

    zoom = dpi / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    out_paths = []
    doc = fitz.open(pdf_path)
    try:
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=matrix)
            p = tmp_dir / f"rendered-{i:03d}.png"
            pix.save(p)
            out_paths.append(p)
    finally:
        doc.close()
    return out_paths


def similarity_score(image_a: str | Path, image_b: str | Path) -> float:
    """
    Επιστρέφει τιμή 0.0–1.0 (1.0 = πανομοιότυπα), με SSIM (structural
    similarity) αντί για ωμό mean-abs-diff.

    ΠΡΟΣΟΧΗ / γιατί όχι mean-abs-diff: σε τυπωμένα έγγραφα το >90% των
    pixel είναι λευκό φόντο. Ένα ωμό pixel-diff δίνει ψευδώς υψηλό score
    (π.χ. 0.95) ακόμα και ανάμεσα σε εντελώς άσχετες σελίδες, απλά επειδή
    και οι δύο είναι κατά βάση λευκές — άρα ΔΕΝ πιάνει σφάλματα layout.
    Το SSIM συγκρίνει τοπική δομή/contrast σε παράθυρα pixel, όχι μόνο
    μέσο όρο φωτεινότητας, οπότε είναι πολύ πιο ευαίσθητο σε πραγματικές
    διαφορές διάταξης (μετατοπισμένος πίνακας, λάθος στοίχιση, κ.λπ.).
    """
    a = Image.open(image_a).convert("L")
    b = Image.open(image_b).convert("L")
    size = (min(a.width, b.width), min(a.height, b.height))
    a = np.asarray(a.resize(size))
    b = np.asarray(b.resize(size))
    return float(ssim(a, b, data_range=255))


def verify_pages(original_images: list[Path], generated_docx: str | Path,
                  threshold: float = 0.90, dpi: int = 150) -> list[dict]:
    """Επιστρέφει λίστα {page, score, ok} για κάθε σελίδα."""
    rendered = render_docx_to_images(generated_docx, dpi=dpi)
    results = []
    for i, (orig, gen) in enumerate(zip(original_images, rendered), start=1):
        score = similarity_score(orig, gen)
        results.append({"page": i, "score": round(score, 4), "ok": score >= threshold})
    return results


if __name__ == "__main__":
    import sys
    import json
    originals = sorted(Path(sys.argv[1]).glob("*.png"))
    results = verify_pages(originals, sys.argv[2])
    print(json.dumps(results, indent=2, ensure_ascii=False))

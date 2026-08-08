"""
Orchestrator. Αυτό είναι το μόνο αρχείο που τρέχεις.

    python pipeline.py input.pdf --out output.docx --provider anthropic --lang deu

Κοίτα το README.md για την πλήρη εικόνα. Σε μία πρόταση: local steps
κάνουν όλη τη μηχανική δουλειά, το API καλείται μία φορά ανά σελίδα
(ή ανά μοναδικό template, αν δώσεις --template-map) για να "διαβάσει"
το layout, και ξανακαλείται μόνο για σελίδες που ο τοπικός pixel-diff
έλεγχος σημαίνει ως ύποπτες. Το ΠΟΙΟΣ κάνει αυτή την κλήση (Anthropic/
OpenAI/Gemini/DeepSeek/OpenRouter) είναι εναλλάξιμο μέσω --provider,
χωρίς να αλλάζει τίποτα άλλο στο pipeline (βλ. providers/base.py).
"""

from __future__ import annotations
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from extract_images import pdf_to_images
from ocr_draft import ocr_draft
from providers import get_provider
from docx_builder import build_docx
from verify import verify_pages
from schema import Page


def parse_template_map(spec: str | None) -> dict[int, int]:
    """'2:1,3:1,4:1' -> {2:1, 3:1, 4:1}  (σελίδα 2 χρησιμοποιεί το template της σελίδας 1)"""
    if not spec:
        return {}
    out = {}
    for pair in spec.split(","):
        page, template = pair.split(":")
        out[int(page)] = int(template)
    return out


def run(pdf_path: str, out_docx: str, dpi: int = 150,
        template_map: dict[int, int] | None = None,
        max_fix_attempts: int = 1, verify_threshold: float = 0.90,
        work_dir: str = "work", ocr_lang: str = "eng",
        provider_name: str = "anthropic", model: str | None = None) -> None:

    template_map = template_map or {}
    provider = get_provider(provider_name, model=model)
    print(f"[config] provider={provider.name} model={provider.model}")
    work = Path(work_dir)

    # 1) ΤΟΠΙΚΑ: PDF -> εικόνες
    images = pdf_to_images(pdf_path, work / "pages", dpi=dpi)
    print(f"[local] {len(images)} σελίδες εξήχθησαν σε εικόνες")

    # 2) API: εξαγωγή layout ανά μοναδική σελίδα/template
    page_cache: dict[int, Page] = {}
    for i, img_path in enumerate(images, start=1):
        if i in template_map:
            continue  # θα το γεμίσουμε στο βήμα 3, δεν χρειάζεται API call
        print(f"[api:{provider.name}] εξαγωγή layout σελίδας {i}/{len(images)}...")
        draft = ocr_draft(img_path, lang=ocr_lang)  # τοπικό, γλώσσα ρητά ορισμένη από τον χρήστη
        page_cache[i] = provider.extract_page_blocks(img_path, draft)  # API

    # 3) ΤΟΠΙΚΑ: σελίδες που μοιράζονται template ξαναχρησιμοποιούν το JSON
    #    του "δασκάλου" τους — καμία επιπλέον κλήση API.
    for i, template_page in template_map.items():
        page_cache[i] = page_cache[template_page]

    pages = [page_cache[i] for i in range(1, len(images) + 1)]

    # 4) ΤΟΠΙΚΑ: JSON blocks -> .docx
    build_docx(pages, out_docx)
    print(f"[local] πρώτη εκδοχή docx γράφτηκε: {out_docx}")

    # 5) ΤΟΠΙΚΑ: render + σύγκριση με πρωτότυπο
    results = verify_pages(images, out_docx, threshold=verify_threshold, dpi=dpi)
    print("[local] αποτελέσματα σύγκρισης:")
    print(json.dumps(results, indent=2, ensure_ascii=False))

    # 6) API μόνο για σελίδες που απέτυχαν τον έλεγχο
    attempts = 0
    failing = [r for r in results if not r["ok"]]
    while failing and attempts < max_fix_attempts:
        attempts += 1
        for r in failing:
            i = r["page"]
            print(f"[api:{provider.name}] διόρθωση σελίδας {i} (score={r['score']}), προσπάθεια {attempts}...")
            prev_json = {"blocks": [asdict(b) for b in pages[i - 1].blocks]}
            diag = f"pixel similarity μόνο {r['score']} (threshold {verify_threshold})"
            pages[i - 1] = provider.fix_page_blocks(images[i - 1], prev_json, diag)

        build_docx(pages, out_docx)
        results = verify_pages(images, out_docx, threshold=verify_threshold, dpi=dpi)
        failing = [r for r in results if not r["ok"]]

    if failing:
        print(f"[warn] {len(failing)} σελίδες παραμένουν κάτω από το threshold μετά από "
              f"{max_fix_attempts} προσπάθειες: {[r['page'] for r in failing]}")
    else:
        print("[ok] όλες οι σελίδες πέρασαν τον οπτικό έλεγχο.")


def main():
    ap = argparse.ArgumentParser(description="Σκαναρισμένο PDF -> επεξεργάσιμο .docx με πιστό layout")
    ap.add_argument("pdf")
    ap.add_argument("--out", default="output.docx")
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--lang", default="eng",
                     help="Γλώσσα του κειμένου για το OCR draft (tesseract codes, π.χ. 'ell', 'deu', "
                          "'ell+eng' για μεικτό). ΕΣΥ την ξέρεις πριν ξεκινήσεις — δεν την μαντεύουμε.")
    ap.add_argument("--provider", default="anthropic",
                     choices=["anthropic", "openai", "gemini", "deepseek", "openrouter"],
                     help="Ποιο API θα κάνει την εξαγωγή layout από εικόνα. Βλ. README.md § Providers.")
    ap.add_argument("--model", default=None,
                     help="Προαιρετική παράκαμψη του default μοντέλου για τον επιλεγμένο provider.")
    ap.add_argument("--template-map", default=None,
                     help="π.χ. '2:1,3:1,4:1' — σελίδες 2,3,4 ίδιο template με σελίδα 1")
    ap.add_argument("--max-fix-attempts", type=int, default=1)
    ap.add_argument("--verify-threshold", type=float, default=0.90)
    args = ap.parse_args()

    run(
        pdf_path=args.pdf,
        out_docx=args.out,
        dpi=args.dpi,
        template_map=parse_template_map(args.template_map),
        max_fix_attempts=args.max_fix_attempts,
        verify_threshold=args.verify_threshold,
        ocr_lang=args.lang,
        provider_name=args.provider,
        model=args.model,
    )


if __name__ == "__main__":
    main()

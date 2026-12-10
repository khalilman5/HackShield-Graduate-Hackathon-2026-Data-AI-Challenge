"""Read embedded PDF text and word positions with pdfplumber.

Run ``python pdf_agent.py document.pdf`` for JSON, or call ``read_pdf``
from Python. Word coordinates are in PDF points from the top left.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import BinaryIO

import pdfplumber
from pdfminer.pdfexceptions import PDFException
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException
from pdfplumber.utils.text import WordMap


def overlaps_word(first: dict, second: dict) -> bool:
    """Check whether two word boxes substantially cover the same spot."""
    for lower, upper in (("x0", "x1"), ("top", "bottom")):
        overlap = min(first[upper], second[upper]) - max(first[lower], second[lower])
        shorter_side = min(first[upper] - first[lower], second[upper] - second[lower])
        if overlap <= 0 or overlap * 2 < shorter_side:
            return False
    return True


def merge_image_words(native_words: list[dict], image_words: list[dict]) -> list[dict]:
    merged_words = native_words.copy()
    for word in image_words:
        # Prefer the PDF's text layer when it already covers the same word.
        if not any(overlaps_word(word, existing) for existing in merged_words):
            merged_words.append(word)
    return merged_words


def format_positioned_words(words: list[dict]) -> str:
    # Compare vertical centers so OCR glyph boxes align with native font boxes.
    word_map = WordMap([
        ({**word, "top": (word["top"] + word["bottom"]) / 2}, [word])
        for word in words
    ])
    return word_map.to_textmap(layout=True).as_string.rstrip()


def read_pdf(source: str | Path | BinaryIO, *, use_ocr: bool = False) -> dict:
    """Return layout text and positioned words, with optional page and image OCR."""
    pages = []

    with pdfplumber.open(source, unicode_norm="NFC") as pdf:
        for page in pdf.pages:
            words = page.extract_words()
            layout_text = page.extract_text(layout=True).rstrip() if words else ""
            status = "ok" if words else "no_embedded_text"
            positioned_words = [
                {
                    "text": word["text"],
                    "x0": word["x0"] - page.bbox[0],
                    "top": word["top"] - page.bbox[1],
                    "x1": word["x1"] - page.bbox[0],
                    "bottom": word["bottom"] - page.bbox[1],
                }
                for word in words
            ]
            whole_page = status == "no_embedded_text"
            mixed_page = status == "ok" and use_ocr and bool(page.images)
            if use_ocr and (whole_page or mixed_page):
                from ocr_agent import read_page_images

                try:
                    ocr_text, ocr_words = read_page_images(page, whole_page=whole_page)
                except (ImportError, MalformedPDFException, OSError, RuntimeError):
                    status = "ocr_failed" if whole_page else "image_ocr_failed"
                else:
                    if whole_page and ocr_text:
                        layout_text, positioned_words = ocr_text, ocr_words
                        status = "ocr"
                    elif mixed_page and ocr_words:
                        merged_words = merge_image_words(positioned_words, ocr_words)
                        if len(merged_words) > len(positioned_words):
                            positioned_words = sorted(merged_words, key=lambda word: (word["top"], word["x0"]))
                            layout_text = format_positioned_words(positioned_words)
                            status = "mixed_ocr"
            pages.append(
                {
                    "page_number": page.page_number,
                    "width": page.width,
                    "height": page.height,
                    "status": status,
                    "text": layout_text,
                    "words": positioned_words,
                }
            )
            page.close()

    return {"page_count": len(pages), "pages": pages}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", type=Path, help="Path to the source PDF")
    parser.add_argument("--ocr", action="store_true", help="Recognize text in scanned pages and embedded images")
    args = parser.parse_args()

    try:
        result = read_pdf(args.pdf, use_ocr=args.ocr)
    except (OSError, PDFException, PdfminerException) as exc:
        detail = str(exc) or type(exc).__name__
        parser.exit(1, f"Could not read {args.pdf}: {detail}\n")

    json.dump(result, sys.stdout, ensure_ascii=True, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()

"""Extract source-backed claim facts from a PDF and save them as JSON."""
import argparse
import json
from pathlib import Path

from claim_agent import ClaimExtractionError, extract_claim
from pdf_agent import read_pdf


def process_claim(pdf_path, output_path):
    pdf_path = Path(pdf_path)
    output_path = Path(output_path)
    if pdf_path.resolve() == output_path.resolve():
        raise ValueError("Output must not overwrite the input PDF.")
    document = read_pdf(pdf_path, use_ocr=True)
    claim = extract_claim(document["pages"])
    output_path.write_text(
        json.dumps(claim, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    for page in document["pages"]:
        if page["status"] in {"ocr_failed", "image_ocr_failed", "no_embedded_text"}:
            print(f"Warning: page {page['page_number']} has status {page['status']}; review source.")
    return claim


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--output", type=Path, default=Path("claim.json"))
    args = parser.parse_args()
    try:
        process_claim(args.pdf, args.output)
    except (ClaimExtractionError, OSError, ValueError) as exc:
        parser.exit(1, f"Extraction failed: {exc}\n")
    print(f"JSON saved to {args.output}")

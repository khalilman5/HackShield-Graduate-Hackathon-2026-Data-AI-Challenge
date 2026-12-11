"""Read the organizer's labeled SVG/text fixtures; this is not vision inference."""
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "data" / "synthetic-dataset"


def load_claim(claim_id, claim_file=DATASET / "claims.json"):
    records = json.loads(Path(claim_file).read_text(encoding="utf-8-sig"))
    records = records if isinstance(records, list) else [records]
    matches = [record for record in records if record.get("claim_id") == claim_id]
    if len(matches) != 1:
        raise ValueError("Select exactly one existing claim_id.")
    return matches[0]


def policy_for(claim, policies_file=DATASET / "policies.json"):
    policies = json.loads(Path(policies_file).read_text(encoding="utf-8-sig"))
    matches = [policy for policy in policies if policy.get("policy_id") == claim["policy_id"]]
    if len(matches) != 1:
        raise ValueError("Exactly one matching policy is required.")
    return matches[0]


def build_synthetic_store(claim, builder, claim_file=DATASET / "claims.json", remove_attachment=False):
    """Only read attachments confined to the synthetic data directory."""
    claim_file = Path(claim_file).resolve()
    builder["validate_claim_record"](claim)
    policy = policy_for(claim)
    results = [{"source_type": "form", "source_ref": str(claim_file), "data": claim},
               {"source_type": "contract", "source_ref": str(DATASET / "policies.json"), "data": policy}]
    errors = []
    attachments = claim["attachments"]
    for index, relative in enumerate(attachments):
        path = (claim_file.parent / relative).resolve()
        if not path.is_relative_to(ROOT / "data"):
            raise ValueError("Synthetic attachment must stay inside data/.")
        if remove_attachment and index == len(attachments) - 1:
            errors.append({"stage": "intake", "source_ref": relative, "error": "Attachment deliberately removed for perturbation test."})
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
            if path.suffix.lower() == ".svg":
                tree = ET.fromstring(text)
                labels = [" ".join(element.itertext()).strip() for element in tree.iter()
                          if element.tag.rsplit("}", 1)[-1] in {"title", "desc", "text"}]
                data = {"description": " ".join(labels), "extraction_method": "synthetic_svg_labels",
                        "limitation": "Organizer-provided diagram labels; no visual model inference or verification of real damage."}
                source_type = "image"
            elif path.suffix.lower() == ".txt":
                data = {"text": text, "extraction_method": "synthetic_text_document"}
                amount = re.search(r"Montant total TTC:\s*(\d+(?:[.,]\d+)?)\s*EUR", text)
                date = re.search(r"Date du devis:\s*(\d{4}-\d{2}-\d{2})", text)
                if amount:
                    data["repair_amount_eur"] = float(amount[1].replace(",", "."))
                if date:
                    data["estimate_date"] = date[1]
                source_type = "pdf"
            else:
                raise ValueError("Synthetic intake supports labeled SVG and text documents only.")
            results.append({"source_type": source_type, "source_ref": str(path.relative_to(ROOT)), "data": data})
        except (OSError, ValueError, ET.ParseError) as error:
            errors.append({"stage": "intake", "source_ref": relative, "error": str(error)})
    store = builder["create_evidence_store"](results, claim_id=claim["claim_id"])
    store["input_mode"] = "organizer_synthetic_svg_and_text"
    if errors:
        store["processing_errors"] = errors
    return store

"""Run one real claim: a PDF and one or more photos, straight to a decision.

This is the runnable proof of the merged pipeline. It uses the collaborator's
readers (pdfplumber/OCR and the YOLO model) to get facts, maps them through
``app.adapters`` into typed evidence, then runs the existing consistency,
fraud and arbiter steps unchanged. No file path ever reaches the arbiter.

    python -m scripts.real_case ^
        --pdf "agent/PDF agent/accident_test_fr.pdf" ^
        --image "agent/Image agent/3c139c978ec876962fd9.jpg" ^
        --coverage "dommages collision" --deductible 300
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.adapters import collect, parse_amount, parse_date  # noqa: E402
from app.models import (  # noqa: E402
    Claim,
    Consistency,
    ConsistencyStatus,
    Evidence,
    EvidenceStore,
    FraudAssessment,
)
from app.agents import arbiter, consistency, contract, fraud  # noqa: E402
from app.contracts import load_clauses  # noqa: E402

PDF_AGENT_DIR = REPO_ROOT / "agent" / "PDF agent"
IMAGE_AGENT_DIR = REPO_ROOT / "agent" / "Image agent"


def read_pdf_text(path: Path, use_ocr: bool = True) -> str:
    for directory in (PDF_AGENT_DIR, IMAGE_AGENT_DIR):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    from pdf_agent import read_pdf  # type: ignore[import-not-found]

    document = read_pdf(path, use_ocr=use_ocr)
    return "\n".join(page["text"] for page in document["pages"] if page["text"]).strip()


def facts_from_text(text: str) -> dict:
    """Deterministic fact sheet when no language model key is available.

    These are the same keys the PDF agent emits, filled with the first quote that
    matches, so the adapter treats both sources identically.
    """
    facts: dict = {}
    lowered = text.replace("\u00a0", " ")
    # Layout extraction pads with long runs of spaces; collapse them first so the
    # quotes we store are readable and sentence splitting works.
    flattened = re.sub(r"[ \t]{2,}", " ", lowered.replace("\n", " "))
    flattened = re.sub(r"\s+", " ", flattened)

    date_match = re.search(
        r"(?:\ble\b|\bon\b|\bdu\b)?\s*(\d{1,2}\s+[A-Za-z\u00c0-\u017f]+\s+\d{4})",
        flattened,
        re.IGNORECASE,
    )
    if date_match and parse_date(date_match.group(1)):
        sentence = _sentence_around(flattened, date_match.start())
        facts["accident_date"] = {"value": date_match.group(1), "source_quote": sentence}

    amount_match = re.search(
        r"(?:montant|total|amount)[^0-9]{0,40}(\d[\d\s.,]*)\s*(?:eur|euros?|\u20ac)",
        flattened,
        re.IGNORECASE,
    )
    if amount_match and parse_amount(amount_match.group(1)):
        facts["estimate_amount"] = {
            "value": amount_match.group(0).strip(),
            "source_quote": _sentence_around(flattened, amount_match.start()),
        }

    zone_match = re.search(
        r"(pare-chocs[^.;,]*|phare[^.;,]*|porti[e\u00e8]re[^.;,]*|aile[^.;,]*|coffre[^.;,]*)",
        flattened,
        re.IGNORECASE,
    )
    if zone_match:
        facts["damage_zone"] = {
            "value": zone_match.group(1).strip(),
            "source_quote": _sentence_around(flattened, zone_match.start()),
        }

    description = _collision_sentence(flattened)
    if description:
        facts["collision_description"] = {
            "value": description,
            "source_quote": description,
        }
    return facts


def _sentence_around(text: str, position: int) -> str:
    start = max(text.rfind(".", 0, position) + 1, 0)
    end = text.find(".", position)
    end = len(text) if end == -1 else end + 1
    return " ".join(text[start:end].split())


def _collision_sentence(text: str) -> str:
    for sentence in re.split(r"(?<=\.)\s+", text.replace("\n", " ")):
        if re.search(r"accident|collision|heurt|struck|choc", sentence, re.IGNORECASE):
            return sentence.strip()
    return ""


def detect_damage(image: Path) -> object:
    if str(IMAGE_AGENT_DIR) not in sys.path:
        sys.path.insert(0, str(IMAGE_AGENT_DIR))
    from image_agent.detector import DamageDetector  # type: ignore[import-not-found]

    return DamageDetector().predict_all(image)


def normalize_coverage(labels: list[str]) -> list[str]:
    """Map human labels onto the coverage tokens the clauses use.

    Policies are written by people ("Dommages collision", "bris de glace"), while
    the decision layer compares against tokens such as ``collision_damage``. This
    keeps the mapping in one place instead of leaking French wording into rules.
    """
    mapping = {
        "collision_damage": "collision_damage",
        "dommages collision": "collision_damage",
        "collision": "collision_damage",
        "tous risques": "collision_damage",
        "tous risques auto": "collision_damage",
        "vol": "theft",
        "vol et incendie": "theft",
        "incendie": "fire",
        "bris de glace": "glass_breakage",
        "bris de glaces": "glass_breakage",
        "tiers": "third_party_liability",
        "responsabilite civile": "third_party_liability",
    }
    normalised: list[str] = []
    for label in labels:
        key = " ".join(label.strip().lower().split())
        normalised.append(mapping.get(key, key.replace(" ", "_")))
    return list(dict.fromkeys(normalised))


def build_store(
    evidences: list[Evidence], claim_id: str, coverage: list[str], deductible: float
) -> EvidenceStore:
    return EvidenceStore(
        claim_id=claim_id,
        evidences=evidences,
        fraud=FraudAssessment(score=0.0, signals=[]),
        consistency=Consistency(status=ConsistencyStatus.CONSISTENT, issues=[]),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="real_case",
        description="Read a real PDF and photos, then decide the claim.",
    )
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--image", type=Path, action="append", default=[])
    parser.add_argument("--claim-id", default="CLM-REAL-001")
    parser.add_argument("--coverage", action="append", default=[])
    parser.add_argument("--deductible", type=float, default=None)
    parser.add_argument("--policy", type=Path, default=None)
    parser.add_argument("--facts", type=Path, default=None, help="pre-extracted PDF facts JSON")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    text = read_pdf_text(args.pdf)
    if args.facts is not None:
        facts = json.loads(args.facts.read_text(encoding="utf-8-sig"))
    else:
        facts = facts_from_text(text)

    image_payloads = [(image.name, detect_damage(image)) for image in args.image]
    adapted = collect([(args.pdf.name, facts)], image_payloads)
    issues = list(adapted.issues)

    incident_date = _first_attr(adapted.evidences, "ev-form-incident-date", "incident_date")
    description = _first_claim(adapted.evidences, "ev-form-description") or "Sinistre automobile declare."
    amount = _first_attr(adapted.evidences, "ev-pdf-estimate-amount", "amount_eur") or 0.0

    claim = Claim.model_validate(
        {
            "claim_id": args.claim_id,
            "incident": {
                "date": incident_date or _first_attr(
                    adapted.evidences, "ev-pdf-estimate-date", "estimate_date"
                ) or "1970-01-01",
                "description": description,
                "estimated_amount_eur": amount,
            },
            "policy": {
                "policy_id": "POL-REAL",
                "coverage": args.coverage,
                "deductible_eur": args.deductible,
            },
        }
    )

    policy_evidence = Evidence(
        evidence_id="ev-form-policy",
        source_type="form",
        source_ref=args.pdf.name,
        claim="Police du dossier declaree.",
        confidence=0.99,
        attributes={
            "policy_id": claim.policy.policy_id,
            "coverage": normalize_coverage(list(args.coverage)),
            "deductible_eur": claim.policy.deductible_eur,
            "effective_from": None,
            "effective_to": None,
        },
    )

    store = build_store(
        [policy_evidence, *adapted.evidences], args.claim_id, list(args.coverage), args.deductible or 0.0
    )
    audit = consistency.audit(store)
    contract_result = contract.extract(
        claim,
        _resolved_policy(claim),
        has_image=bool(args.image),
        has_document=True,
        inconsistent=audit.consistency.status.value == "inconsistent",
        policy_document=args.policy,
    )
    store.evidences.extend(contract_result.evidences)
    issues.extend(contract_result.issues)

    risk = fraud.assess(store, audit)
    store.fraud = risk.assessment
    store.consistency = audit.consistency
    decision = arbiter.decide(store, audit, risk, contract_result.clauses)

    payload = {
        "claim_id": args.claim_id,
        "facts": facts,
        "evidence_ids": [item.evidence_id for item in store.evidences],
        "issues": issues,
        "fraud": {"score": risk.assessment.score, "level": risk.level, "signals": risk.signals},
        "decision": decision.as_dict(),
    }
    text_out = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text_out + "\n", encoding="utf-8")
    print(text_out)
    return 0


def _resolved_policy(claim: Claim):
    from app.models import ResolvedPolicy

    block = claim.policy
    coverage = block.coverage if block is not None else None
    return ResolvedPolicy(
        policy_id=block.policy_id if block is not None else "POL-REAL",
        coverage=normalize_coverage(
            block.coverage if isinstance(block.coverage, list) else [block.coverage]
            if block is not None and block.coverage
            else []
        ),
        deductible_eur=block.deductible_eur if block is not None else None,
    )


def _first_attr(evidences: list[Evidence], evidence_id: str, key: str):
    for evidence in evidences:
        if evidence.evidence_id == evidence_id:
            return evidence.attributes.get(key)
    return None


def _first_claim(evidences: list[Evidence], evidence_id: str) -> str | None:
    for evidence in evidences:
        if evidence.evidence_id == evidence_id:
            return evidence.claim
    return None


if __name__ == "__main__":
    raise SystemExit(main())

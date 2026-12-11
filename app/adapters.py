"""Adapters from real reader output into the typed evidence contract.

Two readers produce real data:

- ``agent/PDF agent`` (pdfplumber + optional OCR + Groq) returns a claim fact
  sheet where every value carries a ``source_quote``.
- ``agent/Image agent`` (YOLO ``claimlens_best.pt``) returns a damage box per
  photo.

Both are outside the PRD schema: no ``ev-`` ids, no confidence contract for the
PDF facts. This module is the only bridge. It emits exactly the ids the
consistency auditor, the fraud aggregator and the blind arbiter already read, so
the decision layer stays unchanged and still never sees a file path.

Run it as a step before the pipeline::

    python -m app.adapters --pdf-payload pdf_output.json --image-json image_output.json
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from .models import Evidence, SourceType

# Confidence assigned to a fact the language model quoted from the page. It is
# not a probability of the claim being true; it is how much the pipeline trusts
# the extraction step, and it is lower than the pattern reader's 0.99 because a
# model can mis-read a page.
LLM_CONFIDENCE = 0.92
OCR_CONFIDENCE = 0.85
DETECTION_CONFIDENCE_FLOOR = 0.25

_MONTHS = {
    "janvier": 1, "jan": 1, "january": 1,
    "fevrier": 2, "fev": 2, "february": 2, "feb": 2,
    "mars": 3, "mar": 3, "march": 3,
    "avril": 4, "avr": 4, "april": 4, "apr": 4,
    "mai": 5, "may": 5,
    "juin": 6, "jun": 6, "june": 6,
    "juillet": 7, "juil": 7, "jul": 7, "july": 7,
    "aout": 8, "aug": 8, "august": 8,
    "septembre": 9, "sept": 9, "sep": 9, "september": 9,
    "octobre": 10, "oct": 10, "october": 10,
    "novembre": 11, "nov": 11, "november": 11,
    "decembre": 12, "dec": 12, "december": 12,
}


@dataclass
class AdapterResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def fold(value: str) -> str:
    """Lowercase and strip accents so French and English spellings match."""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).lower()


def _quote(item: Any) -> str:
    """Return the page quote behind a fact, or an empty string."""
    if isinstance(item, dict):
        for key in ("source_quote", "quote", "evidence"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return " ".join(value.split())
    if isinstance(item, list):
        for child in item:
            quote = _quote(child)
            if quote:
                return quote
    return ""


def _page(item: Any) -> int | None:
    if isinstance(item, dict):
        value = item.get("page_number")
        if type(value) is int and value >= 1:
            return value
    if isinstance(item, list):
        for child in item:
            page = _page(child)
            if page is not None:
                return page
    return None


def _value(item: Any) -> str:
    if isinstance(item, dict):
        value = item.get("value")
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
        if value is not None:
            return " ".join(str(value).split())
    if isinstance(item, list):
        values = [_value(child) for child in item]
        return "; ".join(dict.fromkeys(value for value in values if value))
    if isinstance(item, str):
        return " ".join(item.split())
    return ""


def _scalar(item: Any) -> str:
    """Accept both ``{"value": x}`` and a plain scalar."""
    value = _value(item)
    if value:
        return value
    if isinstance(item, (int, float)):
        return str(item)
    return ""


def first_present(facts: dict, *keys: str) -> tuple[str, str, int | None]:
    """Return the first non-empty ``(value, quote, page)`` for the given keys."""
    for key in keys:
        if key not in facts:
            continue
        value = _scalar(facts[key])
        if value:
            return value, _quote(facts[key]), _page(facts[key])
    return "", "", None


def parse_amount(text: str) -> float | None:
    """Pull the first currency-like number out of a free sentence."""
    if not text:
        return None
    cleaned = text.replace("\u00a0", " ").replace("\u202f", " ")
    match = re.search(r"(\d[\d\s.,]*)\s*(?:eur|euros?|\u20ac)?", cleaned, re.IGNORECASE)
    if not match:
        return None
    raw = re.sub(r"\s+", "", match.group(1).rstrip(".,"))
    if not raw:
        return None
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        whole, _, cents = raw.rpartition(",")
        raw = f"{whole.replace(',', '')}.{cents}" if len(cents) == 2 else raw.replace(",", "")
    elif "." in raw:
        whole, _, cents = raw.rpartition(".")
        raw = f"{whole.replace('.', '')}.{cents}" if len(cents) == 2 else raw.replace(".", "")
    try:
        amount = float(raw)
    except ValueError:
        return None
    return amount if amount >= 0 else None


def parse_date(text: str) -> str | None:
    """Return an ISO date from French or English wording, or None."""
    if not text:
        return None
    folded = fold(text)

    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", folded)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3))).isoformat()
        except ValueError:
            return None

    numeric = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", folded)
    if numeric:
        try:
            return date(int(numeric.group(3)), int(numeric.group(2)), int(numeric.group(1))).isoformat()
        except ValueError:
            return None

    # "8 decembre 2026", "8 décembre 2026", "December 7, 2026", "7 Dec 2026"
    for match in re.finditer(
        r"\b(?:(\d{1,2})(?:er)?\s+([a-z]+)\s+(\d{4})|([a-z]+)\s+(\d{1,2}),?\s+(\d{4}))\b",
        folded,
    ):
        if match.group(1):
            day, name, year = int(match.group(1)), match.group(2), int(match.group(3))
        else:
            day, name, year = int(match.group(5)), match.group(4), int(match.group(6))
        month = _MONTHS.get(name)
        if month is None:
            continue
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            continue
    return None


def _ev(
    evidence_id: str,
    source_type: SourceType,
    source_ref: str,
    claim: str,
    confidence: float,
    attributes: dict,
) -> Evidence:
    return Evidence(
        evidence_id=evidence_id,
        source_type=source_type,
        source_ref=source_ref,
        claim=claim,
        confidence=max(0.0, min(1.0, confidence)),
        attributes=attributes,
    )


def _ref(source_name: str, field_name: str, page: int | None) -> str:
    suffix = f"#{field_name}"
    if page is not None:
        suffix += f"#page={page}"
    return f"{source_name}{suffix}"


def from_pdf_facts(
    facts: dict,
    *,
    source_name: str = "claim.pdf",
    confidence: float = LLM_CONFIDENCE,
    expect_estimate: bool = False,
    expect_accident: bool = False,
) -> AdapterResult:
    """Map a PDF agent fact sheet to the ids the decision layer reads.

    A fact without a ``source_quote`` is dropped and reported. That is the
    contract: the language model may say "not stated", it may not say something
    it cannot point at on the page.
    """
    result = AdapterResult()
    facts = facts if isinstance(facts, dict) else {}

    def take(*keys: str) -> tuple[str, str, int | None]:
        value, quote, page = first_present(facts, *keys)
        if value and not quote:
            result.issues.append(
                f"unverified_fact: {keys[0]} in {source_name} has no source_quote"
            )
            return "", "", None
        return value, quote, page

    amount_text, amount_quote, amount_page = take(
        "estimate_amount", "repair_estimate", "total_amount", "amount"
    )
    amount = parse_amount(amount_text)
    if amount is not None:
        result.evidences.append(
            _ev(
                "ev-pdf-estimate-amount",
                SourceType.PDF,
                _ref(source_name, "estimate_amount", amount_page),
                f"Le document indique un montant de {amount:.2f} EUR TTC.",
                confidence,
                {
                    "amount_eur": amount,
                    "source_quote": amount_quote,
                    "page_number": amount_page,
                },
            )
        )
    elif expect_estimate:
        result.issues.append(
            f"extraction_failed : aucun montant de devis trouvé dans {source_name}"
        )

    estimate_date_text, estimate_date_quote, estimate_date_page = take(
        "estimate_date", "invoice_date"
    )
    estimate_date = parse_date(estimate_date_text)
    if estimate_date is not None:
        result.evidences.append(
            _ev(
                "ev-pdf-estimate-date",
                SourceType.PDF,
                _ref(source_name, "estimate_date", estimate_date_page),
                f"Le document est date du {estimate_date}.",
                confidence,
                {
                    "estimate_date": estimate_date,
                    "source_quote": estimate_date_quote,
                    "page_number": estimate_date_page,
                },
            )
        )

    zone, zone_quote, zone_page = take(
        "damage_zone", "zone", "damaged_parts"
    )
    if zone:
        result.evidences.append(
            _ev(
                "ev-pdf-estimate-zone",
                SourceType.PDF,
                _ref(source_name, "damage_zone", zone_page),
                f"Le document situe le dommage sur : {zone}.",
                confidence,
                {
                    "zone": zone,
                    "source_quote": zone_quote,
                    "page_number": zone_page,
                },
            )
        )

    incident_date_text, incident_date_quote, incident_date_page = take(
        "accident_date", "incident_date", "date_of_loss"
    )
    incident_date = parse_date(incident_date_text)
    if incident_date is not None:
        result.evidences.append(
            _ev(
                "ev-pdf-accident-date",
                SourceType.PDF,
                _ref(source_name, "accident_date", incident_date_page),
                f"Le document situe l'accident au {incident_date}.",
                confidence,
                {
                    "incident_date": incident_date,
                    "source_quote": incident_date_quote,
                    "page_number": incident_date_page,
                },
            )
        )
    elif expect_accident:
        result.issues.append(
            f"extraction_failed : aucune date de sinistre trouvée dans {source_name}"
        )

    accident_time, time_quote, time_page = take("accident_time")
    if accident_time:
        result.evidences.append(
            _ev(
                "ev-pdf-accident-time",
                SourceType.PDF,
                _ref(source_name, "accident_time", time_page),
                f"Le document situe l'accident a {accident_time}.",
                confidence,
                {
                    "accident_time": accident_time,
                    "source_quote": time_quote,
                    "page_number": time_page,
                },
            )
        )

    description, description_quote, description_page = take(
        "collision_description", "description", "circumstances"
    )
    if description:
        result.evidences.append(
            _ev(
                "ev-pdf-description",
                SourceType.PDF,
                _ref(source_name, "collision_description", description_page),
                description,
                confidence,
                {
                    "description": description,
                    "source_quote": description_quote,
                    "page_number": description_page,
                },
            )
        )

    location, location_quote, location_page = take("location", "place")
    if location:
        result.evidences.append(
            _ev(
                "ev-pdf-location",
                SourceType.PDF,
                _ref(source_name, "location", location_page),
                f"Lieu déclaré : {location}.",
                confidence,
                {
                    "location": location,
                    "source_quote": location_quote,
                    "page_number": location_page,
                },
            )
        )

    return result


def from_image_detections(
    detections: Any,
    *,
    source_name: str = "photo.jpg",
    index: int = 0,
    detector: str = "claimlens_best.pt",
) -> AdapterResult:
    """Map YOLO detections to one damage evidence row per photo.

    The model classifies *damage type*, not the vehicle panel. The row therefore
    carries ``damage_type`` and no ``zone``: writing "dent" into ``zone`` would
    make the auditor compare a damage class with a body panel and report a
    contradiction that does not exist.
    """
    result = AdapterResult()
    items = detections if isinstance(detections, list) else [detections]
    kept = [
        item
        for item in items
        if isinstance(item, dict)
        and float(item.get("confidence_of_image") or 0) >= DETECTION_CONFIDENCE_FLOOR
    ]

    if not kept:
        result.evidences.append(
            _ev(
                f"ev-image-photo-{index + 1}-clear",
                SourceType.IMAGE,
                source_name,
                "Aucun dommage détecté sur la photo au seuil de confiance retenu.",
                0.55,
                {
                    "finding": "clear",
                    "severity": "none",
                    "detector": detector,
                },
            )
        )
        return result

    for damage_index, item in enumerate(kept):
        damage_type = str(item.get("damage_type_CV") or item.get("damage_type") or "damage")
        confidence = float(item.get("confidence_of_image") or 0.0)
        report_box = item.get("report_box", confidence >= 0.60)
        suffix = f"-{damage_index + 1}" if damage_index else ""
        result.evidences.append(
            _ev(
                f"ev-image-photo-{index + 1}{suffix}-damage",
                SourceType.IMAGE,
                f"{source_name}#box" if report_box else source_name,
                f"Le modèle de vision détecte : {damage_type} (confiance {confidence:.2f}).",
                confidence,
                {
                    "finding": "damage" if report_box else "unconfirmed_prediction",
                    "damage_type_CV": damage_type,
                    "report_box": report_box,
                    **({key: item[key] for key in ("box_xyxy_pixels", "image_size_pixels") if key in item} if report_box else {}),
                    "detector": detector,
                },
            )
        )

    return result


def collect(
    pdf_payloads: list[tuple[str, dict]] | None = None,
    image_payloads: list[tuple[str, Any]] | None = None,
    *,
    pdf_confidence: float = LLM_CONFIDENCE,
) -> AdapterResult:
    """Merge every reader's output into one evidence list, one row per id."""
    result = AdapterResult()
    seen: set[str] = set()

    def extend(part: AdapterResult) -> None:
        result.issues.extend(part.issues)
        for evidence in part.evidences:
            if evidence.evidence_id in seen:
                continue
            seen.add(evidence.evidence_id)
            result.evidences.append(evidence)

    for name, payload in pdf_payloads or []:
        extend(
            from_pdf_facts(
                payload,
                source_name=name,
                confidence=pdf_confidence,
                expect_estimate=any(
                    key in payload for key in ("estimate_amount", "repair_estimate", "total_amount")
                ),
                expect_accident=any(
                    key in payload for key in ("accident_date", "incident_date", "date_of_loss")
                ),
            )
        )
    for index, (name, payload) in enumerate(image_payloads or []):
        extend(from_image_detections(payload, source_name=name, index=index))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adapters",
        description="Convert PDF and image reader output into typed evidence JSON.",
    )
    parser.add_argument("--pdf-payload", type=Path, action="append", default=[])
    parser.add_argument("--image-json", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    pdf_payloads = [
        (path.stem, json.loads(path.read_text(encoding="utf-8-sig")))
        for path in args.pdf_payload
    ]
    image_payloads = [
        (path.stem, json.loads(path.read_text(encoding="utf-8-sig")))
        for path in args.image_json
    ]
    result = collect(pdf_payloads, image_payloads)
    payload = {
        "evidences": [item.model_dump(mode="json") for item in result.evidences],
        "issues": result.issues,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

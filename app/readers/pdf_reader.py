"""Real PDF reader: pdfplumber text, OCR fallback, Groq quoted extraction.

Two levels, in this order:

1. ``pdf_agent.read_pdf`` gets the text layer, or OCRs a scanned page.
2. ``claim_agent.extract_claim`` asks the language model for the fixed fact
   schema, and rejects any fact whose quote is not literally on the cited page.

If the model is not configured or fails, a deterministic reader fills the same
keys and the issue log says the LLM was not used. The decision layer cannot tell
which reader won, because both produce the same evidence ids.
"""

from __future__ import annotations

import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..adapters import AdapterResult, from_pdf_facts, parse_amount, parse_date
from ..capabilities import probe
from ..models import Evidence
from ..validation import ResolvedAttachment
from ..llm import network_enabled

PDF_AGENT_DIR = Path(__file__).resolve().parents[2] / "agent" / "PDF agent"


@dataclass
class PdfReaderResult:
    evidences: list[Evidence] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)
    used: str = "rules"
    elapsed_ms: float = 0.0
    page_status: list[str] = field(default_factory=list)


def _imports():
    if str(PDF_AGENT_DIR) not in sys.path:
        sys.path.insert(0, str(PDF_AGENT_DIR))
    from pdf_agent import read_pdf  # type: ignore[import-not-found]

    return read_pdf


def read_document(path: Path, *, use_ocr: bool = True) -> dict:
    read_pdf = _imports()
    return read_pdf(path, use_ocr=use_ocr)


def extract(attachments: list[ResolvedAttachment]) -> PdfReaderResult:
    """Read every PDF attachment and map the facts into evidence rows."""
    result = PdfReaderResult()

    for attachment in attachments:
        if attachment.path.suffix.lower() != ".pdf" or not attachment.exists:
            continue

        started = time.perf_counter()
        try:
            document = read_document(
                attachment.path,
                use_ocr=probe()["ocr"].available,
            )
        except Exception as exc:  # noqa: BLE001 - a broken PDF is a gap, not a crash
            result.issues.append(
                f"extraction_failed : impossible d'ouvrir {attachment.path.name} ({exc})"
            )
            continue

        pages = document.get("pages") or []
        result.page_status.extend(
            f"{attachment.path.name}:{page.get('page_number')}:{page.get('status')}"
            for page in pages
        )
        text = "\n".join(page.get("text") or "" for page in pages).strip()
        if not text:
            result.issues.append(
                f"extraction_failed : aucun texte lisible dans {attachment.path.name}"
            )
            continue

        facts: dict[str, Any] = {}
        reader = "rules"
        if network_enabled() and probe()["pdf_llm"].available:
            try:
                from claim_agent import extract_claim  # type: ignore[import-not-found]

                facts = extract_claim(pages)
                reader = "llm"
                if facts.get("ambiguous_fields"):
                    result.issues.append("low_quality: conflicting PDF fields require review: " + ", ".join(facts["ambiguous_fields"]))
            except Exception as exc:  # noqa: BLE001 - fall back with a visible reason
                result.issues.append(
                    f"pdf_llm_failed: {attachment.path.name} ({exc}); used rule reader"
                )

        if not facts:
            facts = facts_from_text(text)
            reader = "rules"

        part: AdapterResult = from_pdf_facts(
            facts,
            source_name=attachment.path.name,
            confidence=0.92 if reader == "llm" else 0.90,
            expect_estimate=any(
                facts.get(key) is not None for key in ("estimate_amount", "repair_estimate", "total_amount")
            ),
            expect_accident=any(
                facts.get(key) is not None for key in ("accident_date", "incident_date", "date_of_loss")
            ),
        )
        result.evidences.extend(part.evidences)
        result.issues.extend(part.issues)
        result.facts.update(facts)
        result.used = reader
        result.elapsed_ms += round((time.perf_counter() - started) * 1000, 2)

    return result


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).lower()


def _sentence_around(text: str, position: int) -> str:
    start = max(text.rfind(".", 0, position) + 1, 0)
    end = text.find(".", position)
    end = len(text) if end == -1 else end + 1
    return " ".join(text[start:end].split())


def _circonstances(text: str) -> str:
    """Return the accident-circumstances section, if the document has headings."""
    folded = _fold(text)
    start = folded.find("circonstances")
    if start == -1:
        return text
    tail = folded[start:]
    end = len(tail)
    for marker in ("personnes", "dommages", "blessures", "vehicules impliques"):
        position = tail.find(marker, 20)
        if position != -1:
            end = min(end, position)
    return text[start : start + end]


def facts_from_text(text: str) -> dict[str, Any]:
    """Deterministic fallback when the language model is unavailable.

    It deliberately reads the "circonstances" section for the accident date so a
    report date such as "document établi le 10 décembre" cannot be mistaken for
    the date of loss.
    """
    facts: dict[str, Any] = {}
    title = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if re.search(r"\b(?:motor insurance agreement|insurance policy|contrat d.assurance|police d.assurance)\b", _fold(title)):
        return facts
    flattened = " ".join(text.replace("\u00a0", " ").replace("\u202f", " ").split())
    section = " ".join(_circonstances(flattened).split())

    dates = re.finditer(
        r"(?:\ble\b|\bon\b|\bdu\b)?\s*(\d{1,2}(?:er)?\s+[A-Za-z\u00c0-\u017f]+\s+\d{4})",
        section,
        re.IGNORECASE,
    )
    for date_match in dates:
        quote = _sentence_around(section, date_match.start())
        if not parse_date(date_match.group(1)) or not re.search(
            r"\b(?:accident|collision|incident|sinistre|heurt\w*|struck|choc)\b", quote, re.IGNORECASE
        ):
            continue
        if re.search(r"(?:policy period|effective date|estimate date|date du devis|periode de validite)", _fold(quote)):
            continue
        facts["accident_date"] = {
            "value": date_match.group(1),
            "source_quote": quote,
        }
        break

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

    date_line = re.search(
        r"(?:date\s+du\s+devis|estimate\s+date)\s*:\s*([0-9]{4}-[0-9]{2}-[0-9]{2})",
        flattened,
        re.IGNORECASE,
    )
    if date_line:
        facts["estimate_date"] = {
            "value": date_line.group(1),
            "source_quote": _sentence_around(flattened, date_line.start()),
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

    description = ""
    for sentence in re.split(r"(?<=\.)\s+", section):
        if re.search(r"accident|collision|heurt|struck|choc", sentence, re.IGNORECASE):
            description = sentence.strip()
            break
    if description:
        facts["collision_description"] = {
            "value": description,
            "source_quote": description,
        }
    return facts

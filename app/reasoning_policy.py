"""Shared inputs and thresholds for deterministic validation and settlement."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
from pathlib import Path

@dataclass(frozen=True)
class Thresholds:
    conformity_acceptance: float
    mandatory_support: float
    risk_review: float
    critical_contradiction: float
    cr_sufficiency_acceptance: float = 1.0
    fa_sufficiency_acceptance: float = 0.65

    def __post_init__(self):
        for key, value in vars(self).items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError(f"Reasoning threshold {key} must be between 0 and 1.")


@lru_cache(maxsize=4)
def load_thresholds(path=None):
    source = Path(path) if path else Path(__file__).with_name("reasoning_config.json")
    return Thresholds(**json.loads(source.read_text(encoding="utf-8")))


def evidence_row(rows, identifier, field, source_type):
    return next((row for row in rows if row["evidence_id"] == identifier
                 and row["data"].get("source_type", source_type) == source_type),
                next((row for row in rows if field in row["data"]
                      and row["data"].get("source_type", source_type) == source_type), None))


def value(row, field):
    return row["data"].get(field) if row else None


def evidence_ids(*rows):
    return sorted({row["evidence_id"] for row in rows if row is not None})


def date_value(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def money(amount):
    if isinstance(amount, bool) or not isinstance(amount, (int, float, Decimal)):
        return None
    try:
        result = Decimal(str(amount))
    except InvalidOperation:
        return None
    return result if result.is_finite() and result >= 0 else None


def policy_and_estimate(rows):
    policy = evidence_row(rows, "ev-form-policy", "coverage", "form")
    estimate = evidence_row(rows, "ev-pdf-estimate-amount", "repair_amount_eur", "pdf")
    return policy, estimate


def repair_amount(estimate):
    amount = value(estimate, "amount_eur")
    return money(amount if amount is not None else value(estimate, "repair_amount_eur"))

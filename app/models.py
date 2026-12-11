"""Typed contracts shared by every agent.

The shapes follow ``contracts/evidence-store.schema.json`` so the JSON we emit
can be validated against the provided schema in tests.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourceType(str, Enum):
    FORM = "form"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"
    CONTRACT = "contract"


class ConsistencyStatus(str, Enum):
    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str | None = None
    claim: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list)


class Consistency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudAssessment
    consistency: Consistency


_IMAGE_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".webp"}
_DOCUMENT_EXTENSIONS = {".pdf", ".txt", ".md"}
_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg"}


def attachment_type_from_path(path: str) -> str:
    """Infer a coarse attachment type from the file extension."""
    suffix = Path(path).suffix.lower()
    if suffix in _IMAGE_EXTENSIONS:
        return "image"
    if suffix in _DOCUMENT_EXTENSIONS:
        return "pdf"
    if suffix in _AUDIO_EXTENSIONS:
        return "audio"
    return "document"


class Incident(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    type: str | None = None
    location: str | None = None
    description: str = Field(min_length=1)
    estimated_amount_eur: float = Field(ge=0.0)


class ClaimPolicy(BaseModel):
    """Inline policy block used by the sample claim."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str = Field(min_length=1)
    coverage: str | list[str] | None = None
    deductible_eur: float | None = Field(default=None, ge=0.0)
    effective_from: date | None = None
    effective_to: date | None = None

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.effective_from and self.effective_to and self.effective_from > self.effective_to:
            raise ValueError("Policy effective_from must not be after effective_to.")
        return self


class Attachment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["image", "pdf", "audio", "document", "form"]
    path: str = Field(min_length=1)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    domain: Literal["auto"] = "auto"
    declared_at: datetime | None = None
    incident: Incident
    policy: ClaimPolicy | None = None
    policy_id: str | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    reported_by: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalise_input(cls, data: Any) -> Any:
        """Accept both claim shapes present in the repository.

        The demo claim puts the amount inside ``incident`` and uses attachment
        objects. The synthetic pack puts the amount at the top level and uses a
        list of paths. Normalising here keeps every agent simple.
        """
        if not isinstance(data, dict):
            return data

        data = dict(data)

        incident = data.get("incident")
        if isinstance(incident, dict):
            incident = dict(incident)
            if "estimated_amount_eur" not in incident and "estimated_amount_eur" in data:
                incident["estimated_amount_eur"] = data.pop("estimated_amount_eur")
            elif "estimated_amount_eur" in data:
                # Avoid an extra-field error when both shapes are present.
                data.pop("estimated_amount_eur")
            data["incident"] = incident

        attachments = data.get("attachments")
        if isinstance(attachments, list):
            data["attachments"] = [
                {"type": attachment_type_from_path(item), "path": item}
                if isinstance(item, str)
                else item
                for item in attachments
            ]

        return data


class Policy(BaseModel):
    """Policy record from ``data/synthetic-dataset/policies.json``."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str = Field(min_length=1)
    product: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float | None = Field(default=None, ge=0.0)


class ResolvedPolicy(BaseModel):
    """Policy data after merging the inline block or the policy table."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str
    product: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    coverage: list[str] = Field(default_factory=list)
    deductible_eur: float | None = None
    source: Literal["claim", "policy_table"] = "policy_table"

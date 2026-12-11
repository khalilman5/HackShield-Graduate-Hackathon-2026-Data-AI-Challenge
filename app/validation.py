"""Claim intake checks.

Validation errors use the ``invalid_input`` family from ARCHITECTURE.md. A
missing attachment reference is an error; an attachment that is simply absent
from the list is an evidence gap handled later by consistency and routing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .models import Claim, ResolvedPolicy


SUPPORTED_EXTENSIONS = {
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".pdf",
    ".txt",
    ".md",
    ".wav",
    ".mp3",
    ".m4a",
    ".ogg",
}


@dataclass(frozen=True)
class ResolvedAttachment:
    type: str
    path: Path
    exists: bool


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    attachments: list[ResolvedAttachment] = field(default_factory=list)
    policy: ResolvedPolicy | None = None


class ClaimInputError(Exception):
    """Raised when a claim cannot enter the pipeline."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def validate_claim(
    claim: Claim,
    claim_path: Path,
    policy: ResolvedPolicy | None,
) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    attachments: list[ResolvedAttachment] = []

    if not claim.claim_id.strip():
        errors.append("missing_claim_id: claim_id must not be empty")

    if claim.policy is None and not claim.policy_id:
        errors.append("policy_missing: claim has no inline policy and no policy_id")
    elif claim.policy_id and policy is None:
        errors.append(f"policy_not_found: {claim.policy_id} is not in the policy table")

    if not claim.attachments:
        warnings.append("no_attachments: claim has no attachments")

    seen: set[Path] = set()
    for attachment in claim.attachments:
        path = (claim_path.parent / attachment.path).resolve()
        if path in seen:
            warnings.append(f"duplicate_attachment: {attachment.path}")
        seen.add(path)

        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_EXTENSIONS:
            errors.append(
                f"unsupported_type: {attachment.path} has unsupported extension {suffix or '(none)'}"
            )

        exists = path.exists()
        if not exists:
            errors.append(f"missing_file: {attachment.path} does not exist")

        attachments.append(
            ResolvedAttachment(type=attachment.type, path=path, exists=exists)
        )

    if attachments and not any(item.type == "image" for item in attachments):
        warnings.append("no_image: claim has no image attachment")
    if attachments and not any(item.type in {"pdf", "document"} for item in attachments):
        warnings.append("no_document: claim has no document attachment")

    return ValidationResult(
        ok=not errors,
        errors=errors,
        warnings=warnings,
        attachments=attachments,
        policy=policy,
    )

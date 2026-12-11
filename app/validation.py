"""Claim intake checks.

Validation errors use the ``invalid_input`` family from ARCHITECTURE.md. A
missing attachment reference is an error; an attachment that is simply absent
from the list is an evidence gap handled later by consistency and routing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .classification import attachment_route, trim_text
from .models import Claim, ResolvedPolicy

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
    attachments: list[ResolvedAttachment] = []

    if not claim.claim_id.strip():
        errors.append("missing_claim_id: claim_id must not be empty")
    if not trim_text(claim.incident.description):
        errors.append("missing_description: incident description must not be empty")

    if claim.policy is None and not claim.policy_id:
        errors.append("policy_missing: claim has no inline policy and no policy_id")
    elif claim.policy_id and policy is None:
        errors.append(f"policy_not_found: {claim.policy_id} is not in the policy table")

    for attachment in claim.attachments:
        path = (claim_path.parent / attachment.path).resolve()
        route = attachment_route(path)
        if route is None:
            errors.append(f"unsupported_type: {attachment.path} has an unsupported extension")
        elif not path.is_file():
            errors.append(f"missing_file: {attachment.path} is not a file")
        elif path.stat().st_size == 0:
            errors.append(f"empty_file: {attachment.path} is empty")
        else:
            attachments.append(ResolvedAttachment(type=route, path=path, exists=True))

    return ValidationResult(
        ok=not errors,
        errors=errors,
        attachments=attachments,
        policy=policy,
    )

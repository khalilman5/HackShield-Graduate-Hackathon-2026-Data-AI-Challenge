"""Load claims and policies from the repository files."""

from __future__ import annotations

import json
from pathlib import Path

from .models import Claim, ClaimPolicy, Policy, ResolvedPolicy
from .policy import normalize as normalize_coverage


def load_claims(path: Path) -> list[Claim]:
    """Load one claim or a list of claims from a JSON file."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = data if isinstance(data, list) else [data]
    return [Claim.model_validate(item) for item in items]


def load_policies(path: Path | None) -> dict[str, Policy]:
    """Load the policy table, keyed by policy id."""
    if path is None or not path.exists():
        return {}

    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = list(data.values()) if isinstance(data, dict) else data
    policies: dict[str, Policy] = {}
    for item in items:
        policy = Policy.model_validate(item)
        policies[policy.policy_id] = policy
    return policies


def resolve_policy(claim: Claim, policies: dict[str, Policy]) -> ResolvedPolicy | None:
    """Merge the inline policy block or the policy table into one record."""
    if claim.policy is not None:
        coverage = claim.policy.coverage
        if isinstance(coverage, str):
            coverage_list = [coverage]
        elif coverage is None:
            coverage_list = []
        else:
            coverage_list = list(coverage)
        return ResolvedPolicy(
            policy_id=claim.policy.policy_id,
            coverage=normalize_coverage(coverage_list),
            deductible_eur=claim.policy.deductible_eur,
            limit_eur=claim.policy.limit_eur,
            effective_from=claim.policy.effective_from,
            effective_to=claim.policy.effective_to,
            source="claim",
        )

    if claim.policy_id and claim.policy_id in policies:
        policy = policies[claim.policy_id]
        return ResolvedPolicy(
            policy_id=policy.policy_id,
            product=policy.product,
            effective_from=policy.effective_from,
            effective_to=policy.effective_to,
            coverage=normalize_coverage(policy.coverage),
            deductible_eur=policy.deductible_eur,
            limit_eur=policy.limit_eur,
            source="policy_table",
        )

    return None


def inline_policy(claim: Claim) -> ClaimPolicy | None:
    """Small convenience for tests and future agents."""
    return claim.policy

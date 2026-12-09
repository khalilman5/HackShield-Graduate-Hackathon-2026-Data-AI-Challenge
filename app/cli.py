"""Command line entry point for the extraction pipeline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .orchestrator import run_claim
from .validation import ClaimInputError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vericlaim",
        description="Run the VeriClaim extraction pipeline on one claim.",
    )
    parser.add_argument("claim", type=Path, help="claim JSON file")
    parser.add_argument(
        "--claim-id",
        default=None,
        help="select a claim when the file contains a list",
    )
    parser.add_argument(
        "--policies",
        type=Path,
        default=None,
        help="policy table JSON (defaults to the repository one)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="write the EvidenceStore to this file instead of stdout",
    )
    parser.add_argument(
        "--policy",
        type=Path,
        default=None,
        help="policy markdown with clause sections (defaults to the repository one)",
    )
    parser.add_argument(
        "--cite",
        action="append",
        default=None,
        metavar="CLAUSE_ID",
        help="cite this clause id instead of the retrieved ones (repeatable)",
    )
    args = parser.parse_args(argv)

    try:
        result = run_claim(
            claim_path=args.claim,
            policies_path=args.policies,
            claim_id=args.claim_id,
            policy_document=args.policy,
            citations=args.cite,
        )
    except ClaimInputError as exc:
        _print_error("invalid_input", exc.errors)
        return 2
    except ValueError as exc:
        _print_error("claim_selection_error", [str(exc)])
        return 2

    payload = result.store.model_dump(mode="json")
    text = json.dumps(payload, ensure_ascii=False, indent=2)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)

    for message in [*result.validation.warnings, *result.issues]:
        print(f"warning: {message}", file=sys.stderr)

    if not result.citations.valid:
        print(f"warning: {result.citations.explain()}", file=sys.stderr)
        _print_error("citation_invalid", [f"{item}" for item in result.citations.log()])
        return 3

    return 0


def _print_error(code: str, details: list[str]) -> None:
    payload = {"error": code, "details": details}
    print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())

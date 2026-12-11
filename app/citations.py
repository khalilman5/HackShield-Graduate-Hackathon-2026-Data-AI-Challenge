"""Citation validation.

Two rules, both from ``ARCHITECTURE.md`` and ``EVALUATOR_GUIDE.md``:

1. A cited clause must exist in the clause registry.
2. A cited clause must have clause evidence in the EvidenceStore, so the citation
   points at a stored, inspectable row rather than a string a model typed.

A rejected citation is never silently dropped. It is logged with a reason and it
sets the run's error state to ``citation_invalid``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .contracts import Clause
from .models import EvidenceStore

OK = "ok"
UNKNOWN_CLAUSE = "unknown_clause"
NOT_IN_STORE = "not_in_store"


@dataclass(frozen=True)
class CitationCheck:
    clause_id: str
    accepted: bool
    reason: str
    detail: str = ""
    clause: Clause | None = None

    def as_log(self) -> dict[str, str]:
        return {
            "clause_id": self.clause_id,
            "reason": self.reason,
            "detail": self.detail,
        }


@dataclass
class CitationReport:
    checks: list[CitationCheck] = field(default_factory=list)

    @property
    def accepted(self) -> list[CitationCheck]:
        return [item for item in self.checks if item.accepted]

    @property
    def rejected(self) -> list[CitationCheck]:
        return [item for item in self.checks if not item.accepted]

    @property
    def valid(self) -> bool:
        return not self.rejected

    @property
    def error_state(self) -> str | None:
        """Error state name from ARCHITECTURE.md, or None when all citations hold."""
        return None if self.valid else "citation_invalid"

    @property
    def accepted_ids(self) -> list[str]:
        return [item.clause_id for item in self.accepted]

    def log(self) -> list[dict[str, str]]:
        """Only rejected citations, in the shape a run log would keep."""
        return [item.as_log() for item in self.rejected]

    def explain(self) -> str:
        if self.valid:
            names = ", ".join(self.accepted_ids) or "none"
            return f"citation_invalid: no; accepted citations: {names}"
        parts = [
            f"{item.clause_id} ({item.reason}: {item.detail})" for item in self.rejected
        ]
        return "citation_invalid: yes; rejected: " + "; ".join(parts)


def _stored_clause_ids(store: EvidenceStore) -> set[str]:
    ids: set[str] = set()
    for evidence in store.evidences:
        if evidence.source_type.value != "contract":
            continue
        clause_id = evidence.attributes.get("clause_id")
        if isinstance(clause_id, str):
            ids.add(clause_id)
    return ids


def _evidence_ids(store: EvidenceStore) -> set[str]:
    return {evidence.evidence_id for evidence in store.evidences}


def validate_citations(
    cited: list[str],
    clauses: dict[str, Clause],
    store: EvidenceStore,
) -> CitationReport:
    """Check each cited id and keep an explicit record of every rejection.

    An id may be a clause id (``C-01``) or an evidence id (``ev-form-incident-date``),
    which is the shape ``RESULTS_EXPECTATIONS.md`` shows.
    """
    stored_clauses = _stored_clause_ids(store)
    stored_evidence = _evidence_ids(store)
    report = CitationReport()

    for clause_id in dict.fromkeys(cited):
        if clause_id in clauses:
            if clause_id not in stored_clauses:
                report.checks.append(
                    CitationCheck(
                        clause_id=clause_id,
                        accepted=False,
                        reason=NOT_IN_STORE,
                        detail="aucune preuve de clause avec cet identifiant dans le dossier",
                        clause=clauses[clause_id],
                    )
                )
                continue

            report.checks.append(
                CitationCheck(
                    clause_id=clause_id,
                    accepted=True,
                    reason=OK,
                    detail="la clause existe et possède une preuve dans le dossier",
                    clause=clauses[clause_id],
                )
            )
            continue

        if clause_id in stored_evidence:
            report.checks.append(
                CitationCheck(
                    clause_id=clause_id,
                    accepted=True,
                    reason=OK,
                    detail="l'identifiant de preuve existe dans le dossier",
                )
            )
            continue

        report.checks.append(
            CitationCheck(
                clause_id=clause_id,
                accepted=False,
                reason=UNKNOWN_CLAUSE,
                detail="l'identifiant n'est ni une clause de la police ni une preuve du dossier",
            )
        )

    return report

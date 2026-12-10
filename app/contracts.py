"""Contract clause registry and deterministic retrieval.

The policy text is the only source of clauses. We parse the markdown once, then
rank clauses against a query built from claim facts. Ranking is plain TF-IDF
over the clause text, so the reason for every match can be printed and defended:

- no model, no embedding, no network call;
- the same claim always produces the same ranking;
- every candidate carries the terms that matched, which becomes its audit trail.

Nothing here decides coverage. Retrieval proposes clauses; the decision layer
chooses which ones it actually relies on, and ``app.citations`` checks them.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

_HEADING_RE = re.compile(r"^##\s+Clause\s+(?P<id>C-\d+)\s*[-:]\s*(?P<title>.+?)\s*$", re.M)
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Words that carry no retrieval signal in a policy text.
_STOPWORDS = frozenset(
    {
        "when",
        "with",
        "from",
        "that",
        "this",
        "must",
        "does",
        "not",
        "the",
        "and",
        "for",
        "are",
        "its",
        "into",
        "only",
        "also",
        "such",
        "than",
        "then",
        "they",
        "their",
        "which",
        "would",
        "should",
        "between",
        "cannot",
        "by",
        "is",
        "in",
        "of",
        "to",
        "a",
        "an",
        "it",
        "as",
        "or",
        "on",
        "be",
        "no",
    }
)

# Query building block: one observed fact, its search terms and the plain reason.
@dataclass(frozen=True)
class Topic:
    name: str
    terms: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Clause:
    clause_id: str
    title: str
    text: str
    tokens: frozenset[str]


@dataclass(frozen=True)
class Retrieval:
    clause: Clause
    score: float
    matched_terms: tuple[str, ...]
    reasons: tuple[str, ...]

    @property
    def clause_id(self) -> str:
        return self.clause.clause_id


class ClauseRegistryError(Exception):
    """Raised when the policy file cannot be turned into a clause registry."""


def fold(value: str) -> str:
    """Lowercase and strip accents so French text matches ASCII terms."""
    decomposed = unicodedata.normalize("NFKD", value)
    without_accents = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return without_accents.lower()


def tokenise(value: str) -> list[str]:
    """Split folded text into comparable tokens."""
    return [token for token in _TOKEN_RE.findall(fold(value)) if len(token) >= 4]


def load_clauses(path: Path) -> dict[str, Clause]:
    """Parse ``## Clause C-01 - Title`` sections into a registry."""
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ClauseRegistryError(f"cannot read policy file {path}: {exc}") from exc

    headings = list(_HEADING_RE.finditer(raw))
    if not headings:
        raise ClauseRegistryError(
            f"no clauses found in {path.name}; expected '## Clause C-01 - Title'"
        )

    clauses: dict[str, Clause] = {}
    for index, heading in enumerate(headings):
        start = heading.end()
        end = headings[index + 1].start() if index + 1 < len(headings) else len(raw)
        body = raw[start:end].strip()
        clause_id = heading.group("id")
        title = heading.group("title")
        clauses[clause_id] = Clause(
            clause_id=clause_id,
            title=title,
            text=body,
            tokens=frozenset(
                token for token in tokenise(f"{title} {body}") if token not in _STOPWORDS
            ),
        )

    return clauses


def _idf(clauses: dict[str, Clause]) -> dict[str, float]:
    """Inverse document frequency over the small clause set."""
    total = len(clauses)
    seen: dict[str, int] = {}
    for clause in clauses.values():
        for token in clause.tokens:
            seen[token] = seen.get(token, 0) + 1
    return {token: math.log((total + 1) / (count + 0.5)) for token, count in seen.items()}


def _query_terms(topics: tuple[Topic, ...]) -> list[str]:
    terms: list[str] = []
    for topic in topics:
        for term in topic.terms:
            terms.extend(tokenise(term))
    # Preserve order, drop duplicates.
    return list(dict.fromkeys(terms))


def retrieve(
    clauses: dict[str, Clause],
    topics: tuple[Topic, ...],
    *,
    limit: int = 4,
) -> list[Retrieval]:
    """Rank clauses for a set of observed facts.

    One clause is kept per topic: the best match for that specific fact. That
    makes the candidate set explainable ("this fact produced this clause") and
    stops a long clause from outscoring the short, decisive one merely because it
    contains more words. Candidates are then ordered by score.
    """
    if not clauses or not topics:
        return []

    idf = _idf(clauses)
    best_per_topic: dict[str, tuple[float, Clause, tuple[str, ...], Topic]] = {}

    for topic in topics:
        terms = list(dict.fromkeys(tokenise(" ".join(topic.terms))))
        if not terms:
            continue

        scored: list[tuple[float, Clause, tuple[str, ...]]] = []
        for clause in clauses.values():
            hits = tuple(term for term in terms if term in clause.tokens)
            if not hits:
                continue
            scored.append((sum(idf.get(term, 0.0) for term in hits), clause, hits))

        if not scored:
            continue

        score, clause, hits = max(scored, key=lambda item: (item[0], item[1].clause_id))
        current = best_per_topic.get(clause.clause_id)
        if current is None or score > current[0]:
            best_per_topic[clause.clause_id] = (score, clause, hits, topic)

    if not best_per_topic:
        return []

    top_score = max(item[0] for item in best_per_topic.values())
    ordered = sorted(best_per_topic.values(), key=lambda item: (-item[0], item[1].clause_id))

    results: list[Retrieval] = []
    for score, clause, hits, topic in ordered[:limit]:
        results.append(
            Retrieval(
                clause=clause,
                score=round(score / top_score, 4) if top_score else 0.0,
                matched_terms=hits,
                reasons=(topic.reason,),
            )
        )
    return results


def build_topics(
    *,
    incident_type: str | None,
    description: str,
    coverage: list[str],
    has_image: bool,
    has_document: bool,
    inconsistent: bool,
    has_evidence_gap: bool = False,
    declared_amount_eur: float | None,
) -> tuple[Topic, ...]:
    """Turn observed claim facts into retrieval topics.

    Each topic is one plain sentence about the dossier, so a judge can see why a
    clause entered the candidate set.
    """
    topics: list[Topic] = []
    incident = fold(incident_type or "")
    text = fold(description or "")

    mechanical = "mechanical" in incident or "panne" in text or "mecanique" in text
    collision = (
        "collision" in incident
        or "choc" in text
        or "impact" in text
        or "heurte" in text
        or "heurtee" in text
        or "accident" in text
        or "struck" in text
        or "crashed" in text
        or "rear-ended" in text
    )

    if mechanical and not collision:
        topics.append(
            Topic(
                name="mechanical_failure",
                terms=("mechanical failure", "excluded", "coverage", "engine"),
                reason="the declared incident is a mechanical failure, not a collision",
            )
        )
    elif collision:
        topics.append(
            Topic(
                name="collision_damage",
                terms=("collision", "damage", "covered", "declared event"),
                reason="the declared incident is a collision",
            )
        )

    if "collision_damage" not in [item.lower() for item in coverage]:
        topics.append(
            Topic(
                name="coverage_mismatch",
                terms=("coverage", "excluded", "third party liability"),
                reason=(
                    "the policy coverage list does not include collision damage"
                ),
            )
        )

    if not has_document or not has_image or has_evidence_gap:
        missing = []
        if not has_document:
            missing.append("no repair document")
        if not has_image:
            missing.append("no damage photo")
        if has_evidence_gap and not missing:
            missing.append("an attachment could not be read")
        topics.append(
            Topic(
                name="missing_evidence",
                terms=("missing evidence", "reasonable evidence", "repair estimate", "description"),
                reason="the dossier has an evidence gap: " + ", ".join(missing),
            )
        )

    if inconsistent:
        topics.append(
            Topic(
                name="contradiction",
                terms=("contradiction", "declared date", "repair estimate", "fraud review"),
                reason="the dossier contains a material contradiction",
            )
        )

    if declared_amount_eur and "collision_damage" in [
        item.lower() for item in coverage
    ]:
        topics.append(
            Topic(
                name="deductible",
                terms=("deductible", "eligible repair amount", "covered claim"),
                reason="a potentially covered claim carries a policy deductible",
            )
        )

    return tuple(topics)

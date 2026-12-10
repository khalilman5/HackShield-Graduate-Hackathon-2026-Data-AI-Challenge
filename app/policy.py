"""Policy vocabulary: turn human coverage labels into policy tokens.

Policies are written by people ("Dommages collision", "bris de glace"), while the
decision layer compares against tokens such as ``collision_damage``. The mapping
lives here, once, instead of leaking French wording into every rule. Unknown
labels are kept visible rather than silently dropped.
"""

from __future__ import annotations

import unicodedata

COLLISION_DAMAGE = "collision_damage"
GLASS_BREAKAGE = "glass_breakage"
THEFT = "theft"
FIRE = "fire"
THIRD_PARTY_LIABILITY = "third_party_liability"

_MAPPING = {
    "collision_damage": COLLISION_DAMAGE,
    "collision": COLLISION_DAMAGE,
    "dommages collision": COLLISION_DAMAGE,
    "dommage collision": COLLISION_DAMAGE,
    "tous risques": COLLISION_DAMAGE,
    "tous risques auto": COLLISION_DAMAGE,
    "tous risque": COLLISION_DAMAGE,
    "vol": THEFT,
    "vol et incendie": THEFT,
    "incendie": FIRE,
    "bris de glace": GLASS_BREAKAGE,
    "bris de glaces": GLASS_BREAKAGE,
    "bris de glace et vol": GLASS_BREAKAGE,
    "tiers": THIRD_PARTY_LIABILITY,
    "responsabilite civile": THIRD_PARTY_LIABILITY,
}


def _key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    folded = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).lower()
    return " ".join(folded.strip().split())


def normalize(labels: list[str] | str | None) -> list[str]:
    """Return stable tokens for a policy's coverage labels, in order."""
    if labels is None:
        return []
    items = [labels] if isinstance(labels, str) else list(labels)
    tokens: list[str] = []
    for label in items:
        key = _key(label)
        if not key:
            continue
        tokens.append(_MAPPING.get(key, key.replace(" ", "_")))
    return list(dict.fromkeys(tokens))


def has_collision(coverage: list[str] | str | None) -> bool:
    return COLLISION_DAMAGE in normalize(coverage)

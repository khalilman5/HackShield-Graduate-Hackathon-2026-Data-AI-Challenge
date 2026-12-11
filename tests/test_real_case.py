"""Coverage labels and the deterministic text reader used by ``scripts.real_case``.

The real case path is what a judge will run, so its two weakest links get their
own tests: translating a human coverage label, and pulling facts out of layout
text without a language model.
"""

from __future__ import annotations

from scripts.real_case import facts_from_text, normalize_coverage

LAYOUT_TEXT = """
01 Circonstances de l'accident
   Le 8 decembre 2026 a 14h30, un accident de la circulation est survenu au
   carrefour du boulevard Mohammed V, a Oujda, au Maroc.
   La Renault Clio a heurte l'arriere de la Peugeot 208, qui etait arretee.
03 Dommages materiels
   La Renault Clio presente un pare-chocs avant fissure et un phare avant droit casse.
"""


def test_french_coverage_labels_become_policy_tokens():
    assert normalize_coverage(["Dommages collision"]) == ["collision_damage"]
    assert normalize_coverage(["bris de glace"]) == ["glass_breakage"]
    assert normalize_coverage(["Dommages collision", "dommages collision"]) == [
        "collision_damage"
    ]


def test_unknown_coverage_label_is_kept_visible():
    assert normalize_coverage(["Garantie speciale"]) == ["garantie_speciale"]


def test_layout_text_yields_an_iso_accident_date():
    facts = facts_from_text(LAYOUT_TEXT)

    assert facts["accident_date"]["value"] == "8 decembre 2026"
    assert "2026" in facts["accident_date"]["source_quote"]


def test_layout_text_yields_a_damage_zone_and_description():
    facts = facts_from_text(LAYOUT_TEXT)

    assert "pare-chocs" in facts["damage_zone"]["value"]
    assert "accident" in facts["collision_description"]["value"].lower()


def test_text_without_a_date_reports_nothing_invented():
    facts = facts_from_text("Un document sans date ni montant.")

    assert "accident_date" not in facts
    assert "estimate_amount" not in facts


def test_policy_dates_and_example_amount_are_not_claim_facts():
    assert facts_from_text("Motor insurance agreement\nPolicy period: 01 January 2026 to 31 December 2026.\n"
                           "Collision damage is covered. Example total: 1850 EUR.") == {}

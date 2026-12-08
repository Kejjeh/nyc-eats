"""Every themed search needs an evidence rule, or build raises on the first place it finds."""
from nyceats.build import THEME_WORDS, theme_evidence
from nyceats.plan import THEMES


def test_every_theme_has_an_evidence_rule():
    assert {slug for slug, _, _ in THEMES} <= set(THEME_WORDS)


def test_bagel_theme_needs_bagel_in_name_or_summary():
    assert theme_evidence("bagels", {"name": "Absolute Bagels"})
    assert theme_evidence("bagels", {"name": "Joe's Diner"}) is None

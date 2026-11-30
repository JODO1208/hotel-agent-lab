"""Knowledge documents and database must tell the same story.

Facts like fees and opening hours exist twice: structured in SQLite (for tools)
and as prose in the RAG documents. If someone changes one side only, the agent
would give contradictory answers depending on which source it used. This test
catches that drift.
"""

from pathlib import Path

import pytest

from app.config import REPO_ROOT
from app.db.seed import FACILITIES, LOCAL_PLACES, POLICIES

KB = REPO_ROOT / "data" / "knowledge_base"
P = {key: value for key, value, _ in POLICIES}
HOURS = {code: hours for code, _, _, _, hours, _, _ in FACILITIES}


def doc(name: str) -> str:
    return (KB / name).read_text(encoding="utf-8")


def span(hhmm_range: str) -> str:
    start, end = hhmm_range.split("-")
    return f"{start} bis {end}"


CASES = [
    ("check-in-check-out.md", f"**{P['check_in_from']} Uhr**"),
    ("check-in-check-out.md", f"**{P['early_check_in_earliest']} Uhr**"),
    ("check-in-check-out.md", f"**{P['early_check_in_fee']} EUR**"),
    ("check-in-check-out.md", f"**{P['check_out_until']} Uhr**"),
    ("check-in-check-out.md", f"**{P['late_check_out_latest']} Uhr**"),
    ("check-in-check-out.md", f"**{P['late_check_out_fee_per_hour']} EUR pro angefangener Stunde**"),
    ("check-in-check-out.md", f"**{P['late_check_out_free_gold_until']} Uhr**"),
    ("faq.md", f"{P['late_check_out_free_gold_until']} Uhr"),
    ("fruehstueck-restaurant.md", f"**{P['breakfast_price']} EUR pro Person**"),
    ("fruehstueck-restaurant.md", span(HOURS["RESTAURANT"]["breakfast_mon_fri"])),
    ("fruehstueck-restaurant.md", span(HOURS["RESTAURANT"]["breakfast_sat_sun"])),
    ("fruehstueck-restaurant.md", span(HOURS["RESTAURANT"]["lunch"])),
    ("fruehstueck-restaurant.md", span(HOURS["RESTAURANT"]["dinner"])),
    ("fruehstueck-restaurant.md", span(HOURS["BAR"]["daily"])),
    ("fruehstueck-restaurant.md", span(HOURS["ROOM_SERVICE"]["daily"])),
    ("spa-wellness.md", span(HOURS["SPA"]["daily"])),
    ("spa-wellness.md", span(HOURS["SPA"]["sauna"])),
    ("parken-anreise.md", f"**{P['parking_price_per_day']} EUR pro Tag**"),
    ("haustiere.md", f"**{P['pet_fee_per_night']} EUR pro Nacht"),
    ("hausordnung.md", f"**{P['free_cancellation_hours']} Stunden**"),
    ("hausordnung.md", f"**{P['city_tax_percent']} %**"),
    ("wlan-technik.md", "Lumen-Guest"),
]


@pytest.mark.parametrize(("document", "expected"), CASES)
def test_document_matches_database(document, expected):
    assert expected in doc(document), f"{document} should contain {expected!r} (value from the database)"


@pytest.mark.parametrize("place", [p for p in LOCAL_PLACES if p[1] == "restaurant"], ids=lambda p: p[0])
def test_local_restaurants_match_database(place):
    name, _, _, _, distance, *_ = place
    assert f"**{name}**" in doc("umgebung-empfehlungen.md")
    assert f"{distance:.1f} km".replace(".", ",") in doc("umgebung-empfehlungen.md")


def test_every_document_has_a_title_and_sections():
    for path in Path(KB).glob("*.md"):
        text = path.read_text(encoding="utf-8")
        assert text.startswith("# "), path.name
        assert "\n## " in text, path.name

"""Openings and closings (ADR 0007): a diff of the guide's own refreshes, no extra Google calls.

The bugs these prevent: calling a place "closed this month" when it was already closed when first
seen; logging the same closing again on every rebuild; dropping last month's closings when this
month's build rewrites the feed; listing a place Google calls closed that the guide would never have
shown anyway (rated 3.9, a bar); and calling every place a new search found an "opening".
"""
from datetime import date

import pytest

from nyceats import build as B
from nyceats import changes as C
from nyceats import paths
from nyceats.jsonio import read_json, write_json

from test_build import inputs  # noqa: F401  (fixture)


def g(pid, name, status="OPERATIONAL", fetched="2026-11-10T00:00:00Z", rating=4.6, reviews=300, **kw):
    return {"place_id": pid, "name": name, "address": f"{len(name)} A St, Bronx, NY 10458, USA",
            "rating": rating, "reviews": reviews, "primary_type": "italian_restaurant", "types": ["restaurant"],
            "business_status": status, "found_by": ["nearby"], "fetched_at": fetched,
            "first_seen": "2026-11-01T00:00:00Z", **kw}


def feed():
    return read_json(paths.CHANGES_FEED)


def refresh(places, **changed):
    """Next month's refresh: every record re-fetched in December, some with a new status."""
    for pid, status in changed.items():
        places[pid] = dict(places[pid], business_status=status)
    for p in places.values():
        p["fetched_at"] = "2026-12-02T00:00:00Z"
    write_json(paths.PLACES, places)


@pytest.fixture
def city(inputs):  # noqa: F811
    places = {"OPEN": g("OPEN", "Still Open"), "SHUT": g("SHUT", "Shutters"),
              "AWAY": g("AWAY", "Away Already", status="CLOSED_TEMPORARILY"),
              "LOW": g("LOW", "Low Rated Closed", status="CLOSED_PERMANENTLY", rating=3.9),
              "BAR": g("BAR", "Closed Bar", status="CLOSED_PERMANENTLY", primary_type="bar", types=["bar"])}
    write_json(paths.PLACES, places)
    return places


def test_first_refresh_logs_what_is_already_closed_without_a_date_and_joins_nothing(city):
    meta = B.build()["changes"]
    f = feed()
    assert meta["refresh"] == "2026-11" and meta["compared_with"] is None
    # Only guide-worthy places: the 3.9 and the bar would never have been shown, open or not.
    assert [(c["id"], c["status"], c["was_open"]) for c in f["closings"]] == [("AWAY", "CLOSED_TEMPORARILY", None)]
    assert f["joined"] == [] and f["reopenings"] == []
    assert read_json(paths.CHANGES / "2026-11.json")["AWAY"] == ["T", "2026-11-10", 0]


def test_next_refresh_logs_closings_and_reopenings_once_and_keeps_the_old_log(city):
    B.build()
    refresh(city, SHUT="CLOSED_PERMANENTLY", AWAY="OPERATIONAL")
    city["NEW"] = g("NEW", "Brand New Find", fetched="2026-12-02T00:00:00Z")
    write_json(paths.PLACES, city)
    meta = B.build()["changes"]
    assert meta["refresh"] == "2026-12" and meta["compared_with"] == "2026-11"
    assert meta["this_refresh"] == {"closings": 1, "reopenings": 1, "joined": 1}
    f = feed()
    shut = next(c for c in f["closings"] if c["id"] == "SHUT")
    assert (shut["status"], shut["was_open"], shut["noticed"], shut["month"]) == \
        ("CLOSED_PERMANENTLY", "2026-11-10", "2026-12-02", "2026-12")
    # November's entry for AWAY is still in the log, and AWAY's reopening is logged too.
    assert {c["id"] for c in f["closings"]} == {"SHUT", "AWAY"}
    assert [(r["id"], r["closed_status"], r["was_closed"]) for r in f["reopenings"]] == \
        [("AWAY", "CLOSED_TEMPORARILY", "2026-11-10")]
    assert [(j["id"], j["first_seen"]) for j in f["joined"]] == [("NEW", "2026-11-01")]
    # A rebuild of the same refresh recomputes this month instead of adding to it.
    B.build()
    assert feed()["closings"] == f["closings"] and feed()["reopenings"] == f["reopenings"]


def test_a_place_closed_last_refresh_too_is_not_news(city):
    B.build()
    refresh(city)
    assert B.build()["changes"]["this_refresh"]["closings"] == 0
    assert len(feed()["closings"]) == 1  # November's, kept


def test_temporarily_then_permanently_closed_is_logged(city):
    B.build()
    refresh(city, AWAY="CLOSED_PERMANENTLY")
    B.build()
    statuses = sorted((c["status"], c["month"]) for c in feed()["closings"])
    assert statuses == [("CLOSED_PERMANENTLY", "2026-12"), ("CLOSED_TEMPORARILY", "2026-11")]


def test_openings_are_dated_by_the_citys_pre_permit_inspection(inputs):  # noqa: F811
    spine = read_json(paths.SPINE)
    spine[0]["opened"] = "2026-09-15"   # Le Bernardin under a new permit, for the test
    write_json(paths.SPINE, spine)
    B.build()
    rows = {r["id"]: r for r in read_json(paths.SITE_DATA)["restaurants"]}
    assert rows["LB"]["opened"] == "2026-09-15" and rows["G1"]["opened"] is None
    assert [(o["id"], o["opened"]) for o in feed()["openings"]] == [("LB", "2026-09-15")]


def test_openings_older_than_a_year_drop_off():
    rows = [{"id": "A", "name": "A", "opened": "2025-12-07"}, {"id": "B", "name": "B", "opened": "2025-12-09"},
            {"id": "C", "name": "C", "opened": None}]
    assert [o["id"] for o in C.openings(rows, date(2026, 12, 8))] == ["B"]


def test_log_drops_events_older_than_keep_days():
    old = [{"name": "x", "noticed": "2025-11-01", "month": "2025-11"},
           {"name": "y", "noticed": "2026-06-01", "month": "2026-06"}]
    assert [e["name"] for e in C._log(old, [], "2026-12", date(2026, 12, 8))] == ["y"]


def test_spine_keeps_the_earliest_pre_permit_inspection():
    from nyceats import spine
    rows = [{"camis": "1", "opened": "2026-05-01T00:00:00.000"}, {"camis": "1", "opened": "2026-03-01T00:00:00.000"},
            {"camis": "2", "opened": None}, {"opened": "2026-01-01"}]
    assert spine.opening_dates(rows) == {"1": "2026-03-01"}

"""docs/family.js: badges from the owner's other sites, and #place= links (nyc-deals ADR 0003).

Copied identically into nyc-deals, nyc-eats, nyc-restaurants and omakase. These
tests pin what every copy must do: read only a well-formed place_id from the
hash, never show this site's own badge, never link off the family's origin, and
treat a missing index as "no badges", not an error. Skipped without node.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")
FAMILY = Path(__file__).resolve().parents[1] / "docs" / "family.js"

LINKS = {
    "sites": {
        "eats": {"name": "NYC Eats", "url": "https://kejjeh.github.io/nyc-eats/#place={place_id}"},
        "roster": {"name": "NYC award roster", "url": "https://kejjeh.github.io/nyc-restaurants/#place={place_id}"},
        "evil": {"name": "Elsewhere", "url": "https://example.com/#place={place_id}"},
    },
    "places": {"ChIJ0Zb6HANZwokRnGIntPyqjLQ": {"eats": "NYC Eats score 4.50", "roster": "One Michelin star", "evil": "x"}},
}


def run(expr: str):
    script = (f"const F = require({json.dumps(str(FAMILY))}); const LINKS = {json.dumps(LINKS)};\n"
              f"Promise.resolve({expr}).then((v) => process.stdout.write(JSON.stringify(v === undefined ? null : v)));")
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.parametrize("hash_,expected", [
    ("#place=ChIJ0Zb6HANZwokRnGIntPyqjLQ", "ChIJ0Zb6HANZwokRnGIntPyqjLQ"),
    ("#q=sushi&place=ChIJ0Zb6HANZwokRnGIntPyqjLQ", "ChIJ0Zb6HANZwokRnGIntPyqjLQ"),
    ("#place=%3Cscript%3E", None),
    ("#place=short", None),
    ("#q=sushi", None),
    ("", None),
])
def test_only_a_well_formed_place_id_is_read_from_the_hash(hash_, expected):
    assert run(f"F.placeFromHash({json.dumps(hash_)})") == expected


def test_badges_leave_out_this_site_and_anything_off_the_family_origin():
    got = run('F.badgesFor(LINKS, "ChIJ0Zb6HANZwokRnGIntPyqjLQ", ["eats"])')
    assert got == [{"key": "roster", "site": "NYC award roster", "label": "One Michelin star",
                    "url": "https://kejjeh.github.io/nyc-restaurants/#place=ChIJ0Zb6HANZwokRnGIntPyqjLQ"}]


def test_an_unknown_place_or_a_missing_index_has_no_badges():
    assert run('F.badgesFor(LINKS, "ChIJunknownunknown", [])') == []
    assert run('F.badgesFor(null, "ChIJ0Zb6HANZwokRnGIntPyqjLQ", [])') == []


def test_a_missing_or_broken_index_loads_as_null_never_an_error():
    assert run("F.loadLinks(async () => ({ ok: false }))") is None
    assert run("F.loadLinks(async () => { throw new Error('offline'); })") is None
    assert run("F.loadLinks(async () => ({ ok: true, json: async () => ({ nope: 1 }) }))") is None


GRADES = {
    "site": {"name": "NYC health grades", "url": "https://kejjeh.github.io/nyc-health-grades/#place={place_id}"},
    "places": {
        "ChIJ0Zb6HANZwokRnGIntPyqjLQ": {"label": "Health grade A", "grade": "A"},
        "ChIJonlygradedonlygraded": {"label": "Health grade B"},
        "ChIJnolabelnolabelnolabel": {"grade": "C"},
    },
}


def fetch_from(routes: dict) -> str:
    """A fetch stand-in serving `routes` {url: body}; a url not listed is a 404, a body of None throws."""
    return (f"(async (url) => {{ const R = {json.dumps(routes)}; if (!(url in R)) return {{ ok: false }};"
            f" if (R[url] === null) throw new Error('offline'); return {{ ok: true, json: async () => R[url] }}; }})")


def test_the_health_grades_index_joins_as_one_more_site():
    """Every site shows a grade badge with no change to its own code: loadLinks merges EXTRA indexes in."""
    got = run(f"F.loadLinks({fetch_from({'/nyc-deals/links.json': LINKS, '/nyc-health-grades/grades.json': GRADES})})"
              ".then((L) => [F.badgesFor(L, 'ChIJ0Zb6HANZwokRnGIntPyqjLQ', ['eats']),"
              " F.badgesFor(L, 'ChIJonlygradedonlygraded', []), F.badgesFor(L, 'ChIJnolabelnolabelnolabel', [])])")
    both, only_grade, unlabelled = got
    assert [b["key"] for b in both] == ["roster", "grade"]
    assert both[1] == {"key": "grade", "site": "NYC health grades", "label": "Health grade A",
                       "url": "https://kejjeh.github.io/nyc-health-grades/#place=ChIJ0Zb6HANZwokRnGIntPyqjLQ"}
    assert [b["label"] for b in only_grade] == ["Health grade B"]
    assert unlabelled == []


def test_one_index_failing_never_takes_the_other_down():
    links_only = run(f"F.loadLinks({fetch_from({'/nyc-deals/links.json': LINKS, '/nyc-health-grades/grades.json': None})})")
    assert links_only == LINKS
    grades_only = run(f"F.loadLinks({fetch_from({'/nyc-health-grades/grades.json': GRADES})})"
                      ".then((L) => F.badgesFor(L, 'ChIJ0Zb6HANZwokRnGIntPyqjLQ', []))")
    assert [b["label"] for b in grades_only] == ["Health grade A"]


def test_a_malformed_or_off_origin_extra_index_adds_no_badge():
    bad = [{"places": GRADES["places"]}, {"site": GRADES["site"], "places": None},
           {"site": {"name": "x", "url": "https://example.com/#place={place_id}"}, "places": GRADES["places"]}]
    for extra in bad:
        got = run(f"F.loadLinks({fetch_from({'/nyc-deals/links.json': LINKS, '/nyc-health-grades/grades.json': extra})})"
                  ".then((L) => F.badgesFor(L, 'ChIJ0Zb6HANZwokRnGIntPyqjLQ', ['eats']).map((b) => b.key))")
        assert got == ["roster"]


HOODS = {
    "site": {"name": "NYC Food by neighborhood", "url": "https://kejjeh.github.io/nyc-food/#place={place_id}"},
    "places": {"ChIJ0Zb6HANZwokRnGIntPyqjLQ": {"label": "More in West Village", "hood": "west-village"}},
}


def test_the_neighborhood_hub_index_adds_a_more_in_badge_after_the_grade():
    """The hub (nyc-food) publishes places.json in the EXTRA shape: every site links a place to its neighborhood page."""
    got = run(f"F.loadLinks({fetch_from({'/nyc-deals/links.json': LINKS, '/nyc-health-grades/grades.json': GRADES, '/nyc-food/places.json': HOODS})})"
              ".then((L) => F.badgesFor(L, 'ChIJ0Zb6HANZwokRnGIntPyqjLQ', ['eats']))")
    assert [b["key"] for b in got] == ["roster", "grade", "hood"]
    assert got[2] == {"key": "hood", "site": "NYC Food by neighborhood", "label": "More in West Village",
                      "url": "https://kejjeh.github.io/nyc-food/#place=ChIJ0Zb6HANZwokRnGIntPyqjLQ"}


def test_the_packed_index_gives_the_same_badges_in_one_download():
    """nyc-food's daily build joins the three indexes into family.json, a fifth of their size (its ADR 0003).

    A place is filed there under 8 characters of its place_id, so a near miss must find nothing."""
    packed = {"sites": {**LINKS["sites"], "grade": GRADES["site"], "hood": GRADES["site"]},
              "ids": "Hs5gQ2_aIntPyqjL",
              "labels": {"roster": {"values": ["One Michelin star"], "at": [0, 1]},
                         "grade": {"values": ["Health grade B", "Health grade A"], "at": [1, 2]}}}
    got = run("(async () => { const asked = []; const get = " + fetch_from({"/nyc-food/family.json": packed}) + ";"
              " const L = await F.loadLinks((u) => { asked.push(u); return get(u); });"
              " const labels = (id) => F.badgesFor(L, id, []).map((b) => b.label);"
              " return [asked, labels('ChIJ0Zb6HANZwokRnGIntPyqjLQ'), labels('ChIJ0Zb6HANZwokRnGIntPyqjMQ'), labels('IntPyqjL')]; })()")
    assert got == [["/nyc-food/family.json"], ["One Michelin star", "Health grade A"], [], []]


def test_a_malformed_packed_index_falls_back_to_the_three_it_joins():
    good = {"sites": LINKS["sites"], "ids": "IntPyqjL", "labels": {"roster": {"values": ["Wrong"], "at": [1]}}}
    for bad in [{**good, "ids": "IntPyqj"}, {**good, "labels": {"roster": {"values": ["Wrong"], "at": [1, 1]}}},
                {**good, "labels": None}, {"nope": 1}]:
        got = run(f"F.loadLinks({fetch_from({'/nyc-food/family.json': bad, '/nyc-deals/links.json': LINKS})})"
                  ".then((L) => F.badgesFor(L, 'ChIJ0Zb6HANZwokRnGIntPyqjLQ', ['eats']).map((b) => b.label))")
        assert got == ["One Michelin star"]

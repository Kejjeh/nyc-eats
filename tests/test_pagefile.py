"""The page's packed download (nyceats/pagefile.py) and its reader (docs/core.js unpack).

The page once fetched all of restaurants.json, 1.9 MB compressed. The packed file has to give the
page exactly the same restaurants, so the published data is unpacked in full here under node.
"""
import json
import shutil
import subprocess

import pytest

from nyceats import pagefile as P
from nyceats import paths
from nyceats.jsonio import read_json

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def rounded(row: dict) -> dict:
    return row | {k: None if row[k] is None else round(row[k], P.COORD_PLACES) for k in ("lat", "lng")}


def unpack(path) -> dict:
    core = (paths.ROOT / "docs" / "core.js").read_text(encoding="utf-8")
    script = (core + f"\nconst file = JSON.parse(require('fs').readFileSync({json.dumps(str(path))}, 'utf8'));"
              "process.stdout.write(JSON.stringify(globalThis.EATS.unpack(file)));")
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@needs_node
def test_the_page_gets_every_field_of_every_published_restaurant():
    full, got = read_json(paths.SITE_DATA), unpack(paths.PAGE_DATA)
    assert got["meta"] == full["meta"], "page.json is not from this restaurants.json: run `python -m nyceats page`"
    assert len(got["restaurants"]) == len(full["restaurants"])
    for a, b in zip(got["restaurants"], full["restaurants"]):
        assert a == rounded(b)


def test_the_download_stays_under_1_mb():
    import gzip
    size = len(gzip.compress(paths.PAGE_DATA.read_bytes(), 6))     # what GitHub Pages sends, near enough
    assert size < 1_000_000, f"page.json is {size:,} bytes compressed"


PID = "ChIJV7PIN49jwokRJvNcc5Sfnj8"
CID = "https://maps.google.com/?cid=4584276930649191206"


def test_a_maps_link_is_dropped_only_when_the_place_id_carries_it():
    tails = []
    assert P.cid(PID) == "4584276930649191206"
    assert P.pack_link(CID + "&g_mp=a", PID, tails) == 0 and P.pack_link(CID, PID, tails) == 1
    assert tails == ["&g_mp=a", ""]
    assert P.pack_link(P.place_link(PID), PID, tails) == -1
    for other in ("https://maps.google.com/?cid=12", "https://goo.gl/maps/x", None):
        assert P.pack_link(other, PID, tails) == other          # another number: kept as it is


@pytest.mark.parametrize("hours,code", [
    ([[1, 11, 30, 1, 15, 30], [1, 17, 0, 1, 22, 0], [2, 17, 0, 2, 22, 0]], "1:690+240 12:1020+300"),
    ([[5, 18, 0, 6, 2, 0], [6, 18, 0, 0, 2, 0]], "56:1080+480"),          # past midnight, and past Saturday
    ([[0, 0, 0, None, None, None]], "0:0+"),                               # never closes
    ([[2, 0, 0, 1, 21, 0]], "2:0+9900"),                                   # six days in one stretch
    (None, None), ([], []),
])
def test_hours_pack_and_come_back(hours, code):
    assert P.pack_hours(hours) == code
    if hours:
        assert P.unpack_hours(code) == hours


def test_hours_the_short_form_cannot_say_are_kept_whole():
    backwards = [[2, 9, 0, 2, 17, 0], [1, 9, 0, 1, 17, 0]]                 # not in day order
    assert P.pack_hours(backwards) == backwards


def test_hours_in_words():
    text = P.hours_text([[1, 11, 30, 1, 15, 30], [1, 16, 30, 1, 22, 0], [2, 11, 0, 3, 2, 0]])
    assert text[0] == "Monday: 11:30\u202fAM\u2009–\u20093:30\u202fPM, 4:30\u2009–\u200910:00\u202fPM"
    assert text[1] == "Tuesday: 11:00\u202fAM\u2009–\u20092:00\u202fAM"    # AM both times, a day apart
    assert text[2] == "Wednesday: Closed"


def test_an_address_ending_another_way_is_kept():
    assert P.pack_address("1 A St, Bronx, NY 10458, USA", "10458") == "1 A St, Bronx*"
    assert P.pack_address("1 A St, Bronx, NY 10458", "10458") == "1 A St, Bronx, NY 10458"
    assert P.pack_address(None, None) is None


def test_a_row_without_a_field_stops_the_build():
    rows = [{"id": "a", "zip": "1"}, {"id": "b"}]
    with pytest.raises(ValueError, match="b has no 'zip'"):
        P.pack({"meta": {}, "restaurants": rows})

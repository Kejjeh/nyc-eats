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

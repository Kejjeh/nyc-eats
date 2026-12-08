"""The openings and closings page's pure logic (docs/changes.js), under the `node` on PATH.

An unknown date must read as unknown: a place already closed when first checked has no
"open as of" date, and the page must not print "open as of null".
"""
import json
import shutil
import subprocess

import pytest

from nyceats import paths

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(expr: str):
    js = (paths.ROOT / "docs" / "changes.js").read_text(encoding="utf-8")
    script = js + f"\nprocess.stdout.write(JSON.stringify((() => {{ const C = globalThis.CHANGES; return {expr}; }})()));"
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_dates():
    assert run("[C.niceDate('2026-11-09'), C.niceDate('2026-11'), C.niceDate(null)]") == \
        ["Nov 9, 2026", "November 2026", None]


def test_closed_when_first_checked_has_no_open_date():
    line = run("C.whenLine('closings', {status: 'CLOSED_TEMPORARILY', noticed: '2026-11-09', was_open: null})")
    assert line == "Closed for now: already closed when first checked, Nov 9, 2026"
    line = run("C.whenLine('closings', {status: 'CLOSED_PERMANENTLY', noticed: '2026-12-02', was_open: '2026-11-10'})")
    assert line == "Closed for good: noticed Dec 2, 2026, open as of Nov 10, 2026"


def test_closings_put_permanent_first_then_newest():
    got = run("""C.ordered('closings', [
        {name: 'b', status: 'CLOSED_TEMPORARILY', noticed: '2026-12-02'},
        {name: 'a', status: 'CLOSED_PERMANENTLY', noticed: '2026-11-09'},
        {name: 'c', status: 'CLOSED_TEMPORARILY', noticed: '2026-11-09'}]).map(e => e.name)""")
    assert got == ["a", "b", "c"]


def test_borough_filter():
    assert run("[{borough: 'Bronx'}, {borough: 'Queens'}].filter(C.inBorough('Bronx')).length") == 1
    assert run("[{borough: 'Bronx'}, {borough: 'Queens'}].filter(C.inBorough(null)).length") == 2

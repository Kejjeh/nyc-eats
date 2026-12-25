"""docs/google-map.js: the Google map in its iframe, copied unchanged from nyc-deals, and its test with it.

The bug this prevents (2026-12-25): a link to one restaurant left Google's map on the whole city
while the free map beside it zoomed in. Skipped without node.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs").is_dir())


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_google_map_goes_where_the_page_asks():
    run = subprocess.run(["node", "--test", "tests/js/google-map.test.mjs"], cwd=ROOT,
                         capture_output=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr

"""Check the pinned copies offline, even in a checkout without the original repos."""
import hashlib
import json

import pytest

from nyceats import paths

MANIFEST = json.loads((paths.ROOT / "shared-files.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("local", MANIFEST["files"])
def test_shared_file_matches_original(local):
    entry = MANIFEST["files"][local]
    repo = entry["repo"]
    commit = MANIFEST["commits"][repo]
    content = (paths.ROOT / local).read_bytes()
    if not entry.get("raw"):
        content = content.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    assert hashlib.sha256(content).hexdigest() == entry["sha256"], (
        f"{local} differs from {repo}@{commit} {entry['path']}"
    )

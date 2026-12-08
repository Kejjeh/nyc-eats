"""The owner could not see Google quota use without his PC.

Every repo's calls are counted in ~/.nyceats/quota_ledger.json on the owner's PC, so a
cloud session could not answer "how much is left this month?". google_ledger.py now
publishes the file to a branch of this repo after each reservation. These tests pin the
promises that make that safe: publishing never stops or delays a run, never publishes a
test's ledger, is throttled, and the reader reports the cap per SKU.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from nyceats import google_ledger as G
from nyceats.ledger import Ledger


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(G, "_state", {"last": None, "pending": None, "atexit": False, "warned": False})


def _ledger(tmp_path, counts):
    p = tmp_path / "quota_ledger.json"
    p.write_text(json.dumps({"months": {G.billing_month(): counts}}), encoding="utf-8")
    return p


class FakeGitHub:
    def __init__(self, branch=True, sha="abc"):
        self.branch, self.sha, self.calls, self.put = branch, sha, [], None

    def __call__(self, method, route, token=None, body=None):
        import urllib.error
        self.calls.append((method, route.split("?")[0]))
        if method == "GET" and "/git/ref/" in route:
            if not self.branch:
                raise urllib.error.HTTPError(route, 404, "nf", {}, None)
            return {}
        if method == "GET" and "/contents/" in route:
            if self.sha is None:
                raise urllib.error.HTTPError(route, 404, "nf", {}, None)
            return {"sha": self.sha}
        if method == "PUT":
            self.put = body
            return {}
        if method == "POST":
            if route.endswith("/git/refs"):
                self.branch = True
            return {"sha": "new"}
        raise AssertionError((method, route))


def test_without_a_token_nothing_is_published(monkeypatch, tmp_path):
    fake = FakeGitHub()
    monkeypatch.setattr(G, "_api", fake)
    monkeypatch.delenv(G.TOKEN_ENV, raising=False)
    monkeypatch.setattr(G, "_is_shared_ledger", lambda p: True)
    G.publish_soon(_ledger(tmp_path, {"text_search_pro": 3}))
    assert fake.calls == []


def test_a_tests_ledger_is_never_published(monkeypatch, tmp_path):
    monkeypatch.setenv(G.TOKEN_ENV, "t")
    fake = FakeGitHub()
    monkeypatch.setattr(G, "_api", fake)
    G.publish_soon(_ledger(tmp_path, {"text_search_pro": 3}))  # pytest is running: refused
    assert fake.calls == []
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    assert G._is_shared_ledger(tmp_path / "quota_ledger.json") is False  # not the home file


def test_publish_puts_the_whole_ledger_with_its_sha(monkeypatch, tmp_path):
    monkeypatch.setenv(G.TOKEN_ENV, "t")
    fake = FakeGitHub()
    monkeypatch.setattr(G, "_api", fake)
    assert G.publish(_ledger(tmp_path, {"legacy_text_search": 7})) is True
    assert fake.put["sha"] == "abc" and fake.put["branch"] == G.PUBLISH_BRANCH
    import base64
    doc = json.loads(base64.b64decode(fake.put["content"]))
    assert doc["months"][G.billing_month()] == {"legacy_text_search": 7}
    assert "published_at" in doc


def test_a_missing_branch_is_created_without_mains_history(monkeypatch, tmp_path):
    monkeypatch.setenv(G.TOKEN_ENV, "t")
    fake = FakeGitHub(branch=False, sha=None)
    monkeypatch.setattr(G, "_api", fake)
    assert G.publish(_ledger(tmp_path, {})) is True
    assert ("POST", f"/repos/{G.PUBLISH_REPO}/git/refs") in fake.calls
    assert "sha" not in fake.put


def test_a_failed_publish_warns_once_and_never_raises(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv(G.TOKEN_ENV, "t")

    def down(*a, **k):
        raise OSError("network is down")
    monkeypatch.setattr(G, "_api", down)
    p = _ledger(tmp_path, {})
    assert G.publish(p) is False
    assert G.publish(p) is False
    assert capsys.readouterr().err.count("could not publish") == 1


def test_publishing_is_throttled_and_flushed_at_exit(monkeypatch, tmp_path):
    monkeypatch.setenv(G.TOKEN_ENV, "t")
    monkeypatch.setattr(G, "_is_shared_ledger", lambda p: True)
    published = []
    monkeypatch.setattr(G, "publish", lambda p=None: published.append(p) or True)
    registered = []
    monkeypatch.setattr(G.atexit, "register", registered.append)
    p = _ledger(tmp_path, {})
    G.publish_soon(p)
    G._state["last"] = G.time.monotonic()  # what the real publish records
    G.publish_soon(p)
    G.publish_soon(p)
    assert len(published) == 1 and len(registered) == 1
    G._flush()
    assert len(published) == 2
    G._flush()
    assert len(published) == 2  # nothing pending any more


def test_a_nyceats_reservation_publishes_the_mirror(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(G, "publish_soon", seen.append)
    mirror = tmp_path / "home" / "quota_ledger.json"
    led = Ledger(tmp_path / "ledger.json", mirror=mirror, allow_new=True)
    led.reserve("text_search_pro", now=datetime(2026, 12, 8, tzinfo=timezone.utc))
    assert seen == [mirror]
    Ledger(tmp_path / "ledger2.json", allow_new=True).reserve("text_search_pro")
    assert seen == [mirror]  # no mirror, nothing to publish


def test_the_report_shows_each_sku_against_the_cap():
    month = "2026-12"
    text = G.report({"months": {month: {"legacy_text_search": 820, "text_search_pro": 950,
                                        "text_search_essentials_ids": 4}},
                     "published_at": "2026-12-08T02:00:00Z"}, month)
    assert "820 / 950   130 left  near cap" in text
    assert "AT CAP" in text
    assert "not capped" in text
    assert "published 2026-12-08T02:00:00Z" in text
    assert "no calls counted yet" in G.report({"months": {}}, month)


def test_remote_before_anything_is_published_says_how_to_fix_it(monkeypatch, capsys):
    import urllib.error

    def missing(*a, **k):
        raise urllib.error.HTTPError("u", 404, "nf", {}, None)
    monkeypatch.setattr(G, "_api", missing)
    assert G.main(["--remote"]) == 1
    assert "Nothing published yet" in capsys.readouterr().out

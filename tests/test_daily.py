"""The refresh GitHub runs by itself (daily.py, ADR 0009).

It can spend from the owner's free Google allowance with nobody watching. The owner allowed
January 2027 only, 30 calls a day per endpoint, so every way of sending more is tested here.
"""
import base64
import json
import re
import urllib.error
from datetime import datetime, timedelta, timezone

import pytest
from test_discover import SEED, SPINE, FakeSession, sandbox  # noqa: F401  (a fixture)

from nyceats import daily, discover, google_ledger, menus, paths, seed, spine
from nyceats.jsonio import read_json, write_json
from nyceats.ledger import CAP, Ledger, QuotaExhausted
from nyceats.places_api import Client
from nyceats.plan import POOL_SKU

JAN = datetime(2027, 1, 6, 11, tzinfo=timezone.utc)


class FakeGitHub:
    """The quota-ledger branch: files with a sha, a write refused when the sha is not the current one."""

    def __init__(self):
        self.files, self.down = {google_ledger.PUBLISH_FILE: {"months": {}}}, None

    def __call__(self, method, route, token=None, body=None):
        name = route.split("/contents/")[1].split("?")[0]
        if self.down == method:
            raise OSError("no network")
        old = self.files.get(name)
        if method == "GET":
            if old is None:
                raise urllib.error.HTTPError(route, 404, "Not Found", {}, None)
            return {"content": base64.b64encode(json.dumps(old).encode()).decode(), "sha": json.dumps(old)}
        if body.get("sha") != (None if old is None else json.dumps(old)):
            raise urllib.error.HTTPError(route, 409, "Conflict", {}, None)
        assert body["branch"] == google_ledger.PUBLISH_BRANCH
        self.files[name] = json.loads(base64.b64decode(body["content"]))
        return {}


@pytest.fixture
def world(sandbox, monkeypatch):  # noqa: F811
    """January, with a key and a readable published ledger. `run` returns (result, requests sent)."""
    monkeypatch.setenv(daily.KEY_ENV, "k")
    write_json(paths.LEDGER, {"months": {}})
    github = FakeGitHub()
    monkeypatch.setattr(google_ledger, "_api", github)
    monkeypatch.setattr(google_ledger, "publish_soon", lambda path: None)
    monkeypatch.setattr(discover, "now_iso", lambda: JAN.strftime("%Y-%m-%dT%H:%M:%SZ"))
    monkeypatch.setattr("nyceats.ledger.billing_month", lambda now=None: "2027-01")

    def run(now=JAN, session=None, clock=None):
        session = session or FakeSession()
        client = Client("k", Ledger(mirror=paths.LEDGER_MIRROR), session=session, pause=0)
        return daily.google_step(client, clock or (lambda: now)), session.sent
    run.github = github
    run.published = github.files[google_ledger.PUBLISH_FILE]["months"]
    return run


@pytest.fixture
def big_roster(monkeypatch):
    many = [{"place_id": f"P{i}", "rating": 4.5, "reviews": 9, "borough": "Bronx"} for i in range(400)]
    monkeypatch.setattr(discover, "load_inputs", lambda: (SPINE, many, read_json(paths.DISCOVERY_STATE, default={})))


def by_endpoint(sent):
    return {"text": sum("searchText" in u for u, _ in sent), "nearby": sum("searchNearby" in u for u, _ in sent),
            "details": sum("places/" in u for u, _ in sent)}


@pytest.mark.parametrize("now", [datetime(2026, 12, 31, 12, tzinfo=timezone.utc),
                                 datetime(2027, 1, 1, 7, 59, tzinfo=timezone.utc),  # still December in California
                                 datetime(2027, 2, 1, 8, tzinfo=timezone.utc),
                                 datetime(2028, 1, 6, tzinfo=timezone.utc)])
def test_nothing_is_sent_outside_the_month_the_owner_allowed(world, now):
    out, sent = world(now)
    assert sent == [] and "not allowed" in out["off"]


def test_nothing_is_sent_without_the_key(world, monkeypatch):
    monkeypatch.setenv(daily.KEY_ENV, " ")
    assert world()[1] == []


@pytest.mark.parametrize("method", ["GET", "PUT"])
def test_nothing_is_sent_when_the_shared_count_cannot_be_read_or_the_day_not_claimed(world, method):
    world.github.down = method
    out, sent = world()
    assert sent == [] and "ledger" in out["error"]


def test_no_endpoint_gets_more_than_the_daily_quota(world, big_roster):
    out, sent = world()
    n = by_endpoint(sent)
    assert n["details"] == 30 and 27 < n["text"] <= 30 and n["nearby"] <= 30
    assert out["calls"] == len(sent) and "error" not in out


def test_a_second_run_that_day_sends_nothing_even_after_the_first_lost_its_files(world, big_roster):
    """A failed search leaves no trace in the discovery state, and a failed job publishes no state at all."""
    assert len(world(session=Refuses(500, "down"))[1]) == 3
    paths.DISCOVERY_STATE.unlink(missing_ok=True)
    out, sent = world(JAN + timedelta(hours=5))
    assert sent == [] and "already took 2027-01-06" in out["off"]
    assert by_endpoint(world(JAN + timedelta(days=1))[1])["details"] == 30


def test_two_runs_at_once_cannot_both_take_the_day(world, monkeypatch):
    real = world.github.__call__

    def raced(method, route, token=None, body=None):
        if method == "PUT":
            world.github.files[daily.DAY_FILE] = {"day": "2027-01-06"}  # the other run got there first
        return real(method, route, token, body)
    monkeypatch.setattr(google_ledger, "_api", raced)
    out, sent = world()
    assert sent == [] and "error" in out


@pytest.mark.parametrize("start", [datetime(2027, 1, 16, 7, 57, 30, tzinfo=timezone.utc),
                                   datetime(2027, 2, 1, 7, 57, 30, tzinfo=timezone.utc)])  # the last evening of January
def test_a_run_stops_when_its_pacific_day_ends(world, big_roster, start):
    """It used to go on to the monthly cap: each new call was dated tomorrow, so today's count stayed 0."""
    midnight = start.replace(hour=8, minute=0, second=0)
    now, session, times = [start], FakeSession(), []
    answer = session.request

    def request(*a, **k):
        times.append(now[0])
        now[0] += timedelta(seconds=5)
        return answer(*a, **k)
    session.request = request
    out, sent = world(session=session, clock=lambda: now[0])
    assert 0 < len(sent) < 10 and max(times) < midnight - timedelta(minutes=1)
    assert "midnight" in " ".join(out) and "error" not in out


def test_the_gate_counts_requests_that_fail():
    gate = daily.DayGate(daily.pacific_day(JAN), lambda: JAN)
    for _ in range(daily.DAILY_CALLS):
        gate("nearby_search")
    with pytest.raises(QuotaExhausted):
        gate("nearby_search")
    gate("text_search")


def test_calls_the_pc_made_count_against_the_month(world):
    world.published["2027-01"] = {POOL_SKU["details"]: CAP - 1, POOL_SKU["themed"]: CAP}
    n = by_endpoint(world()[1])
    assert n["details"] == 1 and n["text"] == 0


class Refuses(FakeSession):
    def __init__(self, code, text):
        super().__init__()
        self.answer = type("R", (), {"status_code": code, "text": text})()

    def request(self, method, url, json=None, headers=None, timeout=None):
        self.sent.append((url, json))
        return self.answer


def test_googles_daily_quota_ends_the_day_without_an_error(world):
    out, sent = world(session=Refuses(429, "quota"))
    assert len(sent) == 3 and "error" not in out and "daily quota reached" in out


def test_a_bad_key_stops_at_once_and_marks_no_restaurant_as_failed(world):
    """Google answers 400 to a bad key, the code it also uses for one stale place_id."""
    out, sent = world(session=Refuses(400, "API key not valid. Please pass a valid API key."))
    assert len(sent) == 3 and "API key" in out["error"]
    assert read_json(paths.DISCOVERY_STATE, default={}) == {}


def test_the_refresh_is_daily_with_google_and_weekly_without(monkeypatch):
    monkeypatch.setenv(daily.KEY_SET_ENV, "true")
    assert daily.todays_run(JAN) == {"run": True, "menus": daily.MENUS_DAILY}
    monkeypatch.setenv(daily.KEY_SET_ENV, "false")
    assert daily.todays_run(JAN)["run"] is False  # a Wednesday
    assert daily.todays_run(JAN, forced=True)["run"] is True
    assert daily.todays_run(datetime(2027, 2, 1, 11, tzinfo=timezone.utc)) == {"run": True, "menus": daily.MENUS_WEEKLY}


WORKFLOW = (paths.ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8")


@pytest.mark.parametrize("secret, runs", [("k", True), ("", False)])
def test_the_workflow_tells_the_planning_step_whether_the_key_exists(monkeypatch, secret, runs):
    """The planning step got no key at all, so January would have run on Mondays only."""
    monkeypatch.delenv(daily.KEY_ENV, raising=False)
    monkeypatch.delenv(daily.KEY_SET_ENV, raising=False)
    step = next(s for s in WORKFLOW.split("\n      - ") if "nyceats today" in s)
    for name, test in re.findall(r"(\w+): \$\{\{ secrets\.GOOGLE_PLACES_KEY( != '')? \}\}", step):
        monkeypatch.setenv(name, str(secret != "").lower() if test else secret)
    assert daily.todays_run(JAN)["run"] is runs


def test_only_the_google_step_gets_the_key_itself():
    steps = [s for s in WORKFLOW.split("\n      - ") if "secrets.GOOGLE_PLACES_KEY }}" in s]
    assert len(steps) == 1 and "nyceats google-today" in steps[0] and "refs/heads/main" in steps[0]


OK = {"site": "s", "status": "ok", "checked": "2026-11-10", "evidence": {"omakase": "Our omakase"}}


@pytest.mark.parametrize("status, checked, kept", [("http 403", "2027-01-06", True), ("robots refused", "2027-01-06", True),
                                                   ("ok", "2027-01-06", False), ("robots", "2027-01-06", False),
                                                   ("http 403", "2027-06-06", False)])
def test_a_site_that_turns_this_machine_away_keeps_its_last_reading(status, checked, kept):
    new = {"site": "s", "status": status, "checked": checked, "evidence": {}}
    got = menus.keep_reading(OK, new)
    assert got == ({**OK, "retry": {"status": status, "checked": checked}} if kept else new)


def test_a_kept_reading_is_tried_again_a_month_later_not_every_day():
    held = {"A": {**OK, "retry": {"status": "http 403", "checked": "2027-01-06"}}}
    place = {"A": {"website": "s"}}
    assert menus.due(place, held, "2027-01-07") == []
    assert menus.due(place, held, "2027-02-05") == [("A", "s")]


def test_a_fresh_clone_still_refuses_a_city_that_shrank(tmp_path, monkeypatch):
    """GitHub starts with no spine file, so the size it is compared with comes from the last build."""
    monkeypatch.setattr(paths, "SPINE", tmp_path / "spine.json")
    monkeypatch.setattr(paths, "SITE_DATA", tmp_path / "site.json")
    write_json(paths.SITE_DATA, {"meta": {"spine_restaurants": 100}})
    monkeypatch.setattr(spine, "parse_rows", lambda rows: [{"camis": str(i), "nta": None, "borough": "Bronx"} for i in range(79)])
    for f in ("fetch_rows", "fetch_grades", "fetch_openings", "fetch_nta_names"):
        monkeypatch.setattr(spine, f, lambda *a: {})
    with pytest.raises(RuntimeError, match="shrank from 100 to 79"):
        spine.refresh(session=object())


def test_a_roster_that_lost_its_awards_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "SEED", tmp_path / "seed.json")
    write_json(paths.SEED, SEED)
    monkeypatch.setattr(seed, "read_roster", lambda p: [])
    with pytest.raises(RuntimeError, match="shrink from 3 to 0"):
        seed.refresh()

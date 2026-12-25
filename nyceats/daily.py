"""The refresh GitHub runs a little of each day (.github/workflows/refresh.yml, ADR 0009).

Google. The owner allowed scheduled calls for January 2027 only (2026-12-25). `google_step` sends at
most DAILY_CALLS to each Places endpoint per Pacific day, the same number as the daily quota the
owner sets in Google's console, and nothing at all when any of these is missing:

- the month is in GOOGLE_MONTHS. Adding a month is the owner's decision, not an edit to make here;
- the key is in env GOOGLE_PLACES_KEY. It is not looked for anywhere else;
- the shared ledger's published copy can be read, so calls made on the owner's PC count too;
- no earlier run took this Pacific day. `claim_day` writes the day beside the published ledger before
  the first call, so a second or repeated run that day sends nothing, even if the first one failed.

`DayGate` checks the clock and the count before every single request, failed ones included. A run
belongs to the Pacific day it began on and stops when that day ends, so it can't slip into February.

30 calls a day is at most 930 in a month, under the ledger's 950 and Google's free 1,000.

The rest is free. While Google runs, the refresh is daily and reads a few hundred restaurant sites
each time; otherwise it runs on Mondays and reads more of them.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from . import google_ledger, paths
from .discover import run_live
from .jsonio import read_json, write_json
from .ledger import BILLING_TZ, Ledger, QuotaExhausted, _mirror_lock, billing_month
from .places_api import Client

GOOGLE_MONTHS = {"2027-01"}
DAILY_CALLS = 30
# Pools in order, by the endpoint (named as places_api names it) whose daily quota they share.
ENDPOINTS = {"place_details": ("details",), "nearby_search": ("nearby",), "text_search": ("themed", "fill")}
KEY_ENV = "GOOGLE_PLACES_KEY"
# "true" when the secret exists: all the step that only plans the day is told about the key.
KEY_SET_ENV = "GOOGLE_KEY_SET"
DAY_FILE = "google_day.json"  # on branch quota-ledger: the last Pacific day a run took
# No request starts this close to midnight: waiting for the ledger's locks and Google can take a minute and a half.
MARGIN = timedelta(minutes=2)
DAY_OVER = "the Pacific day this run began on is over"
# About 6,900 sites, each read again after 30 days (menus.STALE_DAYS).
MENUS_DAILY, MENUS_WEEKLY = 300, 1700


def google_off(now: datetime, has_key: bool) -> str | None:
    """Why no Google call may be made now, or None."""
    if billing_month(now) not in GOOGLE_MONTHS:
        return f"the owner has not allowed scheduled Google calls in {billing_month(now)}"
    if not has_key:
        return f"{KEY_ENV} is not set"
    return None


def todays_run(now: datetime, forced: bool = False) -> dict:
    """Whether a scheduled run does anything today, and how many restaurant sites it reads."""
    google = google_off(now, os.environ.get(KEY_SET_ENV) == "true") is None
    return {"run": google or forced or now.weekday() == 0, "menus": MENUS_DAILY if google else MENUS_WEEKLY}


def pacific_day(now: datetime) -> date:
    return now.astimezone(BILLING_TZ).date()


class DayGate:
    """Refuses a request once the day it was made for is over, or its endpoint has had DAILY_CALLS."""

    def __init__(self, day: date, clock):
        self.day, self.clock, self.sent = day, clock, Counter()

    def __call__(self, endpoint: str) -> None:
        if pacific_day(self.clock() + MARGIN) != self.day:
            raise QuotaExhausted(f"{DAY_OVER}. Nothing was sent.")
        if self.sent[endpoint] >= DAILY_CALLS:
            raise QuotaExhausted(f"{endpoint}: {DAILY_CALLS} calls already sent today. Nothing was sent.")
        self.sent[endpoint] += 1


def claim_day(day: date) -> bool:
    """Take this Pacific day for this run. False if a run already has. Raises if that can't be recorded."""
    route = f"/repos/{google_ledger.PUBLISH_REPO}/contents/{DAY_FILE}"
    token = os.environ.get(google_ledger.TOKEN_ENV)
    body = {"message": f"Google calls of {day}", "branch": google_ledger.PUBLISH_BRANCH,
            "content": base64.b64encode(json.dumps({"day": str(day)}).encode()).decode()}
    try:
        meta = google_ledger._api("GET", f"{route}?ref={google_ledger.PUBLISH_BRANCH}", token)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    else:
        if json.loads(base64.b64decode(meta["content"]))["day"] >= str(day):
            return False
        body["sha"] = meta["sha"]  # GitHub refuses the write if another run got there first
    google_ledger._api("PUT", route, token, body)
    return True


def pull_ledger() -> None:
    """Raise this machine's shared ledger to the published copy's counts. Raises if that can't be read."""
    route = (f"/repos/{google_ledger.PUBLISH_REPO}/contents/{google_ledger.PUBLISH_FILE}"
             f"?ref={google_ledger.PUBLISH_BRANCH}")
    meta = google_ledger._api("GET", route, os.environ.get(google_ledger.TOKEN_ENV))
    published = json.loads(base64.b64decode(meta["content"]))["months"]
    with _mirror_lock(paths.LEDGER_MIRROR):
        local = read_json(paths.LEDGER_MIRROR, default={"months": {}})
        for month, skus in published.items():
            mine = local["months"].setdefault(month, {})
            for sku, n in skus.items():
                mine[sku] = max(int(mine.get(sku, 0)), int(n))
        write_json(paths.LEDGER_MIRROR, local)


def google_step(client: Client | None = None, clock=lambda: datetime.now(timezone.utc)) -> dict:
    """Today's Google calls. `error` is set when something needs a person; the free steps go on regardless."""
    now = clock()
    day = pacific_day(now)
    off = google_off(now, bool(os.environ.get(KEY_ENV, "").strip()))
    if off:
        return {"calls": 0, "off": off}
    try:
        pull_ledger()
        if not claim_day(day):
            return {"calls": 0, "off": f"a run already took {day} (Pacific)"}
    except Exception as e:  # whatever the reason, an unknown count means no calls
        return {"calls": 0, "error": f"the shared ledger could not be read or written ({type(e).__name__}); "
                                     "nothing was sent"}
    client = client or Client(os.environ[KEY_ENV].strip(), Ledger(mirror=paths.LEDGER_MIRROR))
    client.gate = gate = DayGate(day, clock)
    totals: Counter = Counter()
    problems = {}
    for endpoint, pools in ENDPOINTS.items():
        stopped = None
        for pool in pools:
            while not stopped and gate.sent[endpoint] < DAILY_CALLS:
                r = run_live(DAILY_CALLS - gate.sent[endpoint], client=client, ledger=client.ledger, pool=pool)
                totals.update({"searches": r.get("items", 0), "new places": r.get("new places", 0)})
                stopped = r["stopped early"]
                if not r.get("items"):
                    break
        if stopped:
            # Neither the owner's daily quota (429) nor midnight is a fault.
            kind = ("daily quota reached" if "HTTP 429" in stopped else
                    "stopped at midnight" if DAY_OVER in stopped else "error")
            problems[kind] = f"{endpoint}: {stopped}"
    return {"calls": client.calls, **totals, **problems}

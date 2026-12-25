"""The refresh GitHub runs a little of each day (.github/workflows/refresh.yml, ADR 0009).

Google. The owner allowed scheduled calls for January 2027 only (2026-12-25). `google_step` sends at
most DAILY_CALLS to each Places endpoint per Pacific day, the same number as the daily quota the
owner sets in Google's console, and nothing at all when any of these is missing:

- the month is in GOOGLE_MONTHS. Adding a month is the owner's decision, not an edit to make here;
- the key is in env GOOGLE_PLACES_KEY. It is not looked for anywhere else;
- the shared ledger's published copy can be read, so calls made on the owner's PC count too.

30 calls a day is at most 930 in a month, under the ledger's 950 and Google's free 1,000.

The rest is free. While Google runs, the refresh is daily and reads a few hundred restaurant sites
each time; otherwise it runs on Mondays and reads more of them.
"""
from __future__ import annotations

import base64
import json
import os
from collections import Counter
from datetime import datetime, timezone

from . import google_ledger, paths
from .discover import run_live
from .jsonio import read_json, write_json
from .ledger import BILLING_TZ, Ledger, _mirror_lock, billing_month
from .places_api import Client

GOOGLE_MONTHS = {"2027-01"}
DAILY_CALLS = 30
# Pools in order, by the endpoint whose daily quota they share.
ENDPOINTS = {"details": ("details",), "nearby": ("nearby",), "text search": ("themed", "fill")}
KEY_ENV = "GOOGLE_PLACES_KEY"
# About 6,900 sites, each read again after 30 days (menus.STALE_DAYS).
MENUS_DAILY, MENUS_WEEKLY = 300, 1700


def google_off(now: datetime) -> str | None:
    """Why no Google call may be made now, or None."""
    if billing_month(now) not in GOOGLE_MONTHS:
        return f"the owner has not allowed scheduled Google calls in {billing_month(now)}"
    if not os.environ.get(KEY_ENV, "").strip():
        return f"{KEY_ENV} is not set"
    return None


def todays_run(now: datetime, forced: bool = False) -> dict:
    """Whether a scheduled run does anything today, and how many restaurant sites it reads."""
    google = google_off(now) is None
    return {"run": google or forced or now.weekday() == 0, "menus": MENUS_DAILY if google else MENUS_WEEKLY}


def sent_today(state: dict, pools: tuple[str, ...], now: datetime) -> int:
    """Calls these pools have on record for this Pacific day, so running the job twice doesn't double them."""
    today = now.astimezone(BILLING_TZ).date()
    return sum(v.get("calls", 0) for k, v in state.items() if k.split(":")[0] in pools
               and datetime.fromisoformat(v["ran_at"]).astimezone(BILLING_TZ).date() == today)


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


def google_step(now: datetime | None = None, client: Client | None = None) -> dict:
    """Today's Google calls. `error` is set when something needs a person; the free steps go on regardless."""
    now = now or datetime.now(timezone.utc)
    off = google_off(now)
    if off:
        return {"calls": 0, "off": off}
    try:
        pull_ledger()
    except Exception as e:  # whatever the reason, an unknown count means no calls
        return {"calls": 0, "error": f"the shared ledger could not be read ({type(e).__name__}); nothing was sent"}
    client = client or Client(os.environ[KEY_ENV].strip(), Ledger(mirror=paths.LEDGER_MIRROR))
    totals: Counter = Counter()
    problems = {}
    for endpoint, pools in ENDPOINTS.items():
        stopped = None
        for pool in pools:
            while not stopped:
                left = DAILY_CALLS - sent_today(read_json(paths.DISCOVERY_STATE, default={}), pools, now)
                if left <= 0:
                    break
                r = run_live(left, client=client, ledger=client.ledger, pool=pool)
                totals.update({"searches": r.get("items", 0), "new places": r.get("new places", 0)})
                stopped = r["stopped early"]
                if not r.get("items"):
                    break
        if stopped:
            # 429 is the owner's daily quota doing its job, not a fault.
            problems["daily quota reached" if "HTTP 429" in stopped else "error"] = f"{endpoint}: {stopped}"
    return {"calls": client.calls, **totals, **problems}

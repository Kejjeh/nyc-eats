"""Openings and closings: what changed in the guide between one refresh and the next (ADR 0007).

No extra Google calls. Google's `business_status` is already on every place `discover` fetched, and
the monthly refresh re-checks the oldest places (`discover.REFRESH_DAYS`), so a closing shows up when
a place Google called open last refresh is closed in this one. An opening is dated by the city, not
guessed from Google: the restaurant's first pre-permit inspection (`spine.fetch_openings`).

Each build writes a snapshot of the refresh it was built from, `data/changes/YYYY-MM.json`, keyed by
the month of the newest Google record (the data's month, not the build's, so rebuilding is
idempotent and a refresh run late in the month still compares with the month before). It compares
that with the latest earlier snapshot and writes the feed, `docs/data/changes.json`, which the page
`docs/changes.html` shows and the other sites can read:

- **openings**: guide restaurants whose first pre-permit inspection is within OPENING_DAYS;
- **closings** / **reopenings**: a log of status changes between refreshes, kept KEEP_DAYS;
- **joined**: restaurants new to the guide this refresh. Most are found by new searches, not newly
  opened, and the feed says so.

The first snapshot has nothing to compare with: places already closed then are logged with
`was_open` null (closed when first seen, date unknown), and nothing is "joined".
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from . import paths
from .jsonio import read_json, write_json

OPENING_DAYS = 365   # an opening stays on the list this long after its first inspection
KEEP_DAYS = 365      # a closing or reopening stays in the log this long after it was noticed
CLOSED = {"CLOSED_PERMANENTLY", "CLOSED_TEMPORARILY"}
_SHORT = {"OPERATIONAL": "O", "CLOSED_TEMPORARILY": "T", "CLOSED_PERMANENTLY": "P", None: "?"}
_LONG = {v: k for k, v in _SHORT.items()}
# What the page and the feed show for each place.
FIELDS = ("id", "name", "address", "borough", "neighborhood", "cuisine", "rating", "reviews", "price",
          "awards", "website", "maps_url")


def data_month(places: dict) -> str | None:
    """YYYY-MM of the newest Google record: the refresh this build shows."""
    stamps = [p.get("fetched_at") or "" for p in places.values()]
    newest = max(stamps, default="")
    return newest[:7] or None


def snapshot(rows: list[dict], closed: list[dict], status_of: dict) -> dict:
    """place_id -> [status letter, date Google last said it, 1 if in the guide else 0]."""
    snap = {r["id"]: [_SHORT.get(status_of.get(r["id"], (None, None))[0], "?"),
                      status_of.get(r["id"], (None, None))[1], 1] for r in rows}
    for c in closed:
        snap[c["id"]] = [_SHORT[c["status"]], c["checked"], 0]
    return snap


def previous(changes_dir, month: str) -> tuple[str | None, dict | None]:
    files = sorted(p for p in changes_dir.glob("????-??.json") if p.stem < month) if changes_dir.exists() else []
    return (files[-1].stem, read_json(files[-1])) if files else (None, None)


def _card(r: dict, **extra) -> dict:
    return {**{k: r.get(k) for k in FIELDS}, **extra}


def diff(rows: list[dict], closed: list[dict], snap: dict, prev: dict | None, month: str) -> dict:
    """This refresh's events: closings, reopenings and restaurants that joined the guide."""
    closings, reopenings, joined = [], [], []
    for c in closed:
        before = (prev or {}).get(c["id"])
        if prev is None or before is None:
            # First snapshot, or a place first seen already closed: closed, since when unknown.
            was_open = None
        elif before[0] == _SHORT[c["status"]]:
            continue  # closed last refresh too: logged then
        elif before[0] in ("O", "?"):
            was_open = before[1]
        else:
            was_open = None  # temporarily closed then, permanently now: still news, open date unknown
        closings.append(_card(c, status=c["status"], noticed=c["checked"], was_open=was_open, month=month))
    if prev is not None:
        for r in rows:
            before = prev.get(r["id"])
            if before is None:
                joined.append(_card(r))
            elif before[0] in ("T", "P") and snap[r["id"]][0] == "O":
                reopenings.append(_card(r, status="OPERATIONAL", noticed=snap[r["id"]][1],
                                        was_closed=before[1], closed_status=_LONG[before[0]], month=month))
    return {"closings": closings, "reopenings": reopenings, "joined": joined}


def openings(rows: list[dict], today: date) -> list[dict]:
    """Guide restaurants the city first inspected as a new permit within OPENING_DAYS, newest first."""
    since = (today - timedelta(days=OPENING_DAYS)).isoformat()
    out = [_card(r, opened=r["opened"]) for r in rows if r.get("opened") and r["opened"] >= since]
    return sorted(out, key=lambda o: (o["opened"], o["name"]), reverse=True)


def _log(old: list[dict], new: list[dict], month: str, today: date) -> list[dict]:
    """Earlier months' events from the last feed, this month's recomputed, old ones dropped."""
    since = (today - timedelta(days=KEEP_DAYS)).isoformat()
    kept = [e for e in old if e.get("month") != month and (e.get("noticed") or "") >= since]
    return sorted(kept + new, key=lambda e: (e.get("noticed") or "", e["name"]), reverse=True)


def update(rows: list[dict], closed: list[dict], places: dict, today: date | None = None,
           write: bool = True) -> dict:
    """Snapshot this refresh, diff it with the last one, write the feed. Returns the feed's meta."""
    today = today or datetime.now(timezone.utc).date()
    month = data_month(places)
    status_of = {pid: (p.get("business_status"), (p.get("fetched_at") or "")[:10] or None)
                 for pid, p in places.items()}
    snap = snapshot(rows, closed, status_of)
    if month is None:  # no Google records at all: nothing can have opened or closed by Google's word
        month = today.isoformat()[:7]
    prev_month, prev = previous(paths.CHANGES, month)
    events = diff(rows, closed, snap, prev, month)
    for j in events["joined"]:
        j["first_seen"] = ((places.get(j["id"]) or {}).get("first_seen") or "")[:10] or None
    old = read_json(paths.CHANGES_FEED, default={})
    feed = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "refresh": month, "compared_with": prev_month,
            "opening_days": OPENING_DAYS, "keep_days": KEEP_DAYS,
        },
        "openings": openings(rows, today),
        "closings": _log(old.get("closings", []), events["closings"], month, today),
        "reopenings": _log(old.get("reopenings", []), events["reopenings"], month, today),
        "joined": events["joined"],
    }
    feed["meta"]["counts"] = {k: len(feed[k]) for k in ("openings", "closings", "reopenings", "joined")}
    feed["meta"]["this_refresh"] = {k: len(v) for k, v in events.items()}
    if write:
        write_json(paths.CHANGES / f"{month}.json", snap, compact_rows=True)
        write_feed(paths.CHANGES_FEED, feed)
    return feed["meta"]


def write_feed(path, feed: dict) -> None:
    """Readable meta, then one place per line, like the guide's own payload."""
    import json
    import os
    parts = ['{"meta": ' + json.dumps(feed["meta"], ensure_ascii=False, indent=1, sort_keys=True)]
    for key in ("openings", "closings", "reopenings", "joined"):
        body = ",\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                          for r in feed[key])
        parts.append(f'"{key}": [\n{body}\n]' if body else f'"{key}": []')
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(",\n".join(parts) + "}\n", encoding="utf-8")
    os.replace(tmp, path)

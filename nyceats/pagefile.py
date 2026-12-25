"""The page's download: docs/data/restaurants.json packed into docs/data/page.json (ADR 0008).

The same restaurants and the same fields at under half the compressed size. Fields are stored as
columns, and what the browser can work out is left out: the Maps link (its number is the second
half of the place_id), the hours in words, the "NY 10019, USA" that ends an address.

Every shortcut is checked here, row by row: a value the browser would not rebuild exactly is
stored as it is. docs/core.js `unpack` is the other half; tests/test_pagefile.py runs it over the
published data and compares every field with restaurants.json.
"""
from __future__ import annotations

import base64
import json
import os
import re

COORD_PLACES = 5      # about a metre; the only thing the packed file rounds
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_CID = re.compile(r"https://maps\.google\.com/\?cid=(\d+)(&.*)?")


def place_link(place_id: str) -> str:
    return f"https://www.google.com/maps/place/?q=place_id:{place_id}"


def cid(place_id: str) -> str | None:
    """Google's number for a place, which its place_id also carries: the last 8 bytes, lowest first."""
    try:
        raw = base64.urlsafe_b64decode(place_id + "=" * (-len(place_id) % 4))
    except ValueError:
        return None
    return str(int.from_bytes(raw[-8:], "little")) if len(raw) == 20 else None


def pack_link(url: str | None, place_id: str, tails: list[str]):
    """An index into `tails` (a cid link), -1 (the place_id link), or the link itself."""
    if url == place_link(place_id):
        return -1
    m = _CID.fullmatch(url or "")
    if not m or m[1] != cid(place_id):
        return url
    tail = m[2] or ""
    if tail not in tails:
        tails.append(tail)
    return tails.index(tail)


def pack_hours(hours):
    """[[day, h, m, day, h, m], ...] -> "012:690+240 012:990+330": days, opening minute, minutes open."""
    if not hours:
        return hours
    groups: dict[str, str] = {}
    for period in hours:
        d1, h1, m1, d2, h2, m2 = period
        if d2 is None:
            span = f"{h1 * 60 + m1}+"
        else:
            span = f"{h1 * 60 + m1}+{((d2 - d1) * 1440 + h2 * 60 + m2 - h1 * 60 - m1) % 10080}"
        groups[span] = groups.get(span, "") + str(d1)
    code = " ".join(f"{days}:{span}" for span, days in groups.items())
    return code if unpack_hours(code) == hours else hours


def unpack_hours(code: str) -> list[list]:
    out = []
    for group in code.split(" "):
        days, span = group.split(":")
        start, length = span.split("+")
        for d in days:
            row = [int(d), int(start) // 60, int(start) % 60]
            if length == "":
                row += [None, None, None]
            else:
                end = int(start) + int(length)
                row += [(int(d) + end // 1440) % 7, end % 1440 // 60, end % 60]
            out.append(row)
    return sorted(out, key=lambda p: (p[0], p[1], p[2]))


def hours_text(hours) -> list[str] | None:
    """The week in Google's words, when each day's periods start and end as Google prints them."""
    if not hours:
        return None

    def clock(h, m):
        return f"{h % 12 or 12}:{m:02}", "PM" if h >= 12 else "AM"

    if hours == [[0, 0, 0, None, None, None]]:
        return [f"{d}: Open 24 hours" for d in DAYS]
    out = []
    for i, day in enumerate(DAYS):
        spans = []
        for d1, h1, m1, d2, h2, m2 in hours:
            if d1 != (i + 1) % 7:      # Google counts days from Sunday
                continue
            if d2 is None:
                return None
            (a, ap), (b, bp) = clock(h1, m1), clock(h2, m2)
            same_half = d1 == d2 and ap == bp      # "4:30 – 10:00 PM", but "11:00 AM – 2:00 AM"
            spans.append(f"{a}\u2009–\u2009{b}\u202f{bp}" if same_half else f"{a}\u202f{ap}\u2009–\u2009{b}\u202f{bp}")
        out.append(f"{day}: " + (", ".join(spans) or "Closed"))
    return out


def pack(payload: dict) -> dict:
    rows = payload["restaurants"]
    keys = sorted({k for r in rows for k in r})
    missing = [(r.get("id"), k) for r in rows for k in keys if k not in r]
    if missing:
        raise ValueError(f"restaurant {missing[0][0]} has no {missing[0][1]!r}: every row needs the same fields")
    columns = {k: [r[k] for r in rows] for k in keys}
    tails: list[str] = []
    # Checked before the hours are packed: null means "as hours_text() says", and the exceptions are kept.
    said = {str(i): r["hours_text"] for i, r in enumerate(rows) if r["hours_text"] != hours_text(r["hours"])}
    del columns["hours_text"]
    columns["maps_url"] = [pack_link(r["maps_url"], r["id"], tails) for r in rows]
    columns["hours"] = [pack_hours(r["hours"]) for r in rows]
    columns["address"] = [pack_address(r["address"], r["zip"]) for r in rows]
    for k in ("lat", "lng"):
        columns[k] = [None if v is None else round(v, COORD_PLACES) for v in columns[k]]
    return {"meta": payload["meta"], "count": len(rows), "maps_tails": tails, "hours_text": said, "columns": columns}


def pack_address(address: str | None, zip_code: str | None):
    """The address up to its ZIP, with "*" where ", NY <zip>, USA" was."""
    end = f", NY {zip_code}, USA"
    return address[:-len(end)] + "*" if address and zip_code and address.endswith(end) else address


def write(path, payload: dict) -> None:
    """One column per line, so a refresh's diff stays readable by field."""
    packed = pack(payload)
    columns = packed.pop("columns")

    def dump(v):
        return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    body = (dump(packed)[:-1] + ',\n"columns":{\n'
            + ",\n".join(f"{dump(k)}:{dump(v)}" for k, v in columns.items()) + "\n}}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)

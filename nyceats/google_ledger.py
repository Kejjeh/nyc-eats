"""The shared Google ledger: every billed Places call this repo makes, counted before it is sent.

Copied, not imported (the owner's rule is copy-not-package). The same file, byte for byte, is
`nyceats/google_ledger.py` in Kejjeh/nyc-eats, `scripts/shared/google_ledger.py` in Kejjeh/omakase,
`src/google_ledger.py` in Kejjeh/nyc-restaurants and `deals/google_ledger.py` in Kejjeh/nyc-deals.
Change it in nyc-eats first, then copy it; every copy must have the same sha256.

Why it exists: omakase, nyc-restaurants, nyc-deals and nyc-eats bill one Google account with one
key, and Google's free allowance is counted per SKU per billing account. Until
2026-12 only nyc-eats counted its calls, so the other repos' calls were invisible
to its 950-a-month cap. All of them now count into one file outside every repo:

    ~/.nyceats/quota_ledger.json     (override: env NYC_GOOGLE_LEDGER)

It is the file nyc-eats already keeps as its ledger mirror; nyc-eats reads the higher
of its committed ledger and this file, per SKU per month, so calls counted here are
seen by its cap and its `plan`. The lock file beside it is taken by every writer.

omakase and nyc-restaurants call the legacy Places API (maps.googleapis.com/maps/api/place/...).
Google bills a legacy call under a request SKU plus a data SKU per kind of field
returned. Those counts are deliberately on the high side:
- Text Search sends no field list, so it is counted as text search + contact data +
  atmosphere data (basic data is free).
- Place Details is counted as details + the data SKUs its `fields` reach.
A call that is counted and then fails costs headroom; a call sent and never counted
could pass the free tier. Only the first mistake is affordable.

Every capped SKU stops at 950 a month (the free tier is 1,000 or more), as in nyc-eats.
Whether the legacy SKUs share a free allowance with the new-API SKUs nyc-eats uses is
not verified; they are counted under their own names so the billing report can be
checked against them. nyc-deals calls the new API (Text Search Pro), counted under the
same name nyc-eats uses, so the two share one 950 cap.

Checking from anywhere (2026-12): the ledger lives on the owner's PC, so after each reservation
the whole file is also published, at most once a minute plus once when the process exits, to

    branch `quota-ledger` of Kejjeh/nyc-eats, file `quota_ledger.json`   (PUBLISHED_URL)

which anyone can read without a key (the counts are not secret: nyc-eats already commits its
own). Publishing needs a GitHub token in env NYC_GOOGLE_LEDGER_TOKEN (fine-grained, only
Kejjeh/nyc-eats, Contents read and write); without it nothing is published and nothing else
changes. Publishing is a copy for reading: the cap is always enforced from the local file, and
a failed publish warns and never stops or delays a run. Only the real shared ledger is
published, never a test's or an overridden one.

    python google_ledger.py            # this month, from the local file
    python google_ledger.py --remote   # this month, from the published copy (works in the cloud)
    python google_ledger.py --publish  # publish the local file now
"""
from __future__ import annotations

import atexit
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CAP = 950
WARN_AT = 800
BILLING_TZ = ZoneInfo("America/Los_Angeles")
LOCK_WAIT_S = 30

LEGACY_SKUS = {
    "legacy_text_search", "legacy_place_details",
    "legacy_contact_data", "legacy_atmosphere_data",
}
# Places API (New) SKUs, named as nyc-eats' ledger names them, so both count into one total.
# nyc-deals' lookup (Text Search with id, displayName, location, formattedAddress) is Pro.
NEW_API_SKUS = {"text_search_pro"}
KNOWN_SKUS = LEGACY_SKUS | NEW_API_SKUS

# Legacy Place Details fields by the data SKU they bill (Google's legacy field list).
CONTACT_FIELDS = {"current_opening_hours", "formatted_phone_number", "international_phone_number",
                  "opening_hours", "secondary_opening_hours", "website"}
ATMOSPHERE_FIELDS = {"curbside_pickup", "delivery", "dine_in", "editorial_summary", "price_level",
                     "rating", "reservable", "reviews", "serves_beer", "serves_breakfast",
                     "serves_brunch", "serves_dinner", "serves_lunch", "serves_vegetarian_food",
                     "serves_wine", "takeout", "user_ratings_total", "wheelchair_accessible_entrance"}


class QuotaExhausted(RuntimeError):
    """Raised instead of making a call that would pass the monthly cap. Nothing was sent."""


def ledger_path() -> Path:
    env = os.environ.get("NYC_GOOGLE_LEDGER")
    return Path(env) if env else Path.home() / ".nyceats" / "quota_ledger.json"


def billing_month(now: datetime | None = None) -> str:
    """Google's billing month runs on Pacific time."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("billing_month needs an aware datetime")
    return now.astimezone(BILLING_TZ).strftime("%Y-%m")


def skus_for_text_search() -> list[str]:
    return ["legacy_text_search", "legacy_contact_data", "legacy_atmosphere_data"]


def skus_for_details(fields: str) -> list[str]:
    names = {f.strip().split("/")[0] for f in fields.split(",") if f.strip()}
    if not names:
        # No field list returns every field, so every data SKU is billed.
        return ["legacy_place_details", "legacy_contact_data", "legacy_atmosphere_data"]
    out = ["legacy_place_details"]
    if names & CONTACT_FIELDS:
        out.append("legacy_contact_data")
    if names & ATMOSPHERE_FIELDS:
        out.append("legacy_atmosphere_data")
    return out


def _read(path: Path) -> dict:
    if not path.exists():
        return {"months": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if "months" not in data:
        raise ValueError(f"{path} is not a quota ledger (no 'months' key); refusing to guess")
    return data


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def used(sku: str, month: str | None = None, path: Path | None = None) -> int:
    return int(_read(path or ledger_path())["months"].get(month or billing_month(), {}).get(sku, 0))


def reserve(skus: list[str], *, now: datetime | None = None, path: Path | None = None) -> None:
    """Count one call against each SKU, all or none, or raise QuotaExhausted counting nothing."""
    unknown = [s for s in skus if s not in KNOWN_SKUS]
    if unknown:
        raise ValueError(f"unknown SKU {unknown!r}; add it to KNOWN_SKUS first")
    path = path or ledger_path()
    month = billing_month(now)
    with _FileLock(path.with_suffix(".lock")):
        data = _read(path)
        counts = data["months"].setdefault(month, {})
        for sku in skus:
            n = int(counts.get(sku, 0))
            if n + 1 > CAP:
                raise QuotaExhausted(
                    f"{sku}: {n} of {CAP} calls already used in {month} across omakase, "
                    f"nyc-restaurants, nyc-deals and nyc-eats ({path}). Nothing was sent.")
        for sku in skus:
            counts[sku] = int(counts.get(sku, 0)) + 1
        data.setdefault("notes", "Shared Google ledger (omakase, nyc-restaurants, nyc-deals, nyc-eats); "
                                 "never lower a count.")
        _write(path, data)
    publish_soon(path)


# --- The published copy, readable from anywhere -------------------------------------------------

PUBLISH_REPO = "Kejjeh/nyc-eats"
PUBLISH_BRANCH = "quota-ledger"
PUBLISH_FILE = "quota_ledger.json"
PUBLISH_EVERY_S = 60
TOKEN_ENV = "NYC_GOOGLE_LEDGER_TOKEN"
API = "https://api.github.com"
PUBLISHED_URL = f"https://github.com/{PUBLISH_REPO}/blob/{PUBLISH_BRANCH}/{PUBLISH_FILE}"
# Uncapped (no charge) SKUs nyc-eats counts; shown, never warned about.
FREE_SKUS = {"text_search_essentials_ids"}

_state = {"last": None, "pending": None, "atexit": False, "warned": False}


def _is_shared_ledger(path: Path) -> bool:
    """Only the real file in the home folder is published: never a test's or an override."""
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("NYC_GOOGLE_LEDGER"):
        return False
    try:
        return Path(path).resolve() == (Path.home() / ".nyceats" / "quota_ledger.json").resolve()
    except OSError:
        return False


def publish_soon(path: Path) -> None:
    """Publish now if the last publish was a minute ago, else once more when the process exits."""
    if not os.environ.get(TOKEN_ENV) or not _is_shared_ledger(path):
        return
    if _state["last"] is None or time.monotonic() - _state["last"] >= PUBLISH_EVERY_S:
        _state["pending"] = None
        publish(path)
        return
    _state["pending"] = Path(path)
    if not _state["atexit"]:
        atexit.register(_flush)
        _state["atexit"] = True


def _flush() -> None:
    if _state["pending"] is not None:
        path, _state["pending"] = _state["pending"], None
        publish(path)


def publish(path: Path | None = None) -> bool:
    """Copy the local ledger to PUBLISHED_URL. Warns (once) and returns False on any failure."""
    path = Path(path) if path else ledger_path()
    token = os.environ.get(TOKEN_ENV)
    _state["last"] = time.monotonic()
    if not token:
        _warn(f"{TOKEN_ENV} is not set, so the ledger was not published")
        return False
    try:
        data = _read(path)
        doc = {"months": data["months"],
               "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "notes": "Published copy of the shared Google ledger (~/.nyceats/quota_ledger.json "
                        "on the owner's PC). For reading only; the cap is enforced from the local file."}
        body = (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8")
        _ensure_branch(token)
        for _attempt in range(2):  # a second writer may have moved the file: re-read its sha once
            sha = _file_sha(token)
            req = {"message": f"Ledger {billing_month()}", "branch": PUBLISH_BRANCH,
                   "content": base64.b64encode(body).decode("ascii")}
            if sha:
                req["sha"] = sha
            try:
                _api("PUT", f"/repos/{PUBLISH_REPO}/contents/{PUBLISH_FILE}", token, req)
                return True
            except urllib.error.HTTPError as e:
                if e.code not in (409, 422):
                    raise
        raise RuntimeError("the published file kept changing underneath this writer")
    except Exception as e:  # a publish is a copy for reading; it must never stop a run
        _warn(f"could not publish the ledger to {PUBLISHED_URL}: {e}")
        return False


def _warn(msg: str) -> None:
    if not _state["warned"]:
        _state["warned"] = True
        print(f"google_ledger: {msg}. The local cap still applies.", file=sys.stderr)


def _api(method: str, route: str, token: str | None = None, body: dict | None = None) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "google-ledger",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(API + route, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _file_sha(token: str) -> str | None:
    try:
        return _api("GET", f"/repos/{PUBLISH_REPO}/contents/{PUBLISH_FILE}?ref={PUBLISH_BRANCH}",
                    token)["sha"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _ensure_branch(token: str) -> None:
    """The branch holds only the ledger: created once, with no history from main."""
    try:
        _api("GET", f"/repos/{PUBLISH_REPO}/git/ref/heads/{PUBLISH_BRANCH}", token)
        return
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    readme = ("Published copy of the shared Google Places quota ledger. Written by "
              "google_ledger.py on the owner's PC; never edit by hand.\n")
    tree = _api("POST", f"/repos/{PUBLISH_REPO}/git/trees", token, {"tree": [
        {"path": "README.md", "mode": "100644", "type": "blob", "content": readme}]})
    commit = _api("POST", f"/repos/{PUBLISH_REPO}/git/commits", token,
                  {"message": "Start the published Google ledger", "tree": tree["sha"], "parents": []})
    _api("POST", f"/repos/{PUBLISH_REPO}/git/refs", token,
         {"ref": f"refs/heads/{PUBLISH_BRANCH}", "sha": commit["sha"]})


def read_published() -> dict:
    """The published copy, read without a key (GitHub's API, so it is not a cached page)."""
    meta = _api("GET", f"/repos/{PUBLISH_REPO}/contents/{PUBLISH_FILE}?ref={PUBLISH_BRANCH}")
    return json.loads(base64.b64decode(meta["content"]).decode("utf-8"))


def report(data: dict, month: str | None = None) -> str:
    """This month's calls per SKU against the cap, as text."""
    month = month or billing_month()
    counts = data.get("months", {}).get(month, {})
    lines = [f"Google Places calls in billing month {month} (Pacific), cap {CAP} per SKU"]
    if data.get("published_at"):
        lines.append(f"published {data['published_at']}")
    if not counts:
        lines.append("  no calls counted yet this month")
    for sku in sorted(counts):
        n = int(counts[sku])
        if sku in FREE_SKUS:
            lines.append(f"  {sku:38} {n:5}  (no charge, not capped)")
            continue
        flag = "  AT CAP" if n >= CAP else ("  near cap" if n >= WARN_AT else "")
        lines.append(f"  {sku:38} {n:5} / {CAP}  {CAP - n:4} left{flag}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Show or publish the shared Google Places ledger.")
    ap.add_argument("--remote", action="store_true", help="read the published copy, not the local file")
    ap.add_argument("--publish", action="store_true", help="publish the local file now")
    ap.add_argument("--month", help="billing month YYYY-MM (default: this one)")
    args = ap.parse_args(argv)
    if args.publish:
        ok = publish()
        print(f"published to {PUBLISHED_URL}" if ok else "not published (see the warning above)")
        return 0 if ok else 1
    try:
        data = read_published() if args.remote else _read(ledger_path())
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        print(f"Nothing published yet at {PUBLISHED_URL}. On the PC, set {TOKEN_ENV} and run "
              "`python google_ledger.py --publish` (or make any Google call).")
        return 1
    print(report(data, args.month))
    return 0


class _FileLock:
    """A lock file created exclusively. A stale one (a killed run) is reported, never broken."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                if time.monotonic() > deadline:
                    raise RuntimeError(
                        f"{self.path} has been held for {LOCK_WAIT_S}s. If no Google fetch is running "
                        "in omakase, nyc-restaurants, nyc-deals or nyc-eats, a killed run left it behind: "
                        "delete it and run again.") from None
                time.sleep(0.05)

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())

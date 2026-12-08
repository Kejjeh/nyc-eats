# ADR 0007 — Openings and closings: a diff of the guide's own refreshes

- **Date:** 2026-12-08
- **Status:** Accepted (owner, 2026-12-08: "Openings and closings: fold into nyc-eats. It's a diff of
  nyc-eats' own refreshes.")

## Context

The owner wants a list of restaurants that opened, closed or reopened, on this site and as a feed the
other sites can read. Google Places has no opening date, and new Google calls cost money. Two facts are
already on hand for free:

- Every place `discover` fetched carries Google's `business_status` (OPERATIONAL, CLOSED_TEMPORARILY,
  CLOSED_PERMANENTLY), and the monthly refresh re-checks the oldest places (`discover.REFRESH_DAYS`).
- The city's inspection data marks a new permit's first visit, the pre-permit (operational) inspection,
  made once a restaurant is open.

"New to the guide" is not an opening: in November 2026 the guide grew from 6,433 to 9,588 because new
searches found restaurants that had been open for years.

## Decision

1. **No new Google calls.** `nyceats/changes.py` runs inside `build`.
2. **A snapshot per refresh**, `data/changes/YYYY-MM.json` (place_id → status letter, date Google said
   it, in the guide or not), keyed by the month of the newest Google record, so a rebuild of the same
   data rewrites the same snapshot. It is compared with the latest earlier snapshot.
3. **Closed / Reopened** are status changes between snapshots, logged for `KEEP_DAYS` (365). Only places
   the guide would show if Google called them open are listed (`build.leave_out_reason` with the status
   left out). The first snapshot (November 2026) logs places already closed with no open date.
4. **Opened** is dated by the city: a guide restaurant whose first pre-permit inspection
   (`spine.fetch_openings`) is within `OPENING_DAYS` (365). A new owner gets a new permit, so a change of
   ownership can show as an opening; the page says so.
5. **New to the guide** is listed separately, collapsed, and labelled as found, not opened.
6. **The feed** is `docs/data/changes.json` (https://kejjeh.github.io/nyc-eats/data/changes.json):
   `meta`, `openings`, `closings`, `reopenings`, `joined`, each a list of places keyed by Google
   `place_id` (`id`). The page is `docs/changes.html`.

## Consequences

- A closing shows up only when the monthly refresh re-checks that place, so it can be up to about two
  months late, and a place Google stops returning in searches without a status change is not detected.
- Openings are empty until the spine is refreshed with the new field (`python -m nyceats spine`, free).
- The snapshot adds about 0.5 MB to the repository per monthly refresh.

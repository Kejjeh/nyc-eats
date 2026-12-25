# ADR 0008 — The page downloads a packed copy of its data

- **Date:** 2026-12-25
- **Status:** Accepted (owner's project target of 2026-12-25: open with under 1 MB, nothing missing)

## Context

Opening the site fetched all of `docs/data/restaurants.json`: 12 MB, about 1.9 MB compressed. Much of it
repeats or can be worked out: a Maps link holds the number that ends the place_id, the opening hours are
there twice (as numbers and as Google's sentences), and field names repeat on 9,588 rows.
`restaurants.json` itself can't change shape. nyc-food, nyc-health-grades, nyc-deals and omakase read it.

## Decision

1. `build` also writes `docs/data/page.json` (`nyceats/pagefile.py`), and only the page reads it. It is the
   same rows as columns, without what the browser can rebuild. `docs/core.js` `unpack` rebuilds them.
2. The packer checks each shortcut on each row. A value the browser would not rebuild exactly is stored
   whole, so a new kind of value from Google costs bytes, not correctness.
3. Coordinates are rounded to 5 decimals, about a metre. Nothing else is lost.
4. `tests/test_pagefile.py` unpacks the published file and compares every field with `restaurants.json`,
   and fails at 1 MB compressed. A data PR that forgets `page.json` fails there too.

## Consequences

- The download is about 0.85 MB. The browser spends some 40 ms more on a desktop unpacking it.
- Splitting the data into a list and details fetched per card would save more, but search reads summaries
  and addresses, so the page would still need most of it.
- A new field needs no change here. A field that is large and can be worked out is worth a shortcut.

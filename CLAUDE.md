# Agent guide

## What this is

A public, static guide to the best sit-down restaurants in the Bronx, Manhattan, Brooklyn and Queens
(tasting menus, prix fixe, omakase, unusual proteins), rated 4.2+ and shown at 4.5+ by default. A Python
package (`nyceats/`) merges three sources into `docs/data/restaurants.json`, which `docs/index.html`
renders on GitHub Pages: the city's inspection data (free), the nyc-restaurants award roster (free,
read-only) and Google Places, grown only inside Google's monthly free allowance.
**Current state: working; site built from the roster only, first live discovery run awaits the owner's OK.**
Read `HANDOFF.md` for what's next and `GLOSSARY.md` for the terms. Decisions: `docs/adr/`.

## Commands (all verified from repo root, 2026-11-09, Windows, Python 3.13, node 24)

```bash
pip install -r requirements.txt                 # requests, pypdf, pytest, tzdata
python -m pytest tests -q                       # ~20s. Expect: 394 passed (node tests skip without node)
python -m nyceats spine                         # NETWORK, free: DOHMH + NTA names -> data/city/ (~15 s)
python -m nyceats seed                          # local, free: nyc-restaurants roster -> data/seed/rw_roster.json
python -m nyceats plan                          # offline: discovery plan vs this month's ledger
python -m nyceats discover -n 20                # dry run: prints what 20 calls would do, sends nothing
python -m nyceats discover --live -n 20         # add --pool details/themed/nearby to run one pool. BILLED SKUs, inside the free cap. Owner OK first, every time
python -m nyceats menus -n 50                   # free, network: read 50 restaurants' own sites -> data/menus.json
python -m nyceats monthly                       # free: spine + seed + dry run of every pool
python -m nyceats monthly --live                # by hand: every pool to its cap, menus, build. Owner OK first, every time
python -m nyceats today                         # offline: what the scheduled refresh on GitHub does today (ADR 0009)
python -m nyceats build                         # offline: -> docs/data/restaurants.json, page.json (its packed copy) + changes.json (openings/closings)
python -m nyceats page                          # offline: repack restaurants.json into page.json only (`build` does it too)
python -m http.server 8771 --directory docs     # view the site; file:// does NOT work (fetch)
python nyceats/google_ledger.py --remote        # free, works in the cloud: this month's Google calls per SKU vs the 950 cap, all four repos
```

`spine` must have run once on a fresh clone: `data/city/dohmh.json` is gitignored (6.5 MB, regenerable).
Set `PYTHONUTF8=1` on Windows when printing names (macrons, accents).

## Architecture map

| File | Role |
|---|---|
| `nyceats/__main__.py` | CLI: spine, seed, plan, discover, build |
| `nyceats/spine.py` | City spine (DOHMH): one row per `camis`; ZIP→borough; `SpineIndex` matches a place to a camis |
| `nyceats/seed.py` | Seed: open, trusted, 4.2+ rows of the nyc-restaurants SQLite (opened `mode=ro`) |
| `nyceats/ledger.py` | Quota ledger: counts every Google call before it is sent; refuses past 950 per SKU per Pacific month |
| `nyceats/google_ledger.py` | The shared Google ledger, byte-identical in omakase, nyc-restaurants and nyc-deals; publishes `~/.nyceats/quota_ledger.json` to branch `quota-ledger` here (needs env `NYC_GOOGLE_LEDGER_TOKEN`) so `--remote` can read it anywhere |
| `nyceats/places_api.py` | Field masks, `sku_for` (bills at the highest field tier), `parse_place`, `Client` |
| `nyceats/plan.py` | Discovery plan: four pools (details, themed, nearby, fill), stable item ids, density grid |
| `nyceats/discover.py` | Dry run / live run; merges results into `data/places.json`; resumes from `data/discovery_state.json` |
| `nyceats/daily.py`, `.github/workflows/refresh.yml` | The refresh GitHub runs and publishes by itself: Mondays, daily while Google is allowed (`GOOGLE_MONTHS`, 30 calls a day per endpoint). Adding a month is the owner's decision (ADR 0009) |
| `nyceats/menus.py` | Menu crawl (ADR 0004): robots.txt, menu-link and PDF finder, evidence sentences + prices → `data/menus.json` |
| `nyceats/changes.py` | Openings and closings (ADR 0007): refresh snapshot `data/changes/YYYY-MM.json`, diff with the last one → feed `docs/data/changes.json`. Run by `build` |
| `nyceats/build.py` | Scope filter (`leave_out_reason`: review floor, dinner types, ADR 0005), category evidence (ADR 0003), neighborhoods, cuisine, awards, score → payload |
| `nyceats/pagefile.py` | Packs `restaurants.json` into `docs/data/page.json`, the only data the page downloads (ADR 0008); `docs/core.js` `unpack` is the other half |
| `nyceats/names.py` | Name similarity (copied from omakase, threshold 0.80), phone, ZIP, building number |
| `docs/index.html`, `app.js` | The page (ported from nyc-restaurants `docs/venues.js`); opens on the award winners (ADR 0006) |
| `tests/fixtures/ask_questions.json`, `tests/test_ask_answer.py` | 30 questions for Ask with the picks expected, over a frozen sample of the guide. Never tie them to live data: the refresh runs all tests before it publishes |
| `docs/changes.html`, `changes.js`, `changes.css` | Openings and closings page, from `data/changes.json`; pure logic tested by `tests/test_changes_page.py` |
| `docs/core.js` | The page's pure logic; tested under node by `tests/test_site_core.py` |
| `docs/family.js` | Badges from the owner's other sites and `#place=<place_id>` links, from nyc-food's `family.json` (its ADR 0003), else nyc-deals' `links.json` and the other indexes. Copied identically from nyc-deals; tested by `tests/test_family_js.py` |
| `docs/vendor/leaflet-1.9.4/`, `docs/data/subway.json` | The map: Leaflet (vendored, loaded on first open) over CARTO tiles (CSP `img-src`), with the MTA subway. Both copied unchanged from nyc-deals; rebuild `subway.json` there (`scripts/build_subway.py`) and copy it |
| `docs/styles.css`, `venues.css`, `data/boroughs.json` | Copied unchanged from nyc-restaurants; `eats.css` adds ours |

## Conventions and gotchas

- **Restaurants are keyed by Google `place_id`.** The seed merges roster rows that share one (25 do, e.g.
  "Babbo" / "Babbo Ristorante e Enoteca") and lists the other names in `also_listed_as`.
- **Never hand-edit generated files:** `docs/data/restaurants.json`, `docs/data/page.json`, `data/places.json`,
  `data/discovery_state.json`, `data/menus.json`, `data/history/*`, `data/changes/*`, `docs/data/changes.json`, `data/seed/rw_roster.json`, `data/city/*`. Never lower a count in
  `data/quota_ledger.json`; code only adds to it.
- **Google costs money.** Only `discover --live`, `monthly --live` and the scheduled `google-today` call Google. Every request goes through `Client`, which
  reserves in the ledger first; there is no other path. Do not add one. Owner OK before every live run; for `google-today` they gave it for January 2027 only.
- **Borough comes from the ZIP** (City spine majority), not from the search rectangle; a ZIP not in the
  spine (NJ, Nassau) is out of scope. **Neighborhood comes from DOHMH `nta`** (ADR 0001), by phone or
  name+building match, else from same-building records when they all agree, else null.
- **Null means unknown.** Unknown hours are not "closed"; Open now says how many it could not judge.
- `build` refuses to shrink the payload by more than 20%; spine refresh refuses a 20% smaller city.
  Those guards catch upstream outages. Don't bypass them to "make it work".
- Frontend: bump `?v=N` on a changed `.js`/`.css` in `index.html`. No `innerHTML` for data; every href
  through `isHttpURL()`; facet counts via `matches(row, exceptKey)`.
- nyc-restaurants and omakase are **read-only** from here (owner rule). Code is shared by copying.
- **Do not read into context:** `docs/data/restaurants.json`, `docs/data/page.json`, `data/places.json`, `data/city/dohmh.json`,
  `data/seed/rw_roster.json`, `docs/data/boroughs.json`, `docs/data/subway.json`, `docs/vendor/`. Use `python -c` one-liners.

## Check your work end to end

Run the `verify` skill first (`node .claude/skills/verify/verify.mjs`, ~3 s, offline): it opens the real pages and uses them. Expect `VERIFY PASSED`. What to build, how it should look and what is worth protecting: `.claude/principles/PRODUCT.md`, `DESIGN.md`, `SECURITY.md`. They are kept out of `docs/` because GitHub Pages publishes that folder.

## Before you finish any task

1. `python -m pytest tests -q` → `394 passed` (more if you added tests). CI runs the same on push and PR.
2. `python -m nyceats build` → exits 0; `restaurants` did not drop unless you meant it (9,588 on 2026-11-10,
   after the November fill searches); check `left_out` and `neighborhood_match` in the printed meta.
3. `git diff --stat` → only files you meant to change. A changed page file has its `?v=` bumped.

## Lessons from past mistakes

When a review finds a mistake that could happen again, the fix PR adds a test for it. If a test can't catch it, the PR adds one line here instead. Keep this list short. Drop a line only when a test would catch the mistake anywhere it could happen again.

- A control that narrows the list must also leave a linked restaurant (`#place=`), or it seems to do nothing (#37).
- A changed page file needs its `?v=` bumped in every page that loads it, or returning visitors run old code with new (#33).
- Leaflet's layers go up to z-index 1000. Anything that must sit above the map needs the map kept in its own stacking context (#42).

## Model routing

Safe for Sonnet: docs; page CSS/copy; adding tests; adding a theme to `plan.THEMES`; running spine, seed,
plan, build and dry runs. Escalate to Opus: anything in `ledger.py` or `places_api.sku_for` (money); the
score (`build.PRIOR`, the mean); `leave_out_reason` (the guide's scope); category evidence (ADR 0003); match logic in `spine.SpineIndex`;
anything contradicting an ADR. A live `discover` run needs the owner's OK whichever model runs it.

## Secrets

The Google key comes from env `GOOGLE_PLACES_KEY`, else `GOOGLE_API_KEY` in the gitignored `config.py`
(copy `config.example.py`), else the same name in omakase's gitignored `scripts/config.py` (read only;
the key every live run so far has used). Never commit, print or paste it; CI fails if one is tracked. The repo is public.

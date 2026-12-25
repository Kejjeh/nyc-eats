# ADR 0009 — The refresh runs on GitHub, a little each day while Google is allowed

- **Date:** 2026-12-25
- **Status:** Accepted (owner, project decision card of 2026-12-25: "Yes, Google for January only")

## Context

The monthly refresh was a scheduled task on the owner's PC. On 2026-12-25 the guide's ratings still dated from
November 9 and 10. The owner chose to move it to GitHub, with Google for January 2027 only, and to be asked
again after January 31.

## Decision

1. `.github/workflows/refresh.yml` refreshes the city records, the award roster, a share of the restaurants'
   own sites and the guide. It publishes to `main` by itself when the tests and the size guards pass, as
   nyc-health-grades and nyc-food do. A pull request nobody opens would leave the site as old as before.
2. **Google only in the months in `daily.GOOGLE_MONTHS`**: `2027-01`. Another month needs the owner's yes.
3. **At most 30 calls a day to each endpoint** (Place Details, Nearby Search, Text Search). The owner sets the
   same number as a daily quota in Google's console, so Google refuses more whoever asks, the PC included.
   31 days of 30 is 930, under the ledger's 950 and Google's free 1,000. That is why it runs daily in
   January and only on Mondays otherwise. The limit is checked before every request and counts failed ones. A
   run belongs to the Pacific day it began on and stops two minutes before that day ends. Before its first call
   it writes the day to `google_day.json` on branch `quota-ledger`, and a later run that day sends nothing. A
   run that fails therefore costs the rest of its day, never extra calls.
4. The key is the Actions secret `GOOGLE_PLACES_KEY`. Only the Google step sees it, and it runs on `main` only.
   Without it nothing is sent and the free part still runs. The step first reads the published shared ledger,
   and sends nothing if it can't.
5. **A site that turns GitHub's machine away keeps its last reading** for 180 days (`menus.keep_reading`), with
   its own date. The PC could read sites that block data centers, and a refusal says nothing about the menu.

## Consequences

- January re-checks about 930 roster restaurants and runs about 930 nearby and 930 text searches. It does not
  re-check all 9,588: most keep their November rating until a search meets them again.
- A mistake in new data can be published without a person having looked. The guards refuse a guide, city file
  or award list that lost a fifth of its rows, and every refresh is one commit that can be reverted.
- The PC task "NYC Eats monthly refresh" must be off, or both write the same files.
- `monthly --live` still works by hand, with the owner's OK for each run.

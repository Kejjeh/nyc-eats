# Glossary

One term, one meaning. Code, docs and the page use these exactly.

- **City spine** — every restaurant the NYC health department (DOHMH) inspected in the last 18 months in
  the four boroughs, one row per `camis`. Free. Source of neighborhoods, ZIP→borough and the grid.
- **camis** — DOHMH's stable restaurant ID.
- **NTA** — Neighborhood Tabulation Area, the city's 2010 neighborhood code on each DOHMH row (`MN17`).
- **Seed** — the open, trusted, 4.2+ rows of the nyc-restaurants award roster, imported read-only.
- **Roster row** — a guide row whose data comes only from the Seed (no Google details yet). `source: roster`.
- **Google details** — hours, price, website, phone, delivery/takeout/reservable from Places. `source: google`.
- **Quota ledger** — `data/quota_ledger.json`: Google calls per SKU per billing month. Code adds before
  each call and refuses past the **cap** (950).
- **SKU** — the Google price line a request bills at, set by its highest field tier.
- **Billing month** — the calendar month in Pacific time (Google's billing clock).
- **Pool** — one stream of planned calls on one SKU: `details`, `themed`, `nearby`.
- **Discovery plan** — every planned call as items with stable ids; finished items are recorded in
  `data/discovery_state.json` and never repeated.
- **Fill search** — a text search for "restaurant", rated 4.2+ (sent as `minRating` 4.0, `plan.SEARCH_MIN_RATING`:
  Google rounds `minRating` up to a step of 0.5), over the square of a nearby
  cell that came back full and whose quarters have not run (`plan.fill_items`). Shares the themed pool's
  text-search cap. Pages on only while a page is full and at least `discover.FILL_MORE_NEW` of it is new.
- **Split cell** — a nearby cell whose search came back full (20 places, the most Google returns) is split
  into four quarter-cells, new plan items (`plan.split_items`); a full quarter splits again, down to 200 m.
- **Health grade** — the city's A/B/C letter from the restaurant's latest graded inspection (DOHMH), shown
  only for a row matched to its own inspection record. N, P and Z are not grades and are not shown.
- **Stale item** — a finished plan item last run 28+ days ago (`discover.REFRESH_DAYS`). Runs after every
  never-run item of its pool, oldest first, so the monthly refresh re-checks the oldest data once the plan
  is done. A failed lookup is not retried.
- **Theme** — a priority search ("tasting menu", "wagyu") whose results get a **category** on the page.
- **Category** — the kind of meal a theme stands for: Tasting menu, Prix fixe, Omakase & chef's counter,
  Fine dining, Unusual proteins. Means Google returned it for that search AND its listing gives evidence
  (ADR 0003: type, a theme word, or price for the expensive themes, where price counts for tasting,
  prix fixe and omakase only if the own site was not read), OR the restaurant's own site names the meal
  (ADR 0004). `category_why` on each row says which.
- **Menu crawl** — `python -m nyceats menus`: reads each restaurant's own website (home page plus up to
  3 menu-looking pages and up to 2 menu PDFs) into `data/menus.json`. Free; obeys robots.txt.
  `--upgrade` re-reads sites read by an older reader (`menus.READER`).
- **Checked on the menu** — the crawl read the site (`status: ok`). A site that could not be read
  (robots, error, JavaScript-only "no text") is *not checked*, never "checked and found nothing".
- **Ask** — the page's plain-English box (`core.parseAsk`): turns "Italian, $$, open past 10, near Union
  Square" into the page's own filters, on the page, free. Words it cannot place are shown as "Not understood".
- **Picks** — up to three places above the list that answer an Ask question (`core.answer`): the best
  scores among the places that fit, one per name, each with the facts asked about and the day its hours
  were checked. Two offers, awards or kinds of meal in one question must both hold ("delivers and takes
  reservations"), unless it says "or"; the list below takes either. None when a word was not understood, the
  question asks more than the data can tell ("halal Thai": each place has one cuisine; "noodles": far more than
  the label), it wants one of two different things ("sushi or omakase"), the address was not found, or nothing fits. A Michelin star counts only from the
  newest guide on file. They go
  when another control changes which places are listed, and are not kept in the address bar.
- **My list** — Saved / Been there marks, kept in the viewer's browser only (`localStorage`).
- **Freshness** — "New to the guide" (not in last month's snapshot) and "Rising" (rating up 0.1+ on 10+ new
  reviews), from `data/history/YYYY-MM.json`, which `build` writes each run. The first month flags nothing.
- **Opening** — a guide restaurant whose first pre-permit (operational) city inspection is within the last
  year (`spine.fetch_openings`, `changes.OPENING_DAYS`). Dated by the city, never by Google (ADR 0007).
- **Closing / Reopening** — a guide-worthy place whose Google `business_status` changed between two
  refresh snapshots (`data/changes/YYYY-MM.json`). Logged in `docs/data/changes.json` for a year (ADR 0007).
- **Refresh snapshot** — `data/changes/YYYY-MM.json`, written by `build`, keyed by the month of the newest
  Google record (not the build's month), so rebuilding the same data is idempotent.
- **Score** — the rating shrunk toward the guide's mean by `PRIOR` (150) reviews; the default sort.
- **In scope** — passes `build.leave_out_reason`: four boroughs, operational, rated 4.2+, 20+ reviews
  (`MIN_REVIEWS`), sit-down. A deli, sandwich shop, cafe or wine bar counts as sit-down when Google says
  dine-in and serves dinner (`DINNER_TYPES`, ADR 0005).
- **Award winners / Everything** — the page's two scopes (ADR 0006). It opens on **Award winners**
  (a Michelin, James Beard or NYT honor); **Everything** is the whole guide. Ask and presets use Everything.

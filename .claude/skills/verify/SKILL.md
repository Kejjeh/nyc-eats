---
name: verify
description: Prove that a change to the NYC Eats pages works in the running page, end to end. Use after any change to docs/ (html, js, css, data) or to what nyceats/build.py or changes.py writes, before opening or merging a PR, when reviewing someone else's PR, and whenever you are about to say that the page works.
---

# Verify NYC Eats

`tests/` checks the page's logic with a stand-in for the page. A renamed element, a wrong script name or a list in the wrong order can pass all of it. This loads the real pages.

## 1. Use the pages offline (about 3 seconds)

```bash
node .claude/skills/verify/verify.mjs
```

It packs eight invented restaurants with the real `python -m nyceats page`, in a scratch copy, and boots the real `index.html` and `changes.html` on the result, on a Friday at 7:30 PM in New York. It sorts, searches, ticks every filter and checks its count, looks up an address, asks a question in words, saves a place, comes back later, opens the map, follows a link from the openings page, and sees what a failed load says. Then it opens the page on the committed `docs/data/page.json`, checks that this file still says the same as `docs/data/restaurants.json`, and that every row has the fields the page reads.

Pass: the last line is `VERIFY PASSED`. Exit 2 means jsdom or Python is missing; the message says how to get it, jsdom always outside the repo.

When it fails, decide which of the two is wrong before editing either:

- **The page:** fix it.
- **The expectation,** because behaviour was meant to change: work the new answer out by hand from the rows in `world.mjs`. Never copy what the page printed.

If your change adds a control, a field or an outside address, add it to `world.mjs` and `verify.mjs` in the same PR. An address the world doesn't know, or that the page's own policy blocks, fails the run and is named.

`.claude/` is in `.gitignore`. These files are tracked, so edits show up as usual, but a new file here needs `git add -f`.

## 2. Run the tests

`python -m pytest tests -q`. If you touched the build, also `python -m nyceats build` (needs `spine` once on a fresh clone) and read the printed counts.

## 3. Look at it, for anything visible

Step 1 has no layout engine. It cannot see CSS, overlap, the sticky bar, map tiles or the Google map. For a change to markup or styles, open the page in whatever real browser this session has.

- `python -m http.server 8771 --directory docs`, then `http://localhost:8771/`. Opening the file directly does not work.
- Look at a desktop width and at 375 px, in light and dark, with the filter panel open and with the map open.
- The badges from the other sites only work on the live site. The Google map may too.

## 4. Report

Say which steps ran, on which commit, and paste the last lines of step 1. Name anything you didn't check, such as "no real browser here, so layout is unchecked". A step you skipped is not a pass.

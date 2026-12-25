# Design principles

How NYC Eats should look and behave. The first lines of `docs/styles.css` hold the reasons for the shared look.

Lines marked **(inferred)** were read from the code, not from anything the owner wrote. Owner: correct or delete them.

## Principles

1. **List first, map second.** The list is the page. The map is one press away and loads only when opened.
2. **One control bar for everything.** Ask, search, sort, rating, open now and near all sit above the list and work together. **(inferred)**
3. **A count is a promise.** The number beside a filter is how many places you get by ticking it, with your choices in the other groups still on.
4. **A filter you can't see is a bug.** What narrows the list shows as a chip, a status line or its own control, with a way to take it off.
5. **An empty list explains itself.** It says what was asked, and whether the places are under Everything, have unknown hours, or are simply not there.
6. **Never stuck.** A linked restaurant shows alone only until the visitor touches a control that narrows the list.
7. **The address bar holds the view.** Any view can be bookmarked or sent to a friend. Saved marks are the exception: they stay in the browser.
8. **Extras may fail quietly, the guide may not.** Without the badges or the subway the page still works. If the guide itself fails to load, the page says so.

## Look

- Paper and petrol teal. Red marks places closed for good, Michelin honors and the address you searched near. Green marks open now, new openings, and category and Restaurant Week tags. Neither is decoration.
- State shows in form and words, not colour alone.
- System fonts only, so nothing flashes while loading.
- Light and dark both work, and the visitor's own choice beats the device's.

## Always

- Build elements and set text. Never build HTML from data.
- Buttons are real buttons with `aria-pressed`. Counts and lookups are announced.
- After a tick, focus goes back to the same box. Every box has its own id.
- Every time is New York time, wherever the phone is.
- No framework, no build step, no CDN. Leaflet is kept in the repo.
- Raise `?v=N` on every page that loads a changed script or stylesheet.
- `styles.css`, `venues.css`, `family.js` and the Google map files are copies shared with other sites. Change them at the source, not only here.

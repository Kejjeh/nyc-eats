/* nyc-eats — the guide page.
 *
 * Ported from nyc-restaurants docs/venues.js (the award roster page): the same
 * shape — STATE, FACETS, the URL hash as state, facet counts computed with
 * matches(row, exceptFacet), el() + textContent and never innerHTML for data,
 * every href through isHttpURL(). The comments there explain why each of those
 * rules exists; they are not repeated here. Pure logic lives in core.js.
 */
'use strict';

const { fold, isHttpURL, isOpenAt, nycNow, weightedRating, distanceMi, priceLabel, deliveryLinks,
        awardKind, parseAsk, answer, pickReason, hoursChecked, newestGuide, inScope, subwayLayer, SUBWAY_CHOICES, mapFit, MAP_ENGINES, NYC_BOUNDS, unpack } = window.EATS;

const DATA_URL = 'data/page.json';   // data/restaurants.json, packed for the download (core.js unpack)
const SUBWAY_URL = 'data/subway.json';   // copied from nyc-deals (scripts/build_subway.py, MTA GTFS)
const LEAFLET = 'vendor/leaflet-1.9.4/';
const GEOSEARCH = 'https://geosearch.planninglabs.nyc/v2/search';
const FETCH_TIMEOUT_MS = 15000;
const PAGE = 100;
const FACET_LIMIT = 14;
const DEFAULT_MIN = 4.5; // ADR 0002: collect 4.2+, show 4.5+ unless asked
const DEFAULT_SORT = 'score';
const DEFAULT_SCOPE = 'awards';  // the page opens on the award winners (issue #4 item 4)

const $ = (sel) => document.querySelector(sel);
const $opt = (sel) => document.querySelector(sel) || el('span');
const el = (tag, cls, text) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
};
const link = (cls, text, href) => {
  const a = el('a', cls, text);
  a.href = href;
  a.rel = 'noreferrer noopener';
  a.target = '_blank';
  return a;
};

const STATE = {
  data: null,
  rows: [],
  byId: new Map(),
  q: '',
  sort: DEFAULT_SORT,
  minRating: DEFAULT_MIN,
  openNow: false,
  openAt: null,    // minute of the day (NYC), from Ask: "open past 10"
  near: null,      // { lat, lng, label }
  radius: 1,       // miles; 0 = any
  filters: new Map(),
  scope: DEFAULT_SCOPE,  // 'awards' | 'all'
  shown: PAGE,
  view: 'list',
  pinned: null,
  place: null,     // a Google place_id from a #place= link on another of the owner's sites (family.js)
};
/* What the owner's other sites say about each restaurant (nyc-deals' links.json), or null. */
let FAMILY = null;
let PRIOR = 150;
let RATING_MEAN = 4.5;

/* ---------- derived fields ---------------------------------------------- */

const score = (r) => weightedRating(r.rating, r.reviews, PRIOR, RATING_MEAN);
const dist = (r) => (STATE.near ? distanceMi(STATE.near.lat, STATE.near.lng, r.lat, r.lng) : null);
function openState(r) {
  const now = nycNow();
  return isOpenAt(r.hours, now.day, now.minute);
}
/* Open at a clock time tonight. Before 5 AM means after midnight, so tomorrow's day. */
function openAtState(r, minute) {
  const now = nycNow();
  // Asked at half past midnight, "open past 2" is still this night.
  return isOpenAt(r.hours, minute < 300 && now.minute >= 300 ? (now.day + 1) % 7 : now.day, minute);
}
const clockLabel = (m) => {
  const h = Math.floor(m / 60) % 24, mm = String(m % 60).padStart(2, '0');
  return `${h % 12 || 12}:${mm} ${h < 12 ? 'AM' : 'PM'}`;
};

/* My list: saved and been-there marks, kept in this browser only (no account, nothing sent). */
const MARKS_KEY = 'eats-marks';
const MARK_LABEL = { saved: 'Saved', been: 'Been there' };
let MARKS = {};
try { MARKS = JSON.parse(localStorage.getItem(MARKS_KEY) || '{}') || {}; } catch { MARKS = {}; }
function toggleMark(id, kind) {
  const set = new Set(MARKS[id] || []);
  if (set.has(kind)) set.delete(kind); else set.add(kind);
  if (set.size) MARKS[id] = [...set]; else delete MARKS[id];
  try { localStorage.setItem(MARKS_KEY, JSON.stringify(MARKS)); } catch { /* private mode: kept for this visit */ }
}
const neighborhoodOf = (r) => r.neighborhood
  || (r.neighborhood_rw ? `${r.neighborhood_rw} (unverified)` : null);

/* ---------- facets ------------------------------------------------------ */

const FACETS = [
  { key: 'mine', label: 'My list', get: (r) => (MARKS[r.id] || []).map((k) => MARK_LABEL[k]).filter(Boolean) },
  { key: 'fresh', label: "What's new", get: (r) => (r.fresh ? [r.fresh] : []) },
  { key: 'category', label: 'Kind of meal',
    get: (r) => [...r.categories, ...(r.restaurant_week ? ['Restaurant Week'] : [])] },
  { key: 'borough', label: 'Borough', get: (r) => (r.borough ? [r.borough] : []) },
  { key: 'neighborhood', label: 'Neighborhood', get: (r) => [neighborhoodOf(r)].filter(Boolean) },
  { key: 'cuisine', label: 'Cuisine', get: (r) => (r.cuisine ? [r.cuisine] : []) },
  { key: 'price', label: 'Price', get: (r) => [priceLabel(r.price)].filter(Boolean) },
  { key: 'grade', label: 'Health grade', get: (r) => (r.grade ? [`Grade ${r.grade.letter}`] : []) },
  { key: 'award', label: 'Awards', get: (r) => [...new Set(r.awards.map(awardKind))] },
  { key: 'offers', label: 'Offers',
    get: (r) => [r.delivery === true && 'Delivery', r.takeout === true && 'Takeout',
                 r.reservable === true && 'Takes reservations'].filter(Boolean) },
];
const FACET_BY_KEY = new Map(FACETS.map((f) => [f.key, f]));

const PRESETS = [
  { label: 'Tasting menus', apply: () => setFilter('category', ['Tasting menu']) },
  { label: 'Prix fixe', apply: () => setFilter('category', ['Prix fixe', 'Restaurant Week']) },
  { label: 'Omakase', apply: () => setFilter('category', ["Omakase & chef's counter"]) },
  { label: 'Unusual proteins', apply: () => setFilter('category', ['Unusual proteins']) },
  { label: 'Michelin starred', apply: () => setFilter('award', ['Michelin ★', 'Michelin ★★', 'Michelin ★★★']) },
  { label: 'Bronx', apply: () => setFilter('borough', ['Bronx']) },
  { label: 'Delivers', apply: () => setFilter('offers', ['Delivery']) },
];

/* A #place= link shows its one restaurant until the visitor asks for something else. Every control
   that narrows the list calls this; without it they all looked broken, because matches() lets
   nothing else apply while a linked restaurant is showing. */
function leavePlace() { STATE.place = null; }

/* A preset, like Ask, is a fresh question about the whole guide, so it searches Everything:
   only 6 of the Bronx's restaurants hold an award. */
function setFilter(key, values) {
  leavePlace();
  STATE.filters.clear();
  STATE.filters.set(key, new Set(values));
  STATE.scope = 'all';
}

/* ---------- the URL is the state ----------------------------------------- */

function viewParams() {
  const p = new URLSearchParams();
  for (const [key, set] of STATE.filters) if (set.size) p.set(key, [...set].join('~'));
  if (STATE.q) p.set('q', $('#q').value.trim());
  if (STATE.sort !== DEFAULT_SORT) p.set('sort', STATE.sort);
  if (STATE.minRating !== DEFAULT_MIN) p.set('min', String(STATE.minRating));
  if (STATE.openNow) p.set('open', '1');
  if (STATE.openAt != null) p.set('openat', String(STATE.openAt));
  if (STATE.near) {
    p.set('near', `${STATE.near.lat.toFixed(5)},${STATE.near.lng.toFixed(5)}`);
    p.set('at', STATE.near.label);
    p.set('r', String(STATE.radius));
  }
  if (STATE.view !== 'list') p.set('view', STATE.view);
  if (STATE.scope !== DEFAULT_SCOPE) p.set('scope', STATE.scope);
  if (STATE.shown > PAGE) p.set('n', String(STATE.shown));
  if (STATE.place) p.set('place', STATE.place);
  return p;
}

function writeHash() {
  const s = viewParams().toString();
  history.replaceState(null, '', s ? `#${s}` : location.pathname + location.search);
}

function knownFacetValues(f) {
  const out = new Set();
  for (const r of STATE.rows) for (const v of f.get(r)) out.add(v);
  return out;
}

function readHash() {
  const raw = location.hash.replace(/^#/, '');
  if (!raw) return;
  const p = new URLSearchParams(raw);
  for (const f of FACETS) {
    const v = p.get(f.key);
    if (!v) continue;
    const known = knownFacetValues(f);
    const set = new Set(v.split('~').filter((x) => known.has(x)));
    if (set.size) STATE.filters.set(f.key, set);
  }
  const q = p.get('q');
  if (q) { STATE.q = fold(q.trim()); $('#q').value = q; }
  const s = p.get('sort');
  if (s && [...$('#sort').options].some((o) => o.value === s)) { STATE.sort = s; $('#sort').value = s; }
  const min = p.get('min');
  if (min && [...$('#minRating').options].some((o) => o.value === min)) {
    STATE.minRating = Number(min); $('#minRating').value = min;
  }
  if (p.get('open') === '1') STATE.openNow = true;
  const oa = Number(p.get('openat'));
  if (p.get('openat') && Number.isInteger(oa) && oa >= 0 && oa < 1440) STATE.openAt = oa;
  const near = /^(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)$/.exec(p.get('near') || '');
  if (near) {
    setNear(Number(near[1]), Number(near[2]), p.get('at') || 'the chosen point');
    const r = p.get('r');
    if (r && [...$('#radius').options].some((o) => o.value === r)) { STATE.radius = Number(r); $('#radius').value = r; }
  }
  if (p.get('view') === 'map') STATE.view = 'map';
  if (p.get('scope') === 'all') STATE.scope = 'all';
  const n = Number(p.get('n'));
  if (Number.isInteger(n) && n > PAGE) STATE.shown = Math.min(n, STATE.rows.length);
  /* Only a restaurant this guide lists; an unknown place_id is ignored, not an empty page. */
  const place = window.Family ? window.Family.placeFromHash(location.hash) : null;
  if (place && STATE.byId.has(place)) { STATE.place = place; STATE.scope = 'all'; }
}

/* ---------- filtering + sorting ----------------------------------------- */

function haystack(r) {
  if (r._hay) return r._hay;
  r._hay = fold([r.name, r.borough, neighborhoodOf(r), r.address, r.cuisine, r.summary,
                 ...(r.also_listed_as || []), ...r.awards, ...r.categories].filter(Boolean).join(' '));
  return r._hay;
}

/* The always-on controls (rating, open now, distance) are tested here too, so a
   facet's count is what clicking it would show under them. */
function matches(r, exceptKey, anyScope = false) {
  /* A #place= link names one restaurant; nothing else applies while it does. A facet's count
     leaves the link out: ticking a box leaves it too, so that is what the box would show. */
  if (STATE.place && !exceptKey) return r.id === STATE.place;
  if (!anyScope && !inScope(r, STATE.scope)) return false;
  if (r.rating == null || r.rating < STATE.minRating) return false;
  if (STATE.q && !haystack(r).includes(STATE.q)) return false;
  if (STATE.openNow && openState(r) !== true) return false;
  if (STATE.openAt != null && openAtState(r, STATE.openAt) !== true) return false;
  if (STATE.near && STATE.radius > 0) {
    const d = dist(r);
    if (d == null || d > STATE.radius) return false;
  }
  for (const [key, chosen] of STATE.filters) {
    if (key === exceptKey) continue;
    if (!FACET_BY_KEY.get(key).get(r).some((m) => chosen.has(m))) return false;
  }
  return true;
}

/* Nulls last in every direction: an unrated or unlocated place is not the worst one. */
const nullsLast = (x, y, cmp) => (x == null && y == null ? 0 : x == null ? 1 : y == null ? -1 : cmp(x, y));
const SORTS = {
  score: (a, b) => nullsLast(score(a), score(b), (x, y) => y - x) || a.name.localeCompare(b.name),
  rating: (a, b) => nullsLast(a.rating, b.rating, (x, y) => y - x) || (b.reviews || 0) - (a.reviews || 0),
  reviews: (a, b) => (b.reviews || 0) - (a.reviews || 0),
  distance: (a, b) => nullsLast(dist(a), dist(b), (x, y) => x - y) || SORTS.score(a, b),
  name: (a, b) => a.name.localeCompare(b.name),
};

/* ---------- rendering --------------------------------------------------- */

const AWARD_CLASS = (badge) => (/^Michelin|^Bib/.test(badge) ? 'michelin' : /^NYT/.test(badge) ? 'nyt' : 'beard');

function renderRow(r) {
  const row = el('article', 'venue');
  const head = el('div', 'venueHead');
  head.append(el('h2', 'venueName', r.name));
  if (r.awards.length) head.append(el('span', `pill honor ${AWARD_CLASS(r.awards[0])}`, r.awards[0]));
  for (const c of r.categories) head.append(el('span', 'pill cat', c));
  if (r.restaurant_week) head.append(el('span', 'pill cat', 'Restaurant Week'));
  const price = priceLabel(r.price);
  if (price) head.append(el('span', 'pill price', price));
  const open = openState(r);
  if (open != null) head.append(el('span', `pill ${open ? 'open' : 'shut'}`, open ? 'Open now' : 'Closed now'));
  if (r.fresh) head.append(el('span', 'pill fresh', r.fresh));
  if (r.grade) head.append(el('span', `pill grade g${r.grade.letter}`, `Grade ${r.grade.letter}`));
  row.append(head);

  const meta = el('p', 'venueMeta');
  meta.append(el('span', 'where', [neighborhoodOf(r), r.borough].filter(Boolean).join(', ')
                                  || r.address || 'location not established'));
  if (r.rating != null) {
    meta.append(el('span', 'rating', `${r.rating.toFixed(1)}★ (${(r.reviews || 0).toLocaleString()})`));
  }
  if (r.cuisine) meta.append(el('span', 'cuisine', r.cuisine));
  const d = dist(r);
  if (d != null) meta.append(el('span', 'dist', d < 0.1 ? 'here' : `${d.toFixed(1)} mi`));
  row.append(meta);

  const links = el('p', 'links');
  if (isHttpURL(r.website)) links.append(link('', 'Website', r.website));
  if (isHttpURL(r.maps_url)) links.append(link('', 'Google Maps', r.maps_url));
  if (r.phone) {
    const tel = el('a', '', r.phone);
    tel.href = `tel:${r.phone.replace(/[^\d+]/g, '')}`;
    links.append(tel);
  }
  /* Only where Google says the place delivers; the links are the apps' own search pages. */
  if (r.delivery === true) {
    links.append(el('span', 'deliv', 'Delivery:'));
    for (const dl of deliveryLinks(r.name)) links.append(link('deliv', dl.label, dl.url));
  }
  if (links.childNodes.length) row.append(links);
  /* The owner's other sites on this restaurant: its Omakase rank, award, Deal (family.js). */
  if (window.Family) {
    const fam = window.Family.badgeRow(window.Family.badgesFor(FAMILY, r.id, ['eats', 'grade'])
      .filter((b) => isHttpURL(b.url)));
    if (fam) row.append(fam);
  }

  const marks = el('p', 'marks');
  for (const kind of ['saved', 'been']) {
    const on = (MARKS[r.id] || []).includes(kind);
    const b = el('button', `markBtn${on ? ' on' : ''}`, on ? (kind === 'saved' ? '★ Saved' : '✓ Been there')
                                                         : (kind === 'saved' ? '☆ Save' : 'Been there?'));
    b.type = 'button';
    b.setAttribute('aria-pressed', String(on));
    b.addEventListener('click', () => { toggleMark(r.id, kind); apply(); });
    marks.append(b);
  }
  row.append(marks);

  const extra = el('details', 'more');
  extra.append(el('summary', null, 'More'));
  if (r.summary) extra.append(el('p', null, r.summary));
  if (r.hours_text && r.hours_text.length) {
    const ul = el('ul');
    for (const h of r.hours_text) ul.append(el('li', null, h));
    extra.append(ul);
  }
  if (r.awards.length) extra.append(el('p', null, `Awards: ${r.awards.join(' · ')}`));
  /* Why each category applies (ADR 0003), quoting the restaurant's own site where it was read. */
  for (const [cat, why] of Object.entries(r.category_why || {})) {
    const said = r.menu && r.menu.says && r.menu.says[cat];
    extra.append(el('p', 'why', said ? `${cat}: the restaurant's site says “${said}”`
                                     : `${cat}: ${why}${why.startsWith('price') ? ' (not checked on a menu)' : ''}`));
  }
  if (r.menu && r.menu.prices && r.menu.prices.length) {
    extra.append(el('p', null, `Menu prices on the restaurant's site: ${r.menu.prices.join(', ')}`));
  }
  if (r.menu) extra.append(el('p', 'checked', `Restaurant's own site read ${r.menu.checked}.`));
  if (r.also_listed_as) extra.append(el('p', null, `Also listed as: ${r.also_listed_as.join(', ')}`));
  if (r.address) extra.append(el('p', null, r.address));
  if (r.grade) extra.append(el('p', null, `NYC health inspection grade ${r.grade.letter}, graded ${r.grade.date}.`));
  extra.append(el('p', 'checked', r.source === 'google'
    ? `Google details checked ${r.checked}.`
    : 'Rating from the nyc-restaurants award roster; Google details (hours, price, delivery) not fetched yet.'));
  row.append(extra);
  return row;
}

function renderFacets() {
  const box = $('#facets');
  box.textContent = '';
  for (const f of FACETS) {
    const counts = new Map();
    for (const r of STATE.rows) {
      if (!matches(r, f.key)) continue;
      for (const v of f.get(r)) counts.set(v, (counts.get(v) || 0) + 1);
    }
    for (const v of (STATE.filters.get(f.key) || [])) if (!counts.has(v)) counts.set(v, 0);
    if (counts.size < 2 && !STATE.filters.has(f.key)) continue;
    const group = el('div', 'facet');
    group.append(el('h3', null, f.label));
    const chosen = STATE.filters.get(f.key);
    const sorted = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const shown = sorted.slice(0, FACET_LIMIT);
    const shownVals = new Set(shown.map(([v]) => v));
    for (const [v, n] of sorted) if (chosen && chosen.has(v) && !shownVals.has(v)) shown.push([v, n]);
    for (const [v, n] of shown) {
      const label = el('label', 'facetOpt');
      const cb = el('input');
      cb.type = 'checkbox';
      cb.id = `f-${f.key}-${encodeURIComponent(v)}`;   // one per value: "$" and "$$" fold to the same word
      cb.checked = Boolean(chosen && chosen.has(v));
      cb.addEventListener('change', () => {
        leavePlace();
        const set = STATE.filters.get(f.key) || new Set();
        if (cb.checked) set.add(v); else set.delete(v);
        if (set.size) STATE.filters.set(f.key, set); else STATE.filters.delete(f.key);
        STATE.shown = PAGE;
        apply();
      });
      label.append(cb, el('span', 'facetName', v), el('span', 'facetN', String(n)));
      group.append(label);
    }
    const hidden = sorted.length - shown.length;
    if (hidden > 0) group.append(el('p', 'facetMore', `+${hidden} more — use the search box`));
    box.append(group);
  }
}

function renderPresets() {
  const box = $('#presets');
  box.textContent = '';
  for (const p of PRESETS) {
    const b = el('button', 'preset', p.label);
    b.type = 'button';
    b.addEventListener('click', () => { p.apply(); STATE.shown = PAGE; apply(); });
    box.append(b);
  }
}

/* The two scope buttons carry live counts, so a filter that finds nothing among the award
   winners still shows how many it finds in Everything. */
function renderScope(any) {
  $('#scopeAwardsN').textContent = any.filter((r) => inScope(r, 'awards')).length.toLocaleString();
  $('#scopeAllN').textContent = any.length.toLocaleString();
  $('#scopeAwards').setAttribute('aria-pressed', String(STATE.scope === 'awards'));
  $('#scopeAll').setAttribute('aria-pressed', String(STATE.scope === 'all'));
}

function renderActive() {
  const box = $('#activeFilters');
  box.textContent = '';
  const chips = [];
  for (const [key, set] of STATE.filters) {
    for (const v of set) chips.push([v, () => { set.delete(v); if (!set.size) STATE.filters.delete(key); }]);
  }
  if (STATE.openAt != null) chips.push([`Open at ${clockLabel(STATE.openAt)}`, () => { STATE.openAt = null; }]);
  if (STATE.place) chips.push(['One restaurant, from a link', () => { STATE.place = null; }]);
  box.hidden = chips.length === 0;
  for (const [label, undo] of chips) {
    const chip = el('button', 'chip', `${label} ✕`);
    chip.type = 'button';
    chip.addEventListener('click', () => { undo(); STATE.shown = PAGE; apply(); });
    box.append(chip);
  }
  $('#filterCount').textContent = String(chips.length);
  $('#filterCount').hidden = chips.length === 0;
  $('#clearBtn').hidden = chips.length === 0;
  $('#openNow').setAttribute('aria-pressed', String(STATE.openNow));
}

/* Say which control emptied the list, not just "nothing matches". */
function emptyMessage(anyScopeCount) {
  const msg = $opt('#emptyMsg');
  const loose = STATE.rows.filter((r) => r.rating != null && r.rating >= STATE.minRating).length;
  const parts = [];
  if (STATE.near && STATE.radius > 0) parts.push(`within ${STATE.radius} mi of ${STATE.near.label}`);
  if (STATE.openNow) parts.push('open right now');
  if (STATE.openAt != null) parts.push(`open at ${clockLabel(STATE.openAt)}`);
  if (STATE.q) parts.push(`matching “${$('#q').value.trim()}”`);
  if (STATE.filters.size) parts.push('with those filters');
  /* Open now can only count places whose hours are known. Say how many it could
     not judge, or an empty list reads as "everything near you is closed". */
  let unknownHours = 0;
  if (STATE.openNow || STATE.openAt != null) {
    const keep = [STATE.openNow, STATE.openAt];
    STATE.openNow = false; STATE.openAt = null;
    unknownHours = STATE.rows.filter((r) => matches(r) && openState(r) == null).length;
    [STATE.openNow, STATE.openAt] = keep;
  }
  const elsewhere = STATE.scope === 'awards' ? anyScopeCount : 0;
  if (elsewhere) {
    msg.textContent = `No award winner rated ${STATE.minRating}+ is ${parts.join(', ') || 'listed'}, `
      + `but ${elsewhere.toLocaleString()} other restaurant${elsewhere === 1 ? ' is' : 's are'}. Press Everything to see ${elsewhere === 1 ? 'it' : 'them'}.`;
    return;
  }
  msg.textContent = `No restaurant rated ${STATE.minRating}+ is ${parts.join(', ') || 'listed'}. `
    + (unknownHours ? `${unknownHours} otherwise matching have no opening hours on file yet, so Open now `
      + 'cannot include them. ' : '')
    + (STATE.minRating > 4.2 ? `Try a lower rating (${loose} are rated ${STATE.minRating}+ city-wide), ` : '')
    + (STATE.near ? 'a wider distance, ' : '') + 'or clear the filters.';
}

function apply() {
  // One pass over the rows ignoring scope; the scope is then a cheap second filter (review of PR #14).
  const any = STATE.rows.filter((r) => matches(r, null, true));
  const hits = any.filter((r) => inScope(r, STATE.scope));
  HITS = hits;
  renderAnswer();
  hits.sort(SORTS[STATE.sort] || SORTS.score);
  const box = $('#rows');
  box.textContent = '';
  if (STATE.view === 'list') {
    for (const r of hits.slice(0, STATE.shown)) box.append(renderRow(r));
  } else {
    renderMap(hits);
  }
  $('#shown').textContent = String(STATE.view === 'list' ? Math.min(STATE.shown, hits.length) : hits.length);
  $('#total').textContent = String(hits.length);
  $('#empty').hidden = hits.length !== 0;
  if (!hits.length) emptyMessage(any.length);
  const more = $('#showMore');
  more.hidden = STATE.view !== 'list' || hits.length <= STATE.shown;
  more.textContent = `Show ${Math.min(PAGE, hits.length - STATE.shown)} more`;
  renderActive();
  renderScope(any);
  const focused = document.activeElement && document.activeElement.id;
  renderFacets();
  if (focused) { const again = document.getElementById(focused); if (again) again.focus(); }
  writeHash();
}

/* ---------- Ask ----------------------------------------------------------- */

/* The question the picks answer, and the view it asked for. The picks go as soon as any control changes
   which places are listed; the order, the map and "Show more" change none of that. */
let ASKED = null;   // { asked, lost, view, drawn }
function viewKey(...without) {
  const p = viewParams();
  for (const k of ['sort', 'view', 'n', ...without]) p.delete(k);
  return p.toString();
}
function setAsked(asked, lost) { ASKED = asked && { asked, lost, view: viewKey(), drawn: false }; }

let HITS = [];      // the places the list shows now, in any order
function renderAnswer() {
  const box = $('#answer');
  if (ASKED && ASKED.view !== viewKey()) ASKED = null;
  if (ASKED && ASKED.drawn) return;   // the same picks: drawing them again would read them out again
  box.textContent = '';
  box.hidden = !ASKED;
  if (!ASKED) return;
  ASKED.drawn = true;
  const { asked, lost } = ASKED;
  // "Near" means near, also while the list shows any distance.
  const close = STATE.near && !STATE.radius ? HITS.filter((r) => { const d = dist(r); return d != null && d <= 1; }) : [...HITS];
  const guide = newestGuide(STATE.rows);
  const { title, picks, note } = answer(asked, close.sort(SORTS.score), { lost, guide, floor: STATE.minRating });
  box.append(el('h2', null, title), el('p', 'answerNote', note));
  if (!picks.length) return;
  const list = el('ol');
  for (const r of picks) {
    const li = el('li');
    const url = [r.website, r.maps_url].find(isHttpURL);
    li.append(url ? link('answerName', r.name, url) : el('span', 'answerName', r.name));
    li.append(el('p', null, pickReason(r, asked, {
      where: [neighborhoodOf(r), r.borough].filter(Boolean).join(', '), miles: dist(r), guide,
      time: asked.openAt != null ? `open at ${clockLabel(asked.openAt)}` : asked.openNow ? 'open now' : null,
    })));
    li.append(el('p', 'checked', `${hoursChecked(r)}.`));
    list.append(li);
  }
  box.append(list);
}

function askVocab() {
  const uniq = (f) => [...new Set(STATE.rows.flatMap((r) => f(r)))].filter(Boolean);
  return { boroughs: uniq((r) => [r.borough]), neighborhoods: uniq((r) => [r.neighborhood]),
           cuisines: uniq((r) => [r.cuisine]), awards: uniq((r) => r.awards.map(awardKind)) };
}

/* Replace the current view with what the question asks for, and say what was understood. */
async function ask(text) {
  if (!text) return;
  const a = parseAsk(text, askVocab());
  STATE.filters.clear();
  STATE.scope = 'all';  // a question is about the whole guide, not only the award winners
  leavePlace();
  STATE.q = ''; $('#q').value = '';
  STATE.openNow = a.openNow;
  STATE.openAt = a.openAt;
  // The rating too: one left from the last question would narrow this answer unsaid.
  STATE.minRating = a.minRating != null ? a.minRating : DEFAULT_MIN;
  $('#minRating').value = String(STATE.minRating);
  for (const [key, values] of Object.entries(a.filters)) {
    const f = FACET_BY_KEY.get(key);
    const known = knownFacetValues(f);
    const set = new Set(values.filter((v) => known.has(v)));
    if (set.size) STATE.filters.set(key, set);
  }
  const said = [...a.understood];
  if (a.openNow) said.push('open now');
  if (a.openAt != null) said.push(`open at ${clockLabel(a.openAt)}`);
  if (a.minRating != null) said.push(`rated ${a.minRating}+`);
  const say = (list, note = '') => {
    $('#askStatus').textContent = (list.length ? `Showing: ${list.join(' · ')}.` : 'No filters recognised.')
      + note + (a.ignored.length ? ` Not understood: ${a.ignored.join(', ')}.` : '');
  };
  say(a.near ? [...said, `near “${a.near}”`] : said);
  STATE.shown = PAGE;
  /* Show the rest of the answer now, without the last question's address: the lookup may fail, and
     then the list must still be the one the status line describes. */
  clearNear();
  setAsked(a.near ? null : a);   // with an address, the picks wait for it
  apply();
  if (!a.near) return;
  const before = viewKey();
  $('#near').value = a.near;
  const found = await geocode(a.near);
  if (found == null) return;
  if (!found) say(said, ` “${a.near}” could not be looked up, so distance is not counted.`);
  if (viewKey('near', 'at', 'r') !== before) return;   // a control was used meanwhile: another question
  setAsked(a, found ? null : a.near);
  renderAnswer();
}

/* ---------- near an address --------------------------------------------- */

function setNear(lat, lng, label) {
  STATE.near = { lat, lng, label };
  $('#nearClear').hidden = false;
  $('#nearStatus').textContent = `Near ${label}.`;
  if (STATE.sort === DEFAULT_SORT) { STATE.sort = 'distance'; $('#sort').value = 'distance'; }
}

/* Only the latest address request may move the list: a slow answer to an earlier one is dropped. */
let LOOKUP = 0;

function clearNear() {
  LOOKUP += 1;
  STATE.near = null;
  $('#near').value = '';
  $('#nearClear').hidden = true;
  $('#nearStatus').textContent = '';
  if (STATE.sort === 'distance') { STATE.sort = DEFAULT_SORT; $('#sort').value = DEFAULT_SORT; }
}

async function timedFetch(url) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), FETCH_TIMEOUT_MS);
  try {
    const res = await fetch(url, { cache: 'no-cache', signal: ctl.signal });
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

/* True when the list moved to the address, false when the lookup failed, null when a later
   request replaced this one. */
async function geocode(text) {
  const mine = ++LOOKUP;
  $('#nearStatus').textContent = `Looking up “${text}”…`;
  try {
    const j = await timedFetch(`${GEOSEARCH}?size=1&text=${encodeURIComponent(text)}`);
    if (mine !== LOOKUP) return null;
    const f = j.features && j.features[0];
    if (!f) { $('#nearStatus').textContent = `NYC GeoSearch found nothing for “${text}”.`; return false; }
    const [lng, lat] = f.geometry.coordinates;
    leavePlace();
    setNear(lat, lng, (f.properties && f.properties.label) || text);
    STATE.shown = PAGE;
    apply();
    return true;
  } catch (err) {
    if (mine !== LOOKUP) return null;
    $('#nearStatus').textContent = `Address lookup failed (${err.name === 'AbortError' ? 'no answer in 15 s' : err.message}).`;
    return false;
  }
}

/* ---------- map (Leaflet + OpenStreetMap tiles + MTA subway, or Google's in an iframe; loaded on first open) -- */

const SUBWAY_KEY = 'nyc-eats.subway';
const ENGINE_KEY = 'nyc-eats.map';
let MAP = null;
let MAP_LOADING = false;
let ENGINE = 'free';
try { if (MAP_ENGINES.includes(localStorage.getItem(ENGINE_KEY))) ENGINE = localStorage.getItem(ENGINE_KEY); } catch (e) { /* defaults */ }
const shows = (engine) => ENGINE === engine || ENGINE === 'both';
const GMAP = { started: false, ready: false, last: null, rows: [] };

function loadScript(src) {
  return new Promise((ok, fail) => {
    const tag = document.createElement('script');
    tag.src = src; tag.onload = ok; tag.onerror = () => fail(new Error('could not load the map library'));
    document.head.append(tag);
  });
}

function isDark() {
  const t = document.documentElement.dataset.theme;
  return t ? t === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
}

function cssVar(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

function buildMap(subway) {
  const L = window.L;
  const m = L.map('mapWrap', { preferCanvas: true }).fitBounds(NYC_BOUNDS);
  // Leaflet's default credit carries a flag drawn as an SVG, which this page's old map styles (.mapWrap svg,
  // venues.css) blew up to fill the map. The credit stays; the flag goes.
  m.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
  m.createPane('subway').style.zIndex = 350;   // under the restaurants (overlayPane is 400)
  // OpenStreetMap's own tiles: free, no key, for light use with the attribution shown (CARTO's began
  // asking for a key in 2026). Their policy wants the site's address as Referer, and this page sends
  // none by default (meta referrer), so the tiles ask for the origin only.
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors · Subway: MTA',
  }).addTo(m);
  let choice = 'all';
  try { const saved = localStorage.getItem(SUBWAY_KEY); if (saved in SUBWAY_CHOICES) choice = saved; } catch (e) { /* defaults */ }
  const map = { L, m, subway, choice, subwayLayer: L.layerGroup().addTo(m), dots: L.layerGroup().addTo(m),
                drawn: null, fitKey: null };
  m.on('zoomend', () => drawSubway(map));
  return map;
}

function drawSubway(map) {
  const { L, m } = map;
  const close = m.getZoom() >= 13;
  const key = `${map.choice}|${close}`;
  if (map.drawn === key) return;
  map.drawn = key;
  map.subwayLayer.clearLayers();
  const { lines, stations } = subwayLayer(map.subway, map.choice);
  for (const l of lines) {
    L.polyline(l.path, { pane: 'subway', color: l.color, weight: 3, opacity: 0.85, interactive: false }).addTo(map.subwayLayer);
  }
  if (!close) return;   // stations only once their names can be read
  for (const s of stations) {
    const tip = el('span', null, `${s.name} · ${s.label}`);
    L.circleMarker([s.lat, s.lng], { pane: 'subway', radius: 3.5, color: '#1d1b17', weight: 1.5, fillColor: '#fff', fillOpacity: 1 })
      .bindTooltip(tip, { direction: 'top', offset: [0, -4] }).addTo(map.subwayLayer);
  }
}

/* A clicked dot opens its listing card over the map (either map). */
function showDetail(r) {
  STATE.pinned = r.id;
  const box = $('#mapDetail');
  box.textContent = '';
  box.append(renderRow(r));
  $('#mapCard').hidden = false;
  $('#mapCard').scrollTop = 0;
}

function hideDetail() {
  STATE.pinned = null;
  $('#mapDetail').textContent = '';
  $('#mapCard').hidden = true;
}

/* Google's map: google-map.html in an iframe (same file as nyc-deals'). It says when it is ready and
   which dot was clicked; this page sends it what to draw. */
function startGoogle() {
  if (GMAP.started) return;
  GMAP.started = true;
  addEventListener('message', (e) => {
    if (e.origin !== location.origin || e.source !== $('#gmap').contentWindow || !e.data) return;
    const msg = e.data;
    if (msg.type === 'gmap:ready') { GMAP.ready = true; if (GMAP.last) $('#gmap').contentWindow.postMessage(GMAP.last, location.origin); }
    if (msg.type === 'gmap:status') $('#mapGaps').textContent = msg.text;
    if (msg.type === 'gmap:click' && GMAP.rows[msg.id]) showDetail(GMAP.rows[msg.id]);
  });
  $('#gmap').src = 'google-map.html?v=4';
}

function drawGoogle(placed, fit, color) {
  startGoogle();
  const { lines, stations } = subwayLayer(MAP.subway, MAP.choice);
  GMAP.rows = placed;
  GMAP.last = {
    type: 'gmap:show', subwayKey: MAP.choice, lines, stations, fit,
    me: STATE.near ? { lat: STATE.near.lat, lng: STATE.near.lng, color: cssVar('--crit') || '#c0392b' } : null,
    dots: placed.map((r, id) => ({ id, lat: r.lat, lng: r.lng, title: `${r.name} — ${r.rating.toFixed(1)}★`,
                                   color: color[r.source] || color.roster, size: 5 })),
  };
  if (GMAP.ready) $('#gmap').contentWindow.postMessage(GMAP.last, location.origin);
}

function renderMap(hits) {
  if (!MAP) return;
  const { L, m } = MAP;
  $('#mapWrap').hidden = !shows('free');
  $('#gmap').hidden = !shows('google');
  $('#maps').classList.toggle('both', ENGINE === 'both');
  for (const b of document.querySelectorAll('[data-engine]')) b.setAttribute('aria-pressed', String(b.dataset.engine === ENGINE));
  m.invalidateSize();
  drawSubway(MAP);
  MAP.dots.clearLayers();
  const color = { google: cssVar('--accent') || '#0d6a5f', roster: cssVar('--ink-3') || '#777' };
  const edge = cssVar('--surface') || '#fff';
  let placed = 0;
  const pts = [];
  const located = [];
  for (const r of [...hits].reverse()) {   // best last, so it draws on top
    if (r.lat == null || r.lng == null) continue;
    placed += 1;
    pts.push([r.lat, r.lng]);
    located.push(r);
    if (!shows('free')) continue;
    L.circleMarker([r.lat, r.lng], { radius: 5, weight: 1, color: edge, fillColor: color[r.source] || color.roster, fillOpacity: 0.9 })
      .bindTooltip(el('span', null, `${r.name} — ${r.rating.toFixed(1)}★`), { direction: 'top', offset: [0, -4] })
      .on('click', () => showDetail(r))
      .addTo(MAP.dots);
  }
  if (STATE.near && shows('free')) {
    L.circleMarker([STATE.near.lat, STATE.near.lng], { radius: 7, weight: 2, color: edge, fillColor: cssVar('--crit') || '#c0392b', fillOpacity: 1, interactive: false })
      .addTo(MAP.dots);
  }
  if (STATE.pinned && !hits.some((r) => r.id === STATE.pinned)) {
    hideDetail();
  }
  // Refit when the place asked about changes (an address, a linked restaurant), not on every filter tweak.
  const fitKey = STATE.near ? `near ${STATE.near.lat},${STATE.near.lng},${STATE.radius}` : `place ${STATE.place || ''}`;
  const fit = Object.assign({ key: fitKey }, mapFit(pts, STATE.near, STATE.place));
  if (shows('google')) drawGoogle(located, fit, color);
  if (shows('free') && fitKey !== MAP.fitKey) {
    MAP.fitKey = fitKey;
    if (fit.center) m.setView(fit.center, fit.zoom);
    else m.fitBounds(fit.bounds, STATE.place ? { padding: [24, 24], maxZoom: 16 } : {});
  }
  const off = hits.length - placed;
  $('#mapGaps').textContent = !hits.length ? '' : off
    ? `${placed.toLocaleString()} of the ${hits.length.toLocaleString()} shown are on the map; ${off} have no location.`
    : `All ${placed.toLocaleString()} shown are on the map. Tap a dot for its details; zoom in for subway stations.`;
}

function setView(view) {
  STATE.view = view;
  $('#viewList').setAttribute('aria-pressed', String(view === 'list'));
  $('#viewMap').setAttribute('aria-pressed', String(view === 'map'));
  $('#rows').hidden = view !== 'list';
  $('#mapView').hidden = view === 'list';
  if (view === 'list' || MAP) { apply(); return; }
  if (MAP_LOADING) return;
  MAP_LOADING = true;
  $('#mapGaps').textContent = 'Loading the map…';
  const css = document.createElement('link');
  css.rel = 'stylesheet'; css.href = LEAFLET + 'leaflet.css';
  document.head.append(css);
  // The subway is extra: without it the map still shows every restaurant.
  const subway = timedFetch(SUBWAY_URL).catch(() => null);
  Promise.all([loadScript(LEAFLET + 'leaflet.js'), subway]).then(([, sub]) => {
    MAP = buildMap(sub);
    $('#subwayChoice').value = MAP.choice;
    apply();
  }).catch((err) => {
    $('#mapGaps').textContent = `Could not load the map (${err.message}). The list view has everything.`;
  }).finally(() => { MAP_LOADING = false; });
}

/* ---------- boot -------------------------------------------------------- */

function renderCoverage() {
  const m = STATE.data.meta;
  const box = $opt('#coverage');
  box.hidden = false;
  box.textContent = '';
  const p = el('p');
  p.append(el('strong', null, `${m.restaurants.toLocaleString()} restaurants rated ${m.min_rating}+`));
  p.append(document.createTextNode(
    ` across ${Object.entries(m.by_borough).map(([b, n]) => `${b} ${n}`).join(', ')}. `
    + `${m.with_google_details.toLocaleString()} have full Google details (hours, price, delivery); `
    + 'the rest come from the award roster and fill in as the monthly free Google allowance reaches them.'));
  const awarded = STATE.rows.filter((r) => inScope(r, 'awards')).length;
  p.append(document.createTextNode(` The list opens on the ${awarded.toLocaleString()} that hold a Michelin, `
    + 'James Beard or New York Times honor; press Everything for all of them. Ask and the quick views search '
    + 'everything.'));
  box.append(p);
}

function wire() {
  const q = $('#q');
  q.addEventListener('input', () => { leavePlace(); STATE.q = fold(q.value.trim()); STATE.shown = PAGE; apply(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === '/' && !/^(INPUT|SELECT|TEXTAREA)$/.test(document.activeElement.tagName)) {
      e.preventDefault();
      q.focus();
    }
  });
  $('#sort').addEventListener('change', (e) => { STATE.sort = e.target.value; apply(); });
  $('#minRating').addEventListener('change', (e) => { leavePlace(); STATE.minRating = Number(e.target.value); STATE.shown = PAGE; apply(); });
  $('#openNow').addEventListener('click', () => { leavePlace(); STATE.openNow = !STATE.openNow; STATE.shown = PAGE; apply(); });
  $('#radius').addEventListener('change', (e) => { if (STATE.near) leavePlace(); STATE.radius = Number(e.target.value); STATE.shown = PAGE; apply(); });
  $('#nearForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const text = $('#near').value.trim();
    if (text) geocode(text);
  });
  $('#hereBtn').addEventListener('click', () => {
    if (!navigator.geolocation) { $('#nearStatus').textContent = 'This browser cannot share its location.'; return; }
    $('#nearStatus').textContent = 'Finding you…';
    const mine = ++LOOKUP;
    navigator.geolocation.getCurrentPosition(
      (pos) => { if (mine !== LOOKUP) return; leavePlace(); setNear(pos.coords.latitude, pos.coords.longitude, 'your location'); STATE.shown = PAGE; apply(); },
      (err) => { if (mine === LOOKUP) $('#nearStatus').textContent = `Location unavailable (${err.message}).`; },
      { timeout: FETCH_TIMEOUT_MS, maximumAge: 300000 });
  });
  $('#nearClear').addEventListener('click', () => { clearNear(); apply(); });
  $('#askForm').addEventListener('submit', (e) => { e.preventDefault(); ask($('#ask').value.trim()); });
  $('#filterBtn').addEventListener('click', () => {
    const panel = $('#panel');
    panel.hidden = !panel.hidden;
    $('#filterBtn').setAttribute('aria-expanded', String(!panel.hidden));
  });
  $('#showMore').addEventListener('click', () => { STATE.shown += PAGE; apply(); });
  $('#scopeAwards').addEventListener('click', () => { leavePlace(); STATE.scope = 'awards'; STATE.shown = PAGE; apply(); });
  $('#scopeAll').addEventListener('click', () => { leavePlace(); STATE.scope = 'all'; STATE.shown = PAGE; apply(); });
  $('#viewList').addEventListener('click', () => setView('list'));
  $('#viewMap').addEventListener('click', () => setView('map'));
  $('#mapCardClose').addEventListener('click', hideDetail);
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('#mapCard').hidden) hideDetail(); });
  $('#subwayChoice').addEventListener('change', (e) => {
    if (!MAP) return;
    MAP.choice = e.target.value;
    try { localStorage.setItem(SUBWAY_KEY, MAP.choice); } catch (err) { /* fine */ }
    MAP.drawn = null;
    drawSubway(MAP);
    if (GMAP.started) apply();
  });
  for (const b of document.querySelectorAll('[data-engine]')) {
    b.addEventListener('click', () => {
      ENGINE = b.dataset.engine;
      try { localStorage.setItem(ENGINE_KEY, ENGINE); } catch (err) { /* fine */ }
      if (MAP) MAP.fitKey = null;   // a map shown again looks at the current selection
      apply();
    });
  }
  for (const id of ['#clearBtn', '#clearBtn2']) {
    $(id).addEventListener('click', () => {
      STATE.filters.clear();
      STATE.q = '';
      $('#q').value = '';
      STATE.openNow = false;
      STATE.openAt = null;
      STATE.place = null;
      $opt('#askStatus').textContent = '';
      STATE.shown = PAGE;
      apply();
    });
  }
  addEventListener('hashchange', () => {
    STATE.filters.clear();
    STATE.q = ''; $('#q').value = '';
    STATE.sort = DEFAULT_SORT; $('#sort').value = DEFAULT_SORT;
    STATE.minRating = DEFAULT_MIN; $('#minRating').value = String(DEFAULT_MIN);
    STATE.openNow = false;
    STATE.openAt = null;
    clearNear();
    STATE.radius = 1; $('#radius').value = '1';
    STATE.shown = PAGE;
    STATE.view = 'list';
    STATE.scope = DEFAULT_SCOPE;
    STATE.place = null;
    readHash();
    setView(STATE.view);
  });
  const toTop = $('#toTop');
  toTop.addEventListener('click', () => window.scrollTo({ top: 0 }));

  /* Phones pin only the header's last row (eats.css): the rows above it slide off as you scroll. */
  const controls = $('.controls'), pinRow = $('#pinRow');
  const measure = () => controls.style.setProperty('--above', `${pinRow.offsetTop}px`);
  new ResizeObserver(measure).observe(controls);
  measure();
  // Tabbing back into a row that has slid off: nothing else can bring it into view.
  controls.addEventListener('focusin', (ev) => {
    if (ev.target.getBoundingClientRect().bottom <= 0) window.scrollTo({ top: 0 });
  });
  window.addEventListener('scroll', () => { toTop.hidden = window.scrollY < 800; }, { passive: true });
  let saved = null;
  try { saved = localStorage.getItem('eats-theme'); } catch { /* private mode */ }
  if (saved) document.documentElement.dataset.theme = saved;
  $('#themeToggle').addEventListener('click', () => {
    const cur = document.documentElement.dataset.theme
      || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
    const next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('eats-theme', next); } catch { /* private mode */ }
  });
}

async function boot() {
  $('#rows').append(el('p', 'empty', 'Loading the guide…'));
  let payload;
  try {
    payload = unpack(await timedFetch(DATA_URL));
  } catch (err) {
    $('#rows').textContent = '';
    $('#rows').append(el('p', 'empty', `Could not load the guide (${err.name === 'AbortError'
      ? 'no answer within fifteen seconds' : err.message}). The data file is docs/data/page.json.`));
    return;
  }
  STATE.data = payload;
  STATE.rows = payload.restaurants;
  for (const r of STATE.rows) STATE.byId.set(r.id, r);
  if (payload.meta.prior) PRIOR = payload.meta.prior;
  if (payload.meta.rating_mean != null) RATING_MEAN = payload.meta.rating_mean;
  $opt('#rosterCount').textContent = `${payload.meta.restaurants.toLocaleString()} restaurants`;
  $opt('#footProvenance').textContent = `Built ${payload.meta.generated_at.slice(0, 10)} from Google Places, `
    + 'the nyc-restaurants award roster (Michelin, James Beard, NYT, Restaurant Week) and NYC health-inspection '
    + 'records. Source: github.com/Kejjeh/nyc-eats.';
  renderCoverage();
  renderPresets();
  wire();
  readHash();
  if (STATE.view === 'map') setView('map'); else apply();
  /* Extra, never required: the page is complete without it. Redraw once it arrives. */
  if (window.Family) {
    window.Family.loadLinks().then((links) => { FAMILY = links; if (links && STATE.view === 'list') apply(); });
  }
}

boot();

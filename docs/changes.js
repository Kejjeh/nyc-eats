/* nyc-eats — the openings and closings page (changes.html), from data/changes.json.
 *
 * Same rules as app.js: el() + textContent, never innerHTML for data; every href through
 * isHttpURL(). Pure logic is on CHANGES (sections, dates, the borough filter) so
 * tests/test_changes_page.py can run it under node without a DOM.
 */
'use strict';

(function (root) {
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const BOROUGHS = ['Bronx', 'Brooklyn', 'Manhattan', 'Queens'];

  /** "2026-11-09" -> "Nov 9, 2026"; "2026-11" -> "November 2026"; null stays null (unknown). */
  function niceDate(d) {
    if (!d) return null;
    const m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(d);
    if (!m) return d;
    const mon = Number(m[2]) - 1;
    if (!m[3]) return `${new Date(Date.UTC(+m[1], mon, 1)).toLocaleString('en-US', { month: 'long', timeZone: 'UTC' })} ${m[1]}`;
    return `${MONTHS[mon]} ${Number(m[3])}, ${m[1]}`;
  }

  /** The sentence under a place's name: when it opened, closed or reopened. */
  function whenLine(kind, e) {
    if (kind === 'openings') return `Opened ${niceDate(e.opened)} (first city inspection)`;
    if (kind === 'closings') {
      const what = e.status === 'CLOSED_PERMANENTLY' ? 'Closed for good' : 'Closed for now';
      return e.was_open
        ? `${what}: noticed ${niceDate(e.noticed)}, open as of ${niceDate(e.was_open)}`
        : `${what}: already closed when first checked, ${niceDate(e.noticed)}`;
    }
    if (kind === 'reopenings') return `Reopened: noticed ${niceDate(e.noticed)}, closed as of ${niceDate(e.was_closed)}`;
    return e.first_seen ? `Found ${niceDate(e.first_seen)}` : 'Found this refresh';
  }

  /** Closings: permanent first, then newest noticed, then name. Other lists keep the feed's order. */
  function ordered(kind, list) {
    if (kind !== 'closings') return list.slice();
    const rank = (e) => (e.status === 'CLOSED_PERMANENTLY' ? 0 : 1);
    return list.slice().sort((a, b) => rank(a) - rank(b)
      || (b.noticed || '').localeCompare(a.noticed || '') || a.name.localeCompare(b.name));
  }

  const inBorough = (borough) => (e) => !borough || e.borough === borough;

  root.CHANGES = { niceDate, whenLine, ordered, inBorough, BOROUGHS };
})(typeof window !== 'undefined' ? window : globalThis);

if (typeof document !== 'undefined') {
  const { isHttpURL, priceLabel } = window.EATS;
  const { niceDate, whenLine, ordered, inBorough, BOROUGHS } = window.CHANGES;
  const $ = (sel) => document.querySelector(sel);
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const link = (cls, text, href) => { const a = el('a', cls, text); a.href = href; a.rel = 'noopener'; return a; };

  const SECTIONS = [
    { key: 'openings', title: 'Opened', lede: 'Guide restaurants the city first inspected as a new permit in the last year, newest first.' },
    { key: 'closings', title: 'Closed', lede: 'Google says these are closed. Closed for good first.' },
    { key: 'reopenings', title: 'Reopened', lede: 'Closed at one refresh, open again at the next.' },
    { key: 'joined', title: 'New to the guide', lede: 'Found this refresh. Most were found by new searches, not newly opened.', collapsed: true },
  ];
  let FEED = null;

  function card(kind, e) {
    const row = el('article', 'venue');
    const head = el('div', 'venueHead');
    head.append(el('h2', 'venueName', e.name));
    if (kind === 'closings') {
      const p = e.status === 'CLOSED_PERMANENTLY';
      head.append(el('span', `pill ${p ? 'closedP' : 'closedT'}`, p ? 'Closed for good' : 'Closed for now'));
    } else if (kind === 'openings') head.append(el('span', 'pill opened', 'New opening'));
    else if (kind === 'reopenings') head.append(el('span', 'pill open', 'Reopened'));
    if (e.awards && e.awards.length) head.append(el('span', 'pill honor', e.awards[0]));
    const price = priceLabel(e.price);
    if (price) head.append(el('span', 'pill price', price));
    row.append(head);
    row.append(el('p', 'when', whenLine(kind, e)));
    const meta = el('p', 'venueMeta');
    meta.append(el('span', 'where', [e.neighborhood, e.borough].filter(Boolean).join(', ') || e.address || ''));
    if (e.rating != null) meta.append(el('span', 'rating', `${e.rating.toFixed(1)}★ (${(e.reviews || 0).toLocaleString()})`));
    if (e.cuisine) meta.append(el('span', 'cuisine', e.cuisine));
    row.append(meta);
    const links = el('p', 'links');
    /* A closed place is not in the guide, so it links to Google; the rest open in the guide. */
    if (kind !== 'closings') links.append(link('', 'In the guide', `./#place=${encodeURIComponent(e.id)}`));
    if (isHttpURL(e.website)) links.append(link('', 'Website', e.website));
    if (isHttpURL(e.maps_url)) links.append(link('', 'Google Maps', e.maps_url));
    row.append(links);
    return row;
  }

  function borough() {
    const b = new URLSearchParams(location.hash.slice(1)).get('borough');
    return BOROUGHS.includes(b) ? b : null;
  }

  function render() {
    const b = borough();
    for (const btn of document.querySelectorAll('#boroughs .btn')) {
      btn.setAttribute('aria-pressed', String((btn.dataset.b || null) === b));
    }
    const out = $('#sections');
    const jump = $('#jump');
    out.replaceChildren();
    jump.replaceChildren();
    for (const s of SECTIONS) {
      const list = ordered(s.key, (FEED[s.key] || []).filter(inBorough(b)));
      const sec = el('section', 'changeSection');
      sec.id = s.key;
      const h = el('h2', null, `${s.title} (${list.length.toLocaleString()})`);
      /* Scroll without touching the hash, which holds the borough. */
      const j = link('', `${s.title} ${list.length.toLocaleString()}`, `#${s.key}`);
      j.addEventListener('click', (ev) => { ev.preventDefault(); sec.scrollIntoView(); });
      jump.append(j);
      const rows = el('div', 'venueRows');
      if (!list.length) rows.append(el('p', 'empty', s.key === 'openings' && !FEED.openings.length
        ? 'None yet: opening dates arrive with the next refresh of the city inspection data.'
        : 'Nothing here this refresh.'));
      for (const e of list) rows.append(card(s.key, e));
      if (s.collapsed && list.length) {
        const d = el('details');
        d.append(el('summary', null, `Show ${list.length.toLocaleString()}`));
        d.append(rows);
        sec.append(h, el('p', 'lede', s.lede), d);
      } else sec.append(h, el('p', 'lede', s.lede), rows);
      out.append(sec);
    }
  }

  function setup() {
    const group = $('#boroughs');
    for (const b of [null, ...BOROUGHS]) {
      const btn = el('button', 'btn', b || 'All boroughs');
      btn.type = 'button';
      if (b) btn.dataset.b = b;
      btn.addEventListener('click', () => { location.hash = b ? `borough=${b}` : ''; });
      group.append(btn);
    }
    window.addEventListener('hashchange', render);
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

  (async function boot() {
    setup();
    $('#sections').append(el('p', 'empty', 'Loading…'));
    try {
      const res = await fetch('data/changes.json', { cache: 'no-cache' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      FEED = await res.json();
    } catch (err) {
      $('#sections').replaceChildren(el('p', 'empty', `Could not load the changes (${err.message}).`));
      return;
    }
    const m = FEED.meta || {};
    $('#asOf').textContent = m.compared_with
      ? `Refresh of ${niceDate(m.refresh)}, compared with ${niceDate(m.compared_with)}`
      : `Refresh of ${niceDate(m.refresh)}: the first one tracked, so there is nothing to compare with yet`;
    render();
  })();
}

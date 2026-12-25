// family.js — what the owner's other sites say about a restaurant, by Google place_id.
//
// Copied, not imported, into every site of the family (the owner's copy-not-package rule):
//   nyc-deals docs/family.js (the original), nyc-eats docs/family.js,
//   nyc-restaurants docs/family.js, omakase docs/family.js, nyc-health-grades
//   docs/family.js, nyc-food docs/family.js. Keep the copies identical.
//
// What is known is one small file, /nyc-food/family.json: the three indexes below joined and
// packed by the hub's daily build (nyc-food hub/family_index.py, ADR 0003 there), a fifth of
// their size. When it cannot be had, or lacks one of them, they are read themselves, as before.
//
// The first index is nyc-deals' docs/links.json (deals/links.py, ADR 0003 there), served at
// /nyc-deals/links.json. Every site is on kejjeh.github.io, so the fetch is same-origin
// and passes `connect-src 'self'`. A site that cannot load any shows no badges and
// works exactly as before: the index is extra, never required.
//
// Sites that publish their own index in the same shape, {site: {name, url}, places:
// {place_id: {label}}}, are listed in EXTRA; each joins the index as one more site key.
// One that cannot be loaded is left out, like links.json itself.
//
// A badge links to `<site>#place=<place_id>`, and each site opens that restaurant
// when its page is loaded with that hash. Badges are labels side by side, never a
// combined score (nyc-deals owner decision, 2026-11-22).
(function (root) {
  'use strict';

  const PACKED_URL = '/nyc-food/family.json';
  const LINKS_URL = '/nyc-deals/links.json';
  // More indexes merged in by site key. Each is {site: {name, url}, places: {place_id: {label}}}.
  const EXTRA = [
    { key: 'grade', url: '/nyc-health-grades/grades.json' },
    // The neighborhood hub: "More in <neighborhood>", linking to that neighborhood's page.
    { key: 'hood', url: '/nyc-food/places.json' },
  ];
  const ORIGIN = 'https://kejjeh.github.io/';
  // Google place_ids are URL-safe base64-ish tokens. Anything else in a hash is ignored.
  const PLACE_ID = /^[A-Za-z0-9_-]{10,300}$/;
  // The only kind of place_id the packed index holds: the 27 characters every restaurant so far has.
  const PACKED_ID = /^ChIJ[A-Za-z0-9_-]{23}$/;

  /** The place_id a `#...place=<id>...` hash asks for, or null. Other hash keys are left alone. */
  function placeFromHash(hash) {
    const raw = String(hash || '').replace(/^#/, '');
    const id = new URLSearchParams(raw).get('place');
    return id && PLACE_ID.test(id) ? id : null;
  }

  /** The key a place is filed under: its place_id, or in the packed index the 8 characters before its
   *  last. Those are 48 of the id's random bits, and the build refuses two places that share them. */
  function keyOf(links, placeId) {
    return links.packed ? (PACKED_ID.test(placeId) ? placeId.slice(-9, -1) : '') : placeId;
  }

  /** The badges for one place from every site except `selfKeys`, in the index's site order.
   *  Each is {key, site, label, url}. A site whose URL is not on the family's origin is dropped. */
  function badgesFor(links, placeId, selfKeys) {
    if (!links || !links.places || !links.sites || !placeId) return [];
    const known = links.places[keyOf(links, placeId)];
    if (!known) return [];
    const skip = new Set(selfKeys || []);
    const out = [];
    for (const [key, site] of Object.entries(links.sites)) {
      if (skip.has(key) || !Object.hasOwn(known, key)) continue;
      const url = String(site.url || '').replace('{place_id}', encodeURIComponent(placeId));
      if (!url.startsWith(ORIGIN)) continue;
      out.push({ key, site: String(site.name || key), label: String(known[key]), url });
    }
    return out;
  }

  /** A fetched JSON document, or null when it cannot be had. Never throws. */
  async function getJSON(fetchImpl, url) {
    try {
      const res = await (fetchImpl || fetch)(url, { cache: 'no-cache' });
      if (!res.ok) return null;
      const data = await res.json();
      return data && typeof data === 'object' ? data : null;
    } catch (e) {
      return null;
    }
  }

  /** Merge one EXTRA index into `links` under `key`. A malformed one changes nothing. */
  function mergeExtra(links, key, extra) {
    if (!extra || !extra.site || typeof extra.site.url !== 'string' || !extra.places ||
        typeof extra.places !== 'object' || Object.hasOwn(links.sites, key)) return;
    links.sites[key] = { name: String(extra.site.name || key), url: extra.site.url };
    for (const [id, entry] of Object.entries(extra.places)) {
      if (!entry || typeof entry.label !== 'string' || !entry.label) continue;
      const k = keyOf(links, id);
      if (!k) continue;
      if (!Object.hasOwn(links.places, k)) links.places[k] = {};
      links.places[k][key] = entry.label;
    }
  }

  /** The packed index as {sites, places, packed}, or null when it is not one. Its `ids` is every
   *  key run together; labels[site].at has a number per key: 0 for no label, else 1 + its place in `values`. */
  function unpack(data) {
    if (!data || typeof data.ids !== 'string' || !data.ids || data.ids.length % 8 || !data.sites || !data.labels) return null;
    const n = data.ids.length / 8;
    const columns = Object.entries(data.labels);
    if (!columns.every(([key, c]) => Object.hasOwn(data.sites, key) && c && Array.isArray(c.values) &&
                       Array.isArray(c.at) && c.at.length === n)) return null;
    const places = {};
    for (let i = 0; i < n; i += 1) {
      const known = {};
      for (const [key, c] of columns) {
        const label = c.values[c.at[i] - 1];
        if (label) known[key] = label;
      }
      places[data.ids.slice(i * 8, i * 8 + 8)] = known;
    }
    return { sites: data.sites, places, packed: true };
  }

  /** Everything known, or null when nothing can be had. Never throws. */
  async function loadLinks(fetchImpl) {
    const packed = unpack(await getJSON(fetchImpl, PACKED_URL));
    const missing = EXTRA.filter((e) => !packed || !Object.hasOwn(packed.sites, e.key));
    const [base, ...extras] = await Promise.all(
      [packed ? null : getJSON(fetchImpl, LINKS_URL), ...missing.map((e) => getJSON(fetchImpl, e.url))]);
    const ok = !!(base && base.places && base.sites && typeof base.places === 'object' &&
                  typeof base.sites === 'object');
    const links = packed || (ok ? base : { sites: {}, places: {} });
    missing.forEach((e, i) => mergeExtra(links, e.key, extras[i]));
    return ok || Object.keys(links.sites).length ? links : null;
  }

  /** A <p class="family"> of badge links for a card, or null when there are none. DOM only. */
  function badgeRow(badges) {
    if (!badges.length) return null;
    const p = document.createElement('p');
    p.className = 'family';
    p.append('Elsewhere: ');
    badges.forEach((b, i) => {
      if (i) p.append(' · ');
      const a = document.createElement('a');
      a.href = b.url;
      a.textContent = b.label;
      a.title = b.site;
      p.append(a);
    });
    return p;
  }

  const api = { PACKED_URL, LINKS_URL, EXTRA, placeFromHash, badgesFor, loadLinks, badgeRow };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Family = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);

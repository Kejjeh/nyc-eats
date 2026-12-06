// family.js — what the owner's other sites say about a restaurant, by Google place_id.
//
// Copied, not imported, into every site of the family (the owner's copy-not-package rule):
//   nyc-deals docs/family.js (the original), nyc-eats docs/family.js,
//   nyc-restaurants docs/family.js, omakase docs/family.js. Keep the copies identical.
//
// The index is nyc-deals' docs/links.json (deals/links.py, ADR 0003 there), served at
// /nyc-deals/links.json. Every site is on kejjeh.github.io, so the fetch is same-origin
// and passes `connect-src 'self'`. A site that cannot load it shows no badges and
// works exactly as before: the index is extra, never required.
//
// A badge links to `<site>#place=<place_id>`, and each site opens that restaurant
// when its page is loaded with that hash. Badges are labels side by side, never a
// combined score (nyc-deals owner decision, 2026-11-22).
(function (root) {
  'use strict';

  const LINKS_URL = '/nyc-deals/links.json';
  const ORIGIN = 'https://kejjeh.github.io/';
  // Google place_ids are URL-safe base64-ish tokens. Anything else in a hash is ignored.
  const PLACE_ID = /^[A-Za-z0-9_-]{10,300}$/;

  /** The place_id a `#...place=<id>...` hash asks for, or null. Other hash keys are left alone. */
  function placeFromHash(hash) {
    const raw = String(hash || '').replace(/^#/, '');
    const id = new URLSearchParams(raw).get('place');
    return id && PLACE_ID.test(id) ? id : null;
  }

  /** The badges for one place from every site except `selfKeys`, in the index's site order.
   *  Each is {key, site, label, url}. A site whose URL is not on the family's origin is dropped. */
  function badgesFor(links, placeId, selfKeys) {
    if (!links || !links.places || !links.sites || !placeId) return [];
    const known = links.places[placeId];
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

  /** The index, or null when it cannot be had. Never throws. */
  async function loadLinks(fetchImpl) {
    try {
      const res = await (fetchImpl || fetch)(LINKS_URL, { cache: 'no-cache' });
      if (!res.ok) return null;
      const data = await res.json();
      return data && typeof data.places === 'object' && typeof data.sites === 'object' ? data : null;
    } catch (e) {
      return null;
    }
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

  const api = { LINKS_URL, placeFromHash, badgesFor, loadLinks, badgeRow };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Family = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);

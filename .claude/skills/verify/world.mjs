// An invented guide of eight restaurants, and everything the page may ask the network for.
// Nothing here is real: no restaurant, place_id, phone number or rating.
//
// It is Friday, 4 December 2026, 7:30 PM in New York, which is already Saturday in UTC.
// The page scores a rating as (rating x reviews + 4.5 x 150) / (reviews + 150).
export const NOW = Date.UTC(2026, 11, 5, 0, 30);

// Shaped like Google's place_ids: 27 characters. The family's badge file keeps the 8 before the last, "---alder".
export const ID = Object.fromEntries(['alder', 'birch', 'cedar', 'dogwood', 'elm', 'fir', 'ginkgo', 'hazel'].map((n) => [n, `ChIJ${n.padStart(22, '-')}x`]));
// A real place_id is 20 bytes, and the last 8 are the number in Google's Maps link, lowest byte first.
// Cedar's say 57 + 48 x 256 + 128 x 256^7 = 12345 + 2^63, too big for a plain JavaScript number.
ID.cedar = Buffer.from([10, 18, 9, 1, 2, 3, 4, 5, 6, 7, 8, 17, 57, 48, 0, 0, 0, 0, 0, 128]).toString('base64url');
const CEDAR_MAPS = 'https://maps.google.com/?cid=9223372036854788153&g_mp=made-up';
const HAZEL_MAPS = `https://www.google.com/maps/place/?q=place_id:${ID.hazel}`;

const row = (id, name, borough, cuisine, rating, reviews, more = {}) => ({
  id: ID[id], name, borough, cuisine, rating, reviews, address: `1 ${name.split(' ')[0]} St, ${borough}, NY`,
  zip: '10001', neighborhood: `${borough} Heights`, neighborhood_rw: null, nta: 'XX01', price: 2, categories: [], category_why: {},
  menu: null, awards: [], restaurant_week: false, also_listed_as: null, website: `https://${id}.example/`,
  maps_url: `https://maps.google.com/?cid=${id}`, phone: '(212) 555-0100', hours: null, hours_text: null,
  delivery: null, takeout: null, reservable: null, summary: null, lat: null, lng: -73.9906, grade: null, opened: null,
  fresh: null, source: 'google', checked: '2026-12-01', ...more,
});
// As Google prints a week: AM or PM once when both ends share it, and narrow spaces.
const CEDAR_WEEK = ['Monday: Closed', 'Tuesday: Closed', 'Wednesday: Closed', 'Thursday: Closed', 'Friday: 6:00\u202fPM\u2009–\u20092:00\u202fAM',
  'Saturday: 12:00\u2009–\u20093:30\u202fPM, 5:00\u2009–\u200910:00\u202fPM', 'Sunday: Closed'];
const fri = (h1, m1, day2, h2, m2) => [[5, h1, m1, day2, h2, m2]];
export const PLANTED = '<img class="planted" src="x">';

export const RESTAURANTS = [
  // score 4.6905. 0.01 mi from Union Square. Open till 10 tonight.
  row('alder', 'Alder Room', 'Manhattan', 'French', 4.7, 3000, { price: 4, lat: 40.7361, awards: ['Michelin ★★ 2025'],
    categories: ['Tasting menu'], category_why: { 'Tasting menu': "restaurant's own site" }, reservable: true,
    menu: { checked: '2026-11-10', prices: ['$185'], says: { 'Tasting menu': 'our nine-course tasting menu' } },
    hours: fri(17, 0, 5, 22, 0), hours_text: ['Friday: 5:00 – 10:00 PM'], grade: { letter: 'A', date: '2026-08-01' } }),
  // 4.5667. The best raw rating, on 30 reviews. Hours unknown, which is not closed. 3.9 mi.
  row('birch', 'Birch Café', 'Brooklyn', 'Italian', 4.9, 30, { lat: 40.68, awards: ['NYT 100 Best 2025'] }),
  // 4.5857. Open past midnight. 0.9 mi. The packed file leaves out its Maps link, its hours in
  // words and the end of its address, so the page has to rebuild all three.
  row('cedar', 'Cedar Grill', 'Manhattan', 'Steakhouse', 4.6, 900, { lat: 40.749, awards: ['Bib Gourmand 2024'],
    hours: [[5, 18, 0, 6, 2, 0], [6, 12, 0, 6, 15, 30], [6, 17, 0, 6, 22, 0]], hours_text: CEDAR_WEEK,
    address: '1 Cedar St, New York, NY 10001, USA', maps_url: CEDAR_MAPS, grade: { letter: 'B', date: '2026-07-01' } }),
  // An award, but under the 4.5 the page opens on. No location.
  row('dogwood', 'Dogwood Osteria', 'Manhattan', 'Italian', 4.4, 500, { awards: ['James Beard semifinalist 2024'] }),
  // 4.7182, the best score. Open all of Saturday and no other day: closed now in New York, open by a UTC clock.
  row('elm', 'Elm Noodles', 'Bronx', 'Chinese', 4.8, 400, { price: 1, lat: 40.85, delivery: true, takeout: true,
    hours: [[6, 0, 0, 0, 0, 0]] }),
  // 4.5571. Always open. Its text and links are hostile. More than 6 mi away.
  row('fir', `Fir ${PLANTED}`, 'Queens', 'Thai', 4.6, 200, { lat: 40.75, lng: -73.87, summary: PLANTED, fresh: 'Rising',
    website: 'javascript:alert(1)', hours: [[0, 0, 0, null, null, null]] }),
  // 4.5. From the award roster's data, with no location, price or hours.
  row('ginkgo', 'Ginkgo Table', 'Brooklyn', 'Italian', 4.5, 100, { price: null, source: 'roster', checked: null, website: null, phone: null }),
  // 4.5625. 0.28 mi. Open till 11 tonight.
  row('hazel', 'Hazel House', 'Manhattan', 'Italian', 4.6, 250, { lat: 40.74, hours: fri(17, 0, 5, 23, 0), reservable: true, maps_url: HAZEL_MAPS }),
];

export const GUIDE = {
  meta: { generated_at: '2026-12-01T09:00:00Z', restaurants: 8, by_borough: { Manhattan: 4, Brooklyn: 2, Bronx: 1, Queens: 1 },
    with_google_details: 7, prior: 150, rating_mean: 4.5, min_rating: 4.2, min_reviews: 20 },
  restaurants: RESTAURANTS,
};

// The other sites of the family. The page reads one file that joins them: 8 characters a place, then per
// site a number a place (0 = no label, else 1 + its place in `values`). When it can't be had, it reads
// each site's own file; the rank there is an older one, so a check can tell which was read.
const at = (name, path) => ({ name, url: `https://kejjeh.github.io/${path}/#place={place_id}` });
const SITES = { eats: at('NYC Eats', 'nyc-eats'), omakase: at('Cuisine rankings', 'omakase') };
const GRADE = at('Health grades', 'nyc-health-grades'); const HOOD = at('NYC Food', 'nyc-food');
const PACKED = { sites: { ...SITES, grade: GRADE, hood: HOOD }, ids: '-----elm' + '---alder',
  labels: { eats: { values: ['NYC Eats'], at: [1, 1] }, omakase: { values: ['Noodles #9', 'French #3'], at: [0, 2] },
    grade: { values: ['Grade A'], at: [0, 1] }, hood: { values: ['More in Manhattan Heights'], at: [0, 1] } } };
const LINKS = { sites: SITES, places: { [ID.alder]: { eats: 'NYC Eats', omakase: 'French #4' } } };

const change = (id, extra) => {
  const { name, address, borough, neighborhood, cuisine, rating, reviews, price, awards, website, maps_url } = RESTAURANTS.find((r) => r.id === ID[id]);
  return { id: ID[id], name, address, borough, neighborhood, cuisine, rating, reviews, price, awards, website, maps_url, ...extra };
};
export const CHANGES = {
  meta: { refresh: '2026-12', compared_with: '2026-11', generated_at: '2026-12-01T09:00:00Z' },
  openings: [change('hazel', { opened: '2026-10-05' }), change('fir', { opened: '2026-09-01' })],
  closings: [
    change('birch', { name: 'Old Birch', status: 'CLOSED_TEMPORARILY', noticed: '2026-12-01', was_open: '2026-11-09' }),
    change('cedar', { name: 'Old Cedar', status: 'CLOSED_PERMANENTLY', noticed: '2026-11-09', was_open: null }),
  ],
  reopenings: [],
  joined: [change('ginkgo', { first_seen: '2026-12-01' })],
};

/* What each address answers. Null means the world doesn't know it, and the run fails.
   page.json is not here: verify.mjs makes it from GUIDE with the repo's own packer. */
export function answer(url, pageOrigin) {
  const u = new URL(url);
  if (u.origin === pageOrigin) {
    if (u.pathname === '/nyc-eats/data/changes.json') return CHANGES;
    if (u.pathname === '/nyc-eats/data/subway.json') return 'committed file';
    if (u.pathname === '/nyc-food/family.json') return PACKED;
    if (u.pathname === '/nyc-deals/links.json') return LINKS;
    if (u.pathname === '/nyc-health-grades/grades.json') return { site: GRADE, places: {} };
    if (u.pathname === '/nyc-food/places.json') return { site: HOOD, places: { [ID.alder]: { label: 'More in Manhattan Heights' } } };
    return null;
  }
  if (u.href.startsWith('https://geosearch.planninglabs.nyc/v2/search?')) {
    const found = /^union square$/i.test(u.searchParams.get('text'));
    return { features: found ? [{ geometry: { coordinates: [-73.9906, 40.7359] }, properties: { label: 'Union Square, Manhattan' } }] : [] };
  }
  return null;
}

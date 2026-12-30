// Packs the invented guide in world.mjs with the repo's own packer, boots the real docs/index.html
// and docs/changes.html on it, with every script and stylesheet they name, in jsdom, and uses them
// the way a person would.
//
//   node .claude/skills/verify/verify.mjs
//
// Offline: files come from docs/, data from world.mjs, and any other address fails the run.
// jsdom has no layout engine, so this cannot see what CSS does (SKILL.md, step 3).
// Exit 0 all passed, 1 a check failed, 2 jsdom or Python is missing.
process.exitCode = 1;       // until the last line says otherwise: a run that dies early has not passed
process.env.TZ = 'UTC';     // the page must tell New York time wherever it is opened
import { createRequire } from 'node:module';
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { answer, GUIDE, ID, NOW } from './world.mjs';

const DOCS = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'docs');
const CACHE = process.env.NYC_EATS_VERIFY_DEPS || join(homedir(), '.cache', 'nyc-eats-verify');
if (!existsSync(join(CACHE, 'node_modules', 'jsdom'))) {
  console.error(`jsdom is missing. It stays outside the repo:\n  npm install --prefix "${CACHE}" jsdom@31`);
  process.exit(2);
}
const python = [process.env.PYTHON, 'python3', 'python'].filter(Boolean).find((p) => spawnSync(p, ['--version']).status === 0);
if (!python) { console.error('Python 3.13 is missing (set PYTHON to its path).'); process.exit(2); }
const { JSDOM, VirtualConsole, requestInterceptor } = createRequire(join(CACHE, 'x.js'))('jsdom');
const ORIGIN = 'https://kejjeh.github.io';
const SITE = `${ORIGIN}/nyc-eats/`;

/* ---------- checks ---------- */

let passed = 0; let failed = 0;
const problems = [];
const check = (name, ok, got) => {
  if (ok) { passed += 1; console.log(`  ok    ${name}`); } else { failed += 1; console.log(`  FAIL  ${name}${got === undefined ? '' : `\n          got: ${got}`}`); }
};
const same = (name, got, want) => check(name, JSON.stringify(got) === JSON.stringify(want), JSON.stringify(got));
process.on('unhandledRejection', (e) => problems.push(`unhandled rejection: ${e?.message || e}`));
process.on('uncaughtException', (e) => problems.push(`uncaught: ${e?.message || e}`));

/* ---------- the data file ---------- */

/* `python -m nyceats page` writes into its own docs/data, so it runs in a scratch copy. */
let packed;       // the invented guide as the page downloads it
function packGuide() {
  console.log('\nPack the invented guide');
  const scratch = mkdtempSync(join(tmpdir(), 'nyc-eats-verify-'));
  try {
    cpSync(join(DOCS, '..', 'nyceats'), join(scratch, 'nyceats'), { recursive: true });
    mkdirSync(join(scratch, 'docs', 'data'), { recursive: true });
    writeFileSync(join(scratch, 'docs', 'data', 'restaurants.json'), JSON.stringify(GUIDE));
    const run = spawnSync(python, ['-m', 'nyceats', 'page'], { cwd: scratch, encoding: 'utf8', env: { ...process.env, PYTHONUTF8: '1' } });
    check('python -m nyceats page writes page.json', run.status === 0, run.stderr);
    packed = JSON.parse(readFileSync(join(scratch, 'docs', 'data', 'page.json'), 'utf8'));
  } finally { rmSync(scratch, { recursive: true, force: true }); }
  const i = GUIDE.restaurants.findIndex((r) => r.id === ID.cedar);
  same("Cedar's address, Maps link and hours in words are left to the page",
    [packed.columns.address[i], packed.maps_tails[packed.columns.maps_url[i]], String(i) in packed.hours_text], ['1 Cedar St, New York*', '&g_mp=made-up', false]);
}

/* What a visitor gets, unpacked by the page itself, against the file it was packed from. Only coordinates are rounded. */
function apart(p, file, guide) {
  const got = p.window.eval(`window.EATS.unpack(JSON.parse(${JSON.stringify(file)}))`);
  const flat = (v) => JSON.stringify(v, (_, x) => (x && typeof x === 'object' && !Array.isArray(x) ? Object.fromEntries(Object.entries(x).sort()) : x));
  const alike = (k, a, b) => (typeof b === 'number' && (k === 'lat' || k === 'lng') ? Math.abs(a - b) < 0.0000051 : flat(a) === flat(b));
  const wrong = guide.restaurants.flatMap((r, i) => Object.keys(r).filter((k) => !alike(k, got.restaurants[i]?.[k], r[k])).map((k) => `${k} of ${r.id}`));
  if (got.restaurants.length !== guide.restaurants.length) wrong.unshift(`${got.restaurants.length} rows, not ${guide.restaurants.length}`);
  if (flat(got.meta) !== flat(guide.meta)) wrong.unshift('meta');
  return wrong.length > 4 ? [`${wrong.length} differences`, ...wrong.slice(0, 3)] : wrong;
}

/* ---------- the browser ---------- */

const onDisk = (url) => {
  const u = new URL(url);
  if (u.origin !== ORIGIN || !u.pathname.startsWith('/nyc-eats/')) return null;
  const file = join(DOCS, decodeURIComponent(u.pathname.slice('/nyc-eats/'.length)));
  return existsSync(file) ? readFileSync(file) : null;
};

/* Open a page. `data(url)` may answer first; `stored` is what localStorage already holds. */
async function open(file, { hash = '', stored = {}, data = () => null } = {}) {
  const html = readFileSync(join(DOCS, file), 'utf8');
  const allowed = (/connect-src ([^;"]+)/.exec(html) || [])[1].trim().split(/\s+/);   // jsdom does not enforce the page's policy
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', (e) => { if (!/Not implemented/.test(e.message)) problems.push(`page error: ${e.cause?.message || e.message}`); });
  for (const level of ['error', 'warn']) virtualConsole.on(level, (...a) => problems.push(`console.${level}: ${a.join(' ')}`));
  const dom = new JSDOM(html, {
    url: SITE + (file === 'index.html' ? '' : file) + hash, runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole,
    resources: { interceptors: [requestInterceptor((req) => {
      const body = onDisk(req.url);
      if (!body) problems.push(`the page loads ${req.url}, which docs/ does not have`);
      return body ? new Response(body, { headers: { 'content-type': /\.css/.test(req.url) ? 'text/css' : 'text/javascript' } }) : new Response('', { status: 404 });
    })] },
    beforeParse(w) {
      for (const [k, v] of Object.entries(stored)) w.localStorage.setItem(k, v);
      const RealDate = w.Date;
      w.Date = class extends RealDate { constructor(...a) { super(...(a.length ? a : [NOW])); } static now() { return NOW; } };
      w.matchMedia = () => ({ matches: false, addEventListener() {} });
      w.ResizeObserver = class { observe() {} };      // nothing is laid out, so nothing resizes
      w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
      // Leaflet draws dots on a canvas and measures its box. Give it a pen that does nothing and a size.
      const pen = new Proxy({}, { get: (t, k) => t[k] ?? (() => pen), set: (t, k, v) => { t[k] = v; return true; } });
      w.HTMLCanvasElement.prototype.getContext = () => pen;
      Object.defineProperty(w.HTMLElement.prototype, 'clientWidth', { get: () => 800 });
      Object.defineProperty(w.HTMLElement.prototype, 'clientHeight', { get: () => 600 });
      w.fetch = async (input) => {
        const url = new URL(String(input), w.location.href);
        if (!allowed.includes(url.origin === ORIGIN ? "'self'" : url.origin)) problems.push(`the page's own policy blocks ${url.href}`);
        const body = data(url.href) ?? (url.pathname === '/nyc-eats/data/page.json' ? packed : answer(url.href, ORIGIN));
        if (body == null) { problems.push(`unknown address: ${url.href}`); return new Response('', { status: 404 }); }
        if (body instanceof Response) return body;
        return body === 'committed file' ? new Response(onDisk(url.href)) : new Response(JSON.stringify(body));
      };
    },
  });
  await new Promise((go) => { dom.window.addEventListener('load', go); });
  const { document } = dom.window;
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];
  const text = (s) => (typeof s === 'string' ? $(s) : s)?.textContent.replace(/\s+/g, ' ').trim() ?? '(missing)';
  const must = (el, what) => { if (!el) throw new Error(`nothing on the page for: ${what}`); return el; };
  const p = {
    dom, $, $$, text, window: dom.window,
    click: (s) => must(typeof s === 'string' ? $(s) : s, s).click(),
    press: (label, scope = 'button') => must($$(scope).find((b) => text(b).startsWith(label)), `"${label}" button`).click(),
    choose: (s, value) => { must($(s), s).value = value; $(s).dispatchEvent(new dom.window.Event('change', { bubbles: true })); },
    type: (s, value) => { must($(s), s).value = value; $(s).dispatchEvent(new dom.window.Event('input', { bubbles: true })); },
    submit: (s) => must($(s), s).requestSubmit(),
    wait: () => new Promise((go) => setTimeout(go, 20)),
    until: async (what, fn) => {
      for (const end = Date.now() + 5000; Date.now() < end;) { if (fn()) { check(what, true); return; } await p.wait(); }
      check(`${what} (waited 5 s)`, false, text('main').slice(0, 200));
    },
    // Restaurants listed, in order, by the first word of each name: "Alder Cedar Birch".
    list: () => $$('#rows .venueName').map((n) => n.textContent.split(' ')[0]).join(' '),
    card: (name) => must($$('.venue').find((v) => v.querySelector('.venueName').textContent.startsWith(name)), `${name}'s card`),
    quiet: (step) => {
      if ($('.planted')) problems.push('markup from the data was rendered');
      if ($$('a[href]').some((a) => /^javascript:/i.test(a.getAttribute('href')))) problems.push('a javascript: link was rendered');
      same(`${step}: no errors, unknown addresses or planted markup`, problems.splice(0), []);
    },
  };
  return p;
}

/* ---------- a first visit ---------- */

async function firstVisit() {
  console.log('\nFirst visit');
  const p = await open('index.html');
  await p.until('the page boots and lists the award winners, best score first', () => p.list() === 'Alder Cedar Birch');
  await p.until('badges from the other sites arrive', () => /Elsewhere: French #3 · More in Manhattan Heights/.test(p.text(p.card('Alder'))));
  same('the scope buttons count 3 award winners and 7 in all', [p.text('#scopeAwardsN'), p.text('#scopeAllN')], ['3', '7']);
  const alder = p.text(p.card('Alder'));
  check('a card shows rating, price, hours, grade and why it is a tasting menu', ['4.7★ (3,000)', '$$$$', 'Open now', 'Grade A', 'says “our nine-course tasting menu”'].every((s) => alder.includes(s)), alder);
  const cedar = p.card('Cedar');
  same('what the packed file left out reads as it was', [cedar.querySelector('.links a[href*="maps"]')?.href, ...['Friday', 'Saturday'].map((d) => p.text([...cedar.querySelectorAll('li')].find((l) => l.textContent.startsWith(d))))],
    ['https://maps.google.com/?cid=9223372036854788153&g_mp=made-up', 'Friday: 6:00 PM – 2:00 AM', 'Saturday: 12:00 – 3:30 PM, 5:00 – 10:00 PM']);
  check('its address too', p.text(cedar).includes('1 Cedar St, New York, NY 10001, USA'), p.text(cedar.querySelector('details')));
  same('and every field of all 8 survives the packing', apart(p, JSON.stringify(packed), GUIDE), []);
  check('unknown hours say nothing, rather than closed', !/Open now|Closed now/.test(p.text(p.card('Birch'))), p.text(p.card('Birch')));
  p.quiet('opening the page');

  p.choose('#sort', 'rating'); const byRating = p.list();
  p.choose('#sort', 'reviews'); const byReviews = p.list();
  p.choose('#sort', 'name'); const byName = p.list();
  same('sorts by raw rating, by reviews and by name', [byRating, byReviews, byName], ['Birch Alder Cedar', 'Alder Cedar Birch', 'Alder Birch Cedar']);
  p.choose('#sort', 'score');
  p.click('#scopeAll');
  same('Everything lists 7, best score first', p.list(), 'Elm Alder Cedar Birch Hazel Fir Ginkgo');
  p.choose('#minRating', '4.2'); const low = p.text('#total');
  p.choose('#minRating', '4.7'); const high = p.list();
  same('the rating floor: 8 at 4.2+, 3 at 4.7+', [low, high], ['8', 'Elm Alder Birch']);
  p.choose('#minRating', '4.5');
  p.click('#openNow');
  same('Open now uses New York time and leaves out unknown hours', p.list(), 'Alder Cedar Hazel Fir');
  p.click('#openNow');
  p.type('#q', 'cafe');
  same('search ignores accents', p.list(), 'Birch');
  p.type('#q', 'zzz');
  check('a search that finds nothing says so', !p.$('#empty').hidden && /No restaurant rated 4\.5\+/.test(p.text('#emptyMsg')), p.text('#emptyMsg'));
  p.type('#q', '');
  p.quiet('sorting and searching');

  await facets(p);

  p.press('Delivers', '#presets button');
  same('the Delivers quick view', [p.list(), p.text('#activeFilters')], ['Elm', 'Delivery ✕']);
  p.click('#clearBtn');
  same('Clear filters brings all 7 back', p.text('#total'), '7');

  p.type('#near', 'Union Square'); p.submit('#nearForm');
  await p.until('near an address: nearest first, inside 1 mile', () => p.list() === 'Alder Hazel Cedar');
  same('with the distance on each card', ['Alder', 'Hazel', 'Cedar'].map((n) => p.text(p.card(n).querySelector('.dist'))), ['here', '0.3 mi', '0.9 mi']);
  p.choose('#radius', '0.5'); const half = p.list();
  p.choose('#radius', '5'); const five = p.list();
  p.choose('#radius', '0'); const any = p.list();
  same('the distance menu: ½ mile, 5 miles, any (no location last)', [half, five, any.split(' ').pop(), any.split(' ').length], ['Alder Hazel', 'Alder Hazel Cedar Birch', 'Ginkgo', 7]);
  p.choose('#radius', '1');
  p.quiet('near an address');

  p.type('#ask', 'Italian, $$, open past 10, near Union Square'); p.submit('#askForm');
  await p.until('Ask turns a sentence into filters', () => p.list() === 'Hazel' && /Near Union Square/.test(p.text('#nearStatus')));
  check('and says what it understood', ['Italian', '$$', 'open at 10:00 PM', 'near “union square”'].every((s) => p.text('#askStatus').includes(s)), p.text('#askStatus'));
  await p.until('one pick answers it, with its reason and the age of its hours', () => !p.$('#answer').hidden && /^One pick/.test(p.text('#answer')) && /Hazel/.test(p.text('#answer li')) && /0\.3 mi away/.test(p.text('#answer li')) && /[Hh]ours/.test(p.text('#answer .checked')));
  p.click('#clearBtn');
  same('Clear filters takes the hour, price and cuisine off again', p.list(), 'Alder Hazel Cedar');
  check('and the pick goes with them', p.$('#answer').hidden, p.text('#answer'));
  p.type('#ask', 'Italian near nowhere'); p.submit('#askForm');
  await p.until('an address it cannot find is said, and the rest still applies', () => p.list() === 'Birch Hazel Ginkgo' && /could not be looked up/.test(p.text('#askStatus')));
  await p.until('and nothing is picked for half a question', () => /No picks/.test(p.text('#answer')) && !p.$('#answer li'));
  p.type('#ask', 'quiet Italian'); p.submit('#askForm');
  await p.until('a word it does not know gets no picks, and says so', () => /didn't understand “quiet”/.test(p.text('#answer')) && !p.$('#answer li'));
  p.type('#ask', 'Italian, $$, open past 11'); p.submit('#askForm');
  await p.until('Ask keeps to its hour: Hazel closes at 11', () => p.list() === '' && /open at 11:00 PM/.test(p.text('#askStatus')));
  p.quiet('Ask');

  p.click('#clearBtn');
  p.press('☆ Save', '#rows .venue:first-child .marks button');
  check('Save marks the card', /★ Saved/.test(p.text(p.card('Elm'))), p.text(p.card('Elm').querySelector('.marks')));
  p.press('Been there?', '#rows .venue:nth-child(2) .marks button');
  p.click(p.$$('.facetOpt').find((l) => p.text(l) === 'Saved1')?.querySelector('input'));
  same('and My list finds it', p.list(), 'Elm');
  p.choose('#sort', 'name');
  p.quiet('saving');
  const left = { hash: p.window.location.hash, stored: { ...p.window.localStorage } };
  p.dom.window.close();
  return left;
}

/* Every count printed beside a filter is a promise about what ticking it shows. Kept with
   nothing else ticked, and again with Italian ticked, where counting wrongly shows. */
async function facets(p) {
  p.click('#filterBtn');
  check('Filters opens the panel', !p.$('#panel').hidden);
  const boxes = (skip) => p.$$('.facet').filter((f) => p.text(f.querySelector('h3')) !== skip).flatMap((f) => [...f.querySelectorAll('.facetOpt')])
    .map((l) => ({ id: l.querySelector('input').id, name: p.text(l.querySelector('.facetName')), n: p.text(l.querySelector('.facetN')) }));
  const click = (id) => p.window.document.getElementById(id).click();
  const wrong = [];
  const each = (skip) => { const all = boxes(skip); for (const b of all) { click(b.id); if (p.text('#total') !== b.n) wrong.push(`${b.name} says ${b.n}, shows ${p.text('#total')}`); click(b.id); } return all; };
  const plain = each();
  same('the panel offers cuisines and boroughs with counts worked out by hand', plain.filter((b) => /^(Italian|Thai|Manhattan|Brooklyn|\$\$)$/.test(b.name)).map((b) => `${b.name} ${b.n}`), ['Manhattan 3', 'Brooklyn 2', 'Italian 3', 'Thai 1', '$$ 4']);
  click(plain.find((b) => b.name === 'Italian').id);
  const under = each('Cuisine');
  same('with Italian ticked the boroughs recount', under.filter((b) => /^(Manhattan|Brooklyn)$/.test(b.name)).map((b) => `${b.name} ${b.n}`), ['Brooklyn 2', 'Manhattan 1']);
  same('and the other cuisines keep the counts they had', boxes().filter((b) => /^(French|Thai)$/.test(b.name)).map((b) => `${b.name} ${b.n}`), ['French 1', 'Thai 1']);
  same(`all ${plain.length + under.length} filter counts match what ticking them shows`, wrong, []);
  p.press('Italian', '#activeFilters button');
  same('its chip takes Italian off again', p.text('#total'), '7');
  p.quiet('filters');
}

/* ---------- coming back ---------- */

async function returnVisit({ hash, stored }) {
  console.log('\nComing back');
  let p = await open('index.html', { hash, stored, data: (u) => (/family\.json/.test(u) ? new Response('', { status: 503 }) : null) });
  await p.until('a bookmarked view opens the same list', () => p.list() === 'Elm' && p.$('#sort').value === 'name');
  check('and the save is still there', /★ Saved/.test(p.text(p.card('Elm'))));
  p.click('#clearBtn');
  await p.until("without the joined badge file, each site's own file is read", () => /Elsewhere: French #4 · More in Manhattan Heights/.test(p.text(p.card('Alder'))));
  p.click('#viewMap');
  await p.until('the map opens', () => /shown are on the map/.test(p.text('#mapGaps')));
  same('6 of 7 have a location', p.text('#mapGaps'), '6 of the 7 shown are on the map; 1 have no location.');
  same('with one dot each', p.window.eval('MAP.dots.getLayers().length'), 6);
  p.window.eval("MAP.dots.getLayers().at(-1).fire('click')");
  check('a dot opens that restaurant', !p.$('#mapCard').hidden && /Alder/.test(p.text('#mapDetail .venueName')), p.text('#mapCard'));
  p.click('#viewList');
  p.quiet('list and map');
  p.dom.window.close();

  p = await open('index.html', { data: (u) => (/page\.json/.test(u) ? new Response('', { status: 503 }) : null) });
  await p.until('a guide that will not load says so', () => /Could not load the guide \(503/.test(p.text('#rows')));
  p.quiet('no data');
  p.dom.window.close();
}

/* ---------- openings and closings ---------- */

async function changesPage() {
  console.log('\nOpenings and closings');
  let p = await open('changes.html');
  await p.until('the page boots', () => /Refresh of December 2026, compared with November 2026/.test(p.text('#asOf')));
  same('each section counts its places', p.$$('#sections h2:not(.venueName)').map((h) => p.text(h)), ['Opened (2)', 'Closed (2)', 'Reopened (0)', 'New to the guide (1)']);
  const closed = p.$$('#closings .venue').map((v) => `${p.text(v.querySelector('.venueName'))}: ${p.text(v.querySelector('.when'))}`);
  same('closed for good comes first, and an unknown date is not a date', closed, [
    'Old Cedar: Closed for good: already closed when first checked, Nov 9, 2026',
    'Old Birch: Closed for now: noticed Dec 1, 2026, open as of Nov 9, 2026']);
  p.press('Manhattan', '#boroughs button');
  await p.until('a borough narrows every section', () => p.$$('#sections h2:not(.venueName)').map((h) => p.text(h)).join() === 'Opened (1),Closed (1),Reopened (0),New to the guide (0)');
  const href = p.$('#openings .links a').href;
  p.quiet('openings and closings');
  p.dom.window.close();

  p = await open('index.html', { hash: new URL(href).hash });
  await p.until('its link opens that one restaurant in the guide', () => p.list() === 'Hazel');
  same('with a Maps link made from its place_id', p.card('Hazel').querySelector('.links a[href*="/maps/"]')?.href, `https://www.google.com/maps/place/?q=place_id:${ID.hazel}`);
  p.click('#scopeAll');
  same('and the page is not stuck on it', p.text('#total'), '7');
  p.quiet('a linked restaurant');
  p.dom.window.close();
}

/* ---------- the committed guide ---------- */

async function committed() {
  console.log('\nThe committed docs/data');
  const guide = JSON.parse(readFileSync(join(DOCS, 'data', 'restaurants.json'), 'utf8'));
  const kind = (v) => (v === null ? 'null' : Array.isArray(v) ? 'array' : typeof v);
  const want = {};      // field -> the kinds of value the invented rows use, plus null where it may be unknown
  for (const r of GUIDE.restaurants) for (const [k, v] of Object.entries(r)) (want[k] ||= new Set()).add(kind(v));
  for (const k of ['cuisine', 'neighborhood', 'website', 'phone', 'checked', 'lat', 'lng']) want[k].add('null');
  for (const [k, t] of [['also_listed_as', 'array'], ['neighborhood_rw', 'string'], ['opened', 'string'], ['nta', 'null']]) want[k].add(t);
  const odd = new Set();
  for (const r of guide.restaurants) for (const k of Object.keys(want)) if (!want[k].has(kind(r[k]))) odd.add(`${k} is ${kind(r[k])} in ${r.id}`);
  same(`all ${guide.restaurants.length.toLocaleString()} rows have the fields the page reads`, [...odd].slice(0, 4), []);
  check('the counts and dates in meta agree with the rows', guide.meta.restaurants === guide.restaurants.length && guide.meta.prior > 0 && guide.meta.rating_mean > 4 && !Number.isNaN(Date.parse(guide.meta.generated_at)), JSON.stringify(guide.meta).slice(0, 200));
  const winners = guide.restaurants.filter((r) => r.awards.length && r.rating >= 4.5).length;
  const p = await open('index.html', { data: (u) => (/page\.json/.test(u) ? 'committed file' : null) });
  await p.until(`the page opens on its ${winners} award winners rated 4.5+`, () => p.text('#total') === String(winners));
  same('page.json holds the same restaurants, field by field, as restaurants.json', apart(p, readFileSync(join(DOCS, 'data', 'page.json'), 'utf8'), guide), []);
  p.quiet('the real guide');
  p.dom.window.close();
}

let finished = false;
try {
  packGuide();
  await returnVisit(await firstVisit());
  await changesPage();
  await committed();
  finished = true;
} catch (e) {
  check('the run gets to the end', false, [e?.message || String(e), ...problems].join(' | '));
}
console.log(`\n${passed} passed, ${failed} failed\n${finished && !failed ? 'VERIFY PASSED' : 'VERIFY FAILED'}`);
process.exit(finished && !failed ? 0 : 1);

"""The page's controls (docs/app.js), run whole under the `node` on PATH with a stand-in DOM.

Two bugs these prevent (found 2026-12-24):
- After a #place= link from another of the owner's sites opened one restaurant, the search box, the
  quick views, the rating, Open now, an address and Everything all left that one restaurant showing.
- Beside a linked restaurant, the filters were counted over that one place (2026-12-25).
- Ask with an address the lookup could not find said "Showing: Italian" over the old, unfiltered list.
"""
import json
import re
import shutil
import subprocess

import pytest

from nyceats import paths

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

LINKED = "ChIJ_linked_1"

# Just enough DOM for app.js: elements that remember their text, value, children and listeners.
DOM = r"""
class El {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.listeners = {}; this.dataset = {};
    this.style = { setProperty() {} }; this.hidden = false; this.value = ''; this._text = ''; this.options = [];
    this.classList = { toggle() {}, add() {}, remove() {} }; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join(''); }
  set textContent(t) { this._text = String(t); this.children = []; }
  get childNodes() { return this.children; }
  append(...kids) { for (const k of kids) this.children.push(typeof k === 'string' ? document.createTextNode(k) : k); }
  setAttribute(k, v) { this[k] = v; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  fire(type) { for (const fn of this.listeners[type] || []) fn({ target: this, preventDefault() {} }); }
  focus() {}
}
const byId = {};
const get = (id) => (byId[id] = byId[id] || new El('div'));
globalThis.window = globalThis;
globalThis.document = {
  documentElement: new El('html'), head: new El('head'), activeElement: null,
  querySelector: (sel) => get(sel.replace(/^#/, '')), querySelectorAll: () => [],
  getElementById: (id) => byId[id] || null, createElement: (tag) => new El(tag),
  createTextNode: (t) => { const n = new El('#text'); n.textContent = t; return n; }, addEventListener() {},
};
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.location = { hash: HASH, pathname: '/', search: '' };
globalThis.history = { replaceState: (a, b, url) => { location.hash = url.startsWith('#') ? url : ''; } };
globalThis.addEventListener = () => {};
globalThis.ResizeObserver = class { observe() {} };
get('sort').options = ['score', 'distance', 'name'].map((value) => ({ value }));
get('minRating').options = ['4.2', '4.5', '4.7'].map((value) => ({ value }));
get('radius').options = ['1', '0'].map((value) => ({ value }));

const row = (id, name, borough, cuisine, lat, awards = []) => ({ id, name, borough, cuisine, lat, lng: -73.99, awards,
  rating: 4.8, reviews: 100, categories: [], hours: [[0, 0, 0, null, 0, 0]], source: 'google', checked: '2026-12-01', maps_url: -1 });
const ROWS = [row('ChIJ_linked_1', 'Linked Room', 'Queens', 'Thai', 40.60), row('ChIJ_bronx_02', 'Bronx Table', 'Bronx', 'Italian', 40.85),
  row('ChIJ_star_003', 'Star House', 'Manhattan', 'French', 40.735, ['Michelin ★ 2025']),
  row('ChIJ_trat_004', 'Trattoria', 'Manhattan', 'Italian', 40.736)];
const GEO = { 'union square': [-73.99, 40.735], bronx: [-73.99, 40.85] };
const waiting = {};   // address -> answer it later, by hand
globalThis.fetch = async (url) => {
  const json = (body) => ({ ok: true, json: async () => body });
  if (url === 'data/page.json') {
    const keys = Object.keys(ROWS[0]);
    return json({ meta: { restaurants: 4, min_rating: 4.2, by_borough: {}, with_google_details: 4, generated_at: '2026-12-01T00:00:00Z' },
      count: ROWS.length, maps_tails: [], hours_text: {},
      columns: Object.fromEntries(keys.map((k) => [k, ROWS.map((r) => r[k])])) });
  }
  const text = new URL(url).searchParams.get('text');
  if (text in waiting) await new Promise((go) => { waiting[text] = go; });
  if (text === 'offline') throw new Error('Failed to fetch');
  return json({ features: GEO[text] ? [{ geometry: { coordinates: GEO[text] }, properties: { label: text } }] : [] });
};
const settle = () => new Promise((go) => setTimeout(go, 5));
const names = () => get('rows').children.map((r) => r.children[0].children[0].textContent).sort();
const set = (id, value, type) => { get(id).value = value; get(id).fire(type); };
const preset = (label) => get('presets').children.find((b) => b.textContent === label).fire('click');
const ask = (text) => { get('ask').value = text; get('askForm').fire('submit'); };
"""


def page(steps: str, hash_: str = "", extra: str = ""):
    """Load the page at `hash_`, run the JS `steps`, return what they return."""
    docs = paths.ROOT / "docs"
    script = "\n".join([f"const HASH = {json.dumps(hash_)};", DOM, extra,
                        # `module` hidden: family.js would export to it instead of to the page.
                        *(f"((module) => {{ {(docs / f).read_text(encoding='utf-8')}\n}})();"
                          for f in ("core.js", "family.js", "app.js")),
                        f"(async () => {{ await settle(); const out = await (async () => {{ {steps} }})();"
                        " process.stdout.write(JSON.stringify(out)); process.exit(0); })();"])
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


ALL = ["Bronx Table", "Linked Room", "Star House", "Trattoria"]


@pytest.mark.parametrize("control,shown", [
    ("preset('Bronx')", ["Bronx Table"]),
    ("set('q', 'trattoria', 'input')", ["Trattoria"]),
    ("set('minRating', '4.7', 'change')", ALL),
    ("get('openNow').fire('click')", ALL),
    ("get('scopeAll').fire('click')", ALL),
    ("get('scopeAwards').fire('click')", ["Star House"]),
    ("get('near').value = 'union square'; get('nearForm').fire('submit')", ["Star House", "Trattoria"]),
])
def test_every_control_works_from_a_linked_restaurant(control, shown):
    before, after, hash_ = page(f"const was = names(); {control}; await settle(); return [was, names(), location.hash];",
                                f"#place={LINKED}")
    assert before == ["Linked Room"]
    assert after == shown
    assert "place=" not in hash_


@pytest.mark.parametrize("control", ["set('sort', 'name', 'change')", "set('radius', '0', 'change')"])
def test_a_control_that_narrows_nothing_keeps_the_linked_restaurant(control):
    # Sorting never narrows the list, and a distance does not until there is an address.
    assert page(f"{control}; return names();", f"#place={LINKED}") == ["Linked Room"]


@pytest.mark.parametrize("place", ["nowhere at all", "offline"])
def test_ask_applies_its_filters_when_the_address_is_not_found(place):
    # It starts near Union Square: the old address must not stay on under the new question either.
    names, status, hash_ = page(f"ask('Italian near {place}'); await settle();"
                                " return [names(), get('askStatus').textContent, location.hash];",
                                "#near=40.735,-73.99&at=Union+Square&r=1")
    assert names == ["Bronx Table", "Trattoria"]
    assert status == f"Showing: Italian. “{place}” could not be looked up, so distance is not counted."
    assert "near=" not in hash_


def test_ask_near_a_known_place():
    names, status = page("ask('Italian near Union Square'); await settle(); return [names(), get('askStatus').textContent];")
    assert names == ["Trattoria"] and status == "Showing: Italian · near “union square”."


def test_ask_does_not_keep_the_last_question_s_rating():
    """After "Italian at 4.7 rating", "Thai" still showed only 4.7 and up, and nothing said so."""
    first, second, hash_ = page("ask('Italian at 4.7 rating'); await settle(); const one = get('minRating').value;"
                                " ask('Thai'); await settle(); return [one, get('minRating').value, location.hash];")
    assert (first, second) == ("4.7", "4.5")
    assert "min=" not in hash_


def test_a_slow_lookup_does_not_undo_a_later_question():
    assert page("waiting['union square'] = null; ask('Italian near Union Square'); await settle();"
                " ask('Italian near Bronx'); await settle(); waiting['union square'](); await settle();"
                " return [names(), get('nearStatus').textContent];") == [["Bronx Table"], "Near bronx."]


def test_every_filter_box_has_its_own_id():
    """The page hands focus back by id after a tick. "$".."$$$$" shared one id, and so did the three Michelin
    star levels, so ticking $$$ from the keyboard left the focus on $$ (found 2026-12-24)."""
    ids, back = page("""
      const boxes = () => get('facets').children.flatMap((g) => g.children).filter((c) => c.className === 'facetOpt')
        .map((label) => label.children[0]);
      const all = boxes().map((cb) => cb.id);
      return [all, all.map((id) => boxes().findIndex((cb) => cb.id === id))];""", extra="""
      ROWS.forEach((r, i) => { r.price = i + 1; });
      ROWS[0].awards = ['Michelin ★★ 2025']; ROWS[1].awards = ['Michelin ★★★ 2025'];""")
    assert len(ids) >= 10 and back == list(range(len(ids)))


def test_a_filter_beside_a_linked_restaurant_counts_what_it_would_show():
    """Bug this prevents (found 2026-12-25): opened by a link, the filters were counted over that one
    restaurant, so most groups vanished and the rest promised 1 where ticking the box showed more."""
    steps = """
      const box = (name) => get('facets').children.flatMap((g) => g.children).find((l) => l.children[1] && l.children[1].textContent === name);
      const italian = box('Italian'); const promised = italian && italian.children[2].textContent;
      if (italian) { italian.children[0].checked = true; italian.children[0].fire('change'); await settle(); }
      return [promised, names()];"""
    assert page(steps, f"#place={LINKED}") == ["2", ["Bronx Table", "Trattoria"]]


def test_every_page_loads_the_same_version_of_a_file():
    """A changed file with its `?v=` raised on one page only leaves old code beside new on the other (#33, PR 53)."""
    seen = {}
    for f in ("index.html", "changes.html"):
        for name, v in re.findall(r'(?:src|href)="([\w./-]+)\?v=(\d+)"', (paths.ROOT / "docs" / f).read_text(encoding="utf-8")):
            seen.setdefault(name, set()).add(v)
    assert {"core.js", "eats.css"} <= seen.keys() and all(len(v) == 1 for v in seen.values()), seen

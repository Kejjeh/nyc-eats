// google-map.js run against a stand-in for Google Maps that keeps the two behaviours measured on the
// real one (2026-12-25): a fitBounds made before the map's first "idle" is held back and then applied
// over any centre and zoom set meanwhile, and a box of no size fits at zoom 22.
// The bug: a link to one restaurant left Google's map on the whole city while the free map zoomed in.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SOURCE = readFileSync(new URL("../../docs/google-map.js", import.meta.url), "utf8");
const CITY_ZOOM = 10;

async function openMap() {
  let map = null, onMessage = null;
  const fits = (b) => (b.south === b.north && b.west === b.east ? 22 : CITY_ZOOM);
  class Map {
    constructor(_, o) { this.center = o.center; this.zoom = o.zoom; this.idle = false; this.held = null; map = this; }
    fitBounds(b) { if (this.idle) this.apply(b); else this.held = b; }
    apply(b) { this.zoom = fits(b); this.center = { lat: (b.south + b.north) / 2, lng: (b.west + b.east) / 2 }; }
    setCenter(c) { this.center = c; }
    setZoom(z) { this.zoom = z; }
    getZoom() { return this.zoom; }
    addListener() {}
    settle() { this.idle = true; if (this.held) this.apply(this.held); this.held = null; if (this.once) this.once(); this.once = null; }
  }
  class Shape { setMap() {} addListener() {} }
  const element = () => ({ hidden: true, textContent: "", style: {} });
  const page = {
    location: { origin: "https://example.test" },
    document: { getElementById: element, createElement: element, head: { append() {} } },
    google: { maps: { importLibrary: async () => {}, Map, Marker: Shape, Polyline: Shape, SymbolPath: { CIRCLE: 0 },
      event: { addListenerOnce(m, name, fn) { assert.equal(name, "idle"); m.once = fn; } } } },
    addEventListener(name, fn) { if (name === "message") onMessage = fn; },
    encodeURIComponent, navigator: {},
  };
  page.parent = { postMessage() {} };
  vm.runInNewContext(SOURCE, page);
  await page.__gmapInit();
  const show = (fit) => onMessage({ origin: page.location.origin, source: page.parent,
    data: { type: "gmap:show", dots: [], lines: [], stations: [], subwayKey: "all", me: null, fit } });
  return { map, show };
}

const one = { key: "any|A", center: [40.7047, -73.92383], zoom: 16 };
const spot = [40.7047, -73.92383];

test("one restaurant asked for while Google's map is starting is still zoomed in once it has", async () => {
  const { map, show } = await openMap();
  show(one);
  map.settle();
  assert.equal(map.zoom, 16);
  assert.equal(map.center.lat, 40.7047);
  assert.equal(map.center.lng, -73.92383);
});

test("the last thing asked for while starting wins", async () => {
  const { map, show } = await openMap();
  show({ key: "any|", bounds: [[40.6, -74], [40.9, -73.8]] });
  show(one);
  map.settle();
  assert.equal(map.zoom, 16);
});

test("a started map moves at once, and only when the place asked about changes", async () => {
  const { map, show } = await openMap();
  map.settle();
  assert.equal(map.zoom, CITY_ZOOM);
  show(one);
  assert.equal(map.zoom, 16);
  map.setZoom(18);   // the reader zooms in, then changes a filter
  show(one);
  assert.equal(map.zoom, 18);
});

test("two rows at one address stop at the free map's closest zoom", async () => {
  const { map, show } = await openMap();
  map.settle();
  show({ key: "any|B", bounds: [spot, spot] });
  assert.equal(map.zoom, 16);
  show({ key: "any|", bounds: [[40.6, -74], [40.9, -73.8]] });
  assert.equal(map.zoom, CITY_ZOOM);
});

test("no rows leaves the city in view", async () => {
  const { map, show } = await openMap();
  show(null);
  map.settle();
  assert.equal(map.zoom, CITY_ZOOM);
});

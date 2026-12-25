// The Google map for the family's pages, run inside google-map.html (an iframe of the page).
// The page sends what to draw with postMessage; this file draws it and reports clicks back.
// The same file is in nyc-deals and nyc-eats: keep the copies identical.
//
// The key is a browser key, which every visitor can read: in the Google Cloud console it is
// restricted to the Maps JavaScript API and to the websites https://kejjeh.github.io/* (plus
// localhost for testing), and the API has a daily cap on map loads under the free monthly allowance.
// It is not the Places key, which stays out of the repos.
(() => {
  "use strict";
  const KEY = "AIzaSyCW67AGhe2ZlZgObKtzUVfbq6tg_y_wVns";
  const NYC = { south: 40.57, west: -74.03, north: 40.92, east: -73.73 };
  const STATIONS_FROM_ZOOM = 13;
  const CLOSEST_FIT = 16;   // the free map's maxZoom: two rows at one address are a box of no size, which Google fits at 22

  const box = document.getElementById("map");
  const note = document.getElementById("note");
  const tell = (msg) => parent.postMessage(msg, location.origin);
  const tip = document.getElementById("tip");
  const say = (text) => { document.getElementById("note-text").textContent = text; note.hidden = !text; };

  let G = null, map = null, want = null, fitKey = null, subwayKey = null, closeKey = null, me = null, located = null, settled = false;
  let dots = [], lines = [], stations = [];

  addEventListener("message", (e) => {
    if (e.origin !== location.origin || e.source !== parent || !e.data) return;
    if (e.data.type === "gmap:show") { want = e.data; if (map) draw(); }
    if (e.data.type === "gmap:locate") locate();
  });

  // Google calls this when it turns the key down (wrong site, API not enabled, billing off).
  globalThis.gm_authFailure = () => {
    say("Google turned the map key down for this address. The key's website restriction or API list needs a look.");
    tell({ type: "gmap:status", text: "Google refused the map key." });
  };

  if (!KEY) {
    say("The Google map isn't switched on yet: it needs a Google Maps key for this site.");
    tell({ type: "gmap:status", text: "No Google Maps key yet." });
  } else {
    globalThis.__gmapInit = () => init().catch(() => say("Google Maps could not be started. Try again in a minute."));
    const tag = document.createElement("script");
    tag.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(KEY)}&v=weekly&loading=async&callback=__gmapInit`;
    tag.onerror = () => say("Google Maps could not be loaded. Try again in a minute.");
    document.head.append(tag);
  }

  async function init() {
    await google.maps.importLibrary("maps");
    await google.maps.importLibrary("marker");
    G = google.maps;
    map = new G.Map(box, {
      center: { lat: 40.75, lng: -73.94 }, zoom: 11, clickableIcons: false,
      mapTypeControl: false, streetViewControl: false, fullscreenControl: true, gestureHandling: "greedy",   // the wheel zooms, as on the free map
    });
    map.fitBounds(NYC, 0);
    G.event.addListenerOnce(map, "idle", () => { settled = true; look(); });
    map.addListener("zoom_changed", drawStations);
    map.addListener("dragstart", () => { tip.hidden = true; });
    tell({ type: "gmap:ready" });
    if (want) draw();
  }

  function circle(color, scale, edge) {
    return { path: G.SymbolPath.CIRCLE, scale, fillColor: color, fillOpacity: 0.95, strokeColor: edge, strokeWeight: 1.5 };
  }

  // A label on hover, like the free map's (Google's own marker title waits a second and looks like a browser tip).
  function hover(marker, text) {
    marker.addListener("mouseover", (e) => {
      const at = e.domEvent;
      if (!at || at.clientX == null) return;
      tip.textContent = text;
      tip.style.left = `${at.clientX}px`;
      tip.style.top = `${at.clientY}px`;
      tip.hidden = false;
    });
    marker.addListener("mouseout", () => { tip.hidden = true; });
  }

  function draw() {
    const w = want;
    for (const d of dots) d.setMap(null);
    dots = w.dots.map((d, i) => {
      const m = new G.Marker({ map, position: { lat: d.lat, lng: d.lng }, zIndex: 10 + i, cursor: "pointer",
        icon: circle(d.color, d.size || 6, "#ffffff") });
      hover(m, d.title);
      m.addListener("click", () => { tip.hidden = true; tell({ type: "gmap:click", id: d.id }); });
      return m;
    });
    if (me) me.setMap(null);
    me = w.me ? new G.Marker({ map, position: { lat: w.me.lat, lng: w.me.lng }, title: "You", zIndex: 99999, clickable: false,
      icon: circle(w.me.color || "#2a7de1", 7, "#ffffff") }) : null;
    if (w.subwayKey !== subwayKey) {
      subwayKey = w.subwayKey;
      for (const l of lines) l.setMap(null);
      lines = w.lines.map((l) => new G.Polyline({ map, path: l.path.map(([lat, lng]) => ({ lat, lng })),
        strokeColor: l.color, strokeOpacity: 0.85, strokeWeight: 3, clickable: false, zIndex: 1 }));
      closeKey = null;
      drawStations();
    }
    look();
  }

  // Move to what the page asked for. Until the new map's first "idle", Google holds the opening fitBounds
  // back and then applies it over any centre and zoom set meanwhile, so the move waits for that.
  function look() {
    const fit = want && want.fit;
    if (!settled || !fit || fit.key === fitKey) return;
    fitKey = fit.key;
    if (fit.center) { map.setCenter({ lat: fit.center[0], lng: fit.center[1] }); map.setZoom(fit.zoom); }
    else if (fit.bounds) {
      const [[s, west], [n, e]] = fit.bounds;
      map.fitBounds({ south: s, west, north: n, east: e }, 24);
      if (map.getZoom() > CLOSEST_FIT) map.setZoom(CLOSEST_FIT);
    }
  }

  // Stations only once their names can be read, as on the free map.
  function drawStations() {
    if (!map || !want) return;
    const close = map.getZoom() >= STATIONS_FROM_ZOOM;
    if (closeKey === close) return;
    closeKey = close;
    for (const s of stations) s.setMap(null);
    stations = close ? want.stations.map((s) => {
      const m = new G.Marker({ map, position: { lat: s.lat, lng: s.lng }, zIndex: 2, cursor: "default",
        icon: circle("#ffffff", 3.5, "#1d1b17") });
      hover(m, `${s.name} · ${s.label}`);
      return m;
    }) : [];
  }

  function locate() {
    if (!navigator.geolocation || !map) { tell({ type: "gmap:located", ok: false }); return; }
    navigator.geolocation.getCurrentPosition((p) => {
      const here = { lat: p.coords.latitude, lng: p.coords.longitude };
      if (located) located.setMap(null);
      located = new G.Marker({ map, position: here, title: "You", zIndex: 99999, clickable: false, icon: circle("#2a7de1", 7, "#ffffff") });
      map.setCenter(here);
      map.setZoom(15);
      tell({ type: "gmap:located", ok: true });
    }, () => tell({ type: "gmap:located", ok: false }), { timeout: 10000 });
  }
})();

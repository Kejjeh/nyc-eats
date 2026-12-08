"""The Discovery plan: every Google call the guide intends to make, as stable, resumable items.

Three Pools, one per Places SKU, each with its own 950-a-month cap (ADR 0002):

- **details**  Place Details (Enterprise + Atmosphere) for each Seed row, best-rated
               first. The seed has ratings but no hours, website, price or delivery.
- **themed**   Text Search (Enterprise + Atmosphere) for the owner's priorities in
               each borough: tasting menus, prix fixe, omakase and chef's counters,
               fine dining, unusual proteins. Up to 3 pages of 20, rated 4.2+.
- **nearby**   Nearby Search (Enterprise + Atmosphere) on a grid laid over the city's
               own restaurant density (the City spine), 20 most popular per circle.

An item's id never changes, so a run that stops at the cap resumes next month
where it left off.
"""
from __future__ import annotations

import math
from collections import defaultdict

from .spine import BOROUGHS

POOL_SKU = {"details": "place_details_enterprise_atmosphere",
            "themed": "text_search_enterprise_atmosphere",
            "nearby": "nearby_search_enterprise_atmosphere",
            # Fill searches are text searches: they share the themed pool's cap of 950 a month.
            "fill": "text_search_enterprise_atmosphere"}

# (slug, query text, category shown on the site)
THEMES = [
    ("tasting-menu", "tasting menu restaurant", "Tasting menu"),
    ("kaiseki", "kaiseki", "Tasting menu"),
    ("prix-fixe", "prix fixe dinner", "Prix fixe"),
    ("omakase", "omakase", "Omakase & chef's counter"),
    ("chefs-counter", "chef's counter", "Omakase & chef's counter"),
    ("fine-dining", "fine dining restaurant", "Fine dining"),
    ("wagyu", "wagyu", "Unusual proteins"),
    ("wild-game", "wild game venison restaurant", "Unusual proteins"),
    ("goat", "goat dishes restaurant", "Unusual proteins"),
    ("rabbit", "rabbit dish restaurant", "Unusual proteins"),
    ("eel", "eel unagi restaurant", "Unusual proteins"),
    ("octopus", "octopus restaurant", "Unusual proteins"),
    ("uni", "sea urchin uni", "Unusual proteins"),
    ("peking-duck", "peking duck", "Unusual proteins"),
    # Not a dinner theme: it widens omakase's bagel list, which is seeded from places.json (omakase
    # ADR 0008). Most results are bagel_shop and stay out of this guide (not sit-down).
    ("bagels", "bagel shop", "Bagels"),
]
THEME_CATEGORY = {slug: cat for slug, _, cat in THEMES}
MAX_PAGES = 3
MIN_RATING = 4.2
# What a text search asks Google for. Google takes `minRating` in steps of 0.5 and rounds up, so 4.2
# behaved as 4.5: of 938 text-search results to 2026-11-10 none was below 4.5, while 2,741 of the
# guide's 6,433 rows are 4.2-4.49. The step at or below MIN_RATING fetches them; build.py keeps the
# 4.2 cut, so the 4.0-4.19 places this also returns are stored but never shown.
SEARCH_MIN_RATING = math.floor(MIN_RATING * 2) / 2

# Search rectangles. They overlap at the edges and spill into New Jersey and Nassau;
# that is fine, because the borough of each result comes from its ZIP, not from the rectangle.
RECTANGLES = {
    "Bronx": ((40.785, -73.935), (40.917, -73.765)),
    "Manhattan": ((40.700, -74.020), (40.880, -73.905)),
    "Brooklyn": ((40.570, -74.045), (40.740, -73.855)),
    "Queens": ((40.540, -73.965), (40.800, -73.700)),
}
# The Bronx is home (owner, 2026-11-09), so it goes first in every round-robin.
BOROUGH_ORDER = ("Bronx", "Manhattan", "Brooklyn", "Queens")
assert set(BOROUGH_ORDER) == set(BOROUGHS)

# Not sit-down restaurants (ADR 0002 scope). Also sent to Nearby Search as excludedPrimaryTypes.
EXCLUDED_PRIMARY = ["fast_food_restaurant", "cafe", "coffee_shop", "bakery", "ice_cream_shop", "dessert_shop",
                    "meal_takeaway", "sandwich_shop", "juice_shop", "donut_shop", "bagel_shop", "deli",
                    "food_court", "convenience_store", "grocery_store", "bar", "pub", "night_club",
                    "liquor_store", "tea_house", "chocolate_shop", "candy_store", "confectionery"]

M_PER_DEG_LAT = 111_000.0
START_SIDE_M = 3_200.0
SPLIT_ABOVE = 150   # restaurants in a cell: Nearby returns 20, so a busier cell is split
MIN_SIDE_M = 400.0
MIN_IN_CELL = 8     # a cell with fewer inspected restaurants is park, water or industry
# A Nearby search returns at most 20 places. A cell whose search came back with 20 has more
# restaurants than it showed (359 of the first 368 did), so it is split into four quarters, which
# are new plan items; a quarter that also comes back full is split again, down to this side.
FULL_PAGE = 20
MIN_CHILD_SIDE_M = 200.0


def themed_items() -> list[dict]:
    items = []
    for slug, query, _ in THEMES:
        for b in BOROUGH_ORDER:
            (lo_lat, lo_lng), (hi_lat, hi_lng) = RECTANGLES[b]
            items.append({"id": f"themed:{slug}:{b.lower()}", "pool": "themed", "theme": slug, "borough": b,
                          "pages": MAX_PAGES, "body": {
                              "textQuery": query, "pageSize": 20, "minRating": SEARCH_MIN_RATING,
                              "locationRestriction": {"rectangle": {
                                  "low": {"latitude": lo_lat, "longitude": lo_lng},
                                  "high": {"latitude": hi_lat, "longitude": hi_lng}}}}})
    return items


def grid_cells(spine: list[dict]) -> list[dict]:
    """Quadtree over each borough's inspected restaurants: split any cell too busy for one 20-result call."""
    cells = []
    for b in BOROUGH_ORDER:
        pts = [(s["lat"], s["lng"]) for s in spine if s["borough"] == b and s["lat"] and s["lng"]]
        if not pts:
            continue
        # A fixed origin (the borough's search-rectangle corner), not the spine's extent: a spine
        # refresh then moves no cell, so finished nearby items keep their ids and are not re-bought.
        (lat0, lng0), _ = RECTANGLES[b]
        m_per_deg_lng = M_PER_DEG_LAT * math.cos(math.radians(40.75))
        start = defaultdict(list)
        for lat, lng in pts:
            if lat < lat0 or lng < lng0:
                continue  # south or west of the rectangle the borough's searches already use
            y = (lat - lat0) * M_PER_DEG_LAT
            x = (lng - lng0) * m_per_deg_lng
            start[(int(x // START_SIDE_M), int(y // START_SIDE_M))].append((x, y))
        stack = [(i * START_SIDE_M, j * START_SIDE_M, START_SIDE_M, p) for (i, j), p in start.items()]
        while stack:
            x0, y0, side, p = stack.pop()
            if len(p) > SPLIT_ABOVE and side / 2 >= MIN_SIDE_M:
                half = side / 2
                quads = defaultdict(list)
                for x, y in p:
                    quads[(x >= x0 + half, y >= y0 + half)].append((x, y))
                stack += [(x0 + half * qx, y0 + half * qy, half, q) for (qx, qy), q in quads.items()]
            elif len(p) >= MIN_IN_CELL:
                cx, cy = x0 + side / 2, y0 + side / 2
                cells.append({"borough": b, "n": len(p), "side_m": side,
                              "lat": round(lat0 + cy / M_PER_DEG_LAT, 5),
                              "lng": round(lng0 + cx / m_per_deg_lng, 5),
                              "radius_m": round(side * math.sqrt(2) / 2 + 50)})
    return cells


def nearby_items(spine: list[dict]) -> list[dict]:
    """Busiest cells first, boroughs taken in turn (Bronx first), so an early stop is still city-wide."""
    by_b = defaultdict(list)
    for c in grid_cells(spine):
        by_b[c["borough"]].append(c)
    for b in by_b:
        by_b[b].sort(key=lambda c: (-c["n"], c["lat"], c["lng"]))
    ordered = []
    while any(by_b.values()):
        for b in BOROUGH_ORDER:
            if by_b.get(b):
                ordered.append(by_b[b].pop(0))
    return [{"id": f"nearby:{c['lat']:.5f},{c['lng']:.5f},{c['radius_m']}", "pool": "nearby",
             "borough": c["borough"], "spine_restaurants": c["n"], "pages": 1, "body": {
                 "includedTypes": ["restaurant"], "excludedPrimaryTypes": EXCLUDED_PRIMARY,
                 "maxResultCount": 20, "rankPreference": "POPULARITY",
                 "locationRestriction": {"circle": {"center": {"latitude": c["lat"], "longitude": c["lng"]},
                                                    "radius": float(c["radius_m"])}}}}
            for c in ordered]


def details_items(seed: list[dict]) -> list[dict]:
    rows = sorted(seed, key=lambda s: (-(s["rating"] or 0), -(s["reviews"] or 0), s["place_id"]))
    return [{"id": f"details:{s['place_id']}", "pool": "details", "place_id": s["place_id"],
             "borough": s["borough"], "pages": 1} for s in rows]


def _quarters(it: dict) -> list[dict]:
    """The four quarter-cells of a nearby item's square, as nearby items. [] when too small to split."""
    circle = it["body"]["locationRestriction"]["circle"]
    lat, lng, r = circle["center"]["latitude"], circle["center"]["longitude"], circle["radius"]
    side = (r - 50) * math.sqrt(2)
    half = side / 2
    if half < MIN_CHILD_SIDE_M:
        return []
    m_per_deg_lng = M_PER_DEG_LAT * math.cos(math.radians(40.75))
    radius = float(round(half * math.sqrt(2) / 2 + 50))
    out = []
    for dx in (-1, 1):
        for dy in (-1, 1):
            clat = round(lat + dy * half / 2 / M_PER_DEG_LAT, 5)
            clng = round(lng + dx * half / 2 / m_per_deg_lng, 5)
            body = dict(it["body"])
            body["locationRestriction"] = {"circle": {"center": {"latitude": clat, "longitude": clng},
                                                      "radius": radius}}
            out.append({"id": f"nearby:{clat:.5f},{clng:.5f},{int(radius)}", "pool": "nearby",
                        "borough": it["borough"], "spine_restaurants": round(it.get("spine_restaurants", 0) / 4),
                        "pages": 1, "split_from": it["id"], "body": body})
    return out


def split_items(base: list[dict], state: dict) -> list[dict]:
    """Quarters of every nearby item whose finished search came back full, level by level."""
    out, queue, seen = [], list(base), {it["id"] for it in base}
    while queue:
        it = queue.pop(0)
        done = state.get(it["id"])
        if not done or done.get("failed") or done.get("results", 0) < FULL_PAGE:
            continue
        for q in _quarters(it):
            if q["id"] not in seen:
                seen.add(q["id"])
                out.append(q)
                queue.append(q)
    return out


def fill_items(nearby: list[dict], state: dict) -> list[dict]:
    """A text search for 4.2+ restaurants (asked as SEARCH_MIN_RATING) over each full nearby square whose quarters have not run.

    Nearby Search returns 20 places at most and cannot filter by rating, so a third of what it
    finds is below the guide's bar; Text Search takes `minRating` and pages to 60. A full nearby
    square is where restaurants are known to be missing (2026-11-10: 591 of them, 2,363 quarters
    waiting). One fill search per such square, Bronx first, then the boroughs in turn, the square
    whose nearby search found the most new places first. Once a quarter of the square has run,
    Nearby is working through it and the fill item leaves the plan.
    """
    children = defaultdict(list)
    for it in nearby:
        if it.get("split_from"):
            children[it["split_from"]].append(it["id"])
    by_b = defaultdict(list)
    for it in nearby:
        done = state.get(it["id"])
        if not done or done.get("failed") or done.get("results", 0) < FULL_PAGE:
            continue
        if any(c in state for c in children.get(it["id"], [])):
            continue
        by_b[it["borough"]].append(it)
    for b in by_b:
        by_b[b].sort(key=lambda it: (-state[it["id"]].get("new", 0), it["id"]))
    ordered = []
    while any(by_b.values()):
        for b in BOROUGH_ORDER:
            if by_b.get(b):
                ordered.append(by_b[b].pop(0))
    m_per_deg_lng = M_PER_DEG_LAT * math.cos(math.radians(40.75))
    out = []
    for it in ordered:
        circle = it["body"]["locationRestriction"]["circle"]
        lat, lng, r = circle["center"]["latitude"], circle["center"]["longitude"], circle["radius"]
        side = (r - 50) * math.sqrt(2)  # the square the circle was drawn around (grid_cells, _quarters)
        dlat, dlng = side / 2 / M_PER_DEG_LAT, side / 2 / m_per_deg_lng
        out.append({"id": f"fill:{lat:.5f},{lng:.5f},{int(round(side))}", "pool": "fill",
                    "borough": it["borough"], "square_of": it["id"], "pages": MAX_PAGES, "body": {
                        "textQuery": "restaurant", "includedType": "restaurant", "pageSize": 20,
                        "minRating": SEARCH_MIN_RATING, "locationRestriction": {"rectangle": {
                            "low": {"latitude": round(lat - dlat, 6), "longitude": round(lng - dlng, 6)},
                            "high": {"latitude": round(lat + dlat, 6), "longitude": round(lng + dlng, 6)}}}}})
    return out


def build_plan(spine: list[dict], seed: list[dict], state: dict | None = None) -> list[dict]:
    """Every planned call. With `state`, nearby cells that came back full add their quarters, and
    each full square whose quarters have not run yet gets a fill search."""
    base = nearby_items(spine)
    splits = split_items(base, state or {})
    return details_items(seed) + themed_items() + base + splits + fill_items(base + splits, state or {})

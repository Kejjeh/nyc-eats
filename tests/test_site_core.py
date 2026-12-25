"""The page's pure logic (docs/core.js), run under the `node` on PATH. Skipped without node.

Open-now is the one place a bug silently hides good restaurants: a late-night
place whose hours cross midnight, or Saturday night into Sunday, must read as
open, and unknown hours must read as unknown rather than closed.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from nyceats import paths

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run(expr: str):
    core = (paths.ROOT / "docs" / "core.js").read_text(encoding="utf-8")
    script = core + f"\nprocess.stdout.write(JSON.stringify((() => {{ const E = globalThis.EATS; return {expr}; }})()));"
    # Script on stdin and UTF-8 both ways: a Windows command line would mangle the ★ in award names.
    out = subprocess.run([NODE, "-"], input=script, capture_output=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


MON_DINNER = [[1, 17, 30, 1, 22, 0]]
FRI_LATE = [[5, 18, 0, 6, 2, 0]]          # Friday 6 PM to Saturday 2 AM
SAT_LATE = [[6, 18, 0, 0, 1, 0]]          # Saturday 6 PM to Sunday 1 AM: wraps the week


@pytest.mark.parametrize("hours,day,minute,expected", [
    (MON_DINNER, 1, 18 * 60, True),
    (MON_DINNER, 1, 22 * 60, False),        # the close minute itself is closed
    (MON_DINNER, 2, 18 * 60, False),
    (FRI_LATE, 6, 60, True),                # 1 AM Saturday, still Friday's service
    (SAT_LATE, 0, 30, True),                # 12:30 AM Sunday, Saturday's service
    (SAT_LATE, 0, 90, False),
    ([[0, 0, 0, None, None, None]], 3, 700, True),  # open 24 hours
    (None, 1, 600, None),                   # unknown hours: unknown, not closed
    ([], 1, 600, None),
])
def test_is_open_at(hours, day, minute, expected):
    assert run(f"E.isOpenAt({json.dumps(hours)}, {day}, {minute})") == expected


def test_nyc_now_is_new_york_time_whatever_the_machine_zone():
    # 2026-11-10 03:30 UTC is Monday 22:30 in New York (EST, UTC-5).
    assert run("E.nycNow(new Date('2026-11-10T03:30:00Z'))") == {"day": 1, "minute": 22 * 60 + 30}


def test_weighted_rating_matches_the_build():
    assert round(run("E.weightedRating(5.0, 3, 150, 4.85)"), 4) == round((5.0 * 3 + 4.85 * 150) / 153, 4)
    assert run("E.weightedRating(null, 10, 150, 4.5)") is None


def test_distance_and_price_and_links():
    # Grand Central to Arthur Avenue, about 7.3 miles as the crow flies.
    assert 7.0 < run("E.distanceMi(40.7527, -73.9772, 40.8551, -73.8876)") < 8.5
    assert run("E.distanceMi(null, 1, 2, 3)") is None
    assert run("[E.priceLabel(null), E.priceLabel(0), E.priceLabel(3)]") == [None, "Free", "$$$"]
    urls = run("E.deliveryLinks('Café & Co').map(l => l.url)")
    assert all("Caf%C3%A9%20%26%20Co" in u for u in urls)


def test_href_guard_refuses_script_and_relative_urls():
    assert run("[E.isHttpURL('https://x.com'), E.isHttpURL('javascript:alert(1)'), E.isHttpURL('www.x.com')]") \
        == [True, False, False]


def test_award_kind_drops_the_year():
    assert run("E.awardKind('Michelin ★★ 2025')") == "Michelin ★★"


VOCAB = {"boroughs": ["Bronx", "Brooklyn", "Manhattan", "Queens"],
         "neighborhoods": ["Belmont", "Upper East Side-Carnegie Hill", "Hudson Yards-Chelsea-Flatiron-Union Square",
                           "East Village", "Park Slope-Gowanus"],
         "cuisines": ["Italian", "Thai", "Steakhouse", "Korean", "Japanese", "Pizza"],
         "awards": ["Michelin ★", "Michelin ★★", "Bib Gourmand", "Michelin recommended", "James Beard winner",
                    "NYT 100 Best"]}


def ask(text):
    return run(f"E.parseAsk({json.dumps(text)}, {json.dumps(VOCAB)})")


# The city's own neighborhood names, as docs/data/restaurants.json has them.
CITY_HOODS = ["Battery Park City-Lower Manhattan", "Bedford", "Bushwick North", "Bushwick South", "Central Harlem North-Polo Grounds",
              "Central Harlem South", "Clinton", "Clinton Hill", "Co-Op City", "East Harlem North", "East Harlem South",
              "East New York", "East New York (Pennsylvania Ave)", "SoHo-TriBeCa-Civic Center-Little Italy",
              "Stuyvesant Heights", "Upper West Side", "park-cemetery-etc-Queens", "Lincoln Square", "Williamsburg",
              "East Williamsburg", "North Side-South Side", "Lower East Side", "Chinatown", "Turtle Bay-East Midtown"]


@pytest.mark.parametrize("text,hoods", [
    ("thai in SoHo", ["SoHo-TriBeCa-Civic Center-Little Italy"]),            # was "could not place: soho"
    ("harlem", ["Central Harlem North-Polo Grounds", "Central Harlem South"]),
    ("east harlem", ["East Harlem North", "East Harlem South"]),
    ("pizza in Bushwick", ["Bushwick North", "Bushwick South"]),
    ("east new york", ["East New York", "East New York (Pennsylvania Ave)"]),
    ("Hell\u2019s Kitchen thai", ["Clinton"]),
    ("clinton hill", ["Clinton Hill"]),
    ("bed-stuy", ["Bedford", "Stuyvesant Heights"]),
    ("fidi", ["Battery Park City-Lower Manhattan"]),
    # The city's area of that name is only part of what people mean by it.
    ("upper west side", ["Upper West Side", "Lincoln Square"]),
    ("williamsburg", ["Williamsburg", "East Williamsburg", "North Side-South Side"]),  # was 5 places of 280
    ("east williamsburg", ["East Williamsburg"]),
    ("LES", ["Lower East Side", "Chinatown"]),                                # Orchard Street is in "Chinatown"
    ("chinatown", ["Chinatown"]),
    ("midtown east", ["Turtle Bay-East Midtown"]),
    ("co-op city", ["Co-Op City"]),
])
def test_ask_knows_neighborhoods_by_the_names_people_use(text, hoods):
    """Ask answered "could not place" to SoHo, Harlem and Bushwick: the city joins and splits
    neighborhoods, and only parts of five letters or more were known."""
    vocab = dict(VOCAB, neighborhoods=CITY_HOODS)
    a = run(f"E.parseAsk({json.dumps(text)}, {json.dumps(vocab)})")
    assert a["filters"]["neighborhood"] == hoods
    assert a["ignored"] == []


def test_ask_queens_is_the_borough_not_its_parks():
    vocab = dict(VOCAB, neighborhoods=CITY_HOODS)
    a = run(f"E.parseAsk('thai in queens', {json.dumps(vocab)})")
    assert a["filters"] == {"borough": ["Queens"], "cuisine": ["Thai"]}


@pytest.mark.parametrize("text,open_at,rating", [
    ("open at 7.30", 19 * 60 + 30, None),      # read as 7 PM, with "30" left over
    ("open at 4.30", 4 * 60 + 30, None),       # read as rated 4.3+
    ("sushi at 4.5", None, 4.5),
    ("sushi at 7.30", 19 * 60 + 30, None),     # 7 PM, and "30" dropped
    ("sushi around 11.45", 23 * 60 + 45, None),
])
def test_ask_open_at_a_dotted_time(text, open_at, rating):
    a = ask(text)
    assert (a["openAt"], a["minRating"]) == (open_at, rating)
    assert "30" not in a["ignored"]


@pytest.mark.parametrize("text,cuisines", [
    ("steak", ["Steakhouse"]), ("burgers", ["Hamburger"]), ("korean bbq", ["Korean barbecue"]),
    ("bbq", ["Barbecue", "Korean barbecue"]), ("korean", ["Korean"]),
])
def test_ask_knows_cuisines_by_the_words_people_use(text, cuisines):
    """"steak" was "could not place": the city calls the cuisine Steakhouse."""
    vocab = dict(VOCAB, cuisines=["Steakhouse", "Hamburger", "Barbecue", "Korean", "Korean barbecue"])
    a = run(f"E.parseAsk({json.dumps(text)}, {json.dumps(vocab)})")
    assert a["filters"] == {"cuisine": cuisines} and a["ignored"] == []


def test_ask_the_example_from_the_brief():
    a = ask("Italian, $$, open past 10, near Union Square")
    assert a["filters"] == {"price": ["$$"], "cuisine": ["Italian"]}
    assert a["openAt"] == 22 * 60 and a["near"] == "union square" and a["ignored"] == []


def test_ask_places_categories_awards_and_rating():
    a = ask("cheap thai in the Bronx with delivery rated 4.6+")
    assert a["filters"] == {"offers": ["Delivery"], "price": ["$", "$$"], "borough": ["Bronx"], "cuisine": ["Thai"]}
    assert a["minRating"] == 4.6
    a = ask("michelin starred tasting menu in Park Slope")
    assert a["filters"] == {"category": ["Tasting menu"], "award": ["Michelin ★", "Michelin ★★", "Michelin ★★★"],
                            "neighborhood": ["Park Slope-Gowanus"]}
    assert ask("any michelin steakhouses")["filters"] == {
        "award": ["Michelin ★", "Michelin ★★", "Michelin recommended"], "cuisine": ["Steakhouse"]}


def test_ask_neighborhood_parts_and_longest_name_first():
    assert ask("korean in the east village")["filters"] == {"neighborhood": ["East Village"], "cuisine": ["Korean"]}
    assert ask("upper east side omakase")["filters"] == {
        "category": ["Omakase & chef's counter"], "neighborhood": ["Upper East Side-Carnegie Hill"]}


@pytest.mark.parametrize("text,minute", [("open late", 23 * 60), ("open until 2", 120), ("open at 11:30pm", 23 * 60 + 30),
                                         ("open past 9 pm", 21 * 60), ("lunch at 12pm", 12 * 60)])
def test_ask_open_times(text, minute):
    assert ask(text)["openAt"] == minute


@pytest.mark.parametrize("text,minute", [("italian around 8pm", 20 * 60), ("italian by 9:30", 21 * 60 + 30),
                                         ("italian around 8", 20 * 60), ("italian around 7 tonight", 19 * 60),
                                         ("italian open at noon", 12 * 60), ("italian open past midnight", 0)])
def test_ask_a_time_is_not_a_place(text, minute):
    """"around 8pm" was sent to the address lookup as the place "8pm", and noon and midnight were not
    understood (found 2026-12-24)."""
    a = ask(text)
    assert (a["openAt"], a["near"], a["ignored"]) == (minute, None, [])
    assert a["filters"] == {"cuisine": ["Italian"]}


@pytest.mark.parametrize("text", ["italian at 4.6 rating", "italian at least 4.6 stars", "italian above 4.6", "italian rated 4.65"])
def test_ask_a_rating_is_not_a_time(text):
    """"at 4.5" was read as open at 4 AM, which empties the list, and the rating was dropped."""
    a = ask(text)
    assert (a["minRating"], a["openAt"], a["ignored"]) == (4.6, None, [])


@pytest.mark.parametrize("text,prices", [("$$ or $$$ thai", ["$$", "$$$"]), ("$$,$$$ thai", ["$$", "$$$"]),
                                         ("$-$$$ thai", ["$", "$$", "$$$"]), ("$$$ to $$$$ thai", ["$$$", "$$$$"]),
                                         ("$$ thai", ["$$"])])
def test_ask_takes_every_price_named(text, prices):
    """Only the first price counted: "$$ or $$$" showed $$ alone."""
    a = ask(text)
    assert a["filters"] == {"price": prices, "cuisine": ["Thai"]} and a["ignored"] == []


@pytest.mark.parametrize("text", ["thai near union square past 10 italian", "thai near union square around 10pm italian"])
def test_ask_a_place_ends_where_the_time_begins(text):
    """The looked-up place was "union square past 10 italian"."""
    a = ask(text)
    assert (a["near"], a["openAt"], a["ignored"]) == ("union square", 22 * 60, [])
    assert a["filters"] == {"cuisine": ["Italian", "Thai"]} or a["filters"] == {"cuisine": ["Thai", "Italian"]}


@pytest.mark.parametrize("text,near,filters", [
    ("italian around 8 in the east village", None, {"cuisine": ["Italian"], "neighborhood": ["East Village"]}),
    ("italian around 8 near union square", "union square", {"cuisine": ["Italian"]}),
    ("italian by 8 with delivery", None, {"cuisine": ["Italian"], "offers": ["Delivery"]})])
def test_ask_a_bare_hour_before_another_phrase_is_a_time(text, near, filters):
    """Review of PR #38: "around 8 in Astoria" still looked up "8 in astoria" as an address."""
    a = ask(text)
    assert (a["openAt"], a["near"], a["filters"], a["ignored"]) == (20 * 60, near, filters, [])


def test_ask_street_numbers_stay_in_the_address():
    assert ask("italian around 8 Spruce St")["near"] == "8 spruce st"
    assert ask("italian near 350 5th Ave, open now")["near"] == "350 5th ave"


@pytest.mark.parametrize("text,said", [("thai near me", "near me"), ("thai around here", "around here"),
                                       ("thai near my office", "near my office")])
def test_ask_does_not_look_up_the_visitor_as_an_address(text, said):
    """"near me" sent "me" to the address lookup, which can only answer with some other place."""
    a = ask(text)
    assert a["near"] is None and a["ignored"] == [said] and a["filters"] == {"cuisine": ["Thai"]}


@pytest.mark.parametrize("text,said", [("thai near me in the east village", "near me"), ("thai near us, east village", "near us"),
                                       ("thai near my hotel in the east village", "near my hotel")])
def test_ask_near_me_does_not_swallow_the_neighborhood(text, said):
    """"near me in soho" looked up "me in soho" as an address and dropped the neighborhood (review of PR #38)."""
    a = ask(text)
    assert (a["near"], a["ignored"]) == (None, [said])
    assert a["filters"] == {"cuisine": ["Thai"], "neighborhood": ["East Village"]}


@pytest.mark.parametrize("place", ["mercer street", "bythe ave", "myrtle ave"])
def test_ask_a_street_that_starts_like_me_or_my_is_looked_up(place):
    assert ask(f"thai near {place}")["near"] == place


@pytest.mark.parametrize("text,minute", [("open until 4.30 pm", 16 * 60 + 30), ("open until 4.30", 4 * 60 + 30),
                                         ("italian around 8.15 pm", 20 * 60 + 15), ("open past 10.30", 22 * 60 + 30)])
def test_ask_a_time_may_be_typed_with_a_dot(text, minute):
    """"open until 4.30 pm" was read as open at 4 AM, and "until 4.30" as a rating (review of PR #38)."""
    a = ask(text)
    assert (a["openAt"], a["minRating"], a["near"], a["ignored"]) == (minute, None, None, [])


def test_ask_reports_what_it_could_not_place_instead_of_searching_for_it():
    a = ask("romantic italian with a view")
    assert a["filters"] == {"cuisine": ["Italian"]} and a["ignored"] == ["romantic", "view"]
    assert ask("open now")["openNow"] is True


def test_the_page_opens_on_award_winners_and_everything_adds_the_rest():
    # Issue #4 item 4: a grid find with no award is outside the default scope, inside Everything.
    assert run("[E.inScope({awards: ['Michelin ★ 2025']}, 'awards'), E.inScope({awards: []}, 'awards'),"
               " E.inScope({awards: []}, 'all')]") == [True, False, True]


def test_an_unknown_scope_is_a_bug_not_everything():
    assert run("(() => { try { E.inScope({awards: []}, 'award'); return 'no error'; }"
               " catch (e) { return e.message; } })()") == "unknown scope award"


SUBWAY = {
    "routes": {"1": {"name": "1", "color": "#EE352E"}, "A": {"name": "A", "color": "#0062CF"},
               "GS": {"name": "S", "color": "#7C858C"}, "FS": {"name": "S", "color": "#7C858C"}},
    "lines": [{"route": "1", "path": [[40.8, -73.96], [40.81, -73.96]]}, {"route": "A", "path": [[40.8, -73.95], [40.81, -73.95]]}],
    "stations": [{"name": "96 St", "lat": 40.79, "lng": -73.97, "routes": ["1"]},
                 {"name": "Jay St", "lat": 40.69, "lng": -73.98, "routes": ["A"]},
                 {"name": "Shuttle", "lat": 40.7, "lng": -73.9, "routes": ["GS", "FS"]}],
}


def test_subway_choice_keeps_only_the_lines_asked_for():
    """The map's "1 2 3 and 4 5 6" choice must not draw the A, and two shuttles read as one S."""
    sub = json.dumps(SUBWAY)
    all_ = run(f"E.subwayLayer({sub}, 'all')")
    assert [s["label"] for s in all_["stations"]] == ["1", "A", "S"]
    assert all_["lines"][0]["color"] == "#EE352E"
    mine = run(f"E.subwayLayer({sub}, '123456')")
    assert [l["route"] for l in mine["lines"]] == ["1"] and [s["name"] for s in mine["stations"]] == ["96 St"]
    assert run(f"E.subwayLayer({sub}, 'off')") == {"lines": [], "stations": []}
    assert run("E.subwayLayer(null, 'all')") == {"lines": [], "stations": []}   # subway.json failed: map still works


def test_both_maps_look_at_the_same_place():
    """The free map and Google's are fitted from one rule, so side by side they show the same area."""
    assert run("E.mapFit([], {lat: 40.7, lng: -74}, null)") == {"center": [40.7, -74], "zoom": 15}
    assert run("E.mapFit([[40.7, -74]], null, null)") == {"center": [40.7, -74], "zoom": 16}
    assert run("E.mapFit([[40.8, -73.9], [40.7, -74]], null, 'pid')") == {"bounds": [[40.7, -74], [40.8, -73.9]]}
    assert run("E.mapFit([[40.8, -73.9], [40.7, -74]], null, null)") == {"bounds": [[40.57, -74.03], [40.92, -73.73]]}


def test_the_free_map_uses_tiles_that_need_no_key():
    """CARTO's free tiles began showing "API KEY REQUIRED" in 2026 and the map looked broken (2026-12-09).
    The free map uses OpenStreetMap's tiles; Google's map is its own page, in an iframe."""
    docs = Path(__file__).resolve().parent.parent / "docs"
    page = (docs / "index.html").read_text(encoding="utf-8")
    app = (docs / "app.js").read_text(encoding="utf-8")
    assert "cartocdn" not in page + app
    assert "https://tile.openstreetmap.org;" in page and "frame-src 'self';" in page
    assert "https://tile.openstreetmap.org/{z}/{x}/{y}.png" in app

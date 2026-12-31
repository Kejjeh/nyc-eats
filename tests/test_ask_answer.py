"""One answer: what the Ask box picks for 30 questions, scored against answers written beforehand.

tests/fixtures/ask_questions.json holds the questions, what a person means by each (written by hand
before the code) and a frozen sample of the guide, so a data refresh can never fail these. The whole
page answers them (tests/test_page_controls.py), with the clock at Friday, December 18, 2026, 6 PM.
"""
import json

import pytest

from nyceats import paths
from tests.test_page_controls import NODE, page

pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")

FILE = json.loads((paths.ROOT / "tests" / "fixtures" / "ask_questions.json").read_text(encoding="utf-8"))
ROWS = [dict(zip(FILE["columns"], r)) for r in FILE["restaurants"]]
ANSWERABLE = [q for q in FILE["questions"] if q["means"]]
NO_ANSWER = [q for q in FILE["questions"] if not q["means"]]

CLOCK = """
const RealDate = Date;
globalThis.Date = class extends RealDate {
  constructor(...a) { super(...(a.length ? a : ['2026-12-18T23:00:00Z'])); }
};
"""
GUIDE = CLOCK + f"""
ROWS.length = 0;
for (const r of {json.dumps(ROWS)}) ROWS.push({{ maps_url: -1, ...r }});
GEO['union square'] = [-73.9911, 40.7359];
const realFetch = globalThis.fetch;
globalThis.fetch = async (url) => {{
  const res = await realFetch(url);
  if (url !== 'data/page.json') return res;
  const file = await res.json();
  file.meta.prior = {FILE['prior']}; file.meta.rating_mean = {FILE['rating_mean']};
  return {{ ok: true, json: async () => file }};
}};
const box = () => get('answer');
const list = () => (box().children.find((c) => c.tagName === 'OL') || {{ children: [] }}).children;
const picks = () => list().map((li) => li.children[0].textContent);
const lines = () => list().map((li) => li.children.slice(1).map((p) => p.textContent));
const saw = () => ({{ hidden: box().hidden, picks: picks(), title: box().children.length ? box().children[0].textContent : null,
  note: box().children.length ? box().children[1].textContent : null }});
"""


def answers(questions):
    return page("const out = []; for (const q of " + json.dumps(questions) + ") { ask(q); await settle(); out.push(saw()); } return out;",
                extra=GUIDE)


def test_the_page_picks_what_was_expected():
    got = answers([q["ask"] for q in ANSWERABLE])
    wrong = {q["ask"]: (a["picks"], a["note"]) for q, a in zip(ANSWERABLE, got) if a["picks"] != q["picks"]}
    assert len(ANSWERABLE) == 25 and not wrong


def test_a_question_the_guide_cannot_answer_gets_no_picks_and_a_reason():
    got = answers([q["ask"] for q in NO_ANSWER])
    assert len(got) == 5
    for q, a in zip(NO_ANSWER, got):
        assert a["picks"] == [] and not a["hidden"], q["ask"]
        assert a["title"] == "No picks for that" and "didn't understand" in a["note"], q["ask"]


def test_the_expected_picks_follow_from_what_was_meant():
    """A second reading of the sample, without the page's code: each expected pick has the facts the
    question asked for, and no better-rated place that fits was left out."""
    def fits(r, m):
        return (r["rating"] >= m.get("min", 4.5) and r["hours"] is not None
                and all(r[k] in m[k] for k in ("cuisine", "neighborhood", "borough", "price") if k in m)
                and ("category" not in m or set(m["category"]) & set(r["categories"]))
                and ("award" not in m or {a.rsplit(" ", 1)[0] for a in r["awards"]} & set(m["award"]))
                and ("offers" not in m or r[m["offers"]] is True))
    score = lambda r: (r["rating"] * r["reviews"] + FILE["rating_mean"] * FILE["prior"]) / (r["reviews"] + FILE["prior"])
    checked = 0
    for q in ANSWERABLE:
        if {"open", "near"} & set(q["means"]):
            continue        # the clock and the distance have tests of their own
        best = sorted((r for r in ROWS if fits(r, q["means"])), key=score, reverse=True)
        names = list(dict.fromkeys(r["name"] for r in best))
        assert names[:3] == q["picks"], q["ask"]
        checked += 1
    assert checked == 21


def test_each_pick_says_why_and_when_its_hours_were_checked():
    lines = page("ask('Italian, $$, Astoria, open at 9 PM'); await settle(); return lines();", extra=GUIDE)
    assert lines[0] == ["Italian, $$ · Old Astoria, Queens · open at 9:00 PM · 4.9★ from 184 reviews", "Hours checked Nov 10, 2026."]


@pytest.mark.parametrize("ask,part", [
    ("sushi near Union Square", "mi away"), ("Bib Gourmand in Brooklyn", "Bib Gourmand 2025"),
    ("Peruvian in Jackson Heights that takes reservations", "takes reservations"),
    ("tasting menu in the West Village", "Tasting menu"), ("Thai in Elmhurst, open now", "open now"),
])
def test_the_reason_names_what_was_asked_for(ask, part):
    lines = page(f"ask({json.dumps(ask)}); await settle(); return lines();", extra=GUIDE)
    assert lines and all(part in why for why, _ in lines)


def test_unknown_or_undated_hours_are_said():
    steps = """ask('Thai in Elmhurst'); await settle(); return lines().map((l) => l[1]);"""
    dates = page(steps, extra=GUIDE + """
      const thai = ROWS.filter((r) => ['Saranrom Thai', 'Na Rath', 'Hug Esan'].includes(r.name));
      thai[0].hours = null; thai[1].checked = null;""")
    assert sorted(dates) == ["Hours checked Nov 10, 2026.", "Hours on file, check date unknown.", "No hours on file."]


@pytest.mark.parametrize("ask,note", [
    ("Polish in Greenpoint for lunch", " Not checked: lunch."), ("Polish in Greenpoint tonight", " Not checked: tonight."),
    ("Polish in Greenpoint tonight at 8", "rated them."), ("Polish in Greenpoint for dinner", "rated them."),
])
def test_a_word_the_page_skips_is_said_beside_the_picks(ask, note):
    assert page(f"ask({json.dumps(ask)}); await settle(); return saw().note;", extra=GUIDE).endswith(note)


def test_nothing_fits_and_an_unknown_address_give_no_picks():
    empty, lost = page("ask('Ethiopian on City Island'); await settle(); const one = saw();"
                       " ask('sushi near nowhere at all'); await settle(); return [one, saw()];", extra=GUIDE)
    assert (empty["picks"], empty["note"]) == ([], "Nothing rated 4.5+ fits all of it. Each place is listed under one kind of food.")
    assert (lost["picks"], lost["note"]) == ([], "“nowhere at all” could not be looked up. The list below leaves that out.")


def test_the_picks_go_when_another_control_changes_the_question():
    """Picks left over a list they no longer describe would be a wrong answer. The order, "Show more"
    and a saved mark change nothing about the question, so they keep them."""
    kept = page("ask('pizza in the Bronx'); await settle(); set('sort', 'name', 'change'); get('showMore').fire('click');"
                " return saw().hidden;", extra=GUIDE)
    assert kept is False
    for control in ("set('q', 'x', 'input')", "set('minRating', '4.7', 'change')", "get('openNow').fire('click')",
                    "get('scopeAwards').fire('click')", "preset('Bronx')", "get('clearBtn').fire('click')"):
        assert page(f"ask('pizza in the Bronx'); await settle(); {control}; await settle(); return saw();", extra=GUIDE) \
            == {"hidden": True, "picks": [], "title": None, "note": None}, control


def test_a_control_used_during_the_lookup_drops_the_picks():
    assert page("waiting['union square'] = null; ask('sushi near Union Square'); await settle(); const early = saw().hidden;"
                " set('minRating', '4.7', 'change'); waiting['union square'](); await settle(); return [early, saw().hidden];",
                extra=GUIDE) == [True, True]


def test_near_stays_near_when_the_list_shows_any_distance():
    lines = page("set('radius', '0', 'change'); ask('sushi near Union Square'); await settle(); return lines();", extra=GUIDE)
    miles = [float(why.split(" mi away")[0].split(" ")[-1]) for why, _ in lines]
    assert len(miles) == 3 and max(miles) <= 1


def test_the_page_opens_without_picks():
    assert page("return saw();", extra=GUIDE)["hidden"] is True


# ---- confident wrong answers a review found on 2026-12-29 (PR 53): each of these had picks

@pytest.mark.parametrize("ask,why", [
    ("halal Thai in Queens", "one kind of food"), ("vegan Chinese in Manhattan", "one kind of food"),
    ("Thai and Mexican in Queens", "one kind of food"), ("halal Thai in Queens or Brooklyn", "one kind of food"),
    ("Thai or halal Thai in Queens", "one kind of food"), ("Thai, Mexican in Queens", "one kind of food"),
    ("goat in Brooklyn", "“goat”"), ("eel in Brooklyn", "“eel”"), ("octopus", "“octopus”"), ("kaiseki in Manhattan", "“kaiseki”"),
    ("Asian food in Flushing", "“asian”"), ("breakfast in Queens", "“breakfast”"), ("dinner with my family in Astoria", "“family”"),
    ("pizza near Union Square tomorrow at 8", "“tomorrow”"),
    ("pizza in the Bronx on Sunday", "“sunday”"), ("pizza near Union Square on Sunday", "“sunday”"),
])
def test_more_than_the_data_can_tell_gets_no_picks(ask, why):
    labels = "ROWS[0].cuisine = 'Asian'; ROWS[1].cuisine = 'Breakfast'; ROWS[2].cuisine = 'Family';"
    got = page(f"ask({json.dumps(ask)}); await settle(); return saw();", extra=GUIDE + labels)
    assert got["picks"] == [] and why in got["note"], got


def test_the_note_says_what_the_list_below_holds():
    notes = page("const out = []; for (const q of ['Asian in Queens', 'goat in Brooklyn', 'halal Thai', 'quiet Thai']) {"
                 " ask(q); await settle(); out.push(saw().note.split('The list below ')[1]); } return out;",
                 extra=GUIDE + "ROWS[0].cuisine = 'Asian';")
    assert notes == ["has only those labelled that way.", "is wider.", "shows either.", "leaves that out."]


@pytest.mark.parametrize("ask,cuisines", [
    ("Thai or Mexican in Queens", {"Thai", "Mexican"}), ("Thai food or halal in Queens", {"Thai", "Halal"}),
    ("Thai, Mexican or halal in Queens", {"Thai", "Mexican", "Halal"}),
    ("Korean barbecue or Korean", {"Korean barbecue", "Korean"}), ("Korean or Korean barbecue", {"Korean barbecue", "Korean"}),
])
def test_either_of_two_foods_is_a_question_it_can_answer(ask, cuisines):
    got, = answers([ask])
    kind = {r["name"]: r["cuisine"] for r in ROWS}
    assert got["picks"] and {kind[p] for p in got["picks"]} <= cuisines


@pytest.mark.parametrize("ask,at", [
    ("Chinese in Manhattan for lunch at 12", 720), ("lunch at 12:30 in Queens", 750), ("brunch at 11 in Manhattan", 660),
    ("lunch around 1 in Queens", 780), ("late lunch in Manhattan", None), ("open past 10", 1320), ("open past 1", 60),
    ("lunch at 9 pm", 1260), ("late night ramen", 1380), ("lunch or dinner at 8 in Queens", 1200), ("breakfast at 5 in Queens", 300),
    ("breakfast at 1 in Queens", 780),
])
def test_a_lunch_hour_is_in_the_day(ask, at):
    vocab = {"boroughs": ["Manhattan", "Queens"], "neighborhoods": [], "cuisines": ["Chinese", "Ramen"], "awards": []}
    assert page(f"return window.EATS.parseAsk({json.dumps(ask)}, {json.dumps(vocab)}).openAt;") == at


@pytest.mark.parametrize("ask,offers", [
    ("where to go for omakase in Manhattan", None), ("good places to go for ramen", None), ("Thai to go in Queens", ["Takeout"]),
    ("Thai restaurant to go in Queens", ["Takeout"]), ("restaurants to go to for ramen", None), ("Where should I go for ramen?", None),
])
def test_somewhere_to_go_is_not_takeout(ask, offers):
    vocab = {"boroughs": ["Manhattan", "Queens"], "neighborhoods": [], "cuisines": ["Thai", "Ramen"], "awards": []}
    got = page(f"return window.EATS.parseAsk({json.dumps(ask)}, {json.dumps(vocab)});")
    assert got["filters"].get("offers") == offers and got["ignored"] == []


def test_spanish_harlem_is_a_place():
    vocab = {"boroughs": [], "neighborhoods": ["Central Harlem South", "East Harlem North"], "cuisines": ["Spanish"], "awards": []}
    assert page(f"return window.EATS.parseAsk('Spanish Harlem', {json.dumps(vocab)}).filters;") == {"neighborhood": ["East Harlem North"]}


def test_a_lost_star_is_not_a_star():
    stars = """for (const r of ROWS) r.awards = [];
      const [now, before, both] = ROWS.filter((r) => r.cuisine === 'Thai' && r.rating >= 4.5);
      now.awards = ['Michelin ★ 2025']; before.awards = ['Michelin ★ 2021']; both.awards = ['Michelin ★★★ 2014', 'Michelin ★★ 2025'];
      now.rating = before.rating = both.rating = 5; both.reviews = 9999; NAMES = [now.name, both.name].sort();"""
    picks, names, note, why = page("ask('Michelin star Thai'); await settle();"
                                   " return [picks().sort(), NAMES, saw().note, lines().map((l) => l[0])];",
                                   extra="let NAMES;" + GUIDE + stars)
    assert picks == names and "Only the 2025 Michelin guide counts." in note
    assert any(w.endswith("Michelin ★★ 2025") for w in why) and "2014" not in " ".join(why)


def test_the_picks_keep_to_a_rating_above_the_menu_s_highest():
    """The rating menu stops at 4.7, so "rated 4.9" picked places at 4.7."""
    crowd = "ROWS.filter((r) => r.cuisine === 'Thai').forEach((r, i) => { r.rating = i === 1 ? 4.9 : 4.8; r.reviews = i === 1 ? 50 : 9999; NAME = i === 1 ? r.name : NAME; });"
    got, name = page("ask('Thai rated 4.9'); await settle(); return [saw(), NAME];", extra="let NAME;" + GUIDE + crowd)
    assert got["picks"] == [name] and got["note"] == "The only place rated 4.9+ that fits. Each place is listed under one kind of food."
    assert answers(["Seafood on City Island rated 4.9"])[0]["note"].startswith("Nothing rated 4.9+ fits all of it.")


def test_a_pick_shows_its_newest_award():
    why = page("ask('Polish in Greenpoint'); await settle(); return lines().map((l) => l[0]);", extra=GUIDE + """
      for (const r of ROWS) if (r.cuisine === 'Polish') r.awards = ['Michelin ★★★ 2014', 'Bib Gourmand 2025', 'James Beard nominee 2019'];""")
    assert why and all(w.endswith("Bib Gourmand 2025") for w in why)


def test_after_midnight_tonight_is_still_tonight():
    """At half past midnight on Saturday, "open past 2am" asked about Sunday morning."""
    late = GUIDE.replace("2026-12-18T23:00:00Z", "2026-12-19T05:30:00Z") + """
      const thai = ROWS.filter((r) => r.cuisine === 'Thai');
      for (const r of thai) r.hours = [[0, 0, 0, 0, 5, 0]];              // Sunday until 5 AM
      thai[0].hours = [[5, 700, 0, 6, 5, 0]]; thai[0].hours[0][1] = 17;   // Friday 5 PM to Saturday 5 AM
      thai[0].rating = 4.9; NAME = thai[0].name;"""
    picks, name = page("ask('Thai open past 2am'); await settle(); return [picks(), NAME];", extra="let NAME;" + late)
    assert picks == [name]


# ---- what the same review could break without a test noticing

def test_a_pick_links_only_to_a_real_address_and_shows_its_name_as_text():
    steps = "ask('Polish in Greenpoint'); await settle(); return list().map((li) => [li.children[0].tagName, li.children[0].href || null, li.children[0].textContent]);"
    got = page(steps, extra=GUIDE + """
      const polish = ROWS.filter((r) => r.cuisine === 'Polish' && r.neighborhood === 'Greenpoint' && r.rating >= 4.5);
      polish.forEach((r, i) => { r.website = ['https://example.test/', 'javascript:alert(1)'][i % 2]; r.name = `<b>${i}</b>`; });""")
    assert len(got) == 3
    for tag, href, name in got:
        assert name.startswith("<b>")
        assert (tag, href) == ("A", "https://example.test/") or (tag == "A" and href.startswith("https://www.google.com/maps/"))


def test_a_saved_mark_and_the_map_keep_the_same_picks():
    """Drawn again, the picks would be read out again."""
    same = page("ask('pizza in the Bronx'); await settle(); const first = box().children[0];"
                " const mark = get('rows').children[0].children.find((c) => c.className === 'marks').children[0]; mark.fire('click');"
                " const a = box().children[0] === first; get('viewMap').fire('click'); await settle();"
                " return [a, box().children[0] === first, box().hidden];", extra=GUIDE)
    assert same == [True, True, False]


def test_the_count_is_the_places_that_fit():
    note, total = page("ask('pizza in the Bronx'); await settle(); return [saw().note, get('total').textContent];", extra=GUIDE)
    assert note.startswith(f"The best of the {total} rated 4.5+ that fit") and int(total) > 3


# ---- the third review (PR 53): two things asked together, and labels that say less than the word

def few(**rows):
    """Only these places, each a copy of a Thai row, named by its key and changed by its value."""
    base = {"cuisine": "Thai", "borough": "Queens", "neighborhood": "Elmhurst", "price": 2, "rating": 4.6, "reviews": 500,
            "categories": [], "awards": [], "delivery": None, "takeout": None, "reservable": None, "restaurant_week": False}
    made = [{**base, "name": name, "id": name, **change} for name, change in rows.items()]
    return GUIDE + f"""{{ const like = ROWS.find((r) => r.cuisine === 'Thai'); ROWS.length = 0;
      for (const r of {json.dumps(made)}) ROWS.push({{ ...like, ...r }}); }}"""


def ask_few(question, extra):
    return page(f"ask({json.dumps(question)}); await settle(); return {{ ...saw(), why: lines().map((l) => l[0]) }};", extra=extra)


OFFERS = few(both={"delivery": True, "reservable": True}, brings={"delivery": True, "reservable": False, "rating": 4.8},
             unsaid={"delivery": None, "reservable": True, "rating": 4.9}, takeaway={"takeout": True, "delivery": False, "rating": 4.7},
             low={"borough": "Brooklyn", "rating": 4.3})


@pytest.mark.parametrize("ask,picks", [
    ("Thai that delivers and takes reservations", ["both"]), ("Thai, delivery, reservations", ["both"]),
    ("delivery in Queens or Brooklyn with reservations", ["both"]),
    ("Thai that delivers or takes reservations", ["unsaid", "brings", "both"]),
    ("Thai with delivery, takeout or reservations", ["unsaid", "brings", "takeaway"]),
    ("Thai with delivery or takeout and reservations", ["both"]),
])
def test_two_offers_both_hold_unless_one_or_the_other_was_asked(ask, picks):
    assert ask_few(ask, OFFERS)["picks"] == picks


def test_the_reason_never_says_more_of_a_place_than_the_guide_does():
    got = ask_few("Thai that delivers or takes reservations", OFFERS)
    said = [("delivers" in w, "takes reservations" in w) for w in got["why"]]
    assert said == [(False, True), (True, False), (True, True)]
    assert "shows either" not in got["note"]
    assert ask_few("Thai that delivers and takes reservations", OFFERS)["note"].endswith("The list below shows either.")


MEALS = few(omakase={"categories": ["Omakase & chef's counter"], "rating": 4.9}, fancy={"categories": ["Fine dining"], "rating": 4.8},
            fancy_omakase={"categories": ["Fine dining", "Omakase & chef's counter"]}, week={"restaurant_week": True, "rating": 4.7},
            week_menu={"restaurant_week": True, "categories": ["Prix fixe"]})


@pytest.mark.parametrize("ask,picks", [
    ("fancy omakase in Queens", ["fancy_omakase"]), ("omakase in Queens, fine dining", ["fancy_omakase"]),
    ("omakase or fine dining in Queens", ["omakase", "fancy", "fancy_omakase"]),
    ("Restaurant Week prix fixe in Queens", ["week_menu"]), ("Restaurant Week in Queens", ["week", "week_menu"]),
    ("omakase omakase in Queens", ["omakase", "fancy_omakase"]), ("prix fixe omakase in Queens", []),
])
def test_two_kinds_of_meal_both_hold_unless_one_or_the_other_was_asked(ask, picks):
    assert ask_few(ask, MEALS)["picks"] == picks


HONORS = few(star={"awards": ["Michelin ★ 2025"], "rating": 4.9}, bib={"awards": ["Bib Gourmand 2025"], "rating": 4.8},
             both={"awards": ["Michelin ★ 2025", "James Beard winner 2019"]}, named={"awards": ["James Beard nominee 2024"], "rating": 4.7})


@pytest.mark.parametrize("ask,picks", [
    ("Michelin star and James Beard in Queens", ["both"]), ("Michelin star or Bib Gourmand in Queens", ["star", "bib", "both"]),
    ("Michelin Bib Gourmand in Queens", ["bib"]), ("James Beard award in Queens", ["both"]),
    ("James Beard award winners in Queens", ["both"]), ("James Beard in Queens", ["named", "both"]),
])
def test_two_awards_both_hold_and_an_award_is_one_that_was_won(ask, picks):
    got = ask_few(ask, HONORS)
    assert got["picks"] == picks
    if " and " in ask:
        assert got["why"][0].endswith("Michelin ★ 2025 · James Beard winner 2019")


@pytest.mark.parametrize("ask,said", [
    ("sushi or omakase in Queens", ["“sushi”", "“omakase”"]), ("cheap or fancy in Queens", ["“cheap”", "“fancy”"]),
    ("Elmhurst or the Bronx", ["“elmhurst”", "“bronx”"]), ("Thai in Elmhurst or near Union Square", ["“elmhurst”"]),
    ("open now or Thai", ["“thai”"]),
])
def test_one_or_the_other_across_two_filters_gets_no_picks(ask, said):
    """The page's filters hold together, so "Elmhurst or the Bronx" would look for both and find nothing."""
    got = answers([ask])[0]
    assert got["picks"] == [] and "only for both" in got["note"] and all(w in got["note"] for w in said), got


@pytest.mark.parametrize("ask", ["Thai in Queens or Brooklyn", "burgers in Park Slope, $ or $$", "Thai or Mexican in Queens"])
def test_one_or_the_other_within_a_filter_still_gets_picks(ask):
    assert answers([ask])[0]["picks"]


@pytest.mark.parametrize("ask,parts", [
    ("South American food", {"Peruvian", "Colombian"}), ("Latin American", {"Latin American", "Peruvian", "Mexican", "Cuban"}),
    ("Southeast Asian", {"Thai"}), ("Middle Eastern", {"Middle Eastern"}), ("Eastern European", {"Eastern European", "Polish"}),
    ("African", {"Ethiopian"}), ("vegetarian", {"Vegan"}), ("Japanese", {"Japanese"}), ("Asian fusion", {"Asian Fusion"}),
    ("tacos", {"Taco", "Mexican"}),
])
def test_a_label_that_holds_others_means_them_too(ask, parts):
    vocab = {"boroughs": [], "neighborhoods": [], "awards": [], "cuisines": sorted({r["cuisine"] for r in ROWS if r["cuisine"]})}
    kinds = page(f"return window.EATS.parseAsk({json.dumps(ask)}, {json.dumps(vocab)}).filters.cuisine;")
    assert parts <= set(kinds) and (ask != "Japanese" or kinds == ["Japanese"]) and "Asian" not in kinds
    assert answers([ask])[0]["picks"]


@pytest.mark.parametrize("ask", ["noodles in Flushing", "Chinese noodles in Manhattan", "European in Manhattan", "Western in Manhattan",
                                 "soup in Queens", "coffee in Queens", "salads in Queens", "sandwiches in Queens", "dessert in Queens"])
def test_a_word_far_wider_than_its_label_gets_no_picks(ask):
    labels = "".join(f"ROWS[{i}].cuisine = '{c}';" for i, c in enumerate(["European", "Western", "Soup", "Coffee", "Salads", "Sandwiches", "Dessert"]))
    got = page(f"ask({json.dumps(ask)}); await settle(); return saw();", extra=GUIDE + labels)
    assert got["picks"] == [] and "can’t tell which places fit" in got["note"], got


@pytest.mark.parametrize("ask,note", [
    ("Where's the best Polish restaurant in Greenpoint?", "rated them."), ("Where’s good Polish in Greenpoint", "rated them."),
    ("Is there Polish in Greenpoint", "rated them."), ("Polish in Greenpoint open for lunch", " Not checked: lunch."),
    ("Polish in Greenpoint open for dinner", " Not checked: dinner."), ("Polish in Greenpoint open for dinner at 8", "rated them."),
    ("Polish in Greenpoint that has delivery", "rated them."),
])
def test_everyday_ways_to_ask_are_understood(ask, note):
    got = answers([ask])[0]
    assert got["picks"] and got["note"].endswith(note), got

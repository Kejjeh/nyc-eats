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
    assert (empty["picks"], empty["note"]) == ([], "Nothing in the guide fits all of it.")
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

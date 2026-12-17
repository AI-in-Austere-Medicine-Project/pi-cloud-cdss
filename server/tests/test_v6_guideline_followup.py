"""V6_PLAN.md 17.5 and build step 10 (owner, 2026-12-16): follow-up questions inside a guideline.

The conversation keeps the guideline the last answer came from, as it keeps the patient. A follow-up searches that
guideline first; if no passage there clears the floor, it searches every guideline, and the screen says which.
"New patient" clears it. Picking a guideline in the browser, or saying "in the burn guideline ...", sets it
directly. Doses stay masked and go to Pocket; rule 0 and the cards still come before any search."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import v6_lane as lane
import v6_router as vr
import v6_beta as beta
from test_v6_viewer import _pack, home  # noqa: F401  (the fixture)

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="no pinned Pocket checkout")
HOME_PHONE = ("192.168.68.61", 50123)

BURN = "Burn Care"
DRESS = "Burn Wound Management in Prolonged Field Care"
WMS_BURN = "Practice Guideline on Care of Burns in the Wilderness"
PASSAGES = [
    lane.Chunk(BURN, 4, "Cool the burn with clean running water for twenty minutes. Remove rings and watches "
                        "from a burned limb before it swells.", 0.6),
    lane.Chunk(BURN, 7, "Cover the burn wound with a clean dry dressing. Change the dressing on burn wounds "
                        "each day and look for infection.", 0.5),
    lane.Chunk(DRESS, 9, "Change the dressing on burn wounds every day with silver dressings where available. "
                         "Look for infection at every dressing change.", 0.7),
    lane.Chunk("Tactical Combat Casualty Care Guidelines", 7, "Reassess the tourniquet. Convert a tourniquet to a "
                                                              "pressure dressing within two hours when bleeding "
                                                              "is controlled.", 0.6),
]
REF = [lane.Chunk(WMS_BURN, 6, "We recommend over-the-counter analgesics as the first treatment for pain from "
                               "a burn wound.", 0.6, label="Reference")]


class Search:
    """The index: every passage, one guideline's, and every title (Search.within, Search.titles)."""

    def __init__(self, chunks, floor_out=()):
        self.chunks, self.floor_out, self.asked = list(chunks), set(floor_out), []

    def __call__(self, q, source=None):
        self.asked.append((q, source))
        return [lane.Chunk(c.title, c.page, c.text, c.score, under_floor=c.title in self.floor_out, label=c.label)
                for c in self.chunks if source is None or c.title == source]

    def titles(self):
        return sorted({c.title for c in self.chunks})

    def within(self, q, title):
        return self(q, source=title)


class Model:
    def __call__(self, messages):
        return "The findings are on the screen."


def conversation(search=None, reference=None):
    return vr.pinned_conversation(lane.Lane(search=search or Search(PASSAGES), model=Model(), api=API,
                                            reference=reference))


def titles(out):
    return [f.guideline for f in out["screen"].findings]


@needs_pocket
def test_the_conversation_keeps_the_guideline_the_last_answer_came_from():
    c = conversation()
    c.turn("how do I cool a burn")
    assert c.guideline["title"] == BURN


@needs_pocket
def test_a_chosen_guideline_is_searched_first_and_says_so():
    s = Search(PASSAGES)
    c = conversation(s)
    c.guideline = {"title": BURN, "label": "Protocol", "chosen": True}
    out = c.turn("how often do I change the dressing on burn wounds")
    assert set(titles(out)) == {BURN}                      # not the dressing guideline, which scores higher
    assert (out["screen"].searched_in, out["screen"].not_in) == (BURN, None)
    assert out["screen"].text().startswith(f"Searched in: {BURN}")
    assert ("how often do i change the dressing on burn wounds", BURN) in [(q.lower(), t) for q, t in s.asked]


# ── rulings (owner, 2026-12-17): a chosen guideline stays until cleared; a carried one only when it is the best ──

@needs_pocket
def test_a_carried_guideline_is_used_when_its_best_passage_is_the_best_anywhere():
    c = conversation(Search([p for p in PASSAGES if p.title != DRESS]))
    c.turn("how do I cool a burn")
    assert c.guideline == {"title": BURN, "label": "Protocol", "chosen": False}
    out = c.turn("how do I cool a burn and take off rings")   # BURN p.4 (0.6) ties the best anywhere (TCCC 0.6)
    assert out["screen"].searched_in == BURN and set(titles(out)) == {BURN}


@needs_pocket
def test_a_carried_guideline_beaten_elsewhere_searches_every_guideline_and_says_so():
    c = conversation(Search(PASSAGES))
    c.turn("how do I cool a burn")
    out = c.turn("how often do I change the dressing on burn wounds")  # the dressing guideline scores 0.7 > 0.6
    assert DRESS in titles(out)
    assert out["screen"].searched_in is None and out["screen"].not_best_in == BURN
    assert out["screen"].text().startswith(f"Searched every guideline: a passage elsewhere matched better than {BURN}.")
    assert c.guideline["title"] == titles(out)[0] and c.guideline["chosen"] is False


@needs_pocket
def test_a_chosen_guideline_stays_after_an_answer_from_it():
    c = conversation(Search(PASSAGES))
    c.guideline = {"title": BURN, "label": "Protocol", "chosen": True}
    c.turn("how often do I change the dressing on burn wounds")
    out = c.turn("what about the tourniquet")
    assert out["screen"].searched_in == BURN or out["screen"].not_in == BURN
    assert c.guideline == {"title": BURN, "label": "Protocol", "chosen": True}


@needs_pocket
def test_a_chosen_guideline_with_nothing_over_the_floor_searches_every_guideline_and_stays_chosen():
    c = conversation(Search(PASSAGES, floor_out={BURN}))
    c.guideline = {"title": BURN, "label": "Protocol", "chosen": True}
    out = c.turn("how often do I change the dressing on burn wounds")
    assert out["screen"].not_in == BURN and DRESS in titles(out)
    assert c.guideline == {"title": BURN, "label": "Protocol", "chosen": True}


@needs_pocket
def test_when_nothing_there_clears_the_floor_it_searches_every_guideline_and_says_so():
    c = conversation(Search(PASSAGES, floor_out={BURN}))
    c.guideline = {"title": BURN, "label": "Protocol"}
    out = c.turn("how often do I change the dressing on burn wounds")
    assert DRESS in titles(out)
    assert (out["screen"].searched_in, out["screen"].not_in) == (None, BURN)
    assert out["screen"].text().startswith(f"Not in {BURN}: searched every guideline.")
    assert c.guideline["title"] == titles(out)[0]          # the last answer came from there


@needs_pocket
def test_new_patient_clears_it():
    c = conversation()
    c.turn("how do I cool a burn")
    c.turn("new patient")
    assert c.guideline is None
    out = c.turn("how often do I change the dressing on burn wounds")
    assert out["screen"].searched_in is None and out["screen"].not_in is None


@needs_pocket
def test_saying_in_the_burn_guideline_sets_it_directly():
    c = conversation(Search(PASSAGES))
    c.guideline = {"title": "Tactical Combat Casualty Care Guidelines", "label": "Protocol"}
    out = c.turn("in the burn guideline, how often do I change the dressing on burn wounds")
    assert out["screen"].searched_in == BURN and set(titles(out)) == {BURN}
    assert c.guideline == {"title": BURN, "label": "Protocol", "chosen": True}


@needs_pocket
def test_naming_a_guideline_the_packs_do_not_have_changes_nothing():
    c = conversation()
    c.turn("how do I cool a burn")
    c.turn("in the frostbite guideline, how do I rewarm a hand")
    assert c.guideline["title"] == BURN


@needs_pocket
def test_a_reference_guideline_is_searched_in_its_own_pack_and_labelled_so():
    c = conversation(Search(PASSAGES), reference=Search(REF))
    c.guideline = {"title": WMS_BURN, "label": "Reference", "chosen": True}
    out = c.turn("what pain medicine for a burn wound")
    assert out["screen"].searched_in == WMS_BURN
    assert [f.label for f in out["screen"].findings] == ["Reference"] and out["label"] == "Reference"


@needs_pocket
def test_doses_stay_masked_inside_a_guideline():
    dosed = [lane.Chunk(BURN, 12, "For burn pain give ketamine 0.5 mg/kg IV before a dressing change.", 0.6),
             *PASSAGES]
    c = conversation(Search(dosed))
    c.guideline = {"title": BURN, "label": "Protocol", "chosen": True}
    out = c.turn("what for burn pain before a dressing change")
    text = out["screen"].text()
    assert out["screen"].searched_in == BURN and "0.5 mg" not in text and "ketamine" in text.lower()


@needs_pocket
def test_rule_0_and_the_cards_still_come_first():
    c = conversation()
    c.guideline = {"title": BURN, "label": "Protocol"}
    out = c.turn("he's not breathing, I can't ventilate or intubate")
    assert out["rule"] == 0 and out["model_called"] is False


# ── the beta: "Ask this guideline" in the browser ──

@pytest.fixture
def client(home):  # noqa: F811
    convs = []

    def factory():
        convs.append(conversation())
        return convs[-1]
    app = beta.create_app(conversation_factory=factory, notes_path=home / "findings.jsonl",
                          synth_factory=lambda: (lambda text: b"RIFF"))
    t = TestClient(app, client=HOME_PHONE)
    t.convs = convs
    return t


def test_the_browser_offers_ask_this_guideline(client):
    page = client.get("/guidelines").text
    assert page.count('class="ask"') == 3 and "X-Beta-Session" in page and "v6beta-sid" in page


@needs_pocket
def test_asking_a_guideline_from_the_browser_sets_it_for_the_session(client):
    r = client.post("/guideline", json={"pack": "jts", "title": "Burn Care"}, headers={"X-Beta-Session": "phone"})
    assert r.status_code == 200 and r.json()["guideline"]["title"] == "Burn Care"
    assert client.convs[-1].guideline == {"title": "Burn Care", "label": "Protocol", "chosen": True}
    assert client.get("/guideline", headers={"X-Beta-Session": "phone"}).json()["guideline"]["title"] == "Burn Care"


@needs_pocket
def test_search_every_guideline_clears_a_chosen_guideline(client):
    h = {"X-Beta-Session": "phone"}
    client.post("/guideline", json={"pack": "jts", "title": "Burn Care"}, headers=h)
    r = client.delete("/guideline", headers=h)
    assert r.status_code == 200 and r.json()["guideline"] is None
    assert client.convs[-1].guideline is None
    assert client.get("/guideline", headers=h).json()["guideline"] is None


@needs_pocket
def test_only_a_guideline_of_a_pack_served_can_be_asked(client):
    for body in ({"pack": "jts", "title": "Not a guideline"}, {"pack": "wms", "title": "WMS Heat Illness"}):
        assert client.post("/guideline", json=body, headers={"X-Beta-Session": "phone"}).status_code == 404


def test_the_page_shows_which_guideline_a_follow_up_searches():
    assert "searched_in" in beta.PAGE and "not_in" in beta.PAGE and "/guideline" in beta.PAGE
    assert "not_best_in" in beta.PAGE and "Search every guideline" in beta.PAGE and '"DELETE"' in beta.PAGE

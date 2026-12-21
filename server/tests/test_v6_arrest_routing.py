"""Adult cardiac arrest routing (owner, 2026-12-21): the proposal of PR #378 with the owner's rulings and four changes.

- Arrest now, or an arrest rhythm, goes to the signed adult cardiac arrest card (rule 0).
- "No pulse" and "lost the pulse" do not count when a limb or site follows; "arrested" does not count beside
  bleeding or hemorrhage. V-tach without "pulseless", a-fib, a past arrest and post-arrest care do not count.
- Trauma named in this turn: the trauma path (not this card). Trauma only in the record: "Traumatic arrest? Say yes
  or no." Yes: the trauma path. No: this card.
- A child is under 12: a fixed line, never the model. Twelve and over gets this card.
- A weight under 40 kg with no age: "Adult or child?" before the card.
- A dose question that names the drug goes to Pocket directly, not the card.
- Hypothermia, drowning or pregnancy: the card as written, with that circumstance's guideline passages under it. No
  summary.
"""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_rule0 as r0
import v6_router as vr
from tests.test_v6_router import CountingModel, needs_pocket

CARD = "adult_cardiac_arrest"
CHILD_LINE = "Child in cardiac arrest: no signed card yet. Treat by protocol."
ASK_TRAUMA = "Traumatic arrest? Say yes or no."
ASK_AGE = "Adult or child?"


@pytest.mark.parametrize("said", [
    "patient in cardiac arrest", "he's in arrest", "the patient arrested", "he's coding", "code blue",
    "no pulse, not breathing", "we lost the pulse", "she is pulseless", "doing CPR now", "started CPR",
    "CPR in progress", "in v-fib", "vfib on the monitor", "VF on the monitor", "ventricular fibrillation",
    "pulseless v-tach", "pVT on the monitor", "asystole", "he flatlined", "PEA on the monitor",
    "pulseless electrical activity",
    "Currently managing a cardiac arrest patient he's in persistent B fib we maxed out on amiodarone and lidocaine. "
    "Is there any other medication we can try giving and what other treatments do we have available?",
    "b fib and we are doing CPR",
])
def test_an_arrest_now_goes_to_the_card(said):
    assert CARD in r0.life_threats(said), said


@pytest.mark.parametrize("said", [
    "v-tach with a pulse, BP 100/60", "new afib with RVR", "a fib, HR 150", "history of cardiac arrest",
    "prior arrest in 2019", "post-arrest care after ROSC", "we got ROSC, what next", "return of circulation",
    "no pulse in the foot", "no pulse in his left hand", "no radial pulse", "no pedal pulse", "no distal pulse",
    "lost the pulse below the tourniquet", "lost the pulse in the arm after the splint", "no pulse below the splint",
    "bleeding arrested with direct pressure", "the hemorrhage arrested after packing", "b fib",
])
def test_not_an_adult_arrest_now(said):
    assert CARD not in r0.life_threats(said), said


@pytest.mark.parametrize("said", [
    "IED blast, no pulse, doing CPR", "GSW to the chest and he arrested", "traumatic arrest",
    "fell 30 feet, now pulseless", "bleeding out from the leg, lost the pulse",
])
def test_trauma_named_in_the_turn_is_the_trauma_path(said):
    assert CARD not in r0.life_threats(said), said


@pytest.mark.parametrize("said,child", [
    ("6 year old in cardiac arrest", True), ("infant in arrest", True), ("11 yo in vfib", True),
    ("pediatric patient, no pulse, CPR in progress", True), ("12 year old in cardiac arrest", False),
    ("16 yo in asystole", False), ("45 year old in cardiac arrest", False),
])
def test_a_child_is_under_12(said, child):
    d = r0.rule0(said)
    assert d is not None
    assert (CARD in d.cards) is (not child), d
    if child:
        out = r0.answer(d)
        assert out["spoken"] == CHILD_LINE and out["model_called"] is False and out["card_ids"] == []


# ── the conversation ──
def conv(model=None):
    return vr.pinned_conversation(model=model or CountingModel())


@needs_pocket
def test_the_card_is_served_word_for_word():
    a = conv().turn("patient in cardiac arrest, what do we do")
    assert a["card_ids"] == [CARD] and a["label"] == "Signed" and a["model_called"] is False
    assert a["spoken"].startswith("Start CPR and attach the monitor or defibrillator.")


@needs_pocket
def test_trauma_only_in_the_record_asks_and_no_is_this_card():
    c = conv()
    c.turn("hit by an IED an hour ago")
    a = c.turn("now he has no pulse")
    assert a["spoken"] == ASK_TRAUMA and a["card_ids"] == []
    b = c.turn("no")
    assert b["card_ids"] == [CARD], b["spoken"]


@needs_pocket
def test_trauma_only_in_the_record_and_yes_is_the_trauma_path():
    m = CountingModel()
    c = conv(m)
    c.turn("hit by an IED an hour ago")
    assert c.turn("now he has no pulse")["spoken"] == ASK_TRAUMA
    n = len(m.asked)
    b = c.turn("yes")
    # owner, 2026-12-21: yes shows the SMOG Traumatic Arrest passages (test_v6_traumatic_arrest_yes.py), no model
    assert CARD not in (b.get("card_ids") or []) and b["spoken"].startswith("Traumatic arrest") and len(m.asked) == n, b


@needs_pocket
def test_another_turn_drops_the_question():
    c = conv()
    c.turn("hit by an IED an hour ago")
    assert c.turn("now he has no pulse")["spoken"] == ASK_TRAUMA
    a = c.turn("what is the dose of ketamine for pain")
    assert a["spoken"] != ASK_TRAUMA and CARD not in (a.get("card_ids") or [])


@needs_pocket
@pytest.mark.parametrize("answer,card", [("adult", True), ("child", False), ("he's 30", True), ("9 years old", False)])
def test_a_weight_under_40_kg_with_no_age_asks_adult_or_child(answer, card):
    c = conv()
    a = c.turn("35 kg patient in cardiac arrest")
    assert a["spoken"] == ASK_AGE and a["card_ids"] == []
    b = c.turn(answer)
    if card:
        assert b["card_ids"] == [CARD], b["spoken"]
    else:
        assert b["spoken"] == CHILD_LINE and b["model_called"] is False


@needs_pocket
def test_a_weight_said_earlier_counts():
    c = conv()
    c.turn("34kg")
    assert c.turn("no pulse, CPR in progress")["spoken"] == ASK_AGE


@needs_pocket
@pytest.mark.parametrize("said", ["70 kg patient in cardiac arrest", "35 kg 30 year old in cardiac arrest"])
def test_a_weight_with_an_age_or_over_40_kg_is_not_asked(said):
    assert conv().turn(said)["card_ids"] == [CARD]


@needs_pocket
@pytest.mark.parametrize("said,drug", [("what's the epi dose in cardiac arrest", "epinephrine"),
                                       ("amiodarone dose for a v-fib arrest", "amiodarone")])
def test_a_dose_question_that_names_the_drug_goes_to_pocket(said, drug):
    a = conv().turn(said)
    assert a["lane"] == "pocket" and a["card_ids"] == [] and a["model_called"] is False, a["spoken"]


class ScreenModel(CountingModel):
    def __init__(self):
        super().__init__()
        self.searched = []

    def screen_for(self, text, conditions=(), guideline=None):
        self.searched.append(text)
        s = lane.Screen()
        s.findings = [lane.Finding(guideline="Guideline", page=9, text=f"Passage about {text}.")]
        s.drugs = [lane.DrugRow("Epinephrine", "Cardiac Arrest", True, lane.IN_POCKET, ["Cardiac Arrest"])]
        return s


@needs_pocket
@pytest.mark.parametrize("said,word", [("drowning victim in cardiac arrest", "drowning"),
                                       ("hypothermic patient, no pulse, doing CPR", "hypothermia"),
                                       ("pregnant woman in cardiac arrest", "pregnancy")])
def test_a_special_circumstance_shows_its_passages_under_the_card(said, word):
    m = ScreenModel()
    a = conv(m).turn(said)
    assert a["card_ids"] == [CARD] and a["summary"] is None and m.asked == []
    assert m.searched and word in m.searched[0]
    assert [f.text for f in a["screen"].findings] == [f"Passage about {m.searched[0]}."]
    assert a["screen"].drugs == []                       # passages only: no taps beside the signed card


def test_an_arrest_drug_line_is_marked_only_when_maxed_or_not_available():
    import v6_form
    card = r0.load_card(CARD)
    line = next(ln["text"] for ln in r0.card_lines(card) if ln["text"].startswith("Still shockable after that"))
    for how, marked in (("maxed", True), ("not available", True), ("given", False), ("no effect", False)):
        f = v6_form.Form(problem="cardiac arrest", done=[{"kind": "drug", "name": "amiodarone", "how": how, "words": ""}])
        assert bool(v6_form._mark(CARD, line, f)) is marked, how
    epi = next(ln["text"] for ln in r0.card_lines(card) if ln["text"].startswith("Still shockable: shock"))
    f = v6_form.Form(problem="cardiac arrest", done=[{"kind": "drug", "name": "epinephrine", "how": "maxed", "words": ""}])
    assert v6_form._mark(CARD, epi, f) is None           # the epinephrine lines repeat: never marked

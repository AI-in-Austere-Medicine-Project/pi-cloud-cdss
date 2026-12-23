"""A card's "what else" / "what next", and a stated rhythm (owner rulings 4, 2026-12-21).

On a card, "what else" or "what next" speaks the say-back, then only the lines not done that carry a drug, word for
word, then "The full card is on the screen." A stated rhythm drops the other branch's lines from speech; they stay on
the screen.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import v6_form
import v6_lane as lane
import v6_router as vr
from tests.test_v6_router import needs_pocket

CARD = json.loads((pathlib.Path(__file__).parents[1] / "v6_cards" / "adult_cardiac_arrest.json").read_text())
DO = [l["text"] for l in CARD["do_this"]]
WATCH = [l["text"] for l in CARD["watch"]]
VFIB_Q = "cardiac arrest, persistent v-fib, maxed out on amiodarone and lidocaine, what else can I give"
FULL = "The full card is on the screen."


class NoModel:
    def __call__(self, messages, schema=None):
        return {"answer": "x"}


class Reader:
    def __init__(self, forms):
        self.forms = list(forms)

    def read(self, said):
        return self.forms.pop(0) if self.forms else v6_form.Form()


VFIB_FORM = v6_form.Form(problem="cardiac arrest, persistent v-fib",
                         done=[{"kind": "drug", "name": "amiodarone", "how": "maxed", "words": "maxed out on amiodarone",
                                "near": ""},
                               {"kind": "drug", "name": "lidocaine", "how": "maxed", "words": "lidocaine", "near": ""}],
                         asking="what next")


def conv(forms=None):
    c = vr.pinned_conversation(lane.Lane(search=lambda q: [], model=NoModel(), api=vr.pinned_api(), summary_by="off"))
    if forms is not None:
        c.reader = Reader(forms)
    return c


@needs_pocket
def test_the_owners_v_fib_question_keeps_the_whole_card_on_screen():
    a = conv([VFIB_FORM]).turn(VFIB_Q)
    assert [l["text"] for l in a["lines"]] == DO + WATCH            # the full card stays on the screen


@needs_pocket
def test_without_the_form_what_else_speaks_only_the_drug_lines_not_given():
    """Owner, 2026-12-23: a drug just said given is not told again, with no model needed (it was: "nothing is marked done")."""
    a = conv().turn(VFIB_Q)
    assert a["spoken"] == " ".join([DO[0], DO[2], DO[6], DO[10], FULL]), a["spoken"]   # first line: first serve


@needs_pocket
@pytest.mark.parametrize("turn", ["cardiac arrest, asystole", "no pulse, doing CPR, monitor shows PEA",
                                  "cardiac arrest, not shockable"])
def test_a_non_shockable_rhythm_drops_the_shockable_lines_from_speech(turn):
    a = conv().turn(turn)
    for gone in (DO[1], DO[2], DO[4], DO[5], DO[6]):
        assert gone not in a["spoken"], (turn, gone)
    assert DO[7] in a["spoken"] and DO[0] in a["spoken"]
    assert [l["text"] for l in a["lines"]] == DO + WATCH


@needs_pocket
@pytest.mark.parametrize("turn", ["cardiac arrest in v-fib", "no pulse, VF on the monitor", "pulseless v-tach, doing CPR"])
def test_a_shockable_rhythm_drops_the_non_shockable_line_from_speech(turn):
    a = conv().turn(turn)
    assert DO[7] not in a["spoken"] and DO[2] in a["spoken"], (turn, a["spoken"])
    assert [l["text"] for l in a["lines"]] == DO + WATCH


@needs_pocket
def test_the_rhythm_stated_earlier_carries_to_what_next_and_a_new_rhythm_replaces_it():
    c = conv([v6_form.Form(problem="cardiac arrest, v-fib"), v6_form.Form(asking="what next"),
              v6_form.Form(problem="asystole", asking="what next")])
    c.turn("cardiac arrest, v-fib")
    b = c.turn("what next")
    assert DO[7] not in b["spoken"] and DO[2] in b["spoken"] and b["spoken"].endswith(FULL), b["spoken"]
    d = c.turn("now asystole, what next")
    assert DO[7] in d["spoken"] and DO[2] not in d["spoken"], d["spoken"]


@needs_pocket
def test_no_rhythm_and_no_what_next_speaks_the_card_as_before():
    a = conv().turn("cardiac arrest")
    assert DO[1] in a["spoken"] and DO[7] in a["spoken"] and FULL not in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("turn", ["susected tention pneumo, trachea deviated, what now", "cardiac arrest, what next",
                                  "no pulse, what else do I do"])
def test_a_first_question_gets_the_whole_card_spoken(turn):
    """Replay case 21: a first question naming "what now" or "what next" is not a follow-up."""
    a = conv().turn(turn)
    assert FULL not in a["spoken"] and len(a["spoken"]) > 100, a["spoken"]


# ── owner ruling, 2026-12-21: a card's first line is spoken the first time the card is served ──
@needs_pocket
def test_the_first_time_the_card_is_served_its_first_line_is_spoken_then_the_drug_lines():
    a = conv([VFIB_FORM]).turn(VFIB_Q)
    want = " ".join(["Heard: cardiac arrest, persistent v-fib. Already: amiodarone maxed out, lidocaine maxed out. "
                     "Asking: what next.", DO[0], DO[2], DO[6], DO[10], FULL])
    assert a["spoken"] == want, a["spoken"]


@needs_pocket
def test_after_that_what_next_speaks_the_drug_lines_only():
    c = conv([v6_form.Form(problem="cardiac arrest, v-fib"), v6_form.Form(asking="what next")])
    first = c.turn("cardiac arrest, v-fib")
    assert DO[0] in first["spoken"]
    b = c.turn("what next")
    assert DO[0] not in b["spoken"] and DO[2] in b["spoken"] and b["spoken"].endswith(FULL), b["spoken"]


@needs_pocket
def test_a_new_patient_hears_the_first_line_again():
    c = conv([v6_form.Form(problem="cardiac arrest"), v6_form.Form(), v6_form.Form(asking="what next")])
    c.turn("cardiac arrest")
    c.turn("new patient")
    a = c.turn("cardiac arrest, maxed out on amiodarone, what next")
    assert DO[0] in a["spoken"], a["spoken"]

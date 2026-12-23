"""A child in traumatic arrest gets the SMOG Traumatic Arrest passages (owner, 2026-12-21, on the traumatic arrest
packet): p.31 names no age, so a child gets the p.31 passages, not the bare child line. The child line stays for a
child's arrest that is not traumatic.
"""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_router as vr
import v6_rule0
from tests.test_v6_router import needs_pocket
from test_v6_card_child_cardiac_arrest import is_child_card

SMOG = "U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines (SMOG)"
TA = [lane.Chunk(title=SMOG, page=31, score=0.9, heading="TRAUMATIC ARREST", label="Protocol",
                 text="TRAUMATIC ARREST Treatment • Determine if injuries are incompatible with life.")]


class NoModel:
    def __call__(self, messages, schema=None):
        return {"answer": "x"}


def run(*turns):
    c = vr.pinned_conversation(lane.Lane(search=lambda q: list(TA), model=NoModel(), api=vr.pinned_api(),
                                         summary_by="off"))
    return [c.turn(t) for t in turns]


def passages(a):
    return a["spoken"] == vr.TRAUMATIC_ARREST_SHOWN and [(f.guideline, f.page) for f in a["screen"].findings] == [(SMOG, 31)]


@needs_pocket
def test_trauma_in_the_record_asks_and_yes_shows_the_passages():
    out = run("6 year old fell off a roof", "no pulse, doing CPR", "yes")
    assert out[1]["spoken"] == vr.ASK_TRAUMA, out[1]["spoken"]
    assert passages(out[2]), out[2]["spoken"]


@needs_pocket
def test_no_gives_the_child_line():
    out = run("6 year old fell off a roof", "no pulse, doing CPR", "no")
    assert is_child_card(out[2]), out[2]["spoken"]


@needs_pocket
@pytest.mark.parametrize("turn", ["6 year old fell off a roof, no pulse", "child, IED blast, no pulse, doing CPR"])
def test_a_child_arrest_turn_with_trauma_in_it_gets_the_passages_or_the_question(turn):
    a = run(turn)[-1]
    assert passages(a) or a["spoken"] == vr.ASK_TRAUMA, a["spoken"]


@needs_pocket
def test_the_owners_sequence_from_the_home_beta():
    out = run("6 year old", "he fell off a ladder", "he's in cardiac arrest", "yes")
    assert out[2]["spoken"] == vr.ASK_TRAUMA and passages(out[3]), [o["spoken"][:60] for o in out]


@needs_pocket
@pytest.mark.parametrize("turns", [("6 year old", "he's in cardiac arrest"), ("6 year old in cardiac arrest",),
                                   ("6 year old", "epi dose in cardiac arrest")])
def test_a_child_arrest_with_no_trauma_keeps_the_child_line(turns):
    assert is_child_card(run(*turns)[-1])

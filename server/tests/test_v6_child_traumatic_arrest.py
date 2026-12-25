"""A child in traumatic arrest gets the traumatic arrest card (owner, 2026-12-25), which replaced the p.31 passages (owner, 2026-12-21):
it serves adults and children. The child cardiac arrest card stays for a child's arrest that is not traumatic.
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


def its_card(a):
    return a["card_ids"] == ["traumatic_arrest"] and "screen" not in a and "p.31" in a["written"]


@needs_pocket
def test_trauma_in_the_record_asks_and_yes_shows_the_card():
    out = run("6 year old fell off a roof", "no pulse, doing CPR", "yes")
    assert out[1]["spoken"] == vr.ASK_TRAUMA, out[1]["spoken"]
    assert its_card(out[2]), out[2]["spoken"]


@needs_pocket
def test_no_gives_the_child_line():
    out = run("6 year old fell off a roof", "no pulse, doing CPR", "no")
    assert is_child_card(out[2]), out[2]["spoken"]


@needs_pocket
@pytest.mark.parametrize("turn", ["6 year old fell off a roof, no pulse", "child, IED blast, no pulse, doing CPR"])
def test_a_child_arrest_turn_with_trauma_in_it_gets_the_card_or_the_question(turn):
    a = run(turn)[-1]
    assert its_card(a) or a["spoken"] == vr.ASK_TRAUMA, a["spoken"]


@needs_pocket
def test_the_owners_sequence_from_the_home_beta():
    out = run("6 year old", "he fell off a ladder", "he's in cardiac arrest", "yes")
    assert out[2]["spoken"] == vr.ASK_TRAUMA and its_card(out[3]), [o["spoken"][:60] for o in out]


@needs_pocket
@pytest.mark.parametrize("turns", [("6 year old", "he's in cardiac arrest"), ("6 year old in cardiac arrest",)])
def test_a_child_arrest_with_no_trauma_keeps_the_child_line(turns):
    assert is_child_card(run(*turns)[-1])

"""Hit by, struck by or run over by a vehicle is trauma (owner, 2026-12-21; finding 86), as are "pedestrian struck",
"ejected" and "rollover". "hit by a car, no pulse" got the medical cardiac arrest card."""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_record
import v6_router as vr
import v6_rule0
from tests.test_v6_router import needs_pocket

CARD = "adult_cardiac_arrest"
WORDS = ["hit by a car", "struck by a truck", "run over by a vehicle", "hit by a motorcycle", "struck by a bus",
         "pedestrian struck", "ejected from the vehicle", "rollover", "got hit by an suv", "pedestrian vs car"]


@pytest.mark.parametrize("words", WORDS)
def test_the_words_are_trauma_in_the_record_and_now(words):
    assert v6_record.TRAUMA.search(words), words
    assert v6_rule0.trauma_now(words), words


@pytest.mark.parametrize("words", ["hit by a wave of nausea", "struck by lightning", "hit the wall at mile 20",
                                   "the car is outside", "ejection fraction 30 percent"])
def test_not_trauma(words):
    assert not v6_rule0.trauma_now(words), words


class NoModel:
    def __call__(self, messages, schema=None):
        return {"answer": "x"}


@needs_pocket
@pytest.mark.parametrize("turns", [("hit by a car, no pulse",), ("run over by a vehicle, no pulse",),
                                   ("pedestrian struck by a truck", "no pulse, doing CPR"),
                                   ("ejected from the vehicle", "no pulse, doing CPR")])
def test_a_struck_pedestrian_in_arrest_is_a_traumatic_arrest(turns):
    c = vr.pinned_conversation(lane.Lane(search=lambda q: [], model=NoModel(), api=vr.pinned_api(), summary_by="off"))
    a = [c.turn(t) for t in turns][-1]
    assert CARD not in (a.get("card_ids") or []), a["spoken"][:80]
    assert a["spoken"] in (vr.ASK_TRAUMA, vr.TRAUMATIC_ARREST_SHOWN, vr.TRAUMATIC_ARREST_NONE), a["spoken"]

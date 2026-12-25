"""Traumatic arrest (owner, 2026-12-21, from the home beta): "Traumatic arrest?" answered "yes" gave "No safe answer".

On yes, the answer is the traumatic arrest card (owner, 2026-12-25), which replaced the SMOG p.31 passages. Nothing is searched and no
model is called. Never the bare hold line. The same for an arrest turn that names its trauma.
"""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_router as vr
from tests.test_v6_router import needs_pocket

API = vr.pinned_api()
SMOG = "U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines (SMOG)"
TA = [lane.Chunk(title=SMOG, page=31, score=0.9, heading="TRAUMATIC ARREST", label="Protocol",
                 text="TRAUMATIC ARREST Treatment • Determine if injuries are incompatible with life. Control "
                      "massive hemorrhage and perform bilateral needle decompression."),
      lane.Chunk(title=SMOG, page=40, score=0.8, heading="BURNS", label="Protocol",
                 text="Burns: cool the burn with clean water and cover it with a dry dressing.")]


class NoModel:
    def __call__(self, messages, schema=None):
        raise AssertionError("the model was called")


def conv(chunks):
    searched = []

    def search(q):
        searched.append(q)
        return list(chunks)
    ln = lane.Lane(search=search, model=NoModel(), api=API, summary_by="off")
    return vr.pinned_conversation(ln), searched


def its_card(a):
    return a["card_ids"] == ["traumatic_arrest"] and a["label"] == "Signed" and "screen" not in a and a["model_called"] is False \
        and "p.31" in a["written"] and a["spoken"] != lane.NO_ANSWER


@needs_pocket
@pytest.mark.parametrize("chunks", [TA, []])
def test_yes_shows_the_card_with_or_without_the_page(chunks):
    c, searched = conv(chunks)
    c.turn("hit by an IED an hour ago")
    assert c.turn("now he has no pulse")["spoken"] == vr.ASK_TRAUMA
    searched.clear()
    assert its_card(c.turn("yes")) and not searched


@needs_pocket
def test_an_arrest_turn_that_names_its_trauma_shows_the_same_card():
    c, _ = conv(TA)
    assert its_card(c.turn("IED blast, no pulse, doing CPR"))

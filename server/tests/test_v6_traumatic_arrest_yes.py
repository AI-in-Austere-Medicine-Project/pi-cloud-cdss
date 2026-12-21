"""Traumatic arrest (owner, 2026-12-21, from the home beta): "Traumatic arrest?" answered "yes" gave "No safe answer".

On yes, the search is the arrest turn and the record (not the word "yes"), and the answer shows the SMOG Traumatic
Arrest passages. Never the bare hold line. The same for an arrest turn that names its trauma.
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


@needs_pocket
def test_yes_shows_the_smog_traumatic_arrest_passages():
    c, searched = conv(TA)
    c.turn("hit by an IED an hour ago")
    assert c.turn("now he has no pulse")["spoken"] == vr.ASK_TRAUMA
    searched.clear()
    a = c.turn("yes")
    assert a["spoken"] != lane.NO_ANSWER and "Traumatic Arrest" in a["spoken"], a["spoken"]
    assert [(f.guideline, f.page) for f in a["screen"].findings] == [(SMOG, 31)]
    assert a["model_called"] is False and a["summary"] is None
    assert searched and all("no pulse" in q and "ied" in q.lower() and q.strip().lower() != "yes" for q in searched)


@needs_pocket
def test_an_arrest_turn_that_names_its_trauma_shows_the_same_passages():
    c, _ = conv(TA)
    a = c.turn("IED blast, no pulse, doing CPR")
    assert [(f.guideline, f.page) for f in a["screen"].findings] == [(SMOG, 31)], a["spoken"]
    assert a["spoken"] != lane.NO_ANSWER


@needs_pocket
def test_with_no_passage_it_still_never_gives_the_bare_hold_line():
    c, _ = conv([])
    c.turn("hit by an IED an hour ago")
    c.turn("now he has no pulse")
    a = c.turn("yes")
    assert a["spoken"] != lane.NO_ANSWER and a["spoken"].startswith("Traumatic arrest"), a["spoken"]

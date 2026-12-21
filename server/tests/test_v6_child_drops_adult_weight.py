"""A stated child drops a carried adult weight (owner, 2026-12-21, from the home beta).

After an 80 kg adult, "6 year old in cardiac arrest" left the record as "6 years; child; 80 kg", and a dose question
then worked a dose from 80 kg for the child (fentanyl for pain IV: "Fentanyl eighty micrograms"). As Pocket's rule
does for a child word: a turn that states a child (a child word, or an age under 18) and no weight drops a carried
weight a child cannot have (40 kg and over), and the weight is asked again. A weight that fits a child stays.
"""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_router as vr
from tests.test_v6_router import needs_pocket


class NoModel:
    def __call__(self, messages, schema=None):
        return {"answer": "x"}


def conv():
    ln = lane.Lane(search=lambda q: [], model=NoModel(), api=vr.pinned_api(), summary_by="off")
    return vr.pinned_conversation(ln)


def run(*turns):
    c = conv()
    return c, [c.turn(t) for t in turns]


@needs_pocket
@pytest.mark.parametrize("child", ["6 year old in cardiac arrest", "6 year old", "a six year old boy",
                                   "now it's a 6 year old", "18 month old", "it's a child"])
def test_a_stated_child_drops_the_carried_adult_weight(child):
    c, _ = run("80 kg adult", child)
    assert c.record.weight_kg is None and "80 kg" not in c.record.line(), c.record.line()


@needs_pocket
@pytest.mark.parametrize("drug, route", [("fentanyl for pain", "iv"), ("ketamine for pain", "iv"),
                                         ("naloxone for opiate overdose", "iv")])
def test_no_dose_is_worked_out_from_the_80_kg_for_the_child(drug, route):
    c, out = run("80 kg adult", "6 year old", drug, route, "yes")
    said = " ".join(o["spoken"] for o in out[2:]).lower()
    assert "eighty kilos" not in said and "Weight?" in " ".join(o["spoken"] for o in out[2:]), said
    assert not any(o.get("pocket") and o["pocket"].get("kind") == "dose" for o in out[2:]), said


@needs_pocket
def test_the_same_when_the_child_is_said_with_the_dose_question():
    c, out = run("80 kg adult", "6 year old fentanyl for pain iv")
    assert c.record.weight_kg is None and "eighty kilos" not in out[-1]["spoken"].lower(), out[-1]["spoken"]


@needs_pocket
def test_a_childs_own_weight_said_with_the_child_stays():
    c, _ = run("80 kg adult", "6 year old 20 kg")
    assert c.record.weight_kg == 20


@needs_pocket
def test_a_carried_weight_that_fits_a_child_stays():
    c, _ = run("20 kg", "6 year old")
    assert c.record.weight_kg == 20


@needs_pocket
def test_an_adult_age_keeps_the_weight():
    c, _ = run("80 kg", "40 year old")
    assert c.record.weight_kg == 80

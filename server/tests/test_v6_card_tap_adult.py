"""The adult cardiac arrest card's taps say "adult" (owner ruling 6, 2026-12-21).

In a code, "epi dose in cardiac arrest" took three turns: the question, "Weight?", then confirm. The signed adult
entry is the same for every adult, so the adult card sends "adult" with its tap, unless the record holds a child or a
weight under 40 kg. Pocket then reads back "adult" for a fixed dose and asks no weight (every entry the card taps
is one fixed adult amount). A stated adult age counts as adult for a fixed-dose entry.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import v6_lane as lane
import v6_router as vr
from tests.test_v6_router import needs_pocket

CARD = json.loads((pathlib.Path(__file__).parents[1] / "v6_cards" / "adult_cardiac_arrest.json").read_text())
TAPS = {l["tap"]["drug"]: l["tap"] for l in CARD["do_this"] if l.get("tap")}
EPI = TAPS["epinephrine"]


class NoModel:
    def __call__(self, messages, schema=None):
        return {"answer": "x"}


def conv():
    return vr.pinned_conversation(lane.Lane(search=lambda q: [], model=NoModel(), api=vr.pinned_api(), summary_by="off"))


@needs_pocket
def test_the_card_tap_reads_back_adult_and_asks_no_weight():
    c = conv()
    c.turn("cardiac arrest")
    a = c.tap(EPI["drug"], EPI["use"], EPI.get("route"))
    assert a["spoken"] == "Epinephrine, Cardiac Arrest, eye vee, adult. Confirm?", a["spoken"]
    assert c.turn("confirm")["spoken"].startswith("Epinephrine one milligram"), "the dose"


@needs_pocket
@pytest.mark.parametrize("turn", ["epi dose in cardiac arrest", "what's the epinephrine dose, he's in cardiac arrest"])
def test_a_dose_question_in_an_arrest_takes_two_turns(turn):
    c = conv()
    a = c.turn(turn)
    assert a["spoken"] == "Epinephrine, Cardiac Arrest, eye vee, adult. Confirm?", a["spoken"]
    assert c.turn("confirm")["spoken"].startswith("Epinephrine one milligram")


@needs_pocket
@pytest.mark.parametrize("drug", sorted(TAPS))
def test_every_tap_on_the_card_is_a_fixed_adult_dose_and_asks_no_weight(drug):
    """EMS-073, -011, -139, -143 and -030 are each one fixed adult amount."""
    c = conv()
    c.turn("cardiac arrest")
    t = TAPS[drug]
    a = c.tap(t["drug"], t["use"], t.get("route"))
    assert a["spoken"].endswith(", adult. Confirm?") and "Weight" not in a["spoken"], (drug, a["spoken"])


@needs_pocket
def test_a_stated_adult_age_counts_as_adult_for_a_fixed_dose():
    c = conv()
    c.turn("40 year old")
    c.turn("cardiac arrest")
    a = c.tap(EPI["drug"], EPI["use"], EPI.get("route"))
    assert a["spoken"].endswith("Confirm?") and "Weight" not in a["spoken"], a["spoken"]


@needs_pocket
@pytest.mark.parametrize("first", ["30 kg", "6 year old", "it's a child"])
def test_no_adult_when_the_record_holds_a_child_or_a_weight_under_40(first):
    c = conv()
    c.turn(first)
    a = c.tap(EPI["drug"], EPI["use"], EPI.get("route"))
    assert "adult" not in a["spoken"].lower(), (first, a["spoken"])


@needs_pocket
def test_a_tap_from_another_answer_is_unchanged():
    c = conv()
    a = c.tap("fentanyl", "pain management")
    assert "adult" not in a["spoken"].lower() and a["spoken"] == "Which route: eye vee, eye em or intranasal?" or \
        a["spoken"] == "Weight?", a["spoken"]

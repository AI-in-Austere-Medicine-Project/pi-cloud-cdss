"""A child in the record is a child in cardiac arrest (found 2026-12-21 while reproducing finding 81).

"6 year old", then "cardiac arrest" (or "cardiac arrest" answering Pocket's "Which indication"), served the adult
cardiac arrest card to the child. The arrest turn's own age decides; with none, the record's age (under 12 is a
child, as the owner ruled for the arrest), then a child word the medic said earlier.
"""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_router as vr
import v6_rule0
from tests.test_v6_router import needs_pocket

CARD = "adult_cardiac_arrest"


class NoModel:
    def __call__(self, messages, schema=None):
        return {"answer": "x"}


def run(*turns):
    c = vr.pinned_conversation(lane.Lane(search=lambda q: [], model=NoModel(), api=vr.pinned_api(), summary_by="off"))
    return [c.turn(t) for t in turns][-1]


def is_child_line(a):
    return a["spoken"].startswith(v6_rule0.CHILD_ARREST) and CARD not in (a.get("card_ids") or [])


@needs_pocket
@pytest.mark.parametrize("turns", [
    ("80 kg adult", "6 year old", "cardiac arrest"),
    ("6 year old", "no pulse, doing CPR"),
    ("18 month old", "he's in cardiac arrest"),
    ("it's a child", "cardiac arrest"),
    ("6 year old", "epinephrine dose", "cardiac arrest"),
])
def test_a_child_in_the_record_gets_the_child_line_not_the_adult_card(turns):
    a = run(*turns)
    assert is_child_line(a), (turns, a["spoken"][:120])


@needs_pocket
@pytest.mark.parametrize("turns", [
    ("40 year old", "cardiac arrest"),
    ("6 year old", "new patient", "cardiac arrest"),
    ("it's a child", "a 30 year old in cardiac arrest"),
])
def test_an_adult_or_a_new_patient_gets_the_adult_card(turns):
    a = run(*turns)
    assert CARD in (a.get("card_ids") or []), (turns, a["spoken"][:120])

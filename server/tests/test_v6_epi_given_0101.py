"""Finding 183 (owner, 2027-01-01): with the anaphylaxis card open, IM epinephrine reported as given is never read back as a new dose.
It gets the same answer as "gave epi IM, what next"."""
from __future__ import annotations

import pytest

import v6_router as vr
from test_v6_listening_0101 import chat, needs_pocket

OPEN = ["anaphylaxis, 50 year old, 80 kg", "anaphylaxis", "bee sting, throat swelled up, 30 kg, 8 year old"]
REPORTS = ["gave epi IM", "Gave epi IM.", "epi IM given", "he got IM epi", "IM epi on board", "gave IM epinephrine", "epinephrine IM administered", "she's had IM epi",
           "IM epi is in", "we already gave IM epi", "medic did IM epi", "epi IM times two", "I gave epi I.M.", "used the epipen", "gave epi IM, still wheezing"]


def answer(*turns):
    out, conv = chat(*turns)
    return out[-1], conv


@needs_pocket
@pytest.mark.parametrize("card", OPEN)
@pytest.mark.parametrize("said", REPORTS)
def test_a_report_gets_the_what_next_answer(card, said):
    want, _ = answer(card, "gave epi IM, what next")
    a, conv = answer(card, said)
    assert (a["spoken"], a.get("card_ids")) == (want["spoken"], want.get("card_ids")), a["spoken"]
    assert "epinephrine" in conv.gave
    assert "milligram" not in conv.turn("confirm")["spoken"]


@needs_pocket
@pytest.mark.parametrize("before", ["epi IV", "IM epi"])
@pytest.mark.parametrize("said", ["gave IM epi", "I already gave epi IM", "he got IM epi"])
def test_a_report_to_an_open_question_is_not_read_back(before, said):
    a, _ = answer("anaphylaxis, 50 year old, 80 kg", before, said)
    assert "Confirm?" not in a["spoken"], a["spoken"]


@needs_pocket
def test_a_drip_asked_for_after_it_is_the_drip():
    a, conv = answer("anaphylaxis, 50 year old, 80 kg", "gave epi IM, epi drip")
    assert "infusion" in a["spoken"] and "Confirm?" in a["spoken"], a["spoken"]
    assert "epinephrine" in conv.gave


@needs_pocket
@pytest.mark.parametrize("said", ["Epi IM", "IM epi", "give IM epi now", "gave epi IM, give another IM epi"])
def test_a_request_is_still_read_back(said):
    a, _ = answer("anaphylaxis, 50 year old, 80 kg", said)
    assert "Confirm?" in a["spoken"] or a["spoken"] == vr.ASK_EPI, a["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["no epi IM given yet", "IM epi didn't work", "should I give IM epi", "I need IM epi", "can we start an epi drip"])
def test_not_a_report_is_as_it_was(said):
    want, _ = answer("anaphylaxis, 50 year old, 80 kg", "gave epi IM, what next")
    a, conv = answer("anaphylaxis, 50 year old, 80 kg", said)
    assert a["spoken"] != want["spoken"] and "epinephrine" not in conv.gave, a["spoken"]


# ── something else in the same turn is not lost ──

@needs_pocket
@pytest.mark.parametrize("said", ["he's not breathing", "no pulse", "now he's seizing", "he's bleeding badly from the leg"])
def test_a_life_threat_in_the_same_turn_wins(said):
    want, _ = answer("anaphylaxis, 50 year old, 80 kg", "gave epi IM", said)
    a, conv = answer("anaphylaxis, 50 year old, 80 kg", f"gave epi IM, {said}")
    assert a.get("card_ids") == want.get("card_ids") and a["spoken"].split(".")[0] == want["spoken"].split(".")[0], (a["spoken"], want["spoken"])
    assert "epinephrine" in conv.gave


@needs_pocket
def test_an_order_to_give_it_is_not_a_report():
    a, _ = answer("anaphylaxis, 50 year old, 80 kg", "give IM epi after the albuterol")
    assert "No better" not in a["spoken"], a["spoken"]

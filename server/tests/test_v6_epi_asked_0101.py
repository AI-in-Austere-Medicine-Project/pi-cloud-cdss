"""Owner, 2027-01-01. With the anaphylaxis card open, a question whether epinephrine was given is not a report: it is answered as
"what next" is, nothing crossed off and no new dose. A reply to "IM or infusion?" that reports the shot as given gets the answer to
"gave epi IM, what next"."""
from __future__ import annotations

import pytest

import v6_router as vr
from test_v6_listening_0101 import chat, needs_pocket

O = "anaphylaxis, 50 year old, 80 kg"
OPEN = [O, "anaphylaxis", "bee sting, throat swelled up, 30 kg, 8 year old"]
QUESTIONS = ["did you give IM epi", "did he get IM epi", "has she had IM epi", "have you given IM epi", "was IM epi given", "who gave IM epi", "did she use her epi pen",
             "did he get IM epi?", "IM epi given?", "Has the patient had IM epi?", "when did you give IM epi", "did you give epi", "is the IM epi in"]
REPORTS = ["already gave IM", "gave the shot already", "tried IM", "shot's done", "did the IM", "IM done", "IM's in", "shot in", "had a shot", "IM x1",
           "IM didn't work", "the epi pen didn't work", "IM isn't working", "gave him the shot", "he got IM", "she had the shot"]


def answer(*turns):
    out, conv = chat(*turns)
    return out[-1], conv


def same(a, b):
    assert (a["spoken"], a.get("card_ids")) == (b["spoken"], b.get("card_ids")), a["spoken"]


@needs_pocket
@pytest.mark.parametrize("card", OPEN)
@pytest.mark.parametrize("said", QUESTIONS)
def test_a_question_is_a_what_next_with_nothing_crossed_off(card, said):
    a, conv = answer(card, said)
    same(a, answer(card, "what next")[0])
    assert "epinephrine" not in conv.gave, conv.gave
    assert "milligram" not in conv.turn("confirm")["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", QUESTIONS)
def test_a_question_as_the_reply(said):
    a, conv = answer(O, "epi IV", said)
    same(a, answer(O, "what next")[0])
    assert "epinephrine" not in conv.gave


@needs_pocket
@pytest.mark.parametrize("card", OPEN)
@pytest.mark.parametrize("said", REPORTS)
def test_a_reply_that_reports_the_shot(card, said):
    a, conv = answer(card, "epi IV", said)
    same(a, answer(card, "gave epi IM, what next")[0])
    assert "epinephrine" in conv.gave
    assert "milligram" not in conv.turn("confirm")["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["IM", "the shot", "another shot"])
def test_these_still_go_to_the_dose(said):
    a, conv = answer(O, "epi IV", said)
    assert "eye em" in a["spoken"] and "Confirm?" in a["spoken"], a["spoken"]
    assert "epinephrine" not in conv.gave


@needs_pocket
@pytest.mark.parametrize("said", ["got shot", "he's been shot in the leg", "had a flu shot"])
def test_another_kind_of_shot_is_no_answer(said):
    a, conv = answer(O, "epi IV", said)
    assert "Confirm?" not in a["spoken"] and "epinephrine" not in conv.gave, a["spoken"]


@needs_pocket
def test_a_question_and_a_life_threat():
    a, _ = answer(O, "did you give IM epi, he's not breathing")
    assert a["spoken"] == answer(O, "he's not breathing")[0]["spoken"], a["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["can you give IM epi", "when should I give IM epi"])
def test_not_a_question_about_the_past(said):
    a, _ = answer(O, said)
    assert "No better" not in a["spoken"]
    assert (a["spoken"] == answer(O, "what next")[0]["spoken"]) is False, a["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["did you give IM epi, give it now", "did he get IM epi, yes"])
def test_a_question_with_a_filler_keeps_the_card(said):
    a, conv = answer(O, said)
    same(a, answer(O, "what next")[0])
    assert "epinephrine" not in conv.gave


@needs_pocket
@pytest.mark.parametrize("said", ["had the first IM", "had the first shot"])
def test_had_the_first_one_is_a_report(said):
    a, conv = answer(O, "epi IV", said)
    same(a, answer(O, "gave epi IM, what next")[0])
    assert "epinephrine" in conv.gave

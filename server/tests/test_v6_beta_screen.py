"""v6-beta screen (owner, 2026-12-21, from the home beta).

7. A working indicator: a spinner with a line saying what it is doing, the Ask button disabled until the answer
   arrives, and a seconds counter.
8. A button for every question it asks: Yes and No; Adult and Child. Typing the answer still works.
"""
from __future__ import annotations

import re

import pytest

import v6_beta as beta
import v6_record
import v6_router as vr
from test_v6_beta import ask, client, needs_pocket, notes  # noqa: F401  (fixtures)

YES_NO = [{"label": "Yes", "say": "yes"}, {"label": "No", "say": "no"}]
ADULT_CHILD = [{"label": "Adult", "say": "adult"}, {"label": "Child", "say": "child"}]


# ── 7. the working indicator ──
def test_the_page_has_a_spinner_a_line_and_a_seconds_counter():
    p = beta.PAGE
    assert 'id="busy"' in p and "@keyframes spin" in p
    assert 'id="busy-line"' in p and 'id="busy-secs"' in p


def test_the_ask_button_is_disabled_until_the_answer_arrives_and_a_second_ask_is_refused():
    p = beta.PAGE
    script = re.search(r"async function run\(path,body\)\{(.*?)\n\}", p, re.S).group(1)
    assert "ask.disabled=true" in script and "finally" in script and "ask.disabled=false" in script
    assert "if(busyAt)return" in script         # no second question while one is open


def test_the_line_says_what_it_is_doing():
    p = beta.PAGE
    for words in ("Answering", "Asking Pocket for the dose", "Starting a new patient"):
        assert words in p


# ── 8. a button for every question ──
@pytest.mark.parametrize("spoken, want", [
    (vr.ASK_TRAUMA, YES_NO),
    (v6_record.ASK_NEW, YES_NO),
    ("80 kg noted for the earlier patient. " + v6_record.ASK_NEW, YES_NO),
    (vr.ASK_AGE, ADULT_CHILD),
    ("Adult? Say adult, or give the age or the weight.", ADULT_CHILD),
    ("Is the patient breathing? Say yes or no.", YES_NO),
])
def test_every_question_it_asks_has_its_buttons(spoken, want):
    assert beta.answer_json({"spoken": spoken}, "q", "id")["choices"] == want


def test_an_answer_that_asks_nothing_has_no_buttons_and_pocket_keeps_its_own():
    assert beta.answer_json({"spoken": "Start CPR."}, "q", "id")["choices"] == []
    own = {"spoken": "Confirm?", "pocket": {"choices": [{"label": "Confirm", "say": "confirm"}]}}
    assert beta.answer_json(own, "q", "id")["choices"] == []


def test_the_page_shows_the_buttons_and_a_tap_sends_the_words():
    p = beta.PAGE
    assert "a.choices" in p and 'run("/ask",{text:ch.say})' in p


@needs_pocket
def test_typing_the_answer_still_works_and_the_button_sends_the_same(client):
    ask(client, "hit by an IED an hour ago")
    a = ask(client, "now he has no pulse")
    assert a["choices"] == YES_NO
    b = ask(client, a["choices"][0]["say"])
    assert b["spoken"].startswith("Traumatic arrest"), b["spoken"]

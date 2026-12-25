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
    assert b["spoken"].startswith("Injuries incompatible with life"), b["spoken"]      # the signed card (owner, 2026-12-25)


# ── 9. "New patient?" with a card in the same answer (owner, 2026-12-23; finding 118), and "Mother or baby?" ──
MOTHER_BABY = [{"label": "Mother", "say": "mother"}, {"label": "Baby", "say": "baby"}]


@pytest.mark.parametrize("spoken, want", [
    ("New patient? Start CPR and attach the monitor or defibrillator.", YES_NO),
    ("New patient? Traumatic arrest: the SMOG Traumatic Arrest passages are on the screen.", YES_NO),
    ("New patient. The record is cleared.", []), ("Same patient. The record is kept.", []),
    ("Mother or baby?", MOTHER_BABY), ("Put a limb tourniquet on. Mother or baby?", MOTHER_BABY)])
def test_new_patient_before_a_card_and_mother_or_baby_have_their_buttons(spoken, want):
    assert beta.answer_json({"spoken": spoken}, "q", "id")["choices"] == want


def test_pockets_own_choices_wait_while_new_patient_is_asked():
    a = {"spoken": "New patient? Start CPR.", "pocket": {"choices": [{"label": "IV", "say": "IV"}]}}
    assert beta.answer_json(a, "q", "id")["choices"] == []         # Pocket's own, as before


@needs_pocket
def test_the_buttons_answer_it_beside_the_card(client):
    ask(client, "80 kg male, broken leg")
    a = ask(client, "got another guy here, no pulse")
    assert a["card_ids"] and a["spoken"].startswith(v6_record.ASK_NEW) and a["choices"] == YES_NO
    assert ask(client, a["choices"][0]["say"])["spoken"] == v6_record.CLEARED
    ask(client, "new patient")
    ask(client, "80 kg male, broken leg")
    a = ask(client, "got another guy here, no pulse")
    assert ask(client, a["choices"][1]["say"])["spoken"].startswith(v6_record.KEPT)
    ask(client, "new patient")
    a = ask(client, "she just gave birth, not breathing")
    assert a["choices"] == MOTHER_BABY and ask(client, a["choices"][1]["say"])["choices"] == YES_NO

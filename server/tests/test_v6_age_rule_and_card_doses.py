"""Owner, 2026-12-24. A stated time is an age only with "old", "yo" or the like, or right beside the person; when it is unclear and the
card or the dose depends on it, "Adult or child?" is asked. "Baby 5 days" is a newborn. While a signed card is open, the dose of a drug
on that card is that card's own Pocket entry: "epi dose" after the anaphylaxis card is the IM dose, never the arrest dose."""
from __future__ import annotations

import pytest

import v6_ages
import v6_record as rec
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat

CHILD = "child_cardiac_arrest"
ASK_AGE = "Adult or child?"


def last(*turns):
    return chat(*turns)[0][-1]


# ── 1. a time is not an age ──

TIMES = ["on warfarin 6 years", "he's on warfarin 6 years", "been on insulin 9 years", "38 weeks, contractions", "contractions, 38 weeks", "she's 38 weeks, contractions",
         "on dialysis for 6 years", "he's 6 years sober", "on keppra fifteen years", "a marine, 6 years", "woman, 30 weeks", "taking metformin 5 years"]


@needs_pocket
@pytest.mark.parametrize("said", TIMES)
def test_these_are_not_ages(said):
    out, conv = chat(f"{said}, no pulse")
    assert out[0]["card_ids"] == [ARREST], out[0]["spoken"][:80]
    assert conv.record.age_years is None and not conv.record.patient.is_child
    assert last(said, "no pulse")["card_ids"] == [ARREST]
    _, conv = chat(f"80 kg, {said}", "ketamine dose for pain")
    assert conv.record.weight_kg == 80 and not conv.record.patient.is_child and conv.record.age_years is None


@pytest.mark.parametrize("said, who", [
    ("6 year old", "child"), ("6 yo", "child"), ("6 y/o", "child"), ("6 years of age", "child"), ("he's 8 months", "child"), ("a boy, 9 years", "child"), ("a boy 9 years", "child"),
    ("my son is 6 years", "child"), ("9 month baby", "child"), ("6 year male", "child"), ("40 year male", "adult"), ("patient is 7 years", "child"), ("aged 6 years", "child"),
    ("age 6 years", "child"), ("she's 6 years", "child"), ("he's about 6 years", "child"), ("6 years", "child"), ("8 months", "child"), ("6 years, 20 kg", "child"),
    ("20 kg, 6 years", "child"), ("ketamine dose 6 years 20 kg", "child"), ("child seizing, 6 years", "child"), ("45 years, chest pain", "adult"), ("a 6 year asthmatic boy", "child"),
    ("he's 2 years 3 months old", "child"), ("the kid's 6 years, on keppra 3 years", "child"), ("infant, 3 months", "child"), ("he's 8 months with a fever", "child")])
def test_these_are_ages(said, who):
    assert r0.arrest_age(said) == who and not v6_ages.unclear(said), v6_ages.without_times(said)


UNCLEAR = ["6 years, no pulse", "no pulse, 6 years", "pilot 7 years, no pulse", "she's 36 weeks, no pulse", "no pulse 9 months", "patient 3 weeks, no pulse", "insulin 9 years, no pulse"]


@needs_pocket
@pytest.mark.parametrize("said", UNCLEAR)
def test_unclear_asks_before_the_card(said):
    out, conv = chat(said)
    assert out[0]["spoken"] == ASK_AGE and not out[0]["card_ids"], out[0]["spoken"][:80]
    assert conv.record.age_years is None and not conv.record.patient.is_child
    assert last(said, "adult")["card_ids"] == [ARREST]
    assert last(said, "child")["card_ids"] == [CHILD] and last(said, "he's 6 years old")["card_ids"] == [CHILD]
    assert last(said, "6")["card_ids"] == [CHILD] and last(said, "40")["card_ids"] == [ARREST]


@needs_pocket
def test_unclear_over_two_turns_and_by_the_pulse_question():
    assert last("pilot 7 years", "no pulse")["spoken"] == ASK_AGE and last("pilot 7 years", "no pulse", "adult")["card_ids"] == [ARREST]
    out, _ = chat("pilot 7 years, not breathing", "no", "child")
    assert [a["spoken"] for a in out[:2]] == [ASK, ASK_AGE] and out[2]["card_ids"] == [CHILD]
    assert last("pilot 7 years", "40 year old", "no pulse")["card_ids"] == [ARREST]
    assert last("6 year old", "pilot 7 years", "no pulse")["card_ids"] == [CHILD]             # already known
    assert last("pilot 7 years", "new patient", "no pulse")["card_ids"] == [ARREST]
    assert last("pilot 7 years", "chest pain")["spoken"] != ASK_AGE                          # nothing depends on it


@needs_pocket
def test_unclear_asks_before_a_dose():
    out, conv = chat("pilot 7 years, 80 kg", "ketamine dose for pain", "adult")
    assert out[1]["spoken"] == ASK_AGE and out[2]["lane"] == "pocket" and "child" not in out[2]["spoken"], out[2]["spoken"]
    assert conv.record.weight_kg == 80 and conv.record.patient.adult_said
    out, conv = chat("pilot 7 years, 80 kg", "ketamine dose for pain", "child")
    assert out[1]["spoken"] == ASK_AGE and conv.record.patient.is_child and out[2]["spoken"] == "Weight?"     # a child is not 80 kg
    assert last("pilot 7 years, 20 kg", "ketamine dose for pain")["spoken"] != ASK_AGE                       # 20 kg: Pocket reads a child
    a = last("pilot 7 years, no pulse, epi dose", "adult")
    assert "Cardiac Arrest, eye vee, adult" in a["spoken"]
    assert last("pilot 7 years, can't ventilate, can't intubate")["spoken"] == ASK_AGE
    assert last("pilot 7 years, can't ventilate, can't intubate", "adult")["lane"] == "pocket"


@needs_pocket
def test_the_open_question_is_kept_like_the_others():
    out, conv = chat("pilot 7 years, no pulse", "yes")
    assert out[1]["spoken"] == ASK_AGE and conv.turn("adult")["card_ids"] == [ARREST]
    a = last("80 kg, broken leg", "got another one here, pilot 7 years, no pulse")
    assert a["spoken"].startswith(rec.ASK_NEW) and ARREST not in a["card_ids"] and CHILD not in a["card_ids"]
    assert last("80 kg, broken leg", "got another one here, pilot 7 years, no pulse", "yes")["spoken"].endswith(ASK_AGE)


# ── 2. newborns ──

@pytest.mark.parametrize("said, want", [("baby 5 days", True), ("infant 3 weeks", True), ("baby five days", True), ("a baby, 5 days", True), ("baby is 5 days", True), ("5 day baby", True),
                                        ("infant 4 weeks", True), ("infant 5 weeks", False), ("baby 3 months", False), ("baby, fever 3 days", None), ("baby vomiting, 3 days", None),
                                        ("baby sick for 5 days", None), ("5 day old", True), ("five day old", True)])
def test_the_newborn(said, want):
    assert r0.newborn(said) is want, v6_ages.without_times(said)


@needs_pocket
def test_the_newborn_hears_the_newborn_line():
    for turns in (("baby 5 days, no pulse",), ("infant 3 weeks, no pulse",), ("baby 5 days", "no pulse")):
        a = last(*turns)
        assert a["lines"][0]["text"].startswith("Newborn:") and "Newborn: start CPR" in a["spoken"], a["spoken"][:80]
    assert "Newborn:" not in last("infant 5 weeks, no pulse")["spoken"]


# ── 3. the open card's own entry ──

IM = "Epinephrine, Anaphylaxis or Respiratory Distress, eye em, eighty kilos. Confirm?"


@needs_pocket
@pytest.mark.parametrize("asked", ["epi dose", "how much epi", "what's the epinephrine dose", "second dose of epi", "epi dose IM", "epi dose again", "what dose of epi do i give him"])
def test_epi_after_the_anaphylaxis_card_is_the_im_dose(asked):
    out, conv = chat("anaphylaxis, 80 kg", asked)
    assert out[-1]["spoken"] == IM, out[-1]["spoken"]
    assert conv.turn("confirm")["spoken"].startswith("Epinephrine zero point three milligrams")
    assert last("anaphylaxis, 6 year old, 20 kg", asked)["spoken"] == "Epinephrine, Anaphylaxis, eye em, child, six years, twenty kilos. Confirm?"
    assert last("anaphylaxis", asked)["spoken"] == "Weight?" and last("anaphylaxis", asked, "80 kg")["spoken"] == IM


@needs_pocket
def test_never_the_arrest_dose_after_the_anaphylaxis_card():
    for turns in (("anaphylaxis, 80 kg", "epi dose"), ("anaphylaxis, 80 kg", "gave epi", "epi dose"), ("ate peanuts, lips swelling, wheezing", "epi dose, 80 kg"),
                  ("anaphylaxis, 80 kg", "what next", "epi dose"), ("bee sting, face swelling", "yes", "epi dose")):
        assert "Cardiac Arrest" not in last(*turns)["spoken"], turns
    assert last("baby 5 days, 3 kg, anaphylaxis", "epi dose")["spoken"] == "No signed dose at this weight."      # Pocket's own limit
    assert "Cardiac Arrest, eye vee, adult" in last("anaphylaxis", "no pulse", "epi dose")["spoken"]       # now the arrest card is open


@needs_pocket
@pytest.mark.parametrize("card, asked, want", [
    ("no pulse, 80 kg", "epi dose", "Epinephrine, Cardiac Arrest, eye vee, eighty kilos"), ("no pulse, 80 kg", "amiodarone dose", "Amiodarone, Cardiac Arrest V-Fib or Pulseless V-tach, eye vee"),
    ("no pulse, 6 year old, 20 kg", "amiodarone dose", "Amiodarone, Cardiac Arrest V-Fib or Pulseless V-tach, eye vee, child"),
    ("no pulse, 6 year old, 20 kg", "lidocaine dose", "Lidocaine, V-Fib or pVT Arrest"), ("no pulse, 80 kg", "how much lidocaine", "Lidocaine, V-Fib or pVT Arrest"),
    ("anaphylaxis, 80 kg", "albuterol dose", "Albuterol, Bronchospasm, nebuliser"), ("anaphylaxis, 80 kg", "epi drip dose", "Epinephrine, Anaphylaxis or Respiratory Distress infusion")])
def test_the_cards_own_entry_is_read_back(card, asked, want):
    a = last(card, asked)
    assert a["spoken"].startswith(want) and a["spoken"].endswith("Confirm?"), a["spoken"]


@needs_pocket
@pytest.mark.parametrize("card, asked", [("anaphylaxis, 80 kg", "dexamethasone dose"), ("anaphylaxis, 80 kg", "how much benadryl"), ("seizing, 80 kg", "midazolam dose"),
                                         ("seizing, 6 year old, 20 kg", "versed dose"), ("not breathing, has a pulse, 80 kg", "narcan dose")])
def test_a_use_is_not_asked_when_the_card_settles_it(card, asked):
    a = last(card, asked)
    assert a["lane"] == "pocket" and a["spoken"].startswith("Which route"), a["spoken"]


@needs_pocket
def test_when_the_card_does_not_settle_it():
    def same(card, asked, *, no="Cardiac Arrest, eye vee"):
        return last(card, asked)["spoken"]
    assert "Which indication" in same("anaphylaxis, 80 kg", "ketamine dose")                          # not on the card
    assert "Cardiac Arrest" in same("anaphylaxis, 80 kg", "epi dose for cardiac arrest")               # another use is named
    assert "Bradycardia" in last("no pulse, 80 kg", "got pulses back", "epi dose")["spoken"]            # the arrest is over
    assert "Which indication" in last("anaphylaxis, 80 kg", "new patient, 80 kg", "epi dose")["spoken"]
    assert "eye em" not in same("anaphylaxis, 80 kg", "epi dose IV")                                   # the card's is IM
    assert last("anaphylaxis, no pulse, 80 kg", "epi dose")["spoken"].startswith(("Which indication", "Epinephrine, Cardiac Arrest"))
    assert last("newborn, 3 kg, no pulse", "epi dose")["spoken"].count("Cardiac Arrest, eye vee, child") == 0

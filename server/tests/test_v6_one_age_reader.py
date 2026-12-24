"""Owner, 2026-12-24. WRONG DOSE: "age 6", "he's 6" and "born 20 minutes ago" got the adult arrest card. One reader (v6_ages.read) gives
the age to the cards, the record and the dose, so they cannot disagree. A number that is not an age is not read as one; when it is not
clear, "Adult or child?" is asked. No age said at all is the adult card, as before."""
from __future__ import annotations

import pytest

import v6_ages
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, needs_pocket
from test_v6_pulse_questions import chat

CHILD = "child_cardiac_arrest"
ASK_AGE = "Adult or child?"


def last(*turns):
    return chat(*turns)[0][-1]


AGES = [  # said, years
    ("age 6", 6), ("aged 6", 6), ("he's 6", 6), ("he is 10", 10), ("my daughter is 7", 7), ("patient is 5", 5), ("my son is 4", 4), ("he's six", 6), ("she is about 7", 7),
    ("my daughter is seven", 7), ("the kid's 9", 9), ("age: 6", 6), ("age is 6", 6), ("he just turned 6", 6), ("a boy, 6", 6), ("male, 6", 6), ("6 male", 6), ("they're 8", 8),
    ("he's 6 and diabetic", 6), ("he's 6 and a half", 6), ("he's 5 or 6", 5), ("she's 11", 11), ("he's 12", 12), ("he's 45", 45), ("age 45", 45), ("my wife is 36", 36), ("he is sixty five", 65),
    ("6 year old", 6), ("six year old", 6), ("six-year-old", 6), ("6 yo", 6), ("6yo", 6), ("6 y/o", 6), ("6 y.o.", 6), ("6 yom", 6), ("6yoF", 6), ("45 yof", 45), ("a year old", 1),
    ("2 and a half year old", 2.5), ("2.5 year old", 2.5), ("he's 2 years 3 months old", 2.25), ("8 month old", 8 / 12), ("eight month old", 8 / 12), ("he's 8 months", 8 / 12),
    ("6 m/o", .5), ("102 years old", 102), ("a boy, 9 years", 9), ("5 to 6 year old", 5), ("age 5-6", 5), ("born 6 years ago", 6), ("born 5 months ago", 5 / 12), ("he's 6, asthma for 2 years", 6)]


@pytest.mark.parametrize("said, years", AGES)
def test_the_reader(said, years):
    a = v6_ages.read(said)
    assert a.years == pytest.approx(years, abs=.02) and not a.unclear, a
    assert a.kind == ("child" if years < 12 else "adult")


@needs_pocket
@pytest.mark.parametrize("said, years", AGES)
def test_the_card_the_record_and_the_dose_agree(said, years):
    child = years < 12
    out, conv = chat(f"{said}, no pulse")
    assert out[0]["card_ids"] == [CHILD if child else ARREST], out[0]["spoken"][:80]
    assert r0.arrest_age(said) == ("child" if child else "adult") and r0.years_said(said) == v6_ages.read(said).years
    assert conv.record.age_years == pytest.approx(years, abs=.02), conv.record.line()
    assert r0._child_words(said).startswith(" child") == (years < 18)
    kg = "15 kg" if child else "80 kg"
    for turns in ((f"{said}, no pulse", kg, "epi dose"), (said, f"{kg}, no pulse", "epi dose"), (f"{said}, {kg}, no pulse, epi dose",)):
        a = last(*turns)
        assert a["spoken"].startswith("Epinephrine, Cardiac Arrest, eye vee") and (", child, " in a["spoken"]) == (years < 18), (turns, a["spoken"])


@needs_pocket
@pytest.mark.parametrize("said", ["born 20 minutes ago", "just born", "baby born 3 days ago", "baby was just born", "born an hour ago", "born this morning", "born yesterday", "born two weeks ago",
                                  "born at home 20 minutes ago", "3 day old", "baby 5 days"])
def test_newborns(said):
    assert r0.newborn(said) is True and r0.arrest_age(said) == "child"
    out, conv = chat(f"{said}, no pulse")
    assert "Newborn: start CPR" in out[0]["spoken"] and out[0]["lines"][0]["text"].startswith("Newborn:"), out[0]["spoken"][:80]
    assert conv.newborn and conv.record.patient.is_child
    assert "Newborn: start CPR" in last(said, "no pulse")["spoken"]


def test_born_longer_ago_is_not_a_newborn():
    assert r0.newborn("born 5 weeks ago") is False and r0.newborn("born 3 months ago") is False and r0.newborn("born in 1980") is not True
    assert r0.arrest_age("born 40 years ago") == "adult" and r0.arrest_age("born in 1980") == "adult"


@needs_pocket
@pytest.mark.parametrize("said", ["second grader", "a 2nd grader", "first-grader", "he's in second grade", "kindergartner", "kindergartener", "in kindergarten", "preschooler", "elementary schooler",
                                  "elementary school kid", "schoolchild", "little boy", "little girl", "toddler", "kid"])
def test_words_for_a_child(said):
    assert v6_ages.read(said).kind == "child"
    out, conv = chat(f"{said}, no pulse")
    assert out[0]["card_ids"] == [CHILD] and conv.record.patient.is_child
    assert "child" in last(f"{said}, 20 kg, no pulse", "epi dose")["spoken"]


NOT_AGES = ["he's 6 foot", "he's 6 feet tall", "he's 6'2", "pain is 6", "his pain is 6", "he's 6 out of 10", "he's 6/10", "gcs 6", "gcs is 6", "he's 10 minutes out", "he's 2 hours out", "resps 6",
            "he is 1 of 3", "2 male patients", "he's 80 kg", "she's 6 cm", "it's 6", "there are 3", "second grade burn", "he's on 6 liters", "one male", "sats are 6", "casualty 2", "he's 6 kilometers away"]


@needs_pocket
@pytest.mark.parametrize("said", NOT_AGES)
def test_these_are_not_ages(said):
    a = v6_ages.read(said)
    assert a.years is None and not a.unclear and a.kind in (None, "adult"), a
    assert last(f"{said}, no pulse")["card_ids"] == [ARREST]


@needs_pocket
@pytest.mark.parametrize("said", ["pilot 7 years", "6 years", "he's 6 something", "male 40 kg, 6", "patient 6", "a boy", "my son", "teenager", "eighth grader", "high school student", "born in 2019", "he's 5-10",
                                  "my husband teaches second grade", "his kindergarten teacher"])
def test_unclear_asks(said):
    if said == "his kindergarten teacher":
        assert v6_ages.read(said).kind != "child"
        return
    out, conv = chat(f"{said}, no pulse")
    assert out[0]["spoken"] == ASK_AGE, out[0]["spoken"][:80]
    assert last(f"{said}, no pulse", "he's 6")["card_ids"] == [CHILD] and last(f"{said}, no pulse", "adult")["card_ids"] == [ARREST]
    assert last(f"{said}, no pulse", "seven")["card_ids"] == [CHILD]


@needs_pocket
def test_no_age_at_all_is_the_adult_card():
    for said in ("no pulse", "cardiac arrest", "he has no pulse", "80 kg, no pulse", "man, no pulse"):
        assert last(said)["card_ids"] == [ARREST], said


@needs_pocket
def test_the_answer_to_weight_is_not_an_age():
    out, conv = chat("ketamine dose for pain IV", "he's 20")
    assert out[0]["spoken"] == "Weight?" and conv.record.age_years is None and out[1]["spoken"] == "Kilos or pounds?"
    assert conv.turn("kilos")["spoken"] != ASK_AGE


@needs_pocket
def test_the_arrest_question_and_the_failed_airway_use_the_reader():
    assert last("20 kg, no pulse", "he's six")["card_ids"] == [CHILD]
    out, conv = chat("20 kg, no pulse", "6")
    assert out[1]["card_ids"] == [CHILD] and conv.record.age_years == 6
    assert "child" in last("he's 6, can't ventilate, can't intubate")["spoken"].lower()
    assert "six years" in last("age 6, 20 kg, anaphylaxis", "epi dose")["spoken"]
    a = last("80 kg, broken leg", "got another one here, he's 6, no pulse")
    assert a["card_ids"] == [CHILD]


@needs_pocket
def test_a_pregnancys_number_is_not_her_age():
    assert last("she's pregnant, she's 8", "no pulse")["card_ids"] != [CHILD]
    assert last("she's pregnant", "she's 8", "no pulse")["card_ids"] != [CHILD]
    assert last("she's 30 and pregnant, no pulse")["card_ids"] == [ARREST]


@needs_pocket
@pytest.mark.parametrize("said", ["mother is 30, 6 year old son", "a 6 year old and a 40 year old", "timmy is 6", "Timmy's 6", "the driver is 7", "first grade", "kindergarten"])
def test_two_ages_a_name_or_a_grade_alone_ask(said):
    out, conv = chat(f"{said}, no pulse")
    assert out[0]["spoken"] == ASK_AGE and conv.record.age_years is None, (out[0]["spoken"][:80], conv.record.line())
    assert conv.turn("he's 6")["card_ids"] == [CHILD] and conv.record.age_years == 6


@needs_pocket
@pytest.mark.parametrize("said", ["under age 6", "since age 6", "at age 9", "potassium is 6", "k is 6", "temp is 9", "the time is 6", "tourniquet time is 6", "glucose is 6", "end tidal is 10", "his lactate is 4"])
def test_an_age_the_reader_does_not_take_is_not_in_the_record_either(said):
    out, conv = chat(f"{said}, no pulse")
    assert out[0]["card_ids"] == [ARREST] and conv.record.age_years is None and not conv.record.patient.is_child, conv.record.line()


@needs_pocket
def test_two_ages_of_one_kind_are_the_first():
    _, conv = chat("9 year old and 7 year old, no pulse")
    assert conv.threat[0].threats == (CHILD,) and conv.record.age_years == 9
    assert last("ages 5, no pulse")["card_ids"] == [CHILD]

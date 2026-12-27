"""Owner, 2026-12-24: arrest drugs given once are still read; "epi dose" in a child's arrest goes to EMS-081; lip or face swelling
asks the allergy question. Found on the way, a wrong dose: a pregnancy's weeks and a symptom's days were read as the patient's age,
so "36 weeks pregnant, no pulse" got the child cardiac arrest card and child doses."""
from __future__ import annotations

import pytest

import v6_record as rec
import v6_rule0 as r0
from test_v6_anaphylaxis_and_next import ASK_ALLERGY
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat

CHILD = "child_cardiac_arrest"
EPI_CHILD = "Epinephrine, Cardiac Arrest, eye vee, child, six years, twenty kilos. Confirm?"


def last(*turns):
    return chat(*turns)[0][-1]


# ── arrest drugs: given once is still read (owner, 2026-12-21 and 2026-12-24) ──

@needs_pocket
@pytest.mark.parametrize("who", ["no pulse", "6 year old, no pulse"])
@pytest.mark.parametrize("drug, line", [("amiodarone", "and amiodarone."), ("lidocaine", "Or lidocaine"), ("magnesium", "magnesium sulfate."),
                                        ("epi", "and epinephrine, repeated.")])
def test_given_once_is_still_read(who, drug, line):
    for turns in ((who, f"gave {drug}, what next"), (who, f"gave {drug}", "what next"), (who, f"shocked him and pushed {drug}, what next")):
        a = last(*turns)
        assert line in a["spoken"], (turns, a["spoken"])
        assert not any(ln.get("done") for ln in a["lines"] if line in ln["text"])


@needs_pocket
@pytest.mark.parametrize("who", ["no pulse", "6 year old, no pulse"])
@pytest.mark.parametrize("said", ["maxed out on amiodarone", "we're out of amiodarone", "we don't have amiodarone", "amiodarone is maxed", "ran out of amiodarone",
                                  "amiodarone not available", "gave amiodarone, now we're out of amiodarone"])
def test_maxed_or_not_available_is_left_out(who, said):
    for turns in ((who, f"{said}, what next"), (who, said, "what next"), (who, f"{said}, what next", "gave epi, what next")):
        a = last(*turns)
        assert "and amiodarone." not in a["spoken"] and "Or lidocaine" in a["spoken"], (turns, a["spoken"])
        assert any(ln.get("done") for ln in a["lines"] if "and amiodarone." in ln["text"])


@needs_pocket
def test_the_epinephrine_lines_are_never_left_out_and_naloxone_stays_as_it_is():
    assert "and epinephrine, repeated." in last("no pulse", "maxed out on epi, what next")["spoken"]
    a = last("not breathing", "yes", "gave naloxone, what next")
    assert "naloxone" not in a["spoken"] and any("naloxone" in ln["text"] and ln["done"] for ln in a["lines"])


# ── "epi dose" in a child's arrest ──

@needs_pocket
@pytest.mark.parametrize("turns", [
    ("6 year old, 20 kg, no pulse, epi dose",), ("6 year old, 20 kg, no pulse", "epi dose"), ("6 year old, 20 kg", "cardiac arrest, epi dose"),
    ("6 year old, 20 kg, no pulse", "how much epi"), ("6 year old, 20 kg, no pulse", "what's the epinephrine dose"),
    ("6 year old, 20 kg, no pulse", "gave amiodarone", "epi dose"), ("6 year old, 20 kg, no pulse", "how much epi IV"),
    ("6 year old, no pulse", "epi dose 20 kg"), ("6 year old, no pulse", "epi dose", "20 kg"), ("6 year old, 20 kg, not breathing", "no", "epi dose"),
    ("6 year old, 20 kg, no pulse", "gave epi, epi dose again"), ("6 year old, 20 kg", "epi dose in cardiac arrest")])
def test_epi_dose_goes_straight_to_the_childs_entry(turns):
    out, conv = chat(*turns)
    assert out[-1]["spoken"] == EPI_CHILD, out[-1]["spoken"]
    assert conv.turn("confirm")["spoken"].startswith("Epinephrine zero point two milligrams")


@needs_pocket
def test_when_it_does_not():
    def goes(*turns):
        return "Cardiac Arrest, eye vee, child" in last(*turns)["spoken"]
    w = "6 year old, 20 kg, no pulse"
    assert last("6 year old, no pulse", "epi dose")["spoken"] == "Weight?"
    assert goes(w, "how much epi for anaphylaxis") and goes(w, "epi dose for hypotension")     # no pulse: whatever else is named (2026-12-27)
    assert not goes(w, "epi drip dose") and not goes(w, "epi dose IM")
    assert not goes("6 year old, 20 kg", "epi dose") and not goes("20 kg, 6 year old, anaphylaxis", "epi dose")
    assert not goes(w, "got pulses back", "epi dose") and not goes(w, "ROSC", "epi dose") and not goes(w, "new patient", "epi dose")
    assert not goes("newborn, 3 kg, no pulse", "epi dose")                                     # Pocket has no newborn arrest entry
    assert last("newborn, 3 kg, no pulse, epi dose")["lines"][0]["text"].startswith("Newborn:")
    a = last(w, "got another one here, no pulse", "epi dose")
    assert a["spoken"].startswith(rec.ASK_NEW)                                                # no dose until it is answered
    assert "adult" in last("no pulse, epi dose")["spoken"]


# ── lip or face swelling ──

@needs_pocket
@pytest.mark.parametrize("said", [
    "ate peanuts, lips swelling", "ate a peanut butter cookie, lips are swollen", "bee sting, face swelling", "took amoxicillin, lips are swollen",
    "stung by a wasp, his face is swelling up", "gave ceftriaxone, now his lips are swelling", "swollen lips after eating shrimp", "facial swelling after a bee sting",
    "swelling of the face after amoxicillin", "ate something and his face is puffy", "after ibuprofen, lip swelling", "lips blue and swollen, ate shrimp"])
def test_lip_or_face_swelling_asks(said):
    out, conv = chat(said)
    assert out[0]["spoken"] == ASK_ALLERGY and not out[0]["card_ids"], out[0]["spoken"][:100]
    assert conv.turn("yes")["card_ids"] == ["anaphylaxis"]
    assert ASK_ALLERGY not in last(said, "no")["spoken"]


@needs_pocket
def test_over_two_turns_and_with_a_sign():
    assert last("bee sting", "his lips are swelling")["spoken"] == ASK_ALLERGY
    assert last("lips are swelling", "he ate peanuts")["spoken"] == ASK_ALLERGY
    assert last("ate peanuts, lips swelling, wheezing")["card_ids"] == ["anaphylaxis"]
    assert last("ate peanuts, lips and tongue swelling")["card_ids"] == ["anaphylaxis"]
    assert last("bee sting", "new patient, his lips are swelling")["spoken"] != ASK_ALLERGY


@needs_pocket
@pytest.mark.parametrize("said", [
    "hit in the face, face swelling", "face swelling", "punched in the mouth, lips swollen, gave ibuprofen", "tooth abscess on amoxicillin, face swelling",
    "ate peanuts, no lip swelling", "bee sting on the hand, hand swelling", "bee sting", "burned his face, face swelling", "face swelling after lisinopril",
    "tongue swelling after lisinopril", "angioedema"])
def test_these_are_not_asked(said):
    a = last(said)
    assert ASK_ALLERGY not in a["spoken"] and "anaphylaxis" not in (a.get("card_ids") or [])


# ── a time that is not the patient's age ──

ADULTS = ["36 weeks pregnant, no pulse", "pregnant, 36 weeks, no pulse", "8 months pregnant, no pulse", "38 weeks gestation, no pulse", "G2P1 at 34 weeks, no pulse",
          "sick for 3 days, no pulse", "chest pain x 2 days, no pulse", "chest pain x2 days, no pulse", "surgery 2 weeks ago, no pulse", "5 days post op, no pulse",
          "diabetic for 10 years, no pulse", "3 days of diarrhea, no pulse", "vomiting for the past 4 days, no pulse", "fever for three days, no pulse",
          "2 week history of cough, no pulse", "delivered 3 weeks ago, no pulse", "smoked for 9 years, no pulse"]


@needs_pocket
@pytest.mark.parametrize("said", ADULTS)
def test_a_time_is_not_an_age(said):
    out, conv = chat(said)
    assert out[0]["card_ids"] == [ARREST], out[0]["spoken"][:80]
    assert conv.record.age_years is None and not conv.record.patient.is_child
    _, conv = chat(f"80 kg, {said.replace(', no pulse', '')}")
    assert conv.record.weight_kg == 80 and not conv.record.patient.is_child


@needs_pocket
def test_said_over_two_turns():
    assert last("she's pregnant", "36 weeks", "no pulse")["card_ids"] == [ARREST]
    assert last("pregnant 36 weeks", "no pulse")["card_ids"] == [ARREST]
    assert last("vomiting 3 days", "no pulse")["card_ids"] == [ARREST]


@needs_pocket
@pytest.mark.parametrize("said, years", [
    ("8 month old, no pulse", 8 / 12), ("he's 8 months, no pulse", 8 / 12), ("6 year old, sick for 3 days, no pulse", 6), ("8 months old, fever x 2 days, no pulse", 8 / 12),
    ("3 day old, no pulse", 3 / 365), ("3 weeks old, no pulse", 21 / 365), ("6 months of age, no pulse", .5), ("infant, vomiting for 2 days, no pulse", None),
    ("epi dose for 6 months, 8 kg, no pulse", .5), ("6 yo, asthma for 2 years, no pulse", 6)])
def test_an_age_is_still_an_age(said, years):
    _, conv = chat(said)
    assert conv.record.patient.is_child and conv.threat is not None and CHILD in conv.threat[0].threats
    assert conv.record.age_years == pytest.approx(years, abs=.02) if years else conv.record.age_years is None


def test_the_newborn_and_the_adult_age():
    assert r0.newborn("3 day old") is True and r0.newborn("5 weeks old") is False and r0.newborn("newborn, sick for 40 days") is True
    assert r0.arrest_age("40 year old, chest pain for 3 days") == "adult" and r0.arrest_age("for 3 days") is None

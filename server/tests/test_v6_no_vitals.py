"""Owner, 2026-12-26 (finding 161). "No vitals", "no circulation" and "trauma code" open the arrest cards. "Police arrested him" does not. Vital
signs that were not taken, a limb with no circulation and a trauma team are not an arrest."""
from __future__ import annotations

import pytest

import v6_router as vr
import v6_rule0 as r0
from test_v6_no_pulse_rule import CHILD, TRAUMA, arrest_cards, last
from test_v6_not_breathing import ARREST, needs_pocket

NONE = ["no vitals", "No vitals.", "he has no vitals", "she's got no vitals", "no vital signs", "no vitals, what next", "he has no vitals, what do I do?", "vitals absent", "vital signs are absent", "lost vitals", "we lost his vitals",
        "no circulation", "he has no circulation", "there's no circulation", "no signs of circulation", "no circulation, starting CPR", "no vitals, not breathing", "no vitals for 5 minutes", "no vitals since we got here", "no vitals and CPR is being done", "no vitals on him"]


@needs_pocket
@pytest.mark.parametrize("said", NONE)
def test_no_vitals_and_no_circulation_open_the_arrest_card(said):
    assert r0.arrest_now(said), said
    assert last(said)["card_ids"] == [ARREST] and last("80 kg", said)["card_ids"] == [ARREST], said


@needs_pocket
@pytest.mark.parametrize("said", ["no vitals", "no circulation"])
def test_each_patient_gets_the_card_that_no_pulse_gives(said):
    assert last("6 year old", said)["card_ids"] == [CHILD]
    assert last(f"6 year old, {said}")["card_ids"] == [CHILD]
    assert last(f"gunshot to the chest, {said}")["card_ids"] == [TRAUMA]
    assert last("80 kg, gunshot to the chest", said)["spoken"] == vr.ASK_TRAUMA
    assert last("not breathing", said)["card_ids"] == [ARREST]
    assert last("80 kg, no pulse", "ROSC", said)["card_ids"] == [ARREST]
    assert "Cardiac Arrest" in last("80 kg", said, "epi dose")["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["trauma code", "we have a trauma code", "working a trauma code", "got a trauma code here", "trauma code, what next"])
def test_trauma_code_is_the_traumatic_arrest_card(said):
    assert last(said)["card_ids"] == [TRAUMA] and last("80 kg", said)["card_ids"] == [TRAUMA], said


@needs_pocket
@pytest.mark.parametrize("said", [
    "police arrested him", "Police arrested him.", "the cops arrested her", "he was arrested by police", "arrested by the MPs", "MPs arrested the driver", "they arrested him last night",
    "no vitals yet", "no vitals taken", "no vitals recorded yet", "no vitals available", "no vitals on the chart", "haven't got vitals", "no change in vitals", "no vitals?", "vitals are stable", "no vitals taken, he's awake", "no vitals, he's awake and talking",
    "no vitals but he has a pulse", "no circulation in his foot", "no circulation below the tourniquet", "his hand has no circulation", "no circulation to the leg", "poor circulation", "arm is cold, no circulation", "not trauma code",
    "trauma code team", "trauma code activation", "no trauma code"])
def test_not_an_arrest(said):
    assert not r0.arrest_now(said), said
    assert not arrest_cards(last("80 kg", said)), said


@needs_pocket
@pytest.mark.parametrize("said", ["he arrested", "patient just arrested", "he arrested again", "he arrested 5 minutes ago", "he arrested by the time we got there", "arrested the moment we got him out", "police arrested him, now he has no pulse",
                                  "the police officer arrested", "police arrested him, then he arrested", "leg is broken, no vitals", "no vitals taken, no pulse"])
def test_these_are_still_an_arrest(said):
    assert r0.arrest_now(said) and arrest_cards(last("80 kg", said)), said

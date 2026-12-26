"""Owner, 2026-12-26 (answers on v6.0-beta.4). Any words that say the pulse or heartbeat is absent, gone, lost, not felt or not found are no
pulse, as a first turn or later (finding 154), and so is an arrest in the words a crew uses for one. A pulse missing at a limb, a pulse
oximeter and an unborn baby's heartbeat are not. "No v-fib" and "history of v-fib" do not open the card (finding 155)."""
from __future__ import annotations

import pytest

import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat

CHILD, TRAUMA = "child_cardiac_arrest", "traumatic_arrest"
CARDS = {ARREST, CHILD, TRAUMA}


def last(*turns):
    return chat(*turns)[0][-1]


def arrest_cards(answer):
    return CARDS & set(answer.get("card_ids") or [])


# The owner's own words, then others the rule has to read
OWNERS = ["can't feel a pulse", "can't find a pulse", "pulse is gone", "no palpable pulse", "no carotid pulse", "he doesn't have a pulse", "no heartbeat", "checked for a pulse, nothing"]
OTHERS = ["cant feel a pulse", "I can\u2019t feel a pulse", "we can't feel any pulse", "cannot palpate a pulse", "couldn't find his pulse", "unable to find a pulse", "not able to get a pulse", "not feeling a pulse",
          "I'm not getting a pulse", "nobody can find a pulse", "can't seem to find a pulse", "can't even feel a carotid pulse", "I don't feel a pulse", "dont feel a pulse", "didn't find a pulse", "can't get a pulse on him",
          "can't locate a pulse", "can't detect a heartbeat", "can't hear a heartbeat", "there's no pulse", "there isn't a pulse", "there is not a pulse", "no longer has a pulse", "he has no pulse", "she hasn't got a pulse",
          "without a pulse", "no sign of a pulse", "no detectable pulse", "no pulse at all", "no pulse or respirations", "no respirations or pulse", "no breathing or pulse", "no radial or carotid pulse", "zero pulse",
          "pulse gone", "his pulse is gone", "the pulse just disappeared", "pulse has disappeared", "pulse absent", "pulse is absent", "absent pulse", "absent carotid pulse", "pulses are absent", "pulse: none", "pulse zero", "pulse 0",
          "pulse is not there", "pulse isn't there", "pulse is not palpable", "pulse isn't palpable", "pulse not found", "pulse not felt", "pulse can't be felt", "pulse undetectable", "pulse is missing", "carotid pulse is gone",
          "lost his pulse", "lost pulses", "we lost the carotid pulse", "he lost a pulse", "pulse lost", "pulse was there, now it's gone", "had a pulse and lost it", "had a pulse, now nothing", "pulse, nothing",
          "checked for a pulse and there isn't one", "checked for a pulse, none", "checked the pulse, nothing there", "felt for a pulse, nothing", "looked for a pulse, can't find one", "feeling for a pulse, can't feel anything",
          "tried to find a pulse but couldn't", "pulse check, nothing", "nothing on the pulse check", "no carotid", "can't feel a carotid", "heartbeat is gone", "heart stopped", "his heart has stopped", "his heart isn't beating",
          "he ain't got a pulse", "pulse went away", "I don't think he has a pulse", "I don't think there's a pulse", "bleeding stopped but can't feel a pulse", "Can't feel a pulse.", "no pulse on the carotid"]


@needs_pocket
@pytest.mark.parametrize("said", OWNERS + OTHERS)
def test_no_pulse_in_any_words(said):
    assert r0.pulse_said(said) == "no" and r0.arrest_now(said), said
    assert last(said)["card_ids"] == [ARREST], said


@needs_pocket
@pytest.mark.parametrize("said", OWNERS)
def test_as_a_later_turn_and_for_each_patient(said):
    assert last("80 kg", said)["card_ids"] == [ARREST]
    assert last("he's sick", "BP 90/60", said)["card_ids"] == [ARREST]
    assert last(f"80 kg, {said}, what next")["card_ids"] == [ARREST]
    assert last("6 year old", said)["card_ids"] == [CHILD]
    assert last("80 kg, gunshot to the chest", said)["spoken"] == vr.ASK_TRAUMA
    assert last(f"gunshot to the chest, {said}")["card_ids"] == [TRAUMA]
    assert last("bleeding out from the leg", said)["spoken"] == vr.ASK_TRAUMA
    assert last("not breathing", said)["card_ids"] == [ARREST]
    assert last("80 kg, no pulse", "ROSC", said)["card_ids"] == [ARREST]
    assert last("he has a pulse", said)["card_ids"] == [ARREST]


@needs_pocket
def test_the_dose_in_it_is_still_the_arrest_dose():
    a = last("80 kg", "can't feel a pulse", "epi dose")
    assert a["lane"] == "pocket" and "Cardiac Arrest" in a["spoken"]


# ── an arrest, in a crew's words ──

@needs_pocket
@pytest.mark.parametrize("said, card", [
    ("we have an arrest", ARREST), ("got an arrest here", ARREST), ("we've got an arrest", ARREST), ("witnessed arrest", ARREST), ("working an arrest", ARREST), ("it's an arrest", ARREST),
    ("working a code", ARREST), ("we're working a code", ARREST), ("running a code", ARREST), ("we have a code", ARREST), ("in the middle of a code", ARREST),
    ("starting compressions", ARREST), ("started compressions", ARREST), ("doing compressions", ARREST), ("doing chest compressions", ARREST), ("compressions in progress", ARREST), ("compressions started", ARREST), ("code in progress", ARREST), ("arrest in progress", ARREST),
    ("no signs of life", ARREST), ("no sign of life", ARREST), ("without signs of life", ARREST), ("not showing any signs of life", ARREST),
    ("pediatric arrest", CHILD), ("peds arrest", CHILD), ("peds code", CHILD), ("pediatric code", CHILD), ("we have a peds code", CHILD), ("working a pediatric arrest", CHILD),
    ("traumatic code", TRAUMA), ("working a traumatic code", TRAUMA), ("we have a traumatic arrest", TRAUMA)])
def test_an_arrest_in_other_words(said, card):
    assert r0.arrest_now(said), said
    assert last(said)["card_ids"] == [card], said
    assert last("BP 90/60", said)["card_ids"] == [card], said


# ── not an arrest ──

LIMB = ["can't feel a pulse in his foot", "no pulse below the tourniquet", "no pedal pulse", "can't find a pulse in his left hand", "can't feel a pulse below the tourniquet", "can't feel a pedal pulse", "pedal pulse is gone",
        "pulse is gone in the foot", "pulse in his foot is gone", "distal pulses are absent", "absent distal pulses", "lost the pulse in his foot", "lost his pedal pulse", "no pulse felt in the foot", "his foot doesn't have a pulse",
        "the foot has no pulse", "no foot pulse", "no DP pulse", "no dorsalis pedis pulse", "checked for a pulse in the foot, nothing", "no pulse distal to the fracture", "can't get a pulse in that arm", "no popliteal pulse", "no pulse motor or sensation in the left hand", "cold foot, can't find a dorsalis pulse", "no pulses below the knee"]
OX = ["no pulse ox", "can't get a pulse ox", "can't find the pulse ox", "pulse ox is gone", "lost the pulse ox", "no pulse oximeter", "pulse ox not reading", "don't have a pulse ox", "can't get a pulse ox reading"]
HAS = ["he has a pulse", "pulse is 0.5 seconds late", "pulse is not strong", "doesn't have a strong pulse", "can't feel a strong pulse", "pulse is weak", "no change in pulse", "no change in his pulse", "pulse isn't gone",
       "hasn't lost his pulse", "never lost a pulse", "pulse 110, no pain", "has a pulse, no breathing problem", "has a pulse, nothing else", "no fever, pulse 90", "no fever pulse 90", "no allergies pulse 88", "pulse is gone up to 120",
       "pulse went from 0 to 80", "didn't check a pulse", "haven't checked a pulse yet", "does he have a pulse", "not sure if he has a pulse", "checking for a pulse", "no irregular heartbeat", "no pulse deficit felt, has a strong pulse",
       "can't feel his toes, pulse 90", "no pain, has a pulse", "irregular heartbeat", "couldn't feel a pulse at first, found it now", "has a pulse, can't get an IV"]
NOT_CODE = ["no arrest", "not an arrest", "history of an arrest", "prior arrest", "under arrest", "police made an arrest", "respiratory arrest", "arrest the bleeding", "full code", "he's a full code", "code status", "code stroke", "we have a code stroke",
            "we have a code red", "running code 3", "zip code", "what's the code for the door", "called the code", "not doing compressions", "not a code", "stopped compressions", "compression dressing on", "starting a compression dressing", "signs of life",
            "he has signs of life", "code brown", "sinus arrest"]


@needs_pocket
@pytest.mark.parametrize("said", LIMB + OX + HAS + NOT_CODE)
def test_not_an_arrest(said):
    assert not r0.arrest_now(said), said
    assert r0.pulse_said(said) != "no", said
    assert not arrest_cards(last("80 kg", said)), said


@needs_pocket
@pytest.mark.parametrize("said", ["no pulse, no radial pulse", "shot in the leg, can't feel a pulse", "bleeding from his foot, pulse is gone", "can't feel a pulse, tourniquet on the leg", "can't feel a pulse, leg is broken",
                                  "no pulse ox, can't feel a pulse", "no radial pulse, no carotid pulse", "no pedal pulse, no carotid pulse", "can't get a pulse ox and can't feel a pulse", "no pulse anywhere", "no pulse tourniquet on his leg", "leg blown off, no pulse"])
def test_a_limb_or_an_oximeter_beside_it_does_not_hide_no_pulse(said):
    assert r0.arrest_now(said) and arrest_cards(last("80 kg", said)), said


# ── "no radial pulse" asks about a pulse ──

@needs_pocket
@pytest.mark.parametrize("said", ["no radial pulse", "can't feel a radial pulse", "radial pulse is gone", "lost his radial pulse", "no radial", "no radials", "no radial pulse, BP 70/40"])
def test_no_radial_pulse_asks(said):
    assert not r0.arrest_now(said) and r0.pulse_said(said) != "no", said
    out, _ = chat("80 kg", said, "no")
    assert out[1]["spoken"] == ASK and not arrest_cards(out[1]) and out[2]["card_ids"] == [ARREST], said
    out, _ = chat("80 kg", said, "yes")
    assert out[1]["spoken"] == ASK and not out[2].get("card_ids"), said        # he breathes: neither the arrest card nor "not breathing"


@needs_pocket
def test_no_radial_pulse_is_not_asked_when_it_is_known():
    assert last("no radial pulse, but he has a carotid pulse")["spoken"] != ASK
    assert last("80 kg, he has a pulse", "no radial pulse")["spoken"] != ASK
    assert last("no radial pulse in his left arm")["spoken"] != ASK
    assert last("not breathing, no radial pulse")["spoken"] == ASK
    out, _ = chat("80 kg", "not breathing, no radial pulse", "yes")
    assert out[-1]["card_ids"] == ["not_breathing_with_pulse"]
    a = last("80 kg, bleeding out from the leg, no radial pulse")
    assert "limb_bleeding" in a["card_ids"]                                     # another card in the turn is served as before


# ── an unborn baby's heartbeat ──

@needs_pocket
@pytest.mark.parametrize("said", ["no fetal heartbeat", "can't find a fetal heartbeat", "36 weeks pregnant, can't find the baby's heartbeat", "pregnant, no fetal heart beat on ultrasound"])
def test_a_fetal_heartbeat_is_not_the_patients(said):
    assert not r0.arrest_now(said), said
    assert not arrest_cards(last(said)), said


@needs_pocket
def test_no_heartbeat_in_a_pregnant_patient_is_asked():
    assert last("she's pregnant, no heartbeat")["spoken"] == ASK
    assert last("36 weeks pregnant", "can't find a heartbeat")["spoken"] == ASK
    assert last("36 weeks pregnant", "can't find a heartbeat", "no")["card_ids"] == [ARREST]
    assert last("36 weeks pregnant", "can't find a heartbeat", "yes").get("card_ids") in (None, [])
    assert last("36 weeks pregnant, no pulse")["card_ids"] == [ARREST]


# ── finding 155 ──

@needs_pocket
@pytest.mark.parametrize("said", ["no v-fib", "history of v-fib", "no vfib", "history of vfib", "hx of VF", "no VF", "no ventricular fibrillation", "history of ventricular fibrillation", "v-fib resolved", "not in v-fib", "out of v-fib",
                                  "prior v-fib", "no longer in vfib", "denies v-fib", "history of v-fib, ICD shocked him"])
def test_v_fib_denied_or_past(said):
    assert not r0.arrest_now(said), said
    assert not arrest_cards(last("80 kg", said)), said


@needs_pocket
@pytest.mark.parametrize("said", ["v-fib", "vfib", "VF", "he's in v-fib", "ventricular fibrillation", "history of v-fib, now in v-fib", "no v-fib, no pulse", "still in v-fib", "v-fib again", "no change, v-fib"])
def test_v_fib_now(said):
    assert r0.arrest_now(said) and last("80 kg", said)["card_ids"] == [ARREST], said


# ── "no v-fib" with the arrest card open (finding 158) ──

@needs_pocket
@pytest.mark.parametrize("said", ["no v-fib, what next", "not in v-fib, what next", "no vfib, what next", "no v tach, what next", "it's not v-fib, what next"])
def test_a_denied_rhythm_does_not_drop_the_other_lines(said):
    a = last("80 kg, no pulse", said)
    assert a["card_ids"] == [ARREST] and "Not shockable, asystole or PEA: epinephrine" in a["spoken"], said


def test_a_stated_rhythm_still_counts():
    for said, want in (("he's in v-fib", "shockable"), ("asystole, no v-fib", "non-shockable"), ("no v-fib", None), ("no pulse, v-fib", "shockable"), ("history of v-fib, now asystole", "non-shockable")):
        assert vr.arrest_rhythm(said) == want, said

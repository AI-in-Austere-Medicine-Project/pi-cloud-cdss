"""Findings 100 to 103, and the pulse question's words (owner, 2026-12-22; V6_CHECK_RULES.md section 0).

"New patient" is never a yes to a clinical question; "not sure" of the pulse is the arrest path; "no pulse ox" is no
arrest; cardiopulmonary arrest is one; "on seizure meds" is no seizure now. No index and no model here."""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, SEIZURE_ASK, Library, NoModel, last, needs_pocket, passages, talk

SEIZURE = "active_seizure"


# ── 1. a new patient is never a yes (finding 100) ────────────────────────────

OPEN = {"seizing now": ("he had a seizure",), "traumatic arrest": ("fell off a roof", "no pulse"), "pulse": ("not breathing",)}


@needs_pocket
@pytest.mark.parametrize("open_", OPEN)
@pytest.mark.parametrize("said", ["new patient", "New patient.", "different patient", "next patient", "yes, new patient", "no, different patient"])
def test_a_new_patient_drops_the_question_and_starts_over(open_, said):
    out, conv = talk(*OPEN[open_], said)
    a = out[-1]
    assert a["rule"] == "new patient" and a["spoken"] == rec.CLEARED and not a.get("card_ids")
    assert conv.record.is_empty() and conv.seizure_asked is conv.arrest_asked is conv.pulse_asked is None


@needs_pocket
@pytest.mark.parametrize("open_", OPEN)
def test_what_follows_new_patient_is_of_the_new_one(open_):
    a = last(*OPEN[open_], "new patient, not breathing")
    assert a["spoken"] == f"{rec.LEAD} {ASK}" and not a["card_ids"]
    assert last(*OPEN[open_], "new patient, he had a seizure")["spoken"] == f"{rec.LEAD} {SEIZURE_ASK}"
    a = last(*OPEN[open_], "different patient, not breathing, no pulse")
    assert a["new_patient"] and a["card_ids"] == [ARREST]
    a = last(*OPEN[open_], "different patient, not breathing, has a pulse")
    assert a["new_patient"] and passages(a)


@needs_pocket
@pytest.mark.parametrize("said", ["new", "different", "new one"])
def test_new_alone_is_no_yes_either(said):
    class Model(NoModel):
        def __call__(self, *a, **k):
            return ""
    for turns in OPEN.values():
        conv = vr.pinned_conversation(lane.Lane(search=Library(), model=Model(), api=vr.pinned_api(), summary_by="off"))
        for t in turns:
            conv.turn(t)
        a = conv.turn(said)
        assert not a.get("card_ids") and "Traumatic arrest:" not in a["spoken"], (turns, said)


@needs_pocket
def test_yes_and_no_still_answer_and_new_patient_still_answers_its_own_question():
    assert last("he had a seizure", "yes")["card_ids"] == [SEIZURE]
    assert last("fell off a roof", "no pulse", "yes")["spoken"].startswith("Traumatic arrest")
    assert last("fell off a roof", "no pulse", "no")["card_ids"] == [ARREST]
    out, conv = talk("80 kg, broken leg", "I have a marine with a broken arm")
    assert out[1]["spoken"] == rec.ASK_NEW
    assert conv.turn("new patient")["spoken"].startswith(rec.LEAD)


# ── 2. not sure of the pulse: the arrest path ────────────────────────────────

NOT_SURE = ["not sure", "I'm not sure", "unsure", "I don't know", "no idea", "can't tell", "maybe", "not sure if he does", "I am not sure",
            "not sure he has a pulse", "I can't tell if there is one", "I don't think so", "not sure, maybe"]


@needs_pocket
@pytest.mark.parametrize("said", NOT_SURE)
def test_not_sure_is_no_pulse(said):
    assert last("not breathing", said)["card_ids"] == [ARREST], said


@needs_pocket
def test_not_sure_takes_the_same_trauma_and_age_questions_as_no():
    for turns in (("fell off a roof, broken leg", "he's not breathing"), ("GSW chest, not breathing",), ("30 kg, not breathing",),
                  ("6 year old, not breathing",)):
        a, b = last(*turns, "not sure"), last(*turns, "no")
        assert (a["rule"], a["lane"], a["spoken"], a["card_ids"]) == (b["rule"], b["lane"], b["spoken"], b["card_ids"]), turns


@needs_pocket
@pytest.mark.parametrize("said", ["checking", "hold on"])
def test_still_looking_is_asked_again(said):
    assert last("not breathing", said)["spoken"] == ASK


# ── 3. pulse ox (finding 101) ────────────────────────────────────────────────

@pytest.mark.parametrize("said", ["no pulse ox", "not breathing, no pulse ox", "no pulse oximeter", "no pulse-ox on him", "no pulse oximetry",
                                  "lost his pulse ox", "lost the pulse ox reading", "no pulse  ox"])
def test_no_pulse_ox_is_not_no_pulse(said):
    assert not r0.arrest_now(said) and r0.pulse_said(said) is None, said


@pytest.mark.parametrize("said", ["no pulse, no pulse ox", "no pulse ox, no pulse", "no pulse", "lost his pulse", "pulseless, no pulse ox", "no pulse on him"])
def test_no_pulse_beside_it_is_still_an_arrest(said):
    assert r0.arrest_now(said), said


@needs_pocket
def test_not_breathing_no_pulse_ox_is_asked():
    assert last("not breathing, no pulse ox")["spoken"] == ASK


# ── 4. cardiopulmonary arrest (finding 102) ──────────────────────────────────

@pytest.mark.parametrize("said, want", [
    ("cardiopulmonary arrest", True), ("he is in cardiopulmonary arrest", True), ("cardio-pulmonary arrest", True), ("cardio pulmonary arrest", True),
    ("cardiorespiratory arrest", True), ("Cardio-respiratory arrest", True),
    ("history of cardiopulmonary arrest", False), ("history of cardio-pulmonary arrest", False), ("not in cardiopulmonary arrest", False),
    ("post cardiopulmonary arrest", False), ("cardiopulmonary bypass", False)])
def test_cardiopulmonary_arrest_is_an_arrest(said, want):
    assert r0.arrest_now(said) is want, said


@needs_pocket
def test_it_takes_the_arrest_path():
    assert last("he is in cardiopulmonary arrest")["card_ids"] == [ARREST]
    assert last("traumatic cardiopulmonary arrest")["spoken"].startswith("Traumatic arrest")
    assert last("6 year old in cardiopulmonary arrest")["spoken"] == r0.CHILD_ARREST
    assert r0.not_breathing("history of cardio-respiratory arrest") is False


# ── 5. on seizure meds (finding 103) ─────────────────────────────────────────

ON_MEDS = ["on seizure meds", "he's on seizure meds", "takes seizure medication", "taking his seizure medicine", "ran out of seizure meds",
           "off his seizure meds", "missed his seizure meds", "on daily seizure medications, knee pain", "on seizure pills", "on a seizure med",
           "on convulsion meds"]


@pytest.mark.parametrize("said", ON_MEDS)
def test_on_seizure_meds_is_no_seizure(said):
    assert r0.seizure_state(said) is None and not r0.life_threats(said), said


@needs_pocket
@pytest.mark.parametrize("said", ON_MEDS[:3])
def test_on_seizure_meds_no_card_no_question(said):
    a = last(said)
    assert not a.get("card_ids") and SEIZURE_ASK not in a["spoken"]


@pytest.mark.parametrize("said, want", [
    ("on seizure meds, seizing now", "now"), ("he's seizing, he's on seizure meds", "now"), ("off his seizure meds and seizing", "now"),
    ("on seizure meds, had a seizure", "past"), ("no response to seizure meds", "now"), ("what seizure meds do I give", "now"),
    ("seizure, on seizure meds", "now"), ("still seizing on seizure meds", "now"),
    ("he took his seizure meds and is still shaking", "now"), ("on seizure meds, shaking", "now"), ("he ran out of his seizure meds and is having one now", "now"),
    ("he stopped taking his seizure meds", None), ("on seizure meds, stopped seizing", "over")])
def test_a_seizure_beside_the_meds_still_counts(said, want):
    assert r0.seizure_state(said) == want, said


# ── 6. more words for not breathing ──────────────────────────────────────────

ALSO = ["apnea", "he has apnea", "apnoea", "no respirations", "no resps", "no resp", "no spontaneous respirations", "resp rate 0", "respiratory rate 0",
        "respiratory rate is zero", "resp rate of 0", "RR 0", "RR: 0", "rr is 0", "RR=0", "respirations 0", "resps are 0", "he won't breathe",
        "he won\u2019t breathe", "she wont breathe", "will not breathe", "agonal breathing", "agonal respirations", "agonal breaths", "breathing is agonal",
        "gasping", "he's gasping", "gasping for air", "sleep apnea, now not breathing", "history of sleep apnea, apnea now"]
NOT_ALSO = ["sleep apnea", "obstructive sleep apnea", "sleep apnoea", "history of apnea", "he has sleep apnea, knee pain", "no apnea", "RR 10", "RR 0.5 above",
            "resp rate 08", "RR 20", "watch for apnea", "risk of apnea", "can cause apnea", "not gasping", "no agonal breathing", "sleep-apnea",
            "agonal breathing, now breathing on his own", "BP 90/60, RR 18", "apnea monitor", "agonal rhythm", "no respiratory distress",
            "he won't breathe deeply", "no resp distress", "apnea alarm on the vent", "vent alarm apnea", "never had apnea",
            "CPAP for apnea", "RR 0-10", "RR 0 to 5"]


@pytest.mark.parametrize("said, want", [(t, True) for t in ALSO] + [(t, False) for t in NOT_ALSO])
def test_these_are_not_breathing_too(said, want):
    assert r0.not_breathing(said) is want, said


@needs_pocket
@pytest.mark.parametrize("said", ALSO)
def test_they_ask_about_the_pulse(said):
    out, _ = talk(said, "no")
    assert out[0]["spoken"] == ASK and out[1]["card_ids"] == [ARREST], said
    assert passages(last(said, "yes")), said


@needs_pocket
def test_a_stated_pulse_is_still_not_asked():
    assert last("RR 0, no pulse")["card_ids"] == [ARREST]
    assert passages(last("agonal breathing, has a pulse"))


# ── 7. more answers to the pulse question ────────────────────────────────────

@needs_pocket
@pytest.mark.parametrize("reply, want", [
    ("weak and thready", "yes"), ("Weak and thready.", "yes"), ("weak, thready", "yes"), ("it's weak and thready", "yes"), ("faint but there", "yes"),
    ("carotid only", "yes"), ("only a carotid", "yes"), ("only a femoral", "yes"), ("just a femoral", "yes"), ("femoral only", "yes"),
    ("only femoral", "yes"), ("just the carotid", "yes"), ("only a weak carotid", "yes"), ("no, just a carotid", "yes"), ("no radial, carotid only", "yes"), ("yes, carotid only", "yes"),
    ("only a femoral, weak", "yes"), ("nothing I can feel", "no"), ("not that I can tell", "no"),
    ("not that I can feel", "no"), ("not one I can feel", "no"), ("none that I can feel", "no"), ("not that we can find", "no"),
    ("no, not that I can feel", "no")])
def test_the_new_answers(reply, want):
    a = last("not breathing", reply)
    assert passages(a) if want == "yes" else a["card_ids"] == [ARREST], a["spoken"][:200]


@pytest.mark.parametrize("said", ["carotid?", "femoral line only", "only a femoral line", "only a femur", "weak and tired", "no carotid", "only a femoral bleed"])
def test_these_are_not_a_yes(said):
    assert r0.pulse_reply(said) != "yes", said

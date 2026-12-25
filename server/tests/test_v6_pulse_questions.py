"""Findings 108, 109, 111 and 112, and "gasping for air" (owner, 2026-12-23; V6_CHECK_RULES.md section 0). No index and no
model here."""
from __future__ import annotations

import pytest

import v6_lane as lane
import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, SEIZURE_ASK, Library, NoModel, last, needs_pocket, passages, talk

SEIZURE = "active_seizure"
NEW = rec.ASK_NEW


class Quiet(NoModel):
    def __call__(self, *a, **k):
        return ""


def chat(*turns):
    conv = vr.pinned_conversation(lane.Lane(search=Library(), model=Quiet(), api=vr.pinned_api(), summary_by="off"))
    return [conv.turn(t) for t in turns], conv


# ── 1. gasping for air ───────────────────────────────────────────────────────

@needs_pocket
@pytest.mark.parametrize("said", ["gasping for air", "gasping for breath", "he's gasping for air, asthma", "gasping for his breath",
                                  "gasping for air, not unconscious", "was unconscious, awake now, gasping for air",
                                  "gasping for air, alert", "gasping for air, not responding to albuterol"])
def test_gasping_for_air_alone_does_not_ask(said):
    assert ASK not in chat(said)[0][-1]["spoken"], said


@needs_pocket
@pytest.mark.parametrize("turns", [
    ("unresponsive, gasping for air",), ("gasping for breath, unconscious",), ("he's unresponsive and gasping for air",),
    ("gasping for air, not responding",), ("he is unresponsive", "gasping for air"), ("gasping for air", "now he's unconscious"),
    ("gasping",), ("he's gasping",), ("agonal breathing",), ("agonal respirations",), ("agonal, gasping for air",), ("breathing is agonal",),
    ("gasping for air, not breathing now",)])
def test_these_ask(turns):
    assert chat(*turns)[0][-1]["spoken"].endswith(ASK), turns


@needs_pocket
def test_unresponsive_is_the_patients_not_the_one_before():
    assert ASK not in chat("he is unresponsive", "new patient, gasping for air")[0][-1]["spoken"]
    assert ASK not in chat("he is unresponsive", "he's awake now", "gasping for air")[0][-1]["spoken"]
    out, _ = chat("unresponsive, gasping for air", "yes")
    assert passages(out[-1])
    assert chat("unresponsive, gasping for air", "no")[0][-1]["card_ids"] == [ARREST]


# ── 2. another person while a question is open (finding 109) ─────────────────

@needs_pocket
def test_another_person_with_no_pulse_new_patient_first_and_the_card_at_once():
    out, conv = talk("80 kg, 6 year old, not breathing", "got another guy here, no pulse")
    a = out[-1]
    assert a["spoken"].startswith(NEW) and a["written"].startswith(NEW) and a["card_ids"] == [ARREST]
    a = conv.turn("yes")
    assert a["spoken"] == rec.CLEARED and conv.record.weight_kg is None and conv.record.age_years is None
    assert conv.pulse_asked is None and conv.pulse == "no"


@needs_pocket
def test_the_first_ones_weight_and_age_are_never_used():
    child = "6 year old, 20 kg, not breathing"
    assert last(child, "got another guy here, no pulse")["card_ids"] == [ARREST]            # not "Child in cardiac arrest"
    a = last("80 kg, not breathing", "got another guy here, 6 year old, no pulse")
    assert a["spoken"].startswith(f"{NEW} Start CPR") and a["card_ids"] == ["child_cardiac_arrest"]
    _, conv = talk(child, "got another guy here, no pulse")
    a = conv.tap("epinephrine", "Cardiac Arrest")
    assert a["spoken"] == NEW and a["pocket"] is None                                       # no dose until it is answered
    _, conv = talk(child, "got another guy here", "no pulse")
    assert conv.new_asked is not None
    assert last(child, "got another guy here", "no pulse")["card_ids"] == [ARREST]


@needs_pocket
@pytest.mark.parametrize("open_, ask", [(("80 kg, not breathing",), ASK), (("80 kg, he had a seizure",), SEIZURE_ASK),
                                        (("80 kg, fell off a roof", "no pulse"), vr.ASK_TRAUMA), (("30 kg, no pulse",), vr.ASK_AGE)])
def test_every_clinical_question_asks_new_patient_first(open_, ask):
    out, conv = talk(*open_, "got another guy here, not breathing")
    assert out[-2]["spoken"] == ask and out[-1]["spoken"] == NEW and not out[-1]["card_ids"]
    a = conv.turn("yes")
    assert a["spoken"] == f"{rec.LEAD} {ASK}" and conv.record.weight_kg is None
    out, conv = talk(*open_, "got another guy here")
    assert out[-1]["spoken"] == NEW and conv.turn("yes")["spoken"] == rec.CLEARED and conv.record.is_empty()
    _, conv = talk(*open_, "got another guy here")
    a = conv.turn("no")                                                                     # the question is still the patient's
    assert a["spoken"] == f"{rec.KEPT} {ask}" and (conv.record.weight_kg is not None or ask == vr.ASK_AGE)
    _, conv = talk(*open_, "got another guy here")
    assert conv.turn("same patient")["spoken"] == f"{rec.KEPT} {ask}"


@needs_pocket
def test_with_nothing_on_the_record_too():
    assert last("not breathing", "got another guy here, no pulse")["spoken"].startswith(NEW)
    assert last("not breathing", "there's another casualty")["spoken"] == rec.CLEARED       # already "new patient" words


@needs_pocket
@pytest.mark.parametrize("said", ["got another guy here, no pulse", "another guy here, no pulse", "second casualty here, no pulse", "got a second guy, can't feel a pulse",
                                  "the other guy has no pulse", "got another one here, no pulse", "have a marine, no pulse", "one more guy, pulseless"])
def test_words_for_another_person(said):
    a = last("80 kg, not breathing", said)
    assert a["spoken"].startswith(NEW) and a["card_ids"] == [ARREST], a["spoken"][:100]


@needs_pocket
@pytest.mark.parametrize("said, want", [
    ("no", "no"), ("yes, another guy is bagging him", "yes"), ("yes, the other guy felt it", "yes"), ("no pulse, got another guy doing compressions", "no")])
def test_a_helper_is_not_another_patient(said, want):
    a = last("80 kg, not breathing", said)
    assert NEW not in a["spoken"] and (passages(a) if want == "yes" else a["card_ids"] == [ARREST])


@needs_pocket
def test_another_seizure_is_not_another_person():
    for said in ("he had another one", "got another one", "a second one"):
        assert NEW not in chat("80 kg, he had a seizure", said)[0][-1]["spoken"], said


@needs_pocket
def test_his_trauma_is_his_own():
    a = last("80 kg, not breathing", "got another guy here, GSW chest, no pulse")
    assert a["spoken"].startswith(f"{NEW} Injuries incompatible with life") and a["card_ids"] == ["traumatic_arrest"]
    a = last("80 kg, fell off a roof", "not breathing", "got another guy here, no pulse")
    assert a["card_ids"] == [ARREST] and "raumatic" not in a["spoken"]


@needs_pocket
def test_no_it_is_the_same_patient_uses_his_record():
    out, conv = talk("6 year old, 20 kg, not breathing", "got another guy here, no pulse", "no")
    assert out[-1]["spoken"].startswith(f"{rec.KEPT} Start CPR") and out[-1]["card_ids"] == ["child_cardiac_arrest"] and conv.record.weight_kg == 20
    out, conv = talk("80 kg, not breathing", "got another guy here, no pulse", "no")
    assert out[-1]["spoken"] == rec.KEPT and conv.pulse == "no"                             # the card is already on the screen
    out, conv = talk("80 kg, not breathing", "got another guy here, bleeding out from the leg", "no")
    assert out[1]["card_ids"] == ["limb_bleeding"] and out[-1]["spoken"] == f"{rec.KEPT} {ASK}" and conv.pulse_asked


# ── 3. "same patient" answers no clinical question (finding 108) ─────────────

@needs_pocket
@pytest.mark.parametrize("open_, ask", [(("not breathing",), ASK), (("he had a seizure",), SEIZURE_ASK),
                                        (("fell off a roof", "no pulse"), vr.ASK_TRAUMA), (("30 kg, no pulse",), vr.ASK_AGE)])
@pytest.mark.parametrize("said", ["same patient", "Same patient.", "same", "same guy", "same one", "no, same patient", "yes, same patient", "it's the same patient"])
def test_same_patient_is_asked_again(open_, ask, said):
    out, conv = talk(*open_, said)
    assert out[-1]["spoken"] == out[-1]["written"] == ask and not out[-1]["card_ids"]
    yes = "adult" if ask == vr.ASK_AGE else "yes"
    assert conv.turn(yes)["spoken"] == last(*open_, yes)["spoken"]                          # and it still takes its answer


@needs_pocket
def test_no_still_answers_and_same_patient_still_answers_new_patient():
    assert last("fell off a roof", "no pulse", "no")["card_ids"] == [ARREST]
    out, conv = chat("80 kg, broken leg", "I have a marine with a broken arm", "same patient")
    assert out[1]["spoken"] == NEW and conv.record.weight_kg == 80 and conv.new_asked is None


# ── 4. the pulse question's answers (finding 112) ────────────────────────────

@pytest.mark.parametrize("said, want", [
    ("carotid", "yes"), ("Carotid.", "yes"), ("a carotid", "yes"), ("carotid pulse", "yes"),
    ("yes at 40", "yes"), ("yes, at 40", "yes"), ("yeah at 40", "yes"), ("yes about 40", "yes"), ("yes 40", "yes"), ("yes at 40 bpm", "yes"),
    ("not really", "no"), ("Not really.", "no"), ("no, not really", "no"),
    ("I think so", "unsure"), ("i think so.", "unsure"), ("think so", "unsure"), ("yeah I think so", "unsure"), ("yes, I think so", "unsure"),
    ("carotid?", None), ("yes at 0", None), ("no carotid pulse", "no"), ("yes", "yes"), ("no", "no")])
def test_the_new_answers(said, want):
    assert r0.pulse_reply(said) == want, said


@needs_pocket
def test_they_go_where_they_say():
    assert passages(last("not breathing", "carotid")) and passages(last("not breathing", "yes at 40"))
    assert last("not breathing", "not really")["card_ids"] == last("not breathing", "I think so")["card_ids"] == [ARREST]


# ── 5. barely breathing (finding 111) ────────────────────────────────────────

@pytest.mark.parametrize("said, want", [
    ("barely breathing", True), ("he's barely breathing", True), ("she is barely breathing now", True), ("unconscious, barely breathing", True),
    ("was barely breathing, breathing fine now", False), ("not barely breathing", False), ("breathing", False), ("barely awake", False)])
def test_barely_breathing(said, want):
    assert r0.not_breathing(said) is want, said


@needs_pocket
def test_barely_breathing_asks_about_a_pulse():
    assert last("barely breathing")["spoken"] == ASK and last("barely breathing", "no")["card_ids"] == [ARREST]
    assert passages(last("barely breathing, has a pulse"))

"""Owner, 2026-12-23: who is meant after a birth, "what next" without the form (finding 115), a second person with a life
threat (116), more answers to the pulse question (117), and an adult breathing under 8 a minute (111). No index and no model
here."""
from __future__ import annotations

import pytest

import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_card_not_breathing_with_pulse import CARD, FOR_A_NEWBORN, NEWBORN_LINE, SIGNED
from test_v6_not_breathing import ARREST, ASK, SEIZURE_ASK, needs_pocket
from test_v6_pulse_questions import chat
from test_v6_card_child_cardiac_arrest import is_newborn_line

NEW = rec.ASK_NEW
WHO = "Mother or baby?"


def last(*turns):
    return chat(*turns)[0][-1]


def is_newborns(a):
    return a["card_ids"] == [CARD] and [ln["text"] for ln in a["lines"]] == FOR_A_NEWBORN


def is_adults(a):
    return a["card_ids"] == [CARD] and [ln["text"] for ln in a["lines"]] == SIGNED and NEWBORN_LINE not in a["written"]


# ── 1. mother or baby ────────────────────────────────────────────────────────

BABY = ["I just delivered a baby, not breathing", "just delivered the baby, not breathing", "just delivered the baby, he's not breathing",
        "we just delivered a baby boy and he's not breathing", "preemie, not breathing", "got a preemie here, not breathing",
        "premature baby, not breathing", "premature infant not breathing", "She just gave birth and the baby isn't breathing",
        "she just gave birth, the baby is not breathing", "woman just had a baby, the baby's not breathing",
        "25 year old female just gave birth, baby not breathing", "mom is fine, the newborn isn't breathing",
        "she just delivered a baby and it's not breathing", "just delivered a baby, barely breathing"]
MOTHER = ["She just gave birth and she's not breathing", "She just had a baby and she's not breathing",
          "just delivered the baby, the mother is not breathing", "she just gave birth and is not breathing",
          "25 year old female just gave birth, she's not breathing", "the woman who just gave birth is not breathing",
          "delivered the baby, baby is fine, mom's not breathing"]
UNCLEAR = ["just delivered, not breathing", "she just gave birth, not breathing", "I just delivered a baby and she's not breathing",
           "woman just delivered a baby, not breathing", "she just had a baby girl and she's not breathing", "just gave birth, not breathing"]


@needs_pocket
@pytest.mark.parametrize("said", BABY)
def test_the_baby_gets_the_newborn_card(said):
    out, conv = chat(said, "yes")
    assert out[0]["spoken"] == ASK and is_newborns(out[1]), out[1]["spoken"][:120]
    assert conv.record.age_years is None or conv.record.age_years < 1


@needs_pocket
@pytest.mark.parametrize("said", MOTHER)
def test_the_mother_gets_the_adults(said):
    out, conv = chat(said, "yes")
    assert out[0]["spoken"] == ASK and is_adults(out[1]), out[1]["spoken"][:120]
    assert not conv.record.patient.is_child                     # "had a baby" does not make her one


@needs_pocket
@pytest.mark.parametrize("said", UNCLEAR)
def test_not_clear_is_asked(said):
    out, conv = chat(said)
    assert out[0]["spoken"] == out[0]["written"] == WHO and not out[0]["card_ids"]
    assert conv.turn("baby")["spoken"] == ASK and is_newborns(conv.turn("yes"))
    _, conv = chat(said)
    assert conv.turn("the mother")["spoken"] == ASK and is_adults(conv.turn("yes"))
    assert not conv.record.patient.is_child


@needs_pocket
def test_an_arrest_too():
    assert last("She just gave birth and she has no pulse")["card_ids"] == [ARREST]
    assert last("She just had a baby and she has no pulse")["card_ids"] == [ARREST]          # not "Child in cardiac arrest"
    for said in ("just delivered the baby, no pulse", "preemie, no pulse", "she just gave birth, the baby has no pulse"):
        assert is_newborn_line(last(said)), said
    assert last("she just gave birth, no pulse")["spoken"] == WHO
    a = last("she just gave birth, bleeding out, not breathing")                            # that card is not delayed
    assert a["card_ids"] and a["spoken"].endswith(WHO)
    assert last("she just gave birth, no pulse", "mom")["card_ids"] == [ARREST]
    assert is_newborn_line(last("she just gave birth, no pulse", "the baby"))


@needs_pocket
def test_the_birth_in_an_earlier_turn():
    assert is_newborns(last("I just delivered a baby", "not breathing", "yes"))
    assert last("she just gave birth", "not breathing")["spoken"] == WHO
    assert is_adults(last("she just gave birth", "she's not breathing", "yes"))
    assert is_newborns(last("she just gave birth", "the baby's not breathing", "yes"))


@needs_pocket
def test_the_answers_to_it():
    q = "she just gave birth, not breathing"
    for said in ("mother", "mom", "the mom", "Mother.", "it's the mother"):
        assert is_adults(last(q, said, "yes")), said
    for said in ("baby", "the baby", "Baby.", "newborn", "it's the baby", "the baby's not breathing"):
        assert is_newborns(last(q, said, "yes")), said
    assert last(q, "same patient")["spoken"] == WHO and last(q, "no pulse")["spoken"] == WHO
    out, conv = chat(q, "new patient")
    assert out[-1]["spoken"] == rec.CLEARED and is_adults(chat(q, "new patient", "not breathing", "yes")[0][-1])


@needs_pocket
def test_the_other_of_the_two_is_a_new_patient():
    """The mother's record is never used for the baby."""
    out, conv = chat("she just gave birth, she's not breathing, 80 kg", "yes", "now the baby's not breathing")
    assert out[-1]["spoken"] == NEW and conv.turn("yes")["spoken"] == f"{rec.LEAD} {ASK}" and conv.record.weight_kg is None
    assert is_newborns(conv.turn("yes"))


@needs_pocket
def test_no_birth_no_question():
    for said in ("woman not breathing", "a baby is not breathing", "mother of two, not breathing", "delivered a shock, not breathing",
                 "just delivered 2 breaths, not breathing", "pregnant woman, not breathing"):
        assert last(said)["spoken"] != WHO, said
    for said in ("she just gave birth and she's bleeding", "just delivered a baby, BP 90/60"):
        assert WHO not in last(said)["spoken"], said
    assert r0.newborn("2 month old preemie") is False and r0.newborn("3 day old preemie") is True


# ── 2. "what next" without the form (115) ────────────────────────────────────

CARDS = [("bleeding out from the leg", "limb_bleeding"), ("bleeding from the groin", "junctional_hemorrhage"),
         ("tension pneumo", "tension_pneumothorax_needle_decompression"), ("hemorrhagic shock", "hemorrhagic_shock"), ("anaphylaxis, wheezing", "anaphylaxis"),
         ("he's seizing", "active_seizure"), ("cardiac arrest", ARREST)]


@needs_pocket
@pytest.mark.parametrize("said, card", CARDS)
@pytest.mark.parametrize("asks", ["what next", "What next?", "now what", "what else", "what do I do next", "what's next", "ok, what now"])
def test_what_next_goes_back_to_every_card(said, card, asks):
    out, conv = chat(said, asks)
    assert conv.reader is None and card in out[0]["card_ids"] and out[1]["card_ids"] == out[0]["card_ids"], out[1]["spoken"][:80]
    assert [ln["text"] for ln in out[1]["lines"]] == [ln["text"] for ln in out[0]["lines"]]


@needs_pocket
def test_what_next_after_something_done_and_on_the_breathing_card():
    for q in ("what next", "gave naloxone, what next", "he's on oxygen, what else", "bagging him, what next"):
        assert is_adults(last("not breathing", "yes", q)), q
    assert is_newborns(last("newborn, not breathing", "yes", "what next"))
    assert last("bleeding out from the leg", "tourniquet is on, what next")["card_ids"] == ["limb_bleeding"]


@needs_pocket
def test_what_next_about_something_else_or_someone_else_does_not():
    for q in ("he has a headache, what next", "what next for a broken arm", "what's the next dose of ketamine", "what else causes a fever"):
        assert not last("bleeding out from the leg", q).get("card_ids"), q
    assert not last("what next").get("card_ids")
    assert not last("bleeding out from the leg", "new patient", "what next").get("card_ids")
    assert not last("he's seizing", "it stopped", "what next").get("card_ids")


@needs_pocket
def test_what_next_after_a_childs_arrest_is_its_card_not_the_one_before_it():
    # owner, 2026-12-25 (finding 142): bleeding, then no pulse, asks "Traumatic arrest?" first
    assert last("bleeding out from the leg", "6 year old, no pulse", "no", "what next")["card_ids"] == ["child_cardiac_arrest"]


# ── 3. a second person with a life threat (116) ──────────────────────────────

@needs_pocket
def test_the_card_at_once_with_new_patient_first():
    a = last("80 kg male, BP 80/40", "got a marine here, GSW chest, no pulse")
    assert a["spoken"].startswith(f"{NEW} Injuries incompatible with life") and a["card_ids"] == ["traumatic_arrest"]
    for first in ("80 kg male, broken leg", "not breathing", "bleeding out from the leg"):
        for said, card in (("got another guy here, no pulse", ARREST), ("another guy here is seizing", "active_seizure"),
                           ("second casualty, bleeding out from the arm", "limb_bleeding"), ("another guy, not breathing, has a pulse", CARD)):
            a = last(first, said)
            assert a["spoken"].startswith(f"{NEW} ") and a["card_ids"] == [card], (first, said, a["spoken"][:80])
    assert last("not breathing", "yes", "another guy here, not breathing")["spoken"] == NEW
    assert last("80 kg, broken leg", "got another one here, RR 6")["spoken"] == NEW
    assert last("not breathing", "yes", "another guy here, not breathing", "yes")["spoken"] == f"{rec.LEAD} {ASK}"


@needs_pocket
def test_nothing_of_the_first_patient_is_used():
    child, new = "6 year old, 20 kg, broken arm", "got another guy here"
    assert last(child, f"{new}, no pulse")["card_ids"] == [ARREST]
    out, conv = chat(child, f"{new} with a headache", "no pulse")        # an arrest while "New patient?" is open is his
    assert out[-1]["spoken"].startswith(NEW) and out[-1]["card_ids"] == [ARREST]
    assert conv.record.weight_kg == 20 and conv.tap("epinephrine", "Cardiac Arrest")["spoken"] == NEW
    assert conv.turn("yes")["spoken"] == rec.CLEARED and conv.record.is_empty() and conv.pulse == "no"
    a = last("newborn, not breathing", "yes", f"{new}, not breathing, has a pulse")
    assert a["spoken"].startswith(NEW) and is_adults(a)
    out, conv = chat("80 kg, broken leg", "got a newborn here, not breathing, has a pulse")
    a = out[-1]
    assert conv.record.weight_kg == 80 and not conv.record.patient.is_child
    assert chat("80 kg, broken leg", "got a 6 year old here, no pulse", "no")[1].record.weight_kg is None    # the same patient, a child
    assert a["spoken"].startswith(NEW) and is_newborns(a)


@needs_pocket
def test_yes_then_what_next_is_the_new_ones_card():
    out = chat("80 kg, broken leg", "another guy here, not breathing, has a pulse", "yes", "what next")[0]
    assert out[2]["spoken"] == rec.CLEARED and is_adults(out[3])


@needs_pocket
def test_no_is_the_same_patient():
    out, conv = chat("80 kg, broken leg", "got a marine here, bleeding out from the leg", "no")
    assert out[-1]["spoken"] == rec.KEPT and conv.record.weight_kg == 80
    assert last("6 year old, broken arm", "got another guy here, no pulse", "no")["card_ids"] == ["child_cardiac_arrest"]


@needs_pocket
@pytest.mark.parametrize("said", ["another guy here is bagging him", "Another guy here is bagging him.", "another medic is bagging him",
                                  "got another guy here bagging him", "the other guy over here is doing compressions", "another guy is helping me"])
def test_a_helper_is_not_a_patient(said):
    for first in (("80 kg, not breathing",), ("80 kg, not breathing", "yes")):
        out, conv = chat(*first, said)
        assert NEW not in out[-1]["spoken"] and conv.new_asked is None and conv.record.weight_kg == 80, first


@needs_pocket
def test_a_first_patient_is_not_a_second_one():
    for said in ("got a marine here, no pulse", "another guy here, no pulse"):
        assert NEW not in last(said)["spoken"], said


# ── 4. the pulse question's answers (117) ────────────────────────────────────

@pytest.mark.parametrize("said, want", [
    ("femoral", "yes"), ("Femoral.", "yes"), ("a femoral", "yes"), ("femoral pulse", "yes"), ("at 40", "yes"), ("about 40", "yes"), ("at 40 bpm", "yes"),
    ("no carotid", "no"), ("No carotid.", "no"), ("no carotid pulse", "no"), ("no femoral", "no"),
    ("I think he has a pulse", "unsure"), ("i think she's got a pulse", "unsure"), ("I think there's a pulse", "unsure"), ("I think I feel a pulse", "unsure"),
    ("I think he has a weak pulse", "unsure"), ("yes, I think he has a pulse", "unsure"), ("I don't think he has a pulse", "unsure"),
    ("no radial", None), ("at 0", None), ("femoral?", None), ("no radial, femoral only", "yes"), ("he has a pulse", "yes")])
def test_the_answers(said, want):
    assert r0.pulse_reply(said) == want, said


@needs_pocket
def test_where_they_go():
    assert is_adults(last("not breathing", "femoral")) and is_adults(last("not breathing", "at 40"))
    for said in ("no carotid", "I think he has a pulse"):
        assert last("not breathing", said)["card_ids"] == [ARREST], said


@needs_pocket
def test_hardly_breathing_asks():
    assert last("hardly breathing")["spoken"] == last("he's hardly breathing")["spoken"] == ASK
    assert not r0.not_breathing("hardly breathing hard") and not r0.not_breathing("he was hardly breathing, now he's breathing fine")


# ── 5. an adult breathing under 8 a minute ───────────────────────────────────

SLOW = ["adult, breathing 4 times a minute", "RR 6", "male, RR of 6", "resp rate 5", "respirations are 4", "breathing at 6", "breathing 6 a minute",
        "6 breaths a minute", "30 year old, respiratory rate is 7", "BP 120/80, HR 60, RR 6", "breathing only 5 times per minute", "RR down to 4",
        "RR 7 after morphine", "got another set of vitals, RR 6"]


@needs_pocket
@pytest.mark.parametrize("said", SLOW)
def test_slow_breathing_asks_about_a_pulse(said):
    out, conv = chat(said, "yes")
    assert out[0]["spoken"].endswith(ASK) and is_adults(out[1]), out[0]["spoken"][:100]
    assert ARREST in last(said, "no")["card_ids"]


@needs_pocket
@pytest.mark.parametrize("said", ["RR 8", "RR 12", "breathing 10 times a minute", 
                                  "bagging him at 6 breaths a minute", "vent RR 6", "ventilating at 6 a minute", "RR 60", "respirations 6 hours ago were normal",
                                  "give 5 breaths a minute", "breathing at 6 liters", "RR 6 to 24"])
def test_these_do_not_ask(said):
    assert ASK not in last(said)["spoken"]


@needs_pocket
def test_slow_breathing_and_what_is_already_known():
    assert is_adults(last("RR 6, has a pulse"))
    a = last("bleeding out from the leg, RR 6")
    assert a["card_ids"] == ["limb_bleeding"] and a["spoken"].endswith(ASK)
    assert last("naloxone for opioid overdose, RR 6")["lane"] == "pocket"
    assert ASK not in last("RR 6, can I give morphine")["spoken"]                             # goes where its hold is

"""Owner, 2026-12-23: anaphylaxis without the word; "what next" never tells a drug just said given (and finding 124); a reply to
the pulse question that is not understood; slow breathing after a drug and in a child; "baby came out blue". No index and no
model here."""
from __future__ import annotations

import pytest

import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_card_not_breathing_with_pulse import CARD
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat
from test_v6_who_and_next import is_newborns

ANA = "anaphylaxis"
ASK_ALLERGY = "Trouble breathing, throat or tongue swelling, or low blood pressure? Say yes or no."
EPI1 = "Anaphylaxis with shock or breathing trouble: epinephrine IM now."
EPI2 = "No better after the first epinephrine: epinephrine IM again."


def last(*turns):
    return chat(*turns)[0][-1]


# ── 1. anaphylaxis without the word ──────────────────────────────────────────

NOW = ["bee sting, throat swelling", "hives and wheezing", "allergic reaction, trouble breathing", "allergic reaction to peanuts, can't breathe",
       "stung by a wasp, his tongue is swollen", "hives, BP 80/40", "hives and hypotensive", "allergic reaction, he's in shock", "ate shrimp, tongue swelling",
       "ate peanuts, throat is closing up", "ate peanuts and now he's wheezing", "reaction to amoxicillin, short of breath", "reaction to the antibiotic, throat swelling",
       "gave ceftriaxone, now his throat is swelling", "took ibuprofen, tongue swelling", "fire ant stings, difficulty breathing", "got stung, can't breathe",
       "covered in hives, struggling to breathe", "urticaria with stridor", "6 year old, hives, wheezing", "allergic to bees, got stung, throat is tight",
       "having an allergic reaction, systolic 78", "insect sting, wheezing", "swelling of the throat after a bee sting", "bad reaction to shellfish, trouble breathing",
       "asthma, now hives and wheezing", "allergic reaction, not breathing well", "hives, SOB", "food allergy reaction, throat swelling"]
ASKED = ["hives", "allergic reaction", "he has hives", "allergic reaction to peanuts", "hives all over, what do I give", "what do I do for an allergic reaction",
         "reaction to amoxicillin", "hives, no wheezing", "face is swelling, hives", "benadryl for hives", "diphenhydramine for allergic reaction"]
NOT = ["asthma, wheezing", "asthma attack, can't breathe", "allergic to penicillin", "allergic to penicillin, can't breathe", "penicillin allergy, wheezing",
       "snake bite, throat swelling", "dog bite, BP 80/40", "rattlesnake bite, trouble breathing", "smoke inhalation, throat swelling", "burns to the face, throat swelling",
       "history of allergic reactions, now chest pain", "had an allergic reaction last year, trouble breathing", "allergies: hives with penicillin. chest pain, trouble breathing",
       "bee sting", "transfusion reaction", "pupils no reaction to light, BP 80/40", "gave fentanyl, BP 80/40", "gave albuterol, still wheezing",
       "pneumonia on ceftriaxone, trouble breathing", "no hives, wheezing", "throat swelling", "gunshot to the neck, throat swelling"]


@needs_pocket
@pytest.mark.parametrize("said", NOW)
def test_the_card_at_once(said):
    a = last(said)
    assert ANA in a["card_ids"] and EPI1 in a["spoken"], a["spoken"][:120]


@needs_pocket
@pytest.mark.parametrize("said", ASKED)
def test_alone_it_is_asked_and_no_drug_is_offered(said):
    out, conv = chat(said)
    assert out[0]["spoken"] == out[0]["written"] == ASK_ALLERGY and not out[0]["card_ids"] and out[0]["pocket"] is None and not out[0].get("screen")
    assert conv.turn("yes")["card_ids"] == [ANA]
    a = last(said, "no")
    assert not a.get("card_ids") and ASK_ALLERGY not in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", NOT)
def test_not_the_card_and_not_asked(said):
    a = last(said)
    assert ANA not in (a.get("card_ids") or []) and ASK_ALLERGY not in a["spoken"], a["spoken"][:120]


@needs_pocket
def test_the_answers_to_it():
    for said in ("yes", "yes, his tongue is swelling", "his throat is swelling", "he's wheezing", "BP is 80/40", "trouble breathing"):
        assert last("hives", said)["card_ids"] == [ANA], said
    for said in ("no", "nope", "none", "no, just hives", "no trouble breathing, no swelling, BP is fine", "he's breathing fine"):
        out, conv = chat("hives", said)
        assert not out[1].get("card_ids") and conv.allergy_asked is None, said
    for said in ("not sure", "checking", "what do I give him", "he's 80 kg", "benadryl", "what next", "same patient"):
        assert last("hives", said)["spoken"] == ASK_ALLERGY, said                        # no allergy drug before the answer
    assert chat("hives", "he's 80 kg")[1].record.weight_kg == 80
    assert last("hives", "bleeding out from the leg")["card_ids"] == ["limb_bleeding"]
    assert last("hives", "no pulse")["card_ids"] == [ARREST]
    assert last("hives", "new patient")["spoken"] == rec.CLEARED


@needs_pocket
def test_said_over_two_turns():
    assert last("bee sting", "his throat is swelling")["card_ids"] == [ANA]
    assert last("hives", "no", "now he's wheezing")["card_ids"] == [ANA]
    assert last("wheezing and BP 80/50", "he has hives too")["card_ids"] == [ANA]
    assert not last("anaphylaxis", "BP 80/40").get("card_ids")                            # the card is up: recorded, as today
    assert last("hives", "no", "still has hives")["spoken"] != ASK_ALLERGY                # answered already
    assert ANA not in (last("bee sting", "new patient, asthma, wheezing").get("card_ids") or [])


@needs_pocket
def test_with_another_life_threat():
    a = last("bee sting, not breathing")
    assert a["card_ids"] == [ANA] and a["spoken"].endswith(ASK)
    assert ARREST in last("bee sting, no pulse")["card_ids"]
    assert last("hives, bleeding out from the leg")["card_ids"] == ["limb_bleeding"]
    a = last("80 kg, broken leg", "got another guy here, bee sting, throat swelling")
    assert a["spoken"].startswith(rec.ASK_NEW) and a["card_ids"] == [ANA]


@needs_pocket
def test_epinephrine_asked_for_is_never_delayed():
    assert ASK_ALLERGY not in last("epinephrine for allergic reaction")["spoken"]


# ── 2. what next ─────────────────────────────────────────────────────────────

@needs_pocket
@pytest.mark.parametrize("turns", [
    ("anaphylaxis", "gave epi, what next"), ("anaphylaxis", "gave epi", "what next"), ("anaphylaxis", "gave epinephrine IM", "what next"),
    ("anaphylaxis", "used his epipen, what next"), ("anaphylaxis", "epi is in, what next"), ("anaphylaxis", "epi given, what now"),
    ("anaphylaxis", "gave epi no change what next"), ("anaphylaxis", "gave epi but not benadryl, what next"),
    ("bee sting, throat swelling", "gave epi", "what else"), ("anaphylaxis, gave epi",), ("anaphylaxis", "gave epi, still wheezing, what next"), ("anaphylaxis", "gave epi and benadryl, what next"),
    ("anaphylaxis", "I gave him 0.3 of epi IM 5 min ago, BP still 80/40, what now")])
def test_after_epi_it_starts_at_the_second(turns):
    a = last(*turns)
    assert a["card_ids"] == [ANA] and EPI1 not in a["spoken"] and a["spoken"].startswith(EPI2), a["spoken"][:160]
    assert EPI1 in a["written"] and next(ln for ln in a["lines"] if ln["text"].startswith(EPI1))["done"]       # on the screen, marked


@needs_pocket
@pytest.mark.parametrize("card, said, gone, stays", [
    ("he's seizing", "gave midazolam", "Give a benzodiazepine now", "Check the blood glucose"),
    ("he's seizing", "gave ativan", "Give a benzodiazepine now", "Check the blood glucose"),
    ("he's seizing", "gave dextrose", "Low glucose: dextrose", "Give a benzodiazepine now"),
    ("anaphylaxis", "gave benadryl", "diphenhydramine", EPI1), ("anaphylaxis", "gave albuterol", "Wheeze: albuterol", EPI1),
    ("bleeding out from the leg", "gave TXA", "Tranexamic acid", "Dressing soaked through"),
    ("hemorrhagic shock", "gave TXA", "Tranexamic acid", "Calcium chloride"),
    ("no pulse", "gave amiodarone", "and amiodarone.", "epinephrine, repeated"), ("no pulse", "gave magnesium", "magnesium sulfate", "and amiodarone.")])
def test_a_drug_just_given_is_not_told_again(card, said, gone, stays):
    for turns in ((card, f"{said}, what next"), (card, said, "what next")):
        a = last(*turns)
        assert a["card_ids"] and gone not in a["spoken"] and stays in a["spoken"], (turns, a["spoken"][:300])


@needs_pocket
def test_repeat_epinephrine_in_an_arrest_stays_as_signed():
    a = last("no pulse", "gave epi, what next")
    assert "Still shockable: shock, 2 minutes of CPR, and epinephrine, repeated." in a["spoken"]
    assert "Not shockable, asystole or PEA: epinephrine as soon as possible, repeated." in a["spoken"]


@needs_pocket
def test_not_given_is_still_told():
    for said in ("haven't given epi, what next", "no epi yet, what next", "should I have given epi, what next", "about to give epi, what next"):
        assert EPI1 in chat("anaphylaxis", said, "what next")[0][-1]["spoken"], said
    assert EPI1 in last("anaphylaxis", "gave epi", "new patient", "anaphylaxis")["spoken"]
    assert EPI1 in last("80 kg, anaphylaxis", "gave epi", "got another guy here, anaphylaxis")["spoken"]


@needs_pocket
def test_a_card_with_no_drug_line_speaks_every_line_not_done():
    a = last("bleeding from the groin", "what next")
    lines = [ln["text"] for ln in a["lines"]]
    assert all(t in a["spoken"] for t in lines) and len(lines) == 4
    a = last("bleeding from the groin", "packed it, what next")
    assert lines[0] not in a["spoken"] and all(t in a["spoken"] for t in lines[1:])
    a = last("tension pneumo", "needled him, what next")
    assert "Needle decompression now" not in a["spoken"] and "Follow with tube thoracostomy" in a["spoken"]


@needs_pocket
def test_an_open_procedure_still_steps_on():
    out, conv = chat("failed airway", "next")
    assert out[1]["lane"] == "pocket" and not out[1]["card_ids"]


# ── 3. the pulse question ────────────────────────────────────────────────────

@needs_pocket
@pytest.mark.parametrize("said", ["no radial", "there's one", "he has a headache", "what", "uh", "he's 80 kg", "what next"])
def test_not_understood_is_asked_once_more(said):
    out, conv = chat("not breathing", said)
    assert out[1]["spoken"] == ASK and conv.pulse_asked is not None
    assert conv.turn("yes")["card_ids"] == [CARD]
    assert last("not breathing", said, "no")["card_ids"] == [ARREST]


@needs_pocket
def test_what_else_is_said_beside_it_is_not_lost():
    assert chat("not breathing", "he's 80 kg")[1].record.weight_kg == 80
    a = last("not breathing", "he's bleeding out from the leg")
    assert a["card_ids"] == ["limb_bleeding"] and a["spoken"].endswith(ASK)
    assert last("not breathing", "naloxone dose for opioid overdose")["lane"] == "pocket"
    assert ASK not in last("not breathing", "no radial", "no radial")["spoken"]            # once more, not for ever


@needs_pocket
@pytest.mark.parametrize("said", ["RR 4 after fentanyl", "gave fentanyl, RR 4", "RR 4 after fentanyl, what next", "6 year old, RR 6", "infant breathing 5 times a minute",
                                  "child, breathing 4 times a minute", "newborn, RR 6", "allergic reaction to morphine, RR 6"])
def test_slow_breathing_after_a_drug_and_in_a_child(said):
    out, conv = chat(said, "yes")
    assert out[0]["spoken"].endswith(ASK) and out[1]["card_ids"] == [CARD]


@needs_pocket
def test_a_drug_asked_for_is_still_held_or_sent():
    assert last("fentanyl for pain, RR 4")["lane"] == "hold"
    assert ASK not in last("RR 4 after fentanyl, can I give more fentanyl")["spoken"]
    assert last("RR 4 after fentanyl, naloxone dose")["lane"] == "hold"                   # as today


@needs_pocket
def test_baby_came_out_blue_is_a_newborn():
    for said in ("baby came out blue", "Baby came out blue.", "the baby came out limp", "baby just came out, he's blue"):
        assert r0.newborn(said) is True, said
        assert is_newborns(last(f"{said}, not breathing", "yes")) and is_newborns(last(said, "not breathing", "yes")), said
    for said in ("baby came out of surgery", "baby came out of the pool blue"):
        assert r0.newborn(said) is not True, said

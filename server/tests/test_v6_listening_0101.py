"""Listening (owner, 2027-01-01). a: a route said with epinephrine answers "IM or infusion?" (finding 181). b: that question has its
two buttons (finding 180). c: a reply to Pocket's question that is not an answer keeps it open, and no reply becomes a drug that was
not said. d: one list of words for a low pressure (finding 177). e: "can't get a pressure" is low, a broken cuff is not. f: "Mother or
baby?" not understood twice, with no word of a pulse, asks for the pulse (finding 178). g: "why isn't it stopping" and "haven't found
the bleeding" (finding 179). No index and no model here."""
from __future__ import annotations

import pytest

import v6_bleeding
import v6_router as vr
import v6_rule0 as r0
from test_v6_pulse_questions import chat, needs_pocket

ARREST, CHILD, SHOCK, LIMB, JUNC, ANA = "adult_cardiac_arrest", "child_cardiac_arrest", "hemorrhagic_shock", "limb_bleeding", "junctional_hemorrhage", "anaphylaxis"
NOT_BREATHING = "not_breathing_with_pulse"
NEWBORN = "Newborn: start CPR, 90 compressions and 30 breaths a minute."
WHERE = "Hold pressure. Where is the bleeding?"


def last(*turns):
    return chat(*turns)[0][-1]


def same(a, b):
    assert (a.get("card_ids") or [], a["spoken"]) == (b.get("card_ids") or [], b["spoken"]), (a["spoken"], b["spoken"])


# ── a. the route said with the drug ──

OPEN = [("anaphylaxis, 50 year old, 80 kg",), ("anaphylaxis",), ("bee sting, throat swelled up, 30 kg, 8 year old",)]


@needs_pocket
@pytest.mark.parametrize("before", OPEN, ids=str)
@pytest.mark.parametrize("said", ["Epi IM", "epinephrine IM", "IM epi", "epi I.M.", "IM epinephrine please"])
def test_im_said_is_the_im_read_back(before, said):
    a = last(*before, said)
    assert a["spoken"] != vr.ASK_EPI
    same(a, last(*before, "epi IV", "IM"))


@needs_pocket
@pytest.mark.parametrize("before", OPEN, ids=str)
@pytest.mark.parametrize("said", ["Epinephrine infusion", "epi drip", "epinephrine drip", "epi infusion please"])
def test_infusion_said_is_the_infusion_read_back(before, said):
    a = last(*before, said)
    assert a["spoken"] != vr.ASK_EPI
    same(a, last(*before, "epi IV", "infusion"))


@needs_pocket
def test_a_weight_said_with_it_is_used():
    same(last("anaphylaxis", "epi IM, 80 kg"), last("anaphylaxis", "epi IV, 80 kg", "IM"))


@needs_pocket
@pytest.mark.parametrize("said", ["epi IV", "Epi IV", "epi IO", "epi IV push", "epi IM or drip", "IM and IV epi", "epi IV drip", "epi IM or infusion", "epi not IM",
                                  "epi, not the drip"])
def test_these_are_still_asked(said):
    out, conv = chat("anaphylaxis, 50 year old, 80 kg", said)
    assert out[-1]["spoken"] == vr.ASK_EPI, out[-1]["spoken"]
    assert "milligram" not in conv.turn("confirm")["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["epi IM or subcutaneous", "epi IM or by mouth", "epi IM or intranasal"])
def test_im_with_another_route_is_not_read_back(said):
    assert "Confirm?" not in last("anaphylaxis, 50 year old, 80 kg", said)["spoken"]


# ── b. the two buttons ──

@needs_pocket
def test_the_question_has_its_two_buttons():
    a = last("anaphylaxis, 50 year old, 80 kg", "epi IV")
    assert [b["label"] for b in a["ask"]["buttons"]] == ["IM", "Infusion"]
    for button in a["ask"]["buttons"]:
        assert last("anaphylaxis, 50 year old, 80 kg", "epi IV", button["say"])["spoken"].endswith("Confirm?"), button


@needs_pocket
@pytest.mark.parametrize("reply", ["yes", "IV", "same patient"])
def test_asked_again_keeps_them(reply):
    a = last("anaphylaxis, 50 year old, 80 kg", "epi IV", reply)
    assert a["spoken"].endswith(vr.ASK_EPI) and [b["label"] for b in a["ask"]["buttons"]] == ["IM", "Infusion"]


@needs_pocket
def test_the_page_is_sent_them():
    import v6_beta
    a = v6_beta.answer_json(last("anaphylaxis, 50 year old, 80 kg", "epi IV"), "epi IV", "1")
    assert [b["label"] for b in a["ask"]["buttons"]] == ["IM", "Infusion"]


# ── c. a reply to Pocket's question that is not an answer ──

NOT_AN_ANSWER = ["I don't know", "I don\u2019t know", "i dont know", "can't tell", "cannot tell", "I can not tell", "no idea", "no clue", "not sure", "I'm not sure", "hang on", "hold on",
                 "he's big", "huge guy", "we don't know his weight", "I can't", "dunno", "wait", "one sec", "checking", "what next"]
QUESTIONS = {"weight": (("ketamine for pain IV",), "80 kg"), "weight after route": (("ketamine for pain", "IV"), "80 kg"),
             "kilos or pounds": (("ketamine for pain IV", "80"), "kilos"), "indication": (("ketamine IV, 80 kg",), "pain"),
             "route": (("ketamine for pain, 80 kg",), "IV"), "fentanyl weight": (("fentanyl for pain IV",), "80 kg")}


@needs_pocket
@pytest.mark.parametrize("q", QUESTIONS)
@pytest.mark.parametrize("reply", NOT_AN_ANSWER)
def test_the_question_stays_open(q, reply):
    before, answer = QUESTIONS[q]
    out, conv = chat(*before, reply)
    assert out[-1]["spoken"] == out[-2]["spoken"], (reply, out[-1]["spoken"])
    after = conv.turn(answer)
    assert after["spoken"].endswith("Confirm?") or after["spoken"].endswith("?"), after["spoken"]
    same(after, last(*before, answer))


@needs_pocket
def test_the_weight_said_next_is_read_back():
    a = last("ketamine for pain IV", "I don't know", "80 kg")
    assert a["spoken"].startswith("Ketamine") and a["spoken"].endswith("eighty kilos. Confirm?"), a["spoken"]


@needs_pocket
@pytest.mark.parametrize("reply", ["not IM", "not IV", "no IM", "don't give IM", "not the IV", "I can't get IV access"])
def test_a_route_refused_is_not_read_back(reply):
    out, conv = chat("ketamine for pain, 80 kg", reply)
    assert out[-1]["spoken"] == out[-2]["spoken"], out[-1]["spoken"]
    assert "milligram" not in conv.turn("confirm")["spoken"]


@needs_pocket
@pytest.mark.parametrize("reply", ["I don't know", "can't tell", "I can't", "don't"])
def test_at_the_read_back_no_other_drug_is_read(reply):
    out, conv = chat("ketamine for pain IV", "80 kg", reply)
    assert "Diltiazem" not in out[-1]["spoken"] and out[-1]["spoken"] != "Ketamine?", out[-1]["spoken"]
    assert conv.turn("confirm")["spoken"].startswith("Ketamine")


@needs_pocket
def test_cancel_works():
    assert last("ketamine for pain IV", "cancel")["spoken"] == "Cancelled."
    assert last("ketamine for pain IV", "I don't know, cancel")["spoken"] == "Cancelled."
    assert last("ketamine for pain IV", "no")["spoken"] == "Cancelled."


@needs_pocket
def test_a_life_threat_works():
    assert LIMB in last("ketamine for pain IV", "not sure, he's bleeding out from the leg")["card_ids"]


@needs_pocket
def test_new_patient_works():
    assert "cleared" in last("ketamine for pain IV", "new patient")["spoken"]


@needs_pocket
def test_a_drug_said_by_name_works():
    same(last("ketamine for pain IV", "I don't know, fentanyl instead"), last("ketamine for pain IV", "fentanyl instead"))
    assert "STEMI" in last("ketamine for pain IV", "I don't know, fentanyl instead", "80 kg")["spoken"]     # fentanyl's uses


@needs_pocket
def test_a_weight_said_with_it_is_taken():
    a = last("ketamine for pain IV", "not sure, maybe 80 kg")
    assert a["spoken"].endswith("eighty kilos. Confirm?"), a["spoken"]
    b = last("ketamine for pain IV", "can't tell, 80 kg")
    assert b["spoken"].startswith("Ketamine") and b["spoken"].endswith("eighty kilos. Confirm?"), b["spoken"]


# ── d and e. a low pressure ──

LOW = ["BP is 78 over 40", "78 over 40", "78/40", "BP 78", "pressure's 78", "78 systolic", "80 over palp", "80 palp", "BP seventy-eight over forty", "hypotensive at 78/40",
       "he's hypotensive", "pressure is in the 70s", "BP seventy over forty", "BP's 78", "systolic of 78", "blood pressure is low", "can't get a pressure", "unable to get a BP",
       "cannot get a blood pressure", "couldn't get a BP"]
NOT_LOW = ["118 systolic", "120 over 80", "120 over palp", "the cuff's broken", "the cuff won't read", "can't get a pressure, the cuff's broken", "BP 118/70", "BP one hundred and twenty over eighty",
           "BP one eighteen over seventy", "he's not hypotensive", "no hypotension", "can't get pressure on the wound", "can't get a pressure dressing on"]


@needs_pocket
@pytest.mark.parametrize("said", LOW)
def test_low_opens_the_shock_card(said):
    a = last("GSW to the belly", said)
    assert a["card_ids"] == [SHOCK], (said, a["spoken"])
    same(a, last("GSW to the belly", "BP is 78 over 40"))


@needs_pocket
@pytest.mark.parametrize("said", LOW)
def test_low_answers_the_allergy_question(said):
    assert last("bee sting, he has hives", said)["card_ids"] == [ANA], said


@needs_pocket
@pytest.mark.parametrize("said", NOT_LOW)
def test_these_are_not_low(said):
    assert not last("GSW to the belly", said).get("card_ids"), said
    assert ANA not in (last("bee sting, he has hives", said).get("card_ids") or []), said


@pytest.mark.parametrize("said", ["24/7", "gave insulin 70/30", "70/30 mix", "held direct pressure for 45 seconds", "apply pressure", "pressure on the wound 60 seconds", "sats 80", "HR 78", "pain 7/10",
                                  "he's in his 70s", "BP and heart rate 60", "target BP 80", "keep his pressure at 80", "permissive hypotension", "CPR 30/2", "history of hypotension",
                                  "BP is 118, heart rate 50", "BP one eighty over ninety"])
def test_other_numbers_are_no_low_pressure(said):
    import v6_pressure
    assert not v6_pressure.low(said), said


# ── f. "Mother or baby?" not understood twice, no word of a pulse ──

BORN = ("she gave birth, not breathing", "purple", "purple")


@needs_pocket
def test_the_pulse_is_asked():
    assert last(*BORN)["spoken"] == r0.PULSE_ASK


@needs_pocket
@pytest.mark.parametrize("reply", ["no", "not sure", "no pulse"])
def test_no_opens_the_mothers_arrest_card_with_the_newborns_line(reply):
    a = last(*BORN, reply)
    assert a["card_ids"] == [ARREST, CHILD] and [ln["text"] for ln in a["lines"]][-1] == NEWBORN, (a["card_ids"], a["spoken"])
    same(a, last("she gave birth, no pulse", "purple", "purple"))


@needs_pocket
def test_not_understood_twice_again_is_no_pulse():
    assert last(*BORN, "purple", "purple")["card_ids"] == [ARREST, CHILD]


@needs_pocket
def test_a_dose_still_asks_who():
    assert last(*BORN, "no", "epi dose")["spoken"] == r0.WHO_ASK


@needs_pocket
def test_yes_is_the_not_breathing_card_for_both():
    a = last(*BORN, "yes")
    assert a["card_ids"][0] == NOT_BREATHING, (a["card_ids"], a["spoken"])
    theirs = [ln["text"] for ln in r0.card_lines(r0.load_card(NOT_BREATHING), newborn=True) if ln.get("only_for")]
    assert theirs and all(t in [ln["text"] for ln in a["lines"]] for t in theirs)


@needs_pocket
@pytest.mark.parametrize("who,want", [("the baby", True), ("the mother", False)])
def test_who_said_then_settles_it(who, want):
    out, conv = chat(*BORN, who)
    assert out[-1]["spoken"] == r0.PULSE_ASK and conv.newborn is want
    assert (NEWBORN in conv.turn("no")["written"]) is want


# ── g. heavy bleeding ──

@needs_pocket
@pytest.mark.parametrize("said", ["why isn't it stopping", "Why isn't it stopping?", "why won't it stop", "but why isn't this stopping"])
def test_why_isnt_it_stopping_is_yes(said):
    a = last("he's bleeding", said)
    assert a["spoken"] == WHERE, a["spoken"]
    same(a, last("he's bleeding", "yes"))


@needs_pocket
@pytest.mark.parametrize("said", ["haven't found the bleeding", "we haven't found the bleeding yet", "have not found the source of the bleeding", "I haven't been able to find the bleeding"])
def test_not_found_is_bleeding_now(said):
    same(last(said), last("can't find the bleeding"))
    assert last("he's bleeding", said)["spoken"] == WHERE


@pytest.mark.parametrize("said", ["haven't found any bleeding", "we haven't found a bleed", "haven't found the bleeding control kit", "no bleeding found"])
def test_these_are_not_bleeding_now(said):
    assert not v6_bleeding.heavy(said), said


@needs_pocket
def test_why_alone_outside_the_question_is_as_it_was():
    assert not last("why isn't it stopping").get("card_ids")


# ── a drug nobody said (found 2027-01-01): Pocket hears "can't" as ket and "don't" as dilt ──

@needs_pocket
@pytest.mark.parametrize("turns", [("cannot move his leg, pain dose 80 kg IV",), ("I don't know the dose",), ("don't know how much for pain IV 80 kg",),
                                   ("can't move his leg, pain dose 80 kg IV",)], ids=str)
def test_a_drug_nobody_said_is_not_read(turns):
    said = last(*turns)["spoken"]
    assert "Confirm?" not in said and said not in ("Ketamine?", "Diltiazem?"), said

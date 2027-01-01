"""Listening (owner, 2026-12-28). a: "over" is "/" in a blood pressure (finding 170). b: "his breathing stopped" is not breathing. c: "Mother or baby?"
not understood twice in an arrest opens both cards (finding 171). d: more words for heavy bleeding, and the dark is Not sure (finding 174).
e: "not another shot" does not ask for IM. No index and no model here."""
from __future__ import annotations

import pytest

import v6_bleeding
import v6_reply
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK
from test_v6_pulse_questions import chat, needs_pocket

CHILD, SHOCK, LIMB, JUNC, ANA = "child_cardiac_arrest", "hemorrhagic_shock", "limb_bleeding", "junctional_hemorrhage", "anaphylaxis"
WHERE = "Hold pressure. Where is the bleeding?"
NEWBORN = "Newborn: start CPR, 90 compressions and 30 breaths a minute."


def last(*turns):
    return chat(*turns)[0][-1]


def seen(out):
    return [(a.get("lane"), a.get("card_ids"), a["spoken"]) for a in out]


# ── a. "over" in a blood pressure ──

PRESSURES = [
    ("bleeding bad", "BP is {}"), ("bleeding bad", "his pressure is {}"), ("bleeding bad", "{}"), ("he's bleeding", "BP is {}"), ("BP is {}, GSW to the chest",),
    ("bee sting, he has hives, BP is {}",), ("bee sting, he has hives", "BP {}"), ("bee sting, he has hives", "BP {}", "what next"), ("blood pressure's {}, stabbed in the belly",),
    ("80 kg, BP {}", "what next"), ("shot in the leg, bleeding", "BP {}"), ("shot in the belly", "BP is {} now"), ("he's in shock, {}, GSW chest",),
    ("BP {}, 6 year old, 20 kg", "ondansetron dose IV"), ("no pulse", "BP is {}"), ("80 kg, broken leg", "got another guy here, GSW chest, BP {}")]


@needs_pocket
@pytest.mark.parametrize("turns", PRESSURES, ids=" / ".join)
@pytest.mark.parametrize("n", [("70 over 40", "70/40"), ("70  Over 40", "70/40"), ("118 over 76", "118/76")])
def test_over_is_a_slash_everywhere(turns, n):
    said, conv = chat(*(t.format(n[0]) for t in turns))
    want, other = chat(*(t.format(n[1]) for t in turns))
    assert seen(said) == seen(want)
    assert conv.record.vitals == other.record.vitals and conv.record.weight_kg == other.record.weight_kg and conv.record.age_years == other.record.age_years


@needs_pocket
def test_under_where_is_the_bleeding_it_is_shock():
    assert last("bleeding bad", "BP is 70 over 40")["card_ids"] == [SHOCK]
    assert last("bee sting, he has hives, BP is 70 over 40")["card_ids"] == [ANA]


@pytest.mark.parametrize("said", [
    "give 150 over 10 minutes", "amiodarone 150 over 10", "run 100 over 30 min", "100 over 20 minutes", "TXA 100 over 10", "infuse 250 over 60", "BP 90 over 10 minutes",
    "bleeding for over 40 minutes", "80 over 80", "pain 10 over 10", "he's 80, over 40 of them hurt", "40 over 70", "set the rate at 100 over 50", "gave 100 over 40 seconds",
    "80 kg over 40 years old", "BP dropped 40 over 20 minutes"])
def test_an_amount_over_a_time_is_not_a_pressure(said):
    assert vr.pressure_slash(said, lambda t: "amiodarone" in t or "TXA" in t) == said


# ── b. "his breathing stopped" ──

STOPPED = ["his breathing stopped", "breathing has stopped", "his breathing has stopped", "breathing stopped", "her breathing just stopped", "the breathing's stopped",
           "his breathing suddenly stopped", "breathing has completely stopped", "his breathing quit", "respirations have stopped", "breathing is stopped", "80 kg, breathing stopped",
           "his breathing stopped a minute ago", "his breathing stopped during transport", "breathing has now stopped"]


@pytest.mark.parametrize("said", STOPPED)
def test_breathing_stopped_is_not_breathing(said):
    assert r0.not_breathing(said) and not r0.breathing_again(said), said


@pytest.mark.parametrize("said", [
    "trouble breathing stopped", "the difficulty breathing has stopped", "breathing stopped hurting", "he's breathing, bleeding has stopped", "he is breathing stopped seizing",
    "his breathing stopped but he's breathing again", "his breathing hasn't stopped", "breathing has not stopped", "bleeding stopped", "he's breathing stopped the bleeding",
    "breathing stopped, breathing again now", "wheezing stopped", "we stopped rescue breathing, he's breathing on his own", "rescue breathing stopped, he's awake"])
def test_these_are_not(said):
    assert not r0.not_breathing(said), said


@needs_pocket
@pytest.mark.parametrize("said", ["his breathing stopped", "breathing has stopped"])
@pytest.mark.parametrize("before", [(), ("80 kg",), ("he's seizing",), ("bleeding bad",), ("he's bleeding",), ("not breathing", "yes"), ("bleeding from the leg",), ("he had a seizure",),
                                    ("a girl, seizing", "midazolam dose IM"), ("bee sting, he has hives",), ("she gave birth",), ("she gave birth, not breathing",),
                                    ("anaphylaxis, 80 kg", "epi IV"), ("fell off a roof", "no pulse"), ("no pulse", "ROSC"), ("opioid overdose",), ("80 kg, broken leg", "got another guy here")], ids=str)
def test_the_same_as_he_stopped_breathing(before, said):
    a, b = chat(*before, said)[0][-1], chat(*before, "stopped breathing" if "birth" in str(before) and "his" not in said else "he stopped breathing")[0][-1]      # "his", after a birth, is the baby
    assert (a.get("card_ids"), a["spoken"]) == (b.get("card_ids"), b["spoken"])


@needs_pocket
def test_it_asks_for_a_pulse():
    assert last("his breathing stopped")["spoken"] == ASK and last("breathing has stopped", "no")["card_ids"] == [ARREST]


# ── c. "Mother or baby?" not understood twice, in an arrest ──

BORN = "she gave birth, no pulse"


def is_both(a):
    texts = [ln["text"] for ln in a["lines"]]
    assert a["card_ids"] == [ARREST, CHILD] and texts[0].startswith("Start CPR") and texts[-1] == NEWBORN, (a["spoken"][:100], texts)
    assert a["spoken"].startswith("Start CPR") and a["written"].index("Start CPR") < a["written"].index(NEWBORN)
    childs = {ln["text"] for ln in r0.card_lines(r0.load_card(CHILD))} - {ln["text"] for ln in r0.card_lines(r0.load_card(ARREST))}
    assert not childs & set(texts) and r0.WHO_ASK not in a["spoken"]             # a newborn is kept off the child's lines and doses
    assert {t["drug"] for t in a["taps"]} == {t["drug"] for t in last("she gave birth, she has no pulse")["taps"]}
    return True


@needs_pocket
@pytest.mark.parametrize("replies", [("purple", "purple"), ("not sure", "not sure"), ("the truck is here", "I don't know"), ("mother and baby", "mother and baby"), ("no pulse", "no pulse"),
                                     ("what next", "what next"), ("purple", "epi dose")], ids=str)
@pytest.mark.parametrize("said", [(BORN,), ("she gave birth, not breathing, no pulse",), ("she just gave birth", "no pulse")], ids=str)
def test_not_understood_twice_opens_both(said, replies):
    out, conv = chat(*said, *replies)
    assert all(a["spoken"].endswith(r0.WHO_ASK) for a in out[-3:-1]), [a["spoken"] for a in out]
    assert is_both(out[-1])


@needs_pocket
def test_what_next_goes_back_to_both():
    a = last(BORN, "purple", "purple", "what next")
    assert a["card_ids"] == [ARREST, CHILD] and NEWBORN in [ln["text"] for ln in a["lines"]] and r0.WHO_ASK not in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["he's in v-fib", "no pulse", "starting CPR"])
def test_the_arrest_said_again_keeps_both(said):
    a = last(BORN, "purple", "purple", said)
    assert a["card_ids"] == [ARREST, CHILD] and NEWBORN in a["written"], a["card_ids"]


@needs_pocket
def test_a_dose_asks_who_first():
    """The mother's dose is never read back for the baby: a newborn has no signed dose."""
    out, conv = chat(BORN, "purple", "purple", "epi dose")
    assert out[-1]["spoken"] == r0.WHO_ASK, out[-1]["spoken"]
    a = conv.turn("the mother")
    assert a["lane"] == "pocket" and a["spoken"].endswith("adult. Confirm?"), a["spoken"]
    out, conv = chat(BORN, "purple", "purple", "epi dose", "the baby")
    assert "Confirm" not in out[-1]["spoken"] and "milligram" not in out[-1]["spoken"] + conv.turn("confirm")["spoken"], out[-1]["spoken"]
    assert last(BORN, "purple", "purple", "epi dose", "purple")["spoken"] == r0.WHO_ASK


@needs_pocket
def test_the_button_is_the_mothers():
    _, conv = chat(BORN, "purple", "purple")
    assert conv.tap("epinephrine", "cardiac arrest")["spoken"].endswith("adult. Confirm?")


@needs_pocket
@pytest.mark.parametrize("said", ["the baby", "it's the baby", "the baby has no pulse"])
def test_said_later_it_is_settled(said):
    out, conv = chat(BORN, "purple", "purple", said)
    assert out[-1]["card_ids"] == [CHILD] and [ln["text"] for ln in out[-1]["lines"]] == [NEWBORN], out[-1]["spoken"]
    assert conv.newborn
    a = last(BORN, "purple", "purple", said.replace("baby", "mother"))
    assert a["card_ids"] == [ARREST] and NEWBORN not in a["written"]


@needs_pocket
def test_what_else_can_follow():
    assert last(BORN, "purple", "purple", "ROSC")["card_ids"] in (None, [])
    out, conv = chat(BORN, "purple", "purple", "new patient", "no pulse")
    assert out[-1]["card_ids"] == [ARREST] and NEWBORN not in out[-1]["written"]
    a = last(BORN, "purple", "purple", "she's bleeding out from the leg")
    assert LIMB in a["card_ids"]


@needs_pocket
def test_answered_the_second_time_is_as_before():
    assert last(BORN, "purple", "the baby")["card_ids"] == [CHILD] and last(BORN, "purple", "mom")["card_ids"] == [ARREST]


@needs_pocket
def test_not_an_arrest_asks_the_pulse():                                    # owner, 2027-01-01 (finding 178)
    assert last("she gave birth, not breathing", "purple", "purple")["spoken"] == r0.PULSE_ASK
    assert last("she gave birth, not breathing", "purple", "purple", "no pulse")["card_ids"] == [ARREST, CHILD]


# ── d. heavy bleeding, and the dark ──

@needs_pocket
@pytest.mark.parametrize("said", [
    "can't find the bleeding", "why isn't the bleeding stopping", "don't have the bleeding under control", "we can't find the bleeding", "I can't find the bleed", "cannot find the bleeding",
    "why isn't the bleeding stopping?", "why won't the bleeding stop?", "we don't have the bleeding under control", "do not have the bleeding under control", "still don't have the bleeding controlled",
    "can't find where the bleeding is", "can't find where he's bleeding from", "can't find where it's bleeding", "can't find the source of the bleeding", "why is the bleeding not stopping",
    "why hasn't the bleeding stopped", "we haven't got the bleeding under control", "can\u2019t find the bleeding"])
def test_these_are_heavy_bleeding(said):
    a = last(said)
    assert a["spoken"] == WHERE and a["card_ids"] == [LIMB, JUNC], a["spoken"]
    b = last("he's bleeding", said)
    assert b["spoken"] == WHERE, b["spoken"]


@needs_pocket
def test_with_a_place_its_card():
    assert last("don't have the bleeding under control, his leg")["card_ids"] == [LIMB]
    assert last("why isn't the bleeding from his groin stopping")["card_ids"] == [JUNC]


@pytest.mark.parametrize("said", [
    "can't find any bleeding", "we have the bleeding under control", "I don't see any bleeding", "the bleeding is under control", "bleeding stopped", "can't find the bandage",
    "why did the bleeding stop", "can't find a vein", "don't have the airway under control", "is the bleeding under control?", "nosebleed, why isn't it stopping",
    "can't find the bleeding control kit", "no bleeding found", "can't find the bleeding, I think it stopped", "can't find the bleeding, it's stopped now"])
def test_these_are_not_heavy(said):
    assert not v6_bleeding.heavy(said), said


@needs_pocket
@pytest.mark.parametrize("said", ["it's dark, can't see", "It's dark, I can't see", "can't see, it's dark", "it's dark", "dark out here, can't see", "can't see, too dark", "it is dark and I can't see"])
def test_the_dark_is_not_sure(said):
    a, b = last("bleeding bad", said), last("bleeding bad", "not sure")
    assert (a["card_ids"], a["spoken"]) == (b["card_ids"], b["spoken"]), a["spoken"]
    assert last("he's bleeding", said)["spoken"] == WHERE


@needs_pocket
@pytest.mark.parametrize("said", ["it's dark red", "it's dark blood", "he can't see", "she says she can't see"])
def test_these_are_not_the_dark(said):
    assert last("bleeding bad", said)["spoken"] == last("bleeding bad", said.replace("dark ", "bright "))["spoken"]
    import v6_questions
    assert not v6_questions._DARK.search(said)


# ── e. "not another shot" ──

EPI = ("anaphylaxis, 50 year old, 80 kg", "epi IV")


@needs_pocket
@pytest.mark.parametrize("said", ["not another shot", "Not another shot.", "no more shots", "I don't want another shot", "not another IM", "don't give him another shot", "no more IM", "never another shot",
                                  "not one more shot", "not a second shot", "without another shot", "not another epi pen", "not another drip"])
def test_not_another_shot_asks_again(said):
    out, conv = chat(*EPI, said)
    assert out[-1]["spoken"] == vr.ASK_EPI, out[-1]["spoken"]
    assert "milligram" not in conv.turn("confirm")["spoken"]


@pytest.mark.parametrize("said,want", [("not another shot, the drip", "infusion"), ("another shot", "IM"), ("give him another shot", "IM"), ("not IM", "infusion"), ("not the shot", "infusion"),
                                       ("not the drip", "IM"), ("the shot", "IM"), ("no the shot", v6_reply.BOTH), ("one more shot", "IM"), ("not another drip, IM", "IM")])
def test_the_others_are_as_they_were(said, want):
    assert v6_reply.epi(said) == want

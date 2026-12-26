"""Owner, 2026-12-25 (answers on PR #443), the last change before the freeze. "V fib" with a space is an arrest (150). "What next" on the limb
bleeding card speaks every line not done (151). After a confirmed epinephrine dose for anaphylaxis or cardiac arrest, "what next" reads that
problem's card (153). "Chest tube in" is the chest tube placed."""
from __future__ import annotations

import pytest

import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, needs_pocket
from test_v6_pulse_questions import chat

CHILD, TRAUMA, SHOCK = "child_cardiac_arrest", "traumatic_arrest", "hemorrhagic_shock"
BACK = "Pulse back. Post-cardiac arrest care: treat by protocol."
LIMB = [ln["text"] for ln in r0.card_lines(r0.load_card("limb_bleeding"))]
ANA = [ln["text"] for ln in r0.card_lines(r0.load_card("anaphylaxis"))]
EPI, EPI2, DRIP = (next(x for x in ANA if x.startswith(s)) for s in ("Anaphylaxis with shock", "No better after the first", "Adult, worse"))
TUBE = "Follow with tube thoracostomy"


def last(*turns):
    return chat(*turns)[0][-1]


# ── finding 150 ──

@needs_pocket
@pytest.mark.parametrize("said", ["v fib", "V Fib.", "he's in v fib", "he went into v fib", "v fib on the monitor", "now in v fib", "v. fib", "went from v tach to v fib", "he's in v fib, what next",
                                  "pulseless v tach", "pulseless v-tach", "pulseless vtach", "pulse less v tach", "pulseless ventricular tachycardia", "v tach, no pulse", "v tach with no pulse", "v tach without a pulse",
                                  "vtach without a pulse", "he's in v tach, can't feel a pulse", "vt no pulse", "v tach, pulse is gone"])
def test_a_shockable_arrest(said):
    assert r0.arrest_now(said), said
    assert last("80 kg", said)["card_ids"] == [ARREST], said
    assert last("6 year old", said)["card_ids"] == [CHILD], said
    assert last("80 kg, gunshot to the chest, " + said)["card_ids"] == [TRAUMA], said


@needs_pocket
@pytest.mark.parametrize("said", ["v tach", "he's in v tach", "v tach with a pulse", "v tach, he has a pulse", "a fib", "history of v fib", "not in v fib", "no v fib", "no longer in v fib", "v fib resolved", "shocked him out of v fib yesterday",
                                  "v tach, no radial pulse", "a-fib with RVR"])
def test_not_an_arrest(said):
    if "shocked" not in said:           # "shock" with it was an arrest before
        assert not r0.arrest_now(said), said
        assert last("80 kg", said).get("card_ids") != [ARREST], said


@needs_pocket
def test_v_tach_and_no_pulse_over_two_turns():
    for turns in (("he's in v tach", "can't feel a pulse"), ("can't feel a pulse", "he's in v tach"), ("he's in v tach", "no pulse")):
        assert last("80 kg", *turns)["card_ids"] == [ARREST], turns
    assert last("80 kg", "he's in v tach", "he has a pulse").get("card_ids") != [ARREST]
    assert last("80 kg", "he's in v tach", "no radial pulse").get("card_ids") != [ARREST]
    assert last("80 kg, he's in v tach", "new patient, can't feel a pulse")["card_ids"] == [ARREST]      # by itself, since 2026-12-26 (finding 154)


@needs_pocket
def test_v_fib_goes_on_as_an_arrest():
    out, conv = chat("80 kg, he's in v fib", "epi dose", "confirm", "what next", "ROSC", "v fib again")
    assert "Cardiac Arrest" in out[1]["spoken"] and out[3]["card_ids"] == [ARREST] and out[4]["spoken"] == BACK and out[5]["card_ids"] == [ARREST]
    assert last("bleeding out from the leg", "he's in v fib")["spoken"] == vr.ASK_TRAUMA


@needs_pocket
def test_a_drug_for_v_fib_is_still_its_dose():
    for turns in (("amiodarone for v fib",), ("amiodarone dose", "v fib"), ("magnesium dose for v fib",)):
        a = last("80 kg", *turns)
        assert a["lane"] == "pocket" and "Confirm?" in a["spoken"], (turns, a["spoken"])
    assert last("80 kg", "epi dose", "v fib")["card_ids"] == [ARREST]


# ── finding 151 ──

@needs_pocket
def test_what_next_on_the_limb_card_speaks_every_line():
    for turns in (("what next",), ("a little better, what next",), ("what next", "what else")):
        a = last("bleeding out from the leg", *turns)
        assert all(x in a["spoken"] for x in LIMB), turns


@needs_pocket
@pytest.mark.parametrize("did,start", [("tourniquet is on", "Limb bleeding: put a limb tourniquet on"), ("packed it", "A wound a tourniquet cannot reach"), ("gave TXA", "Tranexamic acid")])
def test_but_not_what_is_done(did, start):
    for turns in ((did, "what next"), (f"{did}, what next",)):
        a = last("bleeding out from the leg", *turns)
        assert start not in a["spoken"] and all(x in a["spoken"] for x in LIMB if not x.startswith(start)), turns


@needs_pocket
@pytest.mark.parametrize("said", ["still bleeding, what next", "still bleeding", "he's still bleeding", "tourniquet is on, still bleeding", "it's still bleeding through the dressing", "tourniquet is on, still bleeding, what next"])
def test_still_bleeding_starts_at_its_line(said):
    a = last("bleeding out from the leg", said)
    assert a["card_ids"] == ["limb_bleeding"] and a["spoken"].startswith("Still bleeding: tighten the tourniquet"), a["spoken"][:90]
    assert all(x in a["spoken"] for x in LIMB[1:]) and LIMB[0] not in a["spoken"] and LIMB[0] in a["written"]


@needs_pocket
def test_still_bleeding_elsewhere():
    assert "Still bleeding: tighten" in last("bleeding out", "still bleeding, what next")["spoken"]
    assert last("bleeding from the groin", "still bleeding, what next")["card_ids"] == ["junctional_hemorrhage"]
    assert last("bleeding out from the leg", "still bleeding, TXA dose")["lane"] == "pocket"
    a = last("bleeding out from the leg", "bleeding stopped", "what next")
    assert a["spoken"].startswith("Write down the time") and "Still bleeding" not in a["spoken"]


# ── finding 153 ──

@needs_pocket
def test_after_the_anaphylaxis_dose():
    for turns in (("80 kg", "epi dose", "anaphylaxis", "confirm"), ("80 kg, anaphylaxis", "epi dose", "confirm")):
        a = last(*turns, "what next")
        assert a["card_ids"] == ["anaphylaxis"] and EPI not in a["spoken"] and EPI2 in a["spoken"] and DRIP in a["spoken"], turns
        assert [ln["text"] for ln in a["lines"] if ln.get("done")] == [EPI]
    a = last("6 year old, 20 kg", "epi dose", "anaphylaxis", "confirm", "what next")
    assert a["card_ids"] == ["anaphylaxis"] and EPI not in a["spoken"]


@needs_pocket
def test_after_the_infusion_only_that_line_is_given():
    a = last("80 kg", "epi drip", "anaphylaxis", "confirm", "what next")
    assert a["card_ids"] == ["anaphylaxis"] and DRIP not in a["spoken"] and EPI in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("who,card", [("80 kg", ARREST), ("6 year old, 20 kg", CHILD), ("15 year old, 50 kg", ARREST)])
def test_after_the_arrest_dose(who, card):
    out, conv = chat(who, "epi dose", "cardiac arrest", "confirm", "what next", "got him back", "what next")
    assert out[3]["pocket"]["kind"] == "dose" and out[4]["card_ids"] == [card] and "epinephrine" in out[4]["spoken"]       # given once, it is still read (owner, 2026-12-21)
    assert out[5]["spoken"] == out[6]["spoken"] == BACK


@needs_pocket
def test_only_a_confirmed_dose_of_epinephrine_for_these():
    for turns in (("epi dose", "anaphylaxis"), ("epi dose", "anaphylaxis", "cancel"), ("epi dose", "anaphylaxis", "no"), ("fentanyl for pain IV", "confirm"), ("amiodarone for v fib", "confirm")):
        assert not last("80 kg", *turns, "what next").get("card_ids"), turns
    assert not last("80 kg", "epi dose", "anaphylaxis", "confirm", "new patient", "what next").get("card_ids")


@needs_pocket
def test_respiratory_distress_is_not_anaphylaxis():
    """The same entry is signed for both: the words decide which card."""
    assert not last("80 kg", "epi dose", "respiratory distress", "IM", "confirm", "what next").get("card_ids")
    a = last("80 kg", "epi neb dose", "anaphylaxis", "confirm", "what next")
    assert a["card_ids"] == ["anaphylaxis"] and EPI in a["spoken"]           # nebulized is not the IM dose


@needs_pocket
def test_the_trauma_question_and_card_stay():
    out, conv = chat("80 kg, gunshot to the chest", "epi dose", "cardiac arrest", "confirm", "what next", "yes")
    assert out[4]["spoken"] == vr.ASK_TRAUMA and out[5]["card_ids"] == [TRAUMA]
    assert last("80 kg, gunshot to the chest, no pulse", "epi dose", "cardiac arrest", "confirm", "what next")["card_ids"] == [TRAUMA]


@needs_pocket
def test_by_the_button_too():
    out, conv = chat("80 kg, anaphylaxis")
    conv.tap("epinephrine", "anaphylaxis", "IM")
    assert conv.turn("confirm")["pocket"]["kind"] == "dose"
    assert EPI not in conv.turn("what next")["spoken"]


# ── the chest tube ──

@needs_pocket
@pytest.mark.parametrize("said", ["chest tube in", "chest tube is in", "chest tube's in", "got a chest tube in", "chest tube in on the left", "chest tube is in now", "chest tubes in both sides"])
def test_chest_tube_in_is_placed(said):
    assert "chest tube" in vr.stated_done(said), said
    assert TUBE not in last("tension pneumo", f"{said}, he's better now", "what next")["spoken"]
    assert TUBE not in last("tension pneumo", f"{said}, what next")["spoken"]
    assert TUBE not in last("tension pneumo", said, "what next")["spoken"]


@pytest.mark.parametrize("said", ["need a chest tube in", "no chest tube in", "chest tube in?", "chest tube isn't in", "getting a chest tube in", "chest tube going in", "should I put a chest tube in", "how do I get a chest tube in",
                                  "chest tube in 10 minutes", "chest tube in the bag", "trying to get a chest tube in", "is the chest tube in", "once the chest tube is in"])
def test_not_placed(said):
    assert "chest tube" not in vr.stated_done(said), said

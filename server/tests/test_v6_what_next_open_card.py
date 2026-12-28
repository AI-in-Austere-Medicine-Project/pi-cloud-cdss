"""Owner, 2026-12-25 (answers on PR #441). While a card is open and its problem is not over, a turn that asks "what next" goes back to
that card, whatever else is said, unless it names a new problem or a drug dose (finding 148). Once the problem is over, "what next" also
reads the signed lines that still matter (finding 146). "Got him back" is a pulse back. "Anaphylaxis" answers "Which indication"."""
from __future__ import annotations

import pytest

import v6_over
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, API, needs_pocket
from test_v6_pulse_questions import chat

CHILD, TRAUMA, SHOCK, NB = "child_cardiac_arrest", "traumatic_arrest", "hemorrhagic_shock", "not_breathing_with_pulse"
TENSION = "tension_pneumothorax_needle_decompression"
BACK = "Pulse back. Post-cardiac arrest care: treat by protocol."
TIME = "Write down the time the tourniquet went on."
CONVERT = next(ln["text"] for ln in r0.card_lines(r0.load_card("limb_bleeding")) if ln["text"].startswith("Convert a tourniquet"))
TUBE = next(ln["text"] for ln in r0.card_lines(r0.load_card("tension_pneumothorax")) if ln["text"].startswith("Follow with tube"))
GSW = "80 kg, gunshot to the chest, no pulse"
OPEN = [("80 kg, no pulse", [ARREST]), ("6 year old, no pulse", [CHILD]), (GSW, [TRAUMA]), ("not breathing, has a pulse", [NB]), ("anaphylaxis", ["anaphylaxis"]),
        ("bleeding out from the leg", ["limb_bleeding"]), ("bleeding from the groin", ["junctional_hemorrhage"]), ("hemorrhagic shock", [SHOCK]),
        ("tension pneumo", [TENSION]), ("he's seizing", ["active_seizure"]), ("he's choking", ["choking"])]


def last(*turns):
    return chat(*turns)[0][-1]


# ── finding 148: the open card ──

@needs_pocket
@pytest.mark.parametrize("start,card", OPEN)
@pytest.mark.parametrize("said", ["a little better, what next", "still nothing, what next", "the bird is ten minutes out, what next", "what next, he looks the same", "no luck so far. now what",
                                  "he's pale and sweaty, what next", "my hands are full what next", "what next no change at all here", "second medic just got here, what's next", "what next for him"])
def test_what_next_goes_back_to_the_open_card(start, card, said):
    a = last(start, said)
    assert a.get("card_ids") == card, (start, said, a["spoken"][:90])


@needs_pocket
@pytest.mark.parametrize("start,card", [("80 kg, no pulse", ARREST), ("6 year old, no pulse", CHILD), (GSW, TRAUMA)])
@pytest.mark.parametrize("said", ["no ROSC yet, what next", "still in v fib, what next", "pulse check, nothing, what next", "pulse check, nothing. What next?", "gave epi, no ROSC, what next", "gave 1 mg of epi, no ROSC, what next",
                                  "ETCO2 is 8, what next", "potassium is 7, what next"])
def test_the_arrest_goes_on(start, card, said):
    out, conv = chat(start, said, "what next")
    assert out[1]["card_ids"] == out[2]["card_ids"] == [card], (said, out[1]["spoken"][:90])


@needs_pocket
@pytest.mark.parametrize("start,card", [("bleeding out from the leg", ["limb_bleeding"]), ("bleeding from the groin", ["junctional_hemorrhage"]), ("bleeding out", ["limb_bleeding", "junctional_hemorrhage"]),
                                        ("hemorrhagic shock", [SHOCK]), (GSW, [TRAUMA])])
@pytest.mark.parametrize("said", ["still bleeding, what next", "tourniquet is on, still bleeding, what next", "blood is running, what next"])
def test_still_bleeding(start, card, said):
    if start == "bleeding out" and "tourniquet" in said:
        card = ["limb_bleeding"]                # "Where is the bleeding?" is open, and a tourniquet is arm or leg (owner, 2026-12-27)
    assert last(start, said)["card_ids"] == card


@needs_pocket
def test_the_v_fib_lines_are_the_ones_read():
    a = last("80 kg, no pulse", "still in v fib, what next")
    assert "Still shockable" in a["spoken"] and "Not shockable" not in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("start,said", [
    ("80 kg, no pulse", "he has a headache, what next"), ("80 kg, no pulse", "he has burns on his arms, what next"), ("80 kg, no pulse", "broken femur, what next"),
    ("bleeding out from the leg", "he's having chest pain, what next"), ("bleeding out from the leg", "he's in v fib, what next"), ("bleeding out from the leg", "blood sugar is low, he's hypoglycemic, what next"),
    ("bleeding out from the leg", "now he can't breathe, what next"), ("bleeding out from the leg", "he's in shock, what next"), ("anaphylaxis", "he broke his arm too, what next"), ("anaphylaxis", "he's having a stroke, what next"),
    ("he's seizing", "he has a head injury, what next"), ("he's seizing", "broken arm too, gave fentanyl, what next"), ("tension pneumo", "snake bite on his hand, what next"), ("hemorrhagic shock", "he's hypothermic, what next"),
    ("not breathing, has a pulse", "I think it's an overdose, what next"), ("he's choking", "now he's vomiting, what next"),
    ("bleeding out from the leg", "found another wound in his groin, what next")])
def test_a_new_problem_is_not_the_open_card(start, said):
    first = chat(start)[0][0]["card_ids"]
    assert last(start, said).get("card_ids") != first, said


@needs_pocket
@pytest.mark.parametrize("start,said", [("80 kg, no pulse", "no headache, what next"), ("80 kg, no pulse", "he has a history of asthma, what next"), ("bleeding out from the leg", "he's allergic to penicillin, what next"), ("anaphylaxis", "still wheezing and vomiting, what next"), ("anaphylaxis", "he can't breathe, what next"), ("tension pneumo", "still short of breath, what next"),
                                        ("hemorrhagic shock", "he's still in shock, what next"), ("bleeding out from the leg", "gave fentanyl for the pain, he's a little better, what next")])
def test_its_own_signs_are_not_a_new_problem(start, said):
    assert last(start, said)["card_ids"] == chat(start)[0][0]["card_ids"], said


@needs_pocket
def test_another_life_threat_gets_its_own_card():
    assert last("bleeding out from the leg", "he's seizing now, what next")["card_ids"] == ["active_seizure"]
    assert last("80 kg, no pulse", "got ROSC, now he's seizing, what next")["card_ids"] == ["active_seizure"]


@needs_pocket
@pytest.mark.parametrize("start,said", [("80 kg, no pulse", "no ROSC yet, epi dose, what next"), ("80 kg, no pulse", "still in v fib, amiodarone dose, what next"), ("80 kg, no pulse", "no ROSC yet, give ketamine 100 mg, what next"),
                                        ("80 kg, anaphylaxis", "a little better, benadryl dose, what next")])
def test_a_drug_dose_goes_to_pocket(start, said):
    assert last(start, said)["lane"] in ("pocket", "hold"), said


@needs_pocket
def test_an_open_dose_question():
    out, conv = chat("80 kg, no pulse", "ketamine dose", "no ROSC yet, what next")
    assert "Which indication" in out[1]["spoken"] and out[2]["card_ids"] == [ARREST]
    assert "Epinephrine" not in (conv.turn("confirm").get("spoken") or "")      # no read-back is left waiting
    a = last("bleeding out from the leg", "TXA dose", "80 kg, what next")       # it answers "Weight?"
    assert a["lane"] == "pocket"


@needs_pocket
def test_nothing_by_mouth_still_holds():
    for said in ("can I give him aspirin, what next", "can he drink water, what next"):
        out, conv = chat("bleeding out from the leg", "he's unconscious", said)
        assert conv.record.oral.on and not out[-1].get("card_ids") and out[-1]["caution"], (said, out[-1]["spoken"][:80])


@needs_pocket
def test_not_without_an_open_card_nor_once_it_is_over():
    assert not last("no ROSC yet, what next").get("card_ids")
    assert not last("80 kg, no pulse", "new patient", "still nothing, what next").get("card_ids")
    for start, over in (("80 kg, no pulse", "ROSC"), ("he's seizing", "seizure stopped"), ("he's choking", "it came out")):
        assert not last(start, over, "he's resting, what next").get("card_ids"), start
    a = last("anaphylaxis", "he's better now", "he's resting, what next")
    assert "epinephrine IM" not in a["spoken"]


@needs_pocket
def test_it_still_asks_about_the_pulse_and_another_person():
    assert "Does the patient have a pulse" in last("80 kg, no pulse", "he's awake, what next")["spoken"]
    assert "Does the patient have a pulse" in last("bleeding out from the leg", "he stopped breathing, what next")["spoken"]
    assert last("80 kg, no pulse", "got another guy here with a broken leg, what next")["spoken"].startswith("New patient?")


@needs_pocket
def test_what_the_turn_says_of_the_patient_is_kept():
    """The adult card is never read again for a patient now said to be a child."""
    for turns in (("he's 6 years old, what next",), ("he's 6 years old", "what next"), ("he's 6 years old, no ROSC yet, what next", "what next")):
        assert last("no pulse", *turns)["card_ids"] == [CHILD], turns
    assert last("6 year old, no pulse", "sorry, he's 30 years old, what next")["card_ids"] == [ARREST]
    assert last("no pulse", "he's 20 kg, what next")["spoken"] == vr.ASK_AGE
    assert last("no pulse", "he's 20 kg, what next", "child")["card_ids"] == [CHILD]
    out, conv = chat("anaphylaxis", "he's 80 kg, what next", "epi dose")
    assert out[1]["card_ids"] == ["anaphylaxis"] and "eighty kilos" in out[2]["spoken"]


@needs_pocket
def test_the_form_does_not_change_it():
    """With the form on, the model may call "v fib" the problem: the words decide."""
    import v6_form
    conv = chat()[1]
    forms = iter([v6_form.Form(problem="no pulse"), v6_form.Form(problem="v fib", asking="what next"), v6_form.Form(problem="headache", asking="what next")])
    conv._read = lambda text: next(forms)
    conv.turn("80 kg, no pulse")
    assert conv.turn("still in v fib, what next")["card_ids"] == [ARREST]
    assert not conv.turn("he has a headache, what next").get("card_ids")


# ── finding 146: the lines that still matter ──

@needs_pocket
@pytest.mark.parametrize("start,over,lines", [("bleeding out from the leg", "bleeding stopped", (TIME, CONVERT)), ("bleeding out", "the bleeding is controlled", (TIME, CONVERT)),
                                              ("tension pneumo", "he's better now", (TUBE,)), ("tension pneumo", "needled him, breath sounds are back", (TUBE,))])
def test_the_lines_that_still_matter_are_read(start, over, lines):
    for turns in ((over, "what next"), (f"{over}, what next",), (over, "what next", "what now")):
        a = last(start, *turns)
        assert all(x in a["spoken"] for x in lines), (turns, a["spoken"])
        assert "put a limb tourniquet on" not in a["spoken"] and "Needle decompression now" not in a["spoken"] and "Tranexamic" not in a["spoken"]


@needs_pocket
def test_only_those_lines():
    assert TIME not in last("bleeding from the groin", "bleeding stopped", "what next")["spoken"]
    assert TUBE not in last("tension pneumo", "needled him, chest tube placed, he's better now", "what next")["spoken"]      # done


@needs_pocket
def test_they_are_read_with_the_card_still_open():
    out, conv = chat("bleeding out from the leg, hemorrhagic shock", "bleeding stopped", "what next")
    a = out[-1]
    assert a["card_ids"] == [SHOCK] and TIME in a["spoken"] and CONVERT in a["spoken"] and "put a limb tourniquet on" not in a["spoken"]
    shown = [ln for ln in a["lines"] if ln["text"] == CONVERT]
    assert shown and shown[0]["sources"] and CONVERT in a["written"]            # with its sources, as signed
    assert TIME not in last("bleeding out from the leg, hemorrhagic shock", "bleeding stopped", "new patient, hemorrhagic shock", "what next")["spoken"]
    a = last("bleeding out from the leg, hemorrhagic shock", "bleeding stopped", "leg is bleeding out again", "what next")
    assert a["spoken"].count(TIME) <= 1


# ── "got him back" ──

@needs_pocket
@pytest.mark.parametrize("said", ["got him back", "Got him back.", "we got him back", "got her back, what next", "got the patient back", "got 'em back", "got the kid back", "we have him back", "shocked once and got him back",
                                  "one shock and we got him back", "got him back on the second shock", "got him back in two minutes"])
def test_got_him_back_is_a_pulse_back(said):
    for who in ("80 kg, no pulse", "6 year old, no pulse", "80 kg, V-fib"):
        assert last(who, said)["spoken"] == BACK, (who, said)
    assert last(GSW, said)["card_ids"] == [SHOCK]


def test_not_back():
    for t in ("got him back in v-fib", "got him back on the monitor", "got him back to the truck", "trying to get him back", "once we get him back", "got him back on the stretcher", "have we got him back", "got him back into the vehicle",
              "didn't get him back", "once we have him back what next", "got him back, then lost him again", "got his airway back"):
        assert not v6_over.pulse_back(t), t


# ── "Which indication", "anaphylaxis" ──

@needs_pocket
@pytest.mark.parametrize("said", ["anaphylaxis", "Anaphylaxis.", "for anaphylaxis", "it's anaphylaxis", "it's for anaphylaxis", "anaphylactic shock"])
def test_anaphylaxis_answers_which_indication(said):
    for turns in (("80 kg", "epi dose"), ("epi dose", "80 kg"), ("80 kg, epi dose",)):
        out, conv = chat(*turns, said)
        assert "Which indication" in out[-2]["spoken"]
        assert out[-1]["lane"] == "pocket" and "Epinephrine" in out[-1]["spoken"] and "Anaphylaxis" in out[-1]["spoken"] and "Confirm?" in out[-1]["spoken"], out[-1]["spoken"]
        assert conv.turn("confirm")["spoken"].startswith("Epinephrine")


@needs_pocket
def test_a_childs_anaphylaxis_dose_is_the_childs():
    out, conv = chat("6 year old, 20 kg", "epi dose", "anaphylaxis")
    assert out[-1]["lane"] == "pocket" and "six years" in out[-1]["spoken"] and "Confirm?" in out[-1]["spoken"]


@needs_pocket
def test_it_is_the_card_otherwise():
    assert last("80 kg", "ketamine dose", "anaphylaxis")["card_ids"] == ["anaphylaxis"]         # not one of its uses
    assert last("epi dose", "anaphylaxis")["card_ids"] == ["anaphylaxis"]                       # "Weight?" is open
    assert last("80 kg", "epi dose", "he's in anaphylaxis, throat is closing")["card_ids"] == ["anaphylaxis"]
    assert last("80 kg", "anaphylaxis")["card_ids"] == ["anaphylaxis"]

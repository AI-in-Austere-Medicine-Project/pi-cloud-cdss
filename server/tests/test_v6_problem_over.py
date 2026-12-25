"""The problem is over: "what next" never reads that card's treatment steps again, in one turn or two, and it opens again if the
problem comes back. "No trauma" is not trauma (finding 143), bleeding then no pulse asks (142), and "cardiac arrest" answers "Which
indication" (144). Owner, 2026-12-25."""
from __future__ import annotations

import pytest

import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat

CHILD, TRAUMA, SHOCK, NB = "child_cardiac_arrest", "traumatic_arrest", "hemorrhagic_shock", "not_breathing_with_pulse"
BACK = "Pulse back. Post-cardiac arrest care: treat by protocol."
BREATHES = "Breathing again. Keep checking the pulse and breathing."
GSW = "80 kg, gunshot to the chest, no pulse"
STILL_MATTERS = {"limb_bleeding": ("Write down the time the tourniquet", "Convert a tourniquet"), "tension_pneumothorax": ("Follow with tube thoracostomy",)}
EVAC = {"anaphylaxis": ["Evacuate urgently."], SHOCK: ["Evacuate urgently to surgical care."]}


def last(*turns):
    return chat(*turns)[0][-1]


def watch(*threats):
    """What is read once these cards' problems are over."""
    out = []
    for t in threats:
        lines = [ln for ln in r0.card_lines(r0.load_card(t))]
        out += [ln["text"] for ln in lines if ln["text"].startswith(STILL_MATTERS.get(t, ("\0",)))]      # (owner, 2026-12-25; finding 146)
        out += [ln["text"] for ln in lines if ln["section"] == "watch"] + EVAC.get(t, [])
    return " ".join(out)


# ── medical arrest ──

@needs_pocket
@pytest.mark.parametrize("who", ["80 kg, no pulse", "6 year old, no pulse", "newborn, no pulse"])
@pytest.mark.parametrize("said", ["ROSC", "we got ROSC", "pulse is back", "pulse back", "we got a pulse back", "got pulses back", "he has a pulse", "he's got a pulse now",
                                  "I can feel a strong carotid pulse", "he regained a pulse", "heart is beating again", "pulses restored", "return of spontaneous circulation", "got him back"])
def test_medical_arrest_pulse_back(who, said):
    for turns in ((said,), (said, "what next"), (f"{said}, what next",), (f"{said} what next?",), (said, "what next", "what now")):
        a = last(who, *turns)
        assert a["spoken"] == a["written"] == BACK and not a.get("card_ids") and not a.get("taps"), (turns, a["spoken"])


@needs_pocket
def test_the_arrest_over_in_the_turn_that_names_it():
    assert last("80 kg, he was pulseless, did CPR, got a pulse back, what next")["spoken"] == BACK
    assert last("cardiac arrest, ROSC, what next")["spoken"] == BACK
    assert last("gunshot to the chest, lost pulses, got them back, pulse is back")["card_ids"] == [SHOCK]


@needs_pocket
@pytest.mark.parametrize("said", ["no ROSC", "no ROSC yet", "still no pulse back", "how do I get a pulse back", "if we get ROSC what do I do", "what do I do once he has a pulse",
                                  "we haven't got ROSC", "trying to get a pulse back", "ROSC?", "does he have a pulse", "I feel a pulse with compressions", "good femoral pulse with CPR",
                                  "not sure he has a pulse", "what next after ROSC", "monitor shows a pulse of 80", "pulse of 40 on the monitor", "had a pulse, lost it"])
def test_the_pulse_is_not_back(said):
    import v6_over
    assert not v6_over.pulse_back(said), said
    out, conv = chat("80 kg, no pulse", said, "what next")
    assert BACK not in out[1]["spoken"] and out[2]["card_ids"] == [ARREST], said


@needs_pocket
@pytest.mark.parametrize("again", ["no pulse", "lost pulses again", "lost the pulse", "he's in v-fib again", "arrested again", "he re-arrested", "we lost him again", "pulse is gone", "can't feel a pulse"])
def test_the_arrest_comes_back(again):
    for who, card in (("80 kg, no pulse", ARREST), ("6 year old, no pulse", CHILD), (GSW, TRAUMA)):
        out, conv = chat(who, "ROSC", again, "what next")
        assert out[2]["card_ids"] == [card] and out[3]["card_ids"] == [card], (who, again, out[2]["spoken"][:80])


@needs_pocket
def test_rosc_then_lost_in_one_turn_is_the_arrest():
    for said in ("got ROSC but lost pulses again", "pulse came back then we lost it, no pulse"):
        assert last("80 kg, no pulse", said)["card_ids"] == [ARREST], said


@needs_pocket
def test_the_arrest_dose_is_not_offered_once_the_pulse_is_back():
    a = last("80 kg, no pulse", "ROSC", "epi dose")
    assert "Which indication" in a["spoken"]
    a = last("80 kg, no pulse", "epi dose", "ROSC", "confirm")
    assert "Epinephrine" not in a["spoken"]         # no read-back is left waiting


@needs_pocket
@pytest.mark.parametrize("said", ["he's breathing now", "he's breathing now, what next", "he's awake", "he's talking now", "he's better now"])
def test_an_arrest_that_sounds_over_with_no_pulse_said_asks(said):
    out, conv = chat("80 kg, no pulse", said, "yes", "what next")
    assert [a["spoken"] for a in out[1:]] == [ASK, BACK, BACK]
    assert last("80 kg, no pulse", said, "no")["card_ids"] == [ARREST]
    assert last(GSW, said, "yes")["card_ids"] == [SHOCK]


@needs_pocket
def test_another_problem_in_the_turn_gets_its_card():
    assert last("80 kg, no pulse", "ROSC but he's seizing")["card_ids"] == ["active_seizure"]
    assert last("80 kg, no pulse", "ROSC but he's seizing", "what next")["card_ids"] == ["active_seizure"]
    assert last(GSW, "ROSC, he's bleeding out from the leg")["card_ids"] == ["limb_bleeding", SHOCK]


@needs_pocket
def test_another_person_with_a_pulse_does_not_end_the_arrest():
    assert last("no pulse", "got another guy here, he has a pulse", "what next").get("spoken") != BACK


# ── traumatic arrest ──

@needs_pocket
@pytest.mark.parametrize("said", ["ROSC", "pulse is back", "ROSC, what next", "we got a pulse back", "he has a pulse"])
def test_traumatic_arrest_pulse_back_is_the_shock_card_at_once(said):
    for who in (GSW, "6 year old, gunshot to the chest, no pulse"):
        out, conv = chat(who, said, "what next")
        whole = " ".join(ln["text"] for ln in r0.card_lines(r0.load_card(SHOCK)))
        assert out[1]["card_ids"] == [SHOCK] and out[1]["spoken"] == whole, out[1]["spoken"][:90]
        assert out[2]["card_ids"] == [SHOCK]


@needs_pocket
def test_the_shock_card_is_whole_the_first_time_but_for_what_was_given():
    a = last(GSW, "gave TXA", "ROSC, what next")
    assert "Control the bleeding now" in a["spoken"] and "Resuscitate with whole blood" in a["spoken"] and "Tranexamic acid: tap" not in a["spoken"]


# ── pulse back, not breathing ──

@needs_pocket
@pytest.mark.parametrize("who", ["80 kg, no pulse", "6 year old, no pulse", GSW])
@pytest.mark.parametrize("said", [("ROSC, not breathing",), ("pulse is back but he's not breathing",), ("ROSC", "he's not breathing"), ("has a pulse, not breathing, what next",)])
def test_pulse_back_not_breathing(who, said):
    assert last(who, *said)["card_ids"] == [NB]
    assert last(who, *said, "what next")["card_ids"] == [NB]


@needs_pocket
def test_then_breathing_after_a_traumatic_arrest_goes_on_to_the_shock_card():
    out, conv = chat(GSW, "ROSC, not breathing", "he's breathing now", "what next")
    assert out[2]["spoken"] == BREATHES and out[3]["card_ids"] == [SHOCK]


# ── breathing again ──

@needs_pocket
@pytest.mark.parametrize("said", ["he's breathing now", "he is breathing again", "breathing on his own", "he started breathing", "breathing again", "spontaneous respirations are back", "he's awake now", "he's better now"])
def test_breathing_again(said):
    for start in (("not breathing", "yes"), ("not breathing, has a pulse",), ("6 year old, not breathing, has a pulse",)):
        for turns in ((said,), (said, "what next"), (f"{said}, what next",)):
            assert last(*start, *turns)["spoken"] == BREATHES, (start, turns)


@needs_pocket
@pytest.mark.parametrize("said", ["he hasn't started breathing", "is he breathing now?", "still not breathing", "we're breathing for him", "if he's breathing now what do I do", "he's breathing 4 times a minute",
                                  "he's breathing with the bag", "barely breathing"])
def test_not_breathing_again_yet(said):
    a = last("not breathing, has a pulse", said, "what next")
    assert BREATHES not in a["spoken"] and a["card_ids"] == [NB], a["spoken"][:80]


@needs_pocket
def test_he_stops_again():
    out, conv = chat("not breathing, has a pulse", "he's breathing now", "he stopped breathing again", "yes")
    assert out[2]["spoken"] == ASK and out[3]["card_ids"] == [NB]


# ── anaphylaxis ──

@needs_pocket
@pytest.mark.parametrize("said", ["he's better now", "she's much better", "gave epi, he's better", "symptoms resolved", "the reaction is over", "the swelling went down", "he's stable now", "he's fine now"])
def test_anaphylaxis_over_reads_watch_and_evacuate(said):
    for turns in ((said,), (said, "what next"), (f"{said}, what next",)):
        a = last("anaphylaxis", *turns)
        assert a["spoken"] == watch("anaphylaxis"), (turns, a["spoken"])
    assert watch("anaphylaxis").endswith("Evacuate urgently.") and "epinephrine IM" not in watch("anaphylaxis")


@needs_pocket
@pytest.mark.parametrize("said", ["he's not better", "no better", "he's a little better", "he's better but still wheezing", "is he better", "if he gets better what do I do", "getting better"])
def test_anaphylaxis_is_not_over(said):
    a = last("anaphylaxis", said, "what next")
    assert "epinephrine IM" in a["spoken"], a["spoken"][:80]


@needs_pocket
def test_one_sign_gone_and_another_not_is_not_over():
    a = last("bee sting, throat swelling and wheezing", "the swelling went down", "what next")
    assert "epinephrine IM" in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("again", ["throat swelling again", "he's wheezing again", "symptoms are back", "he's getting worse", "anaphylaxis again"])
def test_anaphylaxis_comes_back(again):
    out, conv = chat("anaphylaxis", "he's better now", again, "what next")
    assert out[2]["card_ids"] == ["anaphylaxis"] and "epinephrine IM now" in out[2]["spoken"] and "epinephrine IM" in out[3]["spoken"], again


@needs_pocket
def test_a_question_beside_it_is_still_answered():
    a = last("80 kg, anaphylaxis", "he's better now, diphenhydramine dose")
    assert a["lane"] == "pocket" and a["spoken"] == last("80 kg, anaphylaxis", "diphenhydramine dose")["spoken"]


def test_words_that_do_not_say_it():
    import v6_over as o
    for t in ("ROSC not achieved", "lost ROSC", "ROSC lost", "chance of ROSC", "get a pulse back", "I thought we had ROSC", "is his pulse back", "he has a pulse of 0", "no return of circulation",
              "got him back in v-fib", "pulse came back but now it's gone", "he's back in arrest", "strong pulse during CPR", "pulse ox is back", "once we have ROSC, what next", "20 minutes no ROSC what next"):
        assert not o.pulse_back(t), t
    for t in ("started breathing for him", "get him breathing again", "he's breathing but barely", "he's breathing through a tube", "he was breathing before", "is he awake"):
        assert not o.over("not_breathing_with_pulse", t), t
    for t in ("she's fine with needles", "he's unstable", "will he be ok", "he was fine an hour ago", "BP is better but he's wheezing", "make sure he's stable", "is it better to give IM"):
        assert not o.over("anaphylaxis", t), t
    for t in ("bleeding slowed", "bleeding is almost stopped", "has the bleeding stopped", "once the bleeding is controlled what next", "uncontrolled bleeding", "he stopped breathing"):
        assert not o.over("limb_bleeding", t), t
    assert not o.over("tension_pneumothorax", "are breath sounds back") and not o.over("hemorrhagic_shock", "not out of shock")
    for t in ("he does have a pulse", "after the second shock he has a pulse", "what next we have ROSC", "shocked him, pulse is back", "pulse is back at 90"):
        assert o.pulse_back(t), t


@needs_pocket
def test_the_closed_cards_dose_is_still_its_own():
    before = last("80 kg, anaphylaxis", "epi dose")["spoken"]
    assert last("80 kg, anaphylaxis", "he's better now", "epi dose")["spoken"] == before and "Confirm?" in before
    assert "Tranexamic" in last(GSW, "ROSC, TXA dose")["spoken"] or "route" in last(GSW, "ROSC, TXA dose")["spoken"]


@needs_pocket
def test_again_is_no_drug_given():
    assert last("80 kg", "he got sick again")["spoken"]        # it crashed: "again" was kept as a drug with no name


# ── every other card ──

OVER = [
    ("bleeding out from the leg", ["bleeding stopped", "the bleeding is controlled", "leg bleeding is under control", "he's not bleeding anymore"], ("limb_bleeding",)),
    ("bleeding from the groin", ["bleeding stopped", "groin bleeding is controlled"], ("junctional_hemorrhage",)),
    ("bleeding out", ["bleeding stopped"], ("limb_bleeding", "junctional_hemorrhage")),
    ("tension pneumo", ["breath sounds are back", "he's better now", "needled him, he's better", "tension resolved"], ("tension_pneumothorax",)),
    ("hemorrhagic shock", ["he's better now", "shock resolved", "he's no longer in shock"], (SHOCK,)),
]


@needs_pocket
@pytest.mark.parametrize("start,said,cards", [(s, x, c) for s, xs, c in OVER for x in xs])
def test_every_other_card_reads_only_watch(start, said, cards):
    for turns in ((said,), (said, "what next"), (f"{said}, what next",)):
        assert last(start, *turns)["spoken"] == watch(*cards), turns


@needs_pocket
@pytest.mark.parametrize("start,said", [("he's seizing", "he's better now"), ("he's seizing", "he's awake now"), ("he's seizing", "seizure stopped"), ("he's choking", "he's breathing now"),
                                        ("he's choking", "he's better now"), ("he's choking", "it came out")])
def test_seizure_and_choking_over_leave_their_card(start, said):
    for turns in ((said,), (said, "what next"), (f"{said}, what next",)):
        assert not last(start, *turns).get("card_ids"), turns


@needs_pocket
@pytest.mark.parametrize("start,said", [("bleeding out from the leg", "the bleeding hasn't stopped"), ("bleeding out from the leg", "can't get the bleeding controlled"),
                                        ("bleeding out from the leg", "how do I get the bleeding stopped"), ("bleeding out from the leg", "bleeding stopped then started again"),
                                        ("bleeding out from the leg", "tourniquet is on"), ("tension pneumo", "no breath sounds back yet"), ("hemorrhagic shock", "bleeding stopped"),
                                        ("he's seizing", "he's not better")])
def test_these_are_not_over(start, said):
    first = chat(start)[0][0]["card_ids"]
    named = {"tension_pneumothorax_needle_decompression": "tension_pneumothorax"}
    a = last(start, said, "what next")
    assert a["card_ids"] == first and a["spoken"] != watch(*(named.get(c, c) for c in first))


@needs_pocket
@pytest.mark.parametrize("start,over,again", [("bleeding out from the leg", "bleeding stopped", "it's bleeding again"), ("tension pneumo", "he's better now", "he's getting worse"),
                                              ("hemorrhagic shock", "he's better now", "he's worse again"), ("he's seizing", "seizure stopped", "it started again")])
def test_it_opens_again(start, over, again):
    out, conv = chat(start, over, again, "what next")
    assert out[2]["card_ids"] == out[3]["card_ids"] == out[0]["card_ids"]


@needs_pocket
def test_another_place_bleeding_is_its_own_card():
    assert last("bleeding out from the leg", "leg bleeding stopped, now bleeding from the groin")["card_ids"] == ["junctional_hemorrhage"]


@needs_pocket
def test_a_new_patient_forgets_it():
    assert last("anaphylaxis", "he's better now", "new patient", "what next")["spoken"] != watch("anaphylaxis")


# ── not trauma (finding 143) ──

@needs_pocket
@pytest.mark.parametrize("said", ["no trauma, no pulse", "not trauma, he's in cardiac arrest", "no signs of trauma, no pulse", "atraumatic, no pulse", "no pulse, no trauma", "non-traumatic cardiac arrest",
                                  "no obvious trauma, pulseless", "no blunt or penetrating trauma, no pulse", "no evidence of trauma, no pulse", "atraumatic arrest", "collapsed and fell, no signs of trauma, no pulse"])
def test_no_trauma_is_the_medical_card(said):
    assert last(f"80 kg, {said}")["card_ids"] == [ARREST], said
    assert last(f"6 year old, {said}")["card_ids"] == [CHILD], said


@needs_pocket
def test_no_trauma_over_two_turns():
    for turns in (("no trauma", "no pulse"), ("no signs of trauma", "he's in cardiac arrest"), ("fell off a roof", "no trauma, no pulse"), ("fell off a roof", "no pulse", "no trauma"),
                  ("fell off a roof", "no pulse", "not trauma")):
        assert last(*turns)["card_ids"] == [ARREST], turns


@needs_pocket
@pytest.mark.parametrize("said", ["trauma, no pulse", "gunshot to the chest, no head trauma, no pulse", "no trauma team here, blast injury, no pulse", "no other trauma, stabbed in the chest, no pulse",
                                  "not sure if trauma, shot in the chest, no pulse"])
def test_trauma_is_still_trauma(said):
    assert last(said)["card_ids"] == [TRAUMA], said


# ── bleeding, then no pulse (finding 142) ──

@needs_pocket
@pytest.mark.parametrize("start", ["bleeding out", "bleeding out from the leg", "bleeding from the groin", "hemorrhagic shock", "6 year old, bleeding out"])
def test_bleeding_then_no_pulse_asks(start):
    out, conv = chat(start, "no pulse", "yes")
    assert out[1]["spoken"] == vr.ASK_TRAUMA and out[2]["card_ids"] == [TRAUMA]
    assert last(start, "no pulse", "no")["card_ids"] == [CHILD if "6" in start else ARREST]
    assert last(start, "new patient, no pulse")["card_ids"] == [ARREST]


# ── "Which indication", "cardiac arrest" (finding 144) ──

@needs_pocket
@pytest.mark.parametrize("said", ["cardiac arrest", "for cardiac arrest", "it's cardiac arrest", "Cardiac arrest."])
def test_cardiac_arrest_answers_which_indication(said):
    for turns in (("80 kg", "epi dose"), ("epi dose", "80 kg"), ("80 kg, epi dose",)):
        out, conv = chat(*turns, said)
        assert "Which indication" in out[-2]["spoken"]
        assert out[-1]["lane"] == "pocket" and out[-1]["spoken"].startswith("Epinephrine, Cardiac Arrest") and "Confirm?" in out[-1]["spoken"], out[-1]["spoken"]
        assert conv.turn("confirm")["spoken"].startswith("Epinephrine one milligram")


@needs_pocket
def test_a_childs_too():
    out, conv = chat("6 year old, 20 kg", "epi dose", "cardiac arrest")
    assert out[-1]["lane"] == "pocket" and "twenty kilos" in out[-1]["spoken"] and "Confirm?" in out[-1]["spoken"]


@needs_pocket
def test_it_is_the_card_when_it_is_not_one_of_the_choices():
    out, conv = chat("80 kg", "ketamine dose", "cardiac arrest")
    assert "Which indication" in out[1]["spoken"] and out[2]["card_ids"] == [ARREST]
    assert last("epi dose", "cardiac arrest")["card_ids"] == [ARREST]             # "Weight?" is open, not the use

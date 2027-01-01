"""Owner, 2026-12-28. Replies the one reader (2026-12-27) read wrongly.

Wrong dose: "a girl, seizing", "midazolam dose IM", "her mom says she's 5" read the adult dose, 10 mg: a family word was taken as the patient.
Missed problem: "he had a seizure", then "he's not breathing", got no answer. The rule for every question: a new problem said while a question
is open gets the same answer as with no question open. test_a_life_threat_is_never_lost_under_a_question is the standing test for it."""
from __future__ import annotations

import pytest

import v6_reply
import v6_router as vr
import v6_rule0
from test_v6_pulse_questions import chat, needs_pocket

ARREST, CHILD, BREATHES = "adult_cardiac_arrest", "child_cardiac_arrest", "not_breathing_with_pulse"
PULSE_ASK, SEIZURE_ASK, NEW = v6_rule0.PULSE_ASK, v6_rule0.SEIZURE_ASK, "New patient?"
GIRL = ("a girl, seizing", "midazolam dose IM")
OPENS = {       # the turns that open each question, and its words
    "new": (("80 kg, broken leg", "I have a marine with a broken arm"), NEW),
    "new, one named": (("80 kg, not breathing", "yes", "got another guy here"), NEW),
    "pulse": (("not breathing",), PULSE_ASK),
    "who": (("she gave birth, not breathing, no pulse",), v6_rule0.WHO_ASK),
    "allergy": (("bee sting, he has hives",), "Trouble breathing, throat or tongue swelling, or low blood pressure? Say yes or no."),
    "seizing": (("he had a seizure",), SEIZURE_ASK),
    "age, for a dose": (GIRL, vr.ASK_AGE),
    "age, in an arrest": (("no pulse, 20 kg",), vr.ASK_AGE),
    "age, for the arrest dose": (("no pulse, 20 kg", "epi dose"), vr.ASK_AGE),
    "epi": (("anaphylaxis, 50 year old, 80 kg", "epi IV"), vr.ASK_EPI),
    "trauma": (("he fell off a roof", "no pulse"), vr.ASK_TRAUMA),
}
THREATS = ["bleeding out from his leg", "bleeding bad from the groin", "bleeding bad", "he's choking on food", "can't intubate, can't ventilate",
           "tension pneumo", "anaphylaxis", "he's seizing", "he's in hemorrhagic shock", "no pulse", "starting CPR", "he's in v-fib", "traumatic arrest",
           "he's not breathing", "he stopped breathing", "respiratory arrest", "breathing 4 times a minute", "his breathing stopped", "breathing has stopped"]


def last(*turns):
    return chat(*turns)[0][-1]


def close(conv):
    """No question is open; everything else he was said to be stays."""
    conv.pulse_asked = conv.who_asked = conv.allergy_asked = conv.seizure_asked = conv.age_asked = conv.epi_asked = conv.arrest_asked = conv.new_asked = None
    conv.asked_again = False


def without(words, spoken):
    return " ".join(spoken.replace(words, " ").split())


# ── the standing test ──

@needs_pocket
@pytest.mark.parametrize("said", THREATS)
@pytest.mark.parametrize("name", OPENS)
def test_a_life_threat_is_never_lost_under_a_question(name, said):
    turns, words = OPENS[name]
    if words == NEW and "intubate" in said:
        pytest.skip("Pocket's airway steps wait for the answer to New patient? (owner, 2026-12-14)")
    out, conv = chat(*turns)
    assert words in out[-1]["spoken"], out[-1]["spoken"]
    a = conv.turn(said)
    _, conv = chat(*turns)
    close(conv)
    b = conv.turn(said)
    assert (a.get("card_ids") or []) == (b.get("card_ids") or []), (a["spoken"][:150], b["spoken"][:150])
    if words == NEW and said == "bleeding bad":
        return                                  # the same cards; "Where is the bleeding?" waits: one question at a time (owner, 2026-12-26)
    assert without(words, a["spoken"]) == without(words, b["spoken"])      # the open question may be asked again after it


# ── a. a stated age is the answer, whoever says it ──

@needs_pocket
@pytest.mark.parametrize("said", ["her mom says she's 5", "his dad says he's 9", "mom says 6", "9 according to mom", "his sister says he's 12", "the dad says she's about 7",
                                  "mom told me she's 5", "her mother says she's 6 months old", "according to her dad she's 8", "her teacher thinks she's 7", "she's 5, her mom says"])
def test_a_stated_age_is_the_answer_whoever_says_it(said):
    out, conv = chat(*GIRL, said)
    assert out[-1]["spoken"] == "Weight?", (said, out[-1]["spoken"])
    assert "ten milligrams" not in conv.turn("confirm")["spoken"]
    assert " milligrams" in chat(*GIRL, said, "20 kg", "confirm")[0][-1]["spoken"]


@pytest.mark.parametrize("said,want", [
    ("her mom says she's 5", ("child", 5)), ("9 according to mom", ("child", 9)), ("his sister says he's 12", ("teen", 12)), ("his wife says he's 40", ("adult", 40)),
    ("mom says he's a kid", ("child", None)), ("her dad says she's an adult", ("adult", None)), ("it's his dad", ("adult", None)), ("the mother", ("adult", None)),
    ("his mom", ("adult", None)), ("it's the dad, he's 40", ("adult", 40)), ("he's with his mom", (None, None)), ("his mom is here", (None, None)),
    ("mom says he's sick", (None, None)), ("her mom is 30", (None, None)), ("mom says she weighs 20 kilos", (None, None)), ("she's with her dad", (None, None))])
def test_a_family_word_is_adult_only_when_it_is_the_patient(said, want):
    assert v6_reply.age(said) == want, said


@needs_pocket
@pytest.mark.parametrize("said", ["he's with his mom", "her mom is 30", "mom says she's really sick", "her mom is here"])
def test_a_family_word_alone_gives_no_dose(said):
    assert last(*GIRL, said)["spoken"] == vr.ASK_AGE


# ── b. a new problem in the reply ──

@needs_pocket
@pytest.mark.parametrize("said", ["he's not breathing", "yeah, he's not breathing", "yes, he's not breathing", "no, he's not breathing"])
def test_not_breathing_under_the_seizure_question(said):
    assert last("he had a seizure", said)["spoken"] == PULSE_ASK


@needs_pocket
@pytest.mark.parametrize("said", ["she's not breathing", "adult, she's not breathing", "she's 5, she's not breathing"])
def test_not_breathing_under_adult_or_child(said):
    assert last(*GIRL, said)["spoken"] == PULSE_ASK


@needs_pocket
@pytest.mark.parametrize("turns", [OPENS["new"][0], OPENS["new, one named"][0]])
def test_a_problem_said_with_the_answer_to_new_patient(turns):
    out, conv = chat(*turns, "yes, he's not breathing")
    assert out[-1]["spoken"] == f"New patient. {PULSE_ASK}" and conv.record.weight_kg is None
    out, conv = chat(*turns, "yes, he's seizing")
    assert out[-1]["card_ids"] == ["active_seizure"] and conv.record.weight_kg is None and conv.new_asked is None
    out, conv = chat(*turns, "no, he's seizing")
    assert out[-1]["card_ids"] == ["active_seizure"] and conv.record.weight_kg == 80 and conv.new_asked is None


@needs_pocket
def test_not_breathing_goes_before_the_im_dose():
    assert last(*OPENS["epi"][0], "IM, he's not breathing")["spoken"] == PULSE_ASK


# ── c. "yeah" or "right" at the start ──

@needs_pocket
@pytest.mark.parametrize("said", ["yeah, no pulse", "yeah, starting CPR", "right, starting CPR", "right, no pulse", "yeah he's coding", "yep, no pulse", "yes, no pulse"])
def test_yeah_no_pulse_is_the_arrest_card_alone(said):
    assert last("not breathing", said)["card_ids"] == [ARREST]


@needs_pocket
@pytest.mark.parametrize("said", ["yeah, he's not breathing", "right, he's not breathing", "yeah, the generator is out of fuel", "right, the truck is here"])
def test_yeah_and_something_else_is_no_pulse_answer(said):
    a = last("not breathing", said)
    assert a["spoken"] == PULSE_ASK and not a["card_ids"]


@needs_pocket
@pytest.mark.parametrize("said", ["yeah he's fine", "right, he's ok"])
def test_he_is_ok_is_no_allergy_sign(said):
    assert not last(*OPENS["allergy"][0], said)["card_ids"]


@needs_pocket
@pytest.mark.parametrize("name", ["allergy", "seizing", "trauma"])
def test_yeah_and_something_else_is_asked_again(name):
    turns, words = OPENS[name]
    assert last(*turns, "yeah, the generator is out of fuel")["spoken"] == words


@needs_pocket
@pytest.mark.parametrize("said", ["yeah he does", "yes, weak", "yes, he's a newborn", "yes, he's 80 kg", "yes sir", "yeah there is", "yeah I got one", "right", "yeah it's 110",
                                  "yes, but he's bleeding out", "yeah, definitely", "yes at 40", "yeah barely", "yeah, just barely"])
def test_a_yes_that_says_no_more_is_still_yes(said):
    assert BREATHES in last("not breathing", said)["card_ids"], said


# ── d. only "not" turns an answer round ──

@needs_pocket
@pytest.mark.parametrize("name,said", [("epi", "no the shot"), ("epi", "no the drip"), ("epi", "no IM"), ("age, for a dose", "no adult"), ("age, for a dose", "no child"),
                                       ("age, in an arrest", "no adult"), ("who", "no the baby"), ("who", "no the mom")])
def test_no_before_the_answer_is_asked_again(name, said):
    turns, words = OPENS[name]
    a = last(*turns, said)
    assert a["spoken"] == words and not a["card_ids"], a["spoken"]


@pytest.mark.parametrize("ask,said,want", [
    ("epi", "not IM", "infusion"), ("epi", "not the drip", "IM"), ("epi", "no IM, the drip", "infusion"), ("age", "not an adult", "child"), ("age", "he's not a child", "adult"),
    ("age", "he isn't an adult", "child"), ("who", "not the baby", "mother"), ("who", "not the mom", "baby"), ("who", "not her, the baby", "baby"),
    ("who", "not doing well, the baby", "baby")])
def test_not_still_turns_it_round(ask, said, want):
    assert v6_reply.read(ask, said) == want, said


# ── e. IM that was given or did not work ──

@needs_pocket
@pytest.mark.parametrize("said", ["already gave IM", "IM didn't work", "the epi pen didn't work", "gave the shot already", "IM isn't working", "tried IM"])
def test_im_already_given_is_asked_again(said):
    a = last(*OPENS["epi"][0], said)
    assert a["spoken"] == vr.ASK_EPI, a["spoken"]


@needs_pocket
def test_an_epi_pen_reported_used_is_a_what_next():                        # owner, 2027-01-01 (finding 183)
    a = last(*OPENS["epi"][0], "we used the epi pen")
    assert a["spoken"].startswith("No better after the first epinephrine") and "Confirm?" not in a["spoken"], a["spoken"]


@pytest.mark.parametrize("said,want", [("I got IM ready", "IM"), ("I got a drip going", "infusion"), ("he got IM", "again"), ("she had the shot", "again")])
def test_im_ready_is_im(said, want):
    got = v6_reply.epi(said)
    assert got == want or want == "again" and got == v6_reply.BOTH, (said, got)


def test_im_did_not_work_and_a_drip_is_the_infusion():
    assert v6_reply.epi("IM didn't work, start a drip") == v6_reply.epi("already gave IM so hang the drip") == "infusion"


# ── f. traumatic arrest ──

@needs_pocket
@pytest.mark.parametrize("said", ["no bleeding that I can see", "no wounds", "no injuries", "he isn't bleeding", "I don't see any blood"])
def test_no_bleeding_is_no_answer_to_trauma(said):
    a = last(*OPENS["trauma"][0], said)
    assert a["spoken"] == vr.ASK_TRAUMA and not a["card_ids"], a["spoken"]


@pytest.mark.parametrize("said,want", [("It's not medical, it's trauma", "trauma"), ("not medical", "trauma"), ("it's medical, not trauma", "not trauma"),
                                       ("no trauma", "not trauma"), ("no, no wounds", "not trauma"), ("no blood, he just collapsed", "not trauma")])
def test_medical_or_trauma(said, want):
    assert v6_reply.trauma(said) == want, said


# ── g. a systolic under 90 is an allergy sign ──

@needs_pocket
@pytest.mark.parametrize("said", ["BP is 70 over 40", "BP 70/40", "blood pressure's 80 over 50", "70 over 40", "pressure is 70 over 40", "systolic is 80"])
def test_a_low_pressure_is_yes(said):
    assert last(*OPENS["allergy"][0], said)["card_ids"] == ["anaphylaxis"]


@needs_pocket
@pytest.mark.parametrize("said", ["BP is 120 over 80", "BP 90/60", "pulse is 70"])
def test_a_normal_pressure_is_no_answer(said):
    a = last(*OPENS["allergy"][0], said)
    assert a["spoken"] == OPENS["allergy"][1] and not a["card_ids"]


# ── h. the pulse question ──

@needs_pocket
@pytest.mark.parametrize("said", ["I don't feel anything", "nothing at the neck", "I'm not feeling anything", "I don't feel one", "nothing at the carotid", "can't find anything"])
def test_nothing_felt_is_no_pulse(said):
    assert last("not breathing", said)["card_ids"] == [ARREST]


@needs_pocket
@pytest.mark.parametrize("said", ["I don't feel anything wrong, pulse is strong", "can't find anything wrong, he has a pulse", "I don't feel it getting weaker, it's strong"])
def test_nothing_wrong_felt_is_not_no_pulse(said):
    assert ARREST not in last("not breathing", said)["card_ids"], said


@needs_pocket
@pytest.mark.parametrize("said", ["nothing at the wrist", "I can't feel anything in his foot"])
def test_nothing_at_a_limb_is_asked_again(said):
    assert last("not breathing", said)["spoken"] == PULSE_ASK


@needs_pocket
@pytest.mark.parametrize("said", ["the generator is out of fuel", "yeah, he's not breathing", "he's not breathing"])
def test_not_understood_twice_is_the_arrest_card(said):
    assert last("not breathing", said)["spoken"] == PULSE_ASK
    twice, unsure = last("not breathing", said, said), last("not breathing", "not sure")
    assert (twice["card_ids"], twice["spoken"]) == (unsure["card_ids"], unsure["spoken"]) and twice["card_ids"] == [ARREST]


# ── i. it started again ──

@needs_pocket
@pytest.mark.parametrize("said", ["it started again", "he's going again", "he's having another one", "it stopped and then started again", "he's doing it again", "here comes another one", "going again", "another one just started"])
def test_it_started_again_is_seizing(said):
    assert last("he had a seizure", said)["card_ids"] == ["active_seizure"], said


@pytest.mark.parametrize("said", ["it hasn't started again", "what if it starts again", "he had another one yesterday", "it might start again"])
def test_these_are_not_seizing_now(said):
    assert v6_reply.seizing(said) != "yes", said

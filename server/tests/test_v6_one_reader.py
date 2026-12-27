"""One reader for the replies to every question (owner, 2026-12-27). The answer is found anywhere in the reply, whatever words are around
it; "not", "not anymore" and "I don't think so" turn it round; a reply that could mean two things is asked once more. Each reply is held to
what the one plain word does."""
from __future__ import annotations

import pytest

import v6_rule0
from test_v6_pulse_questions import chat, needs_pocket
TRAUMA = {
    "yes": "trauma", "yes, trauma": "trauma", "yeah he got shot": "trauma", "medical": "not trauma", "he just collapsed": "not trauma",
    "no, he fell off the roof": "BOTH", "no": "not trauma", "I don't think so": "not trauma", "not sure": "unsure", "I think he got blown up": "trauma",
    "no trauma, he's a diabetic": "not trauma", "it's a car wreck": "trauma", "looks like a heart attack": "not trauma", "he wasn't shot": "not trauma",
    "uh yeah, stabbed": "trauma", "nope, just dropped": "not trauma", "we don't know what happened": "unsure", "yes, medical": "BOTH",
}
AGE = {
    "adult": "adult", "he's an adult": "adult", "maybe 10": "child", "8 or 9": "child", "in his teens": "teen", "it's a kid": "child",
    "grown man": "adult", "he's like 40": "adult", "not a child": "adult", "not sure": "unsure", "a little girl": "child", "about twelve": "teen",
    "11 or 12": "BOTH", "he's an older guy": "adult", "toddler": "child", "I can't tell": "unsure", "6 months": "child", "in her twenties": "adult",
}
SEIZING = {
    "yes": "yes", "yeah he's still shaking": "yes", "no": "no", "not anymore": "no", "I don't think so": "no", "it stopped": "no",
    "he stopped shaking": "no", "still jerking": "yes", "yep, he is": "yes", "nah he's done": "no", "no, he's awake now": "no", "he hasn't stopped": "yes",
    "not sure": "unsure", "yeah it stopped": "BOTH", "uh, yeah, convulsing": "yes", "it won't stop": "yes",
}
PULSE = {
    "yes": "yes", "yeah I can feel one": "yes", "no": "no", "I can't feel one": "no", "I don't think so": "no", "not sure": "unsure", "got a weak one": "yes",
    "nothing": "no", "carotid only": "yes", "hang on, checking": "looking", "yep there's a pulse": "yes", "I'm not getting anything, no": "no",
    "yeah it's there but thready": "yes", "no I got nothing": "no", "negative, no pulse": "no",
}
ALLERGY = {
    "yes": "yes", "yeah his throat's tight": "yes", "no": "no", "no just hives": "no", "none of those": "no", "I don't think so": "no", "he's wheezing": "yes",
    "uh no, he's breathing fine": "no", "yep": "yes", "just a rash": "no", "nah nothing like that": "no", "his tongue is swelling up": "yes",
    "no, but his BP is low": "yes", "not sure": "unsure", "negative": "no",
}
WHO = {
    "mother": "mother", "the baby": "baby", "it's the mom": "mother", "the little one": "baby", "not the baby": "mother", "not the mom": "baby",
    "the mom, she's not breathing": "mother", "it's the newborn": "baby", "um the woman": "mother", "her baby boy": "baby", "I'm talking about the mother": "mother",
    "baby's not breathing": "baby", "both of them": None, "the mom and the baby": "BOTH", "not sure": "unsure",
}
NEW = {
    "yes": "yes", "yeah different guy": "yes", "no": "no", "same guy": "no", "no, same one": "no", "it's a new one": "yes", "yep, another casualty": "yes",
    "nah it's the same patient": "no", "not a new one": "no", "not the same guy": "yes", "uh yeah": "yes", "negative": "no", "this is someone else": "yes",
    "no it's still him": "no", "another guy is bagging him": None,
}
EPI = {
    "IM": "IM", "infusion": "infusion", "give it IM": "IM", "in the thigh": "IM", "a drip": "infusion", "let's hang a drip": "infusion", "the shot": "IM",
    "not IM": "infusion", "not the drip": "IM", "yes": "again", "IV": "again", "uh intramuscular": "IM", "the epi pen": "IM", "infusion please": "infusion",
    "IM or the drip, whatever": "BOTH",
}


QUESTIONS = {   # name: (the turns that open the question, its words, the replies, the plain word for each reading)
    "TRAUMA": (("he fell off a roof", "no pulse"), "Traumatic arrest?", TRAUMA, {"trauma": "yes", "not trauma": "no", "unsure": "not sure"}),
    "AGE": (("no pulse, 20 kg", "epi dose"), "Adult or child?", AGE, {"adult": "adult", "child": "child", "teen": "not sure", "unsure": "not sure"}),
    "SEIZING": (("he had a seizure",), v6_rule0.SEIZURE_ASK, SEIZING, {"yes": "yes", "no": "no"}),
    "PULSE": (("not breathing",), v6_rule0.PULSE_ASK, PULSE, {"yes": "yes", "no": "no", "unsure": "not sure", "looking": "checking"}),
    "ALLERGY": (("bee sting, he has hives",), "Say yes or no.", ALLERGY, {"yes": "yes", "no": "no"}),
    "WHO": (("she gave birth, not breathing, no pulse",), v6_rule0.WHO_ASK, WHO, {"mother": "mother", "baby": "baby"}),
    "NEW": (("50 year old, 80 kg, no pulse", "got a second patient, 30 year old"), "New patient?", NEW, {"yes": "yes", "no": "no"}),
    "EPI": (("anaphylaxis, 50 year old, 80 kg", "epi IV"), "IM or infusion?", EPI, {"IM": "IM", "infusion": "infusion"}),
}
WITH_ITS_AGE = {"6 months": "6 months old", "maybe 10": "10 years old", "he's like 40": "40 years old"}      # one number said: it is kept
CASES = [(name, said, want) for name, q in QUESTIONS.items() for said, want in q[2].items()]


def done(turns, said):
    out, conv = chat(*turns, said)
    last = out[-1]
    return last["spoken"], tuple(last.get("card_ids") or ()), conv


@needs_pocket
@pytest.mark.parametrize("name,said,want", CASES, ids=[f"{n}: {s}" for n, s, _ in CASES])
def test_the_reply_does_what_the_plain_word_does(name, said, want):
    turns, words, _, plain = QUESTIONS[name]
    spoken, cards, _ = done(turns, said)
    if want in plain:
        assert (spoken, cards) == done(turns, WITH_ITS_AGE.get(said, plain[want]))[:2], spoken
    elif want is not None:          # two meanings, or no answer: the question again, and nothing done on a guess
        assert words in spoken, spoken


@needs_pocket
@pytest.mark.parametrize("name", ["TRAUMA", "AGE", "SEIZING"])
def test_asked_once_more_when_not_understood(name):
    turns, words = QUESTIONS[name][:2]
    spoken, _, conv = done(turns, "the generator is out of fuel")
    assert words in spoken, spoken


@needs_pocket
@pytest.mark.parametrize("name", ["TRAUMA", "AGE"])
def test_not_understood_twice_is_not_sure(name):
    turns = QUESTIONS[name][0]
    twice = done((*turns, "the generator is out of fuel"), "the generator is out of fuel")[:2]
    assert twice == done(turns, "not sure")[:2], twice[0]


@needs_pocket
def test_another_turn_is_still_read_for_itself():
    assert "Traumatic arrest?" not in done(("he fell off a roof", "no pulse"), "what's the ketamine dose")[0]
    assert done(("he had a seizure",), "tourniquet on his left leg, bleeding stopped")[0] != v6_rule0.SEIZURE_ASK
    assert "New patient" not in done(("50 year old, 80 kg, no pulse",), "another dose of epi")[0]


@needs_pocket
@pytest.mark.parametrize("name", ["TRAUMA", "AGE", "SEIZING"])
@pytest.mark.parametrize("said", ["he's got a pulse back", "got pulses back"])
def test_a_pulse_back_is_no_reply(name, said):
    """It ends the arrest: the question is not asked again over it."""
    turns, words = QUESTIONS[name][:2]
    assert words not in done(turns, said)[0]


@needs_pocket
@pytest.mark.parametrize("name", ["TRAUMA", "AGE"])
def test_what_a_missed_reply_says_of_the_patient_is_kept(name):
    conv = done(QUESTIONS[name][0], "he weighs 90 kg")[2]
    assert conv.record.weight_kg == 90


@needs_pocket
def test_a_pulse_that_was_there_and_is_not_anymore_is_not_a_yes():
    assert done(("not breathing",), "he had a pulse, not anymore")[:2] != done(("not breathing",), "yes")[:2]


NO_ANSWER_TO_IT = [("PULSE", "I've got one bag of blood"), ("PULSE", "there's nothing I can do"), ("TRAUMA", "no other injuries"),
                   ("TRAUMA", "his wife says he is diabetic"), ("AGE", "pulse ox is reading 88"), ("AGE", "BP is 80 over 40"),
                   ("AGE", "I've got 2 medics here"), ("ALLERGY", "there's nothing I can do"), ("WHO", "his wife says he is diabetic"),
                   ("WHO", "the baby is fine")]


@needs_pocket
@pytest.mark.parametrize("name,said", NO_ANSWER_TO_IT)
def test_words_that_are_no_answer_are_not_taken_as_one(name, said):
    turns, words = QUESTIONS[name][:2]
    spoken = done(turns, said)[0]
    assert words in spoken, spoken

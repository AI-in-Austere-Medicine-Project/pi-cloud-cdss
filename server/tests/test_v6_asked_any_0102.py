"""Owner, 2027-01-02, finding 190. The same rule on every card: a question whether something was given or done is not a report. It is
answered as "what next" is, with nothing crossed off and no new dose read back. "Gave TXA" and "tourniquet on" still cross it off. No
index and no model here."""
from __future__ import annotations

import pytest

from test_v6_listening_0101 import chat, needs_pocket

CARDS = [None, "massive bleeding from the thigh", "no pulse, adult", "active seizure, 40 year old, 80 kg",
         "anaphylaxis, 50 year old, 80 kg"]
QUESTIONS = ["was TXA given", "did you give midazolam", "did you put a tourniquet on", "is the tourniquet on", "did you give epi",
             "did you give TXA", "has he had TXA", "have you given TXA", "has TXA been given", "is the TXA in", "TXA given?",
             "tourniquet on?", "who gave midazolam", "when did you give TXA", "what time was TXA given", "did you decompress",
             "is he intubated", "has the chest been decompressed", "did you pack the wound", "is the wound packed",
             "did he get ketamine", "was the tourniquet applied", "did you start the epi drip", "is the IV in", "did you shock him",
             "Did you give 2.5 of midazolam?", "did you give TXA and is the tourniquet on", "do you know if he got TXA"]
REPORTS = [("gave TXA", "tranexamic acid"), ("gave midazolam", "midazolam"), ("tourniquet on", "tourniquet"),
           ("was given TXA", "tranexamic acid"), ("has had TXA", "tranexamic acid"), ("did the TXA", "tranexamic acid"),
           ("has a tourniquet on", "tourniquet")]


def answer(*turns):
    out, conv = chat(*[t for t in turns if t])
    return out[-1], conv


def same(a, b):
    assert (a["spoken"], a.get("card_ids")) == (b["spoken"], b.get("card_ids")), (a["spoken"], b["spoken"])


def nothing_recorded(conv):
    assert not conv.gave and not conv.did, (conv.gave, conv.did)


@needs_pocket
@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("said", QUESTIONS)
def test_a_question_is_a_what_next_with_nothing_crossed_off(card, said):
    a, conv = answer(card, said)
    same(a, answer(card, "what next")[0])
    nothing_recorded(conv)


@needs_pocket
@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("said,what", REPORTS)
def test_a_report_still_crosses_it_off(card, said, what):
    conv = answer(card, said)[1]
    assert what in conv.gave or what in conv.did, (conv.gave, conv.did)


@needs_pocket
@pytest.mark.parametrize("said", ["gave TXA, did you give midazolam", "gave TXA and did you give midazolam"])
def test_a_report_beside_a_question(said):
    conv = answer("massive bleeding from the thigh", said)[1]
    assert set(conv.gave) == {"tranexamic acid"} and not conv.did, (conv.gave, conv.did)


@needs_pocket
@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("said", ["did you give TXA, he's not breathing", "is the tourniquet on, no pulse"])
def test_a_question_and_a_life_threat(card, said):
    a, conv = answer(card, said)
    same(a, answer(card, said.split(", ", 1)[1])[0])
    nothing_recorded(conv)


@needs_pocket
def test_a_question_then_what_next_crosses_nothing_off():
    card = "massive bleeding from the thigh"
    same(answer(card, "did you put a tourniquet on", "what next")[0], answer(card, "what next", "what next")[0])


@needs_pocket
@pytest.mark.parametrize("said", ["can I give TXA", "should I give midazolam", "is it safe to give ketamine",
                                  "is he allergic to morphine", "do we have TXA", "how much TXA"])
def test_these_are_not_that_question(said):
    import v6_router as vr
    _, conv = answer("massive bleeding from the thigh")
    assert conv._without_asked(said) is None, said

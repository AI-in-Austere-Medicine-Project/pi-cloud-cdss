"""The bleeding questions, owner's order of 2026-12-28: the new head words; bleeding that is denied; more words for a place, for the dark and for
heavy bleeding. The words and what they open are signed with v6_questions.json."""
from __future__ import annotations

import pytest

import v6_bleeding
import v6_questions as q
import v6_router as vr
from test_v6_pulse_questions import chat, needs_pocket
from test_v6_reply_reader import THREATS, without

LIMB, JUNC, SHOCK = "limb_bleeding", "junctional_hemorrhage", "hemorrhagic_shock"
BOTH = [LIMB, JUNC]
HEAD = "Hold pressure, with care over a skull fracture. Do not press on an eye. No signed card for that yet. Treat by protocol."
EYE = "Do not press on the eye. Cover it with a rigid shield. No signed card for that yet. Treat by protocol."
WHERE, HEAVY = q.get("bleeding_place")["words"], q.get("bleeding_heavy")["words"]
BLEEDING_CARDS = {LIMB, JUNC, SHOCK}


def last(*turns):
    return chat(*turns)[0][-1]


def cards(a):
    return list(a.get("card_ids") or [])


# ── a. the head words ──

@needs_pocket
def test_the_head_words():
    for said in ("Head or face", "his scalp", "his cheek"):
        a = last("bleeding bad", said)
        assert a["spoken"] == HEAD and not cards(a)
        assert "ID63" in a["written"] and "ID03" in a["written"]        # the same two sources
    assert last("bleeding bad", "his eye")["spoken"] == EYE             # the eye words stay


# ── b. bleeding that is denied ──

DENIED = ["no massive hemorrhage", "no major bleeding", "fell 30 feet, no bleeding", "no active bleeding", "no signs of massive bleeding", "no uncontrolled hemorrhage",
          "massive hemorrhage: none", "bleeding: negative", "not bleeding out", "he isn't bleeding out", "no bleeding from his leg", "his leg isn't bleeding",
          "shot in the leg, no bleeding", "no bleeding but his leg is broken", "no bleeding", "he's not bleeding", "I don't see any bleeding", "no obvious bleeding",
          "no hemorrhagic shock", "no severe bleeding or anything", "without major hemorrhage", "denies any bleeding"]


@needs_pocket
@pytest.mark.parametrize("said", DENIED)
def test_denied_bleeding_asks_nothing_and_opens_no_card(said):
    for turns in ((said,), ("80 kg", said), ("fell off a roof, broken arm", said)):
        a = last(*turns)
        assert not BLEEDING_CARDS & set(cards(a)) and WHERE not in a["spoken"] and HEAVY not in a["spoken"], (turns, a["spoken"][:100])


@needs_pocket
@pytest.mark.parametrize("said", ["no massive hemorrhage", "no major bleeding", "no bleeding", "he's not bleeding"])
@pytest.mark.parametrize("first", ["bleeding bad", "he's bleeding"])
def test_denied_under_a_question_drops_it(first, said):
    if (first, said) == ("bleeding bad", "he's not bleeding"):
        return                                  # said to be over: the steps after it, as ruled 2026-12-25 (v6_over)
    out, conv = chat(first, said)
    a = out[-1]
    assert not cards(a) and WHERE not in a["spoken"] and HEAVY not in a["spoken"], a["spoken"][:100]
    assert conv.asked is None and not cards(conv.turn("what next"))
    assert last(first, said, "now it won't stop bleeding")["spoken"] == WHERE      # and it can come back


NOT_DENIED = [("no, bleeding bad", BOTH), ("no it won't stop bleeding", BOTH), ("no tourniquet, bleeding from the leg", [LIMB]),
              ("no bleeding control yet, leg is pouring blood", [LIMB]), ("no pressure on it, bleeding bad", BOTH), ("no doubt he's bleeding out", BOTH), ("can't stop the bleeding", BOTH),
              ("no bleeding from the leg but his groin is bleeding", [JUNC]), ("no pulse ox, bleeding out", BOTH), ("not breathing well and bleeding out from his leg", [LIMB]),
              ("no head bleed, his leg is bleeding bad", [LIMB]), ("not just bleeding, pouring blood", BOTH), ("fell 30 feet, bleeding bad", BOTH), ("no major bleeding from the arm, leg is bleeding bad", [LIMB]),
              ("massive hemorrhage none of the tourniquets worked", BOTH), ("leg bleeding none of the dressings hold", [LIMB]), ("can't find the bleeder, leg wound", [LIMB]),
              ("no active bleeding from the arm but the thigh is gushing", [LIMB]), ("can't see the bleeding, blood everywhere", BOTH), ("no bleeding kit, his leg is spurting", [LIMB]),
              ("no large bleeding vessel seen, but blood pouring out of the arm", [LIMB]), ("not the bleeding I expected, leg is pouring blood", [LIMB]),
              ("massive bleeding, negative radial pulse", BOTH), ("massive hemorrhage, absent radial pulse", BOTH), ("leg bleeding, negative radial pulse", [LIMB])]


@needs_pocket
@pytest.mark.parametrize("said,want", NOT_DENIED)
def test_bleeding_that_is_said_is_never_taken_as_denied(said, want):
    assert cards(last(said)) == want, last(said)["spoken"][:100]


@needs_pocket
def test_denied_bleeding_hides_no_other_problem():
    assert cards(last("no bleeding, no pulse")) == ["adult_cardiac_arrest"]
    assert cards(last("no major bleeding, he's seizing")) == ["active_seizure"]
    assert last("no massive hemorrhage, not breathing")["spoken"] == "Does the patient have a pulse? Say yes or no."


@needs_pocket
def test_finding_149_is_as_it_was():
    assert cards(last("leg wound, bleeding controlled, what next")) == [LIMB]


# ── c. "Where is the bleeding?" ──

@needs_pocket
@pytest.mark.parametrize("said", ["butt cheek", "left butt cheek", "his ass cheek", "buttock"])
def test_a_butt_cheek_is_the_buttock(said):
    a, b = last("bleeding bad", said), last("bleeding bad", "his buttock")
    assert (cards(a), a["spoken"]) == (cards(b), b["spoken"]) and cards(a) == BOTH and WHERE not in a["spoken"]


PLACES = [("carotid", [JUNC]), ("the jugular", [JUNC]), ("his jugular vein", [JUNC]), ("femoral", [JUNC]), ("it's the femoral artery", [JUNC]), ("his fingers", [LIMB]), ("a finger", [LIMB]), ("thumb", [LIMB]),
          ("toes", [LIMB]), ("big toe", [LIMB]), ("neck, left side", [JUNC]), ("his neck, on the left side", [JUNC]), ("left side, neck", [JUNC]), ("left side of the neck", [JUNC]), ("groin, right side", [JUNC]),
          ("leg, left side", [LIMB]), ("left side", [SHOCK]), ("his side", [SHOCK]), ("neck and left side", [JUNC, SHOCK]), ("cheek", []),
          ("I can't see", BOTH), ("too dark", BOTH), ("it's too dark to see", BOTH), ("can't see, too dark", BOTH), ("too dark, his leg I think", [LIMB])]


@needs_pocket
@pytest.mark.parametrize("said,want", PLACES)
def test_where(said, want):
    a = last("bleeding bad", said)
    assert cards(a) == want and WHERE not in a["spoken"], a["spoken"][:100]


@needs_pocket
@pytest.mark.parametrize("said", ["I can't see", "too dark"])
def test_the_dark_is_not_sure(said):
    a, b = last("bleeding bad", said), last("bleeding bad", "Not sure")
    assert (cards(a), a["spoken"]) == (cards(b), b["spoken"])


# ── d. "Is it heavy, or won't it stop?" ──

@needs_pocket
@pytest.mark.parametrize("said", ["soaking through", "it's soaking through the dressing", "pooling", "it's pooling under him", "pulsing", "it's pulsing", "tons", "there's tons", "tons of it"])
def test_heavy_is_yes(said):
    a = last("he's bleeding", said)
    assert a["spoken"] == WHERE and cards(a) == BOTH, a["spoken"][:100]


@needs_pocket
@pytest.mark.parametrize("said", ["not soaking through", "not pooling", "not pulsing", "it was pulsing but it stopped", "not tons"])
def test_not_heavy_is_not_yes(said):
    assert last("he's bleeding", said)["spoken"] != WHERE


# ── every life threat, with one of these questions open (owner, 2026-12-28) ──

@needs_pocket
@pytest.mark.parametrize("said", [t for t in THREATS if "bleeding" not in t])
@pytest.mark.parametrize("opens,words", [("he's bleeding", HEAVY), ("bleeding bad", WHERE)])
def test_a_life_threat_is_never_lost_under_a_bleeding_question(opens, words, said):
    out, conv = chat(opens)
    assert out[-1]["spoken"] == words
    a = conv.turn(said)
    _, conv = chat(opens)
    conv.asked = None
    b = conv.turn(said)
    assert cards(a) == cards(b) and without(words, a["spoken"]) == without(words, b["spoken"]), (a["spoken"][:100], b["spoken"][:100])


def test_the_denial_is_cut_and_nothing_else():
    assert "bleed" not in v6_bleeding.asserted("no major bleeding from his leg, no pulse") and "no pulse" in v6_bleeding.asserted("no major bleeding from his leg, no pulse")
    assert v6_bleeding.asserted("no, bleeding bad") == "no, bleeding bad"
    assert vr is not None

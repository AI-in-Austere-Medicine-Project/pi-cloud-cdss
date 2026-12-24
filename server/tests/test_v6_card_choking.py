"""The choking card (owner, 2026-12-23), from the packet docs/v6_card_packets/choking.md. The owner's merge of this card's PR signs it.
Pinned word for word: a changed line fails here, and the owner signs again. No dose and no CPR ratio. Lines 1 to 5 are the owner's
citations of the American Heart Association 2025, not JTS or SMOG."""
from __future__ import annotations

import json
import pathlib
import re

import pytest

import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat

HERE = pathlib.Path(__file__).resolve().parents[1]
CHOKING = "choking"
L = [
    "Can cough, speak or cry: let them keep coughing. Watch closely.",
    "Weak or no cough, cannot speak, or turning blue, adult or child: 5 back blows, then 5 abdominal thrusts. Repeat until it comes out or they go unresponsive.",
    "Infant under 1 year: 5 back blows, then 5 chest thrusts with the heel of one hand. Repeat. No abdominal thrusts.",
    "Late pregnancy, or you cannot reach around them: 5 chest thrusts instead of abdominal thrusts.",
    "Unresponsive: start CPR, compressions first. Look in the mouth before breaths. Take the object out only if you see it.",
    "Still blocked: look with a laryngoscope. If you see it, remove it or suction it.",
    "Cannot ventilate: go to the failed airway steps.",
]
DONT = "No blind finger sweep."
PREGNANT = "Weak or no cough, cannot speak, or turning blue, late pregnancy: 5 back blows, then 5 chest thrusts. Repeat until it comes out or she goes unresponsive."
WHOLE = [*L, DONT]
HERS = [L[0], PREGNANT, *L[4:], DONT]           # a patient said to be pregnant (owner, 2026-12-24)
DOWN = [*L[4:], DONT]                           # spoken once unresponsive: "Unresponsive: start CPR" on
OVER_1 = [t for t in WHOLE if t != L[2]]
INFANT = [t for t in WHOLE if t not in (L[1], L[3])]
AHA7, AHA6 = "American Heart Association 2025, Part 7: Adult Basic Life Support", "American Heart Association 2025, Part 6: Pediatric Basic Life Support"
SECTIONS = {L[0]: {(AHA7, "10.1"), (AHA6, "6.3")}, L[1]: {(AHA7, "10.1"), (AHA6, "6.3")}, L[2]: {(AHA6, "6.3")}, L[3]: {(AHA7, "10.3")},
            L[4]: {(AHA7, "10.2"), (AHA6, "6.3")}, L[5]: set(), L[6]: set(), PREGNANT: {(AHA7, "10.3")}, DONT: {(AHA7, "10.2"), (AHA6, "6.3")}}


def last(*turns):
    return chat(*turns)[0][-1]


def hears(a, lines):
    return a["card_ids"] == [CHOKING] and [ln["text"] for ln in a["lines"]] == lines and a["spoken"] == " ".join(lines) \
        and not any(t in a["written"] for t in [*WHOLE, PREGNANT] if t not in lines)


def _card():
    return json.loads((HERE / "v6_cards" / "choking.json").read_text(encoding="utf-8"))


# ── the card, as signed ──

def test_the_card_says_the_packets_lines_word_for_word():
    c = _card()
    assert [x["text"] for x in c["do_this"] if not x.get("only_for")] == L and [x["text"] for x in c["do_this"] if x.get("only_for") == "pregnant"] == [PREGNANT]
    assert [x["text"] for x in c["dont"]] == [DONT]
    assert (c["id"], c["title"], c["label"], c["signoff"]) == (CHOKING, "Choking", "Signed", True)
    packet = (HERE.parent / "docs" / "v6_card_packets" / "choking.md").read_text(encoding="utf-8")
    assert all(f"**{t}**" in packet for t in [*WHOLE, PREGNANT])
    assert not re.search(r"\bmg\b|\bml\b|30 (?:compressions )?to 2|15 to 2", " ".join(WHOLE))


def test_every_line_cites_the_owners_sections():
    for x in _card()["do_this"] + _card()["dont"]:
        aha = {(s["source"], s["section"]) for s in x["sources"] if "Heart" in s["source"]}
        assert aha == SECTIONS[x["text"]], x["text"]
        for s in x["sources"]:
            assert (s["not_protocol"] == "Not JTS or SMOG." and "quote" not in s) if "Heart" in s["source"] else (s["page"] == 13 and s["quote"])


# ── who hears what ──

@needs_pocket
@pytest.mark.parametrize("said", ["choking", "he's choking", "choking, can't speak", "kid choking on a grape", "my child is choking", "choking on a piece of meat",
                                  "choking, not breathing", "choked on food, turning blue", "swallowed a coin, can't breathe",
                                  "he swallowed a grape and can't breathe", "swallowed a marble, can't speak", "food stuck in his airway, can't breathe",
                                  "something stuck in his throat, can't breathe", "foreign body airway obstruction", "how do I do the heimlich",
                                  "ate peanuts, now choking", "choking, what do I do", "choking, has a pulse, not breathing"])
def test_no_age_hears_the_whole_card(said):
    a = last(said)
    assert hears(a, WHOLE) and a["model_called"] is False, a["spoken"][:120]


@needs_pocket
@pytest.mark.parametrize("turns", [("40 year old choking",), ("adult choking, can't speak",), ("6 year old choking",), ("6 year old", "he's choking"), ("2 year old baby choking",),
                                   ("14 month old choking",), ("soldier choking on food",)])
def test_a_year_or_older_does_not_hear_the_infants_line(turns):
    assert hears(last(*turns), OVER_1), last(*turns)["spoken"][:200]


@needs_pocket
@pytest.mark.parametrize("turns", [("infant choking",), ("baby choking",), ("newborn choking",), ("6 month old choking",), ("6 month old", "choking, not breathing"),
                                   ("infant", "choking on formula, blue"), ("3 week old choking",)])
def test_an_infant_never_hears_abdominal_thrusts_as_a_step(turns):
    a = last(*turns)
    assert hears(a, INFANT) and "then 5 abdominal thrusts" not in a["written"], a["spoken"][:200]


@needs_pocket
def test_two_people_in_one_turn_hear_it_all():
    assert hears(last("mother choking, holding her baby"), WHOLE)


# ── routing ──

@needs_pocket
@pytest.mark.parametrize("said", ["choking agent exposure", "exposed to a choking agent, chlorine", "strangled, choked by her husband", "he was choked out", "put in a chokehold",
                                  "choking on blood", "choking on his own vomit", "choking on secretions", "drowning, choking", "choking on water, pulled from the pool", "not choking",
                                  "choked on food yesterday, now a cough", "was choking, coughed it up, he's fine", "heimlich valve", "GSW to the neck, choking",
                                  "choking on smoke", "phosgene, choking and coughing", "what are choking hazards", "she's choking up, crying", "choking up blood", "swallowed bleach, can't breathe", "swallowed a coin", "swallowed pills, can't breathe", "gave him water and he choked, what now"])
def test_kept_off_the_card(said):
    assert CHOKING not in (last(said).get("card_ids") or []), said


@needs_pocket
def test_no_pulse_is_the_arrest_card_and_no_pulse_question_is_asked():
    assert last("choking, no pulse")["card_ids"] == [ARREST] and last("6 year old choking, no pulse")["card_ids"] == ["child_cardiac_arrest"]
    assert last("choking", "no pulse")["card_ids"] == [ARREST]
    for turns in (("choking, not breathing",), ("choking and unresponsive",), ("choking", "he's not breathing now"), ("choking", "he went unresponsive"), ("choking", "RR 4")):
        a = last(*turns)
        assert a["card_ids"] == [CHOKING] and ASK not in a["spoken"], turns
    for turns in (("choking", "it came out, he's still not breathing"), ("choking", "got it out", "not breathing"), ("choking on blood, not breathing",), ("not breathing",)):
        assert last(*turns)["spoken"].endswith(ASK), turns
    assert last("choking", "new patient, not breathing")["spoken"].endswith(ASK)


@needs_pocket
def test_what_next_and_the_failed_airway_tap():
    a = last("40 year old choking", "gave back blows, what next")
    assert a["card_ids"] == [CHOKING] and all(t in a["spoken"] for t in OVER_1)
    out, conv = chat("40 year old choking")
    t = next(ln["tap"] for ln in out[0]["lines"] if ln.get("tap"))
    assert out[0]["lines"][5]["text"] == L[6] and conv.tap(t["drug"], t["use"], t.get("route"))["spoken"] == last("40 year old choking", "can't ventilate")["spoken"]
    out, conv = chat("6 year old choking")
    a = conv.tap(t["drug"], t["use"])
    assert a["spoken"] == last("6 year old choking", "can't ventilate")["spoken"] and "child" in a["spoken"]
    a = last("choking", "can't ventilate")
    assert a["lane"] == "pocket" and a["spoken"].startswith("Failed airway") and last("choking, can't ventilate")["spoken"].startswith("Failed airway")


@needs_pocket
def test_with_others():
    assert last("bleeding out from the leg, choking on food")["card_ids"] == ["limb_bleeding", CHOKING]
    assert last("ate shrimp, throat swelling, choking")["card_ids"] == ["anaphylaxis"]
    a = last("80 kg, broken leg", "got another one here, infant choking")
    assert a["spoken"] == f"{rec.ASK_NEW} {' '.join(INFANT)}"
    a = last("infant, broken leg", "got another guy here, 40 year old choking")
    assert a["spoken"] == f"{rec.ASK_NEW} {' '.join(OVER_1)}"
    assert hears(last("infant choking", "new patient", "40 year old choking"), OVER_1)


# ── owner, 2026-12-24: pregnant, and unresponsive ──

@needs_pocket
@pytest.mark.parametrize("turns", [("pregnant, 36 weeks, choking",), ("she's pregnant", "choking"), ("8 months pregnant, choking on food",), ("choking", "she's pregnant", "what next"),
                                   ("30 year old, 34 weeks pregnant, choking",)])
def test_a_pregnant_patient_never_hears_abdominal_thrusts_as_a_step(turns):
    a = last(*turns)
    assert [ln["text"] for ln in a["lines"]] == HERS and a["spoken"].startswith(" ".join(HERS)), a["spoken"][:200]
    assert not any(t in a["written"] for t in (L[1], L[2], L[3])) and f"{L[0]}" in a["written"] and PREGNANT in a["written"]
    assert "Part 7: Adult Basic Life Support, section 10.3" in a["written"]


@needs_pocket
def test_not_pregnant_does_not_hear_her_line():
    for turns in (("choking",), ("40 year old choking",), ("infant choking",), ("40 year old woman, not pregnant, choking",), ("pregnant, choking", "new patient", "man choking")):
        assert PREGNANT not in last(*turns)["written"], turns


UNRESPONSIVE = ["he passed out", "he went limp", "he collapsed", "he's unresponsive", "unconscious", "lost consciousness", "he fainted", "he blacked out", "now he's out cold", "he won't wake up"]


@needs_pocket
@pytest.mark.parametrize("said", UNRESPONSIVE)
def test_once_unresponsive_it_starts_at_cpr(said):
    a = last("40 year old choking", said)
    assert a["card_ids"] == [CHOKING] and a["spoken"] == " ".join(DOWN), a["spoken"][:200]
    assert [ln["text"] for ln in a["lines"]] == OVER_1 and L[0] in a["written"]                      # the whole card is on the screen
    assert last("40 year old choking", said, "what next")["spoken"].startswith(" ".join(DOWN))


@needs_pocket
def test_unresponsive_in_the_same_turn_and_for_others():
    for said in ("choking and unresponsive", "choked on a hot dog, unconscious", "choking, passed out", "choking on food, not breathing, unresponsive"):
        a = last(said)
        assert a["spoken"] == " ".join(DOWN) and [ln["text"] for ln in a["lines"]] == WHOLE, said
    a = last("infant choking", "went limp")
    assert a["spoken"] == " ".join(DOWN) and [ln["text"] for ln in a["lines"]] == INFANT
    a = last("pregnant, choking", "she passed out")
    assert a["spoken"] == " ".join(DOWN) and [ln["text"] for ln in a["lines"]] == HERS
    a = last("80 kg, broken leg", "got another guy here, choking, unresponsive")
    assert a["spoken"] == f"{rec.ASK_NEW} {' '.join(DOWN)}"
    assert last("choking", "he passed out", "he's awake again, still choking")["spoken"].startswith(L[0])
    assert last("unresponsive", "new patient, choking")["spoken"].endswith(" ".join(WHOLE))


@pytest.mark.parametrize("said, want", [("he passed out", True), ("he almost passed out", None), ("his arm went limp", None), ("collapsed lung", None), ("lung collapsed", None),
                                        ("he collapsed", True), ("passed out, now awake", False), ("he's not unconscious", False), ("he didn't pass out", None), ("awake", False)])
def test_one_function_knows_the_words(said, want):
    assert r0.unresponsive(said) is want


@needs_pocket
def test_an_unclear_age_with_the_choking_card():
    out, conv = chat("pilot 7 years, choking")
    assert [ln["text"] for ln in out[0]["lines"]] == WHOLE                       # every line, and no question before it
    a = conv.tap(drug="failed airway", use="cannot ventilate")
    assert a["spoken"] == "Adult or child?" and conv.turn("adult")["lane"] == "pocket"
    assert [ln["text"] for ln in last("38 weeks, contractions, choking")["lines"]] == HERS
    assert [ln["text"] for ln in last("baby 5 days, choking")["lines"]] == INFANT

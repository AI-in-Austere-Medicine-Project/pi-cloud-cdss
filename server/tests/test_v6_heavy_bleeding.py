"""Owner, 2026-12-26 (added to the v6.0-beta.5 job). Any words that say the bleeding is bad, heavy, a lot, everywhere or won't stop are heavy
bleeding: the limb and junctional cards when no place is said, as "severe bleeding" gives, and the card for the place once it is said. Heavy
bleeding never goes to the guideline search first."""
from __future__ import annotations

import pytest

import v6_rule0 as r0
from test_v6_not_breathing import ARREST, needs_pocket
from test_v6_pulse_questions import chat

LIMB, JUNC, SHOCK = "limb_bleeding", "junctional_hemorrhage", "hemorrhagic_shock"
BOTH = [LIMB, JUNC]


def last(*turns):
    return chat(*turns)[0][-1]


def bleeding_cards(a):
    return {LIMB, JUNC, SHOCK} & set(a.get("card_ids") or [])


OWNERS = ["bleeding bad", "bad bleed", "lots of blood", "can't stop the bleeding", "bleeding everywhere", "losing a lot of blood"]
OTHERS = ["he's bleeding bad", "bleeding really bad", "bleeding pretty badly", "it's a bad bleed", "got a bad bleed here", "bad bleeding", "heavy bleeding", "bleeding heavy", "bleeding is heavy", "the bleeding is bad", "bleeding a lot",
          "he's bleeding a whole lot", "a lot of bleeding", "lots of bleeding", "tons of blood", "there's so much blood", "a ton of blood", "there's a lot of blood", "too much blood", "lost a lot of blood", "he's lost a lot of blood",
          "blood everywhere", "there's blood everywhere", "blood all over the place", "bleeding all over", "bleeding won't stop", "the bleeding wont stop", "won't stop bleeding", "bleeding is not stopping", "bleeding hasn't stopped",
          "can\u2019t stop the bleeding", "cant stop the bleeding", "cannot control the bleeding", "couldn't stop the bleed", "unable to control the bleeding", "can't get the bleeding under control", "can't get the bleeding to stop",
          "can't get it to stop bleeding", "bleeding uncontrolled", "bleeding out of control", "keeps bleeding", "bleeding like crazy", "massive blood loss", "heavy blood loss", "serious bleeding", "huge bleed", "bleeding nonstop",
          "blood is pouring out", "gushing blood", "blood gushing", "pool of blood", "covered in blood", "soaked in blood", "losing blood fast", "bleeding to death", "bleeding fast", "he bled a lot", "bleeding hard", "badly bleeding", "bleeding too much", "blood's everywhere", "the bleeding is getting worse", "bleeding through the dressing", "blood just keeps coming", "the blood won't stop", "lots of bright red blood", "lost 2 liters of blood",
          "bleeding bad, he stopped breathing for a bit but he's breathing now"]


@needs_pocket
@pytest.mark.parametrize("said", OWNERS + OTHERS)
def test_heavy_bleeding_in_any_words(said):
    assert set(BOTH) <= set(r0.life_threats(said)), said
    a = last(said)
    assert a["card_ids"][:2] == BOTH and a["spoken"] == "Hold pressure. Where is the bleeding?" and "Limb bleeding" in a["written"] and not a.get("screen"), said      # asked (owner, 2026-12-26)


@needs_pocket
@pytest.mark.parametrize("said", OWNERS)
def test_as_severe_bleeding_is(said):
    for before in ((), ("80 kg",), ("he's sick", "BP 120/80")):
        want, got = last(*before, "severe bleeding"), last(*before, said)
        assert (got["card_ids"], got["spoken"], got["written"]) == (want["card_ids"], want["spoken"], want["written"]), (before, said)
    assert last(f"{said}, what next")["card_ids"] == BOTH
    assert last(said, "what next")["card_ids"] == BOTH
    assert last(said, "no pulse")["spoken"] == "Traumatic arrest? Say yes or no."
    assert last("80 kg, no pulse, " + said)["card_ids"][-1] == "traumatic_arrest"


@needs_pocket
@pytest.mark.parametrize("said, card", [
    ("bleeding bad from his leg", [LIMB]), ("bad bleed on the left arm", [LIMB]), ("lots of blood from his thigh", [LIMB]), ("can't stop the bleeding in his groin", [JUNC]), ("bleeding from his leg real bad", [LIMB]),
    ("losing a lot of blood from the neck", [JUNC]), ("bleeding bad from the belly", [SHOCK]), ("nosebleed, and his leg is bleeding bad", [LIMB]), ("bleeding bad, BP 80/40", [SHOCK])])
def test_the_place_in_the_same_turn(said, card):
    assert last(said)["card_ids"] == card, said


# ── the place in the next turn ──

@needs_pocket
@pytest.mark.parametrize("start", OWNERS + ["severe bleeding", "bleeding out"])
def test_the_place_in_the_next_turn(start):
    for said, card in (("his leg", LIMB), ("left arm", LIMB), ("the groin", JUNC)):
        a = last(start, said)
        assert a["card_ids"] == [card] and a["lane"] == "card", (start, said)
        assert last("80 kg", start, said, "what next")["card_ids"] == [card]


@needs_pocket
@pytest.mark.parametrize("said, card", [
    ("leg", [LIMB]), ("Left leg.", [LIMB]), ("it's his right thigh", [LIMB]), ("from the arm", [LIMB]), ("both legs", [LIMB]), ("upper arm", [LIMB]), ("it's coming from his leg", [LIMB]), ("groin", [JUNC]), ("right armpit", [JUNC]),
    ("his neck", [JUNC]), ("leg and groin", BOTH), ("gunshot to the leg", [LIMB]), ("his chest", [SHOCK]), ("the abdomen", [SHOCK]), ("his scalp", []),("shoulder", BOTH), ("left leg, what next", [LIMB])])
def test_places(said, card):
    assert last("bleeding bad", said)["card_ids"] == card, said


@needs_pocket
def test_the_place_is_kept_and_only_while_it_is_not_known():
    assert last("bleeding bad", "his leg", "can't stop the bleeding")["card_ids"] == [LIMB]
    assert last("bleeding bad", "tourniquet is on", "his leg")["card_ids"] == [LIMB]
    assert not bleeding_cards(last("his leg"))
    assert not bleeding_cards(last("bleeding bad", "bleeding stopped", "his leg"))
    assert not bleeding_cards(last("bleeding bad", "new patient", "his leg"))
    assert not bleeding_cards(last("80 kg, no pulse", "his leg"))
    assert last("bleeding bad", "what drugs do we have for leg pain").get("card_ids") != [LIMB]
    assert last("bleeding bad", "80 kg", "TXA dose")["lane"] == "pocket"


@needs_pocket
def test_still_bleeding_keeps_its_own_line():
    for said in ("still bleeding bad", "tourniquet on, still bleeding a lot"):
        a = last("bleeding bad from his leg", said)
        assert a["card_ids"] == [LIMB] and a["spoken"].startswith("Still bleeding: tighten the tourniquet"), said


# ── not heavy bleeding ──

@needs_pocket
@pytest.mark.parametrize("said", [
    "nosebleed", "bleeding gums", "bleeding stopped", "no bleeding", "bad nosebleed", "nosebleed won't stop", "gums bleeding a lot", "gums are bleeding bad", "not bleeding", "not bleeding bad", "no heavy bleeding", "not a lot of blood",
    "there isn't a lot of blood", "bleeding isn't bad", "bleeding is not bad", "was bleeding bad, stopped now", "bleeding bad but it's stopped", "the bad bleeding has stopped", "bleeding a little", "minor bleeding", "blood pressure is bad",
    "bad blood pressure", "a lot of blood pressure problems", "blood sugar is bad", "need lots of blood", "give a lot of blood", "gave him a lot of blood", "lots of blood in his urine", "coughing up a lot of blood", "vomiting lots of blood",
    "a lot of blood in his stool", "history of heavy bleeding", "risk of heavy bleeding", "heavy period", "bad brain bleed", "no longer bleeding", "bleeding is controlled", "bleeding time", "bad headache", "on blood thinners, bad headache",
    "didn't lose a lot of blood", "denies heavy bleeding", "is the bleeding bad", "bleeding slowed a lot", "bled a lot yesterday, fine now", "he had lots of blood drawn", "lots of blood work", "bleeding stopped but lots of pain"])
def test_not_heavy_bleeding(said):
    assert not {LIMB, JUNC, SHOCK} & set(r0.life_threats(said)), said
    assert not bleeding_cards(last("80 kg", said)), said


@needs_pocket
def test_a_dose_asked_for_is_still_the_dose():
    assert last("80 kg", "TXA dose for heavy bleeding")["lane"] == "pocket"
    assert last("80 kg", "TXA for a bad bleed")["card_ids"] == BOTH         # no dose asked for: the card, with its TXA button

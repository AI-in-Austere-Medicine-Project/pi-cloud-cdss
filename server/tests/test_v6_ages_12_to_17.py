"""Owner, 2026-12-25. Ages 12 to 17 in cardiac arrest: the adult card, with Pocket's weight-based child dose, by voice and by button (SMOG
FY26 p.64 sends adolescents to adult CPR; AHA 2025 Part 8 covers pediatric patients up to 18). Calcium stays "No signed dose" for them.
"Mother of a 6 year old, no pulse" does not say who has no pulse: "Adult or child?" is asked."""
from __future__ import annotations

import pytest

import v6_ages
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, needs_pocket
from test_v6_pulse_questions import chat

CHILD = "child_cardiac_arrest"
WORDS = {12: "twelve", 14: "fourteen", 17: "seventeen"}
DRUGS = {"epinephrine": ("epi", "Epinephrine, Cardiac Arrest, eye vee"), "amiodarone": ("amiodarone", "Amiodarone, Cardiac Arrest V-Fib or Pulseless V-tach, eye vee"),
         "lidocaine": ("lidocaine", "Lidocaine, V-Fib or pVT Arrest"), "magnesium sulfate": ("magnesium", "Magnesium sulfate, V-Fib or pVtach, eye vee")}


def last(*turns):
    return chat(*turns)[0][-1]


def _tap(drug):
    t = next(ln["tap"] for ln in r0.card_lines(r0.load_card(ARREST)) if (ln.get("tap") or {}).get("drug") == drug)
    return {k: t[k] for k in ("drug", "use", "route") if k in t}


@needs_pocket
@pytest.mark.parametrize("years", [12, 14, 17])
@pytest.mark.parametrize("drug", DRUGS)
def test_the_adult_card_and_the_childs_dose(years, drug):
    say, want = DRUGS[drug]
    who = f"{years} year old, 50 kg"
    out, conv = chat(f"{who}, no pulse")
    assert out[0]["card_ids"] == [ARREST]
    by_button = conv.tap(**_tap(drug))["spoken"]
    by_voice, one_turn = last(f"{who}, no pulse", f"{say} dose")["spoken"], last(f"{who}, no pulse, {say} dose")["spoken"]
    assert by_button == by_voice == one_turn
    assert by_button.startswith(want) and by_button.endswith(f"child, {WORDS[years]} years, fifty kilos. Confirm?"), by_button


@needs_pocket
def test_the_dose_is_by_weight():
    for kg, dose in ((50, "zero point five"), (80, "zero point eight")):
        out, conv = chat(f"14 year old, {kg} kg, no pulse")
        conv.tap(**_tap("epinephrine"))
        assert conv.turn("confirm")["spoken"].startswith(f"Epinephrine {dose} milligrams")
    assert last("14 year old, no pulse", "epi dose")["spoken"] == "Weight?"


@needs_pocket
def test_calcium_has_no_signed_dose_at_this_age():
    want = "No signed dose of calcium chloride for a child."
    out, conv = chat("14 year old, 50 kg, no pulse")
    assert conv.tap(**_tap("calcium chloride"))["spoken"] == want
    assert last("14 year old, 50 kg, no pulse", "calcium chloride dose")["spoken"] == want


@needs_pocket
def test_the_edges():
    assert last("11 year old, no pulse")["card_ids"] == [CHILD] and last("12 year old, no pulse")["card_ids"] == [ARREST]
    out, conv = chat("18 year old, 80 kg, no pulse")
    a = conv.tap(**_tap("epinephrine"))
    assert out[0]["card_ids"] == [ARREST] and "child" not in a["spoken"]
    assert conv.turn("confirm")["spoken"].startswith("Epinephrine one milligram")


# ── someone's mother ──

WHOSE = ["mother of a 6 year old", "father of a 6 year old", "mom of a 6yo", "6 year old's mother", "the mother of my 6 year old patient", "dad of a second grader", "mother of a child", "parent of an 8 month old",
         "the kid's father", "a 6 year old's dad", "grandmother of a six year old", "mother of a boy who is 6"]


@needs_pocket
@pytest.mark.parametrize("said", WHOSE)
def test_whose_arrest_it_is_is_asked(said):
    assert v6_ages.read(said).unclear and v6_ages.read(said).years is None
    out, conv = chat(f"{said}, no pulse")
    assert out[0]["spoken"] == "Adult or child?" and conv.record.age_years is None and not conv.record.patient.is_child, out[0]["spoken"][:80]
    assert last(f"{said}, no pulse", "adult")["card_ids"] == [ARREST] and last(f"{said}, no pulse", "the mother")["card_ids"] == [ARREST]
    assert last(f"{said}, no pulse", "child")["card_ids"] == [CHILD] and last(f"{said}, no pulse", "he's 6")["card_ids"] == [CHILD]


@needs_pocket
def test_when_it_is_said_it_is_not_asked():
    assert last("mother of a 6 year old, she's 30, no pulse")["card_ids"] == [ARREST]
    assert last("woman, mother of a 6 year old, no pulse")["card_ids"] == [ARREST]
    assert last("6 year old, mother says no pulse")["card_ids"] == [CHILD]
    assert last("6 year old, his mother is here, no pulse")["card_ids"] == [CHILD]
    assert last("mother of two, no pulse")["card_ids"] == [ARREST]
    _, conv = chat("80 kg, mother of a 6 year old, chest pain")
    assert conv.record.weight_kg == 80 and not conv.record.patient.is_child

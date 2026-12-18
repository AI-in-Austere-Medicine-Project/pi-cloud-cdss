"""Row 3b-5: rule 0 wired to the signed cards and Pocket's failed-airway steps; the vent cards' line (C5).

V6_PLAN.md section 2 ("A ventilator question goes to the signed vent cards (C5). The model never states a
ventilator setting. A ventilator question with no matching signed card says so and gives no settings; it
is never answered by the model.") and section 2a. The vent cards are signed (owner, 2026-08-22; ruling,
2026-12-11). Their alarm (troubleshooting) and device cards are not signed, so those questions get the
"no matching card" line.

    cd server && ./run_unit_tests.sh
"""
import pathlib
import re
import sys

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

import v6_rule0 as r0  # noqa: E402
import vent_module as vm  # noqa: E402
import pocket_web as pw  # noqa: E402


def _no_model(_):
    raise AssertionError("the model was reached")


def _served(text, pocket=None):
    return r0.first(text, pocket=pocket, then=_no_model)


# ── vent questions with a signed card ───────────────────────────────────────

@pytest.mark.parametrize("text, card_id", [
    ("vent settings for a TBI patient", "tbi"),
    ("ventilator settings for DKA", "metabolic_acidosis"),
    ("intubated asthmatic, what vent settings", "obstructive"),
    ("on the vent with blast lung, what PEEP", "chest_trauma"),
    ("ARDS on the ventilator, lung protective settings", "lung_protective_baseline"),
])
def test_a_vent_question_gets_its_signed_vent_card_word_for_word(text, card_id):
    a = _served(text)
    card = vm.PHYSIOLOGY[card_id]
    s = card["initial_settings"]
    assert a["label"] == "Signed" and a["lane"] == "vent"
    assert a["card_ids"] == [card_id] and a["model_called"] is False and a["summary"] is None
    texts = [ln["text"] for ln in a["lines"]]
    assert texts[0] == f"Mode: {s['mode']}"
    assert f"Rate: {s['rate_strategy']}" in texts
    assert f"PEEP: {s['peep']}" in texts
    assert f"FiO2: {s['fio2']}" in texts
    for key in ("titrate_on", "watch_for", "evac_if"):
        for item in card[key]:
            assert item in texts
    assert texts[-1] == card["escape_hatch"]
    assert a["spoken"] == " ".join(texts)


def test_a_vent_card_is_never_summarised_its_tldr_is_not_read():
    a = _served("vent settings for a TBI patient")
    tldr = vm.PHYSIOLOGY["tbi"]["tldr"]
    assert tldr not in a["spoken"] and tldr not in a["written"]


def test_a_vent_card_shows_its_signature_and_references():
    a = _served("ventilator settings for DKA")
    card = vm.PHYSIOLOGY["metabolic_acidosis"]
    assert card["review_date"] in a["written"]
    for ref in card["references"]:
        assert ref in a["written"]


def test_the_tidal_volume_is_per_kilo_when_the_turn_gives_no_height_or_weight():
    a = _served("vent settings for a TBI patient")
    vt = [ln["text"] for ln in a["lines"] if ln["text"].startswith("VT:")]
    assert vt == ["VT: 6 mL/kg IBW — state height and sex, or weight, for millilitres"]


# ── vent questions with no signed card ──────────────────────────────────────

@pytest.mark.parametrize("text", [
    "vent is alarming high pressure, patient desatting",           # alarm cards: not signed
    "how do I set up the Hamilton T1 ventilator",                  # device cards: not signed
    "what PEEP for a burn patient on the vent",                    # no physiology card matches
    "ventilated patient, plateau pressure is 34, what do I change",
    "on the vent with ARDS, alarming and desatting",               # an alarm is not a settings question
])
def test_a_vent_question_with_no_signed_card_says_so_and_gives_no_settings(text):
    a = _served(text)
    assert a["spoken"] == r0.NO_VENT_CARD and a["written"] == r0.NO_VENT_CARD
    assert a["lane"] == "vent" and a["label"] is None and a["model_called"] is False
    assert not re.search(r"\d", a["spoken"])


def test_the_no_matching_card_line():
    assert r0.NO_VENT_CARD == "Ventilator: no signed card matches this question. No settings are given."


def test_a_settings_question_with_no_physiology_asks_which_and_gives_no_settings():
    a = _served("what vent settings should I use")
    titles = [c["title"] for c in vm.PHYSIOLOGY.values() if vm.card_is_servable(c, "physiology")[0]]
    assert a["spoken"] == "Which physiology? " + " / ".join(titles) + "."
    assert a["lane"] == "vent" and a["label"] is None and a["model_called"] is False
    assert a["card_ids"] == []


# ── not vent questions: they go on ──────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "can I give ketamine to a ventilated TBI patient",
    "chest tube placement steps",
    "zoll defibrillator pad placement",
    "normal respiratory rate for a 4 year old",
    "albuterol for asthma",
    "vented chest seal for a sucking chest wound",
    "intubated patient needs sedation, what do we have",
])
def test_not_a_vent_question(text):
    assert r0.ventilator(text) is None
    assert r0.first(text, pocket=None, then=lambda t: ("then", t)) == ("then", text)


# ── order ───────────────────────────────────────────────────────────────────

def test_a_life_threat_wins_over_the_vent():
    a = _served("patient on the vent, high peak pressures, absent breath sounds on the left, hypotensive")
    assert a["threats"] == ["tension_pneumothorax"]
    assert a["lane"] == "card" and a["card_ids"] == [r0.load_card("tension_pneumothorax")["id"]]


def test_the_vent_is_checked_after_rule_0_and_before_everything_else():
    seen = []
    r0.first("vent settings for a TBI patient", pocket=None, then=seen.append)
    assert seen == []


# ── Pocket's failed-airway steps, from the pinned checkout ──────────────────

needs_pocket = pytest.mark.skipif(not (pw.checkout_dir() / ".git").exists(), reason="Pocket is not installed")

STEP1 = "Failed airway. Can you mask ventilate? Say yes or no."   # Pocket #96 (owner, 2026-12-18): the question first
YES1 = ("Step one of three. Improve position, video laryngoscope, gum elastic bougie change blade/operator.")


@needs_pocket
def test_the_pinned_pocket_serves_the_failed_airway_steps():
    pocket = r0.pinned_pocket()
    assert pocket is not None
    a = _served("Help me do a cric", pocket)
    assert a["lane"] == "pocket" and a["label"] == "Signed" and a["spoken"] == STEP1


@needs_pocket
def test_the_pinned_pocket_keeps_its_session_across_turns():
    """One session: the question is answered, and the steps walk on, when the same Pocket is told so."""
    pocket = r0.pinned_pocket()
    _served("Help me do a cric", pocket)
    assert pocket("yes")["spoken"].startswith("Step one of three.")
    assert pocket("next")["spoken"].startswith("Step two of three.")


def test_no_pinned_pocket_means_none_and_the_fixed_line(tmp_path, monkeypatch):
    monkeypatch.setenv("POCKET_HOME", str(tmp_path))
    assert r0.pinned_pocket() is None
    a = _served("Help me do a cric", None)
    assert a["spoken"] == "Failed airway: Pocket's signed steps are not available."
    assert a["model_called"] is False

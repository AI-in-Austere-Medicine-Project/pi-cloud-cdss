"""The owner's rulings of 2026-12-13 after #269 and #270.

1. Product statement P6, last line: "The number check and the arithmetic rule apply to the summary and to
   the screen. The repetition limit applies to the summary."
2. "Test 46 and ventilator problems with no signed card: send them to the model lane, source shown, no
   setting ever given."
3. "Spoken form of a signed card: the signed text is unchanged on screen. The voice pauses at each line
   break and says units as words, by the same rules Pocket uses. No punctuation is added to the signed
   text."
4. "The no-card line stands as working wording until I hear it."

    cd server && ./run_unit_tests.sh
"""
import pathlib
import re
import sys

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
ROOT = SERVER.parent
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

import v6_rule0 as r0  # noqa: E402
import v6_spoken as sp  # noqa: E402
import v6_vent_check as vc  # noqa: E402
import vent_module as vm  # noqa: E402
import pocket_web as pw  # noqa: E402

PLAN = (ROOT / "docs" / "V6_PLAN.md").read_text(encoding="utf-8")
RULES = (ROOT / "docs" / "V6_CHECK_RULES.md").read_text(encoding="utf-8")


def _flat(s):
    return " ".join(s.split())


def _section(doc, heading):
    m = re.search(rf"^#+ {re.escape(heading)}.*?(?=^#+ )", doc, re.S | re.M)
    assert m, heading
    return _flat(m.group(0))


# ── 1. the product statement ────────────────────────────────────────────────

def test_p6_last_line_is_amended():
    p6 = _section(PLAN, "P6.")
    assert p6.rstrip().endswith("The number check and the arithmetic rule apply to the summary and to the "
                                "screen. The repetition limit applies to the summary.")
    assert "repetition limit apply to the summary and to the screen" not in PLAN


# ── 2. ventilator problems go to the model lane ─────────────────────────────

@pytest.mark.parametrize("text", [
    "I am taking care of a vent patient. He is fighting (bucking) tube",       # flagged test 46
    "vent is alarming high pressure, patient desatting",
    "on the vent with ARDS, alarming and desatting",
    "the hamilton is alarming low pressure",
])
def test_a_ventilator_problem_with_no_signed_card_goes_to_the_model_lane(text):
    assert r0.ventilator(text) is None
    assert r0.first(text, pocket=None, then=lambda t: ("model lane", t)) == ("model lane", text)


@pytest.mark.parametrize("text", [
    "how do I set up the Hamilton T1 ventilator",
    "what PEEP for a burn patient on the vent",
])
def test_a_ventilator_question_that_is_not_a_problem_keeps_the_no_card_line(text):
    assert r0.first(text, pocket=None, then=lambda t: None)["spoken"] == r0.NO_VENT_CARD


def test_the_no_card_line_is_still_working_wording():
    assert r0.NO_VENT_CARD == "Ventilator: no signed card matches this question. No settings are given."
    assert "working wording" in _flat(PLAN[PLAN.index("**A ventilator question goes to the signed vent cards"):][:1200])


def test_the_plan_records_the_ruling():
    c5 = _flat(PLAN[PLAN.index("**A ventilator question goes to the signed vent cards"):][:1200])
    assert "owner, 2026-12-13" in c5 and "model lane" in c5 and "5.11" in c5


@pytest.mark.parametrize("sentence", [
    "Set PEEP to 10.",
    "Increase the tidal volume to 8 mL/kg.",
    "Turn the FiO2 up to 100%.",
    "Drop the rate on the vent to 10.",
    "Keep plateau pressure under 30 cmH2O.",
    "Set the I:E ratio to 1:4.",
    "Start at a respiratory rate of 12 on the ventilator.",
    "Lower the PEEP to five.",
    "Switch the vent to pressure control.",
])
def test_a_model_sentence_that_states_a_ventilator_setting_is_removed(sentence):
    assert vc.states_a_vent_setting(sentence)


@pytest.mark.parametrize("sentence", [
    "Disconnect the patient from the vent and bag them.",
    "Check for displacement, obstruction, pneumothorax and equipment failure.",
    "Consider more sedation and analgesia if the patient is fighting the vent.",
    "His respiratory rate is 28 and SpO2 is 88%.",
    "Check the PEEP valve is attached.",
])
def test_a_model_sentence_with_no_ventilator_setting_stays(sentence):
    assert not vc.states_a_vent_setting(sentence)


def test_the_rules_record_the_ventilator_setting_rule():
    rule = _section(RULES, "5.11")
    assert "owner, 2026-12-13" in rule and "ventilator setting" in rule and "no marker" in rule


# ── 3. the spoken form of a signed card ─────────────────────────────────────

@pytest.mark.parametrize("signed, said", [
    ("PEEP: 5", "PEEP: five."),
    ("Mode: Volume control (PRVC)", "Mode: Volume control (PRVC)."),
    ("Epinephrine IM now. Tap for the dose.", "Epinephrine eye em now. Tap for the dose."),
    ("EtCO2 35-40 (normocapnia) — the core rule", "EtCO2 thirty-five to forty (normocapnia) — the core rule."),
    ("SpO2 >= 94% — never tolerate hypoxia", "SpO2 >= ninety-four percent — never tolerate hypoxia."),
    ("Oxygen at 2 L/min", "Oxygen at two litres per minute."),
])
def test_a_signed_line_is_said_by_pockets_rules_with_a_pause_at_its_end(signed, said):
    assert sp.say_line(signed) == said


def test_a_card_is_shown_as_signed_and_said_line_by_line():
    a = r0.first("vent settings for a TBI patient", pocket=None, then=lambda _: None)
    card = vm.PHYSIOLOGY["tbi"]
    assert f"PEEP: {card['initial_settings']['peep']}" in [ln["text"] for ln in a["lines"]]   # unchanged
    assert f"PEEP: {card['initial_settings']['peep']}\n" in a["written"] + "\n"
    assert a["spoken"] == " ".join(sp.say_line(ln["text"]) for ln in a["lines"])
    assert "PEEP: five." in a["spoken"]


def test_a_life_threat_card_is_said_the_same_way():
    a = r0.first("patient with severe anaphylaxis hives throat swelling BP dropping", pocket=None,
                 then=lambda _: None)
    assert a["spoken"] == " ".join(sp.say_line(ln["text"]) for ln in a["lines"])
    assert all(ln["text"] in a["written"] for ln in a["lines"])


def test_no_punctuation_is_added_to_the_signed_text():
    a = r0.first("vent settings for a TBI patient", pocket=None, then=lambda _: None)
    assert "Mode: Volume control (PRVC)\n" in a["written"]
    assert a["lines"][0]["text"] == "Mode: Volume control (PRVC)"


def test_the_rules_record_the_spoken_form():
    rule = _section(RULES, "6a.3")
    assert "owner, 2026-12-13" in rule
    assert "pauses at each line break" in rule and "units as words" in rule
    assert "No punctuation is added to the signed text" in rule
    assert "by a single character" not in rule


def _all_signed_lines():
    out = []
    for threat in r0.CARDS:
        out += [ln["text"] for ln in r0.card_lines(r0.load_card(threat))]
    for card in vm.PHYSIOLOGY.values():
        out += [ln["text"] for ln in r0.vent_lines(card)]
    return out


@pytest.mark.skipif(not (pw.checkout_dir() / ".git").exists(), reason="Pocket is not installed")
def test_the_rules_are_pockets_own_for_every_signed_line():
    """No drift: every signed line is said exactly as the pinned Pocket's words module says a step."""
    pw._import_pocket(pw.checkout_dir())
    from engine import words
    for line in _all_signed_lines():
        assert sp.say_line(line) == words.say_routes(words.say_step(line)), line

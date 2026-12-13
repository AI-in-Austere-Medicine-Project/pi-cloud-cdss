"""The owner's rulings of 2026-12-13, second set: spoken numbers, triggers, 5.11, a first-action line.

- "Any signed line whose number or unit the voice rules cannot say cleanly must fail its test, not be
  read as written." The rules are Pocket's (Pocket #90), copied in v6_spoken; a vent card line with "/",
  "+" or "=" between words is said by its own wording (server/v6_spoken_lines.json) once the owner signs
  it, and fails until then.
- "A bare "pressure alarm" asks "high or low?" and opens neither card. "Chest tube air leak" does not
  open the leak card. "Sudden" and "suddenly" both match."
- 5.11, shown on "give 100% oxygen" and "disconnect from the vent and bag the patient".
- "Until the vent cards are signed, propose one signed first-action line for a patient fighting the vent
  or a vent alarm, so that action never depends on the model lane."

    cd server && ./run_unit_tests.sh
"""
import json
import pathlib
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

SPOKEN_LINES = json.loads((SERVER / "v6_spoken_lines.json").read_text(encoding="utf-8"))["lines"]
FIRST_ACTION = SERVER / "v6_cards" / "vent_first_action.json"


# ── spoken numbers ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("signed, spoken", [
    ("large bore (14 gauge or larger) 3.25in/8cm catheter in the 4th or 5th intercostal space",
     "large bore (fourteen gauge or larger) three point two five inches or eight centimetres catheter in the "
     "fourth or fifth intercostal space."),
    ("SpO2 >= 94%", "SpO2 at least ninety-four percent."),
    ("VT: 6 mL/kg IBW", "VT: six millilitres per kilogram IBW."),
    ("Maintain SBP >= 110 mmHg", "Maintain SBP at least one hundred and ten millimetres of mercury."),
    ("contusion worsens over 24-48h", "contusion worsens over twenty-four to forty-eight hours."),
    ("Plateau > 30", "Plateau over thirty."),
    ("target I:E 1:4 or longer", "target I:E one to four or longer."),
])
def test_numbers_and_units_are_said_in_words_by_pockets_rules(signed, spoken):
    assert sp.say_line(signed) == spoken and sp.unsaid(spoken) == []


def _signed_lines():
    for threat in r0.CARDS:
        for ln in r0.card_lines(r0.load_card(threat)):
            yield pytest.param(ln["text"], id=f"{threat}:{ln['text'][:30]}")
    for card in vm.PHYSIOLOGY.values():
        for ln in r0.vent_lines(card):
            yield pytest.param(ln["text"], id=f"vent:{card['id']}:{ln['text'][:30]}")


@pytest.mark.parametrize("line", list(_signed_lines()))
def test_every_signed_card_line_is_said_cleanly(line):
    """Fails for a line the rules cannot say, until the owner signs its spoken wording."""
    entry = SPOKEN_LINES.get(line)
    if entry is not None:
        assert entry["signed"] is True, "spoken wording proposed, awaiting the owner's signature"
        assert sp.unsaid(entry["spoken"]) == []
    else:
        assert sp.unsaid(sp.say_line(line)) == []


def test_each_wording_is_for_a_signed_line_the_rules_cannot_say():
    lines = {p.values[0] for p in _signed_lines()}
    for line, entry in SPOKEN_LINES.items():
        assert line in lines and sp.unsaid(sp.say_line_by_rules(line))
        assert set(entry) == {"spoken", "signed", "why"} and entry["signed"] is False


def test_a_signed_wording_is_what_the_voice_says(monkeypatch):
    line = "Support MAP/SBP for cerebral perfusion"
    assert sp.say_line(line) == "Support MAP/SBP for cerebral perfusion."              # unsigned: as before
    monkeypatch.setitem(sp.SPOKEN_LINES, line, {**SPOKEN_LINES[line], "signed": True})
    assert sp.say_line(line) == SPOKEN_LINES[line]["spoken"] == "Support MAP and SBP for cerebral perfusion."


@pytest.mark.skipif(not (pw.checkout_dir() / ".git").exists(), reason="Pocket is not installed")
def test_the_rules_are_pockets_own_once_the_pin_has_them():
    pw._import_pocket(pw.checkout_dir())
    from engine import words
    if not hasattr(words, "unsaid"):
        pytest.skip("the pinned Pocket predates Pocket #90 (spoken numbers); this runs after the pin bump")
    for p in _signed_lines():
        line = p.values[0]
        assert sp.say_line_by_rules(line) == words.say_routes(words.say_step(line)), line


# ── triggers ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["pressure alarm on the vent", "the vent has a pressure alarm going off",
                                  "pressure alarm"])
def test_a_bare_pressure_alarm_asks_high_or_low_and_opens_neither_card(text):
    a = r0.first(text, pocket=None, then=lambda _: pytest.fail("went on to the model lane"))
    assert a["spoken"] == r0.HIGH_OR_LOW == "High or low pressure alarm?"
    assert a["card_ids"] == [] and a["lane"] == "vent" and a["model_called"] is False


@pytest.mark.parametrize("text", ["high pressure alarm on the vent", "low pressure alarm on the vent"])
def test_a_named_pressure_alarm_is_not_asked(text):
    assert r0.first(text, pocket=None, then=lambda t: ("model lane", t)) == ("model lane", text)


def test_pressure_alarm_is_not_a_high_pressure_card_word():
    hp = next(c for c in vm.TROUBLESHOOTING.values() if c["id"] == "high_pressure_alarm")
    assert "pressure alarm" not in hp["applies_when"]
    assert not vm._match_applies_when(hp, "low pressure alarm on the vent")


@pytest.mark.parametrize("text", ["chest tube air leak", "on the vent, chest tube has an air leak",
                                  "air leak from the chest tube, patient intubated"])
def test_a_chest_tube_air_leak_does_not_open_the_leak_card(text):
    leak = next(c for c in vm.TROUBLESHOOTING.values() if c["id"] == "low_pressure_leak")
    assert not vm._match_applies_when(leak, text)
    assert not vm.has_vent_context("chest tube air leak")


def test_a_circuit_leak_still_opens_the_leak_card():
    leak = next(c for c in vm.TROUBLESHOOTING.values() if c["id"] == "low_pressure_leak")
    assert vm._match_applies_when(leak, "the vent circuit has a leak")


@pytest.mark.parametrize("text", ["sudden desat on the vent", "suddenly desatting on the vent",
                                  "he suddenly got worse on the ventilator"])
def test_sudden_and_suddenly_both_match(text):
    sd = next(c for c in vm.TROUBLESHOOTING.values() if c["id"] == "sudden_decompensation")
    assert vm._match_applies_when(sd, text) and vm.looks_like_vent_trouble(text)


# ── 5.11 on the owner's two sentences ───────────────────────────────────────

@pytest.mark.parametrize("sentence, removed", [
    ("Give 100% oxygen.", False),                                 # oxygen, not a ventilator setting
    ("Disconnect from the vent and bag the patient.", False),     # an action, no setting
    ("Put him on 100% FiO2.", True),                              # the value before the setting's name
    ("Turn the FiO2 to 100%.", True),
])
def test_5_11_on_the_owners_sentences(sentence, removed):
    assert vc.states_a_vent_setting(sentence) is removed


# ── the first-action line for a ventilator problem ──────────────────────────

def test_the_first_action_line_is_proposed_and_not_signed():
    card = json.loads(FIRST_ACTION.read_text(encoding="utf-8"))
    assert card["signoff"] is False and card["reviewed_by"] is None
    assert [ln["text"] for ln in card["do_this"]] == [r0.FIRST_ACTION_PROPOSED]
    assert card["do_this"][0]["sources"]                       # quoted, checked word for word
    assert (ROOT / "docs" / "v6_card_packets" / "vent_first_action.md").exists()


def test_unsigned_it_is_never_served_and_the_problem_goes_to_the_model_lane():
    text = "I am taking care of a vent patient. He is fighting (bucking) tube"
    assert r0.first(text, pocket=None, then=lambda t: ("model lane", t)) == ("model lane", text)


def _signed(monkeypatch):
    card = json.loads(FIRST_ACTION.read_text(encoding="utf-8"))
    card.update(signoff=True, reviewed_by="Andrew Azelton (owner)", review_date="2026-12-13")
    real = r0.load_card
    monkeypatch.setattr(r0, "load_card", lambda t: card if t == "vent_first_action" else real(t))


@pytest.mark.parametrize("text", ["I am taking care of a vent patient. He is fighting (bucking) tube",
                                  "high pressure alarm on the vent", "suddenly desatting on the vent"])
def test_signed_it_comes_first_and_the_model_lane_follows(monkeypatch, text):
    _signed(monkeypatch)
    a = r0.first(text, pocket=None, then=lambda t: {"lane": "model", "text": t})
    assert a["label"] == "Signed" and a["card_ids"] == ["vent_first_action"]
    assert a["spoken"] == sp.say_line(r0.FIRST_ACTION_PROPOSED)
    assert a["after"] == {"lane": "model", "text": text}        # the line never waits on the model lane


def test_signed_it_does_not_answer_a_settings_question(monkeypatch):
    _signed(monkeypatch)
    assert r0.first("vent settings for a TBI patient", pocket=None, then=None)["card_ids"] == ["tbi"]

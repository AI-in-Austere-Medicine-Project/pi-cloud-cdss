"""The v6 limb bleeding card, signed by the owner's marks of 2026-12-12 (V6_PLAN.md section 2a, row 3b-1).

Pinned word for word: a changed line fails here, and the owner signs again. The card carries no dose
number; each tap names Pocket entries of its drug, which give the signed dose.

    cd server && ./run_unit_tests.sh
"""
import json
import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pocket_web as pw  # noqa: E402

CARD_FILE = pathlib.Path(__file__).resolve().parents[1] / "v6_cards" / "limb_bleeding.json"
CHECKOUT = pw.checkout_dir()

# (section, line, as signed)
SIGNED = [
    ('do_this', "Limb bleeding: put a limb tourniquet on, clearly above the bleeding site. If you cannot see where it is bleeding from, place it high and tight on the limb."),
    ('do_this', "Still bleeding: tighten the tourniquet, add a second tourniquet, or pack the wound with a hemostatic dressing."),
    ('do_this', "A wound a tourniquet cannot reach: pack it with a hemostatic dressing, hold direct pressure for at least 3 minutes, then put a pressure dressing over it."),
    ('do_this', "Dressing soaked through: reassess the wound. If it is fully packed, take the first dressing out and pack a second."),
    ('do_this', "Write down the time the tourniquet went on."),
    ('do_this', "Once the bleeding is controlled: replace a tourniquet placed over the uniform with one on the skin, 2-3 inches above the wound."),
    ('do_this', "Convert a tourniquet as soon as you can, and before 6 hours. Do not convert if the casualty is in shock, if you cannot watch the wound closely for bleeding, or if the tourniquet is on an amputated limb."),
    ('do_this', "A tourniquet on a crushed limb: follow the crush injury guidance before loosening it."),
    ('give', "Tranexamic acid: tap for the dose (Pocket EMS-210 to EMS-216, moderate to severe hemorrhage)."),
    ('watch', "Pulses and skin color below a pressure dressing."),
    ('watch', "Signs of shock: go to the hemorrhagic shock card."),
]

TAPS = {
    "Tranexamic acid: tap for the dose (Pocket EMS-210 to EMS-216, moderate to severe hemorrhage).": ('tranexamic acid', ['EMS-210', 'EMS-211', 'EMS-212', 'EMS-214', 'EMS-215', 'EMS-216']),
}


def _card():
    assert CARD_FILE.exists(), f"no card file at {CARD_FILE}"
    return json.loads(CARD_FILE.read_text(encoding="utf-8"))


def _lines(card):
    return [(sec, x) for sec in ("do_this", "give", "watch") for x in card.get(sec, [])]


def test_the_card_says_the_signed_lines_word_for_word():
    card = _card()
    assert [(sec, x["text"]) for sec, x in _lines(card)] == SIGNED


def test_the_card_is_signed_and_labelled():
    card = _card()
    assert card["id"] == "limb_bleeding" and card["label"] == "Signed"
    assert card["signoff"] is True
    assert card["reviewed_by"] == "Andrew Azelton (owner)" and card["review_date"] == "2026-12-12"


def test_no_line_carries_a_dose():
    for _, x in _lines(_card()):
        assert not re.search(r"\d+(\.\d+)?\s*(mg|mcg|µg|g|gram|ml|l|units?|iu|meq|mmol)\b|/\s*kg|per kg", x["text"], re.I), x["text"]


def test_every_line_has_a_quote_or_says_why_not():
    for _, x in _lines(_card()):
        assert x["sources"] or x.get("note"), x["text"]
        for s in x["sources"]:
            assert s["source"] and isinstance(s["page"], int) and s["quote"].strip()


def test_the_taps_are_as_signed():
    assert {x["text"]: (x["tap"]["drug"], x["tap"]["entries"]) for _, x in _lines(_card()) if "tap" in x} == TAPS


@pytest.mark.skipif(not (CHECKOUT / ".git").exists(),
                    reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")
def test_every_tap_names_pocket_entries_of_its_drug():
    bank = json.loads((pw.bank_dir() / "bank.json").read_text(encoding="utf-8"))
    entries = {e["ems_id"]: e["drug"].lower() for e in (bank["entries"] if isinstance(bank, dict) else bank)}
    for text, (drug, ids) in TAPS.items():
        for i in ids:
            assert entries.get(i) == drug, f"{text}: {i} is {entries.get(i)!r}, not {drug}"

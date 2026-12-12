"""The v6 active seizure card, signed by the owner's marks of 2026-12-12 (V6_PLAN.md section 2a, row 3b-3).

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

CARD_FILE = pathlib.Path(__file__).resolve().parents[1] / "v6_cards" / "active_seizure.json"
CHECKOUT = pw.checkout_dir()

# (section, line, as signed)
SIGNED = [
    ('do_this', "Protect the airway and give oxygen. Secure the airway if you need to."),
    ('do_this', "Give a benzodiazepine now: midazolam. With no IV, midazolam can go IM or IN. Tap for the dose."),
    ('do_this', "Check the blood glucose. Low glucose: dextrose, tap for the dose."),
    ('do_this', "Ketamine is used for refractory seizures."),
    ('do_this', "A seizure longer than 15 minutes, or seizures without waking between them, is status epilepticus: control the airway and evacuate."),
    ('watch', "Breathing after the benzodiazepine: be ready to assist ventilation."),
    ('watch', "A paralysed patient can still be seizing."),
]

TAPS = {
    "Give a benzodiazepine now: midazolam. With no IV, midazolam can go IM or IN. Tap for the dose.": ('midazolam', ['EMS-158', 'EMS-159', 'EMS-160', 'EMS-165', 'EMS-166', 'EMS-167']),
    "Check the blood glucose. Low glucose: dextrose, tap for the dose.": ('dextrose', ['EMS-050', 'EMS-051']),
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
    assert card["id"] == "active_seizure" and card["label"] == "Signed"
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

"""The v6 adult cardiac arrest card, signed by the owner's marks of 2026-12-21 (SMOG FY26 p.54, read as an image).

Pinned word for word: a changed line fails here, and the owner signs again. The card carries no dose number
and no interval; each tap names Pocket's signed adult entries of its drug, which give the dose and interval.
Page 54 has no text layer: each quote is on the owner's list of quotes confirmed by eye.

    cd server && ./run_unit_tests.sh
"""
import json
import pathlib
import re
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pocket_web as pw  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
CARD_FILE = HERE / "v6_cards" / "adult_cardiac_arrest.json"
CONFIRMED = HERE / "v6_signed_flowchart_confirmed.json"
CHECKOUT = pw.checkout_dir()
SMOG_FILE = "US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf"

SIGNED = [
    ('do_this', "Start CPR and attach the monitor or defibrillator."),
    ('do_this', "Shockable rhythm, VF or pulseless VT: shock, then 2 minutes of CPR. Get IV or IO access."),
    ('do_this', "Still shockable: shock, 2 minutes of CPR, and epinephrine, repeated. Tap for the dose and interval."),
    ('do_this', "Consider an advanced airway and capnography."),
    ('do_this', "Still shockable after that: shock, 2 minutes of CPR, and amiodarone. Tap for the dose."),
    ('do_this', "Or lidocaine in place of amiodarone. Tap for the dose."),
    ('do_this', "V-fib or pulseless V-tach: magnesium sulfate. Tap for the dose."),
    ('do_this', "Not shockable, asystole or PEA: epinephrine as soon as possible, repeated. Tap for the dose and interval. "
                "Then 2 minutes of CPR and IV or IO access."),
    ('do_this', "Check the rhythm every 2 minutes. If it becomes shockable, shock and go to the shockable lines."),
    ('do_this', "Treat the reversible causes, the Hs and Ts."),
    ('do_this', "Arrest with high potassium or a calcium channel blocker overdose: calcium chloride. Tap for the dose."),
    ('do_this', "Return of circulation, a pulse and blood pressure or a sudden lasting rise in end-tidal CO2: "
                "go to post-cardiac arrest care."),
    ('watch', "Good CPR: 100 to 120 compressions a minute, at least 2 inches deep, full recoil. Keep pauses under 10 "
              "seconds. Switch compressors every 2 minutes."),
    ('watch', "Do not over-ventilate. No advanced airway: 30 compressions to 2 breaths. With one: 1 breath every 6 "
              "seconds, without pausing compressions."),
    ('watch', "Watch CPR quality with end-tidal CO2, or arterial pressure if you have it."),
]

TAPS = {
    SIGNED[2][1]: ('epinephrine', ['EMS-073']),
    SIGNED[4][1]: ('amiodarone', ['EMS-011']),
    SIGNED[5][1]: ('lidocaine', ['EMS-139']),
    SIGNED[6][1]: ('magnesium sulfate', ['EMS-143']),
    SIGNED[7][1]: ('epinephrine', ['EMS-073']),
    SIGNED[10][1]: ('calcium chloride', ['EMS-030']),
}
FORMULARY = {SIGNED[6][1], SIGNED[10][1]}     # owner 2026-12-21: source is the signed EMS entry (p.54 does not name it)


def _card():
    assert CARD_FILE.exists(), f"no card file at {CARD_FILE}"
    return json.loads(CARD_FILE.read_text(encoding="utf-8"))


def _lines(card):
    return [(sec, x) for sec in ("do_this", "give", "watch") for x in card.get(sec, [])]


def test_the_card_says_the_signed_lines_word_for_word():
    assert [(sec, x["text"]) for sec, x in _lines(_card())] == SIGNED


def test_the_card_is_signed_and_labelled():
    card = _card()
    assert card["id"] == "adult_cardiac_arrest" and card["label"] == "Signed" and card["title"] == "Adult cardiac arrest"
    assert card["signoff"] is True
    assert card["reviewed_by"] == "Andrew Azelton (owner)" and card["review_date"] == "2026-12-21"


def test_no_line_carries_a_dose_or_a_drug_interval():
    for _, x in _lines(_card()):
        assert not re.search(r"\d+(\.\d+)?\s*(mg|mcg|µg|g|gram|ml|l|units?|iu|meq|mmol|j|joules?)\b|/\s*kg|per kg", x["text"], re.I), x["text"]
        if "tap" in x:
            assert not re.search(r"\d", x["text"]) or x["text"] in (SIGNED[4][1], SIGNED[7][1]), x["text"]   # "2 minutes of CPR" only
            assert not re.search(r"every \d|\bq\s*\d|3 to 5", x["text"]), x["text"]


def test_every_line_has_a_quote_or_says_why_not():
    for _, x in _lines(_card()):
        assert x["sources"] or x.get("note"), x["text"]
        for s in x["sources"]:
            assert s["source"] and s["page"] == 54 and s["quote"].strip()


def test_the_formulary_lines_cite_the_signed_ems_entry():
    for _, x in _lines(_card()):
        if x["text"] in FORMULARY:
            assert x["sources"] == [] and "signed EMS" in x["note"], x["text"]


def test_the_taps_are_as_signed():
    assert {x["text"]: (x["tap"]["drug"], x["tap"]["entries"]) for _, x in _lines(_card()) if "tap" in x} == TAPS


def test_every_p54_quote_is_confirmed_by_eye_in_the_owners_name():
    """p.54 is an image page: the build's word-for-word check cannot read it, so each quote is on the owner's list."""
    ok = {(c["where"], c["quote"], c["file"]): c for c in json.loads(CONFIRMED.read_text())["confirmed"]}
    card = _card()
    n = 0
    for sec in ("do_this", "watch"):
        for i, x in enumerate(card[sec]):
            for s in x["sources"]:
                c = ok.get((f"adult_cardiac_arrest.json/{sec}[{i}]", s["quote"], SMOG_FILE))
                assert c, (sec, i, s["quote"])
                assert c["page"] == 54 and c["confirmed_by"] == "owner" and c["on"] == "2026-12-21"
                n += 1
    assert n == 13


@pytest.mark.skipif(not (CHECKOUT / ".git").exists(),
                    reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")
def test_every_tap_names_pocket_adult_entries_of_its_drug():
    bank = json.loads((pw.bank_dir() / "bank.json").read_text(encoding="utf-8"))
    entries = {e["ems_id"]: e for e in (bank["entries"] if isinstance(bank, dict) else bank)}
    for text, (drug, ids) in TAPS.items():
        for i in ids:
            assert entries[i]["drug"].lower() == drug and entries[i]["population"] == "adult" and entries[i]["signoff"] is True, (text, i)

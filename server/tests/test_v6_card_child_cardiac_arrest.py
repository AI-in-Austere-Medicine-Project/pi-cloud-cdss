"""The child cardiac arrest card and the newborn's line (owner's answers, 2026-12-23), from the packet
docs/v6_card_packets/child_cardiac_arrest.md: SMOG FY26 p.64, a picture page. The owner's merge of this card's PR signs it and
confirms its quotes by eye. Pinned word for word: a changed line fails here, and the owner signs again. No dose, no shock
energy, no drug interval: each tap gives Pocket's signed child entry."""
from __future__ import annotations

import json
import pathlib
import re

import pytest

import pocket_web as pw
import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat

HERE = pathlib.Path(__file__).resolve().parents[1]
CHILD = "child_cardiac_arrest"
CARD_FILE = HERE / "v6_cards" / "child_cardiac_arrest.json"
SMOG_FILE = "US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf"
DO = [
    "Start CPR and attach the monitor or defibrillator.",
    "Compress 100 to 120 a minute. Depth about 2 inches in a child, about 1 and a half inches in an infant. Let the chest recoil.",
    "No advanced airway: one rescuer, 30 compressions to 2 breaths. Two or more rescuers, 15 to 2.",
    "Shockable rhythm, VF or pulseless VT: shock, then 2 minutes of CPR. Get IV or IO access.",
    "Still shockable: shock, 2 minutes of CPR, and epinephrine, repeated. Tap for the dose and interval.",
    "Consider an advanced airway and capnography.",
    "Advanced airway in: do not stop compressions. One breath every 2 to 3 seconds.",
    "Still shockable after that: shock, 2 minutes of CPR, and amiodarone. Tap for the dose.",
    "Or lidocaine in place of amiodarone. Tap for the dose.",
    "V-fib or pulseless V-tach: magnesium sulfate. Tap for the dose.",
    "Not shockable, asystole or PEA: epinephrine as soon as possible, repeated. Tap for the dose and interval. Then 2 minutes of CPR and IV or IO access.",
    "Check the rhythm every 2 minutes. If it becomes shockable, shock and go to the shockable lines.",
    "Treat the reversible causes, the Hs and Ts.",
    "Return of circulation: a pulse and blood pressure, or a sudden lasting rise in end-tidal CO2.",
]
WATCH = [
    "Keep pauses in compressions under 10 seconds.",
    "Do not over-ventilate. Each breath about 1 second, just enough for the chest to begin to rise.",
    "Change the compressor every 2 minutes.",
    "Watch CPR quality with end-tidal CO2, or arterial pressure if you have it.",
]
NEWBORN = "Newborn: start CPR, 90 compressions and 30 breaths a minute."
SPOKEN = " ".join(DO + WATCH)
TAPS = {DO[4]: ("epinephrine", ["EMS-081"]), DO[7]: ("amiodarone", ["EMS-014"]), DO[8]: ("lidocaine", ["EMS-142"]),
        DO[9]: ("magnesium sulfate", ["EMS-148"]), DO[10]: ("epinephrine", ["EMS-081"])}


def last(*turns):
    return chat(*turns)[0][-1]


def is_child_card(a):
    return a["card_ids"] == [CHILD] and [ln["text"] for ln in a["lines"]] == DO + WATCH and NEWBORN not in a["written"]


def is_newborn_line(a):
    return a["card_ids"] == [CHILD] and [ln["text"] for ln in a["lines"]] == [NEWBORN] and a["taps"] == [] \
        and a["spoken"].endswith(NEWBORN) and not any(t in a["spoken"] or t in a["written"] for t in DO + WATCH)


# ── the card, as signed ──────────────────────────────────────────────────────

def _card():
    return json.loads(CARD_FILE.read_text(encoding="utf-8"))


def test_the_card_says_the_packets_lines_word_for_word():
    c = _card()
    assert [x["text"] for x in c["do_this"] if not x.get("only_for")] == DO and [x["text"] for x in c["watch"]] == WATCH
    assert [(x["text"], x["only_for"]) for x in c["do_this"] if x.get("only_for")] == [(NEWBORN, "newborn")]
    assert (c["id"], c["title"], c["label"], c["signoff"]) == (CHILD, "Child cardiac arrest", "Signed", True)
    packet = (HERE.parent / "docs" / "v6_card_packets" / "child_cardiac_arrest.md").read_text(encoding="utf-8")
    for t in DO + WATCH + [NEWBORN]:
        assert f"**{t}**" in packet, t


def test_no_dose_no_energy_no_interval():
    for x in _card()["do_this"] + _card()["watch"]:
        assert not re.search(r"\d+(\.\d+)?\s*(mg|mcg|g|ml|units?|meq|j|joules?)\b|/\s*kg|per kg", x["text"], re.I), x["text"]
        if x.get("tap"):
            assert not re.search(r"\d", x["text"].replace("2 minutes of CPR", "")), x["text"]


def test_every_quote_is_on_its_page_and_p64s_are_on_the_by_eye_list():
    by_eye = {(c["where"], c["quote"], c["file"], c["page"]) for c in json.loads((HERE / "v6_signed_flowchart_confirmed.json").read_text())["confirmed"]}
    n = 0
    for sec in ("do_this", "watch"):
        for i, x in enumerate(_card()[sec]):
            assert x["sources"] or "signed EMS" in x["note"], x["text"]
            for s in x["sources"]:
                assert s["page"] == (72 if x.get("only_for") else 64)
                if s["page"] == 64:
                    assert (f"child_cardiac_arrest.json/{sec}[{i}]", s["quote"], SMOG_FILE, 64) in by_eye, x["text"]
                    n += 1
    assert n == 17


@needs_pocket
def test_the_taps_are_pockets_signed_child_entries():
    assert {x["text"]: (x["tap"]["drug"], x["tap"]["entries"]) for x in _card()["do_this"] if "tap" in x} == TAPS
    bank = json.loads((pw.bank_dir() / "bank.json").read_text(encoding="utf-8"))
    entries = {e["ems_id"]: e for e in (bank["entries"] if isinstance(bank, dict) else bank)}
    for drug, ids in TAPS.values():
        for i in ids:
            assert entries[i]["drug"].lower() == drug and entries[i]["population"] == "peds" and entries[i]["signoff"] is True, i


# ── who gets it ──────────────────────────────────────────────────────────────

@needs_pocket
@pytest.mark.parametrize("turns", [
    ("child in cardiac arrest",), ("6 year old, no pulse",), ("6 year old", "no pulse, doing CPR"), ("infant, no pulse",),
    ("6 year old, not breathing", "no"), ("30 kg, no pulse", "child"), ("8 month old in cardiac arrest",)])
def test_a_child_gets_the_card(turns):
    a = last(*turns)
    assert is_child_card(a) and a["spoken"] == SPOKEN and a["model_called"] is False


@needs_pocket
def test_others_do_not():
    assert last("40 year old, no pulse")["card_ids"] == [ARREST] and last("12 year old, no pulse")["card_ids"] == [ARREST]
    assert last("6 year old fell off a roof", "no pulse")["spoken"] == vr.ASK_TRAUMA
    assert last("6 year old, not breathing", "yes")["card_ids"] == ["not_breathing_with_pulse"]
    assert last("6 year old, no pulse", "new patient", "no pulse")["card_ids"] == [ARREST]


@needs_pocket
@pytest.mark.parametrize("turns", [
    ("newborn, no pulse",), ("just delivered the baby, no pulse",), ("baby came out blue, not breathing", "no"), ("preemie, no pulse",),
    ("she just gave birth, no pulse", "the baby"), ("80 kg, broken leg", "got another one here, newborn, no pulse")])
def test_a_newborn_gets_only_its_line(turns):
    a = last(*turns)
    assert is_newborn_line(a), a["spoken"]
    assert a["passage_first"] and vr.NEWBORN_FIRST in a["spoken"]                          # SMOG p.72 is before it


@needs_pocket
def test_a_newborn_what_next_and_the_page_not_there():
    a = last("newborn, no pulse", "what next")
    assert is_newborn_line(a) and vr.FULL_CARD not in a["spoken"]
    assert is_child_card(last("newborn, no pulse", "new patient", "6 year old, no pulse"))


@needs_pocket
def test_a_drowned_child_is_shown_p50_first():
    for turns in (("6 year old, drowned, no pulse",), ("6 year old pulled from the pool, not breathing", "no")):
        a = last(*turns)
        assert is_child_card(a) and a["passage_first"] and a["spoken"].startswith(vr.DROWNING_FIRST), turns
    a = last("80 kg", "got another one here, 6 year old, drowned, no pulse")
    assert a["spoken"].startswith(f"{rec.ASK_NEW} {vr.DROWNING_FIRST}") and is_child_card(a)


# ── using it ─────────────────────────────────────────────────────────────────

@needs_pocket
def test_the_rhythm_drops_the_other_branch_from_speech():
    a = last("6 year old, no pulse, asystole")
    assert all(t not in a["spoken"] for t in (DO[3], DO[4], DO[7], DO[8], DO[9])) and DO[10] in a["spoken"] and is_child_card(a)
    a = last("6 year old, no pulse, v-fib")
    assert DO[10] not in a["spoken"] and DO[4] in a["spoken"]


@needs_pocket
def test_what_next_speaks_the_drug_lines_and_epinephrine_repeats():
    a = last("6 year old, no pulse", "gave epi, what next")
    assert is_child_card(a) and DO[4] in a["spoken"] and DO[10] in a["spoken"] and a["spoken"].endswith(vr.FULL_CARD)
    a = last("6 year old, no pulse", "gave amiodarone, what next")
    assert DO[7] in a["spoken"] and DO[4] in a["spoken"]                                   # given once is still read (2026-12-24)


@needs_pocket
@pytest.mark.parametrize("line", list(TAPS))
def test_each_tap_asks_pocket_for_a_child(line):
    for turns in (("6 year old, no pulse",), ("child in cardiac arrest",)):
        out, conv = chat(*turns)
        t = next(ln["tap"] for ln in out[-1]["lines"] if ln["text"] == line)
        a = conv.tap(t["drug"], t["use"], t.get("route"))
        assert a["lane"] == "pocket" and "adult" not in a["spoken"].lower(), a["spoken"]
        a = conv.turn("20 kg") if "eight?" in a["spoken"] else a
        assert "twenty kilos" in a["spoken"] and a["spoken"].endswith("Confirm?") and "adult" not in a["spoken"].lower(), a["spoken"]


@needs_pocket
def test_the_first_ones_weight_is_not_the_childs():
    out, conv = chat("80 kg, broken leg", "got another one here, 6 year old, no pulse")
    assert is_child_card(out[1]) and out[1]["spoken"].startswith(rec.ASK_NEW)
    assert conv.tap("epinephrine", "Cardiac Arrest")["spoken"] == rec.ASK_NEW
    conv.turn("yes")
    assert conv.record.weight_kg is None and "eight?" in conv.tap("epinephrine", "Cardiac Arrest")["spoken"]

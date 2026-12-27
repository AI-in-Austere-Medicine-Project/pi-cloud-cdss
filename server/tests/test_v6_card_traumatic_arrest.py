"""The traumatic arrest card (owner, 2026-12-25), from the packet docs/v6_card_packets/traumatic_arrest.md. The owner's merge of this card's
PR signs it. Pinned word for word: a changed line fails here, and the owner signs again. SMOG FY26 p.31. No dose on the card: TXA and
calcium are taps to Pocket's signed entries, an adult's or a child's."""
from __future__ import annotations

import json
import pathlib
import re

import pytest

import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, needs_pocket
from test_v6_pulse_questions import chat

HERE = pathlib.Path(__file__).resolve().parents[1]
CARD = "traumatic_arrest"
L = [
    "Injuries incompatible with life: do not resuscitate.",
    "Control every point of bleeding. Start blood, not crystalloid.",
    "TXA within 3 hours of injury. Tap for the dose.",
    "Begin CPR, but not at the cost of life-saving care to other casualties.",
    "Place an advanced airway and start oxygen.",
    "Needle decompression, both sides.",
    "Consider finger or tube thoracostomy, or pericardiocentesis.",
    "Attach the monitor and prepare the defibrillator. Check the rhythm and for a pulse.",
    "No pulse back: continue CPR and blood, reduce long bone and pelvic fractures, recheck the bleeding.",
    "Pulse back: go to the hemorrhagic shock card.",
]
W = [
    "CPR without fixing bleeding, blood volume, tension pneumothorax and tamponade will not work.",
    "Recent blood products and a weak heart: consider low calcium. Tap for the dose.",
    "Unsure whether trauma or a medical cause: fix the bleeding and volume first, then the arrest algorithm for the rhythm.",
    "Obviously incompatible with life: decapitation, massively deforming head or chest injury, hemicorpectomy or total body disruption, incineration, lividity or rigor.",
]
WHOLE = [*L, *W]
GSW = "gunshot to the chest, no pulse"
TXA = "Tranexamic acid, Acute obvious or suspected moderate to severe hemorrhage with or without hypotension, eye vee"
CALCIUM = "Calcium chloride, Blood product administration, eye vee"


def last(*turns):
    return chat(*turns)[0][-1]


def _card():
    return json.loads((HERE / "v6_cards" / "traumatic_arrest.json").read_text(encoding="utf-8"))


def _tap(conv, drug):
    t = next(ln["tap"] for ln in r0.card_lines(r0.load_card(CARD)) if (ln.get("tap") or {}).get("drug") == drug)
    return conv.tap(t["drug"], t["use"], t.get("route"))


def hears(a):
    return a["card_ids"] == [CARD] and a["spoken"] == " ".join(WHOLE) and [ln["text"] for ln in a["lines"]] == WHOLE


# ── the card, as signed ──

def test_the_card_says_the_packets_lines_word_for_word():
    c = _card()
    assert [x["text"] for x in c["do_this"]] == L and [x["text"] for x in c["watch"]] == W
    assert (c["id"], c["title"], c["label"], c["signoff"]) == (CARD, "Traumatic arrest", "Signed", True)
    packet = (HERE.parent / "docs" / "v6_card_packets" / "traumatic_arrest.md").read_text(encoding="utf-8")
    assert all(f"**{t}**" in packet for t in WHOLE)
    assert packet.count("[x] sign") == 13 and packet.count("[x] amend") == 1 and "[ ] sign  [ ] amend" not in packet
    assert not re.search(r"\bmg\b|\bml\b|\bunits?\b|\d\s*g\b", " ".join(WHOLE), re.I)


def test_every_line_is_from_smog_p31():
    for x in _card()["do_this"] + _card()["watch"]:
        assert x["sources"] and all("SMOG" in s["source"] and s["page"] == 31 and s["quote"] for s in x["sources"]), x["text"]


def test_the_taps_are_the_entries_the_owner_named():
    taps = {x["tap"]["drug"]: x["tap"]["entries"] for x in _card()["do_this"] + _card()["watch"] if x.get("tap")}
    assert taps == {"tranexamic acid": ["EMS-212", "EMS-216"], "calcium chloride": ["EMS-034", "EMS-036"]}


# ── where it is served: every place the p.31 passages were ──

@needs_pocket
@pytest.mark.parametrize("turns", [
    (GSW,), ("80 kg, IED blast, no pulse, doing CPR",), ("traumatic arrest",), ("fell off a roof", "no pulse", "yes"), ("6 year old fell off a roof", "no pulse, doing CPR", "yes"),
    ("6 year old fell off a roof, no pulse",), ("child, IED blast, no pulse",), ("14 year old, hit by a car, no pulse",), ("80 kg, gunshot to the chest", "not breathing", "no", "yes"),
    ("gunshot to the chest, choking, no pulse",), ("pregnant, car crash, no pulse",), ("mother of a 6 year old, gunshot to the chest, no pulse",)])
def test_an_adult_and_a_child_get_the_card(turns):
    a = last(*turns)
    assert hears(a), a["spoken"][:200]
    assert a["label"] == "Signed" and a["model_called"] is False and "screen" not in a
    assert "SMOG" in a["written"] and "31" in a["written"]


@needs_pocket
def test_an_arrest_that_is_not_traumatic_is_not_this_card():
    assert last("80 kg, no pulse")["card_ids"] == [ARREST]
    assert last("fell off a roof", "no pulse", "no")["card_ids"] == [ARREST]
    assert last("gunshot to the chest, he has a pulse").get("card_ids") != [CARD]


@needs_pocket
@pytest.mark.parametrize("said,first", [("gunshot to the leg, bleeding badly, no pulse", "limb_bleeding"), ("80 kg, bleeding out, no pulse", "limb_bleeding"),
                                        ("80 kg, IED blast, hemorrhagic shock, no pulse", "hemorrhagic_shock"), ("gunshot to the groin, bleeding badly, no pulse", "junctional_hemorrhage"),
                                        ("80 kg, fell off a roof, tension pneumothorax, no pulse", "tension_pneumothorax_needle_decompression")])
def test_a_bleeding_card_in_the_same_turn_comes_first(said, first):
    a = last(said)
    assert a["card_ids"][0] == first and a["card_ids"][-1] == CARD and ARREST not in a["card_ids"], a["card_ids"]
    assert a["spoken"].endswith(" ".join(WHOLE))


@needs_pocket
def test_an_airway_that_cannot_be_ventilated_keeps_pockets_steps():
    a = last("gunshot to the chest, can't intubate can't ventilate, no pulse")
    assert a["card_ids"] == [CARD] and a["pocket"] is not None and a["spoken"].startswith(L[0])


@needs_pocket
def test_another_casualtys_traumatic_arrest():
    a = last("80 kg, not breathing", f"got another guy here, {GSW}")
    assert a["spoken"] == f"{rec.ASK_NEW} {' '.join(WHOLE)}" and a["card_ids"] == [CARD]


@needs_pocket
def test_still_no_pulse_is_this_card_again_with_no_question():
    a = last(f"80 kg, {GSW}", "still no pulse")
    assert a["card_ids"] == [CARD] and vr.ASK_TRAUMA not in a["spoken"]


# ── the doses ──

@needs_pocket
@pytest.mark.parametrize("who,reads,txa,calcium", [
    ("80 kg", "eighty kilos", "Tranexamic acid two grams.", "Calcium chloride one gram."),
    ("6 year old, 20 kg", "child, six years, twenty kilos", "Tranexamic acid three hundred milligrams.", "Calcium chloride two hundred milligrams."),
    ("14 year old, 50 kg", "child, fourteen years, fifty kilos", "Tranexamic acid seven hundred and fifty milligrams.", "Calcium chloride five hundred milligrams.")])
def test_the_dose_by_button_and_by_voice(who, reads, txa, calcium):
    for drug, say, head, dose in (("tranexamic acid", "txa dose", TXA, txa), ("calcium chloride", "calcium chloride dose", CALCIUM, calcium)):
        for ask in (lambda c: _tap(c, drug), lambda c: c.turn(say)):
            _, conv = chat(f"{who}, {GSW}")
            assert ask(conv)["spoken"] == f"{head}, {reads}. Confirm?"
            assert conv.turn("confirm")["spoken"].startswith(dose)


@needs_pocket
def test_a_weight_is_asked_and_never_guessed():
    for who in ("", "6 year old, "):
        _, conv = chat(who + GSW)
        assert _tap(conv, "tranexamic acid")["spoken"] == "Weight?"
    _, conv = chat(f"mother of a 6 year old, {GSW}")
    assert _tap(conv, "tranexamic acid")["spoken"] == "Adult or child?"
    assert last(f"mother of a 6 year old, 70 kg, {GSW}", "txa dose")["spoken"] == "Adult or child?"
    assert last(f"mother of a 6 year old, 70 kg, {GSW}", "txa dose", "adult")["spoken"] == f"{TXA}, seventy kilos. Confirm?"


@needs_pocket
@pytest.mark.parametrize("said", ["how do I do a needle decompression", "needle decompression done but no air", "needle decompression did not work", "he has a tension pneumothorax"])
def test_the_needle_card_still_opens_when_it_is_needed(said):
    assert last(f"80 kg, {GSW}", said)["card_ids"] == ["tension_pneumothorax_needle_decompression"]


@needs_pocket
def test_txa_with_a_bleeding_card_open_too():
    assert last("80 kg, gunshot to the leg, bleeding badly, no pulse", "txa dose")["spoken"] == f"{TXA}, eighty kilos. Confirm?"


@needs_pocket
@pytest.mark.parametrize("said", [f"80 kg, {GSW}", f"6 year old, 20 kg, {GSW}", "80 kg, gunshot to the leg, bleeding badly, no pulse", "80 kg, anaphylaxis, car crash, no pulse"])
def test_epinephrine_with_no_pulse_is_the_arrest_dose(said):
    """Owner, 2026-12-27: while there is no pulse, "epi dose" is the arrest dose. It asked which use (2026-12-25)."""
    a = last(said, "epi dose")
    assert a["spoken"].startswith("Epinephrine, Cardiac Arrest, eye vee") and a["spoken"].endswith("Confirm?"), a["spoken"]


@needs_pocket
@pytest.mark.parametrize("who,reads", [("80 kg", "eighty kilos"), ("6 year old, 20 kg", "child, six years, twenty kilos")])
def test_the_use_the_medic_names_is_the_one_read_back(who, reads):
    want = f"Epinephrine, Cardiac Arrest, eye vee, {reads}. Confirm?"
    for turns in (("epi dose",), ("epi dose for cardiac arrest",)):
        out, conv = chat(f"{who}, {GSW}", *turns)
        assert out[-1]["spoken"] == want, (turns, out[-1]["spoken"])
        assert conv.turn("confirm")["spoken"].startswith("Epinephrine") and conv.turn("what next")["card_ids"] == [CARD]


# ── what next ──

@needs_pocket
def test_what_next_reads_every_line_not_done():
    assert last(f"80 kg, {GSW}", "what next")["spoken"] == " ".join(WHOLE)


@needs_pocket
@pytest.mark.parametrize("did,gone", [("gave TXA", L[2]), ("TXA is in", L[2]), ("gave calcium chloride", W[1]), ("needle decompression done on both sides", L[5]), ("did bilateral needle decompression", L[5])])
def test_what_was_done_is_not_read_again(did, gone):
    for turns in ((did, "what next"), (f"{did}, what next",)):
        a = last(f"80 kg, {GSW}", *turns)
        assert gone not in a["spoken"] and all(t in a["spoken"] for t in WHOLE if t != gone), a["spoken"]
        assert [ln["text"] for ln in a["lines"]] == WHOLE           # the whole card stays on the screen


@needs_pocket
@pytest.mark.parametrize("did", ["needled the left side", "did a needle decompression on the right", "chest tube is in", "blood is running", "he's intubated", "doing CPR"])
def test_a_line_only_partly_done_is_still_read(did):
    a = last(f"80 kg, {GSW}", did, "what next")
    assert all(t in a["spoken"] for t in WHOLE), a["spoken"]


@needs_pocket
def test_txa_given_before_the_arrest_is_not_read_again():
    a = last("80 kg, gunshot to the chest, gave TXA", "no pulse", "yes", "what next")
    assert L[2] not in a["spoken"] and L[3] in a["spoken"]


@needs_pocket
def test_pulse_back_then_what_next_is_the_hemorrhagic_shock_card():
    out, conv = chat(f"80 kg, {GSW}", "pulse is back", "what next")
    assert out[-1]["card_ids"] == ["hemorrhagic_shock"] and L[3] not in out[-1]["spoken"]
    assert last(f"80 kg, {GSW}", "hemorrhagic shock")["card_ids"] == ["hemorrhagic_shock"]


@needs_pocket
def test_a_new_patient_closes_it():
    a = last(f"80 kg, {GSW}", "new patient", "what next")
    assert not a.get("card_ids")

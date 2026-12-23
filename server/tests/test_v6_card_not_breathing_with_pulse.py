"""The v6 card "Not breathing, with a pulse", in the owner's words of 2026-12-22 (finding 97); the owner's merge signs it.

Pinned word for word: a changed line fails here, and the owner signs again. No line carries a dose. The child's rate is
the American Heart Association's, not JTS or SMOG, and the card says so. No index and no model here."""
import json
import pathlib
import re

import pytest

import pocket_web as pw
import v6_rule0 as r0
import v6_signed_check as sc
from test_v6_not_breathing import ARREST, ASK, Library, last, needs_pocket, passages, talk

CARD = "not_breathing_with_pulse"
CARD_FILE = pathlib.Path(__file__).resolve().parents[1] / "v6_cards" / f"{CARD}.json"
CHECKOUT = pw.checkout_dir()
SIGNED = [
    "Open the airway: jaw thrust, or head tilt and chin lift.",
    "Ventilate now with a bag valve mask.",
    "Give oxygen. Place an OPA or NPA if there is no contraindication.",
    "Adult: one breath every 5 to 6 seconds. Child: one breath every 2 to 3 seconds. Just enough to see the chest rise.",
    "Opioid suspected: naloxone. Tap for the dose.",
    "Recheck the pulse. No pulse: start CPR.",
]
RATE = SIGNED[3]
SMOG = "U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines (SMOG) FY26, 26 Nov 2025"
PAGES = [[(SMOG, 13)], [("Mechanical Ventilation Basics (ID92)", 6)], [(SMOG, 13)],
         [("Airway Management in Trauma (ID39)", 20), ("Airway Management in Trauma (ID39)", 7), ("American Heart Association 2025, Pediatric Basic Life Support", None)],
         [("CBRN Injury Response Part 2 (ID69)", 21)], [("Drowning Management (ID64)", 7), (SMOG, 206)]]


def _card():
    return json.loads(CARD_FILE.read_text(encoding="utf-8"))


def test_the_card_says_the_owners_lines_word_for_word_and_is_signed():
    card = _card()
    assert [x["text"] for x in card["do_this"]] == SIGNED and not any(card.get(k) for k in ("dont", "give", "then_with_dcr", "watch"))
    assert (card["id"], card["label"], card["title"]) == (CARD, "Signed", "Not breathing, with a pulse")
    assert card["signoff"] is True and card["reviewed_by"] == "Andrew Azelton (owner)" and card["review_date"] == "2026-12-22"
    assert not re.search(r"\d+(\.\d+)?\s*(mg|mcg|g|ml|l|units?)\b|/\s*kg", " ".join(SIGNED), re.I)


def test_each_line_shows_its_source_and_page():
    assert [[(s["source"], s.get("page")) for s in x["sources"]] for x in _card()["do_this"]] == PAGES
    for ln in r0.card_lines(_card()):
        for s in ln["sources"]:
            assert re.search(r", p\.\d+$", s) or "American Heart Association" in s, s
            assert "None" not in s


def test_the_childs_rate_says_it_is_not_jts_or_smog():
    line = next(ln for ln in r0.card_lines(_card()) if ln["text"] == RATE)
    aha = [s for s in line["sources"] if "American Heart Association" in s]
    assert aha == ["Child's rate: American Heart Association 2025, Pediatric Basic Life Support, section 6.2. Not JTS or SMOG."]
    assert aha[0] in r0._written([_card()])


def test_every_quote_names_a_guideline_the_build_checks():
    """A pack build looks for each signed quote; one with no known guideline would fail every build."""
    quotes = [q for q in sc.rc.card_quotes() if q.where.startswith(f"{CARD}.json")]
    assert len(quotes) == 8 and all(sc.source_of(q.cited) for q in quotes)
    assert {sc.source_of(q.cited)[1] for q in quotes} == {
        "US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf", "Mechnical_Ventilation_Basics_09_Apr_2025_ID92_v1.1.pdf",
        "Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf", "CBRN_Injury_Response_Part_2_Medical_Management_25_Mar_2022_ID69.pdf",
        "Drowning_Management_17_Mar_2025_ID64_v1.1.pdf"}


@pytest.mark.skipif(not (CHECKOUT / ".git").exists(), reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")
def test_the_tap_names_pockets_signed_naloxone_entries():
    tap = _card()["do_this"][4]["tap"]
    bank = json.loads((pw.bank_dir() / "bank.json").read_text(encoding="utf-8"))
    entries = {e["ems_id"]: e for e in (bank["entries"] if isinstance(bank, dict) else bank)}
    assert tap["entries"] == [f"EMS-{n}" for n in range(169, 176)] and [i for i, x in enumerate(_card()["do_this"]) if "tap" in x] == [4]
    assert all(entries[i]["drug"].lower() == tap["drug"] == "naloxone" and entries[i]["signoff"] is True for i in tap["entries"])


@needs_pocket
def test_yes_serves_the_card_word_for_word():
    a = last("not breathing", "yes")
    assert a["card_ids"] == [CARD] and a["label"] == "Signed" and a["lane"] == "card" and a["spoken"] == " ".join(SIGNED)
    assert [t["drug"] for t in a["taps"]] == ["naloxone"] and a.get("screen") is None and a["pocket"] is None
    assert last("not breathing, has a pulse")["card_ids"] == [CARD]
    assert last("not breathing", "no")["card_ids"] == [ARREST]


@needs_pocket
def test_the_tap_goes_to_pocket_for_the_dose():
    for turns in (("not breathing", "yes"), ("6 year old, 20 kg, not breathing", "yes")):
        out, conv = talk(*turns)
        t = out[-1]["taps"][0]
        a = conv.tap(t["drug"], t["use"], t.get("route"))
        assert a["lane"] == "pocket" and a["pocket"]["kind"] == "ask", a["spoken"]


@needs_pocket
def test_a_child_gets_the_whole_card():
    a = last("6 year old, not breathing", "yes")
    assert [ln["text"] for ln in a["lines"]] == SIGNED


NEWBORN = ["newborn, not breathing", "neonate not breathing", "just born, not breathing", "3 day old, not breathing", "2 week old not breathing",
           "baby born 5 minutes ago, not breathing", "10 minutes old, apneic"]


@needs_pocket
@pytest.mark.parametrize("said", NEWBORN)
def test_a_newborn_does_not_get_the_rate_line(said):
    a = last(said, "yes")
    assert a["card_ids"] == [CARD] and [ln["text"] for ln in a["lines"]] == SIGNED[:3] + SIGNED[4:]
    for k in ("spoken", "written"):
        assert "seconds" not in a[k] and "American Heart Association" not in a[k] and "p.20" not in a[k] and SIGNED[4] in a[k] and SIGNED[2] in a[k]


@needs_pocket
def test_a_newborn_is_remembered_and_forgotten():
    seconds = lambda *t: "seconds" in last(*t)["written"]
    assert not seconds("newborn, not breathing", "yes", "still not breathing")
    assert not seconds("not breathing", "yes, he's a newborn")
    assert not seconds("delivered a newborn", "he's not breathing", "yes")
    assert seconds("newborn, not breathing", "yes", "new patient, not breathing", "yes")
    assert seconds("6 month old, not breathing", "yes") and seconds("6 week old, not breathing", "yes")
    assert seconds("mother of a newborn, not breathing", "yes")


class Drowned(Library):
    def at(self, title, page, words):
        assert page == 50
        return super().at(title, page, words)


@needs_pocket
def test_drowning_shows_smog_p50_first_then_the_card():
    a = last("pulled from a lake, not breathing", "yes", library=Drowned())
    assert a["card_ids"] == [CARD] and a["passage_first"] is True and [f.page for f in a["screen"].findings] == [50] and not a["screen"].drugs
    assert 0 <= a["written"].index("5 rescue breaths") < a["written"].index(SIGNED[0]) and a["spoken"].endswith(" ".join(SIGNED))
    a = last("pulled from a lake, not breathing", "yes", library=Drowned(empty=True))
    assert a["card_ids"] == [CARD] and not a.get("passage_first") and a["spoken"] == " ".join(SIGNED)


@needs_pocket
def test_another_life_threats_card_is_first():
    a = last("bleeding out from the leg, not breathing, has a pulse")
    assert a["card_ids"] == ["limb_bleeding", CARD] and a["spoken"].endswith(" ".join(SIGNED))


def test_the_page_puts_the_passage_before_the_card():
    page = (pathlib.Path(__file__).resolve().parents[1] / "tools" / "v6_beta.py").read_text(encoding="utf-8")
    assert '"passage_first": bool(a.get("passage_first"))' in page and "if(a.passage_first)" in page

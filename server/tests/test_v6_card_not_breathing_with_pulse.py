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
    "Child with a pulse under 60 and poor perfusion despite ventilation: start CPR.",
]
RATE = SIGNED[3]
# Right after line 4, for a newborn only (owner, 2026-12-23): SIGNED is what an adult and a child get, without it
NEWBORN_LINE = ("Newborn: 30 to 60 breaths a minute. Pulse under 60 despite ventilation: start CPR, 90 compressions and "
                "30 breaths a minute.")
ALL_LINES = SIGNED[:4] + [NEWBORN_LINE] + SIGNED[4:]
FOR_A_NEWBORN = SIGNED[:3] + [NEWBORN_LINE, SIGNED[5]]  # not the rates, naloxone or the child's line (owner, 2026-12-23)
AHA_RATE = "Child's rate: American Heart Association 2025, Pediatric Basic Life Support, section 6.2. Not JTS or SMOG."
AHA_CPR = "American Heart Association 2025, Pediatric Basic Life Support algorithm. Not JTS or SMOG."
SMOG = "U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines (SMOG) FY26, 26 Nov 2025"
PAGES = [[(SMOG, 13)], [("Mechanical Ventilation Basics (ID92)", 6)], [(SMOG, 13)],
         [("Airway Management in Trauma (ID39)", 20), ("Airway Management in Trauma (ID39)", 7), ("American Heart Association 2025, Pediatric Basic Life Support", None)],
         [(SMOG, 72)],
         [("CBRN Injury Response Part 2 (ID69)", 21)], [("Drowning Management (ID64)", 7), (SMOG, 206)],
         [("American Heart Association 2025, Pediatric Basic Life Support algorithm", None), (SMOG, 62)]]


def _card():
    return json.loads(CARD_FILE.read_text(encoding="utf-8"))


def test_the_card_says_the_owners_lines_word_for_word_and_is_signed():
    card = _card()
    assert [x["text"] for x in card["do_this"]] == ALL_LINES and not any(card.get(k) for k in ("dont", "give", "then_with_dcr", "watch"))
    assert (card["id"], card["label"], card["title"]) == (CARD, "Signed", "Not breathing, with a pulse")
    assert card["signoff"] is True and card["reviewed_by"] == "Andrew Azelton (owner)" and card["review_date"] == "2026-12-23"
    assert not re.search(r"\d+(\.\d+)?\s*(mg|mcg|g|ml|l|units?)\b|/\s*kg", " ".join(ALL_LINES), re.I)


def test_each_line_shows_its_source_and_page():
    assert [[(s["source"], s.get("page")) for s in x["sources"]] for x in _card()["do_this"]] == PAGES
    for ln in r0.card_lines(_card(), newborn=True):
        for s in ln["sources"]:
            assert re.search(r", p\.\d+$", s) or "American Heart Association" in s, s
            assert "None" not in s


def test_the_childs_rate_says_it_is_not_jts_or_smog():
    line = next(ln for ln in r0.card_lines(_card()) if ln["text"] == RATE)
    assert [s for s in line["sources"] if "American Heart Association" in s] == [AHA_RATE] and AHA_RATE in r0._written([_card()])


def test_the_childs_cpr_line_shows_the_aha_and_smog_p62():
    """Owner, 2026-12-23 (answer A): "under 60" stays; SMOG p.62 is beside the AHA; the note says p.62 prints 60 or less."""
    line = r0.card_lines(_card())[6]
    assert line["text"] == SIGNED[6] and line["sources"] == [AHA_CPR, f"{SMOG}, p.62"] and AHA_CPR in r0._written([_card()])
    quote = "Start CPR if HR \u2264 60 bpm despite adequate oxygenation and ventilation; continue CPR until pulse and perfusion improve"
    assert _card()["do_this"][7]["sources"][1]["quote"] == f'"{quote}"'
    assert "SMOG p.62 prints 60 or less" in line["note"]


def test_the_newborn_line_quotes_smog_p72():
    x = _card()["do_this"][4]
    assert x["only_for"] == "newborn" and "not_for" not in x and "tap" not in x
    assert [s["quote"] for s in x["sources"]] == [
        '"provide PPV via BVM: 30-60 breaths/min for a SpO2 of 94-99% o Intubate if NO chest rise • Does the patient have a HR < 60? '
        'o Provide chest compressions and PPV (120 event/min: 90 compressions interspersed with 30 ventilations)"']


def test_a_card_leaves_the_newborn_line_out_unless_told_it_is_a_newborn():
    """Any place that draws a card gets it without the line."""
    assert [ln["text"] for ln in r0.card_lines(_card())] == SIGNED and "Newborn:" not in r0._written([_card()])
    assert [ln["text"] for ln in r0.card_lines(_card(), newborn=True)] == ALL_LINES
    out = r0.answer(r0.decide([CARD], "not breathing"))
    assert out["spoken"] == " ".join(SIGNED) and [ln["text"] for ln in out["lines"]] == SIGNED and "Newborn:" not in out["written"]


def test_section_6_2_is_named_as_the_owner_confirmed_it():
    assert "Treatment of Inadequate Breathing with a Pulse" in _card()["do_this"][3]["note"]


def test_every_quote_names_a_guideline_the_build_checks():
    """A pack build looks for each signed quote; one with no known guideline would fail every build."""
    quotes = [q for q in sc.rc.card_quotes() if q.where.startswith(f"{CARD}.json")]
    assert len(quotes) == 10 and all(sc.source_of(q.cited) for q in quotes)
    assert {sc.source_of(q.cited)[1] for q in quotes} == {
        "US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf", "Mechnical_Ventilation_Basics_09_Apr_2025_ID92_v1.1.pdf",
        "Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf", "CBRN_Injury_Response_Part_2_Medical_Management_25_Mar_2022_ID69.pdf",
        "Drowning_Management_17_Mar_2025_ID64_v1.1.pdf"}


@pytest.mark.skipif(not (CHECKOUT / ".git").exists(), reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")
def test_the_tap_names_pockets_signed_naloxone_entries():
    tap = _card()["do_this"][5]["tap"]
    bank = json.loads((pw.bank_dir() / "bank.json").read_text(encoding="utf-8"))
    entries = {e["ems_id"]: e for e in (bank["entries"] if isinstance(bank, dict) else bank)}
    assert tap["entries"] == [f"EMS-{n}" for n in range(169, 176)] and [i for i, x in enumerate(_card()["do_this"]) if "tap" in x] == [5]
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
NEWBORN_FIRST = "The newborn passage is first on the screen."


class Pages(Library):
    """The two pages that go before the card: SMOG p.72 (newborn) and p.50 (drowning)."""
    def at(self, title, page, words):
        assert page in (50, 72)
        return super().at(title, page, words)


@needs_pocket
@pytest.mark.parametrize("said", NEWBORN)
def test_a_newborn_gets_smog_p72_first_and_the_newborn_line_not_the_rates_naloxone_or_the_childs_cpr(said):
    a = last(said, "yes", library=Pages())
    assert a["card_ids"] == [CARD] and [ln["text"] for ln in a["lines"]] == FOR_A_NEWBORN and a["taps"] == []
    assert a["passage_first"] is True and [f.page for f in a["screen"].findings] == [72] and not a["screen"].drugs
    assert a["spoken"] == " ".join([NEWBORN_FIRST, *FOR_A_NEWBORN])
    assert 0 <= a["written"].index("30-60 breaths/min") < a["written"].index(SIGNED[0])
    for off in ("seconds", "American Heart Association", "ID39", "aloxone", "Child with a pulse", "p.62"):
        assert off not in a["spoken"] and off not in a["written"], off
    at = [a["written"].index(t) for t in FOR_A_NEWBORN]
    assert at == sorted(at) and a["written"].count(NEWBORN_LINE) == a["spoken"].count(NEWBORN_LINE) == 1
    assert f"{NEWBORN_LINE}\n  Source: {SMOG}, p.72" in a["written"]
    assert next(ln for ln in a["lines"] if ln["text"] == NEWBORN_LINE)["sources"] == [f"{SMOG}, p.72"]


@needs_pocket
@pytest.mark.parametrize("turns", [
    ("not breathing", "yes"), ("40 year old, not breathing", "yes"), ("6 year old, not breathing", "yes"),
    ("6 week old, not breathing", "yes"), ("8 month old, not breathing, has a pulse",), ("29 day old, not breathing", "yes"),
    ("infant, not breathing", "yes"), ("baby, not breathing", "yes"), ("pulled from a lake, not breathing", "yes"),
    ("bleeding out from the leg, not breathing, has a pulse",), ("mother of a newborn, not breathing", "yes"),
    ("newborn, not breathing", "yes", "new patient, 30 year old, not breathing", "yes"),
    ("newborn, not breathing", "yes", "got another guy here, 40 year old, not breathing, has a pulse", "yes"),
    ("newborn, not breathing", "got another guy here, 40 year old, not breathing, has a pulse", "yes")])
def test_an_adult_and_a_child_never_get_the_newborn_line(turns):
    a = last(*turns, library=Library())
    assert "Newborn:" not in a["spoken"] and "Newborn:" not in a["written"]
    assert not any(ln.get("only_for") for ln in a.get("lines") or [])
    if CARD in a["card_ids"]:
        assert [ln["text"] for ln in a["lines"] if ln["text"] in ALL_LINES] == SIGNED


@needs_pocket
def test_a_newborn_without_the_page_still_gets_the_card():
    a = last("newborn, not breathing", "yes", library=Pages(empty=True))
    assert a["spoken"] == " ".join(FOR_A_NEWBORN) and not a.get("passage_first") and a.get("screen") is None


@needs_pocket
def test_a_newborn_from_the_water_gets_both_pages_first():
    a = last("newborn pulled from a pool, not breathing", "yes", library=Pages())
    assert [f.page for f in a["screen"].findings] == [72, 50] and a["passage_first"] is True
    assert a["written"].index("30-60 breaths/min") < a["written"].index("5 rescue breaths") < a["written"].index(SIGNED[0])
    assert [ln["text"] for ln in a["lines"]] == FOR_A_NEWBORN


@needs_pocket
def test_an_older_child_and_an_adult_never_see_the_newborn_page():
    for said in ("6 week old, not breathing", "6 year old, not breathing", "40 year old, not breathing"):
        a = last(said, "yes", library=Pages())
        assert a.get("screen") is None and [ln["text"] for ln in a["lines"]] == SIGNED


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


# ── "what next" on this card (owner, 2026-12-23): every line not already done ──

def _next(turns, form, start=("not breathing", "yes")):
    """The last turn's answer, with the form as the model would fill it."""
    import v6_form
    out, conv = talk(*start, library=Pages())
    conv._read = lambda text: v6_form.Form(**form)
    return conv.turn(turns)


@needs_pocket
def test_what_next_speaks_every_line():
    a = _next("what next", {"asking": "what next"})
    assert a["card_ids"] == [CARD] and a["spoken"].endswith(" ".join(SIGNED)) and [ln["text"] for ln in a["lines"]] == SIGNED


@needs_pocket
@pytest.mark.parametrize("how", ["given", "no effect", "maxed", "failed", "not available"])
def test_what_next_after_naloxone_leaves_its_line_out_of_speech_only(how):
    done = [{"kind": "drug", "name": "naloxone", "how": how, "words": "gave naloxone", "near": ""}]
    a = _next("gave naloxone, what next", {"asking": "what next", "done": done})
    assert SIGNED[4] not in a["spoken"] and a["spoken"].endswith(" ".join(SIGNED[:4] + SIGNED[5:]))
    assert [ln["text"] for ln in a["lines"] if ln.get("done")] == [SIGNED[4]] and [ln["text"] for ln in a["lines"]] == SIGNED


@needs_pocket
def test_oxygen_alone_does_not_finish_the_oxygen_and_airway_line():
    done = [{"kind": "action", "name": "oxygen", "how": "given", "words": "oxygen on", "near": ""}]
    a = _next("oxygen is on, what next", {"asking": "what next", "done": done})
    assert a["spoken"].endswith(" ".join(SIGNED))


@needs_pocket
def test_what_next_for_a_newborn_is_the_newborns_card():
    a = _next("what next", {"asking": "what next"}, start=("newborn, not breathing", "yes"))
    assert [f.page for f in a["screen"].findings] == [72] and a["spoken"].endswith(" ".join(FOR_A_NEWBORN)) and a["taps"] == []
    assert [ln["text"] for ln in a["lines"]] == FOR_A_NEWBORN
    a = _next("what next", {"asking": "what next"}, start=("6 year old, not breathing", "yes"))
    assert a["spoken"].endswith(" ".join(SIGNED)) and "Newborn:" not in a["written"]


@needs_pocket
def test_what_next_on_other_cards_is_as_it_was():
    a = _next("what next", {"asking": "what next"}, start=("he is seizing",))
    whole = " ".join(ln["text"] for ln in a["lines"])
    assert a["card_ids"] == ["active_seizure"] and whole not in a["spoken"] and a["spoken"].endswith("The full card is on the screen.")
    a = _next("what next", {"asking": "what next"}, start=("bleeding out from the leg, not breathing, has a pulse",))
    limb = [ln["text"] for ln in a["lines"] if ln["text"] not in SIGNED]
    assert all(t in a["spoken"] for t in SIGNED) and all(t in a["spoken"] for t in limb)      # every limb line too (owner, 2026-12-25; finding 151)

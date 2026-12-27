"""Owner, 2026-12-27. An open arrest stays open until the pulse is back or it is a new patient.

Wrong dose: "no pulse", "bee sting, throat swelled up", "epi dose" read back the IM anaphylaxis dose. While there is no pulse, a drug on the
arrest card is that card's own entry, whatever else is named. "What next" goes back to the arrest card. Bleeding after no pulse asks
"Traumatic arrest?". Bleeding and no pulse in one message: the first line of each bleeding card, then the arrest card. "Not sure" never ends
with no card (finding 162)."""
from __future__ import annotations

import pytest

import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, needs_pocket
from test_v6_pulse_questions import chat

CHILD, TRAUMA, LIMB, JUNC, SHOCK = "child_cardiac_arrest", "traumatic_arrest", "limb_bleeding", "junctional_hemorrhage", "hemorrhagic_shock"
ADULT80 = "50 year old, 80 kg, no pulse"
CHILD20 = "6 year old, 20 kg, no pulse"
GSW = "80 kg, gunshot to the chest, no pulse"
STING = "it was a bee sting, throat swelled up"
NAMED = [STING, "anaphylaxis", "tension pneumo", "he's seizing", "he's choking", "bleeding bad"]


def texts(card):
    return [ln["text"] for ln in r0.card_lines(r0.load_card(card))]


def last(*turns):
    return chat(*turns)[0][-1]


def tapped(start, drug, card):
    """The read-back the arrest card's own button gives."""
    x = next(ln["tap"] for ln in r0.card_lines(r0.load_card(card)) if (ln.get("tap") or {}).get("drug") == drug)
    return chat(start)[1].tap(drug, x["use"], x.get("route"))["spoken"]


# ── the wrong dose ──

@needs_pocket
@pytest.mark.parametrize("other", NAMED)
@pytest.mark.parametrize("said", ["epi dose", "epi IV", "what's the epi dose", "epi IV dose", "give epi"])
def test_epi_with_no_pulse_is_the_arrest_dose(other, said):
    want = tapped(ADULT80, "epinephrine", ARREST)
    assert "Cardiac Arrest, eye vee" in want
    out, conv = chat(ADULT80, other, said)
    assert out[-1]["spoken"].endswith(want), (other, said, out[-1]["spoken"])
    assert " eye em" not in out[-1]["spoken"]
    conv.turn("confirm")
    assert conv.session._last_entry["ems_id"] == "EMS-073"


@needs_pocket
@pytest.mark.parametrize("turns", [("epi dose for anaphylaxis",), ("anaphylaxis, epi dose",), ("epi dose for hypotension",),
                                   ("bee sting, throat swelled up, epi IV",), ("anaphylaxis", "IV is in, epi dose")])
def test_whatever_else_is_named(turns):
    a = last(ADULT80, *turns)["spoken"]                  # Pocket adds a condition the turn states ("hypotension")
    assert "Epinephrine, Cardiac Arrest, eye vee, fifty years, eighty kilos" in a and a.endswith("Confirm?") and "eye em" not in a, (turns, a)


@needs_pocket
@pytest.mark.parametrize("other", NAMED)
@pytest.mark.parametrize("said", ["epi dose", "epi IV"])
def test_a_childs_arrest_dose(other, said):
    out, conv = chat(CHILD20, other, said)
    assert "Cardiac Arrest" in out[-1]["spoken"] and "six years" in out[-1]["spoken"], (other, said, out[-1]["spoken"])
    conv.turn("confirm")
    assert conv.session._last_entry["ems_id"] == "EMS-081"


@needs_pocket
@pytest.mark.parametrize("drug,word,card,start", [
    ("amiodarone", "amiodarone", ARREST, ADULT80), ("lidocaine", "lidocaine", ARREST, ADULT80), ("magnesium sulfate", "magnesium", ARREST, ADULT80),
    ("calcium chloride", "calcium", ARREST, ADULT80), ("amiodarone", "amiodarone", CHILD, CHILD20), ("lidocaine", "lidocaine", CHILD, CHILD20),
    ("magnesium sulfate", "magnesium", CHILD, CHILD20), ("tranexamic acid", "TXA", TRAUMA, GSW), ("calcium chloride", "calcium", TRAUMA, GSW)])
@pytest.mark.parametrize("other", ["anaphylaxis", "tension pneumo", "he's seizing", "bleeding bad"])
@pytest.mark.parametrize("how", ["{} dose", "{} IV"])
def test_the_other_arrest_drugs(drug, word, card, start, other, how):
    want = tapped(start, drug, card)
    assert want.endswith("Confirm?"), want
    assert last(start, other, how.format(word))["spoken"].endswith(want), (drug, other, how)


@needs_pocket
def test_epi_in_a_traumatic_arrest_is_the_arrest_dose():
    """Changes the ruling of 2026-12-25 ("Pocket asks which use"): while there is no pulse, "epi dose" is the arrest dose."""
    assert last(GSW, "epi dose")["spoken"] == "Epinephrine, Cardiac Arrest, eye vee, eighty kilos. Confirm?"


@needs_pocket
def test_what_is_not_the_arrest_dose_is_as_before():
    assert " eye em" in last(ADULT80, "anaphylaxis", "epi IM dose")["spoken"]                        # IM asked for
    assert "Anaphylaxis" in last(ADULT80, "got ROSC", "anaphylaxis", "epi dose")["spoken"]       # the pulse is back
    assert last(ADULT80, "new patient", "anaphylaxis", "epi dose")["spoken"] == "Weight?"
    assert last(ADULT80, "got another guy here, anaphylaxis", "epi dose")["spoken"].startswith("New patient?")


@needs_pocket
@pytest.mark.parametrize("other", ["anaphylaxis", STING])
def test_a_newborn_never_gets_the_other_cards_dose(other):
    a = last("newborn, no pulse", other, "epi dose")
    assert " eye em" not in a["spoken"] and a["spoken"] == last("newborn, no pulse", "epi dose")["spoken"]


# ── "what next" goes back to the arrest card ──

@needs_pocket
@pytest.mark.parametrize("start,card", [(ADULT80, ARREST), (CHILD20, CHILD), (GSW, TRAUMA)])
@pytest.mark.parametrize("other", ["tension pneumo", "anaphylaxis", "he's choking", "he's seizing", "bleeding bad", STING])
def test_what_next_goes_back_to_the_arrest(start, card, other):
    over = [(other, "seizure stopped, what next")] if "seizing" in other else []
    for turns in [(other, "what next"), (other, "what next", "what now"), *over]:
        assert last(start, *turns)["card_ids"] == [card], (start, turns)


@needs_pocket
@pytest.mark.parametrize("turns", [("he's seizing", "seizure stopped", "what next"), ("bleeding bad", "bleeding stopped", "what next"),
                                   ("tension pneumo", "needled him, he's better", "what next"), ("he has a headache, what next", "what next"),
                                   ("tension pneumo", "epi dose", "confirm", "what next")])
def test_it_stays_open(turns):
    assert last(ADULT80, *turns)["card_ids"] == [ARREST], turns


@needs_pocket
def test_it_closes_with_the_pulse_or_a_new_patient():
    assert last(ADULT80, "tension pneumo", "got ROSC", "what next").get("card_ids") != [ARREST]
    assert not last(ADULT80, "new patient", "what next").get("card_ids")
    assert last(ADULT80, "new patient", "tension pneumo", "what next")["card_ids"] == ["tension_pneumothorax_needle_decompression"]


# ── no pulse, then bleeding ──

@needs_pocket
@pytest.mark.parametrize("said,cards", [("bleeding bad", [LIMB, JUNC]), ("bleeding bad from his leg", [LIMB]), ("he's bleeding out", [LIMB, JUNC])])
def test_no_pulse_then_bleeding_asks_about_trauma(said, cards):
    out, conv = chat("80 kg, no pulse", said)
    assert out[-1]["card_ids"] == cards and out[-1]["spoken"].endswith(vr.ASK_TRAUMA)
    assert conv.turn("yes")["card_ids"] == [TRAUMA]
    assert conv.turn("what next")["card_ids"] == [TRAUMA]
    out, conv = chat("80 kg, no pulse", said, "no")
    assert out[-1]["card_ids"] == [ARREST]
    assert vr.ASK_TRAUMA not in conv.turn(said)["spoken"]       # answered: not asked again


@needs_pocket
def test_it_is_not_asked_when_the_arrest_is_traumatic_or_over():
    assert vr.ASK_TRAUMA not in last(GSW, "bleeding bad")["spoken"]
    assert vr.ASK_TRAUMA not in last("80 kg, no pulse", "got ROSC", "bleeding bad")["spoken"]


# ── bleeding and no pulse in one message ──

@needs_pocket
@pytest.mark.parametrize("said,bleeds,arrest", [("bleeding bad, no pulse", [LIMB, JUNC], TRAUMA), ("80 kg, bleeding bad from the leg, no pulse", [LIMB], TRAUMA),
                                                ("80 kg, bleeding from the belly, no pulse", [SHOCK], TRAUMA)])
def test_only_the_first_line_of_each_bleeding_card(said, bleeds, arrest):
    a = last(said)
    assert a["card_ids"] == [*bleeds, arrest]
    assert a["spoken"] == " ".join([*(texts(c)[0] for c in bleeds), *texts(arrest)]), a["spoken"]
    shown = [ln["text"] for ln in a["lines"]]
    assert all(t in shown and t in a["written"] for c in bleeds for t in texts(c))      # the rest is on the screen


# ── finding 162: "not sure" never ends with no card ──

UNSURE = next(t for t in texts(TRAUMA) if t.startswith("Unsure whether trauma or a medical cause"))


@needs_pocket
@pytest.mark.parametrize("said", ["not sure", "Not sure.", "unsure", "I don't know"])
@pytest.mark.parametrize("who,card", [("80 kg, bleeding bad", ARREST), ("6 year old, gunshot to the leg", CHILD)])
def test_traumatic_arrest_not_sure(who, card, said):
    start = (who, "no pulse") if "bleeding" in who else (who, "he's sick", "no pulse")
    out, conv = chat(*start)
    if out[-1]["spoken"] != vr.ASK_TRAUMA:
        pytest.skip("not asked for this start")
    a = conv.turn(said)
    assert a["card_ids"] == [TRAUMA, card] and a["spoken"].startswith(UNSURE), a["spoken"][:120]
    assert all(t in a["spoken"] for t in texts(TRAUMA)) and texts(card)[1] not in a["spoken"]
    assert all(t in a["written"] for t in texts(card))                                  # under it on the screen
    again = conv.turn("what next")
    assert again["card_ids"] == [TRAUMA, card] and again["spoken"].startswith(UNSURE)


ADULT_CHILD = [("no pulse, 20 kg",), ("no pulse, 36 weeks",)]


@needs_pocket
@pytest.mark.parametrize("turns", ADULT_CHILD)
def test_adult_or_child_not_sure_is_the_adult_card_with_the_childs_dose(turns):
    out, conv = chat(*turns, "not sure")
    assert out[0]["spoken"] == vr.ASK_AGE and out[-1]["card_ids"] == [ARREST], out[-1]["spoken"][:120]
    assert conv.turn("what next")["card_ids"] == [ARREST]
    a = conv.turn("epi dose")
    if a["spoken"] == "Weight?":
        a = conv.turn("20 kg")
    assert "child" in a["spoken"] and "Confirm?" in a["spoken"], a["spoken"]
    conv.turn("confirm")
    assert conv.session._last_entry["ems_id"] == "EMS-081"
    assert "child" in conv.tap("amiodarone", "cardiac arrest: v-fib or pulseless v-tach")["spoken"]


@needs_pocket
def test_a_dose_asked_while_adult_or_child_is_open_waits():
    """Never an adult dose while it is not said: a 20 kg patient."""
    assert last("no pulse, 20 kg", "tension pneumo", "epi dose")["spoken"] == vr.ASK_AGE
    out, conv = chat("no pulse, 20 kg", "epi dose")
    assert out[-1]["spoken"] == vr.ASK_AGE
    assert "child" in conv.turn("not sure")["spoken"]


@needs_pocket
@pytest.mark.parametrize("turns", [("no pulse, 20 kg",), ("no pulse, 36 weeks",), ("80 kg, bleeding bad", "no pulse")])
@pytest.mark.parametrize("then", ["what next", "tension pneumo"])
def test_an_arrest_never_ends_with_no_card(turns, then):
    a = chat(*turns, then, "what next")[0][-1]
    assert {ARREST, TRAUMA} & set(a.get("card_ids") or []), (turns, then, a["spoken"][:120])


@needs_pocket
@pytest.mark.parametrize("said", ["gave epi, next epi dose", "already gave epi once, epi dose again", "gave epi dose", "gave 1 mg of epi, next epi dose",
                                  "I gave him epi, what's the dose", "push epi", "epi"])
def test_a_dose_after_one_was_given_is_still_the_arrest_dose(said):
    a = last(ADULT80, "anaphylaxis", said)["spoken"]
    assert " eye em" not in a and "IM or infusion" not in a, (said, a)
    assert "Cardiac Arrest, eye vee" in a or "Which indication" not in a and "Confirm?" not in a, (said, a)

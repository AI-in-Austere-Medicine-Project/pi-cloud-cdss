"""Owner, 2026-12-24. The anaphylaxis card open: epinephrine IV is never offered as the arrest dose. Anaphylaxis with no pulse: the
arrest dose. Its diphenhydramine button does not offer by mouth. The choking card is shown again when an age or a pregnancy is said."""
from __future__ import annotations

import pytest

from test_v6_card_choking import DOWN, HERS, INFANT, OVER_1, WHOLE
from test_v6_not_breathing import needs_pocket
from test_v6_pulse_questions import chat

ASK = "On this card epinephrine is IM, or an infusion. IM or infusion?"
IM = "Epinephrine, Anaphylaxis or Respiratory Distress, eye em, eighty kilos. Confirm?"
DRIP = "Epinephrine, Anaphylaxis or Respiratory Distress infusion, eye vee, eighty kilos. Confirm?"
CARD = "anaphylaxis, 80 kg"


def last(*turns):
    return chat(*turns)[0][-1]


@needs_pocket
@pytest.mark.parametrize("asked", ["epi dose IV", "IV epi dose", "how much epi IV", "epi IV push dose", "give epi IV", "epi IV", "epinephrine dose intravenous", "epi dose IO", "what's the epi bolus dose IV"])
def test_iv_epi_on_the_anaphylaxis_card(asked):
    assert last(CARD, asked)["spoken"] == ASK
    assert last(CARD, asked, "IM")["spoken"] == IM and last(CARD, asked, "infusion")["spoken"] == DRIP and last(CARD, asked, "the drip")["spoken"] == DRIP
    assert last("anaphylaxis, 6 year old, 20 kg", asked)["spoken"] == ASK
    assert last(CARD, asked, "yes")["spoken"] == ASK                     # it is asked again: "yes" is neither
    assert last(CARD, asked, "IV")["spoken"] == ASK
    assert last(CARD, asked, "IM", "confirm")["spoken"].startswith("Epinephrine zero point three milligrams")


@needs_pocket
def test_the_question_is_let_go():
    assert last(CARD, "epi dose IV", "ketamine dose for pain")["lane"] == "pocket" and "etamine" not in ASK
    a = last(CARD, "epi dose IV", "no pulse")
    assert "adult_cardiac_arrest" in a["card_ids"]
    assert last(CARD, "epi dose IV", "new patient")["spoken"] != ASK
    assert last(CARD, "epi dose IV", "got another one here, no pulse")["spoken"].startswith("New patient?")
    assert "Bradycardia" in last(CARD, "epi dose IV for bradycardia")["spoken"]      # another use is named
    assert "Cardiac Arrest" not in last("anaphylaxis, 6 year old, 20 kg", "epi drip dose")["spoken"]


@needs_pocket
@pytest.mark.parametrize("turns", [("anaphylaxis, no pulse, 80 kg", "epi dose"), ("anaphylaxis, no pulse, 80 kg, epi dose",), ("anaphylaxis, no pulse, 80 kg", "epi dose IV"),
                                   ("anaphylaxis, 80 kg", "no pulse", "epi dose")])
def test_anaphylaxis_with_no_pulse_is_the_arrest_dose(turns):
    assert last(*turns)["spoken"].startswith("Epinephrine, Cardiac Arrest, eye vee"), last(*turns)["spoken"]
    child = tuple(t.replace("80 kg", "he's 6, 20 kg") for t in turns)
    assert last(*child)["spoken"] == "Epinephrine, Cardiac Arrest, eye vee, child, six years, twenty kilos. Confirm?"


@needs_pocket
def test_once_the_pulse_is_back_it_is_the_im_dose():
    assert last("anaphylaxis, no pulse, 80 kg", "got pulses back", "epi dose")["spoken"] == IM


def test_the_card_file_is_not_changed():
    import v6_rule0 as r0
    taps = [ln["tap"]["entries"] for ln in r0.card_lines(r0.load_card("anaphylaxis")) if (ln.get("tap") or {}).get("drug") == "diphenhydramine"]
    assert taps == [["EMS-056", "EMS-057"]]


@needs_pocket
def test_diphenhydramine_on_the_card_is_not_by_mouth():
    tap = dict(drug="diphenhydramine", use="allergic reaction")
    for who in (CARD, "anaphylaxis, 6 year old, 20 kg"):
        for how in ("tap", "said"):
            _, conv = chat(who)
            a = conv.tap(**tap) if how == "tap" else conv.turn("how much benadryl")
            assert a["spoken"] == "Which route: eye vee or eye em?" and [c["label"] for c in a["pocket"]["choices"]] == ["IV", "IM"], a["spoken"]
            b = conv.turn("by mouth")
            assert "pee oh" not in b["spoken"] and "Confirm" not in b["spoken"], b["spoken"]
            _, conv = chat(who)
            conv.tap(**tap)
            assert "eye em" in conv.turn("IM")["spoken"]
    _, conv = chat(CARD)                                              # the card has dexamethasone by mouth
    assert "pee oh" in conv.tap(drug="dexamethasone", use="allergic reaction or anaphylaxis")["spoken"]


# ── the choking card, shown again ──

@needs_pocket
@pytest.mark.parametrize("said, lines", [("she's pregnant", HERS), ("she's 36 weeks pregnant", HERS), ("he's 6", OVER_1), ("6 month old", INFANT), ("he's 8 months", INFANT), ("40 year old", OVER_1),
                                         ("it's a baby", INFANT), ("second grader", OVER_1), ("born 3 days ago", INFANT), ("he's an adult", OVER_1), ("age 6", OVER_1)])
def test_choking_then_who_it_is(said, lines):
    a = last("choking", said)
    assert a["card_ids"] == ["choking"] and [ln["text"] for ln in a["lines"]] == lines, a["spoken"][:120]
    assert a["spoken"] == " ".join(lines)
    assert last("choking", "he passed out", said)["spoken"] == " ".join(DOWN)


@needs_pocket
def test_choking_other_turns_are_as_before():
    assert [ln["text"] for ln in last("choking", "it's a kid")["lines"]] == WHOLE
    assert last("choking", "he coughed it up", "he's 6").get("card_ids") != ["choking"]
    assert last("choking", "he's 6, 20 kg, ketamine dose for pain")["lane"] == "pocket"
    assert last("choking", "he's 6, no pulse")["card_ids"] == ["child_cardiac_arrest"]
    assert last("choking", "80 kg").get("card_ids") != ["choking"]


@needs_pocket
def test_dextrose_on_the_seizure_card_is_not_by_mouth():
    _, conv = chat("seizing, glucose 40, 80 kg")
    a = conv.tap(drug="dextrose", use="hypoglycemia")
    assert "pee oh" not in a["spoken"] and "eye vee" in a["spoken"], a["spoken"]

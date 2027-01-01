"""Findings 168 and 167 (owner, 2026-12-28).

168: "adult" and a weight under 40 kg are both said, in any order: "Adult or child?" before a dose, by voice and by button, in an arrest or not.
The answer wins. "Adult" drops that weight, and a dose that needs a weight asks for it. "Child" is the child's dose. It is not asked again when it
was just answered; the same low weight said again after "adult" holds. An age in years works as before.
167: outside an arrest, "not sure" is ages 12 to 17: the child's dose by weight, never above the adult's."""
from __future__ import annotations

import pytest

import v6_router as vr
from test_v6_pulse_questions import chat, needs_pocket

ARREST, CHILD = "adult_cardiac_arrest", "child_cardiac_arrest"
EPI_USE = "cardiac arrest"
HOLD = "No signed dose at this weight."

# the turns that say both, then the dose asked: (turns, what "adult" reads back, what "child" reads back)
BOTH_SAID = [
    (("no pulse, adult, 20 kg", "epi dose"), "adult", "child, twenty kilos"),
    (("no pulse, 20 kg, adult", "epi dose"), "adult", "child, twenty kilos"),
    (("adult, 20 kg", "no pulse", "epi dose"), "adult", "child, twenty kilos"),
    (("20 kg", "adult", "no pulse", "epi dose"), "adult", "child, twenty kilos"),
    (("adult", "no pulse, 20 kg", "epi dose"), "adult", "child, twenty kilos"),
    (("no pulse, adult", "he's 20 kg", "epi dose"), "adult", "child, twenty kilos"),
    (("no pulse, adult, 44 pounds", "epi dose"), "adult", "child"),
    (("adult, 20 kg", "ondansetron dose IV"), "adult", "child, twenty kilos"),
    (("20 kg", "adult", "ondansetron dose IV"), "adult", "child, twenty kilos"),
    (("adult", "20 kg", "ondansetron dose IV"), "adult", "child, twenty kilos"),
    (("ondansetron dose IV", "adult, 20 kg"), "adult", "child, twenty kilos"),
    (("adult", "ondansetron dose IV", "20 kg"), "adult", "child, twenty kilos"),
    (("adult, 20 kg, seizing", "midazolam dose IM"), "adult", "child, twenty kilos"),
]
IDS = [" / ".join(t) for t, _, _ in BOTH_SAID]


def last(*turns):
    return chat(*turns)[0][-1]


def dose(conv):
    """The dose confirmed, by its entry."""
    out = conv.turn("confirm")
    return out["spoken"], (conv.session._last_entry or {}).get("ems_id")


# ── 168: asked before the dose; the answer wins ──

@needs_pocket
@pytest.mark.parametrize("turns,adult,child", BOTH_SAID, ids=IDS)
def test_both_said_asks_before_a_dose(turns, adult, child):
    a = last(*turns)
    assert a["spoken"] == vr.ASK_AGE and "Confirm" not in a["written"], a["spoken"]


@needs_pocket
@pytest.mark.parametrize("turns,adult,child", BOTH_SAID, ids=IDS)
def test_adult_drops_the_weight(turns, adult, child):
    out, conv = chat(*turns, "adult")
    said = out[-1]["spoken"]
    assert said.endswith(f"{adult}. Confirm?") and "child" not in said and "kilos" not in said, said
    assert conv.record.weight_kg is None and conv.record.estimate_kg is None and not conv.record.patient.is_child
    spoken, entry = dose(conv)
    assert conv.session._last_entry["population"] == "adult", (spoken, entry)


@needs_pocket
@pytest.mark.parametrize("turns,adult,child", BOTH_SAID, ids=IDS)
def test_child_is_the_childs_dose(turns, adult, child):
    out, conv = chat(*turns, "child")
    assert child in out[-1]["spoken"] and "Confirm?" in out[-1]["spoken"], out[-1]["spoken"]
    dose(conv)
    assert conv.session._last_entry["population"] == "peds"


@needs_pocket
@pytest.mark.parametrize("turns,adult,child", BOTH_SAID, ids=IDS)
def test_not_sure_is_the_childs_dose(turns, adult, child):
    out, conv = chat(*turns, "not sure")
    assert child in out[-1]["spoken"] and "Confirm?" in out[-1]["spoken"], out[-1]["spoken"]


@needs_pocket
def test_the_arrest_doses():
    for answer, entry, words in (("adult", "EMS-073", "one milligram"), ("child", "EMS-081", "zero point two milligrams"), ("not sure", "EMS-081", "zero point two milligrams")):
        out, conv = chat("no pulse, adult, 20 kg", "epi dose", answer)
        spoken, got = dose(conv)
        assert got == entry and words in spoken.lower(), (answer, spoken)


@needs_pocket
@pytest.mark.parametrize("turns", [("no pulse, adult, 20 kg",), ("adult, 20 kg", "no pulse"), ("20 kg", "no pulse, adult")])
def test_a_button_asks_too(turns):
    for answer, want in (("adult", "adult"), ("child", "child"), ("not sure", "child")):
        out, conv = chat(*turns)
        assert ARREST in out[-1]["card_ids"]
        assert conv.tap("epinephrine", EPI_USE)["spoken"] == vr.ASK_AGE
        a = conv.turn(answer)["spoken"]
        assert want in a and "Confirm?" in a and ("kilos" in a) == (want == "child"), (answer, a)


@needs_pocket
def test_a_button_outside_an_arrest_asks_too():
    out, conv = chat("adult, 20 kg, seizing")
    x = next(t for t in out[-1]["taps"] if t["drug"] == "midazolam")
    a = conv.tap(x["drug"], x["use"], x.get("route") or "IM")
    assert a["spoken"] == vr.ASK_AGE
    assert "child" not in conv.turn("adult")["spoken"]


@needs_pocket
def test_a_dose_by_weight_asks_the_adults_weight():
    out, conv = chat("adult, 20 kg", "diltiazem dose IV for a-fib", "adult")
    assert [o["spoken"] for o in out[-2:]] == [vr.ASK_AGE, "Weight?"]
    a = conv.turn("20 kg")["spoken"]
    assert a == HOLD, a
    out, conv = chat("adult, 20 kg", "diltiazem dose IV for a-fib", "adult", "80 kg")
    assert "child" not in out[-1]["spoken"] and vr.ASK_AGE not in out[-1]["spoken"] and out[-1]["lane"] == "pocket", out[-1]["spoken"]


# ── 168: not asked again, and the same weight again holds ──

@needs_pocket
@pytest.mark.parametrize("turns", [("no pulse, 20 kg", "adult", "epi dose"), ("no pulse, adult, 20 kg", "epi dose", "adult", "cancel", "epi dose"),
                                   ("adult, 20 kg", "ondansetron dose IV", "adult", "confirm", "ondansetron dose IV"), ("no pulse, 20 kg", "adult", "what next", "epi dose")])
def test_not_asked_again(turns):
    a = last(*turns)["spoken"]
    assert a.endswith("adult. Confirm?"), a


@needs_pocket
@pytest.mark.parametrize("turns", [("no pulse, adult, 20 kg", "epi dose", "adult", "20 kg"), ("adult, 20 kg", "ondansetron dose IV", "adult", "he's 20 kg"),
                                   ("no pulse, 20 kg", "adult", "20 kg", "epi dose"), ("no pulse, 20 kg", "adult, 20 kg", "epi dose"),
                                   ("adult, 20 kg", "ondansetron dose IV", "adult", "20 kg", "ondansetron dose IV"), ("adult, 20 kg", "ondansetron dose IV", "adult", "about 20 kg")])
def test_the_same_low_weight_again_holds(turns):
    out, conv = chat(*turns)
    assert out[-1]["spoken"] == HOLD and out[-1]["lane"] == "hold", out[-1]["spoken"]
    assert "milligram" not in conv.turn("confirm")["spoken"]
    if "no pulse" in turns[0]:
        assert conv.tap("epinephrine", EPI_USE)["spoken"] == HOLD


@needs_pocket
def test_what_ends_the_hold():
    held = ("no pulse, 20 kg", "adult", "20 kg")
    assert last(*held, "80 kg", "epi dose")["spoken"].endswith("eighty kilos. Confirm?")
    assert "child, twenty kilos" in last(*held, "he's a child, 20 kg", "epi dose")["spoken"]
    assert last(*held, "new patient", "no pulse, adult", "epi dose")["spoken"].endswith("adult. Confirm?")


@needs_pocket
def test_a_corrected_weight_settles_it():
    out, conv = chat("adult, 20 kg", "diltiazem dose IV for a-fib", "he's 80 kg")
    assert out[-1]["lane"] == "pocket" and vr.ASK_AGE not in out[-1]["spoken"] and conv.record.weight_kg == 80, out[-1]["spoken"]
    assert "eighty kilos. Confirm?" in last("adult, 20 kg", "ondansetron dose IV", "he's 80 kg")["spoken"]


@needs_pocket
def test_the_use_asked_for_is_kept():
    a = last("a girl, seizing", "midazolam dose IM", "not sure", "20 kg", "adult", "adult")["spoken"]
    assert a.startswith("Midazolam, Anticonvulsant") and a.endswith("adult. Confirm?"), a


# ── what works as before ──

@needs_pocket
def test_an_age_in_years_works_as_before():
    assert "six years, twenty kilos" in last("6 years old, 20 kg", "ondansetron dose IV")["spoken"]
    a = last("30 years old, 20 kg", "ketamine dose IV for pain")["spoken"]
    assert vr.ASK_AGE not in a
    assert vr.ASK_AGE not in last("no pulse, 30 years old, 20 kg", "epi dose")["spoken"]
    assert vr.ASK_AGE not in last("adult, 30 years old, 20 kg", "ondansetron dose IV")["spoken"]


@needs_pocket
def test_one_of_the_two_alone_is_not_asked():
    assert "child, twenty kilos" in last("20 kg", "ondansetron dose IV")["spoken"]
    assert "child, twenty kilos" in last("child, 20 kg", "ondansetron dose IV")["spoken"]
    assert last("adult", "ondansetron dose IV")["spoken"].endswith("adult. Confirm?")
    assert "eighty kilos" in last("adult, 80 kg", "ondansetron dose IV")["spoken"]
    assert "forty kilos" in last("adult, 40 kg", "ondansetron dose IV")["spoken"]
    assert "child, twenty kilos" in last("adult, 20 kg", "he's a child", "ondansetron dose IV")["spoken"]      # already said


# ── 167: "not sure" outside an arrest ──

@needs_pocket
@pytest.mark.parametrize("said", ["not sure", "I don't know", "can't tell", "no idea"])
@pytest.mark.parametrize("ask", [("a girl, seizing", "midazolam dose IM"), ("albuterol dose neb for bronchospasm",)])
def test_not_sure_outside_an_arrest_is_the_childs_dose(ask, said):
    """Asked by the router, and by Pocket itself."""
    out, conv = chat(*ask, said)
    assert out[-2]["spoken"] == vr.ASK_AGE or out[-2]["spoken"].startswith("Adult? Say adult"), out[-2]["spoken"]
    assert out[-1]["spoken"] == "Weight?", out[-1]["spoken"]
    assert "child, twenty kilos" in conv.turn("20 kg")["spoken"]
    dose(conv)
    assert conv.session._last_entry["population"] == "peds"


@needs_pocket
def test_not_sure_is_as_14_years_and_never_above_the_adult():
    sure = chat("a girl, seizing", "midazolam dose IM", "14 years old", "90 kg", "confirm")[0][-1]["spoken"]
    not_sure = chat("a girl, seizing", "midazolam dose IM", "not sure", "90 kg", "confirm")[0][-1]["spoken"]
    assert sure == not_sure and "five milligrams" in sure


@needs_pocket
def test_not_sure_an_arrest_after_it_is_the_adult_card_with_the_childs_dose():
    out, conv = chat("a girl, seizing", "midazolam dose IM", "not sure", "20 kg", "confirm", "no pulse")
    assert out[-1]["card_ids"] == [ARREST], out[-1]["spoken"][:100]
    assert "child, twenty kilos" in conv.turn("epi dose")["spoken"]


@needs_pocket
@pytest.mark.parametrize("kg,above", [("15 kg", False), ("90 kg", True)])
def test_not_sure_a_childs_infusion_above_the_adults_says_the_adults_top(kg, above):
    """EMS-083 and EMS-087 are by weight and print no cap: over 20 kg their top is above the adult's 20 mcg a minute (owner, 2026-12-28; finding 173)."""
    out, conv = chat("a girl, bradycardia", "epinephrine infusion dose for bradycardia", "not sure", kg)
    a = out[-1]
    assert a["lane"] == "pocket" and ("No more than twenty micrograms a minute." in a["spoken"]) == above, a["spoken"]


@needs_pocket
def test_every_other_childs_dose_is_capped_at_the_adults():
    """The signed caps keep a child's dose by weight at or under the adult's; the two with no cap say the adult's top above it."""
    _, conv = chat("adult")
    es = [e for e in conv.api.bank.entries if e.get("signoff") is True and (e.get("rule") or {}).get("max")]
    uncapped = {p["ems_id"] for p in es if p["population"] == "peds" and p["rule"].get("per_kg") and not (p.get("cap") or {}).get("max_single")
                and any(a["population"] == "adult" and (a["drug"], a["route"], a["indication_class"]) == (p["drug"], p["route"], p["indication_class"]) for a in es)}
    assert uncapped == {"EMS-083", "EMS-087"}

"""Finding 173 (owner, 2026-12-28).

A child's epinephrine infusion (EMS-083, EMS-087, and EMS-084 for hypotension) is by weight and prints no cap. It never goes above the adult's top, 20 mcg a minute (EMS-075,
EMS-078). When the weight takes the range above that, the read-back and the dose say so, in the owner's words. After "not sure" too, in place of
the hold. Pocket is not changed."""
from __future__ import annotations

import pytest

import v6_router as vr
from test_v6_pulse_questions import chat, needs_pocket

LINE = "No more than twenty micrograms a minute."
BRADY = "epinephrine infusion dose for bradycardia"
PRESSURE = "epinephrine dose IV for shock"
RANGE = "Epinephrine zero point one to one micrograms per kilogram per minute. Infusion, no single volume."


def both(a):
    """The words said and the words shown carry the line, once, or neither does."""
    n = {a["spoken"].count(LINE), a["written"].count(LINE), a["pocket"]["spoken"].count(LINE), a["pocket"]["text"].count(LINE)}
    assert len(n) == 1 and n <= {0, 1}, a
    return n == {1}


@needs_pocket
@pytest.mark.parametrize("turns,entry", [
    (("14 years old, 90 kg", BRADY), "EMS-083"), (("14 years old, 90 kg", PRESSURE), "EMS-084"), (("child, 21 kg", BRADY), "EMS-083"),
    (("child, 50 pounds", BRADY), "EMS-083"), (("child", BRADY, "90 kg"), "EMS-083"), (("child, about 90 kg", BRADY), "EMS-083"),
    (("a girl, bradycardia", BRADY, "not sure", "90 kg"), "EMS-083"), (("a girl, bradycardia", BRADY, "not sure", "21 kg"), "EMS-083"),
    (("a girl, low blood pressure", PRESSURE, "not sure", "90 kg"), "EMS-084"),
    (("14 years old, 90 kg, anaphylaxis", "epinephrine IV", "infusion"), "EMS-087"),
    (("anaphylaxis, 14 years old, 21 kg", "epi drip", "infusion"), "EMS-087")], ids=str)
def test_above_the_adults_top_the_read_back_says_it(turns, entry):
    out, conv = chat(*turns)
    a = out[-1]
    assert a["lane"] == "pocket" and both(a), a["spoken"]
    assert a["spoken"].endswith(f". {LINE} Confirm?") and a["written"].endswith(f". {LINE} Confirm?")
    assert conv.session._pending["ems_id"] == entry
    d = conv.turn("confirm")
    assert both(d) and d["spoken"] == f"{RANGE} {LINE}", d["spoken"]


@needs_pocket
@pytest.mark.parametrize("turns", [
    ("child, 15 kg", BRADY), ("child, 20 kg", BRADY), ("child, 44 pounds", BRADY), ("a girl, bradycardia", BRADY, "not sure", "15 kg"),
    ("6 years old, 20 kg, anaphylaxis", "epinephrine IV", "infusion"), ("adult, 90 kg", BRADY), ("adult", BRADY)], ids=str)
def test_at_or_under_it_nothing_is_added(turns):
    out, conv = chat(*turns)
    assert out[-1]["lane"] == "pocket" and "Confirm?" in out[-1]["spoken"] and not both(out[-1]), out[-1]["spoken"]
    assert not both(conv.turn("confirm"))


@needs_pocket
@pytest.mark.parametrize("turns", [("14 years old, 90 kg", "ondansetron dose IV"), ("14 years old, 90 kg, no pulse", "epi dose"),
                                   ("14 years old, 90 kg, anaphylaxis", "epi dose")])
def test_no_other_dose_says_it(turns):
    out, conv = chat(*turns)
    assert not both(out[-1]) and not both(conv.turn("confirm"))


@needs_pocket
def test_the_tap_says_it():
    out, conv = chat("14 years old, 90 kg, anaphylaxis")
    x = next(t for t in out[-1]["taps"] if "infusion" in t["use"])
    a = conv.tap(x["drug"], x["use"], x.get("route"))
    assert both(a) and both(conv.turn("confirm")), a["spoken"]


@needs_pocket
def test_the_read_back_said_again_and_a_corrected_weight():
    out, conv = chat("14 years old, 90 kg", BRADY)
    a = conv.turn("purple")                     # not understood: whatever Pocket says, an open read-back never loses the line
    assert "Confirm?" not in a["spoken"] or both(a), a["spoken"]
    out, conv = chat("child, 90 kg", BRADY, "15 kg", "confirm")
    assert not any(LINE in o["spoken"] for o in out[2:]), [o["spoken"] for o in out]


@needs_pocket
def test_the_line_is_the_signed_adult_top():
    """The words say twenty. If the signed adult entries say anything else, there is no line and the dose holds."""
    _, conv = chat("14 years old, 90 kg", BRADY)
    by_id = {e.get("ems_id"): e for e in conv.api.bank.entries}
    for i in ("EMS-075", "EMS-078"):
        assert (by_id[i]["rule"]["max"], by_id[i]["rule"]["units"], by_id[i]["population"], by_id[i]["signoff"]) == (20, "mcg/min", "adult", True)
    assert vr.INFUSION_CAP == {"child": ("EMS-083", "EMS-084", "EMS-087"), "adult": ("EMS-075", "EMS-078"), "max": 20, "units": "mcg/min", "line": LINE}


@needs_pocket
def test_no_childs_dose_by_weight_is_left_with_no_cap():
    """Every signed child's dose by weight prints its own cap, or is one of the three that say the adult's top. EMS-084 (hypotension) was missed at
    first: its use is filed under shock, the adult's under bradycardia."""
    _, conv = chat("adult")
    assert {e["ems_id"] for e in conv.api.bank.entries if e.get("signoff") is True and e["population"] == "peds" and (e.get("rule") or {}).get("per_kg")
            and not (e.get("cap") or {}).get("max_single")} == set(vr.INFUSION_CAP["child"])


@needs_pocket
@pytest.mark.parametrize("change", [{"max": 10}, {"line": None}, {"adult": ("EMS-075", "EMS-999")}])
def test_with_no_line_for_it_the_dose_holds(monkeypatch, change):
    monkeypatch.setattr(vr, "INFUSION_CAP", {**vr.INFUSION_CAP, **change}, raising=False)
    out, conv = chat("14 years old, 90 kg", BRADY)
    assert out[-1]["lane"] == "hold" and "microgram" not in conv.turn("confirm")["spoken"]

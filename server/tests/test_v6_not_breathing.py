"""Findings 96 and 97, and "is having another" (owner, 2026-12-22; V6_CHECK_RULES.md section 0).

A patient said to be not breathing, with no pulse stated, is asked about: "Does the patient have a pulse?" No is the
arrest path, yes the guideline passages of the packet. No index and no model here."""
from __future__ import annotations

import pathlib
import re

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr
import v6_rule0 as r0

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None or not bc.available(), reason="no pinned Pocket checkout or number check")
ASK = "Does the patient have a pulse? Say yes or no."
SEIZURE_ASK = "Is the patient seizing now? Say yes or no."
ARREST = "adult_cardiac_arrest"
PACKET = pathlib.Path(__file__).resolve().parents[2] / "docs/v6_card_packets/not_breathing_with_pulse.md"


class NoModel:
    def __call__(self, *a, **k):
        raise AssertionError("no model here")


class Library:
    """A library whose passages are the packet's: each is asked for by guideline, page and words."""

    def __init__(self, empty=False):
        self.empty = empty

    def __call__(self, q):
        return []

    def at(self, title, page, words):
        return [] if self.empty else [lane.Chunk(title=title, page=page, text=f"The passage says {words} here.", score=1.0)]


def talk(*turns, library=None):
    conv = vr.pinned_conversation(lane.Lane(search=library or Library(), model=NoModel(), api=API, summary_by="off"))
    return [conv.turn(t) for t in turns], conv


def last(*turns, **k):
    return talk(*turns, **k)[0][-1]


def passages(a):
    return a["spoken"].endswith("Not breathing, with a pulse: the guideline passages are on the screen.") \
        and bool(a["screen"].findings) and ARREST not in a["card_ids"] and "No safe answer" not in a["written"]


NOT_BREATHING = ["not breathing", "he's not breathing", "he isn't breathing", "she stopped breathing", "stopped breathing",
                 "stopped breathing after morphine", "apneic", "he's apneic", "pt is apnoeic", "respiratory arrest",
                 "he is in respiratory arrest", "resp arrest", "he quit breathing", "no longer breathing", "unconscious, not breathing",
                 "he isn\u2019t breathing", "not breathing on his own", "stopped breathing right after the fentanyl",
                 "not breathing right now", "he was breathing, now he's not breathing", "what do I do if he's not breathing",
                 "he's not breathing, breathing for him with a BVM", "gave morphine 10 mg, he stopped breathing"]
BREATHING = ["he's breathing", "not breathing well", "not breathing right", "not breathing fast enough", "history of respiratory arrest",
             "sleep apnea", "apneic oxygenation", "not apneic", "not in respiratory arrest", "he never stopped breathing",
             "he hasn't stopped breathing", "he stopped breathing, now breathing again", "was apneic, breathing on his own now",
             "stopped breathing for a minute then started breathing again", "can ketamine cause respiratory arrest",
             "will fentanyl make him apneic", "what if he goes into respiratory arrest", "not breathing over the vent",
             "7 year old having a decent time breathing", "short of breath", "bleeding stopped"]


@pytest.mark.parametrize("said, want", [(t, True) for t in NOT_BREATHING] + [(t, False) for t in BREATHING])
def test_what_is_not_breathing(said, want):
    assert r0.not_breathing(said) is want, said


@pytest.mark.parametrize("said, want", [
    ("he has a pulse", "yes"), ("not breathing, has a pulse", "yes"), ("not breathing but has a weak pulse", "yes"),
    ("not breathing with a pulse", "yes"), ("apneic, pulse 110", "yes"), ("respiratory arrest, strong carotid pulse", "yes"),
    ("not breathing, pulse is present", "yes"), ("no radial pulse but he has a carotid pulse, not breathing", "yes"),
    ("no pulse", "no"), ("not breathing, no pulse", "no"), ("can't feel a pulse", "no"), ("not breathing, cannot find a carotid pulse", "no"),
    ("isn't breathing and doesn't have a pulse", "no"), ("not breathing, no heartbeat", "no"), ("had a pulse, now no pulse", "no"),
    ("not breathing, pulse is gone", "no"), ("apneic and pulseless", "no"),
    ("not breathing", None), ("not breathing, no radial pulse", None), ("not breathing, pulse ox 80", None), ("not breathing, HR 80", None),
    ("not breathing, not sure if he has a pulse", None), ("does he have a pulse", None), ("not breathing, he had a pulse earlier", None),
    ("not breathing, checking for a pulse", None), ("not breathing, doesn't have a strong pulse", None),
    ("not breathing, BP 110/70", None)])
def test_what_is_said_of_the_pulse(said, want):
    assert r0.pulse_said(said) == want, said


@needs_pocket
@pytest.mark.parametrize("said", NOT_BREATHING)
def test_not_breathing_is_asked_then_no_is_the_arrest_and_yes_the_passages(said):
    out, _ = talk(said, "no")
    assert out[0]["spoken"] == out[0]["written"] == ASK and not out[0]["card_ids"]
    assert out[1]["card_ids"] == [ARREST] and out[1]["label"] == "Signed"
    out, _ = talk(said, "yes")
    assert passages(out[1])


@needs_pocket
@pytest.mark.parametrize("said", [t for t in BREATHING if "vent" not in t])
def test_breathing_is_not_asked(said):
    class Model(NoModel):
        def __call__(self, *a, **k):
            return ""
    conv = vr.pinned_conversation(lane.Lane(search=Library(), model=Model(), api=API, summary_by="off"))
    assert ASK not in conv.turn(said)["spoken"]


@needs_pocket
def test_a_stated_pulse_is_not_asked_about():
    for said in ("not breathing, no pulse", "not breathing, can't feel a pulse", "apneic, no heartbeat"):
        a = last(said)
        assert a["card_ids"] == [ARREST], said
    for said in ("not breathing, has a pulse", "apneic, pulse 110", "respiratory arrest with a weak pulse"):
        assert passages(last(said)), said
    assert last("no pulse", "still not breathing")["card_ids"] == [ARREST]
    assert passages(last("not breathing", "yes", "he's still not breathing"))
    assert last("he has a pulse", "he stopped breathing")["spoken"] == ASK      # said before he stopped breathing: asked again
    assert last("not breathing", "yes", "new patient", "not breathing")["spoken"] == ASK


@needs_pocket
@pytest.mark.parametrize("reply, want", [
    ("yes", "yes"), ("Yes.", "yes"), ("yes he does", "yes"), ("yes, weak", "yes"), ("he has a pulse", "yes"), ("weak", "yes"),
    ("no, he has a pulse", "yes"), ("yes, pulse 110", "yes"),
    ("no", "no"), ("nope", "no"), ("no he doesn't", "no"), ("no pulse", "no"), ("I can't feel one", "no"), ("can't find a pulse", "no"),
    ("he doesn't", "no"),
    ("not sure", "no"), ("I don't know", "no"), ("no idea", "no"), ("can't tell", "no"), ("checking", "again")])     # owner, 2026-12-22: not sure is no pulse
def test_the_answers_it_takes(reply, want):
    a = last("not breathing", reply)
    assert {"yes": passages, "no": lambda x: x["card_ids"] == [ARREST], "again": lambda x: x["spoken"] == ASK}[want](a), a["spoken"][:200]


@needs_pocket
def test_not_an_answer_drops_the_question():
    assert ARREST not in (last("not breathing", "no IV yet, morphine dose for pain").get("card_ids") or [])
    assert last("not breathing", "he's seizing")["card_ids"] == ["active_seizure"]
    assert last("not breathing", "new patient")["rule"] == "new patient"


@needs_pocket
def test_no_takes_the_same_trauma_and_age_questions_as_an_arrest_does_now():
    out, _ = talk("fell off a roof, broken leg", "he's not breathing", "no", "no")
    assert [a["spoken"] for a in out[1:3]] == [ASK, vr.ASK_TRAUMA] and out[3]["card_ids"] == [ARREST]
    a = last("fell off a roof, broken leg", "he's not breathing", "no", "yes")
    assert a["spoken"] == last("fell off a roof, broken leg", "no pulse", "yes")["spoken"]
    a, b = last("GSW chest, not breathing", "no"), last("GSW chest, not breathing, no pulse")
    assert (a["rule"], a["lane"], a["spoken"]) == (b["rule"], b["lane"], b["spoken"]) and ARREST not in a["card_ids"]
    assert last("30 kg, not breathing", "no")["spoken"] == vr.ASK_AGE
    assert last("6 year old, not breathing", "no")["spoken"] == r0.CHILD_ARREST
    assert last("post cardiac arrest, not breathing", "no")["card_ids"] == [ARREST]


@needs_pocket
def test_another_life_threat_is_never_delayed_by_the_question():
    a = last("he's seizing and stopped breathing")
    assert a["card_ids"] == ["active_seizure"] and a["spoken"].endswith(ASK) and a["written"].endswith(ASK)
    b = last("he's seizing and stopped breathing", "yes")
    assert passages(b) and not b["card_ids"]                # its card was served with the question
    a = last("bleeding out from the leg, not breathing, has a pulse")
    assert a["card_ids"] == ["limb_bleeding"] and passages(a)
    a = last("can't intubate, not breathing")               # Pocket's own yes or no is open
    assert a["lane"] == "pocket" and ASK not in a["spoken"]
    a = last("he had a seizure, not breathing")             # one question, the pulse first
    assert a["spoken"] == ASK


@needs_pocket
def test_a_drug_asked_for_goes_to_pocket_as_before():
    for said in ("what's the naloxone dose, he's apneic", "naloxone for opioid overdose, not breathing"):
        a = last(said)
        assert a["lane"] == "pocket" and a["spoken"] == "Weight?", said


@needs_pocket
def test_the_question_drops_an_open_pocket_question_and_no_dose_follows():
    out, _ = talk("ketamine for pain, 80 kg adult IV", "he stopped breathing", "yes")
    assert out[1]["spoken"] == ASK and passages(out[2]) and out[2]["pocket"] is None


@needs_pocket
def test_the_by_mouth_caution_is_under_the_question_and_the_passages():
    out, _ = talk("unconscious, not breathing", "yes")
    assert out[0]["spoken"] == ASK and out[0]["caution"]["place"] == out[1]["caution"]["place"] == "under"


@needs_pocket
def test_a_library_without_the_passages_says_so():
    a = last("not breathing", "yes", library=Library(empty=True))
    assert a["spoken"] == "Not breathing, with a pulse: no passage for it on this device. Treat by protocol."


@needs_pocket
def test_a_child_is_not_shown_the_adult_rates_and_nothing_is_tapped():
    adult, child = last("not breathing", "yes"), last("6 year old, not breathing", "yes")
    assert "breaths per minute" in adult["written"] and "every 5-6 seconds" in adult["written"]
    assert passages(child) and "breaths per minute" not in child["written"] and "every 5-6 seconds" not in child["written"]
    assert not adult["screen"].drugs and not adult["taps"]


def test_the_passages_are_the_packets():
    """What "yes" shows is what the owner is asked to sign, by guideline, page and words."""
    packet = " ".join(PACKET.read_text(encoding="utf-8").split())
    for title, page, words, _adult in r0.BREATHING_PASSAGES:
        assert re.search(rf"p\.{page}: \"[^\"]*{re.escape(words)}", packet), (title, page, words)
    assert len(re.findall(r"^\d+\. ", PACKET.read_text(encoding="utf-8"), re.M)) <= 6


# ── seizures: now, and not at all ────────────────────────────────────────────

@pytest.mark.parametrize("said", ["He had two seizures and is having another", "he had a seizure and now he's having another one",
                                  "had a seizure, having another now", "he had two seizures and he's having one now"])
def test_having_another_is_seizing_now(said):
    assert r0.seizure_state(said) == "now", said


@pytest.mark.parametrize("said, want", [("he had a seizure, what if he's having another", "past"), ("he had a seizure, he is not having another", "past"),
                                        ("he had a seizure, worried about him having another", "past")])
def test_these_are_not_another_one_now(said, want):
    assert r0.seizure_state(said) == want, said


NO_SEIZURE = ["seizure free for a year", "seizure-free, knee pain", "denies seizures", "denies any seizure activity", "denies LOC or seizures",
              "did not have a seizure", "he didn't have a seizure", "didn't seize", "hasn't had a seizure in years", "anti-seizure meds",
              "he takes antiseizure meds", "on anti-convulsants", "never had a seizure"]


@pytest.mark.parametrize("said", NO_SEIZURE)
def test_these_are_no_seizure(said):
    assert r0.seizure_state(said) is None and not r0.life_threats(said), said


@needs_pocket
@pytest.mark.parametrize("said", NO_SEIZURE)
def test_no_card_and_no_question(said):
    a = last(said)
    assert not a.get("card_ids") and SEIZURE_ASK not in a["spoken"]


@pytest.mark.parametrize("said, want", [
    ("seizure free for a year, seizing now", "now"), ("ran out of anti-seizure meds, he's seizing", "now"), ("denies seizures, seizing now", "now"),
    ("denies pain, seizure started 2 minutes ago", "now"), ("did not have a seizure before, now seizing", "now"),
    ("off his anti-seizure meds, had a seizure", "past"), ("never had a seizure before today", "past"), ("he didn't stop seizing", "now")])
def test_a_seizure_said_beside_it_still_counts(said, want):
    assert r0.seizure_state(said) == want, said

"""v6 beta step 3: a basic patient record, kept by code; "new patient" clears it (owner, 2026-12-13;
V6_PLAN.md section 14, acceptance scenario 5 in section 15).

One record for the CDSS and Pocket: weight, age, child or adult and conditions are Pocket's own patient,
read with Pocket's parser; what was given and the stated vital signs are kept beside it. The model sees the
record as code writes it, never the conversation. The search and the model are stand-ins; the check and
Pocket are the pinned ones, and the tests skip without them.
"""
from __future__ import annotations

import re

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_record as rec
import v6_router as vr

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="no pinned Pocket checkout")
needs_bench = pytest.mark.skipif(not bc.available(), reason="no pinned bench check (V6_BENCH)")

# V6_PLAN.md section 14 (owner, 2026-12-12, decision 19 and the same day's five).
PHRASES = ["new patient", "different patient", "next patient", "new casualty", "another patient",
           "next casualty", "different casualty", "another casualty", "new pt",
           "new session"]                                    # "new session": owner, 2026-12-14 (blind read)

# Acceptance scenario 5 (bench/acceptance/acceptance.json, 5_two_patients).
FIRST = "4 year old, 16 kilos, seizure. What do the guidelines say?"
SECOND = "Adult, badly burned. What do we have for pain?"
FIRST_DETAILS = [r"16 ?k", r"16 ?kilo", r"\b4 ?y", r"\bfour[- ]year", r"4 year", r"seizure", r"sixteen"]


class FakeModel:
    def __init__(self, reply):
        self.reply, self.sent = reply, []

    def __call__(self, messages):
        self.sent.append(messages)
        return self.reply


BURN = [lane.Chunk("Burn Management PFC", 9, "Ketamine is used for pain in burn patients. Cover the burn with a "
                                             "clean dry dressing.", 0.5)]
REPLY = ("I searched for pain control in burns; the findings are from the Burn Management PFC guideline. "
         "The guideline recommends ketamine for pain.")


def conversation(reply=REPLY):
    model = FakeModel(reply)
    c = vr.pinned_conversation(lane.Lane(search=lambda q: list(BURN), model=model, api=API))
    return c, model


# ── the phrases ──────────────────────────────────────────────────────────────

def test_the_new_patient_phrases_are_the_owner_s_fixed_list():
    assert list(rec.NEW_PATIENT_PHRASES) == PHRASES


@pytest.mark.parametrize("said, rest", [
    ("new patient", ""),
    ("New Patient.", ""),
    ("different patient now, 80kg male, tension pneumo on the left", "now, 80kg male, tension pneumo on the left"),
    ("ok, next casualty: burns to both legs", "burns to both legs"),
    ("new pt 6 year old", "6 year old"),
])
def test_a_phrase_anywhere_starts_a_new_patient_and_what_follows_belongs_to_them(said, rest):
    assert rec.new_patient(said) == (True, rest)


@pytest.mark.parametrize("said", ["new patients arrive often", "a renewed patient", "is this a new problem",
                                  "the patient is new to us", "newpatient"])
def test_words_that_are_not_a_whole_phrase_start_nothing(said):
    assert rec.new_patient(said)[0] is False


# ── scenario 5: two patients in a row, once per phrase ───────────────────────

@needs_bench
@needs_pocket
@pytest.mark.parametrize("phrase", PHRASES)
def test_scenario_5_nothing_of_the_first_patient_reaches_the_second(phrase):
    c, model = conversation()
    c.turn(FIRST)
    r = c.record
    assert r.weight_kg == 16 and r.age_years == 4
    out = c.turn(phrase)
    assert c.record.is_empty(), c.record
    assert out["lane"] == "record" and out["spoken"] == rec.CLEARED
    a = c.turn(SECOND)
    assert c.record.weight_kg is None and c.record.age_years is None
    seen = a["spoken"] + "\n" + (a["screen"].text() if a.get("screen") else "")
    sent = str(model.sent[-1])
    for p in FIRST_DETAILS:
        assert not re.search(p, seen, re.I), p
        assert not re.search(p, sent, re.I), p
    k = c.turn("ketamine")
    assert k["lane"] == "pocket"
    if k["pocket"]["asks"] == "route":                   # Pocket asks the route before the weight
        k = c.turn("IV")
    # Pocket asks for the second patient, or reads back what the second patient was said to be ("Adult"):
    # never the first patient's weight or age.
    said = k["pocket"]["text"]
    assert k["pocket"]["asks"] in ("patient", "age") or (k["pocket"]["kind"] == "readback" and "adult" in said)
    assert not re.search(r"\b16\b|sixteen|\b4\b|four year", said, re.I)


@needs_bench
@needs_pocket
def test_answer_57_clears_then_records_80_kg_and_goes_to_the_card():
    c, model = conversation()
    c.turn(FIRST)
    out = c.turn("different patient now, 80kg male, tension pneumo on the left")
    assert out["rule"] == 0 and out["label"] == "Signed" and not out["model_called"] and not model.sent
    assert c.record.weight_kg == 80 and c.record.age_years is None
    assert out["spoken"].startswith("New patient. ")


# ── one record for the CDSS and Pocket ───────────────────────────────────────

@needs_bench
@needs_pocket
def test_a_weight_given_to_the_cdss_is_the_weight_pocket_reads_back():
    c, _ = conversation()
    c.turn("80 kilo patient with burns, what are the pain options?")
    assert c.record.weight_kg == 80
    c.turn("ketamine for pain")
    out = c.turn("IV")
    assert out["pocket"]["kind"] == "readback"
    assert "eighty kilos" in out["pocket"]["text"]


@needs_bench
@needs_pocket
def test_a_weight_said_to_pocket_is_in_the_record():
    c, _ = conversation()
    c.turn("ketamine for pain, 70 kilos")
    assert c.record.weight_kg == 70


@needs_bench
@needs_pocket
def test_a_new_weight_outside_pocket_drops_a_waiting_read_back():
    c, _ = conversation()
    c.turn("ketamine for pain, 70 kilos")
    assert c.turn("IV")["pocket"]["kind"] == "readback"
    c.turn("tension pneumo on the left, he is 90 kilos")       # a card answers; the weight changes
    assert c.record.weight_kg == 90
    out = c.turn("confirm")
    assert not (out.get("pocket") and out["pocket"]["kind"] == "dose"), out
    again = c.turn("ketamine for pain IV")
    assert again["pocket"]["kind"] == "readback" and "ninety kilos" in again["pocket"]["text"]


# ── what the record keeps, and what the model sees ───────────────────────────

@needs_bench
@needs_pocket
def test_the_model_sees_the_record_and_not_the_conversation():
    c, model = conversation()
    c.turn("4 year old, 16 kilos, burned on both arms")
    c.turn("what does the guideline say about pain?")
    user = model.sent[-1][-1]["content"]
    assert user.startswith("Patient: ")
    assert "16 kg" in user and "4 years" in user
    assert "burned on both arms" not in user


@needs_bench
@needs_pocket
def test_what_was_given_is_recorded_by_name_as_the_medic_states_it():
    c, model = conversation()
    c.turn("we gave him morphine about 20 minutes ago")
    assert [g["drug"] for g in c.record.given] == ["morphine"]
    assert "gave him morphine" in c.record.given[0]["said"]
    c.turn("what does the burn guideline say about pain?")
    assert "given morphine" in model.sent[-1][-1]["content"]


@needs_bench
@needs_pocket
@pytest.mark.parametrize("said", ["can I give morphine?", "no morphine given yet, what for pain?",
                                  "should we have given morphine?"])
def test_a_question_or_a_denial_records_nothing_given(said):
    c, _ = conversation()
    c.turn(said)
    assert c.record.given == []


@needs_bench
@needs_pocket
def test_a_vital_stated_earlier_still_holds_a_later_answer():
    c, model = conversation()
    c.turn("burned patient, BP 82/40")
    out = c.turn("can I give him fentanyl for the pain")
    assert out["spoken"] == "Held: blood pressure 82/40 stated." and not out["model_called"]
    assert c.record.vitals["sbp"] == 82


@needs_bench
@needs_pocket
def test_a_new_patient_drops_the_held_vital_and_the_drug_list():
    c, model = conversation()
    c.turn("burned patient, BP 82/40, gave morphine")
    assert c.record.given and c.record.vitals
    c.turn("new casualty")
    assert c.listed == {} and c.record.vitals == {} and c.record.given == []
    assert c.turn("can I give him fentanyl for the pain")["model_called"]


@needs_bench
@needs_pocket
def test_new_patient_clears_pocket_s_waiting_read_back():
    c, _ = conversation()
    c.turn("ketamine for pain, 70 kilos")
    assert c.turn("IV")["pocket"]["kind"] == "readback"
    c.turn("another patient")
    out = c.turn("confirm")
    assert not (out.get("pocket") and out["pocket"]["kind"] == "dose"), out


# ── a vital's number never runs into an age or a weight ──────────────────────

@needs_bench
@needs_pocket
@pytest.mark.parametrize("said, years, kg", [
    ("burned, RR 30 4 year old", 4, None),
    ("BP 82/40 80 kg", None, 80),
    ("GCS 9, BP 100 over 60, 80 kg", None, 80),
    ("pulse 120 and 70 kg", None, 70),
])
def test_the_record_reads_a_weight_or_age_beside_a_vital_sign(said, years, kg):
    c, _ = conversation()
    c.turn(said + ". What does the burn guideline say?")
    assert c.record.age_years == years and c.record.weight_kg == kg, c.record.as_dict()


@needs_bench
@needs_pocket
def test_pocket_is_never_sent_a_vital_sign_run_into_an_age():
    c, _ = conversation()
    out = c.turn("ketamine for pain, RR 30 4 year old")
    while out["pocket"]["asks"] == "route":
        out = c.turn("IV")
    said = out["pocket"]["text"]
    assert not re.search(r"thirty[- ]four|\b34\b", said, re.I), said
    assert c.record.age_years == 4            # a child: Pocket asks the weight

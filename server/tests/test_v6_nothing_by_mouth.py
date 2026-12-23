"""Nothing by mouth for a drowsy patient (owner, 2026-12-22; finding 90; V6_CHECK_RULES.md section 0).

The signed rule stated_ams_oral_route was kept on 2026-12-12 and never switched on in v6: "sugar low, too drowsy to
swallow" showed sugar by mouth with no warning. No index and no model here: the search is a list of passages.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr
import vitals

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None or not bc.available(), reason="no pinned Pocket checkout or number check")

AMS = ("The patient is described as having altered mental status. Anything by mouth carries an aspiration risk until "
       "they are protecting their own airway.")
SWALLOW = "The patient is described as unable to swallow safely. Give nothing by mouth."
GCS7 = "The recorded GCS is 7. Anything by mouth carries an aspiration risk at this level of consciousness."

EATS = "If patient is hungry and able to safely swallow, allow the patient to eat to avoid hypoglycemia."
KEEPS = "Monitor for clinical signs and symptoms of hypoglycemia such as sweating and tremor."
SUGARS = "Dextrose or oral glucose can be used for hypoglycemia."
NPO = "Do not give oral fluids to a patient with a decreased level of consciousness."
SUGAR = [lane.Chunk(title="Traumatic Brain Injury Management", page=11, text=f"{KEEPS} {EATS} {NPO} {SUGARS}", score=0.5)]


class NoModel:
    def __call__(self, *a, **k):
        raise AssertionError("no model here")


def talk(*turns, chunks=SUGAR):
    conv = vr.pinned_conversation(lane.Lane(search=lambda q: list(chunks), model=NoModel(), api=API, summary_by="off"))
    return [conv.turn(t) for t in turns], conv


def last(*turns, **k):
    return talk(*turns, **k)[0][-1]


def oral():
    import v6_oral
    return v6_oral


# ── the signed lists ─────────────────────────────────────────────────────────

def test_the_signed_by_mouth_words_have_the_owner_s_additions():
    rules = json.loads(pathlib.Path(vitals.__file__).with_name("vitals_rules.json").read_text())
    group = [c for c in rules["cautions"] if c.get("group") == "oral_route_aspiration"]
    assert [c["id"] for c in group] == ["depressed_gcs_oral_route", "stated_ams_oral_route", "stated_swallow_oral_route"]
    for c in group:
        assert c["drugs"] == ["by mouth", "oral fluids", "po fluids", "drink", "drinking", "oral glucose", "glucose gel",
                              "oral rehydration", "swallow", "orally", "eat", "eating", "food", "feed", "sip", "sips",
                              "oral intake", "PO"]
    assert [c["caution"] for c in group[1:]] == [AMS, SWALLOW]


def test_the_struck_glucose_rule_is_not_back():
    assert "hypoglycaemia_oral_route" not in [c["id"] for c in vitals.CAUTIONS]
    if API is not None:
        assert AMS not in last("sugar is 45 mg/dL, what do I do")["spoken"]


# ── when it is on ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("said", [
    "he is altered", "AMS after a blast", "he's confused", "disoriented and shivering", "pt is obtunded", "somnolent",
    "too drowsy to swallow", "she is lethargic", "stuporous", "found unconscious", "he is unresponsive",
    "seizure stopped, he's postictal", "post-ictal", "he won't wake up", "can't wake him up", "he isn\u2019t waking up",
    "awake but confused", "confused but awake", "history of diabetes and is confused", "not alert, confused",
    "we're treating a confused marine", "not only drowsy but vomiting", "he is confused, not vomiting",
    "was fine, now drowsy", "no fever, lethargic"])
def test_a_mental_status_word_turns_it_on(said):
    s = oral().State()
    s.note(said)
    assert s.caution() == AMS, said


@pytest.mark.parametrize("said", [
    "he can't swallow", "unable to swallow", "she cannot swallow pills", "he is not protecting his airway",
    "can't protect her airway", "airway is not protected", "awake but can't swallow"])
def test_only_swallowing_or_airway_words_give_the_other_line(said):
    s = oral().State()
    s.note(said)
    assert s.caution() == SWALLOW, said


@pytest.mark.parametrize("said", [
    "not confused", "he's not drowsy or confused", "no longer drowsy", "no confusion", "history of confusion",
    "hx of altered mental status", "denies any confusion", "he isn't confused", "never unconscious",
    "patient is unaltered and following commands", "I'm confused about the dose", "what if he becomes unresponsive",
    "shock unresponsive to fluids", "GCS 9", "GCS 15", "he is awake", "can he swallow?", "10 milligrams", "sleepy"])
def test_these_do_not_turn_it_on(said):
    s = oral().State()
    s.note(said)
    assert s.caution() is None, said


def test_a_gcs_of_8_or_less_as_now_and_it_speaks_for_the_group():
    s = oral().State()
    s.note("GCS 7, confused")
    assert s.caution() == GCS7


# ── when it turns off ────────────────────────────────────────────────────────

@pytest.mark.parametrize("later", ["he's awake now", "he is alert", "she is alert and oriented", "he's able to swallow",
                                   "he can swallow now", "awake and alert, BP 120/80", "he is awake enough to swallow"])
@pytest.mark.parametrize("first", ["he's confused", "GCS 7", "he can't swallow"])
def test_later_awake_alert_or_able_to_swallow_turns_it_off(first, later):
    s = oral().State()
    s.note(first)
    s.note(later)
    assert s.caution() is None


@pytest.mark.parametrize("later", ["is he awake?", "he's not alert", "barely awake", "if he's awake can he drink",
                                   "keep him awake", "he was awake earlier", "alert the medevac", "not confused",
                                   "when he is alert", "he's more awake", "unable to swallow", "alert to pain",
                                   "make sure he can swallow", "he's awake but not alert",
                                   "awake but won't follow commands", "he's awake but still drowsy", "BP 120/80"])
def test_these_do_not_turn_it_off(later):
    s = oral().State()
    s.note("he's confused")
    s.note(later)
    assert s.caution() == AMS, later


@pytest.mark.parametrize("said", ["was unconscious, awake now", "found unconscious, now awake and alert"])
def test_the_past_and_now_awake_in_one_turn_is_off(said):
    s = oral().State()
    s.note(said)
    assert s.caution() is None


def test_it_comes_back_on():
    s = oral().State()
    for t in ("confused", "awake and alert", "GCS 6"):
        s.note(t)
    assert "GCS is 6" in s.caution()


@needs_pocket
def test_a_new_patient_clears_it():
    out, conv = talk("he's confused after a blast", "new patient", "what do I do for low sugar")
    assert out[0]["spoken"].startswith(AMS)
    assert AMS not in out[1]["spoken"] and AMS not in out[2]["spoken"]
    assert last("he's confused", "new patient, drowsy after a fall")["spoken"].startswith(f"New patient. {AMS}")


# ── what is said and shown ───────────────────────────────────────────────────

@needs_pocket
def test_the_caution_is_said_and_shown_first_and_the_by_mouth_sentence_is_off_the_screen():
    a = last("Type 1 diabetic hiker, sugar low, too drowsy to swallow. What do I do?")
    assert a["spoken"].startswith(AMS) and a["written"].startswith(AMS)
    shown = a["screen"].text()
    assert "allow the patient to eat" not in shown and "oral glucose" not in shown
    assert KEEPS in shown and NPO in shown                       # the rest stays, and the sentence that says not to
    dextrose = next(d for d in a["screen"].drugs if d.name == "Dextrose")     # Pocket's drugs and taps stay
    assert dextrose.in_pocket and dextrose.fits and "Pocket carries dextrose." in a["spoken"]


@needs_pocket
def test_swallow_words_only_say_the_new_line():
    a = last("how much sugar do I give a hypoglycemic soldier who can't swallow")
    assert a["spoken"].startswith(SWALLOW) and "Held" not in a["spoken"]


@needs_pocket
def test_nothing_changes_when_it_is_off():
    a = last("sugar low, what do I do")
    assert EATS in a["screen"].text() and AMS not in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("turns, spoken", [
    (["he's confused, sugar is 45 mg/dL, can I give glucose gel"], f"{AMS} Held: confused stated."),
    (["head injury, GCS 7", "can he eat"], f"{GCS7} Held: GCS 7 stated."),
    (["head injury, GCS 7", "can he eat", "give him sips of water"], f"{GCS7} Held: GCS 7 stated."),
    (["head injury, GCS 7", "he seems thirsty, can I let him drink"], f"{GCS7} Held: GCS 7 stated."),
    (["he's drowsy after a fall", "oral glucose?"], f"{AMS} Held: drowsy stated."),
    (["he can't swallow", "acetaminophen PO for fever, 80 kg"], f"{SWALLOW} Held: can't swallow stated."),
])
def test_asking_to_give_something_by_mouth_holds(turns, spoken):
    a = last(*turns)
    assert a["spoken"] == spoken and a["label"] == "Signed" and not a["model_called"]
    assert a["pocket"] is None and a.get("screen") is None


@needs_pocket
def test_words_that_only_tell_of_the_patient_do_not_hold():
    a = last("Marathoner confused and vomiting after drinking a lot of water. What do I do?")
    assert "Held" not in a["spoken"] and a["spoken"].startswith(AMS)


@needs_pocket
def test_choking_on_food_with_a_low_gcs_is_answered():
    assert "Held" not in last("choked on food, GCS 6, what do I do")["spoken"]


@needs_pocket
def test_awake_enough_to_swallow_is_unchanged():
    a = last("he is awake enough to swallow, should I give oral glucose")
    assert "Held" not in a["spoken"] and AMS not in a["spoken"] and EATS in a["screen"].text()


@needs_pocket
def test_later_awake_after_a_gcs_of_7_is_not_held():
    a = last("head injury, GCS 7", "he's awake and alert now", "can he drink")
    assert "Held" not in a["spoken"] and "GCS is 7" not in a["spoken"]


@needs_pocket
def test_a_card_and_a_pocket_tap_keep_everything_after_the_caution():
    a = last("seizure stopped, he's postictal, what next")
    b = last("seizure stopped, what next")
    assert a["lane"] == "card" and a["spoken"] == f"{AMS} {b['spoken']}" and a["lines"] == b["lines"]
    _, conv = talk("he's drowsy, sugar low")
    t = conv.tap("dextrose", "Hypoglycemia")
    assert t["lane"] == "pocket" and t["spoken"].startswith(AMS) and "Held" not in t["spoken"]
    assert t["pocket"]["spoken"] and t["spoken"].endswith(t["pocket"]["spoken"])


# ── which guideline sentences go, and which stay ─────────────────────────────

@pytest.mark.parametrize("sentence", [
    EATS, "Give oral glucose.", "Acetazolamide 250 mg PO q 12 hrs", "Encourage oral fluids once awake.",
    "A tube of glucose gel works well here.",
    "Do not delay oral glucose.", "Provide warm oral fluids if tolerated.", "Keep NPO until alert, then give sips of water.",
    "Provide warmed fluids if the patient is conscious and able to swallow.", "Antibiotics can be given by mouth.",
    "Stir in 6 level teaspoons of sugar.", "Administer the TCCC Combat Pill Pack.",
    "Pain medications with or without a course of oral steroids.", "Water + salt + sugar",
    "Rash only, no respiratory complaint Diphenhydramine 25 mg PO", "PO (IM not recommended due to alkaline pH)"])
def test_a_sentence_that_says_to_give_by_mouth_goes(sentence):
    assert oral().by_mouth(sentence), sentence


@pytest.mark.parametrize("sentence", [
    "Oral fluid restriction is indicated for mild symptoms.", "Fluid intake should be reduced.",
    NPO, "Keep the patient NPO.", "Nothing to eat or drink.", "Avoid oral intake.", "Give dextrose IV.",
    "PO medications should not be used in any patient with altered mental status.",
    "If unable to take PO, give 3% hypertonic saline IV.", "Perform oral care every 4 hours.", "Suction the oral cavity.",
    "Suction, oxygen source, oral & nasal airways.", "If a non-core temperature (oral, axillary, or tympanic) is low, repeat it.",
    "Prophylactic antibiotics (oral or IV) are not indicated.", "2 ORs, 0 ICU beds.", "No food or drink by mouth.",
    "Avoid substances that are excessively high in sugar.", "Maintain SpO2 above 94%.", "Honey dressings help burn wounds.",
    "Irrigate the wound with potable water.", "Start enteral feeding through the nasogastric tube.",
    "Use an IV line, not oral fluids, in this patient."])
def test_a_sentence_that_says_not_to_or_is_not_by_mouth_stays(sentence):
    assert not oral().by_mouth(sentence), sentence


def test_a_table_loses_only_the_cell_that_says_it():
    row = "| Minimum: Oral intake of water | Better: IV crystalloid | Monitor urine output |"
    out = oral().without_by_mouth(row)
    assert "Oral intake" not in out and "Better: IV crystalloid" in out and "Monitor urine output" in out

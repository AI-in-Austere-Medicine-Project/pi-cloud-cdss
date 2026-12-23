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
    """The last answer of the conversation."""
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
                              "oral intake", "PO", "water", "juice", "soda", "coffee", "tea", "milk",
                              "pill", "tablet", "sugar", "honey", "candy", "Gatorade", "sports drink", "ORS", "ice chips"]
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
    "was fine, now drowsy", "no fever, lethargic", "he passed out", "passed out on the trail, BP 90/60",
    "he is not responding", "he isn't responding", "not responding to voice", "decreased level of consciousness",
    "decreased LOC", "his level of consciousness is decreased", "he's confused about where he is",
    "patient confused about the medication he took", "confused what do I give", "confused on meds, what now",
    "confused with drugs in his pocket", "confused by the blast"])
def test_a_mental_status_word_turns_it_on(said):
    s = oral().State()
    s.note(said)
    assert s.caution() == AMS, said


@pytest.mark.parametrize("said", [
    "he can't swallow", "unable to swallow", "she cannot swallow pills", "he is not protecting his airway",
    "can't protect her airway", "airway is not protected", "awake but can't swallow",
    "he has trouble swallowing", "difficulty swallowing", "having difficulty in swallowing"])
def test_only_swallowing_or_airway_words_give_the_other_line(said):
    s = oral().State()
    s.note(said)
    assert s.caution() == SWALLOW, said


@pytest.mark.parametrize("said", [
    "not confused", "he's not drowsy or confused", "no longer drowsy", "no confusion", "history of confusion",
    "hx of altered mental status", "denies any confusion", "he isn't confused", "never unconscious",
    "patient is unaltered and following commands", "I'm confused about the dose", "what if he becomes unresponsive",
    "shock unresponsive to fluids", "GCS 9", "GCS 15", "he is awake", "can he swallow?", "10 milligrams",
    "confused about the dosing", "I'm confused about the dose", "confused about which drug to give",
    "the medic is confused about the dosing", "got me confused", "a bit confused on the ketamine dose",
    "no trouble swallowing", "never passed out", "almost passed out", "hypotension not responding to fluids",
    "not responding to epinephrine", "no decreased level of consciousness"])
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


@pytest.mark.parametrize("said", ["was unconscious, awake now", "passed out but he's awake and alert", "found unconscious, now awake and alert"])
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
    a = last("he's confused", "new patient, drowsy after a fall")      # once per patient: a new one hears it again
    assert a["spoken"].startswith(f"New patient. {AMS}")


# ── what is said and shown ───────────────────────────────────────────────────

@needs_pocket
def test_the_caution_is_said_and_shown_first_and_the_by_mouth_sentence_is_off_the_screen():
    a = last("Type 1 diabetic hiker, sugar low, too drowsy to swallow. What do I do?")
    assert a["spoken"].startswith(AMS) and a["caution"] == {"text": AMS, "place": "first"}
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
    assert a["written"] == spoken[spoken.index("Held"):] and a["caution"]["place"] == "first"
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
def test_a_pocket_tap_with_another_route_stays_and_says_no_caution():
    _, conv = talk("he's drowsy, sugar low")
    t = conv.tap("dextrose", "Hypoglycemia")
    assert t["lane"] == "pocket" and t["spoken"] == t["pocket"]["spoken"] and under(t) == AMS


# ── the caution never delays a life threat (owner, 2026-12-22, before signing) ──

def under(a):
    """The caution, when it is shown under the card or step and not said."""
    assert a["caution"]["place"] == "under" and a["caution"]["text"] not in a["spoken"] + a["written"]
    return a["caution"]["text"]


@needs_pocket
@pytest.mark.parametrize("said, line", [
    ("unresponsive, no pulse, starting CPR", AMS), ("unconscious, bleeding out from the leg", AMS),
    ("GCS 7, failed intubation", GCS7), ("RSI for a confused patient, 80 kg", AMS), ("can't swallow, throat swelling, "
     "anaphylaxis after a sting", SWALLOW), ("unresponsive after a blast, no pulse", AMS),
    ("traumatic arrest, unresponsive", AMS), ("seizing and unresponsive", AMS)])
def test_on_a_life_threat_the_caution_is_under_and_not_said(said, line):
    assert under(last(said)) == line


@needs_pocket
def test_the_card_s_words_are_as_they_were():
    a, b = last("unconscious, bleeding out from the leg"), last("bleeding out from the leg")
    assert (a["spoken"], a["written"], a["lines"]) == (b["spoken"], b["written"], b["lines"]) and "caution" not in b


@needs_pocket
def test_the_arrest_questions_and_every_pocket_step_are_not_delayed():
    out, _ = talk("fell off a roof", "unresponsive, no pulse")
    assert out[1]["spoken"].startswith("Traumatic arrest?") and under(out[1]) == AMS
    out, _ = talk("GCS 7, failed intubation", "yes", "next")
    assert all(under(a) == GCS7 for a in out)


@needs_pocket
def test_it_is_said_once_per_patient_and_stays_on_the_screen():
    out, _ = talk("he's confused, sugar low", "what else", "what are the signs of low sugar", "BP 120/80")
    assert [AMS in a["spoken"] for a in out] == [True, False, False, False]
    assert all(a["caution"] == {"text": AMS, "place": "first"} for a in out)


@needs_pocket
def test_once_means_once_after_he_wakes_and_is_drowsy_again():
    out, _ = talk("he's confused", "he's awake and alert", "he's drowsy again")
    assert [AMS in a["spoken"] for a in out] == [True, False, False] and "caution" not in out[1]
    assert out[2]["caution"]["text"] == AMS


@needs_pocket
def test_after_a_silent_card_it_is_said_on_the_first_ordinary_answer():
    out, _ = talk("unconscious, bleeding out from the leg", "what are the signs of low sugar", "what else")
    assert [AMS in a["spoken"] for a in out] == [False, True, False]


@needs_pocket
@pytest.mark.parametrize("asked", ["can he eat", "can I give him water", "aspirin for chest pain 80 kg", "should I keep him NPO"])
def test_it_is_said_again_when_the_medic_asks_about_something_by_mouth(asked):
    out, _ = talk("he's confused", "what else", asked)
    assert out[2]["spoken"].startswith(AMS) and out[2]["caution"]["place"] == "first"


# ── finding 91: a drug given only by mouth is held; with another route, only that route is offered ──

@needs_pocket
@pytest.mark.parametrize("asked", [
    "aspirin for chest pain 80 kg", "aspirin", "can I give aspirin", "ibuprofen for fever, 80 kg", "give him motrin",
    "buprenorphine for opioid withdrawal, 80 kg", "diphenhydramine for hives, 80 kg adult", "should he have aspirin?"])
def test_a_drug_given_only_by_mouth_is_held(asked):
    # an allergy drug for hives waits for the allergy question first (owner, 2026-12-23); after "no" the hold stands
    a = last("he's confused", asked, "no") if "hives" in asked else last("he's confused", asked)
    assert a["spoken"] == f"{AMS} Held: confused stated." and a["written"] == "Held: confused stated."
    assert a["lane"] == "hold" and a["pocket"] is None


@needs_pocket
@pytest.mark.parametrize("drug, use", [
    ("aspirin", "STEMI, suspected ACS, cardiac chest pain"), ("ibuprofen", "Fever"),
    ("buprenorphine", "Opioid withdrawal & COWS ≥8"),
    ("diphenhydramine", "Mild/moderate allergic reaction with only hives/rash")])
@pytest.mark.parametrize("first, held", [("he's confused, adult, 80 kg", "confused"), ("he can't swallow, adult, 80 kg",
                                          "can't swallow"), ("GCS 7, adult, 80 kg", "GCS 7")])
def test_a_tap_on_a_drug_given_only_by_mouth_is_held(drug, use, first, held):
    _, conv = talk(first)
    a = conv.tap(drug, use)
    assert a["lane"] == "hold" and a["written"] == f"Held: {held} stated."
    assert "dose" not in str(conv.turn("yes").get("pocket"))          # nothing is left waiting for a yes


@needs_pocket
def test_the_rule_turning_on_at_the_read_back_gives_no_dose():
    out, _ = talk("aspirin for chest pain, 80 kg adult", "he's confused, yes", "yes")
    assert out[0]["pocket"]["kind"] == "readback"
    assert out[1]["lane"] == "hold" and out[1]["written"] == "Held: confused stated."
    assert "milligrams" not in out[2]["spoken"]


@needs_pocket
@pytest.mark.parametrize("drug, line, spoken, says", [
    ("dextrose for low sugar", "Which route: IV?", "Which route: eye vee?", ["iv"]),
    ("acetaminophen for fever", "Which route: IV?", "Which route: eye vee?", ["iv"]),
    ("ondansetron for nausea", "Which route: IV or IM?", "Which route: eye vee or eye em?", ["iv", "im"])])
def test_with_another_signed_route_only_that_route_is_offered(drug, line, spoken, says):
    a = last("he's confused", f"{drug}, 80 kg adult")
    assert (a["written"], a["spoken"], a["pocket"]["text"]) == (line, spoken, line)
    assert [c["say"] for c in a["pocket"]["choices"]] == says


@needs_pocket
def test_yes_to_the_one_route_left_takes_it_and_po_is_held():
    out, _ = talk("he's confused", "dextrose for low sugar, 80 kg adult", "yes")
    assert out[2]["pocket"]["kind"] == "readback" and ", IV," in out[2]["written"]
    assert last("he's confused", "dextrose for low sugar, 80 kg adult", "PO")["written"] == "Held: confused stated."


@needs_pocket
@pytest.mark.parametrize("said", ["he takes aspirin daily, what do I do", "he took a bottle of ibuprofen, what do I do",
                                  "aspirin overdose, what do I do"])
def test_a_drug_he_already_took_is_not_held(said):
    assert "Held" not in last("he's confused", said)["spoken"]


@needs_pocket
def test_a_drug_given_only_by_mouth_is_dosed_when_the_rule_is_off():
    a = last("aspirin for chest pain, 80 kg adult", "yes")
    assert a["pocket"]["kind"] == "dose" and "caution" not in a


# ── water, juice, a pill (owner, 2026-12-22, before signing) ──

@needs_pocket
@pytest.mark.parametrize("asked", [
    "can I give him water", "can he have some juice", "give him a soda", "is coffee ok?", "let him have tea", "water?",
    "can I give him a cup of milk", "give him a pill", "can he take a tablet", "should I give him two tablets", "some juice?",
    "how much water can he have", "he wants water", "what about a pill for the pain", "can I give him sugar water"])
@pytest.mark.parametrize("first, held", [("he's confused", "confused"), ("GCS 7", "GCS 7")])
def test_a_drink_or_a_pill_is_held(first, held, asked):
    a = last(first, asked)
    assert a["written"] == f"Held: {held} stated." and a["lane"] in ("hold", "model"), asked


@needs_pocket
@pytest.mark.parametrize("said", [
    "vomiting after drinking water", "pulled from the water, what do I do", "how much sugar do I give",
    "can I cool him with water", "should I irrigate the wound with water", "can I put him in cold water",
    "cold water immersion", "do I need water to flush the burn", "should I get him out of the water",
    "he took a pill, what do I do", "give me the tablet", "can I give a sterile water flush", "he drank bad water",
    "gave him water and he choked, what now", "can I give dextrose 5% in water"])
@pytest.mark.parametrize("first", ["he's confused", "GCS 7"])
def test_water_that_is_not_a_drink_and_a_pill_he_took_do_not_hold(first, said):
    assert "Held" not in last(first, said)["spoken"], said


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


# ── the page ─────────────────────────────────────────────────────────────────

def test_the_page_is_sent_the_caution_and_puts_it_first_or_under():
    import sys
    sys.path.insert(0, str(pathlib.Path(vitals.__file__).parent / "tools"))
    import v6_beta as vb
    a = {"spoken": "x", "written": "x", "caution": {"text": AMS, "place": "under"}}
    assert vb.answer_json(a, "q", "1")["caution"] == {"text": AMS, "place": "under"}
    assert vb.answer_json({"spoken": "x"}, "q", "1")["caution"] is None
    page = pathlib.Path(vb.__file__).read_text()
    show = page[page.index("function show(a)"):]
    first, lines, record = (show.index(x) for x in ('a.caution.place==="first"', "for(const ln of a.lines)", 'a.record.line'))
    under_at = show.index('a.caution.place==="under"')
    assert first < lines < under_at < record

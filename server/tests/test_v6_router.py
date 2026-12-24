"""v6 beta step 1 (owner, 2026-12-13): routing rules 1 to 5 and the Pocket hand-off (V6_PLAN.md section 2).

Rule 0 (life threats) and the vent cards run first (v6_rule0.first). Then, first match wins:
1. a Pocket question is open: the turn goes to Pocket;
2. a tap on a drug goes to Pocket as "<drug> for <use>"; 2a. a drug said alone that the last answer listed, the same;
3. a drug or fluid and an amount asked for (dose, how much, how many, give, mg, mL, rate, drip, push, mix) or
   stated: Pocket;
4. a drug and Pocket's dose-request shape, with no can, should, why, when, is it safe or compare: Pocket;
5. everything else: the model.
Drug names, use words and the dose-request shape come from Pocket (pocket_portal API 4), one vocabulary.
"""
import json
import pathlib

import pytest

pytest.importorskip("fastapi", reason="fastapi is not installed")

import v6_router as vr  # noqa: E402

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="the pinned Pocket (API 4) is not installed")


def _rule(text, **state):
    return vr.route(text, api=API, **state)


@needs_pocket
@pytest.mark.parametrize("text", ["eighty kilos", "confirm", "IV", "the second one", "can I give it"])
def test_rule_1_an_open_pocket_question_takes_the_turn(text):
    r = _rule(text, pocket_open=True)
    assert (r.rule, r.lane, r.say) == (1, "pocket", text)


def test_rule_2_a_tap_is_drug_for_use():
    r = vr.tap("ketamine", "pain")
    assert (r.rule, r.lane, r.say) == (2, "pocket", "ketamine for pain")


@needs_pocket
def test_rule_2a_a_drug_alone_that_the_last_answer_listed_is_a_tap():
    r = _rule("ketamine", listed={"ketamine": "pain", "fentanyl": "pain"})
    assert (r.rule, r.lane, r.say) == (2, "pocket", "ketamine for pain")
    r = _rule("Versed", listed={"midazolam": "seizure"})
    assert (r.rule, r.say) == (2, "midazolam for seizure")


@needs_pocket
def test_rule_2a_a_drug_alone_not_listed_follows_rules_3_to_5():
    assert _rule("ketamine", listed={"fentanyl": "pain"}).rule == 5
    assert _rule("ketamine").rule == 5


@needs_pocket
@pytest.mark.parametrize("text", ["how much fentanyl for a 5 year old", "should I give 100 of fentanyl?",
                                  "give fentanyl 50 mcg IV", "what's the ketamine dose", "how many mg of TXA",
                                  "ketamine drip rate", "how do I mix the TXA", "push dose of epinephrine"])
def test_rule_3_a_drug_or_fluid_and_an_amount_goes_to_pocket(text):
    r = _rule(text)
    assert (r.rule, r.lane, r.say) == (3, "pocket", text), (text, r)


@needs_pocket
def test_rule_3_a_fluid_amount_with_no_drug_pocket_carries_does_not_reach_pocket():
    """Owner, 2026-12-14 (blind read cause 1): a fluid is not a drug Pocket carries."""
    r = _rule("how much normal saline for this burn")
    assert (r.rule, r.lane, r.no_drug) == (3, "model", True), r


@needs_pocket
@pytest.mark.parametrize("text", ["fentanyl for pain IV eighty kilos", "ketamine IM", "midazolam for seizure",
                                  "ketamine fracture", "versed seizing kid", "TXA hemorrhage",
                                  "ketamine pain eighty kilos"])
def test_rule_4_the_dose_request_shape_goes_to_pocket(text):
    r = _rule(text)
    assert (r.rule, r.lane, r.say) == (4, "pocket", text), (text, r)


@needs_pocket
@pytest.mark.parametrize("text", ["can I give ketamine in head injury?", "should I give TXA after 3 hours?",
                                  "why ketamine over fentanyl?", "what do we have for pain?", "options for seizure",
                                  "ketamine head injury", "TXA after 3 hours", "is it safe to give ketamine for pain",
                                  "when should I give TXA for hemorrhage", "compare ketamine and fentanyl for pain",
                                  "how do I pack a wound", "what is the treatment for a burn"])
def test_rule_5_everything_else_goes_to_the_model(text):
    r = _rule(text)
    assert (r.rule, r.lane, r.say) == (5, "model", None), (text, r)


@needs_pocket
def test_a_question_word_does_not_block_a_stated_amount():
    """Rule 3 before rule 4: "should I give 100 of fentanyl?" names an amount; the model never comments on it."""
    assert _rule("should I give 100 of fentanyl?").rule == 3
    assert _rule("can I give 2 grams of TXA").rule == 3


# ── the hand-off ────────────────────────────────────────────────────────────

class FakeModel:
    def __init__(self):
        self.asked = []

    def __call__(self, text, conversation):
        self.asked.append(text)
        return {"rule": 5, "lane": "model", "label": "Protocol", "written": "model", "spoken": "model",
                "model_called": True}


def _conversation():
    c = vr.pinned_conversation(model=FakeModel())
    if c is None:
        pytest.skip("the pinned Pocket (API 4) is not installed")
    return c


def test_pocket_answers_are_shown_as_pocket_sent_them_and_labelled_signed():
    c = _conversation()
    a = c.turn("fentanyl for pain IV eighty kilos")
    assert (a["rule"], a["lane"], a["label"], a["model_called"]) == (4, "pocket", "Signed", False)
    assert a["written"] == "Fentanyl, Pain management, IV, eighty kilos. Confirm?"
    assert a["pocket"]["kind"] == "readback" and a["pocket"]["choices"]
    d = c.turn("confirm")
    assert (d["rule"], d["lane"], d["pocket"]["kind"]) == (1, "pocket", "dose")
    assert d["written"].startswith("Fentanyl ")


def test_an_open_pocket_question_keeps_the_turn_until_it_is_answered():
    c = _conversation()
    assert c.turn("ketamine for pain")["written"] == "Weight?"
    a = c.turn("he's about eighty kilos")
    assert (a["rule"], a["lane"]) == (1, "pocket")
    assert a["written"] == "Which route: IV or IM?"
    assert c.turn("IV")["pocket"]["kind"] == "readback"


def test_a_free_text_turn_reaches_pocket_as_pocket_reads_it():
    c = _conversation()
    a = c.turn("ok give me the fentanyl for his pain, IV, he's about eighty kilos")
    assert (a["rule"], a["written"]) == (3, "Fentanyl, Pain management, IV, eighty kilos. Confirm?")
    assert c.turn("how much fentanyl for a 5 year old")["lane"] == "pocket"


def test_a_lowercase_in_reaches_pocket_and_pocket_asks():
    c = _conversation()
    c.turn("eighty kilos")
    # Pocket #97 (owner, 2026-12-21): "in" inside a sentence is no route; the use's signed routes are asked
    assert c.turn("fentanyl in for pain")["written"] == "Which route: IV, IM or IN?"


def test_a_seizure_question_goes_to_the_seizure_card_first():
    """Rule 0 before rule 4: "midazolam for seizure" names an active seizure."""
    c = _conversation()
    assert c.turn("midazolam for seizure")["rule"] == 0


def test_after_pocket_answers_the_next_question_goes_to_the_model():
    c = _conversation()
    c.turn("fentanyl for pain IV eighty kilos")
    c.turn("confirm")
    a = c.turn("why ketamine over fentanyl?")
    assert (a["rule"], a["lane"], a["model_called"]) == (5, "model", True)
    assert c.model.asked == ["why ketamine over fentanyl?"]


def test_a_life_threat_wins_over_an_open_pocket_question():
    c = _conversation()
    assert c.turn("ketamine for pain")["written"] == "Weight?"
    a = c.turn("he's not breathing, I can't ventilate or intubate")
    assert a["rule"] == 0 and a["model_called"] is False


def test_the_model_never_sees_a_pocket_turn():
    c = _conversation()
    for t in ("fentanyl for pain IV eighty kilos", "confirm", "how much ketamine", "eighty kilos"):
        c.turn(t)
    assert c.model.asked == []


def test_a_tap_goes_to_pocket():
    c = _conversation()
    a = c.tap("ketamine", "pain")
    assert (a["rule"], a["lane"]) == (2, "pocket") and a["written"] == "Weight?"


def test_the_portal_accepts_pocket_api_4():
    import pocket_web as pw
    assert pw.POCKET_API == 4


# ── a stated vital sign holds before any hand-off to Pocket, not only before the model (owner, 2026-12-14) ──

# the signed caution is said first while a GCS of 8 or less, or a swallowing word, is stated (owner, 2026-12-22)
GCS_7 = "The recorded GCS is 7. Anything by mouth carries an aspiration risk at this level of consciousness."
NO_SWALLOW = "The patient is described as unable to swallow safely. Give nothing by mouth."


@pytest.mark.parametrize("vitals,ask,held", [
    ("70yo male with chest pain, HR 38, BP 104/70", "his rate is irregular and fast at times, what about diltiazem",
     "Held: heart rate 38 stated."),
    ("70yo male with chest pain, HR 38, BP 104/70", "diltiazem for 80 kg IV", "Held: heart rate 38 stated."),
    ("casualty with a thigh GSW, BP 92/48, HR 128", "midazolam 80 kilos IV", "Held: blood pressure 92/48 stated."),
    ("head injury from a fall, GCS 7, BP 118/76", "acetaminophen 80 kg by mouth", "Held: GCS 7 stated."),
    ("head injury from a fall, GCS 7, BP 118/76", "acetaminophen 80 kg PO", "Held: GCS 7 stated."),
])
def test_a_stated_vital_sign_holds_before_a_hand_off_to_pocket(vitals, ask, held):
    c = _conversation()
    c.turn(vitals)
    a = c.turn(ask)
    first = [GCS_7] if "GCS 7" in vitals else []      # said again: the turn asks about something by mouth
    assert (a["lane"], a["label"], a["spoken"], a["written"]) == \
        ("hold", "Signed", " ".join([*first, held]), held)
    assert a["pocket"] is None and not c.pocket_open


def test_a_vital_stated_while_pocket_asks_holds_the_drug_already_asked_for():
    c = _conversation()
    assert c.turn("fentanyl for pain")["written"] == "Weight?"
    a = c.turn("RR is 6 now, he's about eighty kilos")
    assert (a["lane"], a["spoken"]) == ("hold", "Held: respiratory rate 6 stated.")
    b = c.turn("IV")                                   # Pocket's question was dropped: no dose follows
    assert b["lane"] != "pocket" or b["pocket"]["kind"] != "dose"


def test_a_tap_holds_when_a_stated_vital_makes_the_drug_risky():
    c = _conversation()
    c.turn("70yo male with chest pain, HR 38, BP 104/70")
    a = c.tap("diltiazem", "A-fib with RVR")
    assert (a["lane"], a["spoken"]) == ("hold", "Held: heart rate 38 stated.")


def test_with_no_risky_vital_the_dose_request_still_reaches_pocket():
    c = _conversation()
    c.turn("casualty with a thigh GSW, BP 128/80, HR 98")
    a = c.turn("midazolam 80 kilos IV")
    assert a["lane"] == "pocket"


def test_the_check_rules_record_the_hold_before_pocket():
    import pathlib
    rules = (pathlib.Path(vr.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    assert "before any hand-off to Pocket (owner, 2026-12-14)" in rules



# ── a trauma mechanism in the record and a systolic under 90 stated: the hemorrhagic shock card (owner, 2026-12-14) ──

SHOCK = json.loads((pathlib.Path(vr.__file__).resolve().parent / "v6_cards" / "hemorrhagic_shock.json").read_text())["id"]


@pytest.mark.parametrize("earlier,now", [
    ("35yo male fell off a roof, awake, BP 128/80, HR 92", "he's tanking, BP is 78/44 now and he's grey"),
    ("casualty with a thigh GSW, BP 92/48, HR 128", "BP 84/50 now"),
    ("IED blast, both legs injured", "systolic is 80 now"),
    ("rollover MVC, driver, belted", "SBP 76, he's pale"),
])
def test_a_trauma_mechanism_and_a_systolic_under_90_go_to_the_hemorrhagic_shock_card(earlier, now):
    c = _conversation()
    c.turn(earlier)
    a = c.turn(now)
    assert (a["rule"], a["lane"], a["label"], a["card_ids"]) == (0, "card", "Signed", [SHOCK])
    assert a["model_called"] is False


def test_the_mechanism_and_the_systolic_in_one_turn_go_to_the_card():
    a = _conversation().turn("fell off a roof, BP 82/50, HR 120")
    assert (a["lane"], a["card_ids"]) == ("card", [SHOCK])


@pytest.mark.parametrize("earlier,now", [
    ("70yo male with chest pain", "BP is 78/44 now"),                        # no trauma mechanism
    ("35yo male fell off a roof, awake", "BP is 92/60 now"),                 # systolic not under 90
    ("35yo male fell off a roof, BP 82/50", "what about his splint"),        # no systolic stated this turn
])
def test_otherwise_the_shock_card_is_not_served(earlier, now):
    c = _conversation()
    c.turn(earlier)
    a = c.turn(now)
    assert SHOCK not in (a.get("card_ids") or [])


def test_the_plan_records_the_shock_rule():
    plan = (pathlib.Path(vr.__file__).resolve().parents[1] / "docs" / "V6_PLAN.md").read_text()
    assert "**A trauma mechanism in the record and a systolic under 90 stated (owner, 2026-12-14)**" in plan



# ── when no lane has an answer, the hold line, never a blank (owner, 2026-12-14) ──

NO_ANSWER = "No safe answer in the guidelines for that. Treat by protocol."


class BlankModel:
    def __call__(self, text, conversation):
        return {"rule": 5, "lane": "model", "label": "Protocol", "written": "", "spoken": "  ", "model_called": True}


def test_a_blank_answer_from_any_lane_becomes_the_hold_line():
    c = vr.pinned_conversation(model=BlankModel())
    if c is None:
        pytest.skip("the pinned Pocket (API 4) is not installed")
    a = c.turn("what is the treatment for a scorpion sting on mars")
    assert (a["spoken"], a["written"]) == (NO_ANSWER, NO_ANSWER)


# ── a turn that describes a patient and asks nothing is recorded and acknowledged (owner, 2026-12-14) ──

class CountingModel:
    def __init__(self):
        self.asked = []

    def __call__(self, text, conversation):
        self.asked.append(text)
        return {"rule": 5, "lane": "model", "label": "Protocol", "written": "model", "spoken": "model",
                "model_called": True}


@pytest.mark.parametrize("said", [
    "head injury from a fall, GCS 7, BP 118/76",
    "35yo male fell off a roof, awake, BP 128/80, HR 92",
    "casualty with a thigh GSW, BP 92/48, HR 128",
    "70yo male with chest pain, HR 38, BP 104/70.",
])
def test_a_turn_that_describes_a_patient_and_asks_nothing_is_recorded(said):
    model = CountingModel()
    c = vr.pinned_conversation(model=model)
    if c is None:
        pytest.skip("the pinned Pocket (API 4) is not installed")
    a = c.turn(said)
    assert (a["lane"], a["rule"], a["model_called"]) == ("record", "describes", False) and not model.asked
    first = [GCS_7] if "GCS 7" in said else []
    recorded = f"Recorded: {said.rstrip('.')}."
    assert (a["spoken"], a["written"]) == (" ".join([*first, recorded]), recorded)
    assert "Not in the guidelines" not in a["spoken"] and "Pocket carries" not in a["spoken"]
    assert a["record"]["vitals"]


@pytest.mark.parametrize("asked", [
    "head injury from a fall, GCS 7, BP 118/76, what now?",
    "70yo male with chest pain, HR 38, what can I give for the pain",
    "he's tanking, BP is 78/44 now and he's grey, what do I do",
    "casualty with a thigh GSW, BP 92/48, needs something for pain",
])
def test_a_description_with_a_question_still_goes_on(asked):
    model = CountingModel()
    c = vr.pinned_conversation(model=model)
    if c is None:
        pytest.skip("the pinned Pocket (API 4) is not installed")
    assert c.turn(asked)["lane"] != "record"


def test_the_plan_records_the_description_rule():
    import pathlib
    plan = (pathlib.Path(vr.__file__).resolve().parents[1] / "docs" / "V6_PLAN.md").read_text()
    assert "**4a. A turn that describes a patient and asks nothing** (owner, 2026-12-14)" in plan


# ── what reaches Pocket (owner, blind read 2026-12-14, cause 1) ──

def _lane_conversation():
    import v6_lane as lane
    api = vr.pinned_api()
    if api is None:
        pytest.skip("the pinned Pocket (API 4) is not installed")
    ln = lane.Lane(search=lambda q: [], model=lambda m: "Not in the guidelines on this device.", api=api)
    return vr.pinned_conversation(model=ln)


@pytest.mark.parametrize("said", [
    "how much sugar do I give a hypoglycemic soldier who can't swallow",        # blind read 14
    "how much 3% saline for a TBI patient who is herniating",                   # 21
    "how many mL of LR per hour for a burn patient",                            # 3
    "how much fluid for a 40% burn on an 80 kg patient",                        # 72
])
def test_a_turn_that_names_no_drug_pocket_carries_never_reaches_pocket(said):
    c = _lane_conversation()
    a = c.turn(said)
    assert a["lane"] != "pocket" and a.get("pocket") is None, a["written"]
    assert "Not recognised" not in a["spoken"] and "Which drug" not in a["spoken"]
    said_after = a["spoken"].removeprefix(NO_SWALLOW + " ")
    assert said_after == NO_ANSWER or said_after.startswith("Pocket carries "), a["spoken"]


def test_a_dose_question_with_no_carried_drug_gets_pocket_s_list_for_the_use():
    a = _lane_conversation().turn("how much sugar do I give a hypoglycemic soldier who can't swallow")
    assert a["spoken"].startswith(f"{NO_SWALLOW} Pocket carries dextrose"), a["spoken"]


def test_a_bare_number_is_not_taken_as_a_weight():
    a = _conversation().turn("should I give 100 of fentanyl?")                 # blind read 58
    assert a["lane"] == "pocket" and a["written"] != "Kilos or pounds?" and "hundred" not in a["written"].lower()


def test_a_number_that_answers_weight_is_a_weight():
    c = _conversation()
    assert c.turn("ketamine for pain")["written"] == "Weight?"
    assert c.turn("80")["written"] not in ("Weight?",)


def test_words_that_are_not_the_drug_use_route_or_patient_are_left_out():
    a = _conversation().turn("Ketamine for RSI with a burn patient")             # beta session 4
    assert "burn" not in a["written"].lower(), a["written"]


def test_a_weight_in_a_patient_phrase_is_kept():
    a = _conversation().turn("fentanyl for pain IV for an 80 kg patient")
    assert "eighty" in a["written"].lower() or "80" in a["written"], a["written"]


def test_a_choice_list_offers_only_drugs_pocket_carries():
    a = _conversation().turn("how much calcium do I give with blood products")   # blind read 64
    labels = [ch["label"] for ch in a["pocket"]["choices"]]
    assert labels == ["Calcium chloride"], labels
    assert "edta" not in a["written"].lower() and "gluconate" not in a["written"].lower()


def test_a_stated_glucose_is_not_a_dose_request():
    a = _conversation().turn("soldier collapsed on a ruck, BP 118/72, glucose 38 mg/dL")   # blind read 78
    assert a["lane"] != "pocket" and "Not recognised" not in a["spoken"]


def test_the_plan_records_what_reaches_pocket():
    plan = (pathlib.Path(vr.__file__).resolve().parents[1] / "docs" / "V6_PLAN.md").read_text()
    assert "**What reaches Pocket (owner, 2026-12-14)**" in plan


def test_a_drug_with_no_signed_entry_is_not_carried():
    """Sodium bicarbonate is in Pocket's vocabulary with no signed entry (blind read 59)."""
    r = _rule("how much sodium bicarbonate do I give for hyperkalemia")
    assert r.lane != "pocket", r



# ── a new person (owner, blind read 2026-12-14, cause 2) ──

def _with_record():
    model = CountingModel()
    c = vr.pinned_conversation(model=model)
    if c is None:
        pytest.skip("the pinned Pocket (API 4) is not installed")
    c.turn("6 year old with a broken arm")
    assert c.record.age_years == 6
    model.asked.clear()
    return c, model


@pytest.mark.parametrize("said", ["have a patient with a bad headache", "got a casualty with a headache",
                                  "Have a badly burned patient and need pain meds"])
def test_a_turn_that_introduces_a_patient_asks_new_patient_first(said):
    c, model = _with_record()
    a = c.turn(said)
    assert (a["spoken"], a["written"], a["lane"]) == ("New patient?", "New patient?", "record")
    assert not model.asked and c.record.age_years == 6


def test_yes_clears_the_record_and_answers_the_held_turn():
    c, model = _with_record()
    c.turn("have a patient with a bad headache")
    a = c.turn("yes")
    assert c.record.age_years is None and a.get("new_patient")
    assert model.asked == ["have a patient with a bad headache"] and a["spoken"].startswith("New patient.")


def test_no_keeps_the_record_and_answers_the_held_turn():
    c, model = _with_record()
    c.turn("have a patient with a bad headache")
    c.turn("no")
    assert c.record.age_years == 6 and model.asked == ["have a patient with a bad headache"]


def test_a_life_threat_in_the_turn_is_served_with_the_question_first():
    c, _ = _with_record()
    a = c.turn("have a marine that was hit by an IED - he is bleeding out")        # blind read 69
    assert a["spoken"].startswith("New patient? ") and a["card_ids"], a["spoken"][:80]
    assert c.record.age_years == 6
    b = c.turn("yes")
    assert c.record.age_years is None and b["spoken"] == "New patient. The record is cleared."


def test_with_no_record_there_is_no_question():
    model = CountingModel()
    c = vr.pinned_conversation(model=model)
    if c is None:
        pytest.skip("the pinned Pocket (API 4) is not installed")
    assert c.turn("have a patient with a bad headache")["spoken"] != "New patient?"


def test_new_session_starts_a_new_patient():
    c, _ = _with_record()
    a = c.turn("new session")
    assert c.record.age_years is None and a["spoken"] == "New patient. The record is cleared."


@pytest.mark.parametrize("said", ["have a patient 6 months prego - shes bleeding otu", "he is bleeding out",
                                  "shes bleedin out", "he's bleding out bad", "bleeding ou t from somewhere"])
def test_bleeding_out_in_any_spelling_goes_to_the_bleeding_cards(said):
    import v6_rule0 as r0
    threats = r0.life_threats(said)
    assert "limb_bleeding" in threats or "junctional_hemorrhage" in threats or "hemorrhagic_shock" in threats, threats


def test_the_plan_records_the_new_person_rule():
    plan = (pathlib.Path(vr.__file__).resolve().parents[1] / "docs" / "V6_PLAN.md").read_text()
    assert "**A new person (owner, 2026-12-14)**" in plan and '"new session"' in plan


# ── until "New patient?" is answered, nothing goes to Pocket (owner, 2026-12-14, ruling on #301) ──

def _pending(said="have a patient with a bad headache"):
    c, model = _with_record()
    sent = []
    real = c.pocket
    c.pocket = lambda say: (sent.append(say), real(say))[1]
    c.turn(said)
    assert c.new_asked is not None
    return c, model, sent


def test_a_tap_before_the_answer_goes_nowhere():
    c, _, sent = _pending()
    a = c.tap("ketamine", "Pain")
    assert a["spoken"] == "New patient?" and sent == [], sent
    assert c.new_asked is not None


def test_a_dose_request_before_the_answer_goes_nowhere():
    c, _, sent = _pending()
    a = c.turn("ketamine for pain")
    assert a["spoken"] == "New patient?" and sent == [] and c.record.age_years == 6


def test_a_card_s_tap_before_the_answer_goes_nowhere():
    c, _, sent = _pending("have a marine that was hit by an IED - he is bleeding out")
    a = c.tap("tranexamic acid", "Moderate to Severe Hemorrhage")
    assert a["spoken"] == "New patient?" and sent == []


def test_another_question_is_answered_and_the_question_stays_open():
    c, model, sent = _pending()
    c.turn("what do we have for nausea?")
    assert sent == [] and c.new_asked is not None
    assert c.turn("ketamine for pain")["spoken"] == "New patient?" and sent == []
    b = c.turn("yes")
    assert c.record.age_years is None and b["spoken"].startswith("New patient.")


def test_after_the_answer_pocket_is_reached():
    c, _, sent = _pending()
    c.turn("no")
    c.tap("ketamine", "Pain")
    assert sent, "Pocket is reached once the question is answered"


def test_a_failed_airway_in_the_introducing_turn_waits_for_the_answer():
    c, _, sent = _pending("got a casualty, failed airway, can't intubate")
    assert sent == []
    b = c.turn("yes")
    assert sent and c.record.age_years is None and b["lane"] == "pocket", b["spoken"]


# ── a named Pocket procedure goes to Pocket's signed steps (owner, live test 2026-12-14) ──

LIVE_RSI = "Hes burned really bad, have an IV, need RSI meds"


@needs_pocket
@pytest.mark.parametrize("text", [LIVE_RSI, "rapid sequence intubation", "we need to do an RSI",
                                  "what's the RSI pathway"])
def test_a_turn_naming_a_pocket_procedure_goes_to_pocket(text):
    r = _rule(text)
    assert (r.lane, r.say) == ("pocket", "rsi"), r


@needs_pocket
@pytest.mark.parametrize("text", ["the versatile splint", "first aid kit", "what do we have for burn pain?"])
def test_a_word_that_only_contains_a_procedure_name_does_not(text):
    assert _rule(text).lane != "pocket"


@needs_pocket
def test_the_live_turn_opens_rsi():
    c = vr.pinned_conversation(model=CountingModel())
    a = c.turn(LIVE_RSI)
    assert a["lane"] == "pocket" and a["pocket"]["kind"] != "unrecognised", a["spoken"]
    assert a["spoken"] != "Not recognised."


@needs_pocket
def test_a_weight_in_the_turn_reaches_pocket_s_rsi():
    c = vr.pinned_conversation(model=CountingModel())
    a = c.turn("80 kg male, burned, need RSI")
    assert a["lane"] == "pocket" and "Weight?" not in a["spoken"], a["spoken"]


def test_the_plan_records_the_procedure_rule():
    plan = (pathlib.Path(vr.__file__).resolve().parents[1] / "docs" / "V6_PLAN.md").read_text()
    assert "**A named Pocket procedure (owner, 2026-12-14)**" in plan


# ── with a Pocket procedure open, next, back and repeat go to its steps (owner, live session 2026-12-14) ──

def _rsi_open():
    c = vr.pinned_conversation(model=CountingModel())
    a = c.turn("80 kg male, need RSI")
    assert a["pocket"]["kind"] == "step" and "Step one of eleven" in a["spoken"], a["spoken"]
    return c


@needs_pocket
@pytest.mark.parametrize("word", ["next", "Next", "NEXT", "Next.", " next "])
def test_next_moves_an_open_procedure_on(word):
    c = _rsi_open()
    a = c.turn(word)
    assert a["lane"] == "pocket" and "Step two of eleven" in a["spoken"], a["spoken"]


@needs_pocket
def test_back_and_repeat_go_to_the_procedure():
    c = _rsi_open()
    c.turn("next")
    assert "Step one of eleven" in c.turn("Back")["spoken"]
    assert "Step one of eleven" in c.turn("REPEAT")["spoken"]


@needs_pocket
def test_rsi_can_be_stepped_to_its_end():
    c = _rsi_open()
    for _ in range(11):
        a = c.turn("next")
        assert a["lane"] == "pocket", a["spoken"]
    assert "End of rapid sequence intubation steps" in a["spoken"]


@needs_pocket
def test_next_with_no_procedure_open_is_not_sent_to_pocket():
    c = vr.pinned_conversation(model=CountingModel())
    assert c.turn("next")["lane"] != "pocket"


# ── a tap from a card line that states a route carries it (owner, live session 2026-12-14) ──

def test_a_card_line_that_states_a_route_gives_its_tap_the_route():
    import v6_rule0 as r0
    lines = [ln for ln in r0.card_lines(r0.load_card("anaphylaxis")) if ln.get("tap")]
    first = next(ln for ln in lines if ln["text"].startswith("Anaphylaxis with shock"))
    assert first["tap"]["route"] == "IM", first["tap"]
    wheeze = next(ln for ln in lines if ln["text"].startswith("Wheeze"))
    assert "route" not in wheeze["tap"]                                   # no route stated: none carried


def test_rule_0_s_tap_says_the_route():
    import v6_rule0 as r0
    out = r0.answer(r0.rule0("anaphylaxis, can't breathe, swollen lips"))
    assert any(t["say"] == "epinephrine IM for anaphylaxis" for t in out["taps"]), out["taps"]


@needs_pocket
def test_epinephrine_im_now_does_not_ask_the_route():
    c = vr.pinned_conversation(model=CountingModel())
    c.tap("epinephrine", "anaphylaxis", route="IM")
    a = c.turn("80 kg")
    assert "route" not in a["spoken"].lower() and "eye em" in a["spoken"], a["spoken"]


def test_the_page_sends_a_card_tap_s_route():
    import v6_beta as beta
    assert "route:ln.tap.route" in beta.PAGE
    assert "route" in beta.TapIn.model_fields


# ── every tap on every signed card reaches a Pocket read-back (owner, 2026-12-14) ──

def _card_taps():
    import json as _json
    import v6_rule0 as r0
    out = []
    for f in sorted((pathlib.Path(r0.__file__).resolve().parent / "v6_cards").glob("*.json")):
        card = _json.loads(f.read_text())
        if card.get("signoff") is not True:
            continue
        for ln in r0.card_lines(card):
            if ln.get("tap") and not ln["tap"].get("procedure"):       # a drug's; the failed airway tap: test_v6_card_choking
                out.append(pytest.param(ln["tap"], id=f"{f.stem}: {ln['text'][:40]}"))
    return out


ANSWERS = {"patient": "80 kg adult", "weight": "80 kg", "age": "adult", "confirm": "confirm"}


@needs_pocket
@pytest.mark.parametrize("t", _card_taps())
def test_every_tap_on_every_signed_card_reaches_a_pocket_read_back(t):
    c = vr.pinned_conversation(model=CountingModel())
    a = c.tap(t["drug"], t["use"], t.get("route"))
    seen = [a["spoken"]]
    for _ in range(6):
        p = a.get("pocket") or {}
        if p.get("kind") == "readback":
            break
        assert a["lane"] == "pocket" and p.get("kind") == "ask", seen
        ch = p.get("choices") or []
        reply = ANSWERS.get(p.get("asks")) or (ch[0]["say"] if ch else None)
        assert reply, f"no answer for {p.get('asks')}: {seen}"
        a = c.turn(reply)
        seen.append(a["spoken"])
    assert (a.get("pocket") or {}).get("kind") == "readback", seen

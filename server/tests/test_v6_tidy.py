"""v6 beta, visual (owner, first beta session, 2026-12-14): the findings as the medic reads them."""
from __future__ import annotations

import pytest

import v6_bench_check as bc

import v6_lane as lane
import v6_router as vr
import v6_tidy as tidy

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="the pinned Pocket (API 4) is not installed")


def chunk(title, page, text, score=0.5):
    return lane.Chunk(title=title, page=page, text=text, score=score)


def test_title_and_contributor_pages_are_dropped():
    out = tidy.tidy([chunk("G", 1, "52) Provides recommendations. Contributors Devan Makati, MD. First Publication Date: "
                                   "24 Jan 2017 Supersedes: 24 Jan 2017 SUMMARY OF CHANGES 1."),
                     chunk("G", 4, "Monitor serum potassium every hour in a casualty at risk.")])
    assert [c.page for c in out] == [4]


def test_each_passage_is_trimmed_to_whole_sentences():
    t = tidy.whole_sentences("(Role 3-4), where RRT may have been available. Rapid evacuation helped. AKI and life thre")
    assert t == "Rapid evacuation helped."


def test_overlapping_passages_of_one_guideline_are_merged():
    a = chunk("G", 3, "Of these patients, many required RRT in theatre. Rapid evacuation out of theater ensured care further up.")
    b = chunk("G", 3, "Rapid evacuation out of theater ensured care further up. As a consequence, plan for a long hold.")
    out = tidy.tidy([a, b])
    assert len(out) == 1
    assert out[0].text.count("Rapid evacuation") == 1 and out[0].text.endswith("plan for a long hold.")


def test_split_words_are_repaired_and_footnotes_dropped():
    t = tidy.clean("It pro- vides veteri- nary care; vacuum- assisted closure for partial- or full-thickness "
                   "wounds, where RRT was available;2 Furthermore, see injury.3 Next")
    assert "provides" in t and "veterinary" in t and "vacuum-assisted" in t and "partial- or" in t
    assert "available; Furthermore" in t and "injury. Next" in t


def test_the_page_header_is_dropped():
    assert tidy.clean("Guideline Only/Not a Substitute for Clinical Judgment 4 MONITORING Monitor.") == "MONITORING Monitor."


def test_for_a_treatment_question_the_passage_naming_drugs_comes_first():
    epi = chunk("G", 3, "Renal replacement therapy was needed in many patients with hyperkalemia.", score=0.30)
    mgmt = chunk("G", 4, "Medical management of hyperkalemia uses albuterol.", score=0.29)
    out = tidy.tidy([epi, mgmt], "how do I treat hyperkalemia", lambda t: ["albuterol"] if "albuterol" in t else [])
    assert [c.page for c in out] == [4, 3]


# ── a page under the score floor gets through only when it matches the question's topic (owner, 2026-12-14) ──

COMMON = {"blood", "pressure", "care", "patient", "rate", "dose"}     # in 5% or more of the index's passages
NAMES = lambda t: [d for d in ("ketamine", "diltiazem", "ondansetron") if d in t.lower()]

BURN_EDEMA = ("g. Goal: Prevent and manage swelling (edema) of burned extremities to prevent long-term damage. "
              "Best: Elevate the extremity and monitor pulses hourly. Perform escharotomy for a circumferential "
              "burn when the fingers become cool or dusky.")


def under(title, page, text):
    return lane.Chunk(title=title, page=page, text=text, score=0.02, under_floor=True)


def test_a_page_under_the_floor_whose_guideline_names_the_topic_gets_through():
    c = under("Burn Management PFC", 8, BURN_EDEMA)
    assert tidy.fits_topic(c, "circumferential burn to the forearm, fingers are getting dusky, what now", COMMON, NAMES)


def test_a_page_under_the_floor_whose_heading_names_the_topic_gets_through():
    c = under("SMOG CY24 REVISION FINAL", 107, "DILTIAZEM Class I Mechanism of Action Calcium channel blocker. "
              "Indications: rate control of atrial fibrillation. Monitor the heart rate and blood pressure.")
    assert tidy.fits_topic(c, "his rate is irregular and fast at times, what about diltiazem", COMMON, NAMES)


def test_a_common_word_does_not_make_a_topic_match():
    """ "blood" of "blood pressure" must not let the Blood Transfusion guideline in."""
    c = under("Prehospital Blood Transfusion", 7, "Transfuse blood products for a casualty in hemorrhagic shock. "
              "Monitor for a transfusion reaction.")
    assert not tidy.fits_topic(c, "anaphylaxis hives throat swelling blood pressure dropping", COMMON, NAMES)


def test_a_page_under_the_floor_with_no_treatment_does_not_get_through():
    c = under("Burn Management PFC", 4, "3rd degree (full thickness) burns appear leathery, dry and nonblanching. "
              "They are painless to the touch.")
    assert not tidy.fits_topic(c, "circumferential burn to the forearm, fingers are getting dusky", COMMON, NAMES)


def test_a_page_whose_text_only_mentions_the_topic_does_not_get_through():
    c = under("Sepsis Management PFC", 4, "Treat diarrhea with oral rehydration and give antibiotics for sepsis.")
    assert not tidy.fits_topic(c, "explosive diarrhea, fever and fatigue in Tanzania", COMMON, NAMES)


def test_pages_under_the_floor_come_after_every_page_over_it():
    over = chunk("Burn Care CPG", 7, "All burn victims are trauma patients first. Cool the burn and cover it with a "
                                     "clean dry dressing.", score=0.2)
    out = tidy.select([under("Burn Management PFC", 8, BURN_EDEMA), over], "burn fingers dusky", NAMES)
    assert [c.page for c in out] == [7, 8]


def test_a_topic_word_matches_a_whole_word_not_a_shared_beginning():
    """ "medications" must not match "Medical Management"; "bleed" still matches "BLEEDING"."""
    cbrn = under("CBRN Injury Response Part 2 Medical Management", 28, "Give atropine IM as a secondary treatment "
                 "and monitor the airway.")
    assert not tidy.fits_topic(cbrn, "give him tachycardia medications, he is clammy", COMMON, NAMES)
    npwt = under("NPWT CCATT", 9, "BLEEDING DEVELOPS IN FLIGHT 1. Maintain direct pressure over the wound. 2. Place "
                 "a tourniquet 2-3 inches proximal to the wound and tighten it until the bleeding stops.")
    assert tidy.fits_topic(npwt, "a fresh arterial bleed from the same limb", COMMON, NAMES)


# ── the search matches what was asked for, not a side detail (owner, live test 2026-12-14) ──

LIVE_RSI = "Hes burned really bad, have an IV, need RSI meds"
BURN_SIDE = [chunk("Burn Care CPG", 11, "Monitor intravascular fluid status using all available technologies. "
                   "Consider early use of vasopressors in burn shock."),
             chunk("Burn Care CPG", 18, "Cellulitis is the most common infectious complication of burns and usually "
                   "presents within 5 days. Treat with penicillin.")]
RSI_PAGE = chunk("Airway Management in Trauma", 30, "RAPID SEQUENCE INDUCTION. Preoxygenate, then give an induction "
                 "agent and a paralytic before intubation.")


@pytest.mark.parametrize("question, ask", [
    (LIVE_RSI, {"rsi"}),
    ("Have a badly burned patient and need pain meds. Hes 80kg", {"pain"}),
    ("what do we have for bleeding?", {"bleed"}),
    ("how do I treat hyperkalemia", {"hyperkalemia"}),
])
def test_what_was_asked_for(question, ask):
    assert tidy.asked_for(question) == ask


@pytest.mark.parametrize("question", ["6yo with a femur fracture", "17kg", "soldier collapsed, glucose 38"])
def test_a_turn_that_asks_for_nothing_has_no_ask(question):
    assert tidy.asked_for(question) == set()


def test_passages_about_a_side_detail_are_not_shown():
    assert tidy.select(BURN_SIDE, LIVE_RSI) == []


def test_a_passage_about_the_ask_is_shown_and_the_side_detail_is_not():
    shown = tidy.select(BURN_SIDE + [RSI_PAGE], LIVE_RSI)
    assert [(c.title, c.page) for c in shown] == [("Airway Management in Trauma", 30)]


def test_a_passage_naming_the_ask_by_another_word_counts():
    bleed = [chunk("Damage Control Resuscitation", 11, "Control hemorrhage first: give tranexamic acid early for "
                   "moderate to severe hemorrhage.")]
    assert tidy.select(bleed, "what do we have for bleeding?")


def test_with_no_ask_the_search_is_unchanged():
    assert len(tidy.select(BURN_SIDE, "6yo with a burn to the hand")) == 2


@needs_pocket
def test_the_live_turn_shows_no_findings_and_no_drugs_from_the_burn_pages():
    ln = lane.Lane(search=lambda q: list(BURN_SIDE), model=lambda m: "unused", api=API)
    a = ln(LIVE_RSI)
    assert a["screen"].findings == []
    assert not [d for d in a["screen"].drugs if d.named_in_findings], [d.line() for d in a["screen"].drugs]
    assert "penicillin" not in a["spoken"].lower()
    assert a["spoken"] in (lane.NOTHING, lane.NO_ANSWER) or a["spoken"].startswith("Pocket carries "), a["spoken"]


def test_the_check_rules_record_the_ask():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    assert "**The search matches what was asked for (owner, 2026-12-14)**" in rules


@pytest.mark.parametrize("question, ask", [
    ("what's the TXA dose for a gunshot wound to the thigh", {"txa"}),       # the ask is before "for"
    ("needs meds for a v-tach patient", {"tach"}),
])
def test_what_was_asked_for_when_the_thing_comes_first(question, ask):
    assert tidy.asked_for(question) == ask


@pytest.mark.parametrize("ask, text", [({"tach"}, "Ventricular tachycardia with a pulse."),
                                       ({"sedate"}, "Sedation of the combative patient."),
                                       ({"txa"}, "Give tranexamic acid early.")])
def test_a_passage_naming_the_ask_by_a_longer_form_counts(ask, text):
    assert tidy.about(chunk("X", 1, text), ask)


def test_a_cross_reference_passage_ranks_below_a_treatment_passage():
    """Owner, 2026-12-15: "Refer to the ... CPG" is shown after a passage that treats."""
    xref = lane.Chunk("Nursing Interventions", 20, "Analgesia and Sedation. Refer to the PCC guidelines and the "
                         "Analgesia and Sedation Management CPG for a thorough guide to pain and sedation management.", 0.40)
    treat = lane.Chunk("Prolonged Casualty Care Guidelines", 30, "Give ketamine for procedural sedation. Monitor "
                          "the airway and breathing. Reassess pain after each dose.", 0.30)
    got = tidy.tidy([xref, treat], "what are my options for procedural sedation?", lambda t: ["ketamine"] if "ketamine" in t else [])
    assert [c.page for c in got] == [30, 20]
    assert tidy.cross_reference(xref.text) and not tidy.cross_reference(treat.text)


# ── a referral, followed one hop (owner, 2026-12-15) ─────────────────────────
TITLES = ["Burn Wound Management in Prolonged Field Care", "Analgesia and Sedation Management During Prolonged Field Care",
          "Prolonged Casualty Care Guidelines", "Pain, Anxiety and Delirium"]
BURN_XREF = chunk("Burn Wound Management in Prolonged Field Care", 9,
                  "Pain Management\nRefer to Analgesia and Sedation Management CPG for Prolonged Field Care. Burns can "
                  "be painful, and dressing changes more so.", 0.319)
PCC_PAIN = chunk("Prolonged Casualty Care Guidelines", 30,
                 "PAIN MANAGEMENT. Consider pain in three categories: mild, moderate and severe. Give ketamine for "
                 "severe pain.", 0.321)
BURN_Q = "I have a badly burned patient and need some recommendations for pain meds."


def test_a_referral_names_the_guideline_it_points_to():
    assert tidy.referral(BURN_XREF.text) == "Analgesia and Sedation Management CPG for Prolonged Field Care"
    assert tidy.referral_target("Analgesia and Sedation Management CPG for Prolonged Field Care", TITLES) \
        == "Analgesia and Sedation Management During Prolonged Field Care"
    assert tidy.referral("Give ketamine for severe pain. Cover the burn.") is None
    assert tidy.referral_target("Trauma Airway Management CPG", TITLES) is None      # not in the library


def test_the_best_passage_on_the_topic_asked_about_is_followed_when_it_is_a_referral():
    hop = tidy.referral_hop([PCC_PAIN, BURN_XREF], BURN_Q, TITLES)
    assert hop is not None
    xref, target = hop
    assert (xref.title, xref.page) == ("Burn Wound Management in Prolonged Field Care", 9)
    assert target == "Analgesia and Sedation Management During Prolonged Field Care"


def test_no_hop_when_the_best_passage_on_the_topic_treats():
    burn_treats = chunk("Burn Wound Management in Prolonged Field Care", 10,
                        "Pain Management. Give ketamine for burn dressing changes. Cover the burn with a dry dressing.",
                        0.33)
    assert tidy.referral_hop([PCC_PAIN, burn_treats, BURN_XREF], BURN_Q, TITLES) is None


def test_no_hop_when_no_guideline_title_names_the_topic():
    assert tidy.referral_hop([PCC_PAIN], BURN_Q, TITLES) is None


def test_a_referral_passage_that_mentions_supplies_is_still_followed():
    """The burn guideline's pain passage (p.9) opens with its referral and asks for an adequate supply of
    analgesics; it is read as a supplies list, so the hop must see it before that filter."""
    real = chunk("Burn Wound Management in Prolonged Field Care", 9,
                 "Pain Management\nRefer to Analgesia and Sedation Management CPG for Prolonged Field Care.\nBurns can "
                 "be painful. Ensure an adequate supply of analgesic agents is available before starting wound "
                 "cleaning. Help conserve supplies of analgesic medications.", 0.319)
    hop = tidy.referral_hop([PCC_PAIN, real], BURN_Q, TITLES)
    assert hop and hop[1] == "Analgesia and Sedation Management During Prolonged Field Care"


# ── a section heading in title case names the topic (owner, 2026-12-16: WMS questions 8 and 17) ──

def test_a_page_under_the_floor_whose_section_names_the_topic_gets_through():
    c = lane.Chunk(title="Heat Illness Guideline", page=7, text="Move the patient into the shade. Apply ice "
                   "packs to the neck and groin. Monitor the temperature and reassess.", score=0.03, under_floor=True,
                   section="Field Treatment > Passive Cooling")
    assert tidy.fits_topic(c, "runner collapsed, temperature 41, how do I cool him", COMMON, NAMES)


def test_a_section_that_does_not_name_the_topic_does_not_let_a_page_through():
    c = lane.Chunk(title="Heat Illness Guideline", page=7, text="Move the patient into the shade. Apply ice "
                   "packs to the neck and groin. Monitor the temperature and reassess.", score=0.03, under_floor=True,
                   section="Field Treatment > Passive Cooling")
    assert not tidy.fits_topic(c, "both eyes painful after a day on the snow", COMMON, NAMES)


def test_a_section_word_sharing_its_first_letters_with_the_question_names_the_topic():
    """W03 (2026-12-16): "diabetic" in the question, "Diabetes Management" in the section."""
    c = lane.Chunk(title="Wilderness Guideline", page=10, text="Give glucose by mouth if the patient can swallow. "
                   "Monitor the blood glucose and reassess.", score=0.09, under_floor=True,
                   section="Diabetes Management > MONITORING AND TREATMENT")
    assert tidy.fits_topic(c, "type 1 diabetic hiker, sugar low, too drowsy to swallow", COMMON, NAMES)


# ── the topic rule matches word stems (owner, search piece a, 2026-12-18: case 24) ──

def test_a_page_under_the_floor_whose_title_names_the_topic_by_another_form_of_the_word_gets_through():
    """Case 24: "frozen" in the question, "Freezing Cold Injuries" in the title."""
    c = under("Management of Freezing Cold Injuries and Non-Freezing Cold Injuries", 15,
              "*Rationale: Mechanical friction and shear forces rupture cellular structures. Prevent Rewarming if "
              "Refreezing Is Possible If evacuation involves subfreezing exposure or extended transport, do not "
              "attempt to rewarm. Treat Hypovolemia Provide warm oral fluids if tolerated. If IV fluids are "
              "available, warm them before administration.")
    assert tidy.fits_topic(c, "Frozen toes after a night out, two days from evacuation. Should I rewarm them now?",
                           COMMON, NAMES)


@pytest.mark.parametrize("a, b, same", [("frozen", "freezing", True), ("sedate", "sedation", True),
                                        ("bleed", "bleeding", True), ("burnt", "burns", True),
                                        ("medications", "medical", False), ("hypothermia", "hypotension", False),
                                        ("bitten", "bites", True), ("stung", "stings", True)])
def test_word_stems(a, b, same):
    assert (tidy.stem(a) == tidy.stem(b)) is same, (tidy.stem(a), tidy.stem(b))


# ── the body's own hormone does not count as naming a medication (owner, ruling 3 and search piece d, 2026-12-18) ──

def test_a_passage_naming_the_body_s_own_hormone_does_not_rank_as_naming_a_medication():
    """Case 17: pages naming "arginine vasopressin" outranked the WMS treatment page. Medication-first stays for a
    medication given (DOSE-12, "what do I give him for pain", needs it)."""
    names = lambda t: [d for d in ("vasopressin", "ketamine") if d in t.lower()]
    treat = chunk("Exercise-Associated Hyponatremia", 8, "Treat hyponatremia: restrict fluids and give hypertonic "
                                                         "saline.", score=0.43)
    hormone = chunk("Exercise-Associated Hyponatremia", 6, "Treat hyponatremia: restrict fluids; arginine "
                                                           "vasopressin effects may cause it.", score=0.30)
    out = tidy.tidy([hormone, treat], "confused runner after drinking water, hyponatremia, how do I treat", names)
    assert [c.page for c in out] == [8, 6], [c.page for c in out]
    drug = chunk("Exercise-Associated Hyponatremia", 6, "Treat hyponatremia: restrict fluids; ketamine may cause it.",
                 score=0.30)
    out = tidy.tidy([drug, treat], "confused runner after drinking water, hyponatremia, how do I treat", names)
    assert [c.page for c in out] == [6, 8], [c.page for c in out]       # medication-first stays


@pytest.mark.parametrize("said", ["in which secretion of vasopressin is not inhibited",
                                  "not inhibited by antidiuretic hormone", "arginine vasopressin effects",
                                  "endogenous vasopressin", "vasopressin release"])
def test_case_17_s_wordings_of_the_hormone_name_no_medication(said):
    assert not bc.drugs_named(tidy.HORMONE_PHRASE.sub(" ", said)), tidy.HORMONE_PHRASE.sub(" ", said)


def test_a_medication_given_is_still_named():
    assert bc.drugs_named(tidy.HORMONE_PHRASE.sub(" ", "Vasopressin may be used for refractory shock."))

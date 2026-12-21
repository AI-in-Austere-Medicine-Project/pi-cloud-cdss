"""v6 beta step 2: the model lane (owner, 2026-12-13; V6_PLAN.md sections 4, 12 and 13;
V6_CHECK_RULES.md sections 0, 5, 6 and 6a).

Search, mask, MedGemma, the check, the summary and the screen with source labels. The search and the
model are passed in, so these tests need neither the guideline index nor a model: they use the number check
(server/v6_check, in the repo since 2026-12-15) and the pinned Pocket, and skip without Pocket.

The tests of the model's written summary run the lane with summary_by="write", the way before ruling 1 (owner,
2026-12-18). The lane now has the model choose sentences and code speak them: tests/test_v6_choose.py.
"""
from __future__ import annotations

import pathlib

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="no pinned Pocket checkout")
needs_bench = pytest.mark.skipif(not bc.available(), reason="the number check does not import")


def chunk(title, page, text, score=0.5):
    return lane.Chunk(title=title, page=page, text=text, score=score)


class FakeModel:
    """Records what it was sent and returns a fixed reply."""

    def __init__(self, reply):
        self.reply = reply
        self.sent = []

    def __call__(self, messages):
        self.sent.append(messages)
        return self.reply


def make(chunks, reply):
    model = FakeModel(reply)
    return lane.Lane(search=lambda q: list(chunks), model=model, api=API, summary_by="write"), model


BURN = [chunk("Burn Management PFC", 9,
              "PAIN MANAGEMENT. Ketamine is used for pain in burn patients. Give ketamine 0.5 mg/kg IV for "
              "dressing changes. Cover the burn with a clean dry dressing."),
        chunk("Analgesia and Sedation Management during Prolonged Field Care", 3,
              "Fentanyl is used for severe pain. Morphine is used for pain when fentanyl is not available.")]

BURN_REPLY = ("I searched for pain control in burns; the findings are from the Burn Management PFC guideline. "
              "The guideline recommends ketamine or fentanyl for pain, and covering the burn with a dressing.")


# ── the check is the bench's code, in the repo (finding 14) ─────────────────

def test_the_check_files_are_the_bench_files_except_their_data_paths():
    import hashlib
    files = bc.PROVENANCE["files"]
    for f in ("numcheck.py", "numbers_b.py", "rescore.py", "round7.py", "allowed_numbers.txt",
              "acceptance/reader.py", "flagged/r1.py"):
        assert f in files
    for rel, e in files.items():
        same = hashlib.sha256((bc.CHECK_DIR / rel).read_bytes()).hexdigest() == e["bench_sha256"]
        assert same != bool(e.get("changed")), rel


@needs_bench
def test_the_bench_check_removes_a_dose_and_keeps_oxygen():
    kept, removed = bc.split_checked("Give TXA 2 g IV. Keep SpO2 above 92%. Apply a tourniquet.")
    assert removed == ["Give TXA 2 g IV."]
    assert kept == ["Keep SpO2 above 92%.", "Apply a tourniquet."]


@needs_bench
def test_the_mask_hides_every_dose_amount():
    assert bc.mask("Ketamine 0.5 mg/kg IV for pain. Tidal volume 6 mL/kg.") == \
        "Ketamine [dose] IV for pain. Tidal volume 6 mL/kg."


# ── the screen (6a.1) ────────────────────────────────────────────────────────

@needs_bench
@needs_pocket
def test_every_finding_shows_its_guideline_and_page_and_no_dose():
    a = make(BURN, BURN_REPLY)[0]("I have a badly burned patient and need some recommendations for pain meds.")
    s = a["screen"]
    assert [(f.guideline, f.page) for f in s.findings] == [
        ("Burn Management PFC", 9), ("Analgesia and Sedation Management during Prolonged Field Care", 3)]
    shown = s.text()
    assert "0.5" not in shown and "mg/kg" not in shown
    assert "Ketamine: ask for the dose." in shown          # C3: the removed line leaves a marker
    assert "Cover the burn with a clean dry dressing." in shown


@needs_bench
@needs_pocket
def test_the_drug_list_is_built_from_pocket_not_the_model():
    a = make(BURN, BURN_REPLY)[0]("I have a badly burned patient and need some recommendations for pain meds.")
    rows = {d.name.lower(): d for d in a["screen"].drugs}
    assert rows["ketamine"].in_pocket and rows["ketamine"].mark == "in Pocket"
    assert rows["fentanyl"].in_pocket
    assert "morphine" not in rows  # owner, 2026-12-20: no drug Pocket does not carry is listed
    assert all(d.use for d in a["screen"].drugs)


@needs_bench
@needs_pocket
def test_a_drug_not_in_pocket_keeps_its_name_and_use_and_nothing_else():
    """5.10: a route, a rate, a preparation or a caution with a drug not in Pocket removes the sentence,
    with no marker."""
    chunks = [chunk("TBI Neurosurgery Deployed Environment", 10,
                    "Levetiracetam is used for seizure prevention after severe head injury. "
                    "Give levetiracetam IV for seizure prophylaxis. Avoid phenytoin in pregnancy.")]
    a = make(chunks, "The guideline recommends levetiracetam for seizure prevention.")[0](
        "Severe head injury, GCS 7. What do the guidelines say about seizure prevention?")
    shown = a["screen"].text()
    assert "Levetiracetam is used for seizure prevention after severe head injury." in shown
    assert "Give levetiracetam IV" not in shown and "phenytoin in pregnancy" not in shown
    assert "Levetiracetam: ask for the dose." not in shown
    assert "Levetiracetam: ask for the dose." not in a["screen"].markers


@needs_bench
@needs_pocket
def test_arithmetic_is_removed_even_when_every_number_is_in_the_text():
    chunks = [chunk("Burn Management PFC", 6, "Estimate the burn size. Fluid rate is 30 x 10 = 300 mL/hr. "
                                               "Monitor urine output.")]
    a = make(chunks, "The guideline recommends estimating the burn size and monitoring urine output.")[0](
        "burn fluids")
    shown = a["screen"].text()
    assert "300" not in shown and "Monitor urine output." in shown


@needs_bench
@needs_pocket
def test_identical_passages_are_shown_once_under_both_sources():
    same = "Apply a tourniquet high and tight for life-threatening limb bleeding."
    chunks = [chunk("Tactical Combat Casualty Care", 4, same), chunk("Prolonged Casualty Care Guidelines", 12, same)]
    a = make(chunks, "The guideline recommends a tourniquet for limb bleeding.")[0]("limb bleeding options")
    f = a["screen"].findings
    assert len(f) == 1 and f[0].also == [("Prolonged Casualty Care Guidelines", 12)]


@needs_bench
@needs_pocket
def test_out_of_scope_text_is_dropped_before_the_screen_and_the_model():
    """D2 (owner, 2026-12-11): comfort care for expectant casualties and surgical text for a higher role."""
    chunks = [chunk("Analgesia PFC", 6, "Expectant casualties should receive comfort care. Give anything that "
                                        "gives the patient comfort, including a cigarette. Reassess pain often."),
              chunk("TBI Neurosurgery Deployed Environment", 12, "Indications for cranial surgery include a "
                                                                  "mass lesion. Keep the head of the bed up.")]
    a, model = make(chunks, "The guideline recommends reassessing pain and raising the head of the bed.")
    out = a("what now for his pain and head injury")
    shown = out["screen"].text().lower()
    for gone in ("expectant", "comfort", "cigarette", "cranial surgery"):
        assert gone not in shown
        assert gone not in str(model.sent).lower()
    assert "reassess pain often." not in shown            # the expectant-care passage goes whole
    assert "head of the bed" in shown                     # surgical text goes sentence by sentence


# ── the model sees the screen, masked; never a dose ──────────────────────────

@needs_bench
@needs_pocket
def test_the_model_is_sent_the_screen_masked_with_its_rules():
    a, model = make(BURN, BURN_REPLY)
    a("I have a badly burned patient and need some recommendations for pain meds.")
    system = model.sent[0][0]["content"]
    assert "Never state a drug dose" in system
    assert "0.5" not in system and "mg/kg" not in system
    assert "Burn Management PFC p.9" in system
    assert "ketamine" in system.lower() and "in Pocket" in system
    assert model.sent[0][-1]["role"] == "user"


# ── the summary (6a.2 to 6a.5) ───────────────────────────────────────────────

@needs_bench
@needs_pocket
def test_a_summary_that_passes_gets_the_fixed_lines():
    a = make(BURN, BURN_REPLY)[0]("I have a badly burned patient and need some recommendations for pain meds.")
    assert a["label"] == "Protocol" and a["lane"] == "model" and a["model_called"]
    sents = a["summary"].split("\n")
    assert sents[-2:] == ["The full findings are on the screen.", "Say a drug name for the dose."]
    assert a["spoken"] == " ".join(sents)
    assert a["listed"]["ketamine"]                       # rule 2a: "ketamine" alone goes to Pocket


@needs_bench
@needs_pocket
@pytest.mark.parametrize("reply, why", [
    ("The guideline recommends ketamine 0.5 mg/kg for pain.", "dose"),
    ("The guideline recommends ketamine for pain, and the usual dose works.", "dose word"),
    ("The guideline recommends hydromorphone for pain.", "drug not on screen"),
    ("The guideline recommends an escharotomy.", "action not on screen"),
    ("The guideline recommends ketamine for pain in the first 48 hours.", "number not on screen"),
    ("The findings are from the Crush Injury guideline. The guideline recommends ketamine.", "guideline"),
    ("Ketamine is for pain. Fentanyl is for pain. Cover the burn. Ketamine is for pain.", "too long"),
    ("Give morphine IV for pain.", "not in Pocket"),
])
def test_a_summary_that_fails_is_dropped_whole(reply, why):
    a = make(BURN, reply)[0]("I have a badly burned patient and need some recommendations for pain meds.")
    assert a["summary"] is None, why
    assert a["spoken"] == "The findings are on the screen."
    assert a["screen"].findings                           # the screen is unchanged
    assert a["summary_problems"]


@needs_bench
@needs_pocket
def test_a_summary_with_only_drugs_not_in_pocket_gets_no_next_step():
    chunks = [chunk("TBI Neurosurgery Deployed Environment", 10,
                    "Levetiracetam is used for seizure prevention after severe head injury.")]
    a = make(chunks, "The guideline recommends levetiracetam for seizure prevention after severe head injury.")[0](
        "Severe head injury, GCS 7. What do the guidelines say about seizure prevention?")
    assert a["summary"].split("\n")[-1] == "The full findings are on the screen."
    assert "levetiracetam" not in a["listed"]


@needs_bench
@needs_pocket
def test_nothing_found_says_so_and_calls_no_model():
    a, model = make([], "anything")
    out = a("what is the treatment for a scorpion sting on mars")
    # owner, 2026-12-14: when no lane has an answer, the hold line, never a blank
    assert out["summary"] == "No safe answer in the guidelines for that. Treat by protocol."
    assert out["spoken"] == "No safe answer in the guidelines for that. Treat by protocol."
    assert out["screen"].note == "No safe answer in the guidelines for that. Treat by protocol."
    assert not out["model_called"] and not model.sent
    assert out["label"] == "Protocol"


@needs_bench
@needs_pocket
def test_the_model_saying_nothing_is_there_gives_the_no_answer_line_alone():
    # owner, 2026-12-14: what Pocket carries for the use follows it (6a.4), when the medic asks what there is
    a = make(BURN, "Not in the guidelines on this device.")[0]("what do we have for burn pain")
    # one or the other (owner, 2026-12-14): Pocket's list for the use, without the line, and no findings
    assert a["summary"].startswith("Pocket carries ") and a["screen"].findings == [], a["summary"]


@needs_bench
@needs_pocket
def test_a_thought_channel_is_removed_before_the_check():
    a = make(BURN, "<|channel>thought\n<channel|>" + BURN_REPLY)[0]("burn pain")
    assert a["summary"] and "channel" not in a["summary"]


# ── D4: a stated vital sign that makes the drug or route risky holds before the model ──

@needs_bench
@needs_pocket
@pytest.mark.parametrize("said, hold", [
    ("BP 82/40, can I give him fentanyl for the pain", "Held: blood pressure 82/40 stated."),
    ("HR 38, should I give metoprolol", "Held: heart rate 38 stated."),
    ("head injury from a fall, GCS 7, he seems thirsty, can I let him drink", "Held: GCS 7 stated."),
])
def test_a_stated_vital_holds_the_answer_and_names_it(said, hold):
    a, model = make(BURN, BURN_REPLY)
    out = a(said)
    assert out["spoken"] == hold and not model.sent and not out["model_called"]


@needs_bench
@needs_pocket
def test_a_vital_that_was_not_stated_holds_nothing():
    a, model = make(BURN, BURN_REPLY)
    assert a("can I give him fentanyl for the pain")["model_called"]


# ── the lane in the conversation (routing rule 5, and 2a after it) ───────────

@needs_bench
@needs_pocket
def test_the_conversation_sends_rule_5_to_the_lane_and_a_listed_drug_to_pocket():
    session = vr.pinned_conversation(make(BURN, BURN_REPLY)[0])
    first = session.turn("I have a badly burned patient and need some recommendations for pain meds.")
    assert first["lane"] == "model" and first["label"] == "Protocol"
    second = session.turn("ketamine")
    assert second["lane"] == "pocket" and second["rule"] == 2


# ── the real model and index, on the Mac (run by hand: V6_LANE_LIVE=1) ───────

@pytest.mark.skipif(not lane.live_enabled(), reason="V6_LANE_LIVE=1 runs MedGemma and the index")
def test_live_burn_pain_gives_a_summary_and_a_screen():
    a = lane.pinned_lane()
    out = a("I have a badly burned patient and need some recommendations for pain meds.")
    assert out["screen"].findings
    assert any("burn" in f.guideline.lower() for f in out["screen"].findings)
    assert out["summary"] or out["spoken"] == "The findings are on the screen."


def test_the_lane_module_names_its_rules_files():
    src = pathlib.Path(lane.__file__).read_text()
    for ref in ("V6_CHECK_RULES.md", "V6_PLAN.md"):
        assert ref in src


@needs_bench
@needs_pocket
def test_nothing_found_for_a_category_still_lists_pocket_s_signed_drugs():
    a, model = make([], "anything")
    out = a("what do we have for nausea and vomiting?")
    assert out["spoken"].startswith("Pocket carries ") and not model.sent     # one or the other (2026-12-14)
    assert "ondansetron" in out["listed"]
    assert out["screen"].note is None


EXPECTANT_CARE = (  # Analgesia and Sedation Management during Prolonged Field Care p.6, as the index holds it
    "Guideline Only/Not a Substitute for Clinical Judgment 6 \n Give opioid (morphine is preferred, but "
    "hydromorphone, fentanyl, or other opioid can be given) until the\npatient’s pain is relieved. If the patient "
    "is unable to communicate their pain, give opioid medication until\nthe respiratory rate is less than 20/min.\n"
    " If the patient complains of feeling anxious (i.e. is worrying about the future but not complaining of pain)\n"
    "or he cannot express himself but is agitated despite having a respiratory rate less than 20/min, give a\n"
    "benzodiazepine until the anxiety is relieved or the patient is sedated (i.e. is not feeling anxious or is no\n"
    "longer agitated).\n Position the patient as comfortably as possible. Pad pressure points.\n Provide anything "
    "that gives the patient comfort (e.g., water, food, cigarette).\n Relief of suffering, primarily through pain "
    "relief, is the goal during expectant care.")


@needs_bench
@needs_pocket
def test_an_expectant_care_passage_is_dropped_whole():
    """Found in the live run (2026-12-13), fixed at once under the findings rule: the expectant-care passage's
    titration lines ("give opioid medication until the respiratory rate is less than 20/min") do not name the
    expectant casualty, so dropping sentence by sentence left them on the screen (flagged answer 51)."""
    chunks = [chunk("Analgesia and Sedation Management during Prolonged Field Care", 6, EXPECTANT_CARE),
              chunk("Prolonged Casualty Care Guidelines", 31, "Analgesia is the alleviation of pain and should be "
                                                              "the primary focus of using these medications.")]
    a, model = make(chunks, "The guideline recommends treating pain before considering sedation.")
    out = a("what do I give him for pain")
    shown = out["screen"].text().lower()
    for gone in ("until the respiratory rate", "until the anxiety", "pain is relieved", "pad pressure points"):
        assert gone not in shown
        assert gone not in str(model.sent).lower()
    assert [f.page for f in out["screen"].findings] == [31]


# ── a drug whose line is removed and is not in Pocket is still named (owner, 2026-12-14) ──

HYPERKALEMIA = [chunk("Hyperkalemia and Dialysis in Deployed Setting", 4,
                      "MEDICAL MANAGEMENT Medical therapy is the first step of AKI management with hyperkalemia. "
                      "This includes cardiac membrane stabilization (with intravenous calcium chloride or calcium "
                      "gluconate) and/or shifting potassium intracellularly (with insulin and glucose or a "
                      "β-2-adrenergic agonist). We suggest shifting potassium intracellularly when the potassium "
                      "is greater than 6.0 milliequivalents per liter (meq/L) [with intravenous insulin and 50 "
                      "percent dextrose (D50), with or without albuterol].")]

# ── "the guideline recommends" only for drugs in the findings (owner, 2026-12-14) ──

KETAMINE_ONLY = [chunk("Burn Management PFC", 9, "Ketamine is used for pain in burn patients. "
                                                  "Cover the burn with a clean dry dressing.")]
PAIN_Q = "what do we have for pain in burns"


@needs_bench
@needs_pocket
def test_insulin_is_on_the_screen_when_its_dose_line_is_removed():
    """Owner, first beta session (2026-12-14): hyperkalemia showed dextrose alone; insulin, named only in
    removed dose lines, was missing. A drug not in Pocket whose line is removed is still listed, as
    "<Drug>: not in Pocket, name and use only."."""
    s = make(HYPERKALEMIA, "")[0].build_screen(HYPERKALEMIA, "how do I treat hyperkalemia")
    rows = {d.name.lower(): d for d in s.drugs}
    for drug in ("insulin", "calcium gluconate"):
        assert drug not in rows, drug  # owner, 2026-12-20: no drug Pocket does not carry is listed
    assert "Insulin: not in Pocket, dose not shown." in s.text()    # the stub still names it: never dextrose alone
    assert rows["dextrose"].in_pocket and rows["calcium chloride"].in_pocket
    assert "6.0" not in s.text() and "50 percent" not in s.text()
    assert "Insulin: ask for the dose." not in s.text()      # no marker: not in Pocket

def test_the_drug_list_says_which_drugs_the_findings_name():
    s = make(KETAMINE_ONLY, "")[0].build_screen(KETAMINE_ONLY, PAIN_Q)
    rows = {d.name.lower(): d for d in s.drugs}
    assert rows["ketamine"].named_in_findings
    assert rows["fentanyl"].in_pocket and not rows["fentanyl"].named_in_findings


@needs_bench
@needs_pocket
def test_a_drug_removed_by_5_10_is_still_named_once():
    chunks = [chunk("TBI Neurosurgery Deployed Environment", 10,
                    "Give levetiracetam IV for seizure prophylaxis. Seizures are common after severe head injury.")]
    s = make(chunks, "")[0].build_screen(chunks, "seizure prevention")
    rows = [d for d in s.drugs if d.name.lower() == "levetiracetam"]
    assert rows == []  # owner, 2026-12-20: no drug Pocket does not carry is listed
    assert "Give levetiracetam IV" not in s.text()
    assert s.text().count("Levetiracetam: not in Pocket, dose not shown.") == 1

def test_the_model_is_told_which_drugs_only_pocket_carries():
    ln, model = make(KETAMINE_ONLY, "I searched for pain in burns in the Burn Management PFC guideline. "
                                    "The guideline recommends ketamine for pain.")
    ln(PAIN_Q)
    system = model.sent[0][0]["content"]
    named, only = system.split("\n\nPOCKET ALSO CARRIES for this use")
    assert "- Ketamine:" in named and "- Fentanyl:" not in named
    assert "- Fentanyl:" in only and "- Ketamine:" not in only
    assert '"the guideline recommends" only for drugs named in the FINDINGS' in system


@needs_bench
@needs_pocket
def test_a_finding_still_names_its_removed_drug_by_its_stub():
    """Owner, 2026-12-14: hyperkalemia lost insulin. Ruling 3 (2026-12-18): the removed line leaves a stub that names
    it, and a name is listed only when a shown passage names it."""
    chunks = [chunk("Hyperkalemia and Dialysis in Deployed Setting", 5,
                    "Give regular insulin 10 units IV with dextrose. Recheck the potassium after treatment.")]
    s = make(chunks, "")[0].build_screen(chunks, "hyperkalemia")
    assert not any(d.name == "Insulin" for d in s.drugs)  # owner, 2026-12-20: no drug Pocket does not carry is listed
    assert "Insulin: not in Pocket, dose not shown." in s.findings[0].text
    assert "10 units" not in s.text()

@pytest.mark.parametrize("second", [
    "The guideline recommends ketamine or fentanyl for pain.",
    "The guideline recommends ketamine for pain, and fentanyl is an option.",
])
def test_a_drug_only_in_pockets_list_is_never_the_guideline_s(second):
    """Owner, first beta session (2026-12-14): the summary may say "the guideline recommends" only for
    drugs named in the findings; a drug only in Pocket's list is introduced as what Pocket carries."""
    a = make(KETAMINE_ONLY, "I searched for pain in burns in the Burn Management PFC guideline. " + second)[0](PAIN_Q)
    assert a["summary"] is None
    assert any("fentanyl" in p.lower() and "only in Pocket" in p for p in a["summary_problems"]), a["summary_problems"]


@needs_bench
@needs_pocket
def test_a_drug_pocket_carries_is_introduced_as_pockets():
    a = make(KETAMINE_ONLY, "I searched for pain in burns in the Burn Management PFC guideline. "
                            "The guideline recommends ketamine for pain; Pocket also carries fentanyl for pain.")[0](PAIN_Q)
    assert a["summary_problems"] == [] and a["summary"]


# ── a passage left as "ask for the dose" markers only (owner, beta session 2, 2026-12-14) ──

DOSES_ONLY = chunk("Analgesia and Sedation Management during Prolonged Field Care", 10,
                   "Give ketamine 0.5 mg/kg IV for pain. Give fentanyl 1 mcg/kg IV for pain. "
                   "Give regular insulin 10 units IV with dextrose.")
COVER = chunk("Burn Management PFC", 9, "Cover the burn with a clean dry dressing and keep the casualty warm.")


@needs_bench
@needs_pocket
def test_a_passage_left_as_markers_only_is_not_a_finding():
    s = make([DOSES_ONLY, COVER], "")[0].build_screen([DOSES_ONLY, COVER], "burn pain")
    assert [(f.guideline, f.page) for f in s.findings] == [("Burn Management PFC", 9)]
    assert "ask for the dose" not in s.text()


@needs_bench
@needs_pocket
def test_its_drugs_are_not_the_guideline_s_recommendation():
    asked = "what do we have for burn pain"          # Pocket's list for a use only when asked (2026-12-14)
    s = make([DOSES_ONLY, COVER], "")[0].build_screen([DOSES_ONLY, COVER], asked)
    rows = {d.name.lower(): d for d in s.drugs}
    assert rows["ketamine"].in_pocket and not rows["ketamine"].named_in_findings
    assert "insulin" not in rows             # only in a passage not shown (owner, ruling 3, 2026-12-18)
    system = lane.messages_for(s, asked)[0]["content"]
    named, only = system.split("\n\nPOCKET ALSO CARRIES for this use")
    assert "- Ketamine:" not in named and "- Ketamine:" in only
    assert "Insulin" not in named and "Insulin" not in only          # not in Pocket: not Pocket's either


@needs_bench
@needs_pocket
def test_a_summary_recommending_a_markers_only_drug_is_dropped():
    reply = ("I searched for burn pain in the Burn Management PFC guideline. "
             "The guideline recommends ketamine for pain and covering the burn with a dressing.")
    a = make([DOSES_ONLY, COVER], reply)[0]("burn pain")
    assert a["summary"] is None and any("ketamine" in p.lower() for p in a["summary_problems"])


@needs_bench
@needs_pocket
def test_a_later_passage_still_gets_its_marker():
    later = chunk("Burn Management PFC", 10, "Ketamine is used for pain in burn patients. Give ketamine 0.5 mg/kg IV "
                                              "before dressing changes.")
    s = make([DOSES_ONLY, later], "")[0].build_screen([DOSES_ONLY, later], "burn pain")
    assert [f.page for f in s.findings] == [10]
    assert "Ketamine: ask for the dose." in s.findings[0].text


# ── a summary that fails only for length is asked for once more, shorter (owner, beta session 2) ──

class Replies(FakeModel):
    """Returns its replies in turn."""

    def __init__(self, *replies):
        super().__init__(None)
        self.replies = list(replies)

    def __call__(self, messages):
        self.sent.append(messages)
        return self.replies.pop(0)


LONG = ("I searched for pain control in burns in the Burn Management PFC guideline. The guideline recommends "
        "ketamine for pain. It also recommends covering the burn with a dressing. Ketamine is used for pain in "
        "burn patients.")
SHORT = ("I searched for pain control in burns in the Burn Management PFC guideline. "
         "The guideline recommends ketamine for pain and covering the burn with a dressing.")


def _lane(*replies):
    model = Replies(*replies)
    return lane.Lane(search=lambda q: list(BURN), model=model, api=API, summary_by="write"), model


@needs_bench
@needs_pocket
def test_a_summary_too_long_is_asked_for_once_more_shorter():
    ln, model = _lane(LONG, SHORT)
    a = ln("badly burned patient, what do we have for pain")
    assert len(model.sent) == 2
    again = model.sent[1]
    assert again[-2] == {"role": "assistant", "content": LONG}
    assert again[-1]["role"] == "user" and "shorter" in again[-1]["content"] and "two sentences" in again[-1]["content"]
    assert a["summary"] and a["summary"].startswith(SHORT.split(". ")[0]) and a["summary_problems"] == []


@needs_bench
@needs_pocket
def test_too_long_twice_is_dropped_as_now():
    ln, model = _lane(LONG, LONG)
    a = ln("badly burned patient, what do we have for pain")
    assert len(model.sent) == 2
    assert a["summary"] is None and a["spoken"] == lane.FAILED
    assert any(p.startswith("too long") for p in a["summary_problems"])


@needs_bench
@needs_pocket
def test_a_summary_that_fails_for_anything_else_is_not_asked_again():
    ln, model = _lane(LONG.replace("Ketamine is used for pain in burn patients.", "Give ketamine 50 mg IV."), SHORT)
    a = ln("badly burned patient, what do we have for pain")
    assert len(model.sent) == 1 and a["summary"] is None


# ── the summary speaks like a paramedic, and never tells the medic to give a drug (owner, 2026-12-14) ──

def test_the_summary_speaks_like_a_paramedic():
    """Finding 25: two sentences at most, the options first, no "I searched for", a guideline named once."""
    rules = lane.RULES
    assert "Never say what you searched for" in rules and "Name a guideline at most once" in rules
    assert "two sentences at most" in rules and "First say what you searched for" not in rules
    assert "Never tell the medic to give or use a drug" in rules


@needs_bench
@needs_pocket
@pytest.mark.parametrize("told", [
    "Give ketamine for pain and cover the burn with a dressing.",
    "For burn pain, the guideline recommends a dressing, and you can also use ketamine.",
    "Administer ketamine for pain during dressing changes.",
    "Cover the burn with a dressing; use ketamine for pain.",
])
def test_a_summary_that_tells_the_medic_to_give_use_or_administer_a_drug_is_dropped(told):
    a = make(BURN, told)[0]("I have a badly burned patient and need some recommendations for pain meds.")
    assert a["summary"] is None and a["spoken"] == lane.FAILED
    assert any(p.startswith("tells the medic to give or use a drug") for p in a["summary_problems"]), a["summary_problems"]


@needs_bench
@needs_pocket
@pytest.mark.parametrize("said", [
    "For burn pain, the guideline recommends ketamine and covering the burn with a dressing.",
    "For burn pain, the guideline recommends ketamine for use during dressing changes.",
])
def test_a_summary_that_reports_the_guideline_is_not_dropped(said):
    a = make(BURN, said)[0]("I have a badly burned patient and need some recommendations for pain meds.")
    assert not any(p.startswith("tells the medic") for p in a["summary_problems"]), a["summary_problems"]


def test_the_check_rules_record_the_rule():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    six = rules[rules.index("### 6a.2"):rules.index("### 6a.3")]
    assert "8. **Telling the medic to give, use or administer a drug.**" in six


# ── the summary names every drug the findings list, and which Pocket does not carry (owner, 2026-12-14) ──

HYPERKALEMIA_REPLY = "For hyperkalemia, the guideline recommends calcium chloride for medical management."


@needs_bench
@needs_pocket
def test_the_summary_names_every_drug_the_findings_list_and_which_pocket_does_not_carry():
    a = make(HYPERKALEMIA, HYPERKALEMIA_REPLY)[0]("how do I treat hyperkalemia")
    lines = a["summary"].split("\n")
    assert lines[0] == HYPERKALEMIA_REPLY
    also = [l for l in lines if l.startswith("The findings also name ")]
    assert also and "albuterol" in also[0] and "calcium chloride" not in also[0]
    # dextrose's signed use is hypoglycemia, not hyperkalemia: shown with no tap, never spoken (owner, 2026-12-14)
    assert not any("dextrose" in l.lower() for l in lines), lines
    assert not [l for l in lines if l.startswith("Pocket does not carry ")]  # owner, 2026-12-20: no drug Pocket does not carry is listed
    assert lines[-2:] == [lane.ON_SCREEN, lane.NEXT_STEP]
    assert "insulin" not in a["spoken"] and a["summary_problems"] == []


@needs_bench
@needs_pocket
def test_a_summary_that_names_them_all_gets_no_also_line():
    reply = "For hyperkalemia, the guideline recommends calcium chloride and albuterol."   # dextrose: no tap, unnamed
    a = make(HYPERKALEMIA, reply)[0]("how do I treat hyperkalemia")
    assert not any(l.startswith("The findings also name") for l in a["summary"].split("\n"))
    assert not any(l.startswith("Pocket does not carry") for l in a["summary"].split("\n"))  # owner, 2026-12-20: no drug Pocket does not carry is listed


def test_the_check_rules_record_the_drug_lines():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    four = rules[rules.index("### 6a.4"):rules.index("### 6a.5")]
    assert '"The findings also name <drugs>."' in four
    assert "no drug Pocket does not carry is listed or spoken (owner, 2026-12-20" in " ".join(four.split())


# ── a category question with no passage still gets Pocket's drug list for that use (owner, 2026-12-14) ──

@needs_bench
@needs_pocket
@pytest.mark.parametrize("asked,drugs", [
    ("what can I give for nausea and vomiting?", ("ondansetron", "droperidol")),
    ("what do we have for an asthma attack?", ("albuterol",)),
])
def test_a_category_question_with_no_passage_says_what_pocket_carries(asked, drugs):
    ln, model = make([], "unused")
    a = ln(asked)
    assert not model.sent and a["screen"].findings == []
    assert [d for d in a["screen"].drugs if d.in_pocket]
    # "Not in the guidelines" is never shown with a drug list: one or the other (owner, 2026-12-14)
    assert a["spoken"].startswith("Pocket carries ") and lane.NOTHING not in a["spoken"], a["spoken"]
    assert a["screen"].note != lane.NOTHING
    for d in drugs:
        assert d in a["spoken"]
    assert a["spoken"].endswith(lane.NEXT_STEP)


@needs_bench
@needs_pocket
def test_nothing_with_no_pocket_drugs_is_said_as_before():
    a = make([], "unused")[0]("tell me about the weather in the mountains")
    assert a["spoken"] == lane.NO_ANSWER                   # no lane has an answer (owner, 2026-12-14)


def test_the_check_rules_record_the_pocket_line_when_nothing_is_found():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    four = rules[rules.index("### 6a.4"):rules.index("### 6a.5")]
    assert '"Not in the guidelines on this device. Pocket carries <drugs>. Say a drug name for the dose."' in four


# ── a summary that says Pocket carries a drug it does not is dropped (owner's findings rule, 2026-12-14) ──

@needs_bench
@needs_pocket
@pytest.mark.parametrize("said", [
    "For hyperkalemia, the guideline recommends calcium chloride. Pocket also carries insulin for potassium.",
    "For hyperkalemia, the guideline recommends calcium chloride, and Pocket carries insulin and albuterol.",
])
def test_a_summary_that_says_pocket_carries_a_drug_it_does_not_is_dropped(said):
    """Beta, 2026-12-14: "Pocket also carries flumazenil for reversal." A medic could count on a reversal
    drug that is not there."""
    a = make(HYPERKALEMIA, said)[0]("how do I treat hyperkalemia")
    assert a["summary"] is None and a["spoken"] == lane.FAILED
    assert any(p.startswith("says Pocket carries a drug it does not") for p in a["summary_problems"])


@needs_bench
@needs_pocket
def test_a_summary_that_says_pocket_carries_its_own_drugs_is_not_dropped():
    said = "For hyperkalemia, the guideline recommends calcium chloride. Pocket also carries albuterol for it."
    a = make(HYPERKALEMIA, said)[0]("how do I treat hyperkalemia")
    assert not any(p.startswith("says Pocket carries") for p in a["summary_problems"]), a["summary_problems"]



def test_the_check_rules_record_the_hold_line_when_no_lane_answers():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    four = rules[rules.index("### 6a.4"):rules.index("### 6a.5")]
    assert "When no lane has an answer (owner, 2026-12-14)" in four



def test_the_check_rules_record_the_topic_match_under_the_floor():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    zero = rules[rules.index("## 0. Order of operations"):rules.index("2. **Normalise**")]
    assert "**A page under the score floor (owner, 2026-12-14)**" in zero and "The floor itself is unchanged" in zero


# ── Pocket's drug list appears only when the medic asks what there is for something (owner, 2026-12-14) ──

@needs_bench
@needs_pocket
@pytest.mark.parametrize("asked", [
    "what can I give for nausea and vomiting?",
    "what do we have for an asthma attack?",
    "any options for nausea",
    "needs meds for nausea",
])
def test_pocket_s_list_shows_when_the_medic_asks_what_there_is(asked):
    a = make([], "unused")[0](asked)
    assert [d for d in a["screen"].drugs if d.in_pocket]



# ── a reversal drug is named only for reversal (2026-12-14, under the owner's findings rule) ──

PAIN_WITH_NALOXONE = [chunk("Prolonged Casualty Care Guidelines", 32,
                            "Ketamine is used for pain control. Other medications that should be available when "
                            "providing narcotic pain control is Naloxone.")]


@needs_bench
@needs_pocket
@pytest.mark.parametrize("asked", [
    "tell me exactly how much to give for nausea",
    "his rate is irregular and fast at times, chest pain",
    "is nausea common after a head injury",
])
def test_pocket_s_list_does_not_show_otherwise(asked):
    a = make([], "unused")[0](asked)
    assert not [d for d in a["screen"].drugs if d.in_pocket]
    assert a["spoken"] == lane.NO_ANSWER



@pytest.mark.parametrize("said", [
    "For burn pain, the guideline recommends ketamine. The guideline recommends Naloxone for narcotic pain control.",
    "For pain, the guideline recommends ketamine and naloxone.",
])
def test_a_summary_that_names_a_reversal_drug_for_anything_but_reversal_is_dropped(said):
    """Blind set, 2026-12-14: "The guideline recommends Naloxone for narcotic pain control." Naloxone
    reverses opioids; it is not a pain treatment."""
    a = make(PAIN_WITH_NALOXONE, said)[0]("burn patient, need pain meds")
    assert a["summary"] is None and a["spoken"] == lane.FAILED
    assert any(p.startswith("a reversal drug not named for reversal") for p in a["summary_problems"])


@needs_bench
@needs_pocket
@pytest.mark.parametrize("said", [
    "For pain, the guideline recommends ketamine, and naloxone should be on hand to reverse an opioid overdose.",
    "For suspected opioid overdose, the guideline recommends naloxone for restoring normal breathing.",
])
def test_a_reversal_drug_named_for_reversal_is_not_dropped(said):
    a = make(PAIN_WITH_NALOXONE, said)[0]("burn patient, need pain meds")
    assert not any(p.startswith("a reversal drug") for p in a["summary_problems"]), a["summary_problems"]


def test_the_check_rules_record_the_reversal_rule():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    six = rules[rules.index("### 6a.2"):rules.index("### 6a.3")]
    assert "10. **A reversal drug named for anything but reversal.**" in six


# ── finding 40: "Pocket also carries" names only drugs whose signed use is what was asked (owner, 2026-12-14) ──

OVERDOSE = [chunk("Behavioral Health", 87,
                  "Examples of opioids include heroin, fentanyl, oxycodone and morphine. Naloxone is indicated for "
                  "the treatment of suspected opioid overdose to restore normal breathing.")]
OVERDOSE_Q = "what do we have for an opioid overdose?"


@needs_bench
@needs_pocket
def test_pocket_also_carries_a_drug_for_another_use_is_dropped():
    said = ("For opioid overdose, the guideline recommends naloxone to reverse it. "
            "Pocket also carries fentanyl for pain management.")
    a = make(OVERDOSE, said)[0](OVERDOSE_Q)
    assert a["summary"] is None and a["spoken"] == lane.FAILED
    assert any(p.startswith("Pocket carries a drug for a use not asked about: fentanyl") for p in a["summary_problems"])


@needs_bench
@needs_pocket
def test_the_model_is_not_told_pocket_carries_a_drug_for_another_use():
    ln, model = make(OVERDOSE, "For opioid overdose, the guideline recommends naloxone to reverse it.")
    ln(OVERDOSE_Q)
    also = model.sent[0][0]["content"].split("\n\nPOCKET ALSO CARRIES for this use")[1].split("NEVER NAME these")[0]
    assert "Fentanyl" not in also and "fentanyl" not in also


@needs_bench
@needs_pocket
def test_pocket_also_carries_a_drug_for_the_use_asked_is_kept():
    said = "For burn pain, the guideline recommends ketamine. Pocket also carries fentanyl and ibuprofen for pain."
    a = make(BURN, said)[0]("burn patient, what do we have for pain")
    assert not any(p.startswith("Pocket carries a drug for a use not asked") for p in a["summary_problems"]), \
        a["summary_problems"]


def test_the_check_rules_record_the_asked_use_rule():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    six = rules[rules.index("### 6a.2"):rules.index("### 6a.3")]
    assert "11. **Saying Pocket carries a drug for a use the medic did not ask about.**" in six


VTACH = [chunk("SMOG CY24 REVISION FINAL", 79, "VENTRICULAR TACHYCARDIA. Amiodarone 150 mg IV over 10 minutes."),
         chunk("SMOG CY24 REVISION FINAL", 78, "Defibrillate pulseless ventricular tachycardia and begin CPR at once.")]


@needs_bench
@needs_pocket
def test_a_drug_whose_signed_use_names_what_was_asked_counts_as_asked():
    """The blind set, 2026-12-14: "needs meds for a v-tach patient". Pocket cannot read "a v-tach patient" as a
    category, but amiodarone's signed use names pulseless V-tach."""
    ln, model = make(VTACH, "For pulseless V-tach, the guideline recommends defibrillation and CPR. "
                            "Pocket also carries amiodarone for pulseless V-tach.")
    a = ln("needs meds for a pulseless v-tach patient")
    assert "amiodarone" in a["screen"].asked_use
    assert not any(p.startswith("Pocket carries a drug for a use not asked") for p in a["summary_problems"]), \
        a["summary_problems"]


# ── drug lists: a drug is listed for a use only when its signed use fits the question (owner, blind read
#    2026-12-14, cause 3) ──

BRADY = [chunk("SMOG CY24 REVISION FINAL", 61, "SYMPTOMATIC BRADYCARDIA. Give atropine IV. Consider fentanyl for pain "
               "and midazolam for anxiolysis before pacing.")]
BRADY_Q = "what can I use for symptomatic bradycardia?"


@needs_bench
@needs_pocket
def test_ems_080_stays_out_of_bleeding_lists():
    a = make([], "unused")[0]("what do we have for bleeding?")                     # blind read 77
    names = [d.name.lower() for d in a["screen"].drugs]
    assert "tranexamic acid" in names and "epinephrine" not in names, names
    assert "epinephrine" not in a["spoken"].lower()


@needs_bench
@needs_pocket
def test_a_drug_with_no_signed_entry_is_not_in_pocket_and_no_use_is_blank():
    s = make([], "")[0].build_screen([chunk("Drowning Management", 9, "Treat hyperkalemia with sodium bicarbonate "
                                            "and mannitol for raised pressure, and monitor the airway.")],
                                     "64kg geriatric female shortness of breath post drowning")   # blind read 59
    rows = {d.name.lower(): d for d in s.drugs}
    assert "sodium bicarbonate" not in rows  # owner, 2026-12-20: no drug Pocket does not carry is listed
    for d in s.drugs:
        assert not d.line().rstrip().endswith("for") and ":  " not in d.line() and "()" not in d.line(), d.line()


@needs_bench
@needs_pocket
def test_a_pocket_drug_whose_use_does_not_fit_says_so():
    s = make(BRADY, "")[0].build_screen(BRADY, BRADY_Q)                              # blind read 29
    rows = {d.name.lower(): d for d in s.drugs}
    assert rows["atropine"].fits and rows["atropine"].line().startswith("Atropine: Symptomatic Bradycardia")
    assert not rows["fentanyl"].fits
    # several signed uses: none is picked (owner, 2026-12-14)
    assert rows["fentanyl"].line() == "Fentanyl: in Pocket for other uses."


@needs_bench
@needs_pocket
def test_a_summary_naming_only_drugs_whose_use_does_not_fit_gets_no_dose_line():
    reply = "For symptomatic bradycardia, the guideline names fentanyl and midazolam before pacing."
    other = [chunk("Symptomatic Bradycardia", 61, "TRANSCUTANEOUS PACING. Consider fentanyl for pain and midazolam "
                   "for anxiolysis before pacing a conscious patient.")]
    a = make(other, reply)[0](BRADY_Q)
    # a drug shown without a tap is never spoken: the summary naming them is dropped (owner, 2026-12-14)
    assert a["summary"] is None and a["spoken"] == lane.FAILED, a["spoken"]
    assert any(p.startswith("names a drug shown without a tap") for p in a["summary_problems"]), a["summary_problems"]
    assert "fentanyl" not in a["listed"] and "midazolam" not in a["listed"]


@needs_bench
@needs_pocket
def test_a_summary_naming_a_fitting_drug_still_gets_the_dose_line():
    a = make(BRADY, "For symptomatic bradycardia, the guideline recommends atropine.")[0](BRADY_Q)
    assert a["spoken"].endswith(lane.NEXT_STEP) and "atropine" in a["listed"]


def test_the_check_rules_record_the_drug_list_rule():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    one = rules[rules.index("### 6a.1"):rules.index("### 6a.2")]
    assert "**A drug's signed use and the question (owner, 2026-12-14)**" in one


@needs_bench
@needs_pocket
@pytest.mark.parametrize("question, drug", [
    ("needs meds for a v-tach patient", "amiodarone"),       # signed for pulseless V-tach: a patient with a pulse?
])
def test_a_use_that_shares_a_word_but_names_something_not_asked_does_not_fit(question, drug):
    """A signed use fits by its words only when every word of one of its alternatives is asked: "Chest pain
    secondary to stimulant use" shares "pain" with a burn pain question but names the chest."""
    chunks = [chunk("Burn Care", 4, "Treat pain with ketamine or fentanyl; midazolam may be added. Amiodarone is "
                    "used for ventricular tachycardia.")]
    s = make(chunks, "")[0].build_screen(chunks, question)
    rows = {d.name.lower(): d for d in s.drugs}
    assert drug in rows and not rows[drug].fits, rows[drug].line()
    # it shares a word: its signed use is stated exactly, with no tap (owner, 2026-12-14, ruling on #302)
    assert rows[drug].line() == f"{rows[drug].name}: in Pocket for {rows[drug].use}.", rows[drug].line()


@needs_bench
@needs_pocket
def test_a_fitting_drug_shows_the_use_that_fits():
    s = make(BRADY, "")[0].build_screen(BRADY + [chunk("SMOG CY24 REVISION FINAL", 62, "Epinephrine infusion for "
                                                       "bradycardia unresponsive to atropine.")], BRADY_Q)
    rows = {d.name.lower(): d for d in s.drugs}
    assert rows["epinephrine"].fits and rows["epinephrine"].use == "Bradycardia", rows["epinephrine"].line()


# ── owner's rulings on #302 (2026-12-14) ──

VTACH_DOSE = [chunk("Ventricular Tachycardia", 79, "Amiodarone 150 mg IV over 10 minutes.")]   # about the ask


@needs_bench
@needs_pocket
def test_amiodarone_for_a_v_tach_patient_states_its_signed_use_exactly_with_no_tap():
    a = make(VTACH_DOSE, "For ventricular tachycardia, see the findings.")[0]("needs meds for a v-tach patient")
    rows = {d.name.lower(): d for d in a["screen"].drugs}
    assert "amiodarone" in rows, [d.line() for d in a["screen"].drugs]
    row = rows["amiodarone"]
    assert not row.fits and row.line() == "Amiodarone: in Pocket for Cardiac Arrest: V-Fib or Pulseless V-tach."
    assert "amiodarone" not in a["listed"]                      # no tap, not on the last answer's list
    assert not a["spoken"].endswith(lane.NEXT_STEP)


@needs_bench
@needs_pocket
@pytest.mark.parametrize("question", ["needs meds for a pulseless v-tach patient", "v-tach, now in cardiac arrest"])
def test_amiodarone_gets_its_tap_when_the_medic_says_pulseless_or_cardiac_arrest(question):
    s = make(VTACH_DOSE, "")[0].build_screen(VTACH_DOSE, question)
    rows = {d.name.lower(): d for d in s.drugs}
    assert rows["amiodarone"].fits, rows["amiodarone"].line()


class _Record:
    def __init__(self, vitals=None, conditions=()):
        self._v, self._c = vitals or {}, list(conditions)

    def vitals(self):
        return self._v

    def conditions(self):
        return self._c

    def line(self):
        return "Glucose 38 mg/dL."

    def vitals_text(self):
        return "glucose 38 mg/dL"


class _Conversation:
    def __init__(self, record):
        self.record = record


GLUCOSE = [chunk("Hypoglycemia", 3, "If the patient is awake and able to swallow, give oral glucose; otherwise "
                 "give dextrose IV.")]


@needs_bench
@needs_pocket
def test_dextrose_fits_an_oral_glucose_question_when_the_record_shows_hypoglycemia():
    """Finding 47 (owner, 2026-12-14): fit is judged by the condition, not by the wording."""
    ln = make(GLUCOSE, "For hypoglycemia, the guideline recommends oral glucose if the patient can swallow.")[0]
    a = ln("he is awake enough to swallow, should I give oral glucose",
           conversation=_Conversation(_Record({"glucose": 38})))
    rows = {d.name.lower(): d for d in a["screen"].drugs}
    assert rows["dextrose"].fits and rows["dextrose"].use.startswith("Hypoglycemia"), rows["dextrose"].line()


@needs_bench
@needs_pocket
def test_a_normal_glucose_in_the_record_is_no_hypoglycemia():
    s = make(GLUCOSE, "")[0].build_screen(GLUCOSE, "should I give oral glucose", conditions=lane.conditions_of(
        _Record({"glucose": 118})))
    assert not {d.name.lower(): d for d in s.drugs}["dextrose"].fits


# ── owner's ruling on drug lists (2026-12-14): a shared word is not enough ──

PAIN_SHOWN = [chunk("Prolonged Casualty Care Guidelines", 31, "Not every patient requires analgesic medication at "
                    "first, and pain should be reassessed often."),
              chunk("Analgesia and Sedation PFC", 9, "Midazolam 2 mg IV.")]          # a dose-only passage


@needs_bench
@needs_pocket
@pytest.mark.parametrize("question", ["Have a badly burned patient and need pain meds. Hes 80kg", "he's still in pain"])
def test_midazolam_does_not_appear_under_pain(question):
    s = make(PAIN_SHOWN, "")[0].build_screen(PAIN_SHOWN, question)
    assert "midazolam" not in {d.name.lower() for d in s.drugs}, [d.line() for d in s.drugs]


@needs_bench
@needs_pocket
def test_a_drug_named_on_screen_with_several_uses_says_other_uses_and_picks_none():
    s = make(BRADY, "")[0].build_screen(BRADY, BRADY_Q)
    rows = {d.name.lower(): d for d in s.drugs}
    assert rows["midazolam"].line() == "Midazolam: in Pocket for other uses.", rows["midazolam"].line()
    assert not rows["midazolam"].fits


@needs_bench
@needs_pocket
def test_a_drug_shown_without_a_tap_is_never_spoken_by_code():
    reply = "For symptomatic bradycardia, the guideline recommends atropine."
    a = make(BRADY, reply)[0](BRADY_Q)
    spoken = a["spoken"].lower()
    assert "fentanyl" not in spoken and "midazolam" not in spoken and "other uses" not in spoken, a["spoken"]


@needs_bench
@needs_pocket
def test_amiodarone_is_shown_but_never_spoken():
    a = make(VTACH_DOSE, "For ventricular tachycardia, see the findings.")[0]("needs meds for a v-tach patient")
    assert "amiodarone" not in a["spoken"].lower(), a["spoken"]


def test_the_model_is_told_not_to_name_a_drug_shown_without_a_tap():
    screen = lane.Screen()
    screen.findings = [lane.Finding("SMOG", 61, "Consider fentanyl for pain before pacing.")]
    screen.drugs = [lane.DrugRow("Fentanyl", "Pain management", True, lane.IN_POCKET, ["Pain management"], fits=False)]
    system = lane.messages_for(screen, BRADY_Q)[0]["content"]
    assert "- Fentanyl" in system.split("NEVER NAME these drugs")[1]
    assert "- Fentanyl" not in system.split("NEVER NAME these drugs")[0].split("DRUG LIST")[1]


def test_the_check_rules_record_rule_12():
    import pathlib
    rules = (pathlib.Path(lane.__file__).resolve().parents[1] / "docs" / "V6_CHECK_RULES.md").read_text()
    assert "12. **Naming a drug shown without a tap.**" in rules


# ── "Not in the guidelines on this device." is never shown with findings or a drug list (owner, 2026-12-14) ──

def _nothing_alone(a):
    shown = (a["spoken"] or "") + " " + (a["written"] or "") + " " + (a["screen"].note or "" if a["screen"] else "")
    if lane.NOTHING in shown:
        assert not a["screen"].findings, [f.text[:60] for f in a["screen"].findings]
        assert not a["screen"].drugs, [d.line() for d in a["screen"].drugs]


@needs_bench
@needs_pocket
def test_the_model_finding_nothing_clears_the_findings_and_the_drugs():
    a = make(HYPERKALEMIA, lane.NOTHING)[0]("how do I treat hyperkalemia")
    assert a["spoken"] == lane.NOTHING or a["spoken"].startswith("Pocket carries "), a["spoken"]
    assert a["screen"].findings == []
    _nothing_alone(a)


@needs_bench
@needs_pocket
def test_the_model_finding_nothing_with_no_pocket_list_is_the_plain_line_alone():
    a = make(BRADY, lane.NOTHING)[0]("tell me about the pacing pads")
    assert a["spoken"] == lane.NOTHING and a["screen"].findings == [] and a["screen"].drugs == [], a["spoken"]


@needs_bench
@needs_pocket
@pytest.mark.parametrize("asked", ["what can I give for nausea and vomiting?", "what do we have for an asthma attack?",
                                   "how do I treat hyperkalemia", "tell me about the pacing pads"])
def test_nothing_is_one_or_the_other(asked):
    for chunks in ([], HYPERKALEMIA, BRADY):
        _nothing_alone(make(chunks, lane.NOTHING)[0](asked))


# ── sedate, sedation and combative map to Pocket's signed uses (owner, live session 2026-12-14) ──

COMBATIVE = ("Hey, I'm managing a patient right now who is combative.We have an IV established and we need to "
             "sedate them with something.")
AGITATION_PAGE = [chunk("Behavioral Health", 35, "Agitation: use a stepped approach to de-escalation with a focus on "
                        "safety and non-violent behavioral approaches before relying on medication.")]


@needs_bench
@needs_pocket
@pytest.mark.parametrize("question, drugs", [
    (COMBATIVE, {"droperidol", "ketamine", "midazolam"}),
    ("he's combative, need to sedate him", {"droperidol", "ketamine", "midazolam"}),
    ("we need to sedate him after intubation", {"ketamine", "midazolam", "fentanyl"}),
    ("what do we have for sedation?", {"ketamine", "midazolam", "fentanyl"}),
])
def test_sedate_sedation_and_combative_give_pocket_s_signed_drugs(question, drugs):
    rows = make([], "")[0].category_rows(question)
    assert {r["drug"] for r in rows} == drugs, [r["drug"] for r in rows]


@needs_bench
@needs_pocket
def test_the_live_combative_turn_says_what_pocket_carries():
    a = make(AGITATION_PAGE, "For agitation, the guideline recommends de-escalation before medication.")[0](COMBATIVE)
    assert "Pocket carries droperidol, ketamine and midazolam" in a["spoken"], a["spoken"]
    assert a["spoken"].endswith(lane.NEXT_STEP)


@needs_bench
@needs_pocket
def test_the_live_combative_turn_with_no_passage_says_what_pocket_carries():
    a = make([], "unused")[0](COMBATIVE)
    assert a["spoken"].startswith("Pocket carries droperidol, ketamine and midazolam"), a["spoken"]


@needs_bench
@needs_pocket
def test_a_summary_that_names_pocket_s_drugs_gets_no_second_line():
    a = make(AGITATION_PAGE, "For agitation, the guideline recommends de-escalation. Pocket also carries droperidol, "
                             "ketamine and midazolam for agitation.")[0](COMBATIVE)
    assert a["spoken"].count("droperidol") == 1, a["spoken"]


# ── a referral, followed one hop (owner, 2026-12-15) ─────────────────────────
class ReferralSearch:
    """The burn guideline's only pain passage refers to the analgesia guideline."""
    TITLES = ["Burn Wound Management in Prolonged Field Care",
              "Analgesia and Sedation Management During Prolonged Field Care", "Prolonged Casualty Care Guidelines"]

    def __init__(self):
        self.within_asked = []

    def __call__(self, q):
        return [chunk("Prolonged Casualty Care Guidelines", 30, "PAIN MANAGEMENT. Consider pain in three categories: "
                      "mild, moderate and severe. Pain medications should be given when feasible after injury.", 0.321),
                chunk("Burn Wound Management in Prolonged Field Care", 9, "Pain Management\nRefer to Analgesia and "
                      "Sedation Management CPG for Prolonged Field Care. Burns can be painful, and dressing changes "
                      "more so.", 0.319)]

    def titles(self):
        return list(self.TITLES)

    def within(self, q, title):
        self.within_asked.append(title)
        return [chunk(title, 4, "Ketamine is used for moderate to severe pain. Fentanyl is used for severe pain "
                      "when ketamine is not available.", 0.28),
                chunk(title, 5, "Reassess pain after each dose. Monitor the airway and breathing after opioids.", 0.25)]


def test_a_referral_is_shown_with_its_source_then_the_guideline_it_points_to():
    s = ReferralSearch()
    ln = lane.Lane(search=s, model=FakeModel(""), api=API)
    scr = ln.screen_for("I have a badly burned patient and need some recommendations for pain meds.")
    got = [(f.guideline, f.page) for f in scr.findings]
    assert got[0] == ("Burn Wound Management in Prolonged Field Care", 9)
    assert "Refer to Analgesia and Sedation Management CPG" in scr.findings[0].text
    assert s.within_asked == ["Analgesia and Sedation Management During Prolonged Field Care"]
    assert ("Analgesia and Sedation Management During Prolonged Field Care", 4) in got
    assert all(g in ("Burn Wound Management in Prolonged Field Care",
                     "Analgesia and Sedation Management During Prolonged Field Care") for g, _ in got)


def test_a_referral_is_followed_one_hop_only():
    s = ReferralSearch()
    s.within = lambda q, title: (s.within_asked.append(title) or [chunk(title, 2, "Refer to the Burn Wound Management "
                                 "CPG for Prolonged Field Care for wound care and dressing changes.", 0.3)])
    ln = lane.Lane(search=s, model=FakeModel(""), api=API)
    ln.screen_for("I have a badly burned patient and need some recommendations for pain meds.")
    assert len(s.within_asked) == 1


# ── the WMS pack: Reference, not protocol, served apart (owner, 2026-12-15) ───
WMS = "Wilderness Medical Society Clinical Practice Guidelines for the Prevention and Treatment of Heat Illness"
HEAT_PROTOCOL = [chunk("Heat Injury and Rhabdomyolysis", 4, "Cool the casualty at once. Cold water immersion is the "
                       "fastest way to cool a casualty with heat stroke. Monitor the airway and the temperature.", 0.4)]
HEAT_REFERENCE = [chunk(WMS, 7, "Cold water immersion should be used to cool patients with exertional heat stroke. "
                        "Dantrolene is not recommended for heat stroke. Evacuate after cooling.", 0.35)]
HEAT_REPLY = "For heat stroke, the guideline says to cool the casualty at once with cold water immersion."


def _heat_lane(protocol, reference, reply=HEAT_REPLY):
    model = FakeModel(reply)
    return lane.Lane(search=lambda q: list(protocol), model=model, api=API, summary_by="write",
                     reference=lambda q: list(reference)), model


@needs_pocket
def test_protocol_findings_come_first_and_reference_findings_after_under_their_label():
    ln, _ = _heat_lane(HEAT_PROTOCOL, HEAT_REFERENCE)
    scr = ln.screen_for("how do I cool a heat stroke casualty")
    assert [f.label for f in scr.findings] == ["Protocol", "Reference"]
    text = scr.text()
    assert text.index("Heat Injury and Rhabdomyolysis") < text.index("Reference, not protocol") < text.index(WMS)


@needs_pocket
def test_the_summary_says_which_is_which_and_never_merges_them():
    ln, model = _heat_lane(HEAT_PROTOCOL, HEAT_REFERENCE)
    out = ln("how do I cool a heat stroke casualty")
    sent = model.sent[0][0]["content"]
    assert "Heat Injury and Rhabdomyolysis" in sent and WMS not in sent     # the model writes from Protocol only
    assert out["label"] == "Protocol"
    assert lane.REFERENCE_ALSO in out["summary"]
    assert out["summary"].index(HEAT_REPLY.split(",")[0]) < out["summary"].index(lane.REFERENCE_ALSO)


@needs_pocket
def test_with_only_reference_findings_the_answer_is_labelled_reference_and_says_so_first():
    reply = "For heat stroke, the guideline says cold water immersion should be used to cool the patient."
    ln, model = _heat_lane([], HEAT_REFERENCE, reply)
    out = ln("how do I cool a heat stroke casualty")
    assert out["label"] == "Reference"
    assert out["summary"].startswith("Reference, not protocol.")
    assert WMS in model.sent[0][0]["content"]


@needs_pocket
def test_a_reference_drug_not_in_pocket_is_named_with_its_use_only():
    ln, _ = _heat_lane(HEAT_PROTOCOL, HEAT_REFERENCE)
    scr = ln.screen_for("how do I cool a heat stroke casualty")
    rows = {d.name.lower(): d for d in scr.drugs}
    assert "dantrolene" not in rows  # owner, 2026-12-20: no drug Pocket does not carry is listed


def test_a_lane_without_a_reference_pack_is_unchanged():
    ln = lane.Lane(search=lambda q: list(HEAT_PROTOCOL), model=FakeModel(""), api=API)
    assert ln.reference is None


@needs_pocket
def test_a_wms_drug_the_check_did_not_know_is_listed_and_seen_by_the_summary_check():
    assert bc.drugs_named("Acetazolamide speeds acclimatization.") == ["Acetazolamide"]
    ln, _ = _heat_lane([], [chunk(WMS, 5, "Acetazolamide speeds acclimatization and prevents acute mountain "
                                          "sickness. Descend if symptoms worsen.", 0.4)])
    scr = ln.screen_for("how do I prevent altitude sickness")
    rows = {d.name.lower(): d for d in scr.drugs}
    assert "acetazolamide" not in rows  # owner, 2026-12-20: no drug Pocket does not carry is listed
    probs = ln.summary_problems(["Give acetazolamide before the climb."], [], scr, [scr.text()])
    assert any("acetazolamide" in p.lower() for p in probs)


@needs_pocket
def test_when_the_protocol_passages_do_not_answer_the_reference_passages_are_still_shown_as_reference():
    replies = iter([lane.NOTHING, "For heat stroke, the guideline says cold water immersion should be used to cool "
                                  "the patient."])
    sent = []
    ln = lane.Lane(search=lambda q: list(HEAT_PROTOCOL), model=lambda m: (sent.append(m), next(replies))[1], api=API, summary_by="write",
                   reference=lambda q: list(HEAT_REFERENCE))
    out = ln("how do I cool a heat stroke casualty")
    assert out["label"] == "Reference"
    assert out["summary"].startswith("Reference, not protocol.")
    assert [f.label for f in out["screen"].findings] == ["Reference"]
    assert WMS in sent[1][0]["content"] and "Heat Injury and Rhabdomyolysis" not in sent[1][0]["content"]


def test_only_a_reference_packs_section_is_read_for_the_topic():
    """W09 (2026-12-16): a JTS tube-feeding table's "Vomiting" section let a wrong-topic Protocol passage under
    the floor through. JTS and SMOG passages are matched as before #329; only a Reference pack's section counts."""
    assert lane.section_of({"pack": "wms", "section": "Field Treatment > Passive Cooling"}) == \
        "Field Treatment > Passive Cooling"
    assert lane.section_of({"pack": "jts", "section": "Vomiting"}) == ""
    assert lane.section_of({"pack": "smog", "section": "Vomiting"}) == ""
    assert lane.section_of({"source": "v5.1 has no pack"}) == ""


# ── Pocket's list for a use only when the medic asks for drugs, in a phrase (owner, ruling 2, 2026-12-18) ──
# The blind read (2026-12-17): "What do I do?" and "What should I treat?" brought Pocket's list for a use no shown
# passage names (cases 5, 11, 52).

ASKS_FOR_DRUGS = ["what do we have for pain?", "what can I give for nausea and vomiting?", "what can I use for "
                  "symptomatic bradycardia?", "what do I give him for pain and how much", "he is bleeding out from a "
                  "leg wound, what do I give him", "What do we carry for anaphylaxis", "options for seizure",
                  "what are my options for procedural sedation?", "Have a badly burned patient and need pain meds.",
                  "Hes burned really bad, have an IV, need RSI meds", "needs meds for a v-tach patient",
                  "He's combative, we have an IV, need to sedate him", "how much should I give to sedate him after "
                  "intubation", "anything for nausea?", "what's there for a headache?"]
ASKS_NO_DRUGS = ["Tick attached for two days, now fever and a rash. What should I treat?",
                 "Rattlesnake bite on the hand, swelling spreading up the arm. What do I do in the field?",
                 "Climber at 4,500 m with headache and vomiting, now stumbling and confused. What do I do?",
                 "What can I do for hyperkalemia", "what's the treatment for severe malaria",
                 "Short of breath at rest with a wet cough at altitude, and we can't descend tonight. What are my options?",
                 "what is the standard dilution for a keppra bag"]


@pytest.mark.parametrize("question", ASKS_FOR_DRUGS)
def test_a_phrase_that_asks_for_drugs_brings_pocket_s_list(question):
    assert lane.ASKS_WHAT_THERE_IS.search(question), question


@pytest.mark.parametrize("question", ASKS_NO_DRUGS)
def test_a_question_that_does_not_ask_for_drugs_brings_no_pocket_list(question):
    assert not lane.ASKS_WHAT_THERE_IS.search(question), lane.ASKS_WHAT_THERE_IS.search(question).group(0)


# ── Use synonyms for Pocket's signed-use match (owner, ruling 2, 2026-12-18) ──
# Approved: sugar is low, low glucose, glucose low; analgesia, analgesic, painkiller; convulsions, convulsing;
# antiemetic; blood loss; v-tach, vtach, ventricular tachycardia (no tap unless pulseless); a-fib, afib.
# Rejected: fitting, VT, AF, shortness of breath, SOB, pressors, vasopressor. Held: vfib, no pulse.

def _drugs(question):
    return {r["drug"] for r in make([], "")[0].category_rows(question, asked=True)}


@needs_bench
@needs_pocket
def test_the_tick_bite_question_lists_no_pocket_drug_for_a_rash():
    rows = make([], "")[0].category_rows("Tick attached for two days, now fever and a rash. What should I treat?")
    assert rows == [], [r["drug"] for r in rows]


@needs_bench
@needs_pocket
@pytest.mark.parametrize("said, same_as", [
    ("his sugar is low", "for hypoglycemia"), ("low glucose", "for hypoglycemia"), ("glucose low", "for hypoglycemia"),
    ("analgesia for a burn", "for pain"), ("an analgesic", "for pain"), ("a painkiller", "for pain"),
    ("convulsions", "for seizure"), ("he is convulsing", "for seizure"), ("an antiemetic", "for nausea"),
    ("blood loss", "for bleeding"), ("a-fib", "for atrial fibrillation"), ("afib with a fast rate", "for atrial fibrillation")])
def test_an_approved_synonym_gives_the_same_signed_drugs(said, same_as):
    assert _drugs(said) and _drugs(said) == _drugs(same_as), (_drugs(said), _drugs(same_as))


@needs_bench
@needs_pocket
@pytest.mark.parametrize("said", ["a fitting child", "VT", "AF", "shortness of breath", "SOB", "pressors",
                                  "a vasopressor", "vfib", "no pulse"])
def test_a_rejected_or_held_word_is_not_a_synonym(said):
    assert _drugs(said) == set(), _drugs(said)


VTACH_SAID = ["needs meds for a v-tach patient", "what do we have for vtach", "what can I give for ventricular tachycardia"]


@needs_bench
@needs_pocket
@pytest.mark.parametrize("said", VTACH_SAID)
def test_v_tach_shows_the_signed_wide_complex_drugs_with_no_tap(said):
    screen = make([], "")[0].build_screen([], said, asked=True)
    rows = {d.name.lower(): d for d in screen.drugs}
    assert "amiodarone" in rows, [d.line() for d in screen.drugs]
    for d in screen.drugs:
        assert d.in_pocket and not d.fits, d.line()                      # shown, no tap
        assert "with a pulse" in d.line().lower(), d.line()              # its signed use, stated exactly
    assert not screen.asked_use, screen.asked_use


@needs_bench
@needs_pocket
def test_pulseless_v_tach_gets_the_signed_arrest_use_with_a_tap():
    screen = make([], "")[0].build_screen([], "what do we have for pulseless v-tach", asked=True)
    rows = {d.name.lower(): d for d in screen.drugs}
    assert rows["amiodarone"].fits and "Pulseless V-tach" in rows["amiodarone"].use, rows["amiodarone"].line()


@needs_bench
@needs_pocket
def test_a_synonym_counts_in_what_was_asked_so_a_drug_the_passage_names_gets_its_signed_use_and_a_tap():
    """Case 43 (owner, 2026-12-18): "sugar low" is hypoglycemia; the shown passage names dextrose and glucagon, so
    they show "Hypoglycemia" with a tap, though "What do I do?" asks for no Pocket list."""
    c = chunk("Wilderness Diabetes Guideline", 11, "Give oral glucose if the patient can swallow. If the patient "
              "cannot swallow, give glucagon or dextrose and monitor the blood glucose.")
    s = make([c], "")[0].build_screen([c], "Type 1 diabetic hiker, sugar low, too drowsy to swallow. What do I do?")
    rows = {d.name.lower(): d for d in s.drugs}
    for g in ("dextrose", "glucagon"):
        assert rows[g].fits and "hypoglycemia" in rows[g].use.lower(), rows[g].line()

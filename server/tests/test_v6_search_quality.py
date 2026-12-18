"""v6 beta, second session (owner, 2026-12-14): the passages shown answer the question asked.

Never shown: contributor pages, reference lists, tables of contents, supply and packing lists, background
statistics and performance-monitoring sections. A treatment question gets treatment and management passages
first. The same question chooses the same passages with or without punctuation or capitals.
"""
from __future__ import annotations

from collections import Counter

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr
import v6_tidy as tidy

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="no pinned Pocket checkout")
needs_bench = pytest.mark.skipif(not bc.available(), reason="the number check does not import")


def chunk(title, page, text, score=0.5):
    return lane.Chunk(title=title, page=page, text=text, score=score)


TREATMENT = chunk("Hyperkalemia and Dialysis in Deployed Setting", 4,
                  "MEDICAL MANAGEMENT Medical therapy is the first step of management of hyperkalemia. Give albuterol "
                  "by nebulizer to shift potassium. Monitor the electrocardiogram.", 0.29)

NEVER_SHOWN = {
    "contributors": "Provides recommendations for hyperkalemia in the deployed environment. Contributors Devan "
                    "Makati, MD CDR Shane Jensen, MC, USN. First Publication Date: 24 Jan 2017.",
    "contents": "Hyperkalemia Management ........................................................ 4 "
                "Performance Improvement (PI) Monitoring ........................................ 9",
    "references": "Hyperkalemia. 3. Strandenes G, Hervig TA, Bjerkvig CK, et al. The lost art of whole blood. "
                  "J Spec Oper Med. 2014;14(3):13-38. 4. Fisher AD, Miles EA, Cap AP. Tactical Damage Control "
                  "Resuscitation. Mil Med. 2015 Aug;180(8):869-75.",
    "supplies": "SUGGESTED PACKING LIST EQUIPMENT NOTES Minimum Nasopharyngeal airway, oropharyngeal airway, "
                "hyperkalemia kit with a 10mL syringe.",
    "statistics": "Of the 558 patients with AKI listed as a complication, 112 or 20% required renal replacement. "
                  "Evidence from prior conflicts suggests that up to one-third of combat casualties developed "
                  "severe hyperkalemia. Data from the DoDTR show an incidence of 12% in this cohort.",
    "performance": "PERFORMANCE IMPROVEMENT (PI) MONITORING POPULATION OF INTEREST All patients with hyperkalemia. "
                   "INTENT (EXPECTED OUTCOMES) Potassium is measured within 1 hour.",
}


@pytest.mark.parametrize("name", sorted(NEVER_SHOWN))
def test_a_passage_of_a_kind_never_shown_is_dropped(name):
    junk = chunk("Hyperkalemia and Dialysis in Deployed Setting", 1, NEVER_SHOWN[name], 0.40)
    assert tidy.kind(tidy.clean(junk.text)) == name
    assert [c.page for c in tidy.select([junk, TREATMENT], "how do I treat hyperkalemia")] == [4]


def test_a_section_never_shown_is_cut_from_a_passage():
    c = chunk("G", 7, "Treat hyperkalemia with albuterol and monitor the ECG closely. PERFORMANCE IMPROVEMENT (PI) "
                      "MONITORING POPULATION OF INTEREST All patients with hyperkalemia.")
    (out,) = tidy.select([c], "hyperkalemia")
    assert out.text == "Treat hyperkalemia with albuterol and monitor the ECG closely."


def test_citation_and_background_statistics_sentences_are_dropped_from_a_passage():
    c = chunk("G", 3, "Thoracic injuries are present in 12 to 50% of civilian trauma patients. Tube thoracostomy is "
                      "indicated for a hemothorax. See Eastridge BJ, Mabry RL, Seguin P, et al. J Trauma. 2012;73:431.")
    (out,) = tidy.select([c], "chest injury what now")
    assert out.text == "Tube thoracostomy is indicated for a hemothorax."


def test_a_treatment_question_gets_the_treatment_passage_first():
    other = chunk("Hyperkalemia and Dialysis in Deployed Setting", 2,
                  "Hyperkalemia is a potassium level above the normal range in the blood of the casualty.", 0.35)
    names = lambda t: ["albuterol"] if "albuterol" in t else []
    assert [c.page for c in tidy.select([other, TREATMENT], "What can I do for hyperkalemia", names)] == [4, 2]
    assert [c.page for c in tidy.select([other, TREATMENT], "what is hyperkalemia", names)] == [2, 4]


def test_a_passage_off_the_question_s_topic_comes_after_one_on_it():
    off = chunk("Burn Care", 9, "Give ketamine for pain during dressing changes and monitor the airway.", 0.45)
    names = lambda t: ["ketamine"] if "ketamine" in t else []
    assert [c.title for c in tidy.select([off, TREATMENT], "hyperkalemia treatment", names)][0].startswith("Hyperkal")


@pytest.mark.parametrize("asked", ["How do I treat Hyperkalemia?", "how do i treat hyperkalemia",
                                   "HOW DO I TREAT HYPERKALEMIA!!", "how, do I treat hyperkalemia ?"])
def test_the_same_question_chooses_the_same_passages_with_or_without_punctuation_or_capitals(asked):
    other = chunk("Hyperkalemia and Dialysis in Deployed Setting", 2, "Hyperkalemia is common after crush injury "
                                                                       "and should be watched for.", 0.35)
    assert tidy.normalize_question(asked) == "how do i treat hyperkalemia"
    assert [c.page for c in tidy.select([other, TREATMENT], asked)] == \
        [c.page for c in tidy.select([other, TREATMENT], "how do i treat hyperkalemia")]


def _reader(words):
    s = lane.Search.__new__(lane.Search)
    s._vocab = Counter(words)
    return s


def test_the_search_reads_shorthand_and_misspellings_as_guideline_words():
    s = _reader(["suspected"] * 5 + ["tension"] * 50 + ["retention"] * 5 + ["pneumothorax"] * 40 + ["trachea"] * 9
                + ["deviated"] * 4 + ["seizing"] * 3 + ["arrest"] * 9 + ["hypothermic"] * 4)
    assert s.reads("susected tention pneumo, trachea deviated!") == "suspected tension pneumothorax trachea deviated"
    assert s.reads("Pt siezing") == "patient seizing"
    assert s.reads("hypothermic arest") == "hypothermic arrest"
    assert s.reads("He's tanking") == "hes tanking"          # an English verb with an ending is read as typed
    assert s.reads("versed now") == "versed now"              # a drug name is never read as another word


def test_the_search_never_reads_a_real_word_as_another_word():
    """Owner, 2026-12-18: the spelling fix never changes a word that is already a real word. The blind read
    read "hiker" as "thicker" (case 83) and "tonight" as "tight" (case 9)."""
    s = _reader(["thicker"] * 9 + ["tight"] * 9 + ["night"] * 3 + ["cold"] * 9 + ["shivering"] * 5 + ["altitude"] * 9
                + ["descent"] * 9 + ["tension"] * 50 + ["seizing"] * 3)
    assert s.reads("Hiker found cold, has stopped shivering") == "hiker found cold has stopped shivering"
    assert s.reads("we cant descend tonight") == "we cant descend tonight"
    assert s.reads("two hikers") == "two hikers"
    assert s.reads("tention pneumo") == "tension pneumothorax"   # "tention" is an old spelling, not a real word now
    assert s.reads("Pt siezing") == "patient seizing"
    s.others = [_reader(["hyperkalemia"] * 9 + ["norepinephrine"] * 9)]   # a word of the other guideline index
    assert s.reads("hyperkalemia and norepinephrine") == "hyperkalemia and norepinephrine"


@needs_bench
@needs_pocket
def test_the_lane_shows_the_chosen_passages_not_the_search_s_first_four():
    junk = [chunk("Hyperkalemia and Dialysis in Deployed Setting", p, NEVER_SHOWN[k], 0.5)
            for p, k in enumerate(sorted(NEVER_SHOWN), 10)]
    ln = lane.Lane(search=lambda q: junk + [TREATMENT], model=lambda m: "", api=API)
    s = ln.screen_for("What can I do for hyperkalemia")
    assert [(f.guideline, f.page) for f in s.findings] == [("Hyperkalemia and Dialysis in Deployed Setting", 4)]


@needs_bench
@needs_pocket
def test_a_finding_left_as_a_fragment_is_not_shown():
    c = chunk("Hyperkalemia and Dialysis in Deployed Setting", 5,
              "Table 1. Give calcium gluconate 3 g IV over 10 minutes for a potassium above 6.5 meq/L.")
    s = lane.Lane(search=lambda q: [c], model=lambda m: "", api=API).build_screen([c], "hyperkalemia")
    assert s.findings == []


# ── the router adds no words the medic did not say (owner, search piece b, 2026-12-18: case 24) ──

class _Routed:
    matched_protocol, confidence = "CBRN", "HIGH"
    enhanced_search_query = "frozen toes rewarm hypothermia CBRN chemical injury"


class _Client:
    def __init__(self):
        self.asked = []

    def query(self, q, n_results, where=None):
        self.asked.append(q)
        return {"documents": [[]], "metadatas": [[]], "distances": [[]]}


def test_the_search_is_the_medic_s_words_not_the_router_s():
    import types
    s = _reader(["frozen"] * 3 + ["toes"] * 3 + ["rewarm"] * 3)
    s.client, s.top_k, s.floor, s._common = _Client(), 20, 0.10, set()
    s.router = types.SimpleNamespace(route=lambda *a: _Routed())     # were it still asked, its words are not used
    s._oc = types.SimpleNamespace(is_vent_settings_query=lambda q: False, retrieval_species_filter=lambda q: None)
    s("frozen toes, rewarm?")
    assert s.client.asked == ["frozen toes rewarm"], s.client.asked

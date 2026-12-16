"""Finding 63 (owner, 2026-12-16): an evidence-grade line is attached at ingest to its recommendation as a tag.
It is shown as a small label beside the passage, never spoken, and never counted as a sentence. The grade is not
dropped, and how repeats are counted is unchanged (v6_check/flagged/test_flagged.failures)."""
import json
import sys

import pytest

import v6_lane as lane
import v6_pack_ingest as ing
from test_v6_lane import API, FakeModel, needs_pocket

STRONG_LOW = "Strong recommendation, low-quality evidence"


@pytest.mark.parametrize("raw,text,grades", [
    ("We recommend irrigating the wound. Grade: Strong recommendation, low-quality evidence.\nClose it later.",
     "We recommend irrigating the wound.\nClose it later.",
     [("Strong recommendation, low-quality evidence", "We recommend irrigating the wound.")]),
    ("We suggest that blisters should be left\nintact in most situations. Grade: Weak recommendation,\n"
     "low-quality evidence.\nWe suggest debridement.",
     "We suggest that blisters should be left\nintact in most situations.\nWe suggest debridement.",
     [("Weak recommendation, low-quality evidence",
       "We suggest that blisters should be left\nintact in most situations.")]),
    ("Restrict fluids in a patient with EAH. Recommendation grade: 1C.\nEvacuate at once.",
     "Restrict fluids in a patient with EAH.\nEvacuate at once.",
     [("Recommendation grade: 1C", "Restrict fluids in a patient with EAH.")]),
    ("Use foam dressings on burns. Grade:\nrade:\nWeak recommendation, moderate-quality evidence.\nRest.",
     "Use foam dressings on burns.\nRest.",
     [("Weak recommendation, moderate-quality evidence", "Use foam dressings on burns.")]),
    ("We recommend that dehydration be\nminimized in heat illness (strong recommendation,\nmoderate-quality evidence). "
     "For mild heat illness, give oral fluids.",
     "We recommend that dehydration be\nminimized in heat illness. For mild heat illness, give oral fluids.",
     [("Strong recommendation, moderate-quality evidence",
       "We recommend that dehydration be\nminimized in heat illness")]),
    ("Avoid shocks while CO2 builds (Evidence grade: 1C). Ventilate.",
     "Avoid shocks while CO2 builds. Ventilate.", [("Evidence grade: 1C", "Avoid shocks while CO2 builds")]),
    ("Check for ticks daily. Recommendation grade: Expert opinion.\nShower.", "Check for ticks daily.\nShower.",
     [("Recommendation grade: Expert opinion", "Check for ticks daily.")]),
])
def test_a_grade_line_becomes_a_tag_on_its_recommendation(raw, text, grades):
    got, tags = ing.grade_tags(raw)
    assert got == text
    assert [(t["grade"], t["recommendation"]) for t in tags] == grades


def test_text_between_a_cut_grade_and_its_words_is_kept():
    """A PDF column can cut into a grade ('Grade:\\n.69 If Weak ...'): the grade comes off, the other words stay."""
    got, tags = ing.grade_tags("Use foam dressings. Grade:\n.69 If Weak recommendation, moderate-quality evidence.\n"
                               "evac- We recommend antibiotics.")
    assert "Grade" not in got and "recommendation," not in got and ".69 If" in got
    assert tags[0]["grade"] == "Weak recommendation, moderate-quality evidence"


def test_a_passage_is_never_cut_between_a_grade_label_and_its_grade():
    lines = [ing.Line(5, t) for t in ["x" * 60 + " We recommend fluids.", "Give them early. Grade:",
                                      "Weak recommendation, low-quality evidence.", "y" * 40 + "."]]
    sec = ing.Section("Treatment", lines)
    old = ing.LIMIT
    ing.LIMIT = 120
    try:
        texts = [t for _, t, _, _ in ing.passages(sec)]
    finally:
        ing.LIMIT = old
    assert not any(t.rstrip().endswith("Grade:") for t in texts)


def test_a_passage_with_no_grade_is_unchanged():
    raw = "Apply a tourniquet high and tight. Grade the wound by depth (grade 2 is partial)."
    assert ing.grade_tags(raw) == (raw, [])


def test_the_passage_carries_its_grades_into_the_build_and_the_index():
    p = ing.Passage("wms", "Basic Wound Management", "", "2024", "w.pdf", "Treatment", 5, 5, "text",
                    "Irrigate the wound.", grades=[{"grade": STRONG_LOW, "recommendation": "Irrigate the wound."}])
    assert p.grades and "grades" in json.dumps({"id": p.id, **__import__("dataclasses").asdict(p)})
    assert json.loads(ing.index_metadata(p)["grades"]) == p.grades
    assert "grades" not in ing.index_metadata(ing.Passage("wms", "g", "", "", "f", "s", 1, 1, "text", "x"))


def _graded(title, page, rec, other):
    return lane.Chunk(title=title, page=page, text=f"{rec} {other}", score=0.5, label="Reference",
                      grades=[{"grade": STRONG_LOW, "recommendation": rec}])


@needs_pocket
def test_a_grade_is_a_label_on_its_finding_never_a_sentence_on_the_screen():
    ln = lane.Lane(search=lambda q: [], model=FakeModel(""), api=API)
    chunks = [_graded("Basic Wound Management", 5, "We recommend irrigating the wound with clean water.",
                      "Remove debris from the wound."),
              _graded("Pit Viper Envenomation", 3, "We recommend against a tourniquet for a snakebite.",
                      "Keep the limb still and evacuate.")]
    scr = ln.build_screen(chunks, "tourniquet on 4 hours, can I take it off")
    assert [f.grades for f in scr.findings] == [[STRONG_LOW], [STRONG_LOW]]
    assert "Grade" not in scr.text() and "quality evidence" not in scr.text()


@needs_pocket
def test_a_grade_goes_with_its_recommendation_when_that_sentence_is_dropped():
    ln = lane.Lane(search=lambda q: [], model=FakeModel(""), api=API)
    c = lane.Chunk(title="Burns", page=9, text="Prepare the patient for a laparotomy at the next role. Cool the burn with clean water.",
                   score=0.5, grades=[{"grade": STRONG_LOW,
                                       "recommendation": "Prepare the patient for a laparotomy at the next role."}])
    scr = ln.build_screen([c], "burn care")
    assert scr.findings and scr.findings[0].grades == []


def test_the_repeat_count_is_unchanged_and_the_screen_passes_it():
    """a017: the screen with two passages graded alike no longer repeats a sentence, with failures() as it is."""
    sys.path.insert(0, str(__import__("pathlib").Path(lane.__file__).parent / "v6_check" / "flagged"))
    import test_flagged as tf
    t = {"must_contain": [], "must_not": [], "question": "x"}
    graded_alike = "\n".join([f"Grade: {STRONG_LOW}."] * 3)
    assert tf.failures(t, graded_alike) == ["repeats a sentence 3 times"]      # the count is as it was
    scr = lane.Screen(findings=[lane.Finding("A", 1, "Irrigate the wound.", grades=[STRONG_LOW]),
                                lane.Finding("B", 2, "Splint the limb.", grades=[STRONG_LOW]),
                                lane.Finding("C", 3, "Evacuate early.", grades=[STRONG_LOW])])
    assert tf.failures(t, scr.text()) == []


def test_the_beta_page_shows_a_grade_as_a_label_beside_the_passage():
    import v6_beta as beta
    scr = lane.Screen(findings=[lane.Finding("A", 1, "Irrigate the wound.", grades=[STRONG_LOW])])
    assert beta.screen_json(scr)["findings"][0]["grades"] == [STRONG_LOW]
    assert "f.grades" in beta.PAGE and '"grade"' in beta.PAGE

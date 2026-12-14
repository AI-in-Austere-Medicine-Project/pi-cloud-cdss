"""v6 beta, visual (owner, first beta session, 2026-12-14): the findings as the medic reads them."""
from __future__ import annotations

import v6_lane as lane
import v6_tidy as tidy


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


def test_a_pocket_drug_for_another_use_says_so():
    row = lane.DrugRow("Dextrose", "Hypoglycemia", True, lane.IN_POCKET, ["Hypoglycemia"], other_use=True)
    assert row.line() == "Dextrose: in Pocket for hypoglycemia"
    assert lane.DrugRow("Albuterol", "Hyperkalemia", True, lane.IN_POCKET).line() == "Albuterol: Hyperkalemia (in Pocket)"


def test_the_screen_shows_the_written_form_and_the_voice_the_spoken_one():
    import v6_beta as beta
    assert "a.written||a.spoken" in beta.PAGE


def test_the_drug_list_comes_before_the_findings_and_each_finding_is_a_drop_down():
    """Owner, finding 25 (v6-beta, visual): drugs first; findings collapsed, each opening to its passage."""
    import v6_beta as beta
    page = beta.PAGE
    assert page.index('"head","DRUGS"') < page.index('"head","FINDINGS (')
    assert 'el("details","finding")' in page and 'el("summary","src",src)' in page


def test_the_summary_speaks_like_a_paramedic():
    """Owner, finding 25: two sentences at most, the options first, no "I searched for", a guideline named once."""
    rules = lane.RULES
    assert "Never say what you searched for" in rules and "Name a guideline at most once" in rules
    assert "two sentences at most" in rules and "First say what you searched for" not in rules
    assert "Never tell the medic to give or use a drug" in rules

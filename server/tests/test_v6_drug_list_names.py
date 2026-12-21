"""Names on the drug list (owner, ruling 3, 2026-12-18).

- The body's own hormone is not a drug to give: a name after "arginine" or "endogenous", or before "effects",
  "levels", "secretion" or "release", is not listed (case 17: "arginine vasopressin").
- Blood products are off the drug list, on their own line, with no amounts: "Blood products named: ...".
- A name is listed only when a shown passage names it. A removed dose sentence leaves a stub that names the drug:
  "<Drug>: not in Pocket, dose not shown." for a drug Pocket does not carry (Pocket's own: "<Drug>: ask for the
  dose."), and "<Product>: amount not shown." for a blood product.
"""
from __future__ import annotations

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr

API = vr.pinned_api()
pytestmark = [pytest.mark.skipif(API is None, reason="no pinned Pocket checkout"),
              pytest.mark.skipif(not bc.available(), reason="the number check does not import")]


def screen(text, question="what do I do"):
    ln = lane.Lane(search=lambda q: [], model=None, api=API)
    return ln.build_screen([lane.Chunk("Guideline", 3, text)], question)


def names(s):
    return {d.name.lower() for d in s.drugs}


def test_the_body_s_own_hormone_is_not_listed():
    s = screen("Arginine vasopressin effects make urine output unreliable. Restrict fluids until the patient "
               "urinates.")
    assert "vasopressin" not in names(s), [d.line() for d in s.drugs]


def test_a_hormone_given_as_a_drug_is_not_listed_as_pocket_does_not_carry_it():
    s = screen("Vasopressin may be used for refractory shock when other drugs fail to raise the pressure.")
    assert "vasopressin" not in names(s), [d.line() for d in s.drugs]  # owner, 2026-12-20: no drug Pocket does not carry is listed (vasopressin)


def test_blood_products_are_on_their_own_line_not_the_drug_list():
    s = screen("Transfuse LTOWB or FWB first for hemorrhagic shock. If whole blood is not available, give FFP and "
               "RBCs in a balanced ratio.")
    assert not {"ltowb", "fwb", "ffp", "rbcs", "rbc", "whole blood"} & names(s), [d.line() for d in s.drugs]
    assert s.blood == ["whole blood", "plasma", "red cells"], s.blood
    assert "Blood products named: whole blood, plasma, red cells." in s.text()


def test_a_removed_dose_sentence_for_a_drug_not_in_pocket_leaves_a_stub():
    s = screen("Treat status epilepticus promptly. Give lorazepam 4 mg IV. Protect the airway.")
    assert "Lorazepam: not in Pocket, dose not shown." in s.findings[0].text, s.findings[0].text
    assert "lorazepam" not in names(s)  # owner, 2026-12-20: no drug Pocket does not carry is listed


def test_a_removed_blood_amount_leaves_a_stub_and_no_amount():
    s = screen("Start resuscitation at once. Transfuse 2 units of whole blood. Reassess the pulse after each unit.")
    assert "Whole blood: amount not shown." in s.findings[0].text, s.findings[0].text
    assert "2 units" not in s.text()
    assert s.blood == ["whole blood"]


def test_a_name_only_in_a_passage_that_is_not_shown_is_not_listed():
    ln = lane.Lane(search=lambda q: [], model=None, api=API)
    s = ln.build_screen([lane.Chunk("Guideline", 3, "Give lorazepam 4 mg IV."),
                         lane.Chunk("Guideline", 4, "Protect the airway and turn the patient on the side during the "
                                                    "seizure.")], "seizure, what do I do")
    assert [f.page for f in s.findings] == [4], [f.page for f in s.findings]
    assert "lorazepam" not in names(s), [d.line() for d in s.drugs]

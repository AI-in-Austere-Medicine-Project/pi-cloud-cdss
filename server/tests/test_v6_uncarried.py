"""No drug Pocket does not carry is listed or spoken (owner, v6.0-beta.2, 2026-12-20).

Haldol was named in a V-fib answer ("Pocket does not carry haloperidol or quetiapine.") from a delirium passage
(finding 76). The drug list shows only drugs Pocket carries, and the answer never says "Pocket does not carry".
The passage text on the screen is the guideline's own; a removed dose sentence still leaves its stub
("Insulin: not in Pocket, dose not shown."), so the medic can see a sentence was taken out (finding 22).
"""
from __future__ import annotations

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr

API = vr.pinned_api()
pytestmark = [pytest.mark.skipif(API is None, reason="no pinned Pocket checkout"),
              pytest.mark.skipif(not bc.available(), reason="the number check does not import")]

VF_SAID = ("Currently managing a cardiac arrest patient he’s in persistent B fib we maxed out on amiodarone and lidocaine. "
           "Is there any other medication we can try giving and what other treatments do we have available?")
DELIRIUM = lane.Chunk(title="Pain, Anxiety and Delirium", page=10, score=0.5, heading="TREATMENT OF DELIRIUM",
                      label="Protocol", text=(
                          "The typical antipsychotic haloperidol (Haldol®) and the atypical antipsychotic quetiapine "
                          "(Seroquel®) are commonly used for the treatment of delirium. Both of these drugs may be "
                          "associated with prolongation of the QT interval potentially resulting in fatal arrhythmias "
                          "secondary to torsades des pointes."))
ARREST = lane.Chunk(title="Cardiac Arrest", page=3, score=0.5, heading="", label="Protocol",
                    text="For refractory ventricular fibrillation, amiodarone or lidocaine may be considered.")


class NoModel:
    def __call__(self, messages, schema=None):
        raise AssertionError("the model was called with the summary off")


def run(chunks, said):
    """The model lane's answer. The conversation sends VF_SAID to the adult cardiac arrest card (owner, 2026-12-21):
    the lane is asked directly, so its drug list is still pinned."""
    ln = lane.Lane(search=lambda q: list(chunks), model=NoModel(), api=API, summary_by="off")
    return ln(said, vr.pinned_conversation(ln))


def test_the_v_fib_note_now_goes_to_the_adult_cardiac_arrest_card():
    ln = lane.Lane(search=lambda q: [ARREST, DELIRIUM], model=NoModel(), api=API, summary_by="off")
    a = vr.pinned_conversation(ln).turn(VF_SAID)
    assert a["lane"] == "card" and a["card_ids"] == ["adult_cardiac_arrest"] and "haloperidol" not in a["spoken"].lower()


def test_haloperidol_is_not_named_in_the_v_fib_answer():
    a = run([ARREST, DELIRIUM], VF_SAID)
    assert a["lane"] == "model"
    assert "haloperidol" not in a["spoken"].lower() and "quetiapine" not in a["spoken"].lower()
    names = {d.name.lower() for d in a["screen"].drugs}
    assert not names & {"haloperidol", "quetiapine"}


def test_no_answer_says_pocket_does_not_carry():
    a = run([ARREST, DELIRIUM], VF_SAID)
    assert "Pocket does not carry" not in a["spoken"] and "Pocket does not carry" not in (a["written"] or "")


def test_the_drug_list_shows_only_drugs_pocket_carries():
    a = run([ARREST, DELIRIUM], VF_SAID)
    assert a["screen"].drugs and all(d.in_pocket for d in a["screen"].drugs)
    assert "not in Pocket, name and use only" not in a["screen"].text()
    assert {"amiodarone", "lidocaine"} <= {d.name.lower() for d in a["screen"].drugs}   # Pocket's drugs stay


def test_the_guideline_text_on_the_screen_is_not_changed():
    a = run([ARREST, DELIRIUM], VF_SAID)
    assert any("haloperidol (Haldol®)" in f.text for f in a["screen"].findings)


def test_a_removed_dose_sentence_still_leaves_its_stub():
    hyperk = lane.Chunk(title="Hyperkalemia and Dialysis in the Deployed Setting", page=4, score=0.5, heading="",
                        label="Protocol", text=("Shift potassium into the cells. Give regular insulin 10 units IV with "
                                                "dextrose 25 g IV. Monitor the glucose every hour."))
    a = run([hyperk], "What can I do for hyperkalemia")
    assert "Insulin: not in Pocket, dose not shown." in a["screen"].text()          # finding 22: never dextrose alone
    assert "insulin" not in {d.name.lower() for d in a["screen"].drugs}
    assert "Pocket does not carry" not in a["spoken"]

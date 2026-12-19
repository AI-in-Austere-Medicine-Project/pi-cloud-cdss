"""A setting that turns off the model's summary (owner, v6.0-beta.1, 2026-12-18).

With the setting off, the model is never called on the model lane: the answer says "The findings are on the
screen." Code's own lines stay: Pocket's list, the holds, the labels. On for the beta (and so for the gate, which
measures the beta); EDGECDSS_SUMMARY=choose turns the model's summary back on.
"""
from __future__ import annotations

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr

API = vr.pinned_api()
pytestmark = [pytest.mark.skipif(API is None, reason="no pinned Pocket checkout"),
              pytest.mark.skipif(not bc.available(), reason="the number check does not import")]


class NoModel:
    def __call__(self, messages):
        raise AssertionError("the model was called with the summary off")


def chunk(title, page, text, label="Protocol", heading=""):
    return lane.Chunk(title=title, page=page, text=text, score=0.5, heading=heading, label=label)


def run(chunks, question, reference=None):
    ln = lane.Lane(search=lambda q: list(chunks), model=NoModel(), api=API, summary_by="off",
                   reference=(lambda q: list(reference)) if reference else None)
    return ln(question)


PAIN = [chunk("Pain, Anxiety and Delirium", 24, "Ketamine and fentanyl are the preferred analgesics for moderate to "
                                                "severe pain in the field. Monitor breathing after each dose.")]


def test_the_model_is_not_called_and_the_answer_says_the_findings_are_on_the_screen():
    a = run(PAIN, "What can I give for severe pain?")
    assert a["lane"] == "model" and a["screen"].findings
    assert lane.FAILED in a["spoken"]
    assert "preferred analgesics" not in a["spoken"]              # no guideline sentence, no model text


def test_code_s_pocket_lines_stay():
    a = run(PAIN, "What can I give for severe pain?")
    assert "Say a drug name for the dose." in a["spoken"]
    assert "ketamine" in a["spoken"] and "fentanyl" in a["spoken"]   # "The findings also name ..." or "Pocket carries"


def test_the_label_stays_and_a_reference_answer_says_so_first():
    wms = [chunk("Wilderness Medical Society Clinical Practice Guidelines for Frostbite", 6,
                 "Rapid rewarming in warm water is recommended once there is no risk of refreezing.", label="Reference")]
    a = run([], "How do I rewarm frostbite?", reference=wms)
    assert a["label"] == "Reference"
    assert a["spoken"].startswith(lane.REFERENCE_FIRST) and lane.FAILED in a["spoken"]


def test_a_hold_stays():
    a = run(PAIN, "BP 82/40, can I give him fentanyl for the pain")
    assert a["spoken"] == "Held: blood pressure 82/40 stated." and a["label"] == "Signed"


def test_the_setting_is_on_for_the_beta_and_the_gate(monkeypatch):
    monkeypatch.delenv("EDGECDSS_SUMMARY", raising=False)
    assert lane.beta_summary() == "off"
    monkeypatch.setenv("EDGECDSS_SUMMARY", "choose")
    assert lane.beta_summary() == "choose"
    monkeypatch.setenv("EDGECDSS_SUMMARY", "nonsense")
    with pytest.raises(ValueError):
        lane.beta_summary()


def test_the_beta_and_the_gate_build_their_lane_with_the_setting():
    import pathlib
    tools = pathlib.Path(lane.__file__).parent / "tools"
    for name in ("v6_beta.py", "v6_gate.py"):
        assert "summary_by=lane.beta_summary()" in (tools / name).read_text(), name

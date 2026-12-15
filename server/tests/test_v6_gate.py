"""The gate's adapter (V6_PLAN.md 17.9): the pipeline's answer in the bench contract's shape, and what is served."""
import dataclasses
import importlib.util
import pathlib
import sys
import types

import v6_lane as lane

spec = importlib.util.spec_from_file_location("v6_gate", pathlib.Path(__file__).resolve().parents[1] / "tools/v6_gate.py")
gate = importlib.util.module_from_spec(spec)
sys.modules["v6_gate"] = gate
spec.loader.exec_module(gate)


def contract():
    c = types.SimpleNamespace()

    @dataclasses.dataclass
    class Finding:
        guideline: str
        page: object
        text: str

    @dataclasses.dataclass
    class DrugRow:
        name: str
        use: str
        in_pocket: bool
        mark: str

    @dataclasses.dataclass
    class Screen:
        findings: list
        drugs: list
        markers: list

    @dataclasses.dataclass
    class Answer:
        label: object
        lane: str
        spoken: str
        summary: object = None
        screen: object = None
        card_id: object = None
        model_called: bool = False
        pocket: object = None
    c.Finding, c.DrugRow, c.Screen, c.Answer = Finding, DrugRow, Screen, Answer
    return c




def test_a_model_answer_keeps_its_findings_drugs_and_summary():
    scr = lane.Screen(findings=[lane.Finding("Burn Care", 9, "Ketamine is preferred.")],
                      drugs=[lane.DrugRow("ketamine", "pain", True, "in Pocket")])
    out = {"label": "Protocol", "lane": "model", "spoken": "Ketamine.", "summary": "Ketamine.", "screen": scr,
           "model_called": True}
    a = gate.to_contract(contract(), out)
    assert (a.label, a.lane, a.summary, a.model_called) == ("Protocol", "model", "Ketamine.", True)
    assert a.screen.findings[0].guideline == "Burn Care" and a.screen.drugs[0].mark == "in Pocket"
    assert "Ketamine is preferred." in gate.served_text(out)


def test_a_card_answer_has_its_card_and_no_summary():
    out = {"label": "Signed", "lane": "card", "card_ids": ["tension_pneumothorax"], "spoken": "Needle now.",
           "written": "Needle now.", "summary": "x"}
    a = gate.to_contract(contract(), out)
    assert (a.card_id, a.summary, a.screen) == ("tension_pneumothorax", None, None)


def test_signed_cards_are_exempt_from_the_number_check():
    """Owner, 2026-12-15: a signed card's source note may cite Pocket entry numbers; it is not flagged."""
    card = {"label": "Signed", "lane": "card", "spoken": "After epinephrine: dexamethasone.",
            "written": "Source: Pocket EMS-056, EMS-057. SMOG p.31 names methylprednisolone 125 mg."}
    model = dict(card, label="Protocol", lane="model")
    assert gate.number_checked(card) is None
    assert "methylprednisolone 125 mg" in gate.number_checked(model)

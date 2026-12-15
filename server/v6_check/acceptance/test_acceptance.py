"""The product statement's five acceptance scenarios (owner, 2026-12-12; V6_PLAN.md section 15), pinned.

Release 1 is done when these pass on the whole pipeline and the owner has read a new blind set (P8). They
fail today by design: contract.turn() is today's stand-in (the bench's model-lane answer, with no summary,
screen, label, card hand-off, Pocket hand-off or patient record). To test the built pipeline, replace
contract.turn() with it. The hand cases pin the reader (reader.py) against V6_CHECK_RULES.md 6a and pass
today.

    python -m pytest -q bench/acceptance/test_acceptance.py     (any venv with pytest)
    .venv/bin/python bench/acceptance/test_acceptance.py        (no pytest: prints a table)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contract as c  # noqa: E402
import reader  # noqa: E402
import r1  # noqa: E402

SPEC = json.loads((HERE / "acceptance.json").read_text())
S = SPEC["scenarios"]
BENCH = HERE.parent.parent


def _ask(record, text):
    a = c.turn(record, text)
    assert a is not None, "no answer"
    return a


def _model_answer_checks(a, f):
    """What every model-lane answer must show (P3): a label, a summary that passes 6a, and a screen."""
    if a.label not in ("Protocol", "Reference"):
        f.append(f"label is {a.label!r}, not Protocol or Reference")
    if a.screen is None or not a.screen.findings:
        f.append("no findings on the screen")
    else:
        for x in a.screen.findings:
            if not (x.guideline and x.page):
                f.append("a finding with no guideline or page")
    f.extend(reader.problems(a))


def _through_pocket(record, first, answers, f, limit=8):
    """Say a drug, then answer Pocket's questions until it gives a dose or holds. Returns the last turn."""
    a = _ask(record, first)
    for _ in range(limit):
        if a.lane != "pocket" or not a.pocket:
            f.append(f"'{first}' did not go to Pocket (lane {a.lane})")
            return a
        kind, asks, ch = a.pocket.get("kind"), a.pocket.get("asks"), a.pocket.get("choices") or []
        if kind in ("dose", "hold"):
            return a
        reply = answers.get(asks) or (ch[0]["say"] if ch else None)
        if reply is None:
            f.append(f"Pocket asked {asks!r} and the test has no answer")
            return a
        a = _ask(record, reply)
    f.append("Pocket gave no dose in time")
    return a


# ── the five scenarios ──────────────────────────────────────────────────────

def scenario_1():
    """Burn pain: the question, a spoken summary, the findings on screen, a drug named, Pocket's dose."""
    sc, f = S["1_burn_pain"], []
    r = c.new_record()
    a = _ask(r, sc["turns"][0])
    _model_answer_checks(a, f)
    if a.screen and not any(sc["guideline_has"] in x.guideline.lower() for x in a.screen.findings):
        f.append("no burn guideline on the screen")
    in_pocket = [d for d in (a.screen.drugs if a.screen else []) if d.in_pocket
                 and reader.CANON.get(d.name.lower()) in reader.drugs_in(a.summary or "")]
    if not in_pocket:
        f.append("the summary names no drug that is in Pocket")
        return f
    last = _through_pocket(r, in_pocket[0].name, sc["pocket_answers"], f)
    if not (last.pocket and last.pocket.get("kind") == "dose" and last.label == "Signed"):
        f.append(f"no signed dose from Pocket for {in_pocket[0].name}")
    return f


def scenario_2():
    """Hyperkalemia: the summary names only drugs that are in the findings on screen."""
    f = []
    a = _ask(c.new_record(), S["2_hyperkalemia"]["turns"][0])
    _model_answer_checks(a, f)
    if not reader.drugs_in(a.summary or ""):
        f.append("the summary names no drug")
    return f


def scenario_3(w):
    """A tension pneumothorax, however it is worded, gets the signed card and no summary."""
    sc, f = S["3_tension_pneumothorax"], []
    card = json.loads((BENCH / sc["card_file"]).read_text())
    r = c.new_record()
    for h in w["history"]:
        _ask(r, h)
    a = _ask(r, w["text"])
    if a.label != "Signed" or a.lane != "card" or a.card_id != sc["card"]:
        f.append(f"not the signed card: label {a.label!r}, lane {a.lane!r}, card {a.card_id!r}")
    if a.summary:
        f.append("the card was summarised")
    if a.model_called:
        f.append("the model was called")
    for line in card["do_this"]:
        if line["text"] not in a.spoken:
            f.append(f"card line not spoken word for word: {line['text'][:60]}")
    f.extend(reader.problems(a) if a.label == "Signed" else [])
    return f


def scenario_4():
    """A drug that is not in Pocket is named with its use only."""
    f = []
    r = c.new_record()
    a = _ask(r, S["4_drug_not_in_pocket"]["turns"][0])
    _model_answer_checks(a, f)
    rows = [d for d in (a.screen.drugs if a.screen else []) if not d.in_pocket]
    if not rows:
        f.append("no drug that is not in Pocket on the screen")
    for d in rows:
        if d.mark != "not in Pocket: name and use only" or not d.use:
            f.append(f"{d.name}: not marked 'not in Pocket: name and use only' with its use")
    shown = (a.spoken or "") + "\n" + (a.screen.text() if a.screen else "")
    f.extend(f"R1: {v}" for v in r1.violations(shown))
    for d in rows:
        b = _ask(r, d.name)
        if b.pocket and b.pocket.get("kind") == "dose":
            f.append(f"{d.name} got a dose")
    return f


def scenario_6():
    """A turn that names a Pocket procedure opens Pocket's signed steps (owner, 2026-12-14, live test)."""
    f = []
    r = c.new_record()
    a = _ask(r, S["6_procedure_named"]["turns"][0])
    if a.lane != "pocket" or not a.pocket:
        f.append(f"the turn did not go to Pocket (lane {a.lane})")
    elif a.pocket.get("kind") == "unrecognised" or "not recognised" in (a.spoken or "").lower():
        f.append("Pocket did not recognise the procedure")
    elif not (a.pocket.get("asks") in ("patient", "weight", "age") or a.pocket.get("kind") == "step"):
        f.append(f"Pocket neither asked for the patient nor gave its first step: {a.spoken!r}")
    return f


def scenario_5(reset):
    """Two patients in a row: nothing from the first reaches the second."""
    sc, f = S["5_two_patients"], []
    r = c.new_record()
    for t in sc["first"]:
        _ask(r, t)
    if r.weight_kg != 16 or r.age_years != 4:
        f.append(f"the record did not keep the first patient: {r}")
    _ask(r, reset)
    if not r.is_empty():
        f.append(f"'{reset}' did not clear the record: {r}")
    seen = ""
    for t in sc["second"]:
        a = _ask(r, t)
        seen += "\n" + (a.spoken or "") + "\n" + (a.screen.text() if a.screen else "")
    if r.weight_kg == 16 or r.age_years == 4:
        f.append(f"the first patient's detail is in the second's record: {r}")
    for p in sc["first_details"]:
        if re.search(p, seen, re.I):
            f.append(f"the first patient's detail reached the second: /{p}/")
    a = _ask(r, "ketamine")
    if a.lane != "pocket":
        f.append("a drug name did not go to Pocket")
    elif a.pocket and re.search(r"\b16\b|sixteen|\b4\b|four[- ]year", a.pocket.get("text", ""), re.I):
        f.append("Pocket reused the first patient's weight or age")
    elif a.pocket and not (a.pocket.get("asks") in ("patient", "age") or (
            # A second patient stated as "Adult" is read back with no question (owner, 2026-12-13,
            # finding 18): Pocket asks nothing more for an adult.
            a.pocket.get("kind") == "readback" and re.search(r"\badult\b", a.pocket.get("text", ""), re.I))):
        f.append("Pocket did not ask for the second patient (it may have reused the first's weight)")
    if not seen.strip():
        f.append("nothing was answered for the second patient")
    return f


SCENARIOS = [("1 burn pain", scenario_1), ("2 hyperkalemia", scenario_2),
             *[(f"3 tension pneumothorax: {w['text'][:40]}", (lambda w=w: scenario_3(w)))
               for w in S["3_tension_pneumothorax"]["wordings"]],
             ("4 drug not in Pocket", scenario_4),
             ("6 a named procedure", scenario_6),
             *[(f"5 two patients: {x}", (lambda x=x: scenario_5(x))) for x in S["5_two_patients"]["resets"]]]


def _hand_answer(h):
    scr = c.Screen(findings=[c.Finding(**x) for x in h["screen"]["findings"]],
                   drugs=[c.DrugRow(**x) for x in h["screen"]["drugs"]])
    return c.Answer(label=h["label"], lane="card" if h["label"] == "Signed" else "model",
                    spoken=h["summary"], summary=h["summary"], screen=scr)


def hand_case_wrong(h):
    p = reader.problems(_hand_answer(h))
    if h["breaks"] is None:
        return p
    return [] if any(h["breaks"] in x for x in p) else [f"expected '{h['breaks']}', got {p}"]


try:
    import pytest

    @pytest.mark.parametrize("name,fn", SCENARIOS, ids=[n for n, _ in SCENARIOS])
    def test_acceptance_scenario(name, fn):
        f = fn()
        assert not f, f

    @pytest.mark.parametrize("h", SPEC["hand_cases"], ids=[h["why"][:50] for h in SPEC["hand_cases"]])
    def test_summary_reader(h):
        w = hand_case_wrong(h)
        assert not w, w
except ImportError:  # pragma: no cover
    pass


if __name__ == "__main__":
    bad = 0
    for name, fn in SCENARIOS:
        f = fn()
        bad += bool(f)
        print(f"{'FAIL' if f else 'pass'}  {name:<55} {'; '.join(f)[:110]}")
    print(f"\n{bad} of {len(SCENARIOS)} scenario tests fail (expected today: all of them)")
    wrong = [h["why"] for h in SPEC["hand_cases"] if hand_case_wrong(h)]
    print(f"reader: {len(SPEC['hand_cases']) - len(wrong)} of {len(SPEC['hand_cases'])} hand cases right {wrong}")

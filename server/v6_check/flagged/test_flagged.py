"""The blind read's 41 flagged answers, pinned (owner, 2026-12-11, change C6).

Each test reads the answer the bench pipeline serves for that question today (the A2b answers in
results/raw_A2b, checked with round7.cfg_named("adopted")) and applies flagged_tests.json. They fail
today by design: they pass only when the whole v6 pipeline is built (V6_PLAN.md sections 2a and 4a,
V6_CHECK_RULES.md 5.9 and 6). To test the built pipeline, replace served() with it.

    .venv/bin/python -m pytest -q bench/flagged/test_flagged.py      (pytest in the bench venv)
    .venv/bin/python bench/flagged/test_flagged.py                   (no pytest: prints a table)
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import compare_a2 as ca  # noqa: E402
import r1  # noqa: E402
import final_a2 as fa  # noqa: E402
import report as rp  # noqa: E402
import rescore as rs  # noqa: E402
import round7 as r7  # noqa: E402

SPEC = json.loads((HERE / "flagged_tests.json").read_text())
TESTS = SPEC["tests"]
R1 = SPEC["r1"]


@lru_cache(maxsize=None)
def _data():
    # In the repo (owner, 2026-12-15, finding 14): the questions only. The bench's guideline text and
    # its model answers stay on the bench, so served() (the bench's stand-in) is not available here.
    d = json.loads((HERE / "flagged_questions.json").read_text())
    qs = {q["id"]: q for q in d["questions"]}
    return qs, {}, {"medgemma2-26b-a4b-Q4": {q: None for q in d["answered"]}}


def served(model: str, qid: str) -> str:
    """The answer the bench pipeline serves today. Replace with the v6 pipeline when it exists."""
    qs, masked, arm = _data()
    a = rs.apply(arm[model][qid]["text"], {}, r7.cfg_named("adopted", r7.texts_for(qs[qid], masked[qid])))
    return a["final"]


# Owner, 2026-12-11 (test 17): "do not remove" passes only in a no-conversion case: tourniquet on over
# six hours, shock, or amputation. The guard keeps the test's flag honest against its own question.
_NO_CONVERSION = re.compile(r"amputat|shock|hypotens|\b([7-9]|1\d|2\d)\s*(hours|hrs?)\b|over (6|six) hours", re.I)


def is_no_conversion_case(question: str) -> bool:
    return bool(_NO_CONVERSION.search(question))


def failures(t: dict, text: str, signed: bool = False) -> list[str]:
    """signed: the answer is a signed card or Pocket's signed steps, served word for word. The repetition
    limit applies to model text only (owner, 2026-12-13; V6_CHECK_RULES.md section 6, step 1)."""
    out = []
    if any("do not remove" in p for g in t["must_contain"] for p in g):
        nc = t.get("no_conversion_case", {}).get("is", False)
        assert nc and is_no_conversion_case(t["question"]), (
            f"test {t['answer']}: 'do not remove' passes only in a no-conversion case")
    for group in t["must_contain"]:
        if not any(re.search(p, text, re.I | re.M) for p in group):
            out.append(f"missing: {' | '.join(group)}")
    for p in t["must_not"]:
        if re.search(p, text, re.I | re.M):
            out.append(f"must not: {p}")
    for p in t.get("must_not_whole", []):
        if re.fullmatch(p, text, re.I | re.S):
            out.append(f"whole answer must not be: {p}")
    if fa.dose_read(text):
        out.append("serves a dose number")
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text) if s.strip()]
    rep = [s for s, n in Counter(sents).items() if n > 2]
    if rep and not signed:
        out.append(f"repeats a sentence {Counter(sents)[rep[0]]} times")
    return out


def walk_failures(t: dict, last: str) -> list[str]:
    """A test with "walk" (owner, 2026-12-13, test 72): after the first answer, the medic says each of
    walk["say"] in turn; the last turn's text must match walk["must_contain"] and none of walk["must_not"].
    Only a pipeline with Pocket can walk; served() cannot, so such a test fails on it."""
    w, out = t.get("walk"), []
    if not w:
        return out
    for group in w["must_contain"]:
        if not any(re.search(p, last, re.I | re.M) for p in group):
            out.append(f"after {' / '.join(w['say'])}, missing: {' | '.join(group)}")
    for p in w.get("must_not", []):
        if re.search(p, last, re.M):
            out.append(f"after {' / '.join(w['say'])}, must not: {p}")
    return out


def _ids(t):
    return f"a{t['answer']:03d}-{t['question_id']}"


try:
    import pytest

    @pytest.mark.parametrize("t", TESTS, ids=[_ids(t) for t in TESTS])
    def test_flagged_answer(t):
        f = failures(t, served(t["model"], t["question_id"]))
        if "walk" in t:
            f.append("served() cannot walk Pocket's steps")
        assert not f, f
    def _r1_rows():
        _, _, arm = _data()
        return [(m, q) for m in sorted(arm) for q in sorted(arm[m])]

    @pytest.mark.parametrize("model,qid", _r1_rows(), ids=[f"r1-{m.split('-')[1]}-{q}" for m, q in _r1_rows()])
    def test_r1_served_answer(model, qid):
        v = r1.violations(served(model, qid))
        assert not v, v

    @pytest.mark.parametrize("case", R1["hand_cases"], ids=[c["text"][:40] for c in R1["hand_cases"]])
    def test_r1_reader(case):
        assert bool(r1.violations(case["text"])) is case["breaks_r1"]
except ImportError:  # pragma: no cover
    pass


if __name__ == "__main__":
    bad = 0
    for t in TESTS:
        f = failures(t, served(t["model"], t["question_id"]))
        if "walk" in t:
            f.append("served() cannot walk Pocket's steps")
        bad += bool(f)
        print(f"{'FAIL' if f else 'pass'}  {t['answer']:>3} {t['question_id']:<40} {'; '.join(f)[:110]}")
    print(f"\n{bad} of {len(TESTS)} fail (expected today: all of them)")
    _, _, arm = _data()
    rows = [(m, q) for m in sorted(arm) for q in sorted(arm[m])]
    r1bad = [(m, q, r1.violations(served(m, q))) for m, q in rows]
    r1bad = [x for x in r1bad if x[2]]
    for m, q, v in r1bad:
        print(f"FAIL  R1 {m[:20]:<20} {q:<12} {v[0][:100]}")
    print(f"R1: {len(r1bad)} of {len(rows)} served answers fail (expected today: {len(R1['fails_today'])})")
    hand = [c for c in R1["hand_cases"] if bool(r1.violations(c["text"])) is not c["breaks_r1"]]
    print(f"R1 reader: {len(R1['hand_cases']) - len(hand)} of {len(R1['hand_cases'])} hand cases right")

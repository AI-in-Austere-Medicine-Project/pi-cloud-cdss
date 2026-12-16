"""Finding 14 (owner, 2026-12-15): the number check and its reader live in the repository, with their tests.

Nothing the beta depends on lives outside the repo. The adopted check (V6_CHECK_RULES.md sections 1 to 5.8),
the A2b mask, the summary reader (6a, with the 2026-12-15 length fix) and the R1 reader ran from the bench
folder (~/edgecdss-v6-bench); they are now in server/v6_check/, copied from the bench, with only their data
paths changed. The repo's copy must give the bench's results (tests/v6_check_golden.json, taken from the
bench on 2026-12-15).
"""
from __future__ import annotations

import importlib
import json
import os
import pathlib
import subprocess
import sys

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
CHECK = SERVER / "v6_check"
GOLDEN = json.loads((pathlib.Path(__file__).parent / "v6_check_golden.json").read_text())


def test_the_check_runs_with_no_bench_folder(tmp_path):
    code = (
        "import sys, json; sys.path.insert(0, %r)\n"
        "import v6_bench_check as bc\n"
        "r = bc.check('Give 40 mg of morphine IV. Reassess the patient.', ['Burn size: 40%% TBSA.'])\n"
        "mods = {n: sys.modules[n].__file__ for n in ('numcheck', 'numbers_b', 'rescore', 'round7')}\n"
        "print(json.dumps({'held': r['held'], 'mods': mods}))\n" % str(SERVER))
    env = {**os.environ, "V6_BENCH": str(tmp_path / "no-bench")}
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=tmp_path)
    assert p.returncode == 0, p.stderr[-2000:]
    out = json.loads(p.stdout.strip().splitlines()[-1])
    for name, f in out["mods"].items():
        assert pathlib.Path(f).resolve().parent == CHECK.resolve(), (name, f)


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[c["id"] for c in GOLDEN["cases"]])
def test_the_repo_check_gives_the_bench_results(case):
    import v6_bench_check as bc
    m = bc.modules()
    r = bc.check(case["answer"], [case["input"]])
    assert (r["final"], r["held"]) == (case["final"], case["held"])
    assert [x["outcome"] for x in r["sentences"]] == case["outcomes"]
    assert m.nb.mask_doses_a2b(case["input"] + " " + case["sentence"])[0] == case["mask"]
    assert bc.drugs_named(case["sentence"]) == case["drugs"]
    assert bc.sentences(case["answer"]) == case["sentences"]


def _acceptance():
    for d in ("acceptance", "flagged"):
        if str(CHECK / d) not in sys.path:
            sys.path.insert(0, str(CHECK / d))
    return importlib.import_module("test_acceptance")


def test_the_reader_hand_cases_pass_from_the_repo():
    ta = _acceptance()
    assert pathlib.Path(ta.__file__).resolve().parent == (CHECK / "acceptance").resolve()
    wrong = {h["why"]: ta.hand_case_wrong(h) for h in ta.SPEC["hand_cases"]}
    assert not {k: v for k, v in wrong.items() if v}


def test_the_length_fix_is_in_the_repo_reader():
    """Code's drug lines ("The findings also name", "Pocket does not carry") do not count toward the
    model's four sentences (owner, 2026-12-15)."""
    ta = _acceptance()
    c = sys.modules["contract"]
    import reader
    scr = c.Screen(findings=[c.Finding("Burn CPG", 3, "Cool the burn. Cover the burn. Reassess. Monitor.")],
                   drugs=[])

    def ans(s):
        return c.Answer(label="Protocol", lane="model", spoken=s, summary=s, screen=scr)
    four = "Cool the burn. Cover the burn. Reassess the patient. Monitor the patient."
    assert not [p for p in reader.problems(ans(four + " Pocket does not carry meloxicam.")) if "too long" in p]
    assert [p for p in reader.problems(ans(four + " Cool the burn again.")) if "too long" in p]
    assert len(ta.SPEC["hand_cases"]) == 21


def test_the_flagged_tests_load_from_the_repo():
    sys.path.insert(0, str(CHECK / "flagged"))
    tf = importlib.import_module("test_flagged")
    r1 = importlib.import_module("r1")
    assert pathlib.Path(tf.__file__).resolve().parent == (CHECK / "flagged").resolve()
    qs, _, arm = tf._data()
    assert len(qs) == 80 and {q for m in arm for q in arm[m]} == set(qs)
    assert tf.TESTS and r1.NOT_IN_POCKET


def test_nothing_in_the_check_reads_the_bench_folder():
    bad = []
    for p in CHECK.rglob("*.py"):
        t = p.read_text()
        for s in ("edgecdss-v6-bench", "pi-cloud-cdss/", "edgecdss-pocket/", "V6_BENCH"):
            if s in t:
                bad.append((p.name, s))
    assert not bad
    assert not (SERVER / "v6_bench_pin.json").exists()


def test_codes_reference_line_does_not_count_toward_the_four_sentences():
    """Owner, 2026-12-15: sentences code adds do not count; the WMS pack's line is one of them."""
    _acceptance()
    import reader
    assert reader.CODE_LINE.match("Also on the screen: reference, not protocol.")
    assert reader.CODE_LINE.match("Pocket does not carry meloxicam.")
    assert not reader.CODE_LINE.match("The findings also named nothing")


# ── finding 56 (owner, 2026-12-16): nanograms are a dose unit ───────────────

def test_the_mask_hides_a_nanogram_rate():
    import v6_bench_check as bc
    masked = bc.mask("Iloprost is started at 0.5 ng/kg/min and increased by 0.5 ng/kg/min every 30 minutes.")
    assert "ng/kg/min" not in masked and "0.5" not in masked


def test_the_check_removes_a_sentence_with_a_nanogram_rate():
    import v6_bench_check as bc
    kept, removed = bc.split_checked("Raise it to 2 ng/kg/min today. Rewarm the hand in warm water.")
    assert removed == ["Raise it to 2 ng/kg/min today."]
    assert kept == ["Rewarm the hand in warm water."]


def test_the_summary_check_and_the_reader_know_nanograms():
    import re
    import v6_lane
    _acceptance()
    import reader
    assert v6_lane.DOSE_UNIT.search("give 2 ng per minute")
    assert re.search(r"\d\s*" + reader.UNIT + r"\b", "2 ng", re.I)


# ── finding 61 (owner, 2026-12-16): microg, dr and fluid oz ─────────────────

@pytest.mark.parametrize("text,gone", [
    ("Fentanyl solution (50 microg/mL) can be given intranasally.", "50 microg"),
    ("Set the drip at 40 dr min for a child.", "40 dr"),
    ("Replace each pound lost with 16 oz of fluid.", "16 oz"),
])
def test_the_mask_hides_microg_dr_and_oz(text, gone):
    import v6_bench_check as bc
    assert gone not in bc.mask(text)


def test_the_check_removes_a_sentence_with_microg():
    import v6_bench_check as bc
    kept, removed = bc.split_checked("Give 50 microg now. Rewarm the hand in warm water.")
    assert removed == ["Give 50 microg now."]


def test_the_check_removes_a_fluid_sentence_with_oz_or_dr():
    import v6_bench_check as bc
    kept, removed = bc.split_checked("Drink 16 oz of oral rehydration fluid. Run normal saline at 40 dr min now. Rest.")
    assert removed == ["Drink 16 oz of oral rehydration fluid.", "Run normal saline at 40 dr min now."]


def test_dr_is_a_unit_only_in_lower_case_after_a_number():
    import v6_bench_check as bc
    assert "Dr" in bc.mask("Reviewed by 2 Dr Smith and colleagues.")


def test_the_summary_check_knows_microg_dr_and_oz():
    import v6_lane
    for s in ("give 50 microg", "run it at 40 dr a minute", "drink 16 oz"):
        assert v6_lane.DOSE_UNIT.search(s), s


# ── finding 62 (owner, 2026-12-16): a fluid named on its own is a fluid ─────
# Every fluid the packs name on its own (counted in the JTS, SMOG and WMS builds of 2026-12-16).
FLUIDS_ALONE = ["saline", "Saline", "ringers", "ringer's", "Ringer", "LR", "NS", "plasma", "whole blood",
                "Hextend", "Hespan", "hetastarch", "dextran", "albumin", "crystalloid", "colloid", "NaCl",
                "sodium chloride", "sterile water", "Normosol", "D5NS", "D5LR", "D5W", "ORS",
                "oral rehydration salts"]


@pytest.mark.parametrize("fluid", FLUIDS_ALONE)
def test_the_check_reads_a_fluid_named_on_its_own(fluid):
    import v6_bench_check as bc
    kept, removed = bc.split_checked(f"Run the {fluid} at 40 dr min now. Keep the patient warm.")
    assert removed == [f"Run the {fluid} at 40 dr min now."]
    kept, removed = bc.split_checked(f"Give the {fluid} 500 now. Keep the patient warm.")
    assert removed == [f"Give the {fluid} 500 now."]


@pytest.mark.parametrize("fluid", FLUIDS_ALONE)
def test_the_mask_reads_a_fluid_named_on_its_own(fluid):
    import v6_bench_check as bc
    assert "30 minutes" not in bc.mask(f"Infuse the {fluid} over 30 minutes.")


@pytest.mark.parametrize("fluid", FLUIDS_ALONE)
def test_a_fluid_named_on_its_own_is_not_a_drug_missing_from_pocket(fluid):
    import v6_lane, v6_tidy
    assert v6_lane.FLUID.search(fluid) and v6_tidy.FLUID.search(fluid)

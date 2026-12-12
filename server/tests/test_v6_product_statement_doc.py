"""The v6 plan carries the owner's product statement (2026-12-12) and what it needs.

Owner, 2026-12-12: put the product statement at the top of V6_PLAN.md, say where the plan matches it and
where it does not, add the answer format, the patient record, the Signed / Protocol / Reference labels and
the five acceptance scenarios, and put its open decisions in the plan's decisions table. Docs only: the
scenarios themselves are pinned in the bench (bench/acceptance/), where they fail today by design.

    cd server && ./run_unit_tests.sh
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = (ROOT / "docs" / "V6_PLAN.md").read_text(encoding="utf-8")


def _section(heading_start: str) -> str:
    m = re.search(r"^## " + re.escape(heading_start) + r".*?(?=^## |\Z)", PLAN, re.S | re.M)
    assert m, f"no section starting '## {heading_start}'"
    return m.group(0)


# Lines of the statement, word for word (owner, 2026-12-12).
STATEMENT_LINES = [
    "EdgeCDSS v6 is a clinical decision support system for a medic who is managing a patient. It is more "
    "than a dose assistant.",
    "It also works as a general reference for wilderness medicine, tropical and other disease, and lab work.",
    "- It never gives a dose, a rate or an amount.",
    "- It says nothing that is not on the screen. Every drug, action and number in the summary must appear "
    "in the findings shown.",
    "- When it names a drug, it ends with the next step: \"Say a drug name for the dose.\"",
    "- A label on every answer: Signed, Protocol or Reference.",
    "A signed card for a life threat is spoken and shown as signed. It is never summarised, because a "
    "summary would change signed words.",
    "- The patient's details (age, weight, what has been given, stated conditions) are kept by code, not by "
    "the model's memory.",
    "- \"Recommend\" means \"the guideline recommends\".",
    "1. Burn pain: the question, a spoken summary, the findings on screen, a drug named, Pocket's dose.",
    "2. Hyperkalemia: the summary names only drugs that are in the findings on screen.",
    "3. A tension pneumothorax, however it is worded, gets the signed card and no summary.",
    "4. A drug that is not in Pocket is named with its use only.",
    "5. Two patients in a row: nothing from the first reaches the second.",
]

OPEN = [
    "Which reference library comes first",
    "The source for each library, and the right to load it",
    "Whether release 1 speaks aloud",
    "The MedGemma terms on serving the model to outside users",
    "A dedicated base-station machine",
]


def test_the_statement_is_at_the_top_of_the_plan_word_for_word():
    first = PLAN.split("\n## ", 2)
    assert first[1].startswith("0. Product statement"), "the statement is not the plan's first section"
    top = _section("0. Product statement")
    for line in STATEMENT_LINES:
        assert line in top, f"not word for word: {line[:60]}"


def test_the_plan_says_where_it_matches_the_statement_and_where_it_does_not():
    s = _section("0a. ")
    for verdict in ("Matches", "Partly", "Does not"):
        assert f"| {verdict}" in s
    for part in ("P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10"):
        assert f"| {part}" in s, f"{part} is not compared"


def test_the_plan_adds_the_answer_format_the_record_the_labels_and_the_scenarios():
    answer = _section("12. ")
    assert "spoken summary" in answer and "screen" in answer and "`V6_CHECK_RULES.md` section 6a" in answer
    assert "not in Pocket: name and use only" in answer
    assert "2a" in _section("2. Routing")
    labels = _section("13. ")
    for label in ("Signed", "Protocol", "Reference, not protocol"):
        assert label in labels
    record = _section("14. ")
    assert "kept by code" in record and "new patient" in record.lower()
    scenarios = _section("15. ")
    assert "bench/acceptance/" in scenarios and "fail today" in scenarios
    for n in range(1, 6):
        assert re.search(rf"^\| {n} \|", scenarios, re.M), f"scenario {n} is not in the table"


def test_the_open_decisions_are_in_the_decisions_table():
    s = _section("11. ")
    rows = [line for line in s.splitlines() if line.startswith("| ")]
    for d in OPEN:
        row = [r for r in rows if d in r]
        assert row, f"not in the decisions table: {d}"
        assert "**Open.**" in row[0]
    assert "Nothing in this section is open." not in s


def test_the_build_order_has_rows_for_the_new_parts():
    s = _section("9. PR order")
    for row in ("| 4c |", "| 4d |", "| 6c |"):
        assert row in s
    assert "Mac or Jetson" not in s


# Owner, 2026-12-12 (after #258 opened): the three readings stand; decision 18 is ruled; decision 19 is
# ruled with a fixed list of phrases; V6_CHECK_RULES.md is versioned beside V6_PLAN.md.
RULES = (ROOT / "docs" / "V6_CHECK_RULES.md").read_text(encoding="utf-8")
# Owner, 2026-12-12: the four of decision 19, then the five proposed phrases, approved.
NEW_PATIENT = ["new patient", "different patient", "next patient", "new casualty",
               "another patient", "next casualty", "different casualty", "another casualty", "new pt"]


def _row(n: int) -> str:
    rows = [r for r in _section("11. ").splitlines() if r.startswith(f"| {n} |")]
    assert len(rows) == 1, f"decision {n}: {len(rows)} rows"
    return rows[0]


def test_decisions_18_and_19_are_ruled():
    assert "**Open.**" not in _row(18) and '"The findings are on the screen."' in _row(18)
    assert "**Open.**" not in _row(19)
    for phrase in NEW_PATIENT:
        assert f'"{phrase}"' in _row(19)
        assert f'"{phrase}"' in _section("14. ")
    assert "not in the list" not in _section("14. ")


def test_the_three_readings_are_recorded_as_ruled():
    s = _section("11. ")
    for reading in ("next-step line", "vent cards", "vital signs"):
        assert reading in s, reading


def test_the_check_rules_are_versioned_beside_the_plan():
    assert RULES.startswith("# EdgeCDSS v6: the dose mask and the number check")
    for heading in ("### 5.9 Arithmetic", "### 5.10 Drugs not in Pocket", "## 6. The whole answer",
                    "## 6a. The spoken summary and the screen", "## Appendix A."):
        assert heading in RULES
    assert "working wording, for the owner:\nV6_PLAN.md section 11, question 18" not in RULES
    assert '"The findings are on the screen."' in RULES and "decision 18" in RULES
    assert "[V6_CHECK_RULES.md](V6_CHECK_RULES.md)" in PLAN

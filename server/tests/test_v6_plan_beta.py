"""V6_PLAN.md records the beta (owner, 2026-12-13): the build order, the findings rule and the parked list."""
import pathlib

PLAN = (pathlib.Path(__file__).resolve().parents[2] / "docs" / "V6_PLAN.md").read_text()


def _section():
    start = PLAN.index("## 16. The beta (owner, 2026-12-13)")
    return PLAN[start:]


def test_the_beta_build_order_is_recorded():
    s = _section()
    for step in ("Routing rules 1 to 5 and the Pocket hand-off", "The model lane", "A basic patient record",
                 "The beta portal on the Mac"):
        assert step in s, step
    assert "not public" in s and "findings list" in s


def test_the_findings_rule_is_recorded():
    s = _section()
    assert "could give a wrong dose or a dangerous instruction" in s
    assert "Everything else goes on the findings list" in s


def test_the_parked_list_is_recorded_and_not_built():
    s = _section()
    assert "### Parked (not built for the beta)" in s
    for item in ("Step-by-step card reading", "The 33 spoken wordings", "#271", "#272",
                 "Voice beyond today's \"Hear it\"", "The child words by voice", "Typed edge cases",
                 "9 of the 13 drugs", "Reference libraries"):
        assert item in s, item


def test_visual_changes_and_signed_content_follow_their_own_paths():
    s = _section()
    assert "v6-beta" in s and "Signed content and safety rules still come to the owner as PRs" in s


def test_beta_2_builds_goal_1_and_parks_goal_2_for_beta_3_with_its_causes():
    s = PLAN
    assert "### v6.0-beta.2 (owner, 2026-12-20)" in s
    park = s.split("### Parked for v6.0-beta.3 (owner, 2026-12-20)", 1)[1].split("\n## ", 1)[0]
    assert "Goal 2" in park
    for cause in ("library rebuilt with the ingest cleaning", "search fixes", "four-sentence limit"):
        assert cause in park, cause


def test_the_haldol_finding_is_logged_with_its_source():
    s = (pathlib.Path(__file__).resolve().parents[2] / "docs/V6_BETA_FINDINGS.md").read_text(encoding="utf-8")
    row = next(x for x in s.splitlines() if x.startswith("| 76 |"))
    for part in ("haloperidol", "Pain, Anxiety and Delirium", "p.10", "jts-dc0782f50d8ef342", "Fixed (owner, 2026-12-20"):
        assert part in row, part

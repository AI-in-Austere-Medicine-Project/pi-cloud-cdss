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

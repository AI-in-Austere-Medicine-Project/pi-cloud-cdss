"""The plan records step-by-step card reading (owner, 2026-12-13), to be built after routing rules 1 to 5.

    cd server && ./run_unit_tests.sh
"""
import re
from pathlib import Path

PLAN = (Path(__file__).resolve().parents[2] / "docs" / "V6_PLAN.md").read_text(encoding="utf-8")


def _section() -> str:
    m = re.search(r"^### Reading a signed card aloud, step by step.*?(?=^#{2,3} )", PLAN, re.S | re.M)
    assert m, "no step-by-step reading section in V6_PLAN.md"
    return " ".join(m.group(0).split())


def test_the_ruling_is_recorded_with_its_date_and_order():
    s = _section()
    assert "owner, 2026-12-13" in s and "after routing rules 1 to 5" in s


def test_the_steps():
    s = _section()
    for words in ("the threat and step one first", '"next", "back" and "repeat" move one step',
                  "one signed line, word for word", "over 20 seconds is read one sentence per step"):
        assert words in s, words


def test_dont_and_the_headings():
    s = _section()
    assert "Don't" in s
    assert "said once on entering the section" in s


def test_what_is_read_and_what_stays_on_the_screen():
    s = _section()
    assert "DO THIS, GIVE and DON'T" in s
    assert "ASSUMES lines are read first, as one step" in s
    assert "WATCH and EVAC IF stay on the screen" in s and "the voice says so at the end" in s


def test_two_cards_and_a_new_life_threat():
    s = _section()
    assert "in the list's order" in s and "A new life threat said mid-card still wins" in s


def test_the_three_open_points_are_ruled():
    """Owner, 2026-12-13, after #273."""
    s = _section()
    assert "Open (owner to rule)" not in s
    assert ('A DON\'T line that already begins with a negative ("Do not", "Don\'t", "Never", "Avoid") is read '
            'as written. Any other DON\'T line gets "Don\'t" in front.') in s
    assert "each spoken DON'T line begins with a negative" in s
    assert "The needle card's THEN line is read as the last step." in s
    assert "ASSUMES, SETTINGS, TITRATE, DON'T" in s


def test_it_has_a_build_row():
    assert re.search(r"^\| 3b-6 \| Step-by-step reading of a signed card", PLAN, re.M)

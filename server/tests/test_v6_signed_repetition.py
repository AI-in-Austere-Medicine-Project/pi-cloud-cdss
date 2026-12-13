"""The repetition limit applies to model text only; signed cards are exempt (owner, 2026-12-13).

Owner, 2026-12-13, on flagged tests 27 and 90 (the anaphylaxis card says "Tap for the dose." after each
drug): "signed cards are exempt from the repetition limit. The limit applies to model text only. Record
it in the rules." A signed card is served whole, word for word (V6_CHECK_RULES.md 6a.3).

    cd server && ./run_unit_tests.sh
"""
import re
from pathlib import Path

import v6_rule0 as r0

ROOT = Path(__file__).resolve().parents[2]
RULES = (ROOT / "docs" / "V6_CHECK_RULES.md").read_text(encoding="utf-8")


def _step_1() -> str:
    six = re.search(r"^## 6\. The whole answer.*?(?=^## )", RULES, re.S | re.M).group(0)
    m = re.search(r"^1\. \*\*Repetition limit\.\*\*.*?(?=^2\. )", six, re.S | re.M)
    assert m, "no step 1 in section 6"
    return " ".join(m.group(0).split())


def test_the_repetition_limit_records_the_owners_ruling():
    step = _step_1()
    assert "model text only" in step
    assert "owner, 2026-12-13" in step
    assert "never" in step and "signed card" in step and "Pocket" in step
    assert "27 and 90" in step


def test_the_open_items_ask_about_the_screen():
    ten = re.search(r"^## 10\. .*?(?=^## )", RULES, re.S | re.M).group(0)
    assert "repetition limit" in ten and "6a.1" in ten


def test_the_signed_anaphylaxis_card_repeats_a_sentence_and_is_served_whole():
    """The case the ruling is about: a signed card with a sentence more than twice, spoken whole."""
    a = r0.answer(r0.rule0("patient with severe anaphylaxis hives throat swelling BP dropping"), None)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", a["spoken"]) if s]
    assert a["label"] == "Signed"
    assert max(sentences.count(s) for s in set(sentences)) > 2
    assert a["spoken"] == " ".join(ln["text"] for ln in a["lines"])

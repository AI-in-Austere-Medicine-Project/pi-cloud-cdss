"""Tidy-up after #400 (owner, 2026-12-22).

1. The First-Time Guide says under its title that it describes v5.1, now retired, and points to the landing page.
   Its two OpenAI API key lines are gone (the pieces table row and the API cost answer): the setup needs no key.
2. The site's "Model card" link reads "v5.1 model card", at the same address.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDE = (ROOT / "START-HERE" / "FIRST_TIME_GUIDE.md").read_text(encoding="utf-8")
SITE = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
NOTE = ("This guide describes EdgeCDSS v5.1, now retired. To try the current systems, go to "
        "https://cdss.arcanekg.com.")


def test_the_note_is_directly_under_the_title():
    head = GUIDE.split("\n---\n", 1)[0]
    assert head.startswith("# First-Time User Guide\n### EdgeCDSS 5.1.0") and NOTE in head, head


def test_the_openai_key_lines_are_gone():
    assert "OpenAI API key" not in GUIDE
    assert "API costs" not in GUIDE and "$1–5" not in GUIDE
    assert "**What does it cost?**" in GUIDE          # the question still has its answer


def test_the_model_card_link_names_v51():
    assert '<a href="https://huggingface.co/akaclinicalco/edgecdss-v3-research">v5.1 model card</a>' in SITE
    assert ">Model card<" not in SITE

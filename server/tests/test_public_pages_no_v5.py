"""Retired v5 is gone from the public websites (owner, 2026-12-22).

Neither public page says "v5" or "Retired", the Index has no v5.1 model card or First-time guide link, and
the roadmap line about the Next column is model-free. The v5.1.0 tag, releases, code and archive stay.
"""
import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
PAGES = ["server/static/offline.html", "web/index.html"]
KNOWS = "Knows what you have already done: in testing on the research copy"


@pytest.mark.parametrize("rel", PAGES)
def test_the_page_has_no_v5_and_no_retired(rel):
    html = (REPO / rel).read_text(encoding="utf-8")
    assert "v5" not in html and "Retired" not in html and "retired" not in html


@pytest.mark.parametrize("rel", PAGES + ["docs/ROADMAP.md"])
def test_the_next_column_line_is_model_free(rel):
    text = (REPO / rel).read_text(encoding="utf-8")
    assert KNOWS in text and "on the bench" not in text


def test_the_index_has_no_v5_links():
    html = (REPO / "web/index.html").read_text(encoding="utf-8")
    assert "model card" not in html and "First-time guide" not in html and "FIRST_TIME_GUIDE" not in html


def test_the_roadmap_does_not_mention_the_retired_portal():
    assert "v5.1 portal is retired" not in (REPO / "docs/ROADMAP.md").read_text(encoding="utf-8")

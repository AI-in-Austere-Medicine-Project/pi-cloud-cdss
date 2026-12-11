"""publications/README.md lists what the project has published (GitHub clean-up 1.7).

Owner, 2026-12-11: list the Substack posts and the 5.x notes, and keep the folder. Before
this, the only entry was the 4.0 technical notes.

    cd server && ./run_unit_tests.sh
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBS = ROOT / "publications" / "README.md"
TEXT = PUBS.read_text(encoding="utf-8")


def test_the_list_names_the_5x_notes():
    assert "CHANGELOG.md#510--2026-10-23" in TEXT
    assert "CHANGELOG.md#500--2026-10-12" in TEXT
    assert "releases/tag/v5.1.0" in TEXT


def test_the_list_names_the_substack_posts_newest_first():
    posts = re.findall(r"\]\((https://aiamp\.substack\.com/p/[\w-]+)\)", TEXT)
    assert "https://aiamp.substack.com/p/edgecdss-pocket-v20" == posts[0]
    assert len(posts) >= 8 and len(set(posts)) == len(posts)


def test_no_placeholder_row_is_left():
    assert "land here as they publish" not in TEXT


def test_every_relative_link_resolves():
    for link in re.findall(r"\]\((\.\./[^)#]+)", TEXT):
        assert (PUBS.parent / link).resolve().exists(), link

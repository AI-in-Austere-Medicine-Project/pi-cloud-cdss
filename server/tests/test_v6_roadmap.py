"""Visitors can see v6 (owner, 2026-12-12).

Owner: "Write docs/ROADMAP.md for EdgeCDSS v6, short and public, in the style of
Pocket's roadmap: what v6 is (from the product statement), what is done (the plan,
the check rules, the four signed cards, the vital-sign rules), what is being built
now, and what comes after (the reference libraries). No internal ruling numbers.
Link to V6_PLAN.md for the detail." The in-development page gets two links, "v6
roadmap" and "v6 code"; the README gets a short note at the top with the same two
links; the project site's EdgeCDSS card links the roadmap.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROADMAP = REPO / "docs" / "ROADMAP.md"
ROADMAP_URL = "https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/blob/main/docs/ROADMAP.md"
V6_CODE_URL = "https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/tree/v6"


def _roadmap():
    return ROADMAP.read_text(encoding="utf-8")


def test_the_roadmap_has_its_four_parts():
    text = _roadmap()
    assert text.startswith("# EdgeCDSS v6 roadmap\n")
    for heading in ("## What v6 is", "## Done", "## Being built now", "## After that"):
        assert f"\n{heading}" in text, heading


def test_the_roadmap_says_what_is_done():
    done = _roadmap().split("## Done", 1)[1].split("\n## ", 1)[0]
    for item in ("plan", "check rules", "limb bleeding", "hemorrhagic shock", "active seizure",
                 "anaphylaxis", "vital-sign rules"):
        assert item in done.lower(), item


def test_the_roadmap_names_the_reference_libraries_after():
    after = _roadmap().split("## After that", 1)[1].lower()
    assert "reference librar" in after
    for lib in ("wilderness", "tropical", "lab"):
        assert lib in after, lib


def test_the_roadmap_links_the_plan_and_carries_the_notice():
    text = _roadmap()
    assert "(V6_PLAN.md)" in text
    assert ("Research prototype. Not validated for clinical use. Not for patient care. "
            "Simulated scenarios only. Enter no patient information (PHI).") in text.replace("**", "")


def test_the_roadmap_carries_no_internal_ruling_numbers():
    text = _roadmap()
    for pattern in (r"\b[A-Z]\d{1,2}[a-z]?\b",                # C1, P5, D4, A35, R1
                    r"\b(?:decisions?|rows?|rulings?|rules?)\s+\d",
                    r"\(owner, \d{4}-\d{2}-\d{2}\)",
                    r"\bsection\s+\d", r"#\d{2,}"):
        hits = re.findall(pattern, text, re.I if "decision" in pattern or "section" in pattern else 0)
        assert not hits, (pattern, hits)
    assert "coming soon" not in text.lower()


def test_the_roadmap_is_short():
    assert len(_roadmap().split()) <= 800


def test_the_landing_page_links_the_v6_release_notes():
    # Owner, 2026-12-22: the landing page links each project's release notes; the roadmap stays on the site.
    html = (REPO / "server/static/offline.html").read_text(encoding="utf-8")
    assert re.search(r'<a [^>]*href="https://github\.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/releases">Release notes</a>',
                     html)
    assert "View code" not in html


def test_the_readme_opens_with_the_v6_note_after_the_shared_header():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    header_end = readme.index("[Substack](https://aiamp.substack.com)\n") + len("[Substack](https://aiamp.substack.com)\n")
    rest = readme[header_end:].lstrip("\n")
    note = rest.split("\n\n", 1)[0]
    # owner, 2026-12-22: the v6 note, word for word
    assert note == ("> **v6 is in research beta.** [Try it](https://v6.arcanekg.com) · "
                    "[release notes](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/releases) · "
                    f"[roadmap](docs/ROADMAP.md) · [v6 code]({V6_CODE_URL}). "
                    "The rest of this README describes v5.1, now retired."), note
    assert "**Current release: 5.1.0**" in readme      # the v5.1 content stays below


def test_the_site_card_links_the_roadmap():
    html = (REPO / "web/index.html").read_text(encoding="utf-8")
    card = next(c for c in re.findall(r'<section class="card">.*?</section>', html, re.S)
                if re.search(r"<h3>EdgeCDSS v6 <span", c))
    assert f'href="{ROADMAP_URL}">v6 roadmap</a>' in card


def test_the_roadmap_does_not_overstate_the_sourcing():
    # Owner, 2026-12-12 (#265 review): quoted lines are checked against their page; lines with
    # no quote are the signing clinician's own and marked so; the vital-sign rules are the clinician's own.
    text = _roadmap()
    assert "traced to its source page" not in text
    assert "each line checked word for word" not in text
    assert "Each card line with a guideline quote was checked word for word against its page." in text
    assert "A line with no quote is the signing clinician's own, and is marked so." in text
    assert "They are the signing clinician's own rules." in text

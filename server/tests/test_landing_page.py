"""cdss.arcanekg.com is the landing page for every CDSS project (owner, 2026-12-22).

- The look of today's page, and its rule: no fonts or scripts from elsewhere.
- The research notice at the top.
- One card per project: a name, a status, the owner's sentences, and a button (v5.1 has none).
- No version numbers in the page text; release-note links go to each project's releases page.
- Footer links: project site, GitHub, Substack.
- The project site (web/index.html) carries the same three names, statuses and descriptions.
"""
import html.parser
import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
LANDING = REPO / "server" / "static" / "offline.html"
SITE = REPO / "web" / "index.html"
ORG = "https://github.com/AI-in-Austere-Medicine-Project"

NOTICE = ("Research prototype. Not validated for clinical use. Not for patient care. "
          "Simulated scenarios only. Enter no patient information (PHI).")
PROJECTS = [
    ("EdgeCDSS v6", "Research beta",
     "A decision support partner for a medic managing a patient. Life threats go to clinician-signed cards, "
     "guideline passages are shown from their source page, and every dose is handed to Pocket."),
    ("EdgeCDSS Pocket", "Released",
     "A voice dose assistant small enough to wear. It reads back what it heard, then gives the dose from a "
     "clinician-signed list. No language model."),
    ("EdgeCDSS v5.1", "Retired", "The earlier portal, retired while v6 is built."),
]
OFFLINE_LINE = "Runs on a research machine and may be offline at times."
V6_NOTES = f"{ORG}/pi-cloud-cdss/releases"
POCKET_NOTES = f"{ORG}/edgecdss-pocket/releases"
V51_CODE = f"{ORG}/pi-cloud-cdss/tree/v5.1.0"


class _Text(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        self._skip += tag in ("style", "script", "title")

    def handle_endtag(self, tag):
        self._skip -= tag in ("style", "script", "title")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _text(html: str) -> str:
    p = _Text()
    p.feed(html)
    return " ".join(" ".join(p.parts).split())


def _cards(html: str) -> list[str]:
    return re.findall(r'<section class="card">(.*?)</section>', html, re.S)


@pytest.fixture(params=["landing", "site"])
def page(request):
    return (LANDING if request.param == "landing" else SITE).read_text(encoding="utf-8")


def test_one_card_per_project_in_order_with_name_status_and_description(page):
    cards = _cards(page)
    assert len(cards) == 3, len(cards)
    for card, (name, status, words) in zip(cards, PROJECTS):
        assert re.search(rf'<h3>{re.escape(name)} <span class="status[^"]*">{status}</span></h3>', card), name
        assert words in _text(card), name


def test_the_buttons(page):
    v6, pocket, v51 = _cards(page)
    assert re.search(r'<a class="[^"]*\bbtn primary\b[^"]*" href="https://v6\.arcanekg\.com">Try the v6 beta</a>', v6) \
        or 'class="try" href="https://v6.arcanekg.com">Try the v6 beta</a>' in v6
    assert re.search(r'href="(?:https://cdss\.arcanekg\.com)?/pocket">Try Pocket</a>', pocket)
    assert "Try" not in _text(v51) and 'class="try"' not in v51 and "btn primary" not in v51


def test_the_v6_card_says_it_may_be_offline(page):
    assert OFFLINE_LINE in _text(_cards(page)[0])


def test_release_notes_go_to_each_projects_releases_page(page):
    v6, pocket, v51 = _cards(page)
    assert f'href="{V6_NOTES}">Release notes</a>' in v6
    assert f'href="{POCKET_NOTES}">Release notes</a>' in pocket
    assert "/releases/tag/" not in page
    assert f'href="{V51_CODE}">' in v51 and "Release notes" not in v51


def test_the_landing_page_has_the_notice_at_the_top():
    html = LANDING.read_text(encoding="utf-8")
    body = html.split("<main>", 1)[1]
    assert NOTICE in _text(body.split('<section class="card">', 1)[0])
    assert _text(body).startswith(NOTICE)


def test_the_landing_page_has_no_version_numbers_in_its_text():
    text = _text(LANDING.read_text(encoding="utf-8"))
    for name, _, _ in PROJECTS:
        text = text.replace(name, "")
    for own in ("v6 is built", "Try the v6 beta"):      # the owner's words name the project, not a release
        text = text.replace(own, "")
    hits = re.findall(r"\bv\d|\d+\.\d+|\bbeta\.\d", text)
    assert not hits, hits


def test_the_landing_page_footer_links():
    footer = LANDING.read_text(encoding="utf-8").split("<footer>", 1)[1].split("</footer>", 1)[0]
    for href, label in (("https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/", "Project site"),
                        (ORG, "GitHub"), ("https://aiamp.substack.com", "Substack")):
        assert f'<a href="{href}">{label}</a>' in footer, label


def test_the_landing_page_loads_nothing_from_elsewhere():
    html = LANDING.read_text(encoding="utf-8")
    assert "<script" not in html and "<link" not in html and "@import" not in html
    assert not re.search(r"url\(\s*['\"]?https?:", html)
    assert "<iframe" not in html and "<img" not in html


def test_the_landing_page_keeps_todays_look():
    html = LANDING.read_text(encoding="utf-8")
    for token in ("--bg: #0d1117", "--panel: #161b22", "--blue: #58a6ff", "--amber: #d29922",
                  '<header><h1>EDGE<span>CDSS</span></h1></header>'):
        assert token in html, token

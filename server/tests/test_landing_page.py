"""cdss.arcanekg.com is the landing page for every EdgeCDSS project (owner, 2026-12-22, the design in
~/reports/edgecdss-landing.html, kept as it is).

- The research notice word for word, before any system card or the roadmap.
- The three statuses: Research beta, Released, Retired.
- The v6 and Pocket try links, the release notes links, the v5.1 code link, and no other link.
- The roadmap in three columns, Now, Next and Later, and the same lists on the project site and in
  docs/ROADMAP.md.
- Nothing loaded from another site: no fonts, scripts, images, styles or frames.
- No version numbers in the page text.
"""
import html.parser
import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
LANDING = REPO / "server" / "static" / "offline.html"
SITE = REPO / "web" / "index.html"
ROADMAP_MD = REPO / "docs" / "ROADMAP.md"
ORG = "https://github.com/AI-in-Austere-Medicine-Project"

NOTICE = ("Research prototype. Not validated for clinical use. Not for patient care. "
          "Simulated scenarios only. Enter no patient information (PHI).")
STATUSES = [("EdgeCDSS v6", "beta", "Research beta"), ("EdgeCDSS Pocket", "released", "Released"),
            ("EdgeCDSS v5.1", "retired", "Retired")]
LINKS = {   # every link on the page
    "#roadmap", ORG, "https://aiamp.substack.com", "https://v6.arcanekg.com", f"{ORG}/pi-cloud-cdss/releases",
    "/pocket", f"{ORG}/edgecdss-pocket/releases", f"{ORG}/pi-cloud-cdss/tree/v5.1.0",
    "https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/",
}
ROADMAP = {
    "Now": ["Signed cards for bleeding, shock, tension pneumothorax, seizure, anaphylaxis and adult cardiac arrest",
            "Step-by-step intubation and failed airway",
            "Joint Trauma System and Army flight-medic guidelines, linked to the page"],
    "Next": ["Knows what you have already done: working on the bench, coming to the public beta",
             "Traumatic arrest card",
             "Options read from any guideline section"],
    "Later": ["Wilderness medicine library", "Ask by voice in v6", "Field hardware for the base station"],
}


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


def _page() -> str:
    return LANDING.read_text(encoding="utf-8")


def _body() -> str:
    return _page().split("<body>", 1)[1]


def _systems() -> list[str]:
    return re.findall(r'<section class="(?:card|row)">(.*?)</section>', _body(), re.S)


# ── the notice ──────────────────────────────────────────────────────────────

def test_the_notice_is_word_for_word_and_comes_before_the_systems_and_the_roadmap():
    body = _body()
    first_system = body.index('<section class="card">')
    roadmap = body.index('id="roadmap"')
    notice = body.index('<div class="notice">')
    assert notice < first_system < roadmap
    assert NOTICE in _text(body[notice:first_system])
    assert _text(body).count("Research prototype.") == 1


# ── the systems ─────────────────────────────────────────────────────────────

def test_the_three_statuses():
    cards = _systems()
    assert len(cards) == 3
    for card, (name, cls, status) in zip(cards, STATUSES):
        assert f'<h3>{name} <span class="status {cls}">{status}</span></h3>' in card, name


def test_the_v6_and_pocket_try_links():
    v6, pocket, v51 = _systems()
    assert '<a class="btn primary" href="https://v6.arcanekg.com">Try the v6 beta</a>' in v6
    assert "Runs on a research machine and may be offline at times." in _text(v6)
    assert '<a class="btn primary" href="/pocket">Try Pocket</a>' in pocket
    assert f'href="{ORG}/pi-cloud-cdss/releases">Release notes</a>' in v6
    assert f'href="{ORG}/edgecdss-pocket/releases">Release notes</a>' in pocket


def test_the_v51_code_link_and_no_try_button():
    v51 = _systems()[2]
    assert f'<a href="{ORG}/pi-cloud-cdss/tree/v5.1.0">The code</a>' in v51
    assert "btn" not in v51 and "Try" not in _text(v51)


def test_every_link_on_the_page():
    assert set(re.findall(r'href="([^"]*)"', _page())) == LINKS
    assert "/releases/tag/" not in _page()


# ── the roadmap ─────────────────────────────────────────────────────────────

def _columns(html: str) -> dict:
    road = html.split('<div class="road">', 1)[1].split("</main>", 1)[0]
    cols = {}
    for sec in re.findall(r"<section[^>]*>(.*?)</section>", road, re.S):
        name = re.search(r"<h3>(\w+)", sec).group(1)
        cols[name] = [_text(li) for li in re.findall(r"<li>(.*?)</li>", sec, re.S)]
    return cols


def test_the_roadmap_has_three_columns_now_next_later():
    body = _body()
    assert '<h2 class="label" id="roadmap">Roadmap</h2>' in body
    assert _columns(body) == ROADMAP


def test_the_project_site_has_the_same_roadmap():
    assert _columns(SITE.read_text(encoding="utf-8")) == ROADMAP


def test_the_roadmap_doc_has_the_same_lists():
    text = ROADMAP_MD.read_text(encoding="utf-8")
    block = text.split("## Now, next and later", 1)[1].split("\n## ", 1)[0]
    for name, lines in ROADMAP.items():
        part = block.split(f"**{name}**", 1)[1].split("**", 1)[0]
        assert [l[2:].strip() for l in part.strip().splitlines() if l.startswith("- ")] == lines, name


# ── nothing from elsewhere, no version numbers ──────────────────────────────

def test_nothing_is_loaded_from_another_site():
    html = _page()
    for tag in ("<script", "<link", "<img", "<iframe", "<object", "<embed", "<video", "<audio", "<source"):
        assert tag not in html.lower(), tag
    assert "@import" not in html and not re.search(r"\bsrc\s*=", html)
    assert not re.search(r"url\(", html)
    assert "@font-face" not in html


def test_no_version_numbers_in_the_page_text():
    text = _text(_page())
    for own in ("EdgeCDSS v6", "EdgeCDSS v5.1", "Try the v6 beta", "retired while v6 is built", "Ask by voice in v6"):
        text = text.replace(own, "")
    hits = re.findall(r"\bv\d|\d+\.\d+|\bbeta\.\d", text)
    assert not hits, hits


# ── the project site's cards (kept from the first landing page, owner 2026-12-22) ──

SITE_PROJECTS = [
    ("EdgeCDSS v6", "Research beta",
     "A decision support partner for a clinician managing a patient. Life threats go to clinician-signed cards, "
     "guideline passages are shown from their source page, and every dose is handed to Pocket."),
    ("EdgeCDSS Pocket", "Released",
     "A voice dose assistant small enough to wear. It reads back what it heard, then gives the dose from a "
     "clinician-signed list. No language model."),
    ("EdgeCDSS v5.1", "Retired", "The earlier portal, retired while v6 is built."),
]


def test_the_project_site_cards():
    html = SITE.read_text(encoding="utf-8")
    cards = re.findall(r'<section class="card">(.*?)</section>', html, re.S)
    assert len(cards) == 3
    for card, (name, status, words) in zip(cards, SITE_PROJECTS):
        assert re.search(rf'<h3>{re.escape(name)} <span class="status[^"]*">{status}</span></h3>', card), name
        assert words in _text(card), name
    v6, pocket, v51 = cards
    assert 'href="https://v6.arcanekg.com">Try the v6 beta</a>' in v6
    assert 'href="https://cdss.arcanekg.com/pocket">Try Pocket</a>' in pocket
    assert f'href="{ORG}/pi-cloud-cdss/releases">Release notes</a>' in v6
    assert f'href="{ORG}/edgecdss-pocket/releases">Release notes</a>' in pocket
    assert f'href="{ORG}/pi-cloud-cdss/tree/v5.1.0">' in v51 and "btn primary" not in v51
    assert "Runs on a research machine and may be offline at times." in _text(v6)
    assert "/releases/tag/" not in html

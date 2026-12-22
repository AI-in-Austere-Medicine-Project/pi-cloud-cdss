"""The project site, web/ (owner, 2026-11-15: website tidy-up).

Owner: "Replace web/index.html with /home/andrew/site-draft/index.html. Check every link on
it resolves, and correct any stale fact (version, test count). Restyle the pages that stay
on the site (ethics-governance.html and the release-notes pages) to match the new index:
same colours, fonts, width and light/dark behaviour, with a "← AI-AMP" link back to the
index at the top. Move the shared styles into one CSS file. Do not change any wording on
those pages. Old links must keep working."

The wording pin: each restyled page's visible text (the back link aside, which the owner
asked to read "← AI-AMP") hashes to what it was on main before the restyle.
"""
import hashlib
import html.parser
import pathlib
import re
import sys

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
WEB = SERVER.parent / "web"
sys.path.insert(0, str(SERVER))

RESTYLED = {   # visible text sha256 on main (36ec28c), before the restyle; the three release notes
               # re-pinned 2026-12-12 (owner): their portal button and 4.3's "live portal" line
               # now say the v5.1 portal is offline while v6 is in development
    "ethics-governance.html": "829ea0cbdef57bd74ebeb2af47d225486005178f5aed46fcd21a20dcf78253a1",
    "release-notes-4.0.html": "c62d63ff5a45dc2cf2e34388032bfa1bab4ae0994c81e0cffddec50257fd5880",
    "release-notes-4.1.html": "960ffdcbd16e0b1671b506aa8d474f2bf36d11eefca32b731405075c4243a27d",
    "release-notes-4.3.html": "9fe46748b83e2ee354367869e1185a4eec136a42a9fc5a5969051907989ce998",
}
# Every page and file a link may point at today: they keep working.
OLD_PATHS = ("index.html", "ethics-governance.html", "release-notes-4.0.html",
             "release-notes-4.1.html", "release-notes-4.3.html", "v4.3-showcase.html",
             "papers.json")


class _Text(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.skip, self.back = [], 0, 0
        self.hrefs, self.srcs, self.stylesheets, self.styles, self.first_link = [], [], [], 0, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("style", "script", "title"):
            self.skip += 1
        if tag == "style":
            self.styles += 1
        if tag == "link" and a.get("rel") == "stylesheet":
            self.stylesheets.append(a.get("href"))
        if tag == "a":
            if self.first_link is None:
                self.first_link = (a.get("href"), a.get("class") or "")
            if "back" in (a.get("class") or "").split():
                self.back += 1
            if a.get("href"):
                self.hrefs.append(a["href"])
        if tag in ("img", "iframe", "script") and a.get("src"):
            self.srcs.append(a["src"])
        if tag == "img" and a.get("alt"):
            self.out.append(a["alt"])

    def handle_endtag(self, tag):
        if tag in ("style", "script", "title"):
            self.skip -= 1
        if tag == "a" and self.back:
            self.back -= 1

    def handle_data(self, d):
        if not self.skip and not self.back:
            self.out.append(d)
        if self.back:
            self.back_text = getattr(self, "back_text", "") + d

    def text(self):
        return re.sub(r"\s+", " ", " ".join(self.out)).strip()


def _page(name):
    p = _Text()
    p.feed((WEB / name).read_text(encoding="utf-8"))
    return p


def test_old_links_keep_working():
    for name in OLD_PATHS:
        assert (WEB / name).exists(), name


def test_every_page_uses_the_one_shared_stylesheet():
    assert (WEB / "site.css").exists()
    for name in ("index.html", *RESTYLED):
        p = _page(name)
        assert p.stylesheets == ["site.css"], (name, p.stylesheets)
        assert p.styles == 0, f"{name} still carries its own <style>"


@pytest.mark.parametrize("name", sorted(RESTYLED))
def test_the_wording_of_a_restyled_page_is_unchanged(name):
    assert hashlib.sha256(_page(name).text().encode()).hexdigest() == RESTYLED[name]


@pytest.mark.parametrize("name", sorted(RESTYLED))
def test_a_restyled_page_starts_with_the_link_back_to_ai_amp(name):
    p = _page(name)
    assert p.first_link == ("index.html", "back"), p.first_link
    assert p.back_text.strip() == "← AI-AMP"


def test_the_shared_stylesheet_follows_light_and_dark():
    css = (WEB / "site.css").read_text()
    assert "@media (prefers-color-scheme: dark)" in css
    assert "fonts.googleapis" not in css
    for name in RESTYLED:
        assert "fonts.googleapis" not in (WEB / name).read_text(), name


@pytest.mark.parametrize("name", ["index.html", *sorted(RESTYLED)])
def test_every_local_link_resolves(name):
    p = _page(name)
    for ref in p.hrefs + p.srcs + p.stylesheets:
        if re.match(r"^(https?:|mailto:|#)", ref):
            continue
        target = ref.split("#")[0]
        assert (WEB / target).exists(), (name, ref)


def test_the_index_states_the_current_version():
    from version import __version__
    html = (WEB / "index.html").read_text()
    assert f"v{__version__}" in html
    assert "aiamp.substack.com" in html and "cdss.arcanekg.com/pocket" in html


def test_the_index_carries_the_research_prototype_notice():
    # Owner, 2026-11-16: one notice, word for word, on the site, the org profile and the READMEs.
    assert ("Research prototype. Not validated for clinical use. Not for patient care. "
            "Simulated scenarios only. Enter no patient information (PHI).") in _page("index.html").text()


def test_each_project_card_links_its_releases_page():
    """Owner, 2026-12-22 (the landing page): each card's status is a word, not a version, and its release notes link
    goes to the project's releases page. v5.1 is retired; its card links the v5.1.0 code."""
    html = (WEB / "index.html").read_text()
    org = "https://github.com/AI-in-Austere-Medicine-Project"
    assert f'href="{org}/pi-cloud-cdss/releases">Release notes</a>' in html
    assert f'href="{org}/edgecdss-pocket/releases">Release notes</a>' in html
    assert f'href="{org}/pi-cloud-cdss/tree/v5.1.0">' in html
    assert "/releases/tag/" not in html and "rchived" not in html
    # Owner, 2026-11-16: the headset is excluded (Pocket pairs with any Bluetooth headset).
    assert "about $75 in parts, plus any Bluetooth headset · spoken answer in about two seconds" in html


def _cards():
    html = (WEB / "index.html").read_text()
    return [(re.search(r"<h3>(.*?) <span", c).group(1).strip(), re.sub(r"<[^>]+>", " ", c))
            for c in re.findall(r'<section class="card">(.*?)</section>', html, re.S)]


def test_the_cards_are_v6_pocket_then_v51():
    """Owner, 2026-12-22: the three projects in the landing page's order, with its words. Pocket: by voice, no
    language model."""
    cards = _cards()
    assert [c[0] for c in cards] == ["EdgeCDSS v6", "EdgeCDSS Pocket", "EdgeCDSS v5.1"]
    ptext = " ".join(cards[1][1].split())
    for words in ("voice dose assistant", "clinician-signed list", "No language model"):
        assert words in ptext, words
    assert "Retired" in cards[2][1]

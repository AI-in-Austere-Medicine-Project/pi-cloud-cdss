"""The v6 beta link (owner, v6.0-beta.1 public access, 2026-12-19): the AI-AMP page and the "in development" page
link to the public v6 beta at https://v6.arcanekg.com, called a research beta, not for clinical use."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
LINK = 'href="https://v6.arcanekg.com"'


def test_the_project_page_links_the_v6_beta():
    page = (ROOT / "web" / "index.html").read_text()
    assert LINK in page and "Try the v6 beta" in page and "Research beta" in page   # no version (owner, 2026-12-22)


def test_the_in_development_page_links_the_v6_beta():
    page = (ROOT / "server" / "static" / "offline.html").read_text()
    assert LINK in page and "Try the v6 beta" in page and "Research beta" in page
    assert "Not validated for clinical use." in page          # the notice, now at the top (owner, 2026-12-22)

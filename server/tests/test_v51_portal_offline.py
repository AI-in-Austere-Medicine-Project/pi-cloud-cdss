"""The v5.1 portal is offline while v6 is built (owner, 2026-12-12).

Owner: "The portal's main page (/) shows an "in development" page in place of the
v5.1 question page. ... Do not say "coming soon" anywhere. Keep the research
notice. Link to /pocket, the project site and the Substack. The v5.1 answering
routes (query, speak, transcribe and the rest) return a plain "offline while v6 is
in development" reply. No model is called. /pocket, /pocket/teach and their routes
are unchanged, and so are health and status. Offline is the default in code, with
one setting that turns the v5.1 portal back on, so I do not need to edit .env.
Delete no v5.1 code." And: fix every public line that says the portal is live.

The rest of the suite runs with the portal on (conftest.py), because it tests the
v5.1 code, which is kept. These tests turn it off, or leave the setting unset.
"""
import asyncio
import os
import pathlib
import re
import sys
import types

import pytest

pytest.importorskip("fastapi", reason="fastapi is not installed; endpoint tests cannot run")
httpx = pytest.importorskip("httpx", reason="httpx is not installed; endpoint tests cannot run")

os.environ.setdefault("OPENAI_API_KEY", "test-offline")
os.environ["CDSS_ACCESS_TOKEN"] = "test-token-not-the-demo-one"

if "main" not in sys.modules:
    # main.py builds a ChromaDB client at import: stubbed, as test_security_patch.py does.
    _stub = types.ModuleType("embeddings")

    class _StubChroma:
        def get_collection_count(self):
            return 0

        def query(self, *a, **k):
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

    _stub.ChromaDBClient = _StubChroma
    sys.modules.setdefault("embeddings", _stub)

import main  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[2]
TOKEN = {"X-Access-Token": os.environ["CDSS_ACCESS_TOKEN"]}
SETTING = "CDSS_V51_PORTAL"

WORDING = "EdgeCDSS v5.1 Retired The earlier portal, retired while v6 is built."   # the landing page (owner, 2026-12-22)
NOTICE = ("Research prototype. Not validated for clinical use. Not for patient care. "
          "Simulated scenarios only. Enter no patient information (PHI).")
SITE = "https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/"
SUBSTACK = "https://aiamp.substack.com"
OFFLINE_REPLY = "EdgeCDSS v5.1 is offline while v6 is in development."

# The v5.1 answering routes, and the portal's model picker. /issue_tags stays:
# the Pocket page reads it for its flag panel.
OFFLINE_ROUTES = [
    ("POST", "/query", {"json": {"query": "x", "device_id": "d", "timestamp": "t"}}),
    ("POST", "/feedback", {"json": {"query": "q", "response": "r", "feedback_type": "appropriate"}}),
    ("GET", "/feedback/summary", {}),
    ("POST", "/speak", {"json": {"text": "hello"}}),
    ("POST", "/transcribe", {"content": b"RIFF"}),
    ("POST", "/speak/timing", {"json": {}}),
    ("GET", "/models", {}),
]


def call(method, path, **kw):
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url="http://testserver") as c:
            return await c.request(method, path, **kw)
    return asyncio.run(go())


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.delenv(SETTING, raising=False)


@pytest.fixture
def no_model(monkeypatch):
    """Any model or provider call fails the test."""
    def boom(*a, **k):
        raise AssertionError("a model or provider was called while the portal is offline")
    monkeypatch.setattr(main, "query_with_rag", boom)
    for name in ("chat", "available_models", "provider_status"):
        if hasattr(main.providers, name):
            monkeypatch.setattr(main.providers, name, boom)
    for mod, names in ((main.tts, ("synthesize", "speak")), (main.stt, ("transcribe",))):
        for name in names:
            if hasattr(mod, name):
                monkeypatch.setattr(mod, name, boom)


# ── the setting ─────────────────────────────────────────────────────────────

def test_offline_is_the_default_in_code(offline):
    assert main.v51_portal_on() is False


@pytest.mark.parametrize("value,on", [("on", True), ("1", True), ("true", True), ("yes", True),
                                      ("ON", True), ("off", False), ("0", False), ("", False)])
def test_one_setting_turns_the_v51_portal_back_on(monkeypatch, value, on):
    monkeypatch.setenv(SETTING, value)
    assert main.v51_portal_on() is on


def test_the_env_example_leaves_it_offline():
    lines = (REPO / ".env.example").read_text().splitlines()
    assert not [l for l in lines if l.strip().startswith(SETTING)]
    assert any(l.lstrip("# ").startswith(f"{SETTING}=on") for l in lines)


# ── the main page ───────────────────────────────────────────────────────────

def test_the_main_page_says_in_development(offline):
    r = call("GET", "/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))
    assert WORDING in text and "Try Pocket" in text
    assert NOTICE in text
    for href in ('href="/pocket"', f'href="{SITE}"', f'href="{SUBSTACK}"'):
        assert href in r.text, href
    assert "coming soon" not in r.text.lower()
    assert r.text != (main._WEB_CLIENT).read_text()


def test_with_the_setting_on_the_main_page_is_the_v51_page(monkeypatch):
    monkeypatch.setenv(SETTING, "on")
    r = call("GET", "/")
    assert r.status_code == 200 and r.text == main._WEB_CLIENT.read_text()


# ── the answering routes ────────────────────────────────────────────────────

@pytest.mark.parametrize("method,path,kw", OFFLINE_ROUTES, ids=[p for _, p, _ in OFFLINE_ROUTES])
def test_an_answering_route_replies_offline_and_calls_no_model(offline, no_model, method, path, kw):
    for headers in (TOKEN, {}):      # with or without the token, the reply is the same
        r = call(method, path, headers=headers, **kw)
        assert r.status_code == 503, (path, r.status_code, r.text[:200])
        assert r.json() == {"detail": OFFLINE_REPLY}


def test_a_malformed_body_still_gets_the_offline_reply(offline, no_model):
    r = call("POST", "/query", headers=TOKEN, json={"nonsense": True})
    assert r.status_code == 503 and r.json() == {"detail": OFFLINE_REPLY}


def test_with_the_setting_on_query_answers_as_before(monkeypatch):
    monkeypatch.setenv(SETTING, "on")
    monkeypatch.setattr(main, "query_with_rag", lambda *a, **k: {
        "response": "ok", "sources": [], "validator_result": "SAFE", "validator_issues": [],
        "model": "", "source": "", "patient_context": {}, "vitals_cautions": []})
    r = call("POST", "/query", headers=TOKEN, json={"query": "x", "device_id": "d", "timestamp": "t"})
    assert r.status_code == 200 and r.json()["response"] == "ok"
    assert call("POST", "/query", json={"query": "x", "device_id": "d", "timestamp": "t"}).status_code == 401


def test_exactly_the_v51_routes_are_gated():
    gated = set()
    for route in main.app.routes:
        deps = [d.dependency for d in getattr(route, "dependencies", [])]
        if main.v51_offline_gate in deps:
            gated |= {(m, route.path) for m in route.methods}
            assert deps[0] is main.v51_offline_gate, f"{route.path}: the offline gate runs first"
    assert gated == {(m, p) for m, p, _ in OFFLINE_ROUTES}


# ── unchanged: Pocket, health, status, the issue tags Pocket reads ──────────

@pytest.mark.parametrize("path", ["/pocket", "/pocket/teach", "/health", "/status", "/issue_tags",
                                  "/pocket/status"])
def test_pocket_health_and_status_are_unchanged(monkeypatch, path):
    # The same reply with the portal off as with it on. (/pocket/teach is 404
    # unless teaching is enabled, either way.)
    headers = TOKEN if path == "/pocket/status" else {}
    monkeypatch.setenv(SETTING, "on")
    on = call("GET", path, headers=headers)
    monkeypatch.delenv(SETTING)
    off = call("GET", path, headers=headers)
    assert (off.status_code, off.headers.get("content-type")) == (on.status_code, on.headers.get("content-type"))
    assert OFFLINE_REPLY not in off.text
    if path in ("/pocket", "/pocket/teach", "/issue_tags"):
        assert off.content == on.content
    if path in ("/pocket", "/health", "/status", "/issue_tags"):
        assert off.status_code == 200, (path, off.text[:200])


def test_no_pocket_route_is_gated():
    for route in main.app.routes:
        if getattr(route, "path", "").startswith("/pocket"):
            assert main.v51_offline_gate not in [d.dependency for d in getattr(route, "dependencies", [])]


# ── the public lines ────────────────────────────────────────────────────────

def _site_card(title):
    html = (REPO / "web/index.html").read_text()
    cards = re.findall(r'<section class="card">.*?</section>', html, re.S)
    return next(c for c in cards if re.search(rf"<h3>{re.escape(title)} <span", c))


def test_the_site_card_says_retired():
    card = _site_card("EdgeCDSS v5.1")
    assert "The earlier portal, retired while v6 is built." in card
    assert "Open the portal" not in card and 'href="https://cdss.arcanekg.com"' not in card


EVERY_SYSTEM = "Every system, with a link to try each, is at https://cdss.arcanekg.com."


def test_the_readme_try_it_points_to_the_landing_page():
    """Owner, 2026-12-22: the three "v6 is in development ... Pocket v2.0" sentences each became the landing page
    line. No version numbers."""
    readme = (REPO / "README.md").read_text()
    lines = readme.splitlines()
    try_it = next(l for l in lines if l.startswith("**Try it:**"))
    use_it = next(l for l in lines if l.startswith("**Just want to"))
    links = readme.split("## Project links", 1)[1].split("\n## ", 1)[0]
    links = next(l for l in links.splitlines() if "https://cdss.arcanekg.com" in l and "/pocket" not in l)
    for part in (try_it, use_it, links):
        assert EVERY_SYSTEM in part and "in development" not in part and "v2.0" not in part, part
    assert "[First-Time Guide](START-HERE/FIRST_TIME_GUIDE.md)" in use_it
    assert "**Portal:**" not in readme and "**Live portal:**" not in readme


def test_the_first_time_guide_says_in_development():
    guide = (REPO / "START-HERE/FIRST_TIME_GUIDE.md").read_text()
    path1 = guide.split("## Path 1", 1)[1].split("## Path 2", 1)[0]
    assert "in development" in path1 and "https://cdss.arcanekg.com/pocket" in path1
    path2 = guide.split("## Path 2", 1)[1]
    assert f"{SETTING}=on" in path2


def test_the_readme_says_how_to_run_the_v51_portal_locally():
    assert f"{SETTING}=on" in (REPO / "README.md").read_text()


@pytest.mark.parametrize("name", ["release-notes-4.0.html", "release-notes-4.1.html", "release-notes-4.3.html"])
def test_no_release_page_says_the_portal_is_live(name):
    html = (REPO / "web" / name).read_text()
    assert "Launch Web Portal" not in html and "The live portal is" not in html


@pytest.mark.parametrize("rel", ["README.md", "START-HERE/FIRST_TIME_GUIDE.md", "web/index.html",
                                 "server/static/offline.html"])
def test_nothing_says_coming_soon(rel):
    p = REPO / rel
    assert p.exists(), rel
    assert "coming soon" not in p.read_text().lower()

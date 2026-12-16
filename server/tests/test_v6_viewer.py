"""V6_PLAN.md 17.5 and build step 9 (owner, 2026-12-16): every finding links to its guideline's PDF, opened at
that page, and a browser lists every guideline in a pack and opens any of them in full.

The links and the PDFs are the pack's own: only a guideline the latest build lists, in a pack that is served,
from the pack's pdf folder, and only the file the build read (same sha256)."""
from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

import v6_lane as lane
import v6_packs as vp
import v6_router as vr
import v6_beta as beta

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="no pinned Pocket checkout")
HOME_PHONE = ("192.168.68.61", 50123)
PDF = b"%PDF-1.4\n% a stand-in guideline\n"


def _pack(home, pack, rows, build="20261216-0600"):
    d = home / pack / "builds" / build
    (d / "index").mkdir(parents=True)
    (d / "pack.json").write_text(json.dumps({**vp.LABELS[pack], "version": build}))
    (home / pack / "pdf").mkdir(parents=True, exist_ok=True)
    out = []
    for title, file, date, pages in rows:
        (home / pack / "pdf" / file).write_bytes(PDF + file.encode())
        out.append({"title": title, "cpg_id": "", "listed_date": date, "file": file, "pages": pages,
                    "sha256": hashlib.sha256(PDF + file.encode()).hexdigest()})
    (d / "guidelines.json").write_text(json.dumps(out))


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(tmp_path))
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog")
    _pack(tmp_path, "jts", [("Burn Care", "Burn_Care_ID12.pdf", "13 May 2020", 40),
                            ("Airway Management in Trauma", "Airway Management ID39.pdf", "28 Jan 2026", 30)])
    _pack(tmp_path, "smog", [("SMOG", "SMOG_2025.pdf", "26 Nov 2025", 239)])
    _pack(tmp_path, "wms", [("WMS Heat Illness", "heat.pdf", "2024", 16)])
    return tmp_path


# ── the pack's guidelines and their files ──

def test_the_browser_lists_every_guideline_of_each_served_pack_with_its_label_and_date(home):
    g = vp.guidelines("jts")
    assert [x["title"] for x in g] == ["Airway Management in Trauma", "Burn Care"]
    assert g[1]["label"] == "Protocol" and g[1]["date"] == "13 May 2020" and g[1]["pages"] == 40
    assert [x["pack"] for x in vp.browser(public=False)] == ["jts", "smog"]          # WMS is not served here


def test_a_page_link_opens_the_pdf_at_its_page(home):
    assert vp.page_link("jts", "Airway Management ID39.pdf", 7) == "/packs/jts/Airway%20Management%20ID39.pdf#page=7"


@pytest.mark.parametrize("pack,file", [
    ("jts", "Not_Listed.pdf"),                  # not a guideline of the build
    ("jts", "../smog/pdf/SMOG_2025.pdf"),       # out of the pack's folder
    ("wms", "heat.pdf"),                        # a pack not served
    ("v51", "Burn_Care_ID12.pdf"),              # not a pack
])
def test_only_a_listed_guideline_of_a_served_pack_is_given(home, pack, file):
    assert vp.guideline_pdf(pack, file) is None


def test_a_pdf_that_is_not_the_file_the_build_read_is_not_given(home):
    (home / "jts" / "pdf" / "Burn_Care_ID12.pdf").write_bytes(PDF + b"a newer download")
    assert vp.guideline_pdf("jts", "Burn_Care_ID12.pdf") is None
    assert vp.guideline_pdf("jts", "Airway Management ID39.pdf") is not None


def test_wms_is_never_given_on_the_public_portal(home, monkeypatch):
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog,wms")
    assert vp.guideline_pdf("wms", "heat.pdf", public=False) is not None
    assert vp.guideline_pdf("wms", "heat.pdf", public=True) is None


# ── every finding links to its page ──

@needs_pocket
def test_a_finding_from_a_pack_links_to_its_page():
    c = lane.Chunk("Burn Care", 9, "Cover the burn with a clean dry dressing. Keep the casualty warm and reassess.",
                   0.5, pack="jts", file="Burn_Care_ID12.pdf")
    ln = lane.Lane(search=lambda q: [c], model=lambda m: "", api=API)
    f = ln.screen_for("how do I dress a burn").findings[0]
    assert f.link == "/packs/jts/Burn_Care_ID12.pdf#page=9"


@needs_pocket
def test_a_finding_from_the_v51_library_has_no_link():
    c = lane.Chunk("Burn Care", 9, "Cover the burn with a clean dry dressing. Keep the casualty warm and reassess.", 0.5)
    ln = lane.Lane(search=lambda q: [c], model=lambda m: "", api=API)
    assert ln.screen_for("how do I dress a burn").findings[0].link is None


def test_the_search_reads_the_pack_and_file_from_the_index():
    assert lane.Chunk("t", 1, "x").pack is None
    assert lane.source_of({"pack": "jts", "file": "Burn_Care_ID12.pdf"}) == ("jts", "Burn_Care_ID12.pdf")
    assert lane.source_of({"source": "v5.1"}) == (None, None)


# ── the beta serves them ──

@pytest.fixture
def client(home):
    app = beta.create_app(conversation_factory=lambda: None, notes_path=home / "findings.jsonl",
                          synth_factory=lambda: (lambda text: b"RIFF"))
    return TestClient(app, client=HOME_PHONE)


def test_the_beta_opens_a_guideline_in_full(client):
    r = client.get("/packs/jts/Airway%20Management%20ID39.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and "inline" in r.headers.get("content-disposition", "")


def test_the_beta_refuses_anything_else(client):
    for path in ("/packs/jts/Not_Listed.pdf", "/packs/jts/..%2Fsmog%2Fpdf%2FSMOG_2025.pdf", "/packs/wms/heat.pdf"):
        assert client.get(path).status_code == 404, path


def test_the_beta_browser_lists_every_guideline_and_opens_each(client):
    page = client.get("/guidelines").text
    for title, href in (("Burn Care", "/packs/jts/Burn_Care_ID12.pdf"), ("SMOG", "/packs/smog/SMOG_2025.pdf"),
                        ("Airway Management in Trauma", "/packs/jts/Airway%20Management%20ID39.pdf")):
        assert title in page and f'href="{href}"' in page
    assert "heat.pdf" not in page
    assert client.get("/guidelines.json").json()[0]["guidelines"][0]["title"] == "Airway Management in Trauma"


def test_the_beta_page_links_each_finding_and_the_browser():
    assert 'href="/guidelines"' in beta.PAGE
    assert "f.link" in beta.PAGE

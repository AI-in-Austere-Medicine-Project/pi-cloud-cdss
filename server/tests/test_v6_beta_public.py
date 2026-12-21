"""The public setting (owner, v6.0-beta.1 public access, 2026-12-19).

A second beta instance for the public, on the Mac's Tailscale address only. With the public setting on: the page
shows "Research beta. Not for clinical use."; it listens on a Tailscale address (100.64.0.0/10) only and answers
only the tailnet or the Mac itself; Reference packs (WMS) are refused; the model's summary must be off, and the
model is never called. With it off, the home beta is unchanged.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import v6_beta as beta

BANNER = "Research beta. Not for clinical use."
TAILNET = ("100.101.7.9", 40000)
HOME_PHONE = ("192.168.68.61", 50123)


def conversation():
    return None


def app(tmp_path, public):
    return beta.create_app(conversation_factory=conversation, notes_path=tmp_path / "findings.jsonl", public=public)


def test_the_banner_is_shown_only_when_the_public_setting_is_on(tmp_path):
    assert BANNER in TestClient(app(tmp_path, True), client=TAILNET).get("/").text
    assert BANNER not in TestClient(app(tmp_path, False), client=HOME_PHONE).get("/").text


def test_the_public_page_does_not_call_itself_private(tmp_path):
    assert "Private beta on the home network" not in TestClient(app(tmp_path, True), client=TAILNET).get("/").text


@pytest.mark.parametrize("host", ["100.109.124.33", "100.64.0.1"])
def test_public_listens_on_a_tailscale_address_only(host):
    assert beta.check_host(host, public=True) == host
    with pytest.raises(SystemExit):
        beta.check_host(host)                       # the home beta still refuses it


@pytest.mark.parametrize("host", ["192.168.68.54", "127.0.0.1", "0.0.0.0", "8.8.8.8", "::", ""])
def test_public_refuses_every_other_address(host):
    with pytest.raises(SystemExit):
        beta.check_host(host, public=True)


@pytest.mark.parametrize("who, code", [(TAILNET, 200), (("127.0.0.1", 4000), 200), (HOME_PHONE, 403),
                                       (("8.8.8.8", 4000), 403), (("testclient", 4000), 403)])
def test_public_answers_the_tailnet_and_the_mac_only(tmp_path, who, code):
    assert TestClient(app(tmp_path, True), client=who).get("/").status_code == code


def test_the_home_beta_still_refuses_the_tailnet(tmp_path):
    assert TestClient(app(tmp_path, False), client=TAILNET).get("/").status_code == 403


def test_public_refuses_a_reference_pack_and_a_summary_that_is_on(monkeypatch):
    monkeypatch.setenv("EDGECDSS_SUMMARY", "off")
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog")
    beta.public_check()
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog,wms")
    with pytest.raises(SystemExit):
        beta.public_check()
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog")
    for on in ("choose", "write"):
        monkeypatch.setenv("EDGECDSS_SUMMARY", on)
        with pytest.raises(SystemExit):
            beta.public_check()


def test_public_never_calls_the_model():
    with pytest.raises(AssertionError):
        beta.NoModel()([{"role": "user", "content": "x"}])


def test_public_serves_no_reference_guideline_page(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog")
    c = TestClient(app(tmp_path, True), client=TAILNET)
    assert c.get("/packs/wms/anything.pdf").status_code == 404


# ── three additions before the merge (owner, #370, 2026-12-19) ───────────────

LOGGED = "Questions are logged for research. Do not enter names or other patient identifiers."


def test_the_banner_says_questions_are_logged_on_its_second_line(tmp_path):
    page = TestClient(app(tmp_path, True), client=TAILNET).get("/").text
    assert BANNER + "<br>" + LOGGED in page
    assert LOGGED not in TestClient(app(tmp_path, False), client=HOME_PHONE).get("/").text


def test_public_has_no_findings_list_link_or_page(tmp_path):
    c = TestClient(app(tmp_path, True), client=TAILNET)
    assert 'href="/findings"' not in c.get("/").text
    assert c.get("/findings").status_code == 404
    assert c.get("/findings.json").status_code == 404
    home = TestClient(app(tmp_path, False), client=HOME_PHONE)
    assert 'href="/findings"' in home.get("/").text and home.get("/findings").status_code == 200


class _Conv:
    def turn(self, text):
        return {"spoken": "ok", "lane": "test", "label": "Test"}


def test_public_still_saves_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(beta, "answer_json", lambda a, q, i: {"id": i, "question": q, "label": "Test", "lane": "test",
                                                              "spoken": "ok", "written": "ok", "screen": None,
                                                              "record": {}, "summary_problems": []})
    monkeypatch.setattr(beta, "procedure_view", lambda conv: None)
    notes = tmp_path / "findings.jsonl"
    c = TestClient(beta.create_app(conversation_factory=_Conv, notes_path=notes, public=True), client=TAILNET)
    a = c.post("/ask", json={"text": "burn pain"}).json()
    assert c.post("/note", json={"answer_id": a["id"], "note": "too long"}).json()["ok"]
    assert "too long" in notes.read_text()


def test_public_keeps_50_conversations_the_home_beta_8(tmp_path, monkeypatch):
    made = []
    def factory():
        made.append(_Conv())
        return made[-1]
    monkeypatch.setattr(beta, "answer_json", lambda a, q, i: {"id": i})
    monkeypatch.setattr(beta, "procedure_view", lambda conv: None)
    for public, kept in ((True, 50), (False, 8)):
        made.clear()
        who = TAILNET if public else HOME_PHONE
        c = TestClient(beta.create_app(conversation_factory=factory, notes_path=tmp_path / "n.jsonl", public=public),
                       client=who)
        for i in range(kept + 1):
            c.post("/ask", json={"text": "x"}, headers={"X-Beta-Session": f"s{i}"})
        n = len(made)
        c.post("/ask", json={"text": "x"}, headers={"X-Beta-Session": "s1"})     # still kept: no new conversation
        assert len(made) == n
        c.post("/ask", json={"text": "x"}, headers={"X-Beta-Session": "s0"})     # the oldest was dropped
        assert len(made) == n + 1


def test_the_public_setting_never_reads_the_form():
    """The form calls the model (v6.0-beta.2); the public setting never does."""
    import pathlib
    src = pathlib.Path(beta.__file__).read_text()
    assert 'form=v6_form.beta_form() == "on" and not public' in src

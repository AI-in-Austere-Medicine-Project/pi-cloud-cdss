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

"""v6 beta step 4: the beta portal on the Mac (owner, 2026-12-13; V6_PLAN.md section 16).

Reachable from the owner's phone and laptop on the home network, not public: it listens on the Mac's own
or home-network address only, and answers only requests from those addresses. A note box on every answer
saves the owner's note, with the answer it is about, to the findings list.

The model and the search are stand-ins here; the check and Pocket are the pinned ones (skipped without).
"""
from __future__ import annotations

import json
import pathlib
import re

import pytest
from fastapi.testclient import TestClient

import v6_bench_check as bc
import v6_lane as lane
import v6_record as rec
import v6_router as vr
import v6_beta as beta

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="no pinned Pocket checkout")
needs_bench = pytest.mark.skipif(not bc.available(), reason="the number check does not import")

HOME_PHONE = ("192.168.68.61", 50123)

BURN = [lane.Chunk("Burn Management PFC", 9, "Ketamine is used for pain in burn patients. Give ketamine 0.5 mg/kg "
                                             "IV for dressing changes. Cover the burn with a clean dry dressing.", 0.5)]
REPLY = ("I searched for pain control in burns; the findings are from the Burn Management PFC guideline. "
         "The guideline recommends ketamine for pain.")


class FakeModel:
    def __init__(self):
        self.sent = []

    def __call__(self, messages):
        self.sent.append(messages)
        return REPLY


def conversation():
    return vr.pinned_conversation(lane.Lane(search=lambda q: list(BURN), model=FakeModel(), api=API, summary_by="write"))


@pytest.fixture
def notes(tmp_path):
    return tmp_path / "findings.jsonl"


@pytest.fixture
def client(notes):
    app = beta.create_app(conversation_factory=conversation, notes_path=notes,
                          synth_factory=lambda: (lambda text: b"RIFF"))
    return TestClient(app, client=HOME_PHONE)


def ask(client, text, sid="phone"):
    r = client.post("/ask", json={"text": text}, headers={"X-Beta-Session": sid})
    assert r.status_code == 200, r.text
    return r.json()


# ── home network only ────────────────────────────────────────────────────────

@pytest.mark.parametrize("host", ["127.0.0.1", "192.168.68.54", "10.0.0.5", "172.16.4.2"])
def test_it_listens_on_the_mac_or_the_home_network(host):
    assert beta.check_host(host) == host


@pytest.mark.parametrize("host", ["0.0.0.0", "8.8.8.8", "::", "::1", "169.254.1.1", "example.com", ""])
def test_it_refuses_every_address_and_public_ones(host):
    with pytest.raises(SystemExit):
        beta.check_host(host)


@pytest.mark.parametrize("who", [("8.8.8.8", 4000), ("100.64.0.1", 4000), ("testclient", 4000)])
def test_a_request_from_outside_the_home_network_is_refused(notes, who):
    app = beta.create_app(conversation_factory=conversation, notes_path=notes)
    c = TestClient(app, client=who)
    assert c.get("/").status_code == 403
    assert c.post("/ask", json={"text": "burn pain"}).status_code == 403


def test_the_page_loads_nothing_from_outside_and_writes_no_html_from_answers(client):
    page = client.get("/").text
    assert not re.search(r"(src|href)=\"https?://", page)
    assert "innerHTML" not in page and "textContent" in page
    assert "Not for patient care" in page


# ── an answer ────────────────────────────────────────────────────────────────

@needs_bench
@needs_pocket
def test_a_model_answer_shows_label_summary_screen_drugs_and_record(client):
    a = ask(client, "80 kilo patient, badly burned, what do we have for pain?")
    assert a["label"] == "Protocol" and a["lane"] == "model"
    assert a["spoken"].startswith("I searched for pain control in burns")
    f = a["screen"]["findings"][0]
    assert (f["guideline"], f["page"]) == ("Burn Management PFC", 9)
    assert "0.5" not in json.dumps(a)                         # the dose line is removed, the marker is left
    assert "Ketamine: ask for the dose." in f["text"]
    assert any(d["name"].lower() == "ketamine" and d["in_pocket"] for d in a["screen"]["drugs"])
    assert "80 kg" in a["record"]["line"]
    assert a["id"] and "model_text" not in a


@needs_bench
@needs_pocket
def test_a_life_threat_shows_the_signed_card_lines_with_sources(client):
    a = ask(client, "tension pneumo on the left")
    assert a["label"] == "Signed" and a["lines"] and all(ln["sources"] for ln in a["lines"] if ln.get("text"))
    assert not a["model_called"]


@needs_bench
@needs_pocket
def test_a_tap_on_a_drug_goes_to_pocket(client):
    ask(client, "badly burned, what do we have for pain?")
    r = client.post("/tap", json={"drug": "ketamine", "use": "pain"}, headers={"X-Beta-Session": "phone"})
    a = r.json()
    assert a["lane"] == "pocket" and a["label"] == "Signed" and a["pocket"]["kind"] in ("ask", "readback")
    assert a["question"] == "(tap) ketamine for pain"


@needs_bench
@needs_pocket
def test_new_patient_clears_the_record(client):
    ask(client, "4 year old, 16 kilos, burned")
    r = client.post("/new", headers={"X-Beta-Session": "phone"}).json()
    assert r["spoken"] == rec.CLEARED and r["record"]["line"] == ""


@needs_bench
@needs_pocket
def test_the_phone_and_the_laptop_are_separate_conversations(client):
    ask(client, "4 year old, 16 kilos, burned", sid="phone")
    a = ask(client, "what do we have for burn pain?", sid="laptop")
    assert "16" not in a["record"]["line"]


# ── the note box: notes go to the findings list ──────────────────────────────

@needs_bench
@needs_pocket
def test_a_note_saves_to_the_findings_list_with_the_answer(client, notes):
    a = ask(client, "badly burned, what do we have for pain?")
    r = client.post("/note", json={"answer_id": a["id"], "note": "Should name fentanyl too."},
                    headers={"X-Beta-Session": "phone"})
    assert r.status_code == 200 and r.json()["count"] == 1
    row = json.loads(notes.read_text().splitlines()[0])
    assert row["note"] == "Should name fentanyl too."
    assert row["question"] == "badly burned, what do we have for pain?"
    assert row["spoken"] == a["spoken"] and row["label"] == "Protocol"
    assert "Burn Management PFC p.9" in row["screen"]
    assert row["time"] and row["record"] == a["record"]["line"]
    listed = client.get("/findings.json").json()
    assert listed[0]["note"] == "Should name fentanyl too."


@needs_bench
@needs_pocket
def test_a_note_needs_a_real_answer_and_some_words(client, notes):
    a = ask(client, "badly burned, what do we have for pain?")
    h = {"X-Beta-Session": "phone"}
    assert client.post("/note", json={"answer_id": "nope", "note": "x"}, headers=h).status_code == 404
    assert client.post("/note", json={"answer_id": a["id"], "note": "   "}, headers=h).status_code == 422
    assert client.post("/note", json={"answer_id": a["id"], "note": "x" * 5001}, headers=h).status_code == 422
    assert not notes.exists()


def test_the_findings_page_shows_notes_as_text(client):
    page = client.get("/findings").text
    assert "innerHTML" not in page and "/findings.json" in page


def test_the_beta_keeps_its_files_out_of_the_scratchpad_and_the_repo():
    home = beta.beta_home()
    assert home == pathlib.Path.home() / "edgecdss-v6-beta" or "V6_BETA_HOME" in __import__("os").environ
    assert beta.notes_file().parent == home


def test_a_drug_not_in_pocket_is_shown_as_its_line():
    """Owner, 2026-12-14: "<Drug>: not in Pocket, name and use only." on the screen."""
    s = lane.Screen(drugs=[lane.DrugRow("Insulin", "named in Hyperkalemia", False, lane.NOT_IN_POCKET)])
    d = beta.screen_json(s)["drugs"][0]
    assert d["line"] == "Insulin: not in Pocket, name and use only." and not d["in_pocket"]
    assert "dr.line" in beta.PAGE


def test_every_question_asked_is_kept_for_measuring(client, notes):
    """Owner, 2026-12-14: the search is measured on every question of the beta sessions."""
    ask(client, "what can I do for hyperkalemia")
    rows = [json.loads(l) for l in (notes.parent / "questions.jsonl").read_text().splitlines()]
    assert rows[-1]["question"] == "what can I do for hyperkalemia" and rows[-1]["lane"] and rows[-1]["time"]


def test_blood_products_are_shown_on_their_own_line():
    """Owner, ruling 3 (2026-12-18): off the drug list, on their own line, no amounts."""
    s = lane.Screen(blood=["whole blood", "plasma"])
    assert beta.screen_json(s)["blood_line"] == "Blood products named: whole blood, plasma."
    assert "a.screen.blood_line" in beta.PAGE
    assert beta.screen_json(lane.Screen())["blood_line"] is None

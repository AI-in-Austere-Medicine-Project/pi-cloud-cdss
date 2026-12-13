"""The private v6 preview (owner, 2026-12-13): the Mac only, never the Jetson, never public.

"Set up a private v6 preview on the Mac only, not on the Jetson and not public, where I can type a
life-threat question and see the signed card." server/tools/v6_preview.py serves one page on
127.0.0.1. It runs rule 0 and the vent cards (v6_rule0.first) and Pocket's pinned steps; it never
calls a model, never reads .env, and refuses any other address.

    cd server && ./run_unit_tests.sh
"""
import pathlib
import sys

import pytest
from fastapi.testclient import TestClient

SERVER = pathlib.Path(__file__).resolve().parents[1]
for p in (SERVER, SERVER / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import v6_preview as pv  # noqa: E402
import pocket_web as pw  # noqa: E402


class FakePocket:
    def __init__(self):
        self.said = []

    def __call__(self, text):
        self.said.append(text)
        return {"kind": "step", "text": f"Pocket: {text}", "spoken": f"Pocket says {text}",
                "asks": None, "choices": []}


@pytest.fixture
def client():
    pockets = []

    def factory():
        pockets.append(FakePocket())
        return pockets[-1]
    c = TestClient(pv.create_app(pocket_factory=factory))
    c.pockets = pockets
    return c


def test_the_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "EdgeCDSS v6 preview" in r.text
    assert "Not for patient care" in r.text


def test_a_life_threat_shows_the_signed_card(client):
    a = client.post("/ask", json={"text": "tension pneumothorax"}).json()
    assert a["label"] == "Signed" and a["lane"] == "card" and a["model_called"] is False
    assert a["card_ids"] == ["tension_pneumothorax_needle_decompression"]
    assert a["lines"] and all("text" in ln and "sources" in ln for ln in a["lines"])
    assert a["written"] and a["spoken"]


def test_a_vent_question_shows_the_vent_card(client):
    a = client.post("/ask", json={"text": "vent settings for a TBI patient"}).json()
    assert a["label"] == "Signed" and a["lane"] == "vent" and a["card_ids"] == ["tbi"]


def test_anything_else_says_it_would_go_on_and_calls_no_model(client):
    a = client.post("/ask", json={"text": "what do we have for pain?"}).json()
    assert a["lane"] == "model" and a["model_called"] is False and a["label"] is None
    assert a["spoken"] == pv.NOT_IN_PREVIEW


def test_a_failed_airway_goes_to_pocket_and_its_steps_walk_on(client):
    a = client.post("/ask", json={"text": "Help me do a cric"}).json()
    assert a["lane"] == "pocket" and client.pockets[-1].said == ["failed airway"]
    b = client.post("/ask", json={"text": "next"}).json()
    assert b["lane"] == "pocket" and client.pockets[-1].said == ["failed airway", "next"]
    assert b["preview_note"] == pv.POCKET_OPEN_NOTE


def test_a_life_threat_still_wins_while_pocket_is_open(client):
    client.post("/ask", json={"text": "Help me do a cric"})
    a = client.post("/ask", json={"text": "now he's seizing"}).json()
    assert a["lane"] == "card" and a["threats"] == ["active_seizure"]


def test_new_patient_starts_a_new_pocket_session(client):
    client.post("/ask", json={"text": "Help me do a cric"})
    client.post("/new")
    a = client.post("/ask", json={"text": "next"}).json()
    assert a["lane"] == "model"            # Pocket has nothing open after a new patient


def test_an_empty_or_long_turn_is_refused(client):
    assert client.post("/ask", json={"text": "  "}).status_code == 422
    assert client.post("/ask", json={"text": "x" * 2001}).status_code == 422


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.20", "::", "example.com"])
def test_it_refuses_any_address_but_the_mac_itself(host):
    with pytest.raises(SystemExit):
        pv.check_host(host)


def test_it_binds_the_mac_itself_by_default():
    assert pv.check_host("127.0.0.1") == "127.0.0.1"
    assert pv.DEFAULT_HOST == "127.0.0.1"


def test_it_reads_no_env_file_and_imports_no_model_client():
    src = (SERVER / "tools" / "v6_preview.py").read_text(encoding="utf-8")
    assert ".env" not in src and "openai" not in src.lower() and "dotenv" not in src
    assert "import main" not in src


def test_the_page_escapes_what_it_shows(client):
    r = client.get("/")
    assert "textContent" in r.text and "innerHTML" not in r.text


@pytest.mark.skipif(not (pw.checkout_dir() / ".git").exists(), reason="Pocket is not installed")
def test_with_the_pinned_pocket_the_failed_airway_shows_step_1():
    c = TestClient(pv.create_app())
    a = c.post("/ask", json={"text": "Help me do a cric"}).json()
    assert a["lane"] == "pocket" and a["label"] == "Signed"
    assert a["spoken"].startswith("Failed airway. Step one of three.")


# ── "Hear it": Pocket's Piper voice, made on this Mac (owner, 2026-12-13) ─────
# "Install Piper on the Mac with the same voice model and settings Pocket is pinned to, and have "Hear it"
# play Piper audio generated locally. Keep it local-only as now."

class FakeSynth:
    def __init__(self):
        self.said = []

    def __call__(self, text):
        self.said.append(text)
        return b"RIFF....WAVEfake"


@pytest.fixture
def voiced():
    synth = FakeSynth()
    c = TestClient(pv.create_app(pocket_factory=lambda: FakePocket(), synth_factory=lambda: synth))
    c.synth = synth
    return c


def test_hear_it_plays_piper_audio_of_exactly_what_was_served(voiced):
    a = voiced.post("/ask", json={"text": "tension pneumothorax"}).json()
    r = voiced.get("/say")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert r.content == b"RIFF....WAVEfake" and voiced.synth.said == [a["spoken"]]


def test_hear_it_before_any_answer_has_nothing_to_say(voiced):
    assert voiced.get("/say").status_code == 404


def test_without_the_pinned_voice_hear_it_says_why_and_plays_nothing():
    def missing():
        raise pv.pw.Unavailable("no Piper voice at /x (install_pocket.py --models)")
    c = TestClient(pv.create_app(pocket_factory=lambda: FakePocket(), synth_factory=missing))
    c.post("/ask", json={"text": "tension pneumothorax"})
    r = c.get("/say")
    assert r.status_code == 503 and "no Piper voice" in r.json()["detail"]


def test_the_page_plays_piper_and_never_the_browser_voice(client):
    page = client.get("/").text
    assert "speechSynthesis" not in page
    assert "/say" in page and "Piper" in page


def test_the_default_voice_is_pockets_pinned_one():
    assert pv.VOICE == pv.pw.PIN["piper_voice"]["name"] == "en_US-lessac-low"


@pytest.mark.skipif(not pw.piper_voice_path().exists() or not (pw.checkout_dir() / ".git").exists(),
                    reason="the pinned Piper voice or Pocket is not installed")
def test_with_the_pinned_voice_hear_it_is_a_wav_made_here():
    c = TestClient(pv.create_app())
    c.post("/ask", json={"text": "tension pneumothorax"})
    r = c.get("/say")
    assert r.status_code == 200 and r.content[:4] == b"RIFF" and r.content[8:12] == b"WAVE"

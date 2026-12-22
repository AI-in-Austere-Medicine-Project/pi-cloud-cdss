"""W1: Pocket on the web, for outside testers (owner, 2026-11-15).

Owner: "A /pocket page on the portal with the same banner (research, simulated
scenarios only, no PHI). Hold-to-talk and a typed box. It runs the real Pocket
code, installed from the edgecdss-pocket repo at a pinned commit: browser audio ->
Vosk with Pocket's grammar on the Jetson -> Pocket engine -> Pocket's spoken
templates -> Piper audio back to the browser, with the text shown on screen too.
Read-back and "confirm" work as on the device. The page shows the Pocket version
and bank version. Drug set: the public page serves the signed PFC set only. EMS and
EMS-TEST are never reachable from the web; pin that with a test." Superseded for the set
(owner, 2026-11-23): "Pocket carries one drug list, the EMS set only. ... Web page and teach
page: EMS list only." The page serves the signed EMS set; PFC and EMS-TEST are refused.
" Feedback: the same
"clinically appropriate / flag issue" buttons as the main portal, logged with
product: pocket, the phrase heard, the parse and the answer. Pocket sessions are
kept separate and never enter the EdgeCDSS replay sets. One talker at a time; a
second gets "busy, try again". ... A short "How to test" panel: five example
phrases and what to expect."

The engine tests run the real Pocket code from the pinned checkout
(tools/install_pocket.py); Vosk and Piper are faked except in the two tests marked
for the real models, which run when the models are installed.
"""
import base64
import dataclasses
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import types
import wave

import pytest

pytest.importorskip("fastapi", reason="fastapi is not installed")
pytest.importorskip("httpx", reason="httpx is not installed")
from fastapi import Depends, FastAPI, Header, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

SERVER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))
os.environ.setdefault("OPENAI_API_KEY", "test-offline")

import pocket_web as pw  # noqa: E402

TOKEN = {"X-Access-Token": "pocket-test-token"}
CHECKOUT = pw.checkout_dir()
needs_checkout = pytest.mark.skipif(
    not (CHECKOUT / ".git").exists(),
    reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")
import importlib.util  # noqa: E402
needs_models = pytest.mark.skipif(
    not (pw.vosk_model_dir().exists() and pw.piper_voice_path().exists()
         and importlib.util.find_spec("vosk") and importlib.util.find_spec("piper")),
    reason="the Vosk model and Piper voice, or the vosk and piper-tts packages, are not "
           "installed (install_pocket.py --models; requirements-pocket.txt)")



def _gate(x_access_token: str = Header(default="")):
    if x_access_token != TOKEN["X-Access-Token"]:
        raise HTTPException(status_code=401, detail="Invalid access token")


class FakeHearing:
    """Hears whatever the test says it heard."""
    def __init__(self):
        self.next = ""

    def hear(self, pcm: bytes) -> tuple:
        return self.next, self.next, "spelled"


def fake_synth(text: str) -> bytes:
    return b"RIFF-fake-" + text.encode()[:20]


@pytest.fixture
def logs(tmp_path, monkeypatch):
    d = tmp_path / "pocket-logs"
    monkeypatch.setattr(pw, "LOG_DIR", d)
    return d


@pytest.fixture
def runtime(logs):
    return pw.Runtime.load(hearing=FakeHearing(), synth=fake_synth)


@pytest.fixture
def client(runtime):
    app = FastAPI()
    pw.mount(app, require_token=_gate, runtime=runtime)
    return TestClient(app)


def _say(client, text, sid="tester-a"):
    return client.post("/pocket/say", json={"session_id": sid, "text": text}, headers=TOKEN)


def _wav(seconds=0.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buf.getvalue()


def _engine_says(phrases):
    """The pinned Pocket engine itself, on its own bank, phrase by phrase."""
    sys.path.insert(0, str(CHECKOUT))
    from engine.session import boot
    s = boot(CHECKOUT / "bank" / "ems")
    return [s.handle(p) for p in phrases]


# ── installed from the repo at a pinned commit ──────────────────────────────

def test_the_pin_names_the_repo_and_a_full_commit():
    pin = json.loads((SERVER / "pocket_pin.json").read_text())
    assert pin["repo"] == "https://github.com/AI-in-Austere-Medicine-Project/edgecdss-pocket"
    assert re.fullmatch(r"[0-9a-f]{40}", pin["commit"])
    assert pw.PIN == pin
    assert re.fullmatch(r"[0-9a-f]{64}", pin["vosk_model"]["zip_sha256"])
    assert re.fullmatch(r"[0-9a-f]{64}", pin["piper_voice"]["onnx_sha256"])


def test_the_checkout_is_outside_the_repo_and_named_by_its_commit():
    assert pw.PIN["commit"][:12] in CHECKOUT.name
    assert SERVER.parent not in CHECKOUT.parents


@needs_checkout
def test_a_checkout_at_another_commit_is_refused(tmp_path):
    other = tmp_path / "pocket"
    shutil.copytree(CHECKOUT, other, symlinks=True)
    subprocess.run(["git", "-C", str(other), "-c", "user.email=t@t", "-c", "user.name=t",
                    "commit", "-q", "--allow-empty", "-m", "moved"], check=True)
    with pytest.raises(pw.Unavailable, match="commit"):
        pw.verify_checkout(other)


def test_no_checkout_is_unavailable_not_a_crash(tmp_path, logs, monkeypatch):
    monkeypatch.setattr(pw, "checkout_dir", lambda: tmp_path / "nothing")
    with pytest.raises(pw.Unavailable):
        pw.Runtime.load(hearing=FakeHearing(), synth=fake_synth)
    app = FastAPI()
    pw.mount(app, require_token=_gate, runtime=None)
    c = TestClient(app)
    st = c.get("/pocket/status", headers=TOKEN).json()
    assert st["available"] is False and st["why"]
    assert _say(c, "confirm").status_code == 503


# ── the page ────────────────────────────────────────────────────────────────

PORTAL_SOURCES = ("Responses are generated decision support derived from JTS CPGs and "
                  "deterministic dose logic — verify against local protocol.")
# Owner, 2026-12-11 (GitHub clean-up 3.9): Pocket's doses come from the EMS formulary; only its
# procedure steps come from JTS. The rest of the shared notice is word for word the portal's.
POCKET_SOURCES = ("Pocket's doses come from a signed EMS formulary, and its procedure steps "
                  "from JTS CPGs — verify against local protocol.")


def _portal_banner_sentences():
    """The notice as the Pocket pages carry it: the portal's, with Pocket's sources sentence."""
    html = (SERVER / "static" / "index.html").read_text()
    disclaimer = re.search(r'<div class="disclaimer">(.*?)</div>', html, re.S).group(1)
    assert disclaimer.endswith(PORTAL_SOURCES)
    disclaimer = disclaimer.replace(PORTAL_SOURCES, POCKET_SOURCES)
    demo = re.search(r"<strong>(Demo &amp; research system.*?)</strong>", html, re.S).group(1)
    return disclaimer, demo


def test_the_pocket_notice_does_not_say_its_doses_come_from_jts():
    v2 = pw.PAGE_V2.read_text()
    assert "derived from JTS CPGs" not in v2
    assert v2.count(POCKET_SOURCES) == 2                # the notice and "How it works"


def test_the_page_carries_the_portals_banner_and_needs_no_token():
    app = FastAPI()
    pw.mount(app, require_token=_gate, runtime=None)
    r = TestClient(app).get("/pocket")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    disclaimer, demo = _portal_banner_sentences()
    assert disclaimer in r.text
    assert demo in r.text


@needs_checkout
def test_status_shows_the_pocket_version_and_the_bank_version(client):
    st = client.get("/pocket/status", headers=TOKEN).json()
    assert st["available"] is True
    assert st["pocket_commit"] == pw.PIN["commit"]
    bank = json.loads((CHECKOUT / "bank" / "ems" / "manifest.json").read_text())
    assert st["bank_version"] == bank["bank_version"]
    assert st["set"] == "EMS"
    assert st["busy"] is False


# ── the real Pocket engine, read-back and confirm ───────────────────────────

def test_the_api_is_token_gated(client):
    assert client.post("/pocket/say", json={"session_id": "a", "text": "confirm"}).status_code == 401
    assert client.post("/pocket/hear?session_id=a", content=_wav()).status_code == 401
    assert client.post("/pocket/feedback", json={}).status_code == 401
    assert client.get("/pocket/status").status_code == 401


@needs_checkout
def test_read_back_then_confirm_is_the_device_flow(client):
    phrases = ["fentanyl for pain iv eighty kilos", "confirm"]
    engine = _engine_says(phrases)
    for phrase, turn in zip(phrases, engine):
        r = _say(client, phrase).json()
        assert r["kind"] == turn.kind
        assert r["text"] == turn.written_text      # shown: the written form
        assert r["spoken"] == turn.text            # played: the spoken form
        assert base64.b64decode(r["audio_wav_b64"]) == fake_synth(turn.text)
    assert engine[0].kind == "readback" and engine[1].kind == "dose"


@needs_checkout
def test_heard_audio_goes_through_the_same_engine(client, runtime):
    runtime.hearing.next = "fentanyl for pain i v eighty kilos"
    r = client.post("/pocket/hear?session_id=tester-a", content=_wav(),
                    headers={**TOKEN, "Content-Type": "audio/wav"}).json()
    assert r["heard"] == "fentanyl for pain i v eighty kilos"
    assert r["decoder"] == "spelled"
    assert r["kind"] == "readback" and r["text"].endswith("Confirm?")
    assert r["parse"]["drugs"] and r["parse"]["routes"] == ["IV"]


@needs_checkout
def test_audio_that_is_not_16k_mono_pcm_is_refused(client):
    r = client.post("/pocket/hear?session_id=a", content=b"not a wav", headers=TOKEN)
    assert r.status_code == 400


# ── one talker at a time ────────────────────────────────────────────────────

def _talk(client, sid):
    return client.post(f"/pocket/hear?session_id={sid}", content=_wav(),
                       headers={**TOKEN, "Content-Type": "audio/wav"})


@needs_checkout
def test_a_second_talker_gets_busy_try_again(client, runtime):
    """The talk button, as before. Taps and typing need no hearing model and are never held
    up (owner, 2026-12-06, the v2.0 page, rule 6): tests/test_pocket_v2.py."""
    runtime.hearing.next = "magnesium"
    assert _talk(client, "tester-a").status_code == 200
    r = _talk(client, "tester-b")
    assert r.status_code == 409 and r.json()["detail"] == "busy, try again"
    assert client.get("/pocket/status", headers=TOKEN).json()["busy"] is True
    assert client.post("/pocket/release", json={"session_id": "tester-a"}, headers=TOKEN).status_code == 200
    assert _talk(client, "tester-b").status_code == 200


@needs_checkout
def test_an_idle_talker_lets_the_next_one_in_with_a_fresh_session(client, runtime, monkeypatch):
    """No state crosses testers: a pending read-back is not the next talker's."""
    clock = [1000.0]
    monkeypatch.setattr(pw.time, "monotonic", lambda: clock[0])
    assert _say(client, "fentanyl for pain iv eighty kilos", "tester-a").json()["kind"] == "readback"
    clock[0] += pw.LEASE_IDLE_S + 1
    r = _say(client, "confirm", "tester-b")
    assert r.status_code == 200
    assert r.json()["text"] == "Nothing to confirm."


# ── EMS only (owner, 2026-11-23): PFC and EMS-TEST are never reachable from the web ──

def _relabelled(tmp_path, set_name=None, test=False, names=None):
    """Pocket's EMS bank dir, relabelled and rehashed."""
    d = tmp_path / "bank"
    shutil.copytree(CHECKOUT / "bank" / "ems", d)
    bank = json.loads((d / "bank.json").read_text())
    man = json.loads((d / "manifest.json").read_text())
    if set_name == "UNLABELLED":              # no set named anywhere
        for x in (bank, man, *bank["entries"]):
            x.pop("set", None)
    elif set_name:
        bank["set"] = man["set"] = set_name
        for e in bank["entries"]:
            e["set"] = set_name
    if test:
        bank["test"] = man["test"] = True
        for e in bank["entries"]:
            e.update(status="test", signoff=False, check_failed=[])
    names = names or {"bank": "bank.json", "kit": "kit.json", "manifest": "manifest.json"}
    blob = json.dumps(bank).encode()
    kit = (d / "kit.json").read_bytes()
    for f in ("bank.json", "kit.json", "manifest.json"):
        (d / f).unlink()
    (d / names["bank"]).write_bytes(blob)
    (d / names["kit"]).write_bytes(kit)
    man["sha256"] = {names["bank"]: hashlib.sha256(blob).hexdigest(),
                     names["kit"]: hashlib.sha256(kit).hexdigest()}
    (d / names["manifest"]).write_text(json.dumps(man))
    return d


@needs_checkout
@pytest.mark.parametrize("set_name", ["PFC", "EMS-TEST", "UNLABELLED"])
def test_a_pfc_ems_test_or_unlabelled_bank_is_refused(tmp_path, logs, monkeypatch, set_name):
    d = _relabelled(tmp_path, set_name, test=set_name == "EMS-TEST")
    monkeypatch.setattr(pw, "bank_dir", lambda: d)
    with pytest.raises(pw.Unavailable):
        pw.Runtime.load(hearing=FakeHearing(), synth=fake_synth)


@needs_checkout
def test_pocket_test_in_the_environment_never_loads_the_test_bank(tmp_path, logs, monkeypatch):
    test_names = {"bank": "bank-ems-test.json", "kit": "kit-ems-test.json",
                  "manifest": "manifest-ems-test.json"}
    d = _relabelled(tmp_path, "EMS-TEST", test=True, names=test_names)
    monkeypatch.setattr(pw, "bank_dir", lambda: d)
    monkeypatch.setenv("POCKET_TEST", "1")
    with pytest.raises(pw.Unavailable):
        pw.Runtime.load(hearing=FakeHearing(), synth=fake_synth)


@needs_checkout
def test_the_servers_drug_set_setting_does_not_reach_the_web_bank(logs, monkeypatch):
    monkeypatch.setenv("CDSS_DRUG_SET", "EMS")
    monkeypatch.setenv("POCKET_TEST", "1")
    rt = pw.Runtime.load(hearing=FakeHearing(), synth=fake_synth)
    assert not hasattr(rt.bank, "test")             # Pocket has no test mode (Pocket #56)
    assert rt.bank.set == rt.status()["set"] == "EMS"


def test_the_web_bank_is_the_pinned_checkouts_own_bank_dir():
    assert pw.bank_dir() == CHECKOUT / "bank" / "ems"
    src = (SERVER / "pocket_web.py").read_text()
    assert "bank-ems" not in src and "retired" not in src.split("def load_served_bank")[0]
    assert pw.SERVED_SET == "EMS"
    assert {"PFC", "EMS-TEST"} <= set(pw.REFUSED_SETS)


@needs_checkout
def test_the_retired_pfc_bank_is_refused(logs, monkeypatch, tmp_path):
    # Pocket #76 took the retired PFC list off main (kept at tag pre-v2.0-archive). As Pocket's own
    # test_one_list does: a temporary copy of the EMS list with the retired marker.
    d = tmp_path / "pfc"
    shutil.copytree(CHECKOUT / "bank" / "ems", d)
    (d / "RETIRED.json").write_text(json.dumps({"date": "2026-11-23", "by": "owner"}))
    monkeypatch.setattr(pw, "bank_dir", lambda: d)
    with pytest.raises(pw.Unavailable, match="retired"):
        pw.Runtime.load(hearing=FakeHearing(), synth=fake_synth)


@needs_checkout
def test_no_request_can_name_a_set_or_a_bank(client):
    for extra in ({"set": "EMS"}, {"bank": "bank-ems-test"}, {"test": True}):
        r = client.post("/pocket/say", json={"session_id": "a", "text": "magnesium", **extra},
                        headers=TOKEN)
        assert r.status_code == 422, extra
    r = client.post("/pocket/say?set=EMS&bank=bank-ems-test",
                    json={"session_id": "a", "text": "magnesium"}, headers=TOKEN)
    assert r.json()["bank_version"] == client.get("/pocket/status", headers=TOKEN).json()["bank_version"]


# ── logs: product pocket, never in the EdgeCDSS replay sets ─────────────────

REPLAY_SOURCES = ("/home/andrew/pi-cloud-cdss/server/logs/sessions",
                  "/home/andrew/projects/cdss-eval/runs")


def test_the_pocket_log_dir_is_not_where_edgecdss_logs_or_replays_read():
    import openai_client
    d = pathlib.Path(pw.default_log_dir()).resolve()
    for other in (openai_client._LOG_DIR, *REPLAY_SOURCES):
        other = pathlib.Path(other).resolve()
        assert d != other and other not in d.parents and d not in other.parents, other


@needs_checkout
def test_every_turn_is_logged_with_product_pocket_heard_parse_and_answer(client, runtime, logs):
    runtime.hearing.next = "magnesium"
    client.post("/pocket/hear?session_id=tester-a", content=_wav(), headers=TOKEN)
    _say(client, "fentanyl for pain iv eighty kilos")
    _say(client, "confirm")
    files = sorted(logs.glob("*.jsonl"))
    assert files and not any(f.name.startswith("cdss_session_") for f in files)
    lines = [json.loads(l) for f in files for l in f.read_text().splitlines()]
    turns = [l for l in lines if l["event"] == "turn"]
    assert len(turns) == 3
    assert all(l["product"] == "pocket" for l in lines)
    assert turns[0]["heard"] == "magnesium" and turns[0]["input"] == "voice"
    assert turns[1]["heard"] is None and turns[1]["input"] == "typed"
    assert turns[1]["parse"]["drugs"] and turns[2]["answer"]["kind"] == "dose"
    assert all(l["pocket_commit"] == pw.PIN["commit"] and l["bank_version"] for l in turns)
    doses = [l for l in lines if l["event"] == "dose"]
    assert len(doses) == 1 and doses[0]["record"]["drug"] == "fentanyl"


@needs_checkout
@pytest.mark.parametrize("verdict", ["appropriate", "flagged"])
def test_feedback_is_logged_with_product_pocket_and_the_turn_it_is_about(client, logs, verdict,
                                                                        tmp_path, monkeypatch):
    main_feedback = tmp_path / "feedback.log"
    monkeypatch.setenv("FEEDBACK_LOG", str(main_feedback))
    turn = _say(client, "fentanyl for pain iv eighty kilos").json()
    r = client.post("/pocket/feedback", headers=TOKEN, json={
        "session_id": "tester-a", "turn_id": turn["turn_id"], "feedback_type": verdict,
        "severity": "minor" if verdict == "flagged" else "", "issues": ["wrong dose"],
        "comment": "test"})
    assert r.status_code == 200
    (line,) = [json.loads(l) for l in (logs / pw.FEEDBACK_FILE).read_text().splitlines()]
    assert line["product"] == "pocket" and line["feedback_type"] == verdict
    assert line["phrase"] == "fentanyl for pain iv eighty kilos"
    assert line["parse"]["drugs"] and line["answer"]["text"] == turn["text"]
    assert line["pocket_commit"] == pw.PIN["commit"]
    assert not main_feedback.exists()


@needs_checkout
def test_feedback_names_a_turn_the_server_gave(client):
    r = client.post("/pocket/feedback", headers=TOKEN, json={
        "session_id": "tester-a", "turn_id": "made-up", "feedback_type": "appropriate"})
    assert r.status_code == 404
    turn = _say(client, "magnesium").json()
    r = client.post("/pocket/feedback", headers=TOKEN, json={
        "session_id": "tester-a", "turn_id": turn["turn_id"], "feedback_type": "positive"})
    assert r.status_code == 422


# ── the portal mounts it ────────────────────────────────────────────────────

def test_the_portal_mounts_the_page_and_gates_the_api():
    src = (SERVER / "main.py").read_text()
    assert "pocket_web.mount(app, require_token=require_token" in src


# ── the real models (when installed) ────────────────────────────────────────

@needs_checkout
@needs_models
def test_the_committed_grammar_is_for_this_model_and_this_bank(logs):
    rt = pw.Runtime.load(synth=fake_synth)  # real Vosk hearing
    g = json.loads((CHECKOUT / "voice" / "hearing_list.json").read_text())
    assert g["bank_hash"] == rt.bank.hash                       # the EMS set's grammar (Pocket #36)
    assert rt.status()["vosk_model"] == pw.PIN["vosk_model"]["name"]


@needs_checkout
@needs_models
def test_piper_said_it_and_vosk_heard_it(logs):
    """Loopback: Piper says the device prompt for a phrase, Vosk with Pocket's grammar
    hears it, and the engine reads it back."""
    rt = pw.Runtime.load()
    sys.path.insert(0, str(CHECKOUT))
    from voice import spoken
    wav = rt.synth(spoken.prompt("fentanyl for pain iv eighty kilos"))
    heard, text, _ = rt.hearing.hear(pw.pcm16k(pw.resample_wav_16k(wav)))
    turn = rt.session_for("loop").handle(text)
    assert turn.kind == "readback", (heard, turn.text)
    assert turn.text == "Fentanyl, Pain management, eye vee, eighty kilos. Confirm?"   # spoken


# ── W1 pin bump: Pocket's hearing fixes (Pocket #5, owner 2026-11-15) ───────
# Owner: "Typed input stays as it is; no pair asks for typed text." A pair the clips or
# the sound-alike checks confuse asks "X or Y?" before the read-back when it is heard.

HEARING_FIXES = "f8f7aa5fe80766891175be05d3c6e81b6c9397c3"   # Pocket #5, merged


def test_the_pin_is_after_pockets_hearing_fixes():
    """Superseded by the voice pin below; the hearing fixes are in its history."""
    assert pw.PIN["commit"] != HEARING_FIXES


def _hear(client, runtime, heard, sid="tester-a"):
    runtime.hearing.next = heard
    return client.post(f"/pocket/hear?session_id={sid}", content=_wav(),
                       headers={**TOKEN, "Content-Type": "audio/wav"}).json()


@needs_checkout
def test_a_heard_confused_drug_pair_asks_x_or_y_first(client, runtime):
    r = _hear(client, runtime, "epinephrine for anaphylaxis intramuscular eighty kilos")
    assert r["kind"] == "ask" and r["text"] == "Epinephrine or norepinephrine?"
    r = _hear(client, runtime, "epinephrine")
    assert r["kind"] == "readback" and r["text"].startswith("Epinephrine, Anaphylaxis or Respiratory Distress, IM")


@needs_checkout
def test_a_heard_letter_spelled_im_or_in_asks_first(client, runtime):
    r = _hear(client, runtime, "fentanyl for pain i n eighty kilos")
    assert r["text"] == "IM or IN?"
    r = _hear(client, runtime, "intranasal")
    assert r["kind"] == "readback" and ", IN," in r["text"]


@needs_checkout
@pytest.mark.parametrize("typed", ["epinephrine for anaphylaxis im eighty kilos",
                                   "fentanyl for pain i n eighty kilos", "fentanyl for pain IN eighty kilos"])
def test_the_typed_box_never_asks_a_pair(client, typed):
    r = _say(client, typed).json()
    assert r["kind"] == "readback", r["text"]


@needs_checkout
@pytest.mark.parametrize("heard, route", [("i v", "IV"), ("intravenous", "IV"), ("in the vein", "IV"),
                                          ("intramuscular", "IM"), ("i o", "IO"), ("by mouth", "PO")])
def test_the_new_route_words_are_heard_through_the_web(client, runtime, heard, route):
    drug = "acetaminophen for pain" if route == "PO" else "ketamine for agitation"
    r = _hear(client, runtime, f"{drug} {heard} eighty kilos")
    assert r["parse"]["routes"] == [route], r["text"]


# ── W1 pin bump: Pocket's voice work (Pocket #9 and #10, owner 2026-11-19) ──
# Owner: "Route spelling choices: IV = "eye vee"; IM = "eye em"; IO = "eye oh"; IN =
# "intranasal"; PO = "pee oh"; NEB = "nebuliser". Apply them to every spoken line ..."
# Owner: "Pocket should return two forms of each answer: the spoken form for the voice,
# and a written form for display that uses IV, IM, IO, IN, PO and NEB. The page shows
# the written form and plays the spoken form. Failing test first: no on-screen answer
# contains "eye vee" or "pee oh", and the audio text still does." "Make one pin bump,
# not two: point the pin at #10's merge commit."

VOICE = "844cdfe46becabe5899331f384a27ea5efe68c77"   # Pocket main after #10 (and #9)
SPOKEN_ROUTE = re.compile(r"(?i)\b(eye vee|eye em|eye oh|pee oh|nebuliser)\b")
BARE_ROUTE = re.compile(r"(?<![A-Za-z])(IV|IM|IO|IN|PO|NEB)(?![A-Za-z])")
ROUTE_PHRASES = ["fentanyl for pain iv eighty kilos", "ketamine for agitation io eighty kilos",
                 "fentanyl for pain in eighty kilos", "epinephrine for anaphylaxis im eighty kilos",
                 "acetaminophen for pain po seventy kilos"]


def test_the_pin_is_after_pockets_voice_work():
    """Superseded by the pin after Pocket #25 below; #9 and #10 are in its history."""
    assert pw.PIN["commit"] != VOICE


@needs_checkout
@pytest.mark.parametrize("phrase", ROUTE_PHRASES)
def test_the_screen_shows_letters_and_the_voice_says_words(client, phrase):
    for said in (phrase, "why", "repeat", "confirm"):
        r = _say(client, said).json()
        assert not SPOKEN_ROUTE.search(r["text"]), r["text"]          # on screen
        assert not BARE_ROUTE.search(r["spoken"]), r["spoken"]        # in the audio
        assert base64.b64decode(r["audio_wav_b64"]) == fake_synth(r["spoken"])
    _say(client, "new patient")
    first = _say(client, phrase).json()
    assert BARE_ROUTE.search(first["text"]), first
    assert SPOKEN_ROUTE.search(first["spoken"]) or "intranasal" in first["spoken"], first


@needs_checkout
def test_the_read_back_on_screen_and_in_the_audio(client):
    r = _say(client, "acetaminophen for fever po twenty kilos").json()
    assert r["text"] == "Acetaminophen, Fever or Pain, PO, child, twenty kilos. Confirm?"
    assert r["spoken"] == "Acetaminophen, Fever or Pain, pee oh, child, twenty kilos. Confirm?"


@needs_checkout
def test_a_heard_pair_question_on_screen_and_in_the_audio(client, runtime):
    r = _hear(client, runtime, "fentanyl for pain i n eighty kilos")
    assert (r["text"], r["spoken"]) == ("IM or IN?", "Eye em or intranasal?")


@needs_checkout
@pytest.mark.parametrize("word", ["confirm", "yes", "correct", "affirmative"])
def test_a_confirm_word_gives_the_dose_through_the_web(client, word):
    assert _say(client, "fentanyl for pain iv eighty kilos").json()["kind"] == "readback"
    assert _say(client, word).json()["kind"] == "dose"


@needs_checkout
@pytest.mark.parametrize("word", ["no", "cancel", "negative", "stop", "wrong"])
def test_a_cancel_word_cancels_through_the_web_and_no_dose_follows(client, word):
    _say(client, "fentanyl for pain iv eighty kilos")
    assert _say(client, word).json()["text"] == "Cancelled."
    assert _say(client, "yes").json()["kind"] != "dose"


@needs_checkout
def test_two_misses_cancel_through_the_web(client):
    _say(client, "fentanyl for pain iv eighty kilos")
    assert _say(client, "ok").json()["text"] == "Say confirm or cancel."
    assert _say(client, "ok").json()["text"] == "Cancelled."
    assert _say(client, "yes").json()["kind"] != "dose"


# ── W1 pin bump: Pocket main after #25 (owner, 2026-11-21) ──────────────────
# Owner: "Update the Pocket page on the portal to current edgecdss-pocket main
# (includes #21, #22, #23, #25). Pin bump only in pi-cloud-cdss; no EdgeCDSS code
# changes and no replays. Check that RSI works on the page: "rsi 80kg", "next",
# "repeat", "failed airway", yes/no. If the page needs a change to handle
# procedures, include it."

POCKET_MAIN_25 = "e63248c8ae665f5fc7f876195537b56518564f03"   # Pocket main after #25


def test_the_pin_is_after_pocket_main_after_25():
    """Superseded by the home menu pin below; #21 to #25 are in its history."""
    assert pw.PIN["commit"] != POCKET_MAIN_25


@needs_checkout
def test_rsi_on_the_page_steps_and_repeats(client):
    one = _say(client, "rsi 80kg").json()
    assert one["kind"] == "step"
    assert one["text"].startswith("Rapid sequence intubation, adult, eighty kilos. Step one of eleven.")
    two = _say(client, "next").json()
    assert two["kind"] == "step" and two["text"].startswith("Step two of eleven.")
    again = _say(client, "repeat").json()
    assert again["text"] == two["text"] and again["spoken"] == two["spoken"]
    assert base64.b64decode(again["audio_wav_b64"]) == fake_synth(two["spoken"])


@needs_checkout
@pytest.mark.parametrize("answer, branch", [
    ("yes", "Step one of three. Improve position, video laryngoscope, gum elastic bougie change blade/operator."),
    ("no", "Step one of one. NO → Emergency pathway."),
])
def test_failed_airway_on_the_page_asks_and_reads_the_answer(client, answer, branch):
    # Pocket #96 (owner, 2026-12-18): the question first; FA1 without its heading.
    ask = _say(client, "failed airway").json()
    assert (ask["kind"], ask["text"]) == ("ask", "Failed airway. Can you mask ventilate? Say yes or no.")
    r = _say(client, answer).json()
    assert r["kind"] == "step" and r["text"].startswith(branch), r["text"]
    assert _say(client, "log").json()["text"] == "Zero doses logged."     # no dose came of it


@needs_checkout
def test_rsi_by_voice_on_the_page(client, runtime):
    r = _hear(client, runtime, "r s i eighty kilos")
    assert r["kind"] == "step" and "Step one of eleven." in r["text"]


@needs_checkout
def test_the_page_steps_are_the_engines_own(client):
    phrases = ["rsi 80kg", "next", "repeat", "start over", "failed airway", "no", "next"]
    for phrase, turn in zip(phrases, _engine_says(phrases)):
        r = _say(client, phrase).json()
        assert (r["kind"], r["text"], r["spoken"]) == (turn.kind, turn.written_text, turn.text), phrase


@needs_checkout
def test_the_start_up_record_is_logged_as_boot_not_as_a_dose(client, logs):
    _say(client, "rsi 80kg")
    lines = [json.loads(x) for f in logs.glob("pocket_turns_*.jsonl") for x in f.read_text().splitlines()]
    boots = [x for x in lines if x["event"] == "boot"]
    assert len(boots) == 1 and boots[0]["record"]["set"] == "EMS set"
    assert not [x for x in lines if x["event"] == "dose"]



# ── W1 pin bump: Pocket #26, home menu, help and command lists (owner, 2026-11-21) ──
# Owner: "The Pocket page shows the same home menu, the drug and procedure lists, and the
# help text as text on screen. The lists come from the signed bank, not a hand-written
# copy." "Pin bump only, no EdgeCDSS code changes, no replays. Check on the page: "rsi
# 80kg", "next", "repeat", "failed airway", yes/no, "help", "drugs"."

HOME_MENU = "1a47b5bc5f8eae01f013cc9f6c8e3d548103aec3"   # Pocket main after #26 (home menu, help and command lists)
# Pocket #34 (hearing every drug name in both sets), on main after #27-#32.
BOTH_SETS = "04a820c1ba0d5c2fae05350041c3cee4c7130aaf"
# Pocket #35 (volumes rounded by band, strengths said as the label reads, the PFC ketamine
# dilution cautions not said), on main after #34 (owner, 2026-11-23).
ROUNDING = "92c95f1361d15eda711374be709384632c3cce52"
_DOSE_WORDS = re.compile(r"(?i)\b(milligrams?|micrograms?|grams?|mg|mcg|mils?|ml|units?)\b|\d")


# Pocket #36: one drug list, the EMS set only (owner, 2026-11-23).
ONE_LIST = "9f1194a452517325d9288539f8f8be7fe3620ee5"


def test_the_pin_is_after_pockets_one_drug_list():
    """Superseded by the RSI rulings pin below; #36 is in its history."""
    assert pw.PIN["commit"] != ONE_LIST


# ── W1 pin bump: Pocket main after #41-#43, the RSI rulings and PL/OLMC (owner, 2026-11-23) ──
# Owner: RSI 6 and 6b use the formulary doses (EMS-130, EMS-201, individually read);
# rocuronium is the only paralytic; "hold the whole procedure for a child, with 'No signed
# RSI steps for a child.'"; "Pocket ignores provider levels (PL) and online medical control
# (OLMC) ... never says them."

RSI_RULINGS = "11370bc09a20403600cc1a2ae6148d129756c3e7"   # Pocket main after #43, #41, #42
_ADULT_DOSES = ["rsi 80kg", "next", "next", "next", "next", "next", "ketamine", "confirm",
                "next", "rocuronium", "confirm", "succinylcholine"]


def test_the_pin_is_after_pocket_main_after_the_rsi_rulings():
    """Superseded by the model adoption pin (Pocket #47); #41-#43 are in its history."""
    assert pw.PIN["commit"] != RSI_RULINGS


MODEL_ADOPTION = "4b344ae2f1d188ef1c1088899e0245c1cdd7208c"   # Pocket main after #47 merged (adoption 3/5)


def test_the_pin_is_pockets_model_adoption():
    """Pocket hears with the model rebuilt from the owner's signed pronunciations (2026-12-01).
    Superseded by the indications fix (Pocket #49); #47 is in its history."""
    assert pw.PIN["commit"] != MODEL_ADOPTION


OWN_INDICATIONS = "8d6717205295904447157cd6731f74df40646cb7"   # Pocket main after #49


def test_the_pin_is_pockets_own_indications_fix():
    """Superseded by the spoken names and the rebuilt model (Pocket #48, #50, #51); #49 is in its history."""
    assert pw.PIN["commit"] != OWN_INDICATIONS


SPOKEN_NAMES = "4dc9116be1e72b5b2489b3a3fddbbdba96323282"   # Pocket main after #51 merged


def test_the_pin_is_pockets_spoken_names_and_rebuilt_model():
    """Superseded by the portal interface (Pocket #57); #51 is in its history."""
    assert pw.PIN["commit"] != SPOKEN_NAMES


PORTAL_INTERFACE = "d750c136648c108781f02b421d60cede399c6814"   # Pocket main after #57 and #58 merged


def test_the_pin_is_pockets_portal_interface():
    """Superseded by Pocket main after #70; pocket_portal (#57, API 1) is in its history."""
    assert pw.PIN["commit"] != PORTAL_INTERFACE


DOSE_RULINGS_AND_WORDS = "76f38a12f0ebc67d70c89715b28caf9cbd997a4a"   # Pocket main after #70 merged


def test_the_pin_is_pockets_main_after_the_owners_words_superseded():
    """Superseded by Pocket #71 (taps); #70 is in its history."""
    assert pw.PIN["commit"] != DOSE_RULINGS_AND_WORDS


TAPS = "79150f95193789c8e2e96b72ec53cf8d84115952"   # Pocket main after #71 merged


def test_the_pin_is_pockets_taps_superseded():
    """Superseded by Pocket main after #72 and #73; #71 (taps, API 2) is in its history."""
    assert pw.PIN["commit"] != TAPS
    assert pw.POCKET_API >= 2           # 3: help_text (Pocket #80)


CONFIRM_CANCEL = "4556a66591551533ac799db4b2775f0f20fc159a"   # Pocket main after #72 and #73 merged


def test_the_pin_is_pockets_main_after_confirm_and_cancel_superseded():
    """Superseded by Pocket #80 (help_text, API 3, for the page's Help tab); #72 and #73 are
    in its history."""
    assert pw.PIN["commit"] != CONFIRM_CANCEL


HOLD_NO_ALTERNATIVE = "999da137579c14c5a3469855da48a384d4de9b69"   # Pocket main after #78 merged


def test_the_pin_is_pockets_main_after_the_hold_ruling_superseded():
    """Superseded by Pocket main after #87; #78 (owner ruling 1, 2026-12-07: a hold says why it
    held and stops) is in its history."""
    assert pw.PIN["commit"] != HOLD_NO_ALTERNATIVE


V2_FINAL = "f7933110b9fe9c6e34824bd1515c59a278b224fd"   # Pocket main after #87 merged


def test_the_pin_is_pockets_main_after_the_round_4_model_superseded():
    """Superseded by Pocket v2.0.1 (#89); #85 ruling 2, #86 step 6a and #87 the round 4 model are
    in its history."""
    assert pw.PIN["commit"] != V2_FINAL


V2_0_2 = "737bae1f0ebd8d8a69a39d07575ddf42752bad1b"   # Pocket main after #96 merged
V2_0_3 = "ca049ed93a09477fca179412fe06417235f8016a"   # Pocket main after #97 to #101 merged


def test_the_pin_is_pocket_v2_0_3_through_101_and_api_4():
    """Pocket v2.0.3 (owner, 2026-12-21; wrong dose): #98 to #101 a stated child age drops a carried adult weight, in
    every age form, and a turn not recognised makes Pocket ask "Same patient?"; #97 "in" inside a sentence is not a
    route. Before: Pocket v2.0.2 (owner, 2026-12-18: the one release, through #96): #96 failed airway asks "Can you mask
    ventilate?" first, FA1 without its heading (signed); #95 numbers typed as separate figures are never one number
    (EdgeCDSS v6 finding 15); #91 API 4; #92; #93 lowercase "in" asks "IM or IN?" and the child words;
    #94 EMS-158 to 160 filed under seizure. The #89 child airway ruling (v2.0.1) is still in it."""
    assert pw.PIN["commit"] == V2_0_3
    for pr in ("#101", "#100", "#99", "#98", "#97", "#96", "#95", "#91", "#92", "#93", "#94", "#89"):
        assert pr in pw.PIN["note"], pr
    assert "API 4" in pw.PIN["note"] and pw.PIN["portal_api"] == 4 == pw.POCKET_API


@needs_checkout
@pytest.mark.parametrize("typed", ["ketamine for pain IV 30 4 year", "ketamine for pain IV 30, 4 year"])
def test_the_typed_box_never_joins_separate_figures(client, typed):
    """Pocket #95 (owner, 2026-12-13): "30 4 year" was read back as thirty-four years."""
    r = _say(client, typed).json()
    assert "thirty-four" not in r["text"] and "thirty four" not in r["text"], r["text"]
    assert r["kind"] != "readback", r["text"]


@needs_checkout
def test_a_typed_lowercase_in_asks_im_or_in(client):
    """Pocket #97 (owner, 2026-12-21; replaces #93's "always asks IM or IN?"): "in" inside a sentence is not a route,
    so Pocket asks which of the use's signed routes."""
    r = _say(client, "fentanyl for pain in eighty kilos").json()
    assert (r["kind"], r["text"]) == ("ask", "Which route: IV, IM or IN?")


UNDER_12 = ("Avoid surgical airway in <12 years old - use needle cricothyroidotomy (12-14 gauge), "
            "tracheostomy preferred over surgical cricothyroidotomy")


def _airway_to_step_3(client, sid, opening, answer):
    """The answer's last step. Pocket #96 (owner, 2026-12-18): the question first; yes reads three steps, no one."""
    first = _say(client, opening, sid=sid).json()
    r = _say(client, answer, sid=sid).json()
    for _ in range(2 if answer == "yes" else 0):
        r = _say(client, "next", sid=sid).json()
    return first, r


@needs_checkout
@pytest.mark.parametrize("answer,shown", [
    ("yes", "Step three of three. " + UNDER_12),
    ("no", "Step one of one. NO \u2192 Emergency pathway. Seconds matter. Supraglottic airway. " + UNDER_12),
])
def test_a_child_hears_the_under_12_line_on_both_branches(client, answer, shown):
    first, r = _airway_to_step_3(client, f"tester-child-{answer}", "failed airway child six years", answer)
    assert first["text"] == "Failed airway, child, six years. Can you mask ventilate? Say yes or no."
    assert r["text"] == shown
    assert "Surgical cricothyroidotomy." not in r["text"]


@needs_checkout
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_an_adult_keeps_the_surgical_airway_wording(client, answer):
    _, r = _airway_to_step_3(client, f"tester-adult-{answer}", "failed airway", answer)
    assert "needle cricothyroidotomy" not in r["text"]


@needs_checkout
def test_a_hold_says_why_and_names_no_other_drug(client):
    """Pocket #78, owner ruling 2026-12-07: "A hold never names another drug as an alternative.
    It says why it held and stops." Before: "... Rocuronium is the signed alternative." Pocket #85,
    ruling 2 (2026-12-12): the hold says the signed contraindication text, "uncontrolled hypertension"."""
    r = _say(client, "ketamine for rsi iv eighty kilos hypertension").json()
    assert (r["kind"], r["text"]) == ("hold", "Held. Ketamine is contraindicated with uncontrolled hypertension.")
    r = _say(client, "ketamine for procedural sedation iv eighty kilos hypertension", sid="tester-b").json()
    assert (r["kind"], r["text"]) == ("hold", "Held. Ketamine is contraindicated with uncontrolled hypertension.")


@needs_checkout
def test_the_read_back_choices_say_confirm_and_cancel(client):
    r = _say(client, "fentanyl for pain iv 80 kilos adult").json()
    assert r["kind"] == "readback" and r["asks"] == "confirm"
    assert [(c["label"], c["say"]) for c in r["choices"]] == [("Confirm", "confirm"), ("Cancel", "cancel")]
    assert _say(client, "what can i say").json()["text"] == "Say confirm, cancel, repeat, or why."


@needs_checkout
def test_the_read_back_names_the_product(client):
    for said in ("naloxone", "adult 80 kilos", "intranasal"):
        _say(client, said, sid="tester-n")
    r = _say(client, "nasal spray", sid="tester-n").json()
    assert r["text"] == "Naloxone, Opiate overdose, nasal spray, IN, eighty kilos. Confirm?"


_POCKET_MODULES = re.compile(r"^\s*(?:from|import)\s+(engine|grammar|voice|model)\b", re.M)


def test_the_portal_reaches_pocket_only_through_pocket_portal():
    """Owner, clean-up PR C: the portal imports one small Pocket module, so Pocket can rename
    or move its own files without breaking the page at its next pin."""
    for name in ("pocket_web.py", "pocket_teach.py", "tools/install_pocket.py"):
        src = (SERVER / name).read_text()
        assert not _POCKET_MODULES.findall(src), name
    assert "import pocket_portal" in (SERVER / "pocket_web.py").read_text()


@needs_checkout
def test_a_pocket_with_another_interface_version_is_unavailable(monkeypatch):
    pw._import_pocket(CHECKOUT)
    import pocket_portal
    monkeypatch.setattr(pocket_portal, "API_VERSION", pw.POCKET_API + 1)
    with pytest.raises(pw.Unavailable, match="interface is version"):
        pw.portal()


@needs_checkout
def test_adult_rsi_on_the_page_gives_the_formulary_fixed_doses(client):
    said = {p: _say(client, p).json() for p in _ADULT_DOSES[:8]}
    assert said["confirm"]["text"] == "Ketamine two hundred milligrams. Two mils of one hundred per mil."
    _say(client, "next")
    _say(client, "rocuronium")
    roc = _say(client, "confirm").json()
    assert (roc["kind"], roc["text"]) == ("dose", "Rocuronium one hundred milligrams. Ten mils of ten per mil.")
    sux = _say(client, "succinylcholine").json()
    assert (sux["kind"], sux["text"]) == ("hold", "No signed dose for succinylcholine.")


@needs_checkout
def test_the_page_rsi_doses_are_the_engines_own(client):
    for phrase, turn in zip(_ADULT_DOSES, _engine_says(_ADULT_DOSES)):
        r = _say(client, phrase).json()
        assert (r["kind"], r["text"], r["spoken"]) == (turn.kind, turn.written_text, turn.text), phrase


@needs_checkout
@pytest.mark.parametrize("said", ["rsi 20kg", "rsi child", "rsi five years eighteen kilos"])
def test_child_rsi_on_the_page_holds_whole(client, said):
    r = _say(client, said).json()
    assert (r["kind"], r["text"]) == ("hold", "No signed RSI steps for a child.")
    assert _say(client, "next").json()["text"] == "No steps running."
    assert _say(client, "log").json()["text"] == "Zero doses logged."


@needs_checkout
@pytest.mark.parametrize("said", ["fentanyl for pain iv 80kg", "epinephrine for anaphylaxis im 80kg",
                                  "ketamine for rsi iv 80kg"])
def test_the_page_never_says_a_provider_level_or_olmc(client, said):
    """On the #36 pin, "why" after fentanyl's dose quoted its provider-level line."""
    for p in (said, "confirm", "why"):
        r = _say(client, p).json()
        for text in (r["text"], r["spoken"]):
            assert not re.search(r"(?i)provider level|\bOLMC\b|online medical control|ALS/BLS", text), text


@needs_checkout
@pytest.mark.parametrize("said", ["home", "drugs", "list drugs", "procedures", "list procedures",
                                  "help", "what can i say"])
def test_the_page_shows_the_menu_lists_and_help_as_the_engine_says_them(client, said):
    r = _say(client, said).json()
    turn = _engine_says([said])[0]
    assert (r["kind"], r["text"], r["spoken"]) == ("menu", turn.written_text, turn.text)
    assert base64.b64decode(r["audio_wav_b64"]) == fake_synth(turn.text)
    assert not _DOSE_WORDS.search(r["text"]) and not _DOSE_WORDS.search(r["spoken"]), r["text"]


@needs_checkout
def test_the_page_lists_come_from_the_signed_bank(client, runtime):
    vocab = pw.portal().vocabulary(runtime.bank)
    text = _say(client, "drugs").json()["text"]
    names = sorted({vocab.listed_name(d) for d in runtime.bank.signed_drugs})
    assert text == f"Signed drugs: {', '.join(names)}. Say a drug name to begin."
    assert len(names) == len(runtime.bank.signed_drugs) == 29
    titles = [p.title for p in runtime.procedures.values()]
    assert _say(client, "procedures").json()["text"] == (
        f"Signed procedures: {', '.join(titles)}. Say a procedure name to begin.")


@needs_checkout
def test_the_page_help_shows_letters_and_says_words(client):
    r = _say(client, "help").json()
    assert "fentanyl for pain, IV, eighty kilos" in r["text"] and "RSI, eighty kilos" in r["text"]
    assert "fentanyl for pain, eye vee, eighty kilos" in r["spoken"] and "R S I, eighty kilos" in r["spoken"]
    example = _say(client, "fentanyl for pain, IV, eighty kilos").json()   # asks nothing first
    assert (example["kind"], example["text"]) == ("readback", "Fentanyl, Pain management, IV, eighty kilos. Confirm?")


@needs_checkout
def test_the_owners_checks_on_the_page_in_one_session(client):
    said = ["rsi 80kg", "next", "repeat", "failed airway", "yes", "next", "next",
            "failed airway", "no", "help", "drugs", "home", "what can i say"]
    kinds = [_say(client, p).json()["kind"] for p in said]
    assert kinds == ["step", "step", "repeat", "ask", "step", "step", "step",
                     "ask", "step", "menu", "menu", "menu", "menu"]
    assert _say(client, "log").json()["text"] == "Zero doses logged."


@needs_checkout
def test_home_on_the_page_ends_a_procedure_and_drops_a_read_back(client):
    _say(client, "rsi 80kg")
    assert _say(client, "home").json()["text"] == "Pocket ready. Say drugs, procedures, or help."
    assert _say(client, "next").json()["text"] == "No steps running."
    _say(client, "fentanyl for pain iv eighty kilos")
    _say(client, "home")
    assert _say(client, "yes").json()["kind"] != "dose"



# Owner: "do the small page change so the start-up menu line shows when the Pocket page
# loads. Put it with #227."

@needs_checkout
def test_status_carries_the_engines_own_start_up_line(client, logs):
    st = client.get("/pocket/status", headers=TOKEN).json()
    sys.path.insert(0, str(CHECKOUT))
    from engine.session import boot
    assert st["start_up"] == boot(CHECKOUT / "bank" / "ems").announce.written_text
    assert st["start_up"] == ("Pocket ready. Research prototype, not for patient care. "
                              "Say drugs, procedures, or help.")          # names no set (Pocket #36)
    assert not logs.exists() or not any(logs.iterdir())    # no tester session, no log line
    assert client.get("/pocket/status", headers=TOKEN).json()["busy"] is False


def test_with_pocket_unavailable_status_has_no_start_up_line():
    app = FastAPI()
    pw.mount(app, require_token=_gate, runtime=None)
    st = TestClient(app).get("/pocket/status", headers=TOKEN).json()
    assert st["available"] is False and "start_up" not in st


def test_the_pocket_page_drops_a_carried_adult_weight_for_a_stated_child_age(client):
    """Pocket v2.0.3, #98 (owner, 2026-12-21; wrong dose): "80 kg", "6 year old", "fentanyl for pain IV" gave an 80 kg
    dose for the child on the /pocket page. Now Pocket asks the weight, and no dose is given."""
    said = [_say(client, t, sid="child-weight").json()["text"] for t in ("80 kg", "6 year old")]
    r = _say(client, "fentanyl for pain IV", sid="child-weight").json()
    assert r["text"] == "Weight?", (said, r["text"])
    r = _say(client, "confirm", sid="child-weight").json()
    assert r["kind"] != "dose" and "micrograms" not in r["text"], r["text"]


def test_the_pocket_page_reads_an_age_among_unknown_words(client):
    """Pocket v2.0.3, #101 (owner, 2026-12-21): "a 6 year old" is read as the age, so the carried 80 kg is dropped."""
    said = [_say(client, t, sid="age-among").json()["text"] for t in ("80 kg", "a 6 year old")]
    assert said[1] == "Noted: child, six years.", said
    assert _say(client, "fentanyl for pain IV", sid="age-among").json()["text"] == "Weight?"


def test_the_pocket_page_asks_same_patient_after_a_turn_not_recognised(client):
    """Pocket v2.0.3, #101 (owner, 2026-12-21): after a turn not recognised, a carried weight is not used silently."""
    for t in ("80 kg", "now a little girl"):
        _say(client, t, sid="same-patient")
    r = _say(client, "fentanyl for pain IV", sid="same-patient").json()
    assert r["text"] == "Same patient, eighty kilos? Say yes or no.", r["text"]
    r = _say(client, "no", sid="same-patient").json()
    assert r["text"] == "Weight?", r["text"]

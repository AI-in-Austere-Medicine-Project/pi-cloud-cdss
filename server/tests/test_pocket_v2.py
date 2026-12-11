"""The v2.0 Pocket web page, built to look like a device (owner, 2026-12-06).

Owner: "Plain page in the portal ... System fonts only, no outside files." The layout, the
device and the picker are as specified (colours, sizes, labels). Rules:
1. A tap is the same as typing those words. Taps, typing and speech all go through the same
   Pocket session and give the same answer and the same log entry.
2. Pocket decides what to ask next. The picker shows the choices for Pocket's current
   question as buttons, including "Which one?" choices, and skips any step Pocket does not ask.
3. Lists come from the bank through pocket_portal, never typed by hand.
4. The display shows Pocket's written line, with the volume large.
5. Procedures: RSI and failed airway, with Next, Back and Repeat.
6. Tap mode needs no hearing model, so the one-talker limit must not hold it up. The talk
   button works as it does today.
7. Keep the notice, the "appropriate" and "flag" marks, and all logging. The teach page does
   not change.
8. Real buttons and labels, readable contrast, works by keyboard, visible focus outline.
"Tests first: every signed entry can be reached by taps alone and gives the same answer and
log line as the typed request. Keep the current page at /pocket/classic until I approve the
new one."
"""
import hashlib
import importlib.util
import json
import re
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.test_pocket_web import (CHECKOUT, TOKEN, _gate, _portal_banner_sentences, _say, _wav,  # noqa: F401
                                   client, logs, needs_checkout, runtime)
import pocket_web as pw

V2 = pw.PAGE_V2.read_text() if hasattr(pw, "PAGE_V2") else ""


# ── the page: two routes, nothing from outside ──────────────────────────────

def test_pocket_serves_the_new_page_and_the_classic_page_is_retired():
    """The owner approved the v2.0 page; /pocket/classic and its page leave (clean-up 3.8,
    owner 2026-12-11)."""
    app = FastAPI()
    pw.mount(app, require_token=_gate, runtime=None)
    c = TestClient(app)
    new = c.get("/pocket")
    assert new.status_code == 200
    assert "Ask for a dose by voice or by tap." in new.text
    disclaimer, demo = _portal_banner_sentences()
    assert disclaimer in new.text and demo in new.text
    assert c.get("/pocket/classic").status_code == 404
    assert not hasattr(pw, "PAGE") and not hasattr(pw, "EXAMPLES")
    assert not (pw.PAGE_V2.parent / "pocket.html").exists()


def test_the_page_shows_the_start_up_line_once_when_status_first_says_ready():
    """Moved from the classic page's test: the start-up line is shown once, as text only."""
    js = V2[V2.index("<script>"):]
    assert re.search(r"if \(s\.available && s\.start_up && !startUpShown\) \{ startUpShown = true;", js)


def test_the_page_loads_nothing_from_outside_and_uses_system_fonts():
    assert V2
    # The link the reader may follow to the project's site is not a file the page loads (owner,
    # 2026-12-06, "How it works").
    loaded = V2.replace('href="https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/"', "")
    assert not re.search(r"https?://|//[a-z0-9.-]+\.[a-z]{2,}/", loaded, re.I)
    assert not re.search(r"<link\b|<script[^>]+src=|@import|@font-face", V2, re.I)
    assert "url(" not in V2                    # CSS url(); the script's URL.createObjectURL is local
    for fam in re.findall(r"font-family:\s*([^;}]+)", V2):
        for f in (x.strip().strip("'\"") for x in fam.split(",")):
            assert f in {"system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "Roboto",
                         "Helvetica Neue", "Arial", "sans-serif", "ui-monospace", "SFMono-Regular",
                         "Menlo", "Consolas", "monospace", "var(--mono)", "var(--sans)", "inherit"}, f


@pytest.mark.parametrize("spec", [
    "#f3f4f1", "#15181b", "#565d66", "1120px",                     # page
    "#fff3d1", "#5a4200",                                         # notice
    "#1d2328", "#eef1ef", "36px", "22px",                         # device
    "#7fd1a8", "#ffd166",                                         # lamp, listening
    "#dfe8dc", "#10231a", "14px", "214px", "21px", "54px", "16px",  # display
    "#0b6e4f", "128px",                                           # talk button
    "#cfeadd", "#0b3d2c", "#2c343b", "#7d8a84", "58px",           # yes and no
    "46px",                                                       # why, repeat, new patient
    "#dfe2dd", "150px", "60px",                                   # picker
])
def test_the_specified_colours_and_sizes_are_used(spec):
    assert spec in V2.lower()


def test_the_header_the_heading_and_the_notice():
    assert "AI-AMP · EDGECDSS POCKET" in V2
    assert "<h1" in V2 and "Ask for a dose by voice or by tap." in V2
    assert 'class="notice"' in V2


@pytest.mark.parametrize("label", ["READY", "DRUG", "USE", "PATIENT", "READ-BACK", "DOSE", "LISTENING"])
def test_the_display_labels(label):
    assert f"'{label}'" in V2


def test_the_device_controls_are_real_buttons_with_labels():
    for bid in ("talk", "confirm", "cancel", "repeat", "newpatient", "back", "send"):
        assert re.search(rf'<button[^>]*id="{bid}"', V2), bid
    assert "Hold to talk" in V2
    assert re.search(r'<label[^>]*for="typed"', V2) and 'id="typed"' in V2
    assert re.search(r'<svg[^>]*aria-hidden="true"', V2)          # the microphone icon
    assert 'aria-live="polite"' in V2                               # the display is read out


def test_the_picker_has_its_steps():
    for part in ("picker-title", "picker-hint", "drug-grid", "proc-list", "pad"):
        assert f'id="{part}"' in V2, part
    for key in ("Clear", "Done", "Adult", "Child"):
        assert f">{key}<" in V2, key


def test_keyboard_and_a_visible_focus_outline():
    assert re.search(r":focus-visible\s*{[^}]*outline:\s*3px", V2)
    assert "outline: none" not in V2 and "outline:none" not in V2
    assert "keydown" in V2                     # hold to talk by Space or Enter, as today
    assert "tabindex=\"-1\"" not in V2


def test_two_columns_that_stack_on_a_phone():
    assert re.search(r"grid-template-columns:\s*minmax\(0,\s*380px\)\s+1fr", V2)
    assert re.search(r"@media\s*\(max-width:\s*\d+px\)\s*{[^}]*\.cols\s*{[^}]*grid-template-columns:\s*1fr", V2)


def test_the_marks_and_all_logging_stay():
    assert "clinically appropriate" in V2 and "flag issue" in V2
    for endpoint in ("/pocket/say", "/pocket/hear", "/pocket/feedback", "/pocket/timing",
                     "/pocket/release", "/pocket/status", "/pocket/menu", "/issue_tags"):
        assert endpoint in V2, endpoint


def test_the_page_draws_no_list_by_hand():
    """Rule 3: the drugs, procedures and choices come from Pocket; the page names none."""
    for name in ("fentanyl", "ketamine", "midazolam", "naloxone", "atropine", "Rapid sequence"):
        assert name.lower() not in V2.lower(), name


def test_the_display_shows_the_written_line_and_the_volume_large():
    assert "d.text" in V2 and "d.spoken" not in V2
    assert "d.volume_ml" in V2 and 'id="volume"' in V2


# The teach page as it is on main before this change (owner: "The teach page does not change").
TEACH = {"static/pocket_teach.html": "28b50e3a951a6834a5f8b59e56282ad4ca523fff73d6f45edd749549763bba00",
         "pocket_teach.py": "92621797d831e587521f0aa83a408cb17281d3ec0b6537428d5de356b27a83c6"}


def test_the_teach_page_does_not_change():
    for name, sha in TEACH.items():
        assert hashlib.sha256((pw._DIR / name).read_bytes()).hexdigest() == sha, name


# ── the API: menu, choices, one talker for voice only ───────────────────────

@needs_checkout
def test_the_menu_is_the_lists_signed_drugs_and_procedures(client, runtime):
    m = client.get("/pocket/menu", headers=TOKEN).json()
    assert [d["drug"] for d in m["drugs"]] == sorted(runtime.bank.signed_drugs)
    assert [p["say"] for p in m["procedures"]] == ["rsi", "failed airway"]
    assert client.get("/pocket/menu").status_code == 401


@needs_checkout
def test_each_answer_carries_pockets_question_and_choices(client):
    r = _say(client, "atropine for organophosphate poisoning im 80 kilos adult").json()
    assert r["asks"] == "one"
    assert [(c["label"], c["say"]) for c in r["choices"]] == [("auto-injector", "auto injector"), ("vial", "vial")]
    r = _say(client, "vial").json()
    assert r["kind"] == "readback" and r["asks"] == "confirm"
    d = _say(client, "confirm").json()
    assert d["kind"] == "dose" and d["asks"] is None and d["choices"] == []
    assert "volume_ml" in d


@needs_checkout
def test_a_voice_talker_does_not_hold_up_taps_or_typing(client, runtime):
    runtime.hearing.next = "magnesium"
    held = client.post("/pocket/hear?session_id=tester-a", content=_wav(),
                       headers={**TOKEN, "Content-Type": "audio/wav"})
    assert held.status_code == 200
    assert _say(client, "fentanyl", "tester-b").status_code == 200          # a tap
    r = client.post("/pocket/hear?session_id=tester-b", content=_wav(),
                    headers={**TOKEN, "Content-Type": "audio/wav"})
    assert r.status_code == 409 and r.json()["detail"] == "busy, try again"  # the talk button as today
    assert client.get("/pocket/status", headers=TOKEN).json()["busy"] is True


@needs_checkout
def test_taps_and_speech_go_through_the_same_session(client, runtime):
    assert _say(client, "fentanyl").json()["kind"] == "ask"
    runtime.hearing.next = "for pain i v eighty kilos adult"
    r = client.post("/pocket/hear?session_id=tester-a", content=_wav(),
                    headers={**TOKEN, "Content-Type": "audio/wav"}).json()
    assert r["kind"] == "readback" and r["text"].startswith("Fentanyl, Pain management")


@needs_checkout
def test_two_testers_tapping_keep_their_own_sessions(client):
    assert _say(client, "fentanyl for pain iv 80 kilos adult", "tester-a").json()["kind"] == "readback"
    assert _say(client, "confirm", "tester-b").json()["text"] == "Nothing to confirm."
    assert _say(client, "confirm", "tester-a").json()["kind"] == "dose"


# ── every signed entry by taps alone, as the typed request ─────────────────

def _reachable():
    if not (CHECKOUT / ".git").exists():
        return []
    sys.path.insert(0, str(CHECKOUT))
    spec = importlib.util.spec_from_file_location("pocket_reach", CHECKOUT / "tests" / "test_ems_reachable.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


REACH = _reachable()
ENTRIES = list(REACH.BANK.entries) if REACH else []


def _lines(logs, sid):
    out = []
    for path in sorted(logs.glob("*.jsonl")) if logs.exists() else ():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if r.get("session_id") == sid:
                out.append(r)
    return out


def _clean(records):
    """A log line as compared: without when, who or the turn id."""
    drop = {"time", "session_id", "turn_id", "timings"}
    out = []
    for r in records:
        r = {k: v for k, v in r.items() if k not in drop}
        if isinstance(r.get("record"), dict):
            r["record"] = {k: v for k, v in r["record"].items() if k != "time"}
        out.append(r)
    return out


def _typed(client, logs, e, sid):
    """The typed request (Pocket's own reachability phrases): (dose answer, kg)."""
    tell = REACH.indications.TELL.get(e["ems_id"])
    for first, more, kg in REACH.phrases(e):
        _say(client, "new patient", sid)
        t = _say(client, first, sid).json()
        if t["kind"] == "ask" and t["text"].startswith("Which one"):
            t = _say(client, tell[1][0] if tell else more, sid).json()
        if t["kind"] != "readback":
            continue
        d = _say(client, "confirm", sid).json()
        rec = [r for r in _lines(logs, sid) if r.get("event") == "dose"]
        if d["kind"] == "dose" and rec and (rec[-1]["record"]["drug"], rec[-1]["record"]["indication"],
                                           rec[-1]["record"]["population"]) == (e["drug"], e["indication"], e["population"]):
            return d, kg
    return None, None


def _tapped(client, e, kg, sid):
    """Taps only: a drug from the menu, the choice that keeps e at each question, the
    patient pad's words, and Yes."""
    menu = client.get("/pocket/menu", headers=TOKEN).json()
    t = _say(client, next(d["say"] for d in menu["drugs"] if d["drug"] == e["drug"]), sid).json()
    for _ in range(8):
        if t["kind"] == "dose":
            return t
        if t["asks"] == "patient":
            say = f"adult {kg:g} kilos" if e["population"] == "adult" else f"child {kg:g} kilos"
        elif t["asks"] == "age":
            say = "1 years" if kg < 10 else "6 years"
        else:
            keep = [c for c in t["choices"] if not c.get("entries") or e["ems_id"] in c["entries"]]
            assert keep, (e["ems_id"], t["text"], t["choices"])
            say = keep[0]["say"]
        t = _say(client, say, sid).json()
    raise AssertionError((e["ems_id"], t["text"]))


@needs_checkout
@pytest.mark.parametrize("e", ENTRIES, ids=lambda e: e["ems_id"])
def test_every_signed_entry_is_reached_by_taps_with_the_typed_answer_and_log_line(client, logs, e):
    typed, kg = _typed(client, logs, e, "typed")
    assert typed is not None, e["ems_id"]
    tapped = _tapped(client, e, kg, "tapped")
    for k in ("kind", "text", "spoken", "volume_ml"):
        assert tapped[k] == typed[k], k
    dose = lambda sid: _clean([r for r in _lines(logs, sid) if r.get("event") == "dose"])[-1:]   # noqa: E731
    confirm = lambda sid: _clean([r for r in _lines(logs, sid) if r.get("event") == "turn"])[-1:]  # noqa: E731
    assert dose("tapped") == dose("typed")           # the dose log line
    assert confirm("tapped") == confirm("typed")     # the turn log line of the dose

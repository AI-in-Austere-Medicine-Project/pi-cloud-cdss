"""The v2.0 Pocket page: sound, and the "How it works" pop-up (owner, 2026-12-06).

A. SOUND
1. Any new action (tap, typed request, talk button) stops the audio that is playing at once.
   Nothing queues.
2. Audio from an older answer that arrives late is not played.
3. The display always shows the latest answer in full.
4. "Repeat" plays the last answer from the start.
5. A mute button on the device face.

B. "HOW IT WORKS" POP-UP: a button in the page header opens a proper dialog (Escape and the
close button close it; keyboard; phone). A three-box strip, then the owner's questions and
answers, with {words}, {entries} and {drugs} filled from the running code, never typed by
hand. Links to the code on GitHub, credits to Vosk (Alpha Cephei) and Piper, and "What does
this page keep?", written from what the page actually logs.
"""
import json
import re
import shutil
import subprocess

import pytest

from tests.test_pocket_web import (CHECKOUT, TOKEN, _say, client, logs, needs_checkout,  # noqa: F401
                                   runtime)
import pocket_web as pw

HTML = pw.PAGE_V2.read_text()
HARNESS = pw._DIR / "tests" / "pocket_v2_harness.js"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def run(scenario):
    out = subprocess.run(["node", str(HARNESS), str(pw.PAGE_V2), scenario], capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


# ── A. sound ────────────────────────────────────────────────────────────────

@needs_node
def test_a_new_action_stops_the_audio_at_once():
    r = run("interrupt")
    assert r["at_tap"][-2:] == [["pause", "First answer."], ["sent", "new patient"]] or \
        r["at_tap"][-2:] == [["sent", "new patient"], ["pause", "First answer."]], r["at_tap"]
    assert ["pause", "First answer."] in r["at_tap"]                  # before the new answer is back
    assert r["playing_now"] == ["First answer.", "New patient."]


@needs_node
def test_the_talk_button_stops_the_audio_at_once():
    r = run("talk")
    assert r["events"][-1] == ["pause", "Playing when talk starts."], r["events"]


@needs_node
def test_an_older_answer_that_arrives_late_is_not_played_or_shown():
    r = run("late")
    assert r["playing_now"] == ["Newer answer."]
    assert r["display"]["main"] == "Newer answer."


@needs_node
def test_repeat_plays_the_last_answer_from_the_start_and_shows_it_whole():
    r = run("repeat")
    dose = "Fentanyl twenty micrograms. Zero point four mils of fifty micrograms per mil."
    assert ["pause", dose] in r["at_tap"]
    plays = [e for e in r["events"] if e[0] == "play"]
    assert plays == [["play", dose, 0], ["play", dose, 0]]
    d = r["display"]
    assert (d["label"], d["volume"]) == ("DOSE", "0.4 mL")
    assert d["main"] + " " + d["detail"] == dose


@needs_node
def test_mute_stops_the_audio_and_plays_nothing_until_unmuted():
    r = run("mute")
    assert (r["pressed"], r["unpressed"]) == ("true", "false")
    assert ["pause", "Before mute."] in r["events"]
    assert r["playing_now"] == ["Before mute.", "After mute."]


@needs_node
def test_the_display_shows_the_latest_answer_in_full():
    r = run("full")
    assert r["display"]["main"] == ("Which indication: Pain management, ACS or STEMI, Constant crush injury "
                                    "over four hours, or Procedural Sedation?")
    assert not re.search(r"\.dmain\s*{[^}]*(overflow:\s*hidden|text-overflow|-webkit-line-clamp)", HTML)


def test_the_mute_button_is_on_the_device_face():
    device = HTML[HTML.index('<section class="device"'):HTML.index('<section class="picker"')]
    assert re.search(r'<button[^>]*id="mute"[^>]*aria-pressed="false"', device)


# ── B. how it works ─────────────────────────────────────────────────────────

def test_a_how_it_works_button_in_the_header_opens_a_proper_dialog():
    header = HTML[HTML.index("<header"):HTML.index("</header>")]
    assert re.search(r'<button[^>]*id="howit"[^>]*>How it works</button>', header)
    assert re.search(r'<dialog[^>]*id="how"[^>]*aria-labelledby="how-title"', HTML)
    assert re.search(r'<button[^>]*id="how-close"', HTML)
    assert ".showModal()" in HTML                    # modal: Escape closes it, focus stays inside
    assert "'close'" in HTML and "$('howit').focus()" in HTML     # focus goes back to the button


def test_the_dialog_fits_a_phone():
    assert re.search(r"dialog#how\s*{[^}]*width:\s*min\(720px,\s*calc\(100vw - 24px\)\)", HTML)
    assert re.search(r"dialog#how\s*{[^}]*max-height:\s*calc\(100dvh - 24px\)", HTML)
    assert re.search(r"\.howbody\s*{[^}]*overflow:\s*auto", HTML)


def test_the_strip():
    strip = re.search(r'<ol class="strip"[^>]*>(.*?)</ol>', HTML, re.S).group(1)
    boxes = [re.sub(r"<[^>]+>", " ", b).split() for b in re.findall(r"<li>(.*?)</li>", strip, re.S)]
    assert [" ".join(b) for b in boxes] == ["Hears Vosk", "Rulebook signed doses, plain code", "Speaks Piper"]


N = '<span data-n="{}">…</span>'
QA = [
    ("What AI does it use?",
     "No chatbot and no language model. Pocket uses two small neural networks, one to hear and one to "
     "speak. Everything in between is ordinary code, so it cannot make up a dose."),
    ("How does it hear me?",
     "With Vosk, an open-source speech recogniser. It can only hear the words on Pocket’s own list: "
     + N.format("words") + " words built from the signed drugs, routes and commands. Anything else comes "
     "back as “Not recognised”."),
    ("Where do the doses come from?",
     "In the 2.0 build, from " + N.format("entries") + " entries for " + N.format("drugs") + " drugs taken "
     "from a published EMS agency medication formulary. Procedure steps come from Joint Trauma System "
     "guidelines. Each entry is signed by a clinician against its source page. Code looks up the entry, "
     "multiplies by weight, applies the maximum, and works out the volume from the vial strength. The same "
     "request always gives the same answer."),
    ("Why does it read the request back?",
     "If it misheard you, the read-back shows it before any dose is given. It waits for “yes”."),
    ("How does it talk?",
     "With Piper, an open-source voice. It reads the finished sentence aloud and adds nothing."),
    ("Does it need the internet?",
     "The device does not. It runs on a board the size of a stick of gum, about $75 in parts. This page "
     "runs the same code on a small server so you can try it in a browser."),
    ("How much power does it use?",
     "About 2 watts at rest and 4.5 watts while answering, measured on one unit. That is less than half an "
     "LED light bulb."),
    ("What is it not?",
     "A research prototype. Not validated for clinical use, and not for patient care."),
]


def _qa():
    body = HTML[HTML.index('<dialog'):HTML.index('</dialog>')]
    return re.findall(r"<h3>(.*?)</h3>\s*((?:<p[^>]*>.*?</p>\s*)+)", body, re.S)


def test_the_questions_and_answers_as_the_owner_wrote_them():
    got = {q: [re.sub(r"\s+", " ", p).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", a, re.S)]
           for q, a in _qa()}
    for q, a in QA:
        assert got[q][0] == a, q
    assert got["Where do the doses come from?"][1] == ("These sources are used for research and testing only. "
                                                       "Not for patient use.")
    assert [q for q, _ in _qa()][:len(QA)] == [q for q, _ in QA]
    assert [q for q, _ in _qa()][len(QA)] == "What does this page keep?"


def test_the_numbers_are_filled_from_the_running_code_never_typed():
    js = HTML[HTML.index("<script>"):]
    for k in ("words", "entries", "drugs"):
        assert f"s.{k}" in js, k
    body = HTML[HTML.index('<dialog'):HTML.index('</dialog>')]
    assert not re.search(r"\b(178|29|56\d)\b", body)


@needs_checkout
def test_status_gives_the_words_entries_and_drugs(client, runtime):
    st = client.get("/pocket/status", headers=TOKEN).json()
    g = json.loads((CHECKOUT / "grammar" / "vosk_grammar.json").read_text())
    assert st["words"] == len([w for w in g["words"] if w != "[unk]"])
    assert st["entries"] == len(runtime.bank.entries) and st["drugs"] == len(runtime.bank.signed_drugs)


def test_links_to_the_code_and_credits():
    body = HTML[HTML.index('<dialog'):HTML.index('</dialog>')]
    hrefs = re.findall(r'<a [^>]*href="([^"]+)"', body)
    assert hrefs == ["https://github.com/AI-in-Austere-Medicine-Project/edgecdss-pocket",
                     "https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss"]
    assert "Vosk" in body and "Alpha Cephei" in body and "Piper" in body
    # Links are the only outside addresses on the page; nothing is loaded from outside.
    assert set(re.findall(r"https?://[^\"'\s<]+", HTML)) == set(hrefs)


# What the page keeps (the answer under "What does this page keep?") is written from these
# log lines. If a line gains or loses a field, this fails, and the answer must be rewritten.
LOGGED = {
    "turn": {"event", "time", "session_id", "turn_id", "input", "heard", "decoder", "text", "parse",
             "answer", "timings", "pocket_commit", "bank_version", "product"},
    "dose": {"event", "time", "session_id", "pocket_commit", "bank_version", "record", "product"},
    "dose.record": {"volume_ml", "concentration_mg_ml", "diluted", "dose", "time", "drug", "indication",
                    "route", "population", "weight_kg", "stated", "bank_version", "bank_hash"},
    "timing": {"event", "time", "session_id", "turn_id", "release_to_response_ms",
               "release_to_first_audio_ms", "input", "product"},
}


@needs_checkout
def test_what_the_page_keeps_is_what_it_logs(client, logs):
    _say(client, "fentanyl for pain iv 80 kilos adult")
    _say(client, "confirm")
    client.post("/pocket/timing", json={"session_id": "tester-a", "turn_id": "x", "release_to_response_ms": 5},
                headers=TOKEN)
    seen = {}
    for f in logs.glob("*.jsonl"):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            seen.setdefault(r["event"], set()).update(r)
            if r["event"] == "dose":
                seen.setdefault("dose.record", set()).update(r["record"])
    for k, fields in LOGGED.items():
        assert seen[k] == fields, k
    keep = [p for q, p in _qa() if q == "What does this page keep?"][0]
    assert re.sub(r"\s+", " ", re.sub(r"</?p[^>]*>", "", keep)).strip() == KEEP


# The answer, with the owner's wording for the server log, cookies and the folder (2026-12-06).
KEEP = ("For each request: the time, a random session number made by this browser tab, whether it was typed, "
        "tapped or heard, the words typed, tapped or heard, what Pocket read in them, its answer, and how long "
        "each step took, including how long the answer took to reach you. For each dose: the drug, use, route, "
        "adult or child, weight, dose and volume. If you mark an answer clinically appropriate or flag it, that "
        "mark and anything you write with it. The recording of your voice is not kept: it is turned into words "
        "and dropped. There is no name or account. No cookies. The page keeps your access token in this browser "
        "tab until you close it. The web server may also record the time and the network address of each "
        "request. These records are used to test and improve Pocket. Pocket’s logs are stored in their own "
        "folder on the server. Do not enter real patient details.")

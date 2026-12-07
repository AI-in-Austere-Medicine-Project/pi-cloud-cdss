"""The v2.0 Pocket page: sound, and the "How it works" pop-up (owner, 2026-12-06).

A. SOUND
1. Any new action (tap, typed request, talk button) stops the audio that is playing at once.
   Nothing queues.
2. Audio from an older answer that arrives late is not played.
3. The display always shows the latest answer in full.
4. "Repeat" plays the last answer from the start.
5. A mute button on the device face.

B. "HOW IT WORKS" POP-UP: a button in the page header opens a proper dialog (Escape and the
close button close it; keyboard; phone). The three-box strip, then the owner's short version
(2026-12-06, second ruling), with {words}, {entries} and {drugs} filled from the running code,
never typed by hand; "What this page keeps" in two short lines, written from what the page
logs; one link, to the AI in Austere Medicine Project site.

C. THE DEVICE'S BUTTONS (owner, 2026-12-06): no Why button; the row is Repeat and New patient.
Yes and No keep their styling and take their labels from Pocket's current question: Confirm
and Cancel at a read-back, Yes and No at a yes-or-no question; each sends the word on its label.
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
# The short version (owner, 2026-12-06), heading and answer, in order.
QA = [
    ("AI", "No chatbot. Two small neural networks: one hears, one speaks. Plain code does the rest, so it "
           "cannot invent a dose."),
    ("Hearing", "Vosk. It hears only Pocket’s own " + N.format("words") + " words. Anything else is "
                "“Not recognised”."),
    ("Doses", N.format("entries") + " entries for " + N.format("drugs") + " drugs from a published EMS "
              "formulary. Procedure steps from Joint Trauma System guidelines. Each is signed by a clinician "
              "against its source page. Same request, same answer."),
    ("Read-back", "Pocket repeats the request and waits for “confirm”. A mishearing shows before any dose."),
    ("Voice", "Piper. It reads the finished line and adds nothing."),
    ("Offline", "The device needs no internet. About $75 in parts. This page runs the same code on a small "
                "server."),
    ("Power", "About 2 W at rest and 4.5 W answering, measured on one unit. Under half an LED bulb."),
    ("Other lists", "The same board could be flashed with a different signed list: wilderness medicine, "
                    "prolonged field care, a ship’s medical chest, or a clinic formulary."),
    ("What this page keeps", None),
    ("More", '<a href="https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/">AI in Austere '
             'Medicine Project</a>. Hearing by Vosk (Alpha Cephei). Voice by Piper.'),
]
SITE = "https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/"


def _body():
    return HTML[HTML.index('<dialog'):HTML.index('</dialog>')]


def _qa():
    return re.findall(r"<h3>(.*?)</h3>\s*((?:<p[^>]*>.*?</p>\s*)+)", _body(), re.S)


def _paras(a):
    return [re.sub(r"\s+", " ", p).strip() for p in re.findall(r"<p[^>]*>(.*?)</p>", a, re.S)]


def test_the_title_and_the_line_under_it():
    body = _body()
    assert re.search(r'<h2 id="how-title">How Pocket works</h2>', body)
    assert re.search(r'<p class="lede">Proof of concept\. Research only, not for patient care\.</p>', body)


def test_the_short_version_as_the_owner_wrote_it():
    got = _qa()
    assert [q for q, _ in got] == [q for q, _ in QA]
    for (q, a), (_, want) in zip(got, QA):
        if want is not None:
            assert _paras(a) == [want], q


def test_the_strip_comes_first():
    body = _body()
    assert body.index('<ol class="strip"') < body.index("<h3>")


def test_the_numbers_are_filled_from_the_running_code_never_typed():
    js = HTML[HTML.index("<script>"):]
    for k in ("words", "entries", "drugs"):
        assert f"s.{k}" in js, k
    assert not re.search(r"\b(178|29|56\d)\b", _body())


def test_one_link_to_the_project_site_and_credits():
    body = _body()
    assert re.findall(r'<a [^>]*href="([^"]+)"', body) == [SITE]
    assert "github.com" not in HTML
    assert set(re.findall(r"https?://[^\"'\s<]+", HTML)) == {SITE}


@needs_checkout
def test_status_gives_the_words_entries_and_drugs(client, runtime):
    st = client.get("/pocket/status", headers=TOKEN).json()
    g = json.loads((CHECKOUT / "grammar" / "vosk_grammar.json").read_text())
    assert st["words"] == len([w for w in g["words"] if w != "[unk]"])
    assert st["entries"] == len(runtime.bank.entries) and st["drugs"] == len(runtime.bank.signed_drugs)


# What the page keeps (under "What this page keeps") is written from these
# log lines. If a line gains or loses a field, this fails, and the answer must be rewritten.
LOGGED = {
    "turn": {"event", "time", "session_id", "turn_id", "input", "heard", "decoder", "text", "parse",
             "answer", "timings", "pocket_commit", "bank_version", "product",
             "example"},       # which example was tapped, or null (owner, 2026-12-07)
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
    keep = [a for q, a in _qa() if q == "What this page keeps"][0]
    assert _paras(keep) == KEEP


# The approved facts (owner, 2026-12-06), cut to two short lines; "Used to test and improve
# Pocket." added to the Kept line (owner).
KEEP = [
    "Kept: each request’s words, Pocket’s answer and timings; each dose’s drug, use, route, patient and "
    "amount; any mark or comment you add. Pocket’s logs are stored in their own folder on the server. "
    "Used to test and improve Pocket.",
    "Not kept: your voice, name or account. No cookies: your access token stays in this tab until you close "
    "it. The web server may also record each request’s time and network address.",
]


# ── C. the device's buttons ─────────────────────────────────────────────────

def _device():
    return HTML[HTML.index('<section class="device"'):HTML.index('<section class="picker"')]


def test_no_why_button_and_the_row_is_repeat_and_new_patient():
    d = _device()
    assert 'id="why"' not in HTML and ">Why<" not in d
    row = re.search(r'<div class="two">(.*?)</div>', d, re.S).group(1)
    assert re.findall(r"<button[^>]*>(.*?)</button>", row) == ["Repeat", "New patient"]
    assert re.search(r"\.two\s*{[^}]*grid-template-columns:\s*repeat\(2, 1fr\)", HTML)


def test_confirm_and_cancel_keep_the_light_and_dark_styling():
    d = _device()
    assert re.search(r'<button id="confirm" class="yes" type="button">Confirm</button>', d)
    assert re.search(r'<button id="cancel" class="no" type="button">Cancel</button>', d)
    assert re.search(r"\.yes\s*{[^}]*background:\s*#cfeadd;[^}]*color:\s*#0b3d2c", HTML)
    assert re.search(r"\.no\s*{[^}]*background:\s*#2c343b;[^}]*border:\s*2px solid #7d8a84", HTML)


@needs_node
def test_the_two_buttons_take_their_labels_from_pockets_question_and_send_the_label():
    """Owner, 2026-12-06: "Confirm" and "Cancel" at a read-back, "Yes" and "No" at a
    yes-or-no question (failed airway), and each sends the word on its label."""
    r = run("buttons")
    assert r["labels"] == [["start", ["Confirm", "Cancel"]], ["readback", ["Confirm", "Cancel"]],
                           ["yes_no", ["Yes", "No"]], ["step", ["Confirm", "Cancel"]]]
    sent = [e[1] for e in r["events"] if e[0] == "sent"]
    assert sent == ["fentanyl", "confirm", "failed airway", "yes", "failed airway", "no", "fentanyl", "cancel"]

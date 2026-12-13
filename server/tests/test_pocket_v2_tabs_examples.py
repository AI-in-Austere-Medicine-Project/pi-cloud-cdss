"""The v2.0 Pocket page: tabs, examples, the "Try saying" hint and Help (owner, 2026-12-07).

1. TABS on the picker: Drugs, Procedures, Examples, Help. Navigation only: they switch the
   picker's view and send nothing to Pocket, so no long list is read aloud. They wrap on a
   phone.
2. EXAMPLES: one-tap requests that show how Pocket understands ordinary speech, each shown
   as the words you would say, with one short line on what it shows. Tapping one starts a
   new patient, puts the words in the type box and sends them. It never confirms for the
   tester: a read-back waits for Confirm.
3. Rules for the examples: a test runs each against the pinned Pocket and checks the outcome
   it promises (a read-back, a question, a hold, or step one of a procedure); every word is
   in the hearing list, so each also works spoken; example turns are marked in the log.
   Changed from the owner's list (nearest that passes both checks):
     b. "versed for seizure, I M, eighty kilos" -> "... I V ...": heard, "I M" asks "IM or IN?"
        first (a pair Pocket's hearing confuses), so it did not reach the read-back spoken.
     d. "morphine" -> "ketamine for fever": morphine is not in the hearing list (it is not in
        the EMS formulary), so it cannot be said to Pocket. Ketamine for fever is a drug
        Pocket knows, for a use with no signed dose: Pocket holds.
   c. "narcan for overdose, adult" is kept: it asks "Which route?", typed and spoken. The
      "Which one?" form ("narcan for overdose, I N, adult") asks "IM or IN?" first when heard.
4. "Try saying": when Pocket is ready, one example phrase under the talk button, rotating
   through the same examples.
5. HELP: Pocket's own help text from pocket_portal (API 3, Pocket #80), so it matches the
   spoken help; "Read it aloud"; "What can I say?" sends those words and shows Pocket's answer
   for its current state.
6. Unchanged: the notice, the marks, logging, Confirm and Cancel, mute, "How it works",
   keyboard access and the teach page (their own tests stay as they are).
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

HELP_TEXT = "a9eb7f6ebfc0a1ea2c89278b50e71bd8fbf95339"   # Pocket main after #80 merged (pocket_portal.help_text, API 3)


def run(scenario):
    out = subprocess.run(["node", str(HARNESS), str(pw.PAGE_V2), scenario], capture_output=True,
                         text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def _example(client, ex_id, sid="tester-a"):
    say = {e["id"]: e["say"] for e in pw.V2_EXAMPLES}[ex_id]
    return client.post("/pocket/say", json={"session_id": sid, "text": say, "example": ex_id}, headers=TOKEN)


def _turns(logs):
    return [json.loads(line) for f in sorted(logs.glob("pocket_turns_*.jsonl"))
            for line in f.read_text().splitlines() if json.loads(line)["event"] == "turn"]


# ── the pin: Pocket's help as text (API 3) ──────────────────────────────────

def test_the_pin_is_pockets_help_text_superseded():
    """Superseded by Pocket main after #78 (a hold names no alternative, test_pocket_web);
    #80 (help_text) is in its history. The interface is API 4 since the v6 beta's router (Pocket #91)."""
    assert pw.PIN["commit"] != HELP_TEXT
    assert pw.POCKET_API == 4


# ── the examples ────────────────────────────────────────────────────────────

# The words exactly as you would say them, and what each promises.
WORDS = [
    ("whole", "ketamine for pain, I V, eighty kilos", "readback"),
    ("everyday", "versed for seizure, I V, eighty kilos", "readback"),
    ("asks", "narcan for overdose, adult", "question"),
    ("refuses", "ketamine for fever", "hold"),
    ("procedure", "R S I, eighty kilos", "step one"),
]


def test_the_examples_are_these_five_in_this_order():
    assert [(e["id"], e["say"], e["expect"]) for e in pw.V2_EXAMPLES] == WORDS


def test_each_example_has_one_short_line_on_what_it_shows():
    for e in pw.V2_EXAMPLES:
        assert e["shows"] and len(e["shows"]) <= 90 and "\n" not in e["shows"], e["id"]
    shows = {e["id"]: e["shows"] for e in pw.V2_EXAMPLES}
    assert "Anticonvulsant" in shows["everyday"] and "brand" in shows["everyday"]


def _outcome(r):
    if r["kind"] == "readback" and r["asks"] == "confirm":
        return "readback"
    if r["kind"] == "ask" and r["asks"]:
        return "question"
    if r["kind"] == "hold":
        return "hold"
    if r["kind"] == "step" and "Step one of" in r["text"]:
        return "step one"
    return f"{r['kind']} {r['asks']}: {r['text']}"


@needs_checkout
@pytest.mark.parametrize("ex_id,say,expect", WORDS)
def test_each_example_gives_what_it_promises_on_the_pinned_pocket(client, ex_id, say, expect):
    r = _example(client, ex_id).json()
    assert _outcome(r) == expect, r["text"]


@needs_checkout
@pytest.mark.parametrize("ex_id,say,expect", WORDS)
def test_each_example_gives_the_same_when_heard(client, runtime, ex_id, say, expect):
    """Heard text, as Vosk gives it (lower case, no commas): a pair Pocket's hearing confuses
    asks first, so an example that would ask "X or Y?" spoken fails here."""
    runtime.hearing.next = re.sub(r"[^a-z ]", "", say.lower())
    r = client.post("/pocket/hear?session_id=tester-h", content=_wav(),
                    headers={**TOKEN, "Content-Type": "audio/wav"}).json()
    assert _outcome(r) == expect, r["text"]


@needs_checkout
def test_every_word_of_every_example_is_in_the_hearing_list():
    words = set(json.loads(pw.portal().grammar_file().read_text())["words"]) - {"[unk]"}
    for e in pw.V2_EXAMPLES:
        said = re.findall(r"[a-z']+", e["say"].lower())
        assert said and all(w in words for w in said), (e["say"], [w for w in said if w not in words])


@needs_checkout
def test_the_examples_are_served_with_the_token(client):
    r = client.get("/pocket/examples", headers=TOKEN)
    assert r.json() == [{"id": e["id"], "say": e["say"], "shows": e["shows"]} for e in pw.V2_EXAMPLES]
    assert client.get("/pocket/examples").status_code == 401


@needs_checkout
def test_an_example_starts_a_new_patient(client):
    assert _say(client, "fentanyl for pain iv twenty kilos").json()["kind"] == "readback"   # a child, waiting
    r = _example(client, "asks").json()
    assert r["asks"] == "route"
    r = _say(client, "i v").json()
    assert r["text"] == "Naloxone, Opiate overdose, IV, adult. Confirm?"           # not the child's twenty kilos


@needs_checkout
def test_an_example_never_confirms(client, logs):
    r = _example(client, "whole").json()
    assert r["kind"] == "readback"
    assert _say(client, "what can i say").json()["text"] == "Say confirm, cancel, repeat, or why."
    lines = [json.loads(x) for f in logs.glob("*.jsonl") for x in f.read_text().splitlines()]
    assert not [x for x in lines if x["event"] == "dose"]
    assert _say(client, "confirm").json()["kind"] == "dose"                          # the tester's Confirm


@needs_checkout
def test_example_turns_are_marked_in_the_log(client, logs):
    _say(client, "fentanyl")
    _example(client, "refuses")
    t = _turns(logs)
    assert [(x["text"], x["example"]) for x in t] == [("fentanyl", None), ("ketamine for fever", "refuses")]
    assert t[1]["input"] == "typed"


@needs_checkout
def test_a_mark_on_an_example_answer_says_it_was_an_example(client, logs):
    turn_id = _example(client, "whole").json()["turn_id"]
    client.post("/pocket/feedback", json={"session_id": "tester-a", "turn_id": turn_id,
                                          "feedback_type": "appropriate"}, headers=TOKEN)
    fb = [json.loads(x) for x in (logs / pw.FEEDBACK_FILE).read_text().splitlines()]
    assert fb[-1]["example"] == "whole"


@needs_checkout
def test_only_a_listed_example_is_accepted(client):
    r = client.post("/pocket/say", json={"session_id": "tester-a", "text": "fentanyl", "example": "mine"},
                    headers=TOKEN)
    assert r.status_code == 422


# ── Help: Pocket's own text ─────────────────────────────────────────────────

@needs_checkout
def test_help_is_pockets_own_text(client):
    h = client.get("/pocket/help", headers=TOKEN).json()
    assert h == pw.portal().help_text()
    assert h["written"].startswith("Pocket gives signed drug doses and procedure steps by voice.")
    assert client.get("/pocket/help").status_code == 401


@needs_checkout
def test_help_matches_what_pocket_shows_for_help(client):
    h = client.get("/pocket/help", headers=TOKEN).json()
    assert _say(client, "help").json()["text"] == h["written"]


@needs_checkout
def test_read_it_aloud_is_the_spoken_help_and_sends_nothing_to_pocket(client, runtime, logs):
    _say(client, "fentanyl for pain iv eighty kilos")                     # a read-back waiting
    a = client.get("/pocket/help/audio", headers=TOKEN)
    assert a.status_code == 200 and a.headers["content-type"] == "audio/wav"
    assert a.content == b"RIFF-fake-" + runtime.portal_help["spoken"].encode()[:20]
    assert client.get("/pocket/help/audio").status_code == 401
    assert len(_turns(logs)) == 1                                         # nothing logged, nothing said
    assert _say(client, "confirm").json()["kind"] == "dose"               # the read-back still waits


# ── the page ────────────────────────────────────────────────────────────────

TABS = [("drugs", "Drugs"), ("procs", "Procedures"), ("examples", "Examples"), ("help", "Help")]


def test_the_picker_has_four_tabs_in_a_tablist():
    picker = HTML[HTML.index('<section class="picker"'):]
    tl = re.search(r'<div[^>]*role="tablist"[^>]*>(.*?)</div>', picker, re.S)
    assert tl
    tabs = re.findall(r'<button id="tab-(\w+)" role="tab"[^>]*aria-controls="panel-\1"[^>]*>(.*?)</button>',
                      tl.group(1))
    assert tabs == TABS
    for key, _ in TABS:
        assert re.search(rf'<div id="panel-{key}" role="tabpanel" aria-labelledby="tab-{key}"', picker), key


def test_the_tabs_wrap_on_a_phone():
    assert re.search(r"\.tabs\s*{[^}]*display:\s*flex;[^}]*flex-wrap:\s*wrap", HTML)


def test_the_try_saying_hint_sits_under_the_talk_button():
    talk = HTML[HTML.index('<div class="talkwrap">'):HTML.index('<div class="talknote"')]
    assert 'id="tryhint"' in talk


def test_the_help_tab_has_its_two_buttons_and_no_help_typed_by_hand():
    panel = HTML[HTML.index('<div id="panel-help"'):]
    assert re.search(r'<button id="help-aloud"[^>]*>Read it aloud</button>', panel)
    assert re.search(r'<button id="help-cansay"[^>]*>What can I say\?</button>', panel)
    assert "Pocket gives signed drug doses" not in HTML                    # from pocket_portal
    assert "/pocket/help" in HTML and "/pocket/examples" in HTML


@needs_node
def test_tabs_switch_the_view_and_send_nothing():
    r = run("tabs")
    assert not [e for e in r["events"] if e[0] == "sent"]
    assert r["views"] == [["drugs", "drugs"], ["procs", "procs"], ["examples", "examples"], ["help", "help"],
                          ["drugs", "drugs"]]
    assert r["selected"] == ["false", "false", "false", "true"]           # Help last chosen by arrow keys


@needs_node
def test_tapping_an_example_shows_its_words_and_sends_them_marked():
    r = run("example")
    assert r["typed"] == "ketamine for pain, I V, eighty kilos"
    assert r["bodies"] == [{"session_id": "pw-test", "text": "ketamine for pain, I V, eighty kilos",
                            "example": "whole"}]
    assert r["display"]["label"] == "READ-BACK"
    assert r["logged"] == "Example: ketamine for pain, I V, eighty kilos"


@needs_node
def test_an_example_never_confirms_for_the_tester():
    r = run("example")
    assert [e[1] for e in r["events"] if e[0] == "sent"] == ["ketamine for pain, I V, eighty kilos"]


@needs_node
def test_try_saying_shows_when_ready_and_rotates_through_the_examples():
    r = run("hint")
    assert r["hints"] == [
        ["ready", 'Try “ketamine for pain, I V, eighty kilos”'],
        ["readback", ""],
        ["dose", 'Try “versed for seizure, I V, eighty kilos”'],
        ["listening", ""],
        ["ready again", 'Try “narcan for overdose, adult”'],
    ]


@needs_node
def test_help_shows_pockets_text_reads_it_aloud_and_asks_what_can_i_say():
    r = run("help")
    assert r["help_text"] == "Pocket's help, as written."
    assert ["play", "help-audio", 0] in r["events"]
    assert [e[1] for e in r["events"] if e[0] == "sent"] == ["fentanyl", "what can i say"]   # a read-back waiting
    assert r["cansay"] == "Say confirm, cancel, repeat, or why."
    assert r["view"] == "help"


@needs_node
def test_read_it_aloud_respects_mute():
    r = run("help-muted")
    assert not [e for e in r["events"] if e[0] == "play"]


def _wav(seconds=0.5):
    from tests.test_pocket_web import _wav as w
    return w(seconds)

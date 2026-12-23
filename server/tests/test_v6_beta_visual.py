"""v6-beta only, visual (owner, live session 2026-12-14): the hold line once, a card's lines with its sources
behind a drop-down, and an open procedure's steps on screen."""
from __future__ import annotations

import pytest

import v6_beta as beta
from test_v6_beta import API, ask, client, needs_pocket, notes  # noqa: F401  (fixtures)


def test_the_hold_line_prints_once():
    assert "a.screen.note!==(a.written||a.spoken)" in beta.PAGE


def test_a_card_answer_shows_its_lines_not_its_written_form_and_sources_go_behind_a_drop_down():
    page = beta.PAGE
    assert 'el("summary","src","Sources")' in page
    assert "cardExtra(a)" in page                      # only what is not the card's own lines and sources


@needs_pocket
def test_sources_and_signing_notes_are_never_spoken(client):
    a = ask(client, "anaphylaxis, can't breathe, swollen lips")
    assert a["lines"] and "Source" not in a["spoken"] and "EMS-0" not in a["spoken"], a["spoken"]


@needs_pocket
def test_an_open_procedure_sends_all_its_steps_with_the_current_one_and_dose_taps(client):
    a = ask(client, "80 kg male, need RSI")
    p = a["procedure"]
    assert p["title"] == "rapid sequence intubation" and len(p["steps"]) == 11 and p["current"] == 0
    taps = {t["drug"] for s in p["steps"] for t in s["taps"]}
    assert taps == {"ketamine", "rocuronium"}, taps
    b = ask(client, "next")
    assert b["procedure"]["current"] == 1
    assert "a.procedure" in beta.PAGE and 'el("ol","steps")' in beta.PAGE


@needs_pocket
def test_no_procedure_open_sends_none(client):
    assert ask(client, "what do we have for burn pain")["procedure"] is None


def test_the_page_script_parses(tmp_path):
    import re
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node to check the script")
    js = tmp_path / "page.js"
    js.write_text(re.search(r"<script>(.*)</script>", beta.PAGE, re.S).group(1))
    r = subprocess.run([node, "--check", str(js)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ── a card line whose source is not JTS or SMOG says so under it, with no tap on Sources (owner, 2026-12-23) ──
AHA = "Child's rate: American Heart Association 2025, Pediatric Basic Life Support, section 6.2. Not JTS or SMOG."


def _shown(lines):
    """What the page draws for a card with these lines, from its own script: [(tag, class, text)] outside any drop-down."""
    import json
    import re
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node to run the script")
    script = re.search(r"<script>(.*)</script>", beta.PAGE, re.S).group(1)
    part = script[script.index("  let last=null;\n  for(const ln of a.lines)"):script.index("  if(a.procedure){")]
    js = """const HEAD={}, run=()=>0;
function el(t,c,x){return {t,c,x,kids:[],append(...k){this.kids.push(...k)}};}
const box=el("div"), a={lines:%s};
%s
console.log(JSON.stringify(box.kids.filter(k=>k.t!=="details").map(k=>[k.t,k.c||"",k.x||""])));""" % (json.dumps(lines), part)
    return json.loads(subprocess.run([node, "-e", js], capture_output=True, text=True, check=True).stdout)


def test_not_jts_or_smog_is_under_its_own_card_line():
    lines = [{"section": "do_this", "text": "Give oxygen.", "sources": ["SMOG, p.13"]},
             {"section": "do_this", "text": "Child: one breath.", "sources": ["ID39, p.20", AHA]},
             {"section": "do_this", "text": "Recheck the pulse.", "sources": ["ID64, p.7"]}]
    shown = [x for t, c, x in _shown(lines) if c != "head"]
    assert shown == ["Give oxygen.", "Child: one breath.", AHA, "Recheck the pulse."]

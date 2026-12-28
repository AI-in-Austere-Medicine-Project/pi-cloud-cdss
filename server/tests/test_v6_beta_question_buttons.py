"""v6-beta only: every question's buttons, drawn and pressed by the page's own script (owner, 2026-12-28). The DOM is a stand-in, so this is
not a browser: it checks the words shown, the buttons under them, what each one sends, and that the server answers it."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

import v6_beta as beta
import v6_questions
from test_v6_beta import API, ask, client, needs_pocket, notes  # noqa: F401  (fixtures)

DOM = """
function E(t){return {t,className:"",text:"",kids:[],style:{},classList:{add(){},remove(){}},append(...k){this.kids.push(...k)},prepend(...k){this.kids.unshift(...k)},
 set textContent(v){this.text=v;this.kids=[]},get textContent(){return this.text},querySelectorAll(){return []},insertBefore(){}}}
const byId={}, document={createElement:E,getElementById:i=>byId[i]=byId[i]||E("div"),querySelectorAll:()=>[]};
const localStorage={getItem:()=>"sid",setItem(){}}, fetch=()=>new Promise(()=>{});
"""
READ = """
const sent=[]; run=(path,body)=>sent.push([path,body]);
show(%s);
const flat=[]; (function walk(n,shut){if(typeof n==="string")return;shut=shut||n.t==="details";
 let send=null; if(n.t==="button"&&n.onclick&&!["Hear it","Save note"].includes(n.text)){sent.length=0;n.onclick();send=sent[0]||null;}
 if(!shut||send)flat.push([n.t,n.className,n.text||"",send]); n.kids.forEach(k=>walk(k,shut));})(byId.out,false);
console.log(JSON.stringify(flat));
"""


def shown(a):
    node = shutil.which("node")
    if node is None:
        pytest.skip("no node to run the script")
    script = re.search(r"<script>(.*)</script>", beta.PAGE, re.S).group(1)
    r = subprocess.run([node, "-e", DOM + script + READ % json.dumps(a)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    return json.loads(r.stdout)


def question_buttons(a):
    """[(label, words sent)], in the page's order, for the buttons that answer a question."""
    return [(x, send[1]["text"]) for t, c, x, send in shown(a) if t == "button" and send and send[0] == "/ask"]


LIST = [("he's bleeding", "bleeding_heavy"), ("bleeding bad", "bleeding_place")]
OTHERS = [(("not breathing",), "Does the patient have a pulse? Say yes or no.", ["Yes", "No"]),
          (("she gave birth, no pulse",), "Mother or baby?", ["Mother", "Baby"]),
          (("80 kg, broken leg", "got another guy here"), "New patient?", ["Yes", "No"]),
          (("norepi drip, pressure 80/50",), "Adult? Say adult, or give the age or the weight.", ["Adult", "Child"])]


@needs_pocket
@pytest.mark.parametrize("said,qid", LIST)
def test_the_signed_lists_buttons_are_right_under_its_words(client, said, qid):
    a = ask(client, said)
    q = v6_questions.get(qid)
    rows = shown(a)
    at = next(i for i, r in enumerate(rows) if r[1] == "spoken")
    assert rows[at][2].endswith(q["words"]), rows[at]
    want = [x["button"] for x in q["answers"]]
    assert [r[2] for r in rows[at + 1:] if r[0] == "button"][:len(want)] == want
    assert [r[0] for r in rows[at + 1:at + 2 + len(want)]] == ["div"] + ["button"] * len(want)      # nothing between
    assert question_buttons(a) == [(w, w) for w in want]                                          # and none twice


@needs_pocket
@pytest.mark.parametrize("said,qid,n", [(s, q, n) for s, q in LIST for n in range(len(v6_questions.get(q)["answers"]))])
def test_each_button_opens_what_was_signed(client, said, qid, n):
    ask(client, "new patient")
    label, sends = question_buttons(ask(client, said))[n]
    a, opens = ask(client, sends), v6_questions.get(qid)["answers"][n]["opens"]
    if "cards" in opens:
        assert a["card_ids"] == opens["cards"] and not a["ask"], (label, a["card_ids"])
    elif "say" in opens:
        assert a["spoken"] == opens["say"], (label, a["spoken"])
    elif "ask" in opens:
        assert a["ask"]["id"] == opens["ask"], (label, a["ask"])
    else:
        assert not a["ask"] and not a["card_ids"], (label, a["spoken"])


@needs_pocket
@pytest.mark.parametrize("turns,words,labels", OTHERS, ids=[o[1][:14] for o in OTHERS])
def test_the_other_questions_have_theirs(client, turns, words, labels):
    for n, label in enumerate(labels):
        ask(client, "new patient")
        for t in turns:
            a = ask(client, t)
        assert a["spoken"].endswith(words), a["spoken"]
        got = question_buttons(a)
        assert [x for x, _ in got] == labels, got
        b = ask(client, got[n][1])
        assert not b["spoken"].endswith(words), (label, b["spoken"])

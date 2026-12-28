#!/usr/bin/env python3
"""The v6 beta portal, on the owner's Mac (owner, 2026-12-13; V6_PLAN.md section 16, build step 4).

"The beta portal on the Mac, reachable from my phone and laptop on my home network, not public. A note box
on every answer that saves my notes to a findings list."

- Home network only. It listens on the Mac's own address or its home-network address (10/8, 172.16/12,
  192.168/16), never on every address and never on a public one, and it answers only requests that come
  from those addresses.
- One conversation per device (phone, laptop), each the whole v6 pipeline: rule 0 and the vent cards,
  routing rules 1 to 5, Pocket, the model lane (MedGemma 2 26B on this Mac) and the patient record.
- Every answer has a note box. A note is saved with the question, what was said and shown, the label and
  the record, to the findings list: ~/edgecdss-v6-beta/findings.jsonl (V6_BETA_HOME), shown at /findings.
  They are carried into docs/V6_BETA_FINDINGS.md by PR.
- Nothing leaves this Mac: the model runs here (llama-server on 127.0.0.1), the page loads nothing from
  outside, and the model's own text is never sent to the page (only the checked summary).

    python server/tools/v6_beta.py                 # then open the printed address on the phone or laptop

Its files live in ~/edgecdss-v6-beta: the guideline index copy (chromadb/), the pinned Pocket and its voice
(pocket/, from `POCKET_HOME=~/edgecdss-v6-beta/pocket python server/tools/install_pocket.py --models`), the
findings list, and the model's log. Pinned by tests/test_v6_beta.py.
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime
import ipaddress
import re
import json
import os
import pathlib
import subprocess
import sys
import threading
import uuid
from typing import Callable, Optional

SERVER = pathlib.Path(__file__).resolve().parents[1]
for _p in (SERVER, SERVER / "tools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field, field_validator  # noqa: E402

DEFAULT_PORT = 8767
MAX_SESSIONS = 8
PUBLIC_MAX_SESSIONS = 50     # the public setting keeps more conversations (owner, #370, 2026-12-19)
MAX_ANSWERS = 200            # per session, kept for notes
_HOME_NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
_TAILNET = ipaddress.ip_network("100.64.0.0/10")      # Tailscale's addresses (the public setting, owner 2026-12-19)
BANNER = "Research beta. Not for clinical use."        # shown only with the public setting on (owner, 2026-12-19)
LOGGED = "Questions are logged for research. Do not enter names or other patient identifiers."   # its second line (#370)


def beta_home() -> pathlib.Path:
    return pathlib.Path(os.environ.get("V6_BETA_HOME") or pathlib.Path.home() / "edgecdss-v6-beta")


def notes_file() -> pathlib.Path:
    return beta_home() / "findings.jsonl"


def _home_address(host: str) -> bool:
    """The Mac itself or the home network: IPv4 loopback or a private range. Not every address
    (0.0.0.0), not link-local, not carrier-grade NAT, not public, not a name."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if ip.version != 4:
        return False
    return ip.is_loopback or any(ip in n for n in _HOME_NETS)


def _tailnet_address(host: str) -> bool:
    """A Tailscale address (100.64.0.0/10), IPv4."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.version == 4 and ip in _TAILNET


def _public_client(host: str) -> bool:
    """The public setting answers the tailnet (the Jetson's tunnel reaches it there) and the Mac itself."""
    return _tailnet_address(host) or host == "127.0.0.1"


def check_host(host: str, public: bool = False) -> str:
    if public:
        if not _tailnet_address(host):
            raise SystemExit(f"v6 beta: refused to listen on {host!r}: the public setting listens on the Mac's "
                             "Tailscale address only.")
        return host
    if not _home_address(host):
        raise SystemExit(f"v6 beta: refused to listen on {host!r}: the Mac's own or home-network address only.")
    return host


class NoModel:
    """The public setting's model: never called (owner, 2026-12-19). The summary is off, so the lane never asks."""
    def __call__(self, messages):
        raise AssertionError("the model is never called with the public setting on")


def public_check() -> None:
    """The public setting refuses to start with a Reference pack (WMS: home beta only) or the model's summary on."""
    import v6_lane
    import v6_packs
    try:
        v6_packs.served_packs(public=True)
    except ValueError as e:
        raise SystemExit(f"v6 beta, public: {e}")
    if v6_lane.beta_summary() != "off":
        raise SystemExit("v6 beta, public: the model's summary must be off (EDGECDSS_SUMMARY=off)")


def lan_address() -> Optional[str]:
    """This Mac's home-network address (Wi-Fi or Ethernet), or None."""
    for iface in ("en0", "en1"):
        try:
            got = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            continue
        ip = got.stdout.strip()
        if ip and _home_address(ip):
            return ip
    return None


# ── requests ─────────────────────────────────────────────────────────────────

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GuidelineIn(_Strict):
    pack: str = Field(max_length=20)
    title: str = Field(max_length=300)


class AskIn(_Strict):
    text: str = Field(max_length=2000)

    @field_validator("text")
    @classmethod
    def _words(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("empty turn")
        return v.strip()


class TapIn(_Strict):
    drug: str = Field(max_length=100)
    use: str = Field(max_length=300)
    route: Optional[str] = Field(default=None, max_length=10)     # a card line's stated route (2026-12-14)


class NoteIn(_Strict):
    answer_id: str = Field(max_length=64)
    note: str = Field(max_length=5000)

    @field_validator("note")
    @classmethod
    def _words(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("empty note")
        return v.strip()


# ── an answer, for the page ──────────────────────────────────────────────────

def lane_blood_line(screen) -> Optional[str]:
    import v6_lane
    blood = getattr(screen, "blood", None) or []
    return v6_lane.BLOOD_LINE.format(names=", ".join(blood)) if blood else None


def screen_json(screen) -> Optional[dict]:
    if screen is None:
        return None
    return {"findings": [{"guideline": f.guideline, "page": f.page, "text": f.text, "label": getattr(f, "label", "Protocol"),
                          "link": getattr(f, "link", None),
                          "grades": list(getattr(f, "grades", None) or []),   # a label beside it (finding 63)
                          "also": [{"guideline": g, "page": p} for g, p in f.also]} for f in screen.findings],
            "drugs": [{"name": d.name, "use": d.use, "in_pocket": d.in_pocket, "mark": d.mark, "line": d.line(),
                       "fits": getattr(d, "fits", True)}
                      for d in screen.drugs],
            "blood_line": (lane_blood_line(screen)),          # blood products, their own line (owner, ruling 3)
            "note": screen.note, "searched_as": getattr(screen, "searched_as", None),
            "searched_in": getattr(screen, "searched_in", None), "not_in": getattr(screen, "not_in", None),
            "not_best_in": getattr(screen, "not_best_in", None),
            "text": screen.text()}


def procedure_view(conversation) -> Optional[dict]:
    """An open Pocket procedure, for the screen (owner, 2026-12-14, visual): every step in Pocket's signed words,
    the current one, and each dose step's drugs as taps. The voice still reads one step at a time."""
    if not getattr(conversation, "procedure_open", False):
        return None
    run = getattr(getattr(conversation, "session", None), "_run", None)
    if run is None or not getattr(run, "steps", None):
        return None
    steps = []
    for n, st in enumerate(run.steps, 1):
        taps, seen = [], set()
        for d in getattr(st, "doses", ()) or ():
            if d.get("drug") and d["drug"] not in seen:
                seen.add(d["drug"])
                taps.append({"drug": d["drug"], "use": d.get("indication") or "", "route": d.get("route")})
        steps.append({"n": n, "text": st.text, "taps": taps})
    return {"title": run.proc.title, "steps": steps, "current": min(int(run.i), len(steps) - 1)}


YES_NO = [{"label": "Yes", "say": "yes"}, {"label": "No", "say": "no"}]
ADULT_CHILD = [{"label": "Adult", "say": "adult"}, {"label": "Child", "say": "child"}]
MOTHER_BABY = [{"label": "Mother", "say": "mother"}, {"label": "Baby", "say": "baby"}]
# "New patient?" comes first when a card is in the same answer (owner, 2026-12-23; finding 118)
_ASKS_YES_NO = re.compile(r"^New patient\?|(?:Say yes or no\.|New patient\?)\s*$")
_ASKS_WHO = re.compile(r"Mother or baby\?\s*$")
_ASKS_ADULT = re.compile(r"(?:Adult or child\?|Adult\? Say adult, or give the age or the weight\.)\s*$")


def choices(a: dict) -> list:
    """A button for every question it asks (owner, 2026-12-21): Yes and No; Adult and Child; Mother and Baby. A tap sends the words,
    the same as typing them. Pocket's own choices are shown as Pocket sends them."""
    if (a.get("pocket") or {}).get("choices"):
        return []
    spoken = (a.get("spoken") or "").strip()
    if _ASKS_WHO.search(spoken):
        return [dict(c) for c in MOTHER_BABY]
    if _ASKS_YES_NO.search(spoken):
        return [dict(c) for c in YES_NO]
    if _ASKS_ADULT.search(spoken):
        return [dict(c) for c in ADULT_CHILD]
    return []


def answer_json(a: dict, question: str, answer_id: str) -> dict:
    """What the page is sent. The model's own text (model_text) never is: only the checked summary."""
    return {"id": answer_id, "question": question, "label": a.get("label"), "lane": a.get("lane"),
            "rule": a.get("rule"), "route": a.get("route"), "spoken": a.get("spoken") or "",
            "written": a.get("written") or "", "summary": a.get("summary"),
            "caution": a.get("caution"),        # nothing by mouth: {"text", "place": "first" | "under"} (2026-12-22)
            "summary_problems": list(a.get("summary_problems") or []),
            "screen": screen_json(a.get("screen")), "lines": list(a.get("lines") or []),
            "threats": list(a.get("threats") or []), "card_ids": list(a.get("card_ids") or []),
            "passage_first": bool(a.get("passage_first")),      # drowning: its passage before the card (2026-12-22)
            "ask": a.get("ask"),                # a question of the signed list: {"id", "buttons": [{"label", "say"}]} (2026-12-26)
            "pocket": a.get("pocket"), "model_called": bool(a.get("model_called")),
            "choices": choices(a), "record": dict(a.get("record") or {"line": ""})}


class _Session:
    def __init__(self, conversation):
        self.conversation = conversation
        self.answers: "collections.OrderedDict[str, dict]" = collections.OrderedDict()

    def keep(self, out: dict) -> None:
        self.answers[out["id"]] = out
        while len(self.answers) > MAX_ANSWERS:
            self.answers.popitem(last=False)


def create_app(conversation_factory: Callable[[], object], notes_path: Optional[pathlib.Path] = None,
               synth_factory: Optional[Callable[[], Callable[[str], bytes]]] = None, public: bool = False) -> FastAPI:
    notes_path = pathlib.Path(notes_path or notes_file())
    questions_path = notes_path.parent / "questions.jsonl"   # every question asked, for measuring the search
    app = FastAPI(title="EdgeCDSS v6 beta", docs_url=None, redoc_url=None, openapi_url=None)
    lock = threading.Lock()
    sessions: "collections.OrderedDict[str, _Session]" = collections.OrderedDict()
    voice = {"synth": None}

    @app.middleware("http")
    async def home_network_only(request: Request, call_next):
        who = request.client.host if request.client else ""
        if not (_public_client(who) if public else _home_address(who)):
            return JSONResponse({"detail": "tailnet only" if public else "home network only"}, status_code=403)
        return await call_next(request)

    def session(request: Request) -> _Session:
        sid = (request.headers.get("X-Beta-Session") or "default")[:64]
        if sid not in sessions:
            conv = conversation_factory()
            if conv is None:
                raise HTTPException(503, "Pocket or the bench check is not available on this Mac")
            sessions[sid] = _Session(conv)
            while len(sessions) > (PUBLIC_MAX_SESSIONS if public else MAX_SESSIONS):
                sessions.popitem(last=False)
        sessions.move_to_end(sid)
        return sessions[sid]

    def answered(s: _Session, question: str, a: dict) -> dict:
        out = answer_json(a, question, uuid.uuid4().hex)
        out["procedure"] = procedure_view(s.conversation)
        if "record" not in a and hasattr(s.conversation, "record"):
            out["record"] = s.conversation.record.as_dict()
        out["guideline"] = getattr(s.conversation, "guideline", None)    # follow-ups search it first (17.5)
        s.keep(out)
        return out

    @app.get("/", response_class=HTMLResponse)
    def page():
        return public_page() if public else PAGE

    @app.post("/ask")
    def ask(body: AskIn, request: Request):
        with lock:
            s = session(request)
            out = answered(s, body.text, s.conversation.turn(body.text))
            questions_path.parent.mkdir(parents=True, exist_ok=True)
            with questions_path.open("a") as f:
                f.write(json.dumps({"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                                    "question": body.text, "lane": out.get("lane"), "label": out.get("label"),
                                    "answer_id": out["id"]}) + "\n")
            return out

    @app.post("/tap")
    def tap(body: TapIn, request: Request):
        with lock:
            s = session(request)
            return answered(s, f"(tap) {body.drug} for {body.use}", s.conversation.tap(body.drug, body.use, body.route))

    @app.post("/new")
    def new_patient(request: Request):
        with lock:
            s = session(request)
            return answered(s, "new patient", s.conversation.turn("new patient"))

    @app.post("/note")
    def note(body: NoteIn, request: Request):
        with lock:
            s = session(request)
            a = s.answers.get(body.answer_id)
            if a is None:
                raise HTTPException(404, "no such answer in this conversation")
            row = {"time": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   "note": body.note, "question": a["question"], "label": a["label"], "lane": a["lane"],
                   "spoken": a["spoken"], "screen": (a["screen"] or {}).get("text") or a["written"],
                   "record": a["record"].get("line", ""), "summary_problems": a["summary_problems"],
                   "answer_id": a["id"]}
            notes_path.parent.mkdir(parents=True, exist_ok=True)
            with notes_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            return {"ok": True, "count": len(_read_notes(notes_path))}

    if not public:           # the public setting saves notes but shows no findings list (owner, #370, 2026-12-19)
        @app.get("/findings.json")
        def findings_json():
            return _read_notes(notes_path)

        @app.get("/findings", response_class=HTMLResponse)
        def findings_page():
            return FINDINGS_PAGE

    # The original pages and the guideline browser (V6_PLAN.md 17.5, build step 9; owner 2026-12-16). Only a
    # guideline the pack's latest build lists, in a pack served here, the very file the build read.
    @app.get("/packs/{pack}/{file:path}")
    def guideline_pdf(pack: str, file: str):
        import v6_packs
        path = v6_packs.guideline_pdf(pack, file, public=public)
        if path is None:
            raise HTTPException(404, "not a guideline of a pack served here")
        return FileResponse(path, media_type="application/pdf",
                            headers={"Content-Disposition": f'inline; filename="{path.name}"'})

    @app.get("/guideline")
    def guideline_now(request: Request):
        with lock:
            return {"guideline": getattr(session(request).conversation, "guideline", None)}

    @app.post("/guideline")
    def ask_guideline(body: GuidelineIn, request: Request):
        """"Ask this guideline" (V6_PLAN 17.5): the session's next question searches it first. Only a guideline
        of a pack served here."""
        import v6_packs
        for p in v6_packs.browser(public=public):
            if p["pack"] == body.pack and any(g["title"] == body.title for g in p["guidelines"]):
                with lock:
                    conv = session(request).conversation
                    conv.guideline = {"title": body.title, "label": v6_packs.LABELS[body.pack]["label"],
                                      "chosen": True}   # stays until cleared (owner, 2026-12-17)
                    return {"guideline": conv.guideline}
        raise HTTPException(404, "not a guideline of a pack served here")

    @app.delete("/guideline")
    def clear_guideline(request: Request):
        """"Search every guideline" (owner, 2026-12-17): clears the session's guideline."""
        with lock:
            conv = session(request).conversation
            conv.guideline = None
            return {"guideline": None}

    @app.get("/guidelines.json")
    def guidelines_json():
        import v6_packs
        return v6_packs.browser(public=public)

    @app.get("/guidelines", response_class=HTMLResponse)
    def guidelines_page():
        import v6_packs
        return browser_page(v6_packs.browser(public=public))

    @app.get("/say/{answer_id}")
    def say(answer_id: str, request: Request):
        with lock:
            a = session(request).answers.get(answer_id)
            if a is None or not a["spoken"]:
                raise HTTPException(404, "nothing to say")
            try:
                if voice["synth"] is None:
                    voice["synth"] = (synth_factory or pinned_synth)()
                wav = voice["synth"](a["spoken"])
            except Exception as e:            # the voice is optional: the page still works without it
                raise HTTPException(503, f"Pocket's Piper voice is not available: {e}")
        return Response(wav, media_type="audio/wav")

    return app


def _read_notes(path: pathlib.Path) -> list:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def pinned_synth():
    """Pocket's pinned Piper voice, made on this Mac, as the /pocket page makes it."""
    import pocket_web as pw
    d = pw.checkout_dir()
    pw.verify_checkout(d)
    pw._import_pocket(d)
    return pw.PiperSynth(pw.piper_voice_path())


# ── the page ─────────────────────────────────────────────────────────────────

def browser_page(packs: list) -> str:
    """Every guideline in each pack served, with its label, date, ID and pages; each opens in full."""
    import html
    import v6_packs
    E = html.escape
    rows = []
    for p in packs:
        rows.append(f'<h2>{E(p["name"])} <span class="tag">{E(p["shown_as"])}</span></h2>'
                    f'<p class="meta">{len(p["guidelines"])} guidelines</p><table><tr><th>Guideline</th><th>Date</th>'
                    f'<th>ID</th><th>Pages</th></tr>')
        for g in p["guidelines"]:
            href = v6_packs.page_link(g["pack"], g["file"], None)
            ask = (f'<button class="ask" data-pack="{E(g["pack"])}" data-title="{E(g["title"])}">'
                   f'Ask this guideline</button>')
            rows.append(f'<tr><td><a href="{E(href)}" target="_blank" rel="noopener">{E(g["title"])}</a> {ask}</td>'
                        f'<td>{E(str(g["date"]))}</td><td>{E(str(g["id"]))}</td><td>{E(str(g["pages"] or ""))}</td></tr>')
        rows.append("</table>")
    return BROWSER_PAGE.replace("{rows}", "\n".join(rows) or "<p>No pack is served.</p>")


BROWSER_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EdgeCDSS v6 beta: guidelines</title>
<style>
 body{font:16px/1.45 -apple-system,system-ui,sans-serif;max-width:860px;margin:16px auto;padding:0 14px;color:#1b1b1b}
 h1{font-size:19px;margin:0} h2{font-size:16px;margin:18px 0 2px} .meta{font-size:13px;color:#555;margin:0 0 6px}
 .tag{display:inline-block;padding:1px 8px;border-radius:10px;background:#e8e8e8;font-size:12px;font-weight:600}
 table{border-collapse:collapse;width:100%} td,th{border-top:1px solid #ddd;padding:6px 4px;text-align:left;vertical-align:top}
 th{font-size:13px;color:#555} td:nth-child(n+2){font-size:14px;color:#333;white-space:nowrap} a{color:#163d6b}
 button.ask{font-size:12px;padding:1px 8px;margin-left:4px;border:1px solid #9ab;border-radius:10px;background:#f4f8fc;cursor:pointer}
</style></head><body>
<h1>Guidelines</h1><p><a href="/">Back to the beta</a> · each opens in full · "Ask this guideline": your next
questions search it first</p>
{rows}
<script>
// the same session as the beta page (its id in localStorage), so the pick is for this medic's conversation
let sid=localStorage.getItem("v6beta-sid");
if(!sid){sid=(crypto.randomUUID?crypto.randomUUID():String(Math.random()).slice(2));localStorage.setItem("v6beta-sid",sid);}
for(const b of document.querySelectorAll("button.ask"))b.onclick=async()=>{
  const r=await fetch("/guideline",{method:"POST",headers:{"Content-Type":"application/json","X-Beta-Session":sid},
                                    body:JSON.stringify({pack:b.dataset.pack,title:b.dataset.title})});
  if(r.ok)location.href="/";else b.textContent="Not available";
};
</script>
</body></html>
"""


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EdgeCDSS v6 beta</title>
<style>
 body{font:16px/1.45 -apple-system,system-ui,sans-serif;max-width:860px;margin:16px auto;padding:0 14px;color:#1b1b1b}
 h1{font-size:19px;margin:0} .warn{color:#8a1c1c;font-weight:600;margin:2px 0 12px;font-size:14px}
 form{display:flex;gap:8px;flex-wrap:wrap} #q{flex:1 1 220px;font-size:17px;padding:10px;border:1px solid #999;border-radius:6px}
 button{font-size:15px;padding:9px 13px;border:1px solid #777;border-radius:6px;background:#f4f4f4;cursor:pointer}
 .answer{border-top:2px solid #ddd;margin-top:16px;padding-top:8px} .you{font-weight:600}
 .tag{display:inline-block;padding:2px 8px;border-radius:10px;background:#e8e8e8;margin:4px 6px 0 0;font-size:13px}
 .Signed{background:#d9f0dc;color:#14501d;font-weight:600} .Protocol{background:#dde8f7;color:#163d6b;font-weight:600}
 .spoken{background:#eef3fb;padding:10px;border-radius:6px;margin:8px 0} .head{font-weight:700;margin:12px 0 4px;font-size:13px;letter-spacing:.04em}
 .finding{margin:6px 0 10px} details.finding summary{cursor:pointer;padding:6px 0} details.finding .ftext{margin:4px 0 8px 14px} .src{font-size:13px;color:#555} .ftext{white-space:pre-wrap}
 .grade{font-size:11px;color:#555;border:1px solid #bbb;border-radius:8px;padding:0 6px;white-space:nowrap}
 .drug{margin:4px 0} .mark{font-size:13px;color:#555} ol.steps li{margin:4px 0;color:#555} ol.steps li.now{color:#000;font-weight:600;background:#fff6d6} .note-box{margin-top:10px;display:flex;gap:6px;flex-wrap:wrap}
 .note-box textarea{flex:1 1 260px;min-height:44px;font:15px/1.3 inherit;padding:6px;border:1px solid #bbb;border-radius:6px}
 .saved{color:#14501d;font-size:14px} .err{color:#8a1c1c;font-size:14px} .record{font-size:14px;color:#333;margin:6px 0}
 .caution{border-left:4px solid #b45309;background:#fff7e6;padding:8px 10px;margin:8px 0;font-weight:600}
 pre{white-space:pre-wrap;background:#f7f7f7;padding:8px;border-radius:6px;font:14px/1.4 ui-monospace,monospace}
 a{color:#163d6b} .open{display:inline-block;margin:4px 0 2px;font-size:14px}
 #busy{display:none;align-items:center;gap:10px;margin:10px 0;font-size:15px;color:#163d6b} #busy.on{display:flex}
 .spin{width:18px;height:18px;border:3px solid #c9d6ea;border-top-color:#163d6b;border-radius:50%;animation:spin .8s linear infinite}
 @keyframes spin{to{transform:rotate(360deg)}} #busy-secs{color:#555;font-variant-numeric:tabular-nums}
 button:disabled{opacity:.5;cursor:default} .choices{margin:8px 0} .choices button{min-width:72px;font-weight:600}
</style></head><body>
<h1>EdgeCDSS v6 beta</h1>
<p class="warn">Not for patient care. Private beta on the home network. <a href="/findings">Findings list</a> · <a href="/guidelines">Guidelines</a></p>
<form id="f"><input id="q" autocomplete="off" placeholder="Type a turn" autofocus>
<button id="ask">Ask</button><button type="button" id="new">New patient</button></form>
<div id="busy" role="status" aria-live="polite"><span class="spin"></span><span id="busy-line"></span><span id="busy-secs"></span></div>
<div id="gl" class="mark"></div>
<div id="out"></div>
<script>
let sid=localStorage.getItem("v6beta-sid");
if(!sid){sid=(crypto.randomUUID?crypto.randomUUID():String(Math.random()).slice(2));localStorage.setItem("v6beta-sid",sid);}
const out=document.getElementById("out"), q=document.getElementById("q"); let player=null;
function guideline(g){   // which guideline the next question searches first (V6_PLAN 17.5); New patient clears it
  const gl=document.getElementById("gl"); gl.textContent="";
  if(!g)return;
  const name=g.title+(g.label==="Reference"?" (reference, not protocol)":"");
  if(!g.chosen){gl.textContent="Follow-up questions search first, when it has the best match: "+name;return;}
  gl.append("Searching in: "+name+" (chosen) ");   // stays until cleared (owner, 2026-12-17)
  const b=el("button",null,"Search every guideline"); b.type="button";
  b.onclick=async()=>{try{const r=await fetch("/guideline",{method:"DELETE",headers:{"X-Beta-Session":sid}});
    guideline((await r.json()).guideline);}catch(e){}};
  gl.append(b);
}
fetch("/guideline",{headers:{"X-Beta-Session":sid}}).then(r=>r.ok?r.json():{}).then(j=>guideline(j.guideline)).catch(()=>{});
const HEAD={do_this:"DO THIS",dont:"DON'T",give:"GIVE",then_with_dcr:"THEN",watch:"WATCH",settings:"SETTINGS",
 titrate_on:"TITRATE",watch_for:"WATCH FOR",evac_if:"EVAC IF",assumes:"ASSUMES"};
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
async function post(path,body){
  const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-Beta-Session":sid},
    body:body?JSON.stringify(body):null});
  if(!r.ok){let d="";try{d=(await r.json()).detail}catch(e){} throw new Error(typeof d==="string"?d:"not accepted");}
  return r.json();
}
const ask=document.getElementById("ask"), busy=document.getElementById("busy");
let busyAt=0, busyTimer=null;
function doing(path,body){    // what it is doing, in the page's words (owner, 2026-12-21)
  if(path==="/tap")return "Asking Pocket for the dose: "+body.drug+(body.use?" for "+body.use:"");
  if(path==="/new")return "Starting a new patient";
  return "Answering: \u201c"+((body&&body.text)||"").slice(0,80)+"\u201d";
}
function secs(){document.getElementById("busy-secs").textContent=Math.floor((Date.now()-busyAt)/1000)+" s";}
async function run(path,body){
  if(busyAt)return;             // one question at a time: the Ask button stays off until the answer arrives
  busyAt=Date.now();ask.disabled=true;
  document.getElementById("busy-line").textContent=doing(path,body);secs();busy.classList.add("on");
  busyTimer=setInterval(secs,1000);
  try{const a=await post(path,body);show(a);guideline(a.guideline);}catch(e){out.prepend(el("p","err",e.message));}
  finally{clearInterval(busyTimer);busy.classList.remove("on");busyAt=0;ask.disabled=false;}
}
function cardExtra(a){        // what an answer says besides its card's lines and sources ("New patient?", Pocket's step)
  const own=new Set(a.lines.map(l=>l.text)), heads=new Set(Object.values(HEAD));
  return (a.written||"").split("\\n").filter(t=>t.trim()&&!own.has(t)&&!heads.has(t.trim())&&!/^\\s/.test(t)).join("\\n");
}
function show(a){
  const box=el("div","answer");
  box.append(el("div","you","You: "+a.question));
  if(a.caution&&a.caution.place==="first")box.append(el("div","caution",a.caution.text));   // nothing by mouth
  const m=el("div");
  m.append(el("span","tag "+(a.label||""),a.label||"No label"), el("span","tag","lane: "+a.lane),
           el("span","tag","model called: "+(a.model_called?"yes":"no")));
  box.append(m);
  // a signed card shows only its lines; its written form is not repeated (owner, 2026-12-14, visual)
  const said=a.lines.length?cardExtra(a):(a.written||a.spoken);
  if(said)box.append(el("div","spoken",said));    // the written form ("IV or IM"); the voice keeps the spoken one
  if(a.ask){                                // the signed list's question: its buttons, right under its words
    const c=el("div");
    for(const ch of a.ask.buttons){const b=el("button",null,ch.label);b.onclick=()=>run("/ask",{text:ch.say});c.append(b," ");}
    box.append(c);
  }
  if(a.summary_problems.length)box.append(el("div","mark","Summary dropped: "+a.summary_problems.join("; ")));
  let last=null;
  for(const ln of a.lines){
    if(ln.section!==last){box.append(el("div","head",HEAD[ln.section]||ln.section));last=ln.section;}
    const p=el("p","finding",ln.text);
    if(ln.done)p.append(" ",el("span","mark",ln.done));   // the form: already done or not available (you said)
    if(ln.tap){const b=el("button",null,ln.tap.drug+" for "+ln.tap.use);b.onclick=()=>run("/tap",{drug:ln.tap.drug,use:ln.tap.use,route:ln.tap.route});p.append(" ",b);}
    box.append(p);
    for(const s of (ln.sources||[]))if(s.includes("Not JTS or SMOG"))box.append(el("div","src",s));   // no tap needed (owner, 2026-12-23)
  }
  const srcs=a.lines.flatMap(ln=>(ln.sources||[]).map(s=>"Source: "+s).concat(ln.note?["Note: "+ln.note]:[]));
  if(srcs.length){const d=el("details","finding");d.append(el("summary","src","Sources"));   // never spoken
    for(const s of [...new Set(srcs)])d.append(el("div","src",s));box.append(d);}
  if(a.procedure){                          // an open procedure: every step, the current one marked
    box.append(el("div","head",a.procedure.title.toUpperCase()));
    const ol=el("ol","steps");
    a.procedure.steps.forEach((st,i)=>{const li=el("li",i===a.procedure.current?"now":null,(i===a.procedure.current?"▶ ":"")+st.text);
      for(const t of st.taps){const b=el("button",null,t.drug);b.onclick=()=>run("/tap",{drug:t.drug,use:t.use,route:t.route});li.append(" ",b);}
      ol.append(li);});
    box.append(ol);
  }
  if(a.screen){
    if(a.screen.searched_in)box.append(el("div","src","Searched in: "+a.screen.searched_in));   // 17.5: a follow-up
    if(a.screen.not_in)box.append(el("div","src","Not in "+a.screen.not_in+": searched every guideline."));
    if(a.screen.not_best_in)box.append(el("div","src","Searched every guideline: a passage elsewhere matched better than "+a.screen.not_best_in+"."));
    if(a.screen.searched_as)box.append(el("div","src","Searched as: "+a.screen.searched_as));
    // owner, finding 25: the drug list first, then the findings collapsed, each opening to its passage
    if(a.screen.drugs.length)box.append(el("div","head","DRUGS"));
    for(const dr of a.screen.drugs){
      const d=el("div","drug");
      if(dr.in_pocket&&dr.fits===false){d.append(el("span",null,dr.line));}            // its use does not fit: no tap
      else if(dr.in_pocket){const b=el("button",null,dr.name);b.onclick=()=>run("/tap",{drug:dr.name,use:dr.use});d.append(b);
        d.append(el("span",null,dr.line.slice(dr.name.length)));}
      else d.append(el("span",null,dr.line));
      box.append(d);
    }
    if(a.screen.blood_line)box.append(el("div","drug",a.screen.blood_line));      // blood products: no tap, no amount
    const nProt=a.screen.findings.filter(f=>f.label!=="Reference").length;
    if(nProt)box.append(el("div","head","FINDINGS ("+nProt+")"));
    let refHead=false;
    for(const f of a.screen.findings){      // Reference passages after, under their own label (owner, 2026-12-15)
      if(f.label==="Reference"&&!refHead){box.append(el("div","head","REFERENCE, NOT PROTOCOL"));refHead=true;}
      const d=el("details","finding");
      const src=[f.guideline+" p."+f.page].concat(f.also.map(x=>x.guideline+" p."+x.page)).join("; ");
      const sm=el("summary","src",src);
      for(const g of (f.grades||[]))sm.append(" ",el("span","grade",g));   // evidence grade: a label, never read out (finding 63)
      d.append(sm,el("div","ftext",f.text));
      if(f.link){const l=el("a","open","Open the guideline at p."+f.page);l.href=f.link;l.target="_blank";l.rel="noopener";d.append(l);}  // V6_PLAN 17.5
      box.append(d);
    }
    if(a.screen.note&&!a.screen.findings.length&&a.screen.note!==(a.written||a.spoken))box.append(el("div","mark",a.screen.note));   // once
  }
  if(a.choices&&a.choices.length){        // a button for every question it asks; typing the answer still works
    const c=el("div","choices");
    for(const ch of a.choices){const b=el("button",null,ch.label);b.type="button";b.onclick=()=>run("/ask",{text:ch.say});c.append(b," ");}
    box.append(c);
  }
  if(a.pocket&&a.pocket.choices&&a.pocket.choices.length){
    const c=el("div");
    for(const ch of a.pocket.choices){const b=el("button",null,ch.label);b.onclick=()=>run("/ask",{text:ch.say});c.append(b," ");}
    box.append(c);
  }
  if(a.passage_first){                      // drowning: SMOG p.50 before the card's lines (owner, 2026-12-22)
    const heads=[...box.querySelectorAll(":scope>.head")], card=heads.find(h=>h.textContent==="DO THIS");
    let n=heads.find(h=>h.textContent.startsWith("FINDINGS"));
    while(card&&n){const next=n.nextElementSibling;if(!n.matches(".head,.finding"))break;if(n.tagName==="DETAILS")n.open=true;box.insertBefore(n,card);n=next;}
  }
  if(a.caution&&a.caution.place==="under")box.append(el("div","caution",a.caution.text));   // under the card or step
  if(a.record&&a.record.line)box.append(el("div","record","Record: "+a.record.line));
  const h=el("button",null,"Hear it"), hm=el("span","err");
  h.onclick=async()=>{hm.textContent="";const r=await fetch("/say/"+a.id,{headers:{"X-Beta-Session":sid}});
    if(!r.ok){hm.textContent=" no audio";return;}
    if(player)player.pause();player=new Audio(URL.createObjectURL(await r.blob()));player.play();};
  box.append(h,hm);
  const nb=el("div","note-box"), ta=el("textarea"), sv=el("button",null,"Save note"), st=el("span");
  ta.placeholder="Note for the findings list";ta.maxLength=5000;
  sv.onclick=async()=>{st.className="";st.textContent="";
    try{const r=await post("/note",{answer_id:a.id,note:ta.value});st.className="saved";st.textContent="Saved ("+r.count+" on the list)";ta.value="";}
    catch(e){st.className="err";st.textContent=e.message;}};
  nb.append(ta,sv,st);box.append(nb);
  out.prepend(box);
}
document.getElementById("f").onsubmit=e=>{e.preventDefault();const t=q.value;if(t.trim()){run("/ask",{text:t});q.value="";}};
document.getElementById("new").onclick=()=>run("/new");
</script></body></html>"""

FINDINGS_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EdgeCDSS v6 beta: findings</title>
<style>
 body{font:16px/1.45 -apple-system,system-ui,sans-serif;max-width:860px;margin:16px auto;padding:0 14px;color:#1b1b1b}
 .row{border-top:1px solid #ddd;padding:8px 0} .meta{font-size:13px;color:#555} .note{font-weight:600;white-space:pre-wrap}
 pre{white-space:pre-wrap;background:#f7f7f7;padding:8px;border-radius:6px;font:13px/1.4 ui-monospace,monospace}
</style></head><body>
<h1>Findings list</h1><p><a href="/">Back to the beta</a></p><div id="list"></div>
<script>
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
fetch("/findings.json").then(r=>r.json()).then(rows=>{
  const list=document.getElementById("list");
  if(!rows.length)list.append(el("p",null,"No notes yet."));
  for(const n of rows.slice().reverse()){
    const d=el("div","row");
    d.append(el("div","meta",n.time+" · "+(n.label||"no label")+" · "+n.lane),el("div","note",n.note),
             el("div",null,"Asked: "+n.question),el("div",null,"Said: "+n.spoken));
    if(n.record)d.append(el("div","meta","Record: "+n.record));
    const det=el("details");det.append(el("summary",null,"Shown"),el("pre",null,n.screen||""));d.append(det);
    list.append(d);
  }
});
</script></body></html>"""


def public_page() -> str:
    """The page with the public setting on: the banner first, its second line that questions are logged; not called
    a private home-network beta, and no findings list link (owner, #370)."""
    banner = ('<div class="banner" style="background:#7a1010;color:#fff;font-weight:700;padding:10px 12px;'
              f'border-radius:6px;margin:8px 0">{BANNER}<br>{LOGGED}</div>')
    head, _, body = PAGE.partition('<h1>EdgeCDSS v6 beta</h1>')
    for old, new in (("Private beta on the home network. ", ""), ('<a href="/findings">Findings list</a> · ', "")):
        assert body.count(old) == 1, old
        body = body.replace(old, new)
    return head + banner + '<h1>EdgeCDSS v6 beta</h1>' + body


# ── run it ───────────────────────────────────────────────────────────────────

def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="The v6 beta portal: this Mac, the home network only.")
    ap.add_argument("--host", help="default: this Mac's home-network address")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--chroma", help="the guideline index copy (default: ~/edgecdss-v6-beta/chromadb)")
    ap.add_argument("--public", action="store_true",
                    help="the public setting (owner, 2026-12-19): the banner; the Mac's Tailscale address only, given "
                         "with --host; no Reference pack; the model's summary off and the model never called")
    args = ap.parse_args(argv)
    public = args.public
    if public:
        public_check()
        if not args.host:
            raise SystemExit("v6 beta, public: give the Mac's Tailscale address with --host")
    host = check_host(args.host or lan_address() or "127.0.0.1", public=public)
    home = beta_home()
    os.environ.setdefault("POCKET_HOME", str(home / "pocket"))  # the pinned Pocket and its voice, installed here
    chroma = pathlib.Path(args.chroma or home / "chromadb")
    if not chroma.exists():
        raise SystemExit(f"v6 beta: no guideline index at {chroma}")
    import v6_form
    import v6_lane as lane
    import v6_lane_try
    import v6_router as vr
    if not public:
        v6_lane_try.start_model(home / "llama-server.log")     # MedGemma on 127.0.0.1, started if not up
    import v6_packs
    search = lane.Search(v6_packs.library_index(chroma, public=public))          # v5.1 unless EDGECDSS_LIBRARY=packs
    refs = v6_packs.reference_indexes(public=public)                # WMS, home beta only, when EDGECDSS_PACKS names it
    reference = lane.Search(refs) if refs else None
    api = vr.pinned_api()
    if api is None:
        raise SystemExit("v6 beta: the pinned Pocket is not installed (POCKET_HOME)")
    model = NoModel() if public else lane.LlamaModel()

    def conversation():
        return vr.pinned_conversation(lane.Lane(search=search, model=model, api=api, reference=reference,
                                                summary_by=lane.beta_summary()),
                                      form=v6_form.beta_form() == "on" and not public)   # the form (owner,
        #                                 v6.0-beta.2); never on the public setting: its model is never called

    import uvicorn
    where = "public setting: tailnet only, no Reference pack, model never called" if public else "home network only"
    print(f"v6 beta: http://{host}:{args.port}/  ({where}; findings: {notes_file()}; Ctrl-C to stop)", flush=True)
    uvicorn.run(create_app(conversation, public=public), host=host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

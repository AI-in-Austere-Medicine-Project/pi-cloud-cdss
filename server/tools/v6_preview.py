"""The private v6 preview: the Mac only, never the Jetson, never public (owner, 2026-12-13).

"Set up a private v6 preview on the Mac only, not on the Jetson and not public, where I can type a
life-threat question and see the signed card."

One page on 127.0.0.1. A typed turn goes through v6_rule0.first: rule 0 (the life threats, to their
signed cards or Pocket's signed failed-airway steps) and then the vent cards (C5). The page shows what
v6 would serve: the label, the lane, each signed line with its sources and taps, the screen as written,
and the spoken form. Anything else would go on to the model lane, which is not built: the page says so
and nothing is sent anywhere. "Hear it" plays the spoken form in Pocket's own voice: Pocket's pinned
Piper voice with Pocket's settings and names (pocket_web.PiperSynth), made on this Mac (owner,
2026-12-13). No model is called, no environment file is read, no network is used.

While Pocket's steps are open (the last answer was Pocket's), the next turn goes to Pocket, so "next",
"yes" and "no" walk the steps; a life threat still wins. This stands in for routing rule 1, which is
the next build row; it is the preview's, not v6's. "New patient" starts a new Pocket session.

    ~/.venvs/edgecdss-tests/bin/python server/tools/v6_preview.py          # then open http://127.0.0.1:8766/

Pinned by tests/test_v6_preview.py.
"""
from __future__ import annotations

import argparse
import ipaddress
import pathlib
import sys
import threading
from typing import Callable, Optional

SERVER = pathlib.Path(__file__).resolve().parents[1]
if str(SERVER) not in sys.path:
    sys.path.insert(0, str(SERVER))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import HTMLResponse, Response  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field, field_validator  # noqa: E402

import pocket_web as pw  # noqa: E402
import v6_rule0 as r0  # noqa: E402

VOICE = pw.PIN["piper_voice"]["name"]      # Pocket's pinned voice; piper-tts 1.8.0, as Pocket pins it
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8766
NOT_IN_PREVIEW = ("No life threat and no ventilator question: v6 would send this to the model lane, "
                  "which is not built yet. Nothing was sent to a model.")
POCKET_OPEN_NOTE = "Pocket's steps were open, so this turn went to Pocket (the preview's stand-in for routing rule 1)."


def check_host(host: str) -> str:
    """The Mac itself only. Anything else, a LAN address or every address, is refused."""
    try:
        ok = ipaddress.ip_address(host).is_loopback and ipaddress.ip_address(host).version == 4
    except ValueError:
        ok = False
    if not ok:
        raise SystemExit(f"v6 preview: refused to listen on {host!r}; it listens on {DEFAULT_HOST} only.")
    return host


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=2000)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("empty turn")
        return v


def _model_lane() -> dict:
    return {"rule": None, "threats": [], "label": None, "lane": "model", "card_ids": [], "lines": [],
            "taps": [], "spoken": NOT_IN_PREVIEW, "written": NOT_IN_PREVIEW, "summary": None, "pocket": None,
            "model_called": False}


def _pocket_turn(turn: dict) -> dict:
    return {"rule": None, "threats": [], "label": "Signed", "lane": "pocket", "card_ids": [], "lines": [],
            "taps": [], "spoken": turn["spoken"], "written": turn["text"], "summary": None, "pocket": turn,
            "model_called": False}


def pinned_synth():
    """Pocket's Piper voice as the /pocket page makes it: the pinned voice, its names, its settings."""
    d = pw.checkout_dir()
    pw.verify_checkout(d)
    pw._import_pocket(d)
    return pw.PiperSynth(pw.piper_voice_path())


def create_app(pocket_factory: Optional[Callable[[], Optional[Callable[[str], dict]]]] = None,
               synth_factory: Optional[Callable[[], Callable[[str], bytes]]] = None) -> FastAPI:
    factory = pocket_factory or r0.pinned_pocket
    make_synth = synth_factory or pinned_synth
    app = FastAPI(title="EdgeCDSS v6 preview", docs_url=None, redoc_url=None, openapi_url=None)
    lock = threading.Lock()
    state = {"pocket": None, "made": False, "open": False, "spoken": None, "synth": None}

    def pocket():
        if not state["made"]:
            state["pocket"], state["made"] = factory(), True
        return state["pocket"]

    @app.get("/", response_class=HTMLResponse)
    def page():
        return PAGE.replace("__VOICE__", VOICE)

    @app.post("/new")
    def new_patient():
        with lock:
            state.update(pocket=None, made=False, open=False)
        return {"ok": True}

    @app.post("/ask")
    def ask(body: AskIn):
        text = body.text.strip()
        with lock:
            if state["open"] and r0.rule0(text) is None and pocket() is not None:
                a = {**_pocket_turn(pocket()(text)), "preview_note": POCKET_OPEN_NOTE}
            else:
                a = r0.first(text, pocket=pocket(), then=lambda _: None) or _model_lane()
                a = {**a, "preview_note": None}
            state["open"] = a["lane"] == "pocket" or bool(a.get("pocket"))
            state["spoken"] = a["spoken"]
            return a

    @app.get("/say")
    def say():
        """The last answer's spoken form, as Piper says it on this Mac."""
        with lock:
            if not state["spoken"]:
                raise HTTPException(404, "nothing to say yet")
            try:
                if state["synth"] is None:
                    state["synth"] = make_synth()
                wav = state["synth"](state["spoken"])
            except pw.Unavailable as e:
                raise HTTPException(503, f"Pocket's Piper voice is not available: {e}")
        return Response(wav, media_type="audio/wav")

    return app


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EdgeCDSS v6 preview</title>
<style>
 body{font:16px/1.45 -apple-system,system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px;color:#1b1b1b}
 h1{font-size:20px;margin:0 0 2px} .warn{color:#8a1c1c;font-weight:600;margin:0 0 16px}
 form{display:flex;gap:8px} input{flex:1;font-size:17px;padding:10px;border:1px solid #999;border-radius:6px}
 button{font-size:15px;padding:9px 14px;border:1px solid #777;border-radius:6px;background:#f4f4f4;cursor:pointer}
 .meta{margin:18px 0 6px;font-size:14px;color:#444} .tag{display:inline-block;padding:2px 8px;border-radius:10px;
 background:#e8e8e8;margin-right:6px} .signed{background:#d9f0dc;color:#14501d;font-weight:600}
 .head{font-weight:700;margin:14px 0 4px;font-size:14px;letter-spacing:.04em}
 .line{margin:4px 0 0} .src{font-size:13px;color:#555;margin:0 0 6px 16px} .tap{margin-left:8px;font-size:13px}
 pre{white-space:pre-wrap;background:#f7f7f7;padding:10px;border-radius:6px;font:14px/1.4 ui-monospace,monospace}
 .spoken{background:#eef3fb;padding:10px;border-radius:6px} .note{color:#6b4e00;font-size:14px}
 details{margin-top:12px} .choices button{margin:4px 6px 0 0}
</style></head><body>
<h1>EdgeCDSS v6 preview</h1>
<p class="warn">Not for patient care. Private preview on this Mac: rule 0 and the vent cards only, no model.
The voice is Pocket's pinned Piper voice, made on this Mac.</p>
<form id="f"><input id="q" autocomplete="off" placeholder="Type a turn, e.g. tension pneumo on the left" autofocus>
<button>Ask</button><button type="button" id="new">New patient</button></form>
<div id="out"></div>
<script>
const VOICE="__VOICE__";
const HEAD={do_this:"DO THIS",dont:"DON'T",give:"GIVE",then_with_dcr:"THEN",watch:"WATCH",settings:"SETTINGS",
 titrate_on:"TITRATE",watch_for:"WATCH FOR",evac_if:"EVAC IF",assumes:"ASSUMES"};
const out=document.getElementById("out"), q=document.getElementById("q"); let player=null;
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
async function ask(text){
  const r=await fetch("/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text})});
  out.replaceChildren();
  if(!r.ok){out.append(el("p","note","Not a turn: type something (2000 characters at most)."));return;}
  show(text,await r.json());
}
function show(text,a){
  out.append(el("div","meta","You: "+text));
  const m=el("div","meta");
  m.append(el("span","tag"+(a.label==="Signed"?" signed":""),a.label||"No label"));
  m.append(el("span","tag","lane: "+a.lane));
  if(a.threats.length)m.append(el("span","tag","threats: "+a.threats.join(", ")));
  if(a.card_ids.length)m.append(el("span","tag","card: "+a.card_ids.join(", ")));
  m.append(el("span","tag","model called: "+(a.model_called?"yes":"no")));
  out.append(m);
  if(a.preview_note)out.append(el("p","note",a.preview_note));
  let last=null;
  for(const ln of a.lines){
    if(ln.section!==last){out.append(el("div","head",HEAD[ln.section]||ln.section));last=ln.section;}
    const p=el("p","line",ln.text);
    if(ln.tap){const b=el("button","tap","Tap: "+ln.tap.drug+" for "+ln.tap.use);b.onclick=()=>{q.value=ln.tap.drug+" for "+ln.tap.use;};p.append(b);}
    out.append(p);
    for(const s of ln.sources)out.append(el("div","src","Source: "+s));
    if(!ln.sources.length&&ln.note)out.append(el("div","src",ln.note));
  }
  if(!a.lines.length)out.append(el("pre",null,a.written));
  if(a.pocket&&a.pocket.choices&&a.pocket.choices.length){
    const c=el("div","choices");
    for(const ch of a.pocket.choices){const b=el("button",null,ch.label);b.onclick=()=>ask(ch.say);c.append(b);}
    out.append(c);
  }
  out.append(el("div","head","SPOKEN"));
  const sp=el("div","spoken",a.spoken);out.append(sp);
  const h=el("button",null,"Hear it (Pocket's Piper voice, "+VOICE+")");
  const msg=el("span","note");
  h.onclick=async()=>{msg.textContent="";const r=await fetch("/say");
    if(!r.ok){msg.textContent=" "+((await r.json()).detail||"no audio");return;}
    if(player)player.pause();player=new Audio(URL.createObjectURL(await r.blob()));player.play();};
  out.append(h,msg);
  if(a.lines.length){const d=el("details");d.append(el("summary",null,"The screen as written"));d.append(el("pre",null,a.written));out.append(d);}
}
document.getElementById("f").onsubmit=e=>{e.preventDefault();const t=q.value;if(t.trim())ask(t);q.select();};
document.getElementById("new").onclick=async()=>{await fetch("/new",{method:"POST"});out.replaceChildren(el("p","note","New patient: Pocket starts afresh."));};
</script></body></html>"""


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="The private v6 preview, on this Mac only.")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args(argv)
    host = check_host(args.host)
    import uvicorn
    print(f"v6 preview: http://{host}:{args.port}/  (this Mac only; Ctrl-C to stop)")
    uvicorn.run(create_app(), host=host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

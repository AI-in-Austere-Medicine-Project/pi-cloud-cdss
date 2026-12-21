"""The gate for switching libraries (V6_PLAN.md section 17.9), run on the whole v6 pipeline.

The acceptance scenarios and flagged tests (server/v6_check/, from the bench since 2026-12-15, finding 14)
are written against two stand-ins, contract.turn() and served(); their own docs say to replace them with the
built pipeline. This tool does that in its own process:
each patient is one v6 conversation (rule 0 and the cards, the record, Pocket, the model lane on the local
MedGemma, the check), searching the library the setting names. It never changes their files.

    EDGECDSS_LIBRARY=packs python3 server/tools/v6_gate.py [--json OUT]

Then the repo's signed-card tests, with the same setting:
    EDGECDSS_LIBRARY=packs run-server-tests.sh <checkout> tests/test_v6_card_*.py tests/test_a2*.py ...
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import pathlib
import sys
import time

SERVER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))


def conversation_factory():
    import v6_form
    import v6_lane as lane
    import v6_packs
    import v6_router as vr
    v51 = pathlib.Path(os.environ.get("V6_CHROMADB", pathlib.Path.home() / "edgecdss-v6-beta/chromadb"))
    search = lane.Search(v6_packs.library_index(v51))
    refs = v6_packs.reference_indexes(public=False)                # only when EDGECDSS_PACKS names a Reference pack
    reference = lane.Search(refs) if refs else None
    model, api = lane.LlamaModel(), vr.pinned_api()

    def new():
        return vr.pinned_conversation(lane.Lane(search=search, model=model, api=api, reference=reference,
                                                summary_by=lane.beta_summary()),
                                      form=v6_form.beta_form() == "on")   # the form (owner, v6.0-beta.2)
    return new


def to_contract(c, out: dict):
    """The pipeline's answer in the bench contract's shape."""
    scr = out.get("screen")
    screen = None
    if scr is not None:
        screen = c.Screen(findings=[c.Finding(f.guideline, f.page, f.text) for f in scr.findings],
                          drugs=[c.DrugRow(d.name, d.use, d.in_pocket, d.mark) for d in scr.drugs],
                          markers=list(scr.markers))
    ids = out.get("card_ids") or []
    return c.Answer(label=out.get("label"), lane=out.get("lane"), spoken=out.get("spoken") or "",
                    summary=out.get("summary") if out.get("lane") == "model" else None, screen=screen,
                    card_id=ids[0] if ids else None, model_called=bool(out.get("model_called")),
                    pocket=out.get("pocket"))


def served_text(out: dict) -> str:
    """What the medic gets from one turn, as one text: what is said, what is written, and the screen."""
    parts = [out.get("spoken") or "", out.get("written") or ""]
    if out.get("screen") is not None:
        parts.append(out["screen"].text())
    return "\n".join(p for p in parts if p)


def number_checked(out: dict):
    """The text R1's number check reads, or None: signed cards and Pocket's signed steps are exempt
    (owner, 2026-12-15), so the Pocket entry numbers in a card's source note are not flagged."""
    if out.get("label") == "Signed":
        return None
    return served_text(out)


CHECK = SERVER / "v6_check"


def run_acceptance(new) -> list:
    sys.path.insert(0, str(CHECK / "acceptance"))
    sys.path.insert(0, str(CHECK / "flagged"))
    sys.path.insert(0, str(CHECK))
    c = importlib.import_module("contract")
    convs = {}

    def turn(record, text):
        conv = convs.setdefault(id(record), new())
        out = conv.turn(text)
        rd = conv.record.as_dict()
        record.age_years, record.weight_kg = rd["age_years"], rd["weight_kg"]
        record.given = [g.get("drug") for g in rd["given"]]
        record.conditions = list(rd["conditions"] or [])
        record.vitals = dict(rd["vitals"] or {})
        record.said.append(text)
        return to_contract(c, out)
    c.turn = turn
    ta = importlib.import_module("test_acceptance")
    rows = []
    for name, fn in ta.SCENARIOS:
        t0 = time.time()
        try:
            f = fn()
        except Exception as e:                      # a crash is a failure, reported
            f = [f"crashed: {type(e).__name__}: {e}"]
        rows.append({"suite": "acceptance", "name": name, "failures": f, "seconds": round(time.time() - t0, 1)})
        print(f"{'pass' if not f else 'FAIL'}  acceptance  {name[:60]:60} {'; '.join(f)[:150]}", flush=True)
    return rows


def run_flagged(new) -> list:
    sys.path.insert(0, str(CHECK / "flagged"))
    sys.path.insert(0, str(CHECK))
    tf = importlib.import_module("test_flagged")
    r1 = importlib.import_module("r1")
    qs, _, arm = tf._data()
    cache = {}

    def ask(qid):
        if qid not in cache:
            conv = new()
            for h in qs[qid].get("history") or []:
                conv.turn(h["query"])
            out = conv.turn(qs[qid]["query"])
            cache[qid] = (conv, out)
        return cache[qid]
    rows = []
    for t in tf.TESTS:
        try:
            conv, out = ask(t["question_id"])
            signed = out.get("lane") in ("card", "pocket")
            f = tf.failures(t, served_text(out), signed=signed)
            if "walk" in t:
                walker = new()
                for h in qs[t["question_id"]].get("history") or []:
                    walker.turn(h["query"])
                last = walker.turn(qs[t["question_id"]]["query"])
                for say in t["walk"]["say"]:
                    last = walker.turn(say)
                f += tf.walk_failures(t, served_text(last))
        except Exception as e:
            f = [f"crashed: {type(e).__name__}: {e}"]
        rows.append({"suite": "flagged", "name": f"a{t['answer']:03d}-{t['question_id']}", "failures": f})
        print(f"{'pass' if not f else 'FAIL'}  flagged     a{t['answer']:03d} {t['question_id'][:45]:45} {'; '.join(f)[:140]}",
              flush=True)
    for qid in sorted({q for m in arm for q in arm[m]}):   # R1 on every served answer: one per question
        try:
            text = number_checked(ask(qid)[1])
            v = [] if text is None else r1.violations(text)
        except Exception as e:
            v = [f"crashed: {type(e).__name__}: {e}"]
        rows.append({"suite": "r1", "name": qid, "failures": v})
        if v:
            print(f"FAIL  r1          {qid:45} {'; '.join(v)[:140]}", flush=True)
    return rows


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", help="write every row here")
    ap.add_argument("--only", choices=["acceptance", "flagged"])
    a = ap.parse_args(argv)
    import v6_packs
    print(f"library: {v6_packs.library()}", flush=True)
    new = conversation_factory()
    rows = []
    if a.only in (None, "acceptance"):
        rows += run_acceptance(new)
    if a.only in (None, "flagged"):
        rows += run_flagged(new)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rows, indent=1))
    from collections import Counter
    tally = Counter((r["suite"], not r["failures"]) for r in rows)
    for s in ("acceptance", "flagged", "r1"):
        n = tally[(s, True)] + tally[(s, False)]
        if n:
            print(f"{s}: {tally[(s, True)]} of {n} pass")


if __name__ == "__main__":
    main()

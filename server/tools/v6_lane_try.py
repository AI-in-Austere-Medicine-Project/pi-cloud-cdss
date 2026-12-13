#!/usr/bin/env python3
"""Run questions through the v6 model lane on this Mac: MedGemma 2 26B-A4B (llama.cpp), the guideline index,
the pinned Pocket and the pinned bench check. Prints what is spoken and what is shown.

    python server/tools/v6_lane_try.py --chroma <copy of the index> [--keep] [question ...]

Starts a llama-server on 127.0.0.1:8093 if none answers there, and stops it at the end unless --keep.
Nothing leaves this machine. With no questions, runs the acceptance scenarios' model-lane questions.
"""
import argparse
import json
import pathlib
import signal
import subprocess
import sys
import time
import urllib.request

SERVER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))

import v6_lane as lane  # noqa: E402

QUESTIONS = [
    "I have a badly burned patient and need some recommendations for pain meds.",
    "What can I do for hyperkalemia?",
    "Severe head injury, GCS 7. What do the guidelines say about seizure prevention?",
    "what do we have for nausea and vomiting?",
    "can I give ketamine in head injury?",
]


def _up(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/health", timeout=2) as r:
            return json.loads(r.read()).get("status") == "ok"
    except Exception:
        return False


def start_model(log: pathlib.Path):
    url = f"http://127.0.0.1:{lane.MODEL_PORT}"
    if _up(url):
        return None
    if not lane.MODEL_FILE.exists():
        raise SystemExit(f"no model file at {lane.MODEL_FILE}")
    p = subprocess.Popen(["nice", "llama-server", "-m", str(lane.MODEL_FILE), "--host", "127.0.0.1",
                          "--port", str(lane.MODEL_PORT), "-a", "medgemma2-26b-a4b-Q4", *lane.SERVER_ARGS],
                         stdout=open(log, "w"), stderr=subprocess.STDOUT)
    for _ in range(600):
        if _up(url):
            return p
        if p.poll() is not None:
            raise SystemExit(f"llama-server exited; see {log}")
        time.sleep(1)
    raise SystemExit("llama-server did not come up")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chroma", required=True)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--log", default="/tmp/v6_lane_llama.log")
    ap.add_argument("--json", help="also write every answer here")
    ap.add_argument("questions", nargs="*")
    a = ap.parse_args()
    p = start_model(pathlib.Path(a.log))
    rows = []
    try:
        ln = lane.pinned_lane(a.chroma)
        for q in a.questions or QUESTIONS:
            t0 = time.perf_counter()
            out = ln(q)
            dt = time.perf_counter() - t0
            s = out["screen"]
            print(f"\n=== {q}\n[{out['label']}, {dt:.1f} s, model called: {out['model_called']}]")
            print("SPOKEN:", out["spoken"])
            if out["summary_problems"]:
                print("SUMMARY DROPPED:", out["summary_problems"])
                print("MODEL WROTE:", out.get("model_text"))
            print("SCREEN:\n" + (s.text() if s else "(none)"))
            rows.append({"question": q, "seconds": round(dt, 1), "label": out["label"], "spoken": out["spoken"],
                         "summary": out["summary"], "problems": out["summary_problems"],
                         "model_text": out.get("model_text"), "screen": s.text() if s else None})
    finally:
        if p is not None and not a.keep:
            p.send_signal(signal.SIGINT)
            p.wait(30)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()

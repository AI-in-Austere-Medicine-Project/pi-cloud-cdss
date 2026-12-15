"""Measure the passages the v6 lane shows (owner, beta session 2, 2026-12-14).

For the 80 bench questions (~/edgecdss-v6-bench/results/questions.json) and every question asked on the beta
(~/edgecdss-v6-beta/questions.jsonl, and the owner's notes in findings.jsonl), counts how many questions get a
treatment or management passage first, and how many show a passage of a kind never shown (v6_tidy.JUNK). The
passages are judged by this checkout's v6_tidy.kind; --checkout measures another checkout's lane with it, for
a before and after.

    python3 server/tools/v6_search_measure.py [--checkout PATH] [--json OUT]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parents[1]


def questions() -> list:
    qs = [(q["id"], q["query"]) for q in json.loads(
        (pathlib.Path.home() / "edgecdss-v6-bench/results/questions.json").read_text())["questions"]]
    seen = {q for _, q in qs}
    home = pathlib.Path(os.environ.get("V6_BETA_HOME", pathlib.Path.home() / "edgecdss-v6-beta"))
    for name in ("findings.jsonl", "questions.jsonl"):
        f = home / name
        for i, line in enumerate(f.read_text().splitlines() if f.exists() else [], 1):
            q = json.loads(line).get("question", "")
            if q and not q.startswith("(tap)") and q not in seen:
                seen.add(q)
                qs.append((f"BETA-{name[0]}{i}", q))
    return qs


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--checkout", help="measure this checkout's lane (default: this one)")
    ap.add_argument("--json", help="write every question's shown passages here")
    ap.add_argument("--questions", help="a JSON list of {id, q}: measure these questions instead")
    a = ap.parse_args(argv)
    spec = importlib.util.spec_from_file_location("measure_tidy", HERE / "v6_tidy.py")
    judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(judge)
    sys.path.insert(0, str(pathlib.Path(a.checkout).resolve() / "server" if a.checkout else HERE))
    import v6_bench_check as bc
    import v6_lane as lane
    import v6_router as vr
    import v6_packs
    v51 = os.environ.get("V6_CHROMADB", pathlib.Path.home() / "edgecdss-v6-beta/chromadb")
    refs = v6_packs.reference_indexes(public=False) if hasattr(v6_packs, "reference_indexes") else []
    ln = lane.Lane(lane.Search(v6_packs.library_index(v51)), None, vr.pinned_api(),   # the beta's setting
                   **({"reference": lane.Search(refs)} if refs else {}))
    rows = []
    qs = [(x["id"], x["q"]) for x in json.loads(pathlib.Path(a.questions).read_text())] if a.questions \
        else questions()
    for qid, q in qs:
        s = ln.screen_for(q) if hasattr(ln, "screen_for") else ln.build_screen(list(ln.search(q))[: ln.keep], q)
        kinds = [judge.kind(f.text, bc.drugs_named) for f in s.findings]
        rows.append({"id": qid, "q": q, "kinds": kinds,
                     "shown": [{"title": f.guideline, "page": f.page, "text": f.text,
                                "label": getattr(f, "label", "Protocol")} for f in s.findings]})
    first = sum(1 for r in rows if r["kinds"][:1] == [judge.TREATMENT])
    junk = sum(1 for r in rows if any(k in judge.JUNK for k in r["kinds"]))
    empty = sum(1 for r in rows if not r["kinds"])
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(rows, indent=1))
    print(f"questions {len(rows)}; treatment or management passage first {first}; "
          f"a junk passage shown {junk}; nothing shown {empty}")


if __name__ == "__main__":
    main()

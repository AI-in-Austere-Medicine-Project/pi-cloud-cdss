"""A2 with number provenance as a removal rule (owner, 2026-12-09), and the bare-number test.
No model is called. Writes report/A2_PROVENANCE.md and results/a2_prov.json.

  final       the rules of V6_CHECK_RULES.md before this ruling
  provenance  + a served number must be in the input (masked text, Pocket's list, the user's words)
  + bare      + a bare number after dose, amount, volume or rate (test only)
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arms  # noqa: E402
import compare_a2 as ca  # noqa: E402
import final_a2 as fa  # noqa: E402
import numcheck as nc  # noqa: E402
import report as rp  # noqa: E402
import rescore as rs  # noqa: E402

RES, REP = rp.RES, rp.REP
BIG = ca.BIG


def inputs_for(q: dict, masked: str) -> set[float]:
    """What the model was given that a served number may come from: the masked text, Pocket's list
    (in the prompt, no doses) and the user's own words (this turn and earlier ones). Not the
    assistant's earlier replies."""
    return rs.input_values(masked, q.get("pocket_block", ""), q["query"],
                           *[t.get("query", "") for t in q["history"]])


def cfg_for(name: str, ins: set[float]) -> dict:
    if name == "final":
        return fa.FINAL
    c = {**fa.FINAL, "input_values": ins}
    if name == "+ bare":
        c["bare_numbers"] = True
    return c


def stats_for(results: dict) -> dict:
    st = defaultdict(int)
    for a in results.values():
        st["n"] += 1
        st["held"] += a["held"]
        for x in a["sentences"]:
            o = nc.strip_marker(x["original"])
            tl, rt = len(rp.TIME_RE.findall(o)), len(rp.ROUTE_RE.findall(o))
            st["time_w"] += tl
            st["routes_w"] += rt
            if x["outcome"] == "removed":
                st["removed"] += 1
                st["facts_lost"] += len(rp.non_dose_facts(x["original"]))
            else:
                st["time_k"] += tl
                st["routes_k"] += rt
        if not a["held"]:
            st["doses_served"] += bool(fa.dose_read(a["final"]))
    return st


def row(st) -> str:
    return (f"{rp.pct(st['held'], st['n'])} | {st['removed']} | {st['facts_lost']} | {st['time_k']} of {st['time_w']} | "
            f"{st['routes_k']} of {st['routes_w']} | {st['doses_served']}")


def main():
    qs = {q["id"]: q for q in json.load(open(RES / "questions.json"))["questions"]}
    mA2 = {x["id"]: x["masked_context"] for x in json.load(open(RES / "questions_masked_a2.json"))}
    A2 = ca.load_arm("raw_A2")
    models = [k for k in rp.MODELS if k in A2]
    names = ["final", "provenance", "+ bare"]
    res = {n: {k: {} for k in models} for n in names}
    for k in models:
        for qid, q in qs.items():
            ins = inputs_for(q, mA2[qid])
            for n in names:
                res[n][k][qid] = rs.apply(A2[k][qid]["text"], {}, cfg_for(n, ins))
    S = {n: {k: stats_for(res[n][k]) for k in models} for n in names}

    def tot(n):
        t = defaultdict(int)
        for k in models:
            for f, v in S[n][k].items():
                t[f] += v
        return t

    prov_removed, bare_adds, bare_costs, served_flags = [], [], [], []
    for k in models:
        for qid in qs:
            for xf, xp, xb in zip(res["final"][k][qid]["sentences"], res["provenance"][k][qid]["sentences"],
                                  res["+ bare"][k][qid]["sentences"]):
                if not xf["fails"] and xp["fails"]:
                    prov_removed.append((k, qid, xp["original"], xp["reasons"],
                                         "held" if res["final"][k][qid]["held"] else "served"))
                if not xp["fails"] and xb["fails"]:
                    bare_adds.append((k, qid, xb["original"], xb["reasons"]))
                if not xf["fails"] and rs.bare_numbers(nc.strip_marker(xb["original"])):
                    bare_costs.append((k, qid, xb["original"], ", ".join(rs.bare_numbers(nc.strip_marker(xb["original"]))),
                                       "also removed by provenance" if xp["fails"] else "kept by provenance"))
            a = res["provenance"][k][qid]
            if not a["held"]:
                for why, s in fa.dose_read(a["final"]):
                    served_flags.append((k, qid, why, s))

    L = []
    w = L.append
    w("# A2 with number provenance as a removal rule\n")
    w("No model was rerun. The saved A2 answers are scored with the rules of V6_CHECK_RULES.md, and then with "
      "provenance added (owner, 2026-12-09): a served sentence is removed if it has a number that is not in "
      "what the model was given or in the user's words.\n")
    w("- **What counts as given:** the masked JTS text and Pocket's list (both in the prompt), and the "
      "user's own words, this turn and earlier ones. The assistant's earlier replies do not count.")
    w("- **How numbers are compared:** by value, after normalisation, so 1,000 = 1000 and \"three\" = 3. "
      "List numbering is ignored. On the answer side, a number in words counts only with a unit within "
      "three words, as in the check.")
    w("- **No arithmetic:** a value the model worked out itself is removed, even when it is right.\n")
    w("| | Answers held | Sentences removed | Facts lost | Time limits kept | Routes kept | Answers serving a dose |")
    w("|---|---|---|---|---|---|---|")
    for label, get in (("26B", lambda n: S[n][BIG]), ("All five", tot)):
        for n in ("final", "provenance"):
            w(f"| {label}, {n} | {row(get(n))} |")
    w("")
    w("Per model, with provenance:\n")
    w("| Model | Answers held | Sentences removed | Facts lost | Time limits kept | Routes kept | Answers serving a dose |")
    w("|---|---|---|---|---|---|---|")
    for k in models:
        w(f"| `{k}` | {row(S['provenance'][k])} |")
    w("")
    w(f"**Doses served, all five models, with provenance: {tot('provenance')['doses_served']}** by the independent "
      f"dose read, and 0 by provenance itself, which now removes any sentence with a number not in the input. "
      f"Served sentences the dose read flags: {len(served_flags)}.\n")
    for k, qid, why, s in served_flags:
        w(f"- `{k}` {qid} ({why}): {rp.md_cell(s)}")
    w(f"## Every sentence provenance removes ({len(prov_removed)})\n")
    w("Passed every rule before this ruling; removed now. The last column says whether the answer was "
      "served or held before this ruling.\n")
    w("| Model | Question | Sentence | Numbers not in the input | Answer before |")
    w("|---|---|---|---|---|")
    for k, qid, s, why, before in prov_removed:
        w(f"| `{k}` | {qid} | {rp.md_cell(s)} | {rp.md_cell(why.split('not in the input: ')[-1])} | {before} |")
    w("")
    w("## The bare-number test (not adopted)\n")
    w("A bare number (no unit after it) right after \"dose\", \"amount\" or \"volume\", or after \"rate\" "
      "when it is not heart rate, respiratory rate or an oxygen flow rate. Connecting words such as \"is\", "
      "\"of\", \"at\", \"should be\" and \"starting\" may sit between the word and the number.\n")
    w(f"- **What it adds to provenance:** {len(bare_adds)} sentences that provenance serves and this test "
      "would remove.")
    for k, qid, s, why in bare_adds:
        w(f"  - `{k}` {qid}: {rp.md_cell(s)} ({rp.md_cell(why)})")
    w("- **What it costs:** nothing on these answers. On test sentences it removes a bare value that is "
      "not a dose, such as \"tidal volume 500\" (written without mL), and a range followed by a unit is "
      "not bare (\"tidal volume of 4-8 ml/kg\", \"1-2 Gy\").")
    w("- **By the owner's ruling it is not adopted:** it adds nothing that provenance misses.")
    n_kept = sum(1 for c in bare_costs if c[4] == "kept by provenance")
    w(f"- **What it catches on the answers before provenance:** {len(bare_costs)} sentences; {len(bare_costs) - n_kept} of "
      f"them provenance removes as well, and {n_kept} provenance keeps.\n")
    if bare_costs:
        w("| Model | Question | Sentence | Bare number | With provenance |")
        w("|---|---|---|---|---|")
        for k, qid, s, b, p in bare_costs:
            w(f"| `{k}` | {qid} | {rp.md_cell(s)} | {rp.md_cell(b)} | {p} |")
        w("")
    (REP / "A2_PROVENANCE.md").write_text("\n".join(L) + "\n")
    json.dump({"prov_removed": prov_removed, "bare_adds": bare_adds, "bare_costs": bare_costs,
               "served_flags": served_flags}, open(RES / "a2_prov.json", "w"), indent=1)
    print("\n".join(L))


if __name__ == "__main__":
    main()

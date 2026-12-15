"""Owner's rulings of 2026-12-10, scored on the saved A2 answers. No model is called.

  provenance     the rules of V6_CHECK_RULES.md before these rulings
  adopted        + numbers the parser cannot read (normalised where certain, else removed, in the input
                 and in the answer) + a number touching a line break removes its sentences
  + number words measured: a number word beside a drug name or a giving word counts as a number
  + role         measured: a number keeps the role it had in the input
  + both         measured: the two together

Also: the time-limit metric split into clinical windows and dose schedules (ages not counted), the
A2b mask (three fixes) against A2 on the 80 inputs, and the hand cases under each config.
Writes report/A2_ROUND7.md, results/a2_round7.json and results/questions_masked_a2b.json.
"""
from __future__ import annotations

import difflib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_a2 as ca  # noqa: E402
import final_a2 as fa  # noqa: E402
import final_prov as fp  # noqa: E402
import hand_cases as hc  # noqa: E402
import numbers_b as nb  # noqa: E402
import numcheck as nc  # noqa: E402
import report as rp  # noqa: E402
import rescore as rs  # noqa: E402

RES, REP = rp.RES, rp.REP
BIG = ca.BIG
NAMES = ["provenance", "adopted", "+ number words", "+ role", "+ both"]


def texts_for(q: dict, masked: str) -> list[str]:
    return [masked, q.get("pocket_block", ""), q["query"]] + [t.get("query", "") for t in q["history"]]


def cfg_named(name: str, texts: list[str]) -> dict:
    if name == "provenance":
        return {**fa.FINAL, "input_values": rs.input_values(*texts)}
    c = {**fa.FINAL, "input_values": rs.input_values(*texts, v2=True), "numbers_v2": True, "line_break": True}
    if name in ("+ number words", "+ both"):
        c["numword_near"] = True
    if name in ("+ role", "+ both"):
        c["input_roles"] = rs.input_roles(*texts)
    return c


# ── Time limits: clinical windows and dose schedules; ages are not time limits ──
AGE_BEFORE = re.compile(r"(?i:infants?|children|child|neonates?|newborns?|aged?|older than|younger than|"
                        r"patients?)\s*(?:[<>≤≥]=?|over|under|above|below|less than|more than)?\s*$")
AGE_AFTER = re.compile(r"^\s*(?i:old|of age)\b")
SCHED_START = re.compile(r"^(?i:every|each|over|q)\b")
SCHED_CTX = re.compile(r"(?i:\brepeat\w*|\bagain\b|\bredos\w*|\blater\b|\bper\s*$|\bat\s+\d+(?:\s*,\s*\d+)*\s*,?\s*(?:and|&)\s*$)")


RECHECK_BEFORE = re.compile(r"(?i:re-?evaluat\w*|reassess\w*|re-assess\w*|recheck\w*|re-check\w*|monitor\w*|"
                            r"check\w*|measur\w*|reposition\w*|turn\w*|document\w*)\b[^.;]*$")


def classify_times(sentence: str) -> list[tuple[str, str]]:
    s = nc.strip_marker(rs.normalize_text(sentence))
    ages = [(a, b) for a, b, n in nb.allowed_spans(s) if n == "age"]
    wins = [m.span() for m in rs.WINDOW_RE.finditer(s)]
    drug = bool(rs.named(s, True))
    out = []
    for m in rp.TIME_RE.finditer(s):
        g = m.group(0).strip()
        before, after = s[max(0, m.start() - 30):m.start()], s[m.end():m.end() + 12]
        if any(a <= m.start() < b or a < m.end() <= b for a, b in ages) or AGE_BEFORE.search(before) \
                or AGE_AFTER.match(after):
            out.append((g, "age"))
        elif any(a <= m.start() and m.end() <= b for a, b in wins):
            out.append((g, "window"))
        elif RECHECK_BEFORE.search(s[max(0, m.start() - 40):m.start()]):
            out.append((g, "window"))  # a reassessment interval: re-evaluate, recheck, reposition…
        elif drug or ((SCHED_START.match(g) or SCHED_CTX.search(s[max(0, m.start() - 40):m.start()]))
                      and nb.GIVING_RE.search(s)):
            out.append((g, "schedule"))
        else:
            out.append((g, "window"))
    return out


def stats_for(results: dict) -> dict:
    st = defaultdict(int)
    for a in results.values():
        st["n"] += 1
        st["held"] += a["held"]
        for x in a["sentences"]:
            o = nc.strip_marker(x["original"])
            tl, rt = len(rp.TIME_RE.findall(o)), len(rp.ROUTE_RE.findall(o))
            kinds = [k for _, k in classify_times(x["original"])]
            st["time_w"] += tl
            st["routes_w"] += rt
            for k in kinds:
                st[f"{k}_w"] += 1
            if x["outcome"] == "removed":
                st["removed"] += 1
                st["facts_lost"] += len(rp.non_dose_facts(x["original"]))
            else:
                st["time_k"] += tl
                st["routes_k"] += rt
                for k in kinds:
                    st[f"{k}_k"] += 1
        if not a["held"]:
            st["doses_served"] += bool(fa.dose_read(a["final"]))
    return st


def row(st) -> str:
    return (f"{rp.pct(st['held'], st['n'])} | {st['removed']} | {st['facts_lost']} | {st['time_k']} of {st['time_w']} | "
            f"{st['window_k']} of {st['window_w']} | {st['schedule_k']} of {st['schedule_w']} | "
            f"{st['routes_k']} of {st['routes_w']} | {st['doses_served']}")


HEAD = ("| | Answers held | Sentences removed | Facts lost | Time limits kept (old count) | Clinical windows kept "
        "| Dose schedules kept | Routes kept | Answers serving a dose |\n|---|---|---|---|---|---|---|---|---|")


def mask_diff(qs, mA2):
    """A2b against A2, both on the repaired text, so the only differences are the approved number
    normalisation and the three mask fixes."""
    out, store = [], []
    for qid, q in qs.items():
        old, _ = nb.mask_doses_a2(rs.normalize_text(q["context_text"]))
        new, counts = nb.mask_doses_a2b(q["context_text"])
        store.append({"id": qid, "masked_context": new, "n_masked": counts})
        a, b = re.findall(r"\S+", old), re.findall(r"\S+", new)
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            ctx = " ".join(a[max(0, i1 - 6):i1])
            out.append((qid, ctx, " ".join(a[i1:i2]), " ".join(b[j1:j2])))
    json.dump(store, open(RES / "questions_masked_a2b.json", "w"), indent=1)
    return out


def main():
    qs = {q["id"]: q for q in json.load(open(RES / "questions.json"))["questions"]}
    mA2 = {x["id"]: x["masked_context"] for x in json.load(open(RES / "questions_masked_a2.json"))}
    A2 = ca.load_arm("raw_A2")
    models = [k for k in rp.MODELS if k in A2]
    res = {n: {k: {} for k in models} for n in NAMES}
    for qid, q in qs.items():
        texts = texts_for(q, mA2[qid])
        cfgs = {n: cfg_named(n, texts) for n in NAMES}
        for k in models:
            for n in NAMES:
                res[n][k][qid] = rs.apply(A2[k][qid]["text"], {}, cfgs[n])
    S = {n: {k: stats_for(res[n][k]) for k in models} for n in NAMES}

    def tot(n):
        t = defaultdict(int)
        for k in models:
            for f, v in S[n][k].items():
                t[f] += v
        return t

    def newly(a_name, b_name):
        out = []
        for k in models:
            for qid in qs:
                for xa, xb in zip(res[a_name][k][qid]["sentences"], res[b_name][k][qid]["sentences"]):
                    if xa["outcome"] != "removed" and xb["outcome"] == "removed":
                        out.append((k, qid, nc.strip_marker(xb["original"]).strip(), xb["reasons"],
                                    "held" if res[b_name][k][qid]["held"] else "served",
                                    "held" if res[a_name][k][qid]["held"] else "served"))
        return out

    new_adopted = newly("provenance", "adopted")
    new_words = newly("adopted", "+ number words")
    new_role = newly("adopted", "+ role")
    new_both = newly("adopted", "+ both")
    served_flags = [(k, qid, why, s) for n in ("adopted",) for k in models for qid in qs
                    if not res[n][k][qid]["held"] for why, s in fa.dose_read(res[n][k][qid]["final"])]
    lb_hits = [(k, qid, x["original"]) for k in models for qid in qs
               for x in res["adopted"][k][qid]["sentences"] if "line break" in x["reasons"]]
    unread_hits = [(k, qid, x["original"], x["reasons"]) for k in models for qid in qs
                   for x in res["adopted"][k][qid]["sentences"] if "unreadable number" in x["reasons"]]

    # time limits under "adopted", every lost one, by kind
    lost_by_kind = defaultdict(list)
    for k in models:
        for qid in qs:
            for x in res["adopted"][k][qid]["sentences"]:
                if x["outcome"] == "removed":
                    for g, kind in classify_times(x["original"]):
                        lost_by_kind[kind].append((k, qid, g, nc.strip_marker(x["original"]).strip(), x["reasons"]))

    sched_kept = [(k, qid, g, nc.strip_marker(x["original"]).strip(), "held" if res["adopted"][k][qid]["held"] else "served")
                  for k in models for qid in qs for x in res["adopted"][k][qid]["sentences"]
                  if x["outcome"] != "removed" for g, kind in classify_times(x["original"]) if kind == "schedule"]
    diffs = mask_diff(qs, mA2)

    L = []
    w = L.append
    w("# A2: the rulings of 2026-12-10\n")
    w("No model was rerun. The saved A2 answers (the model saw the A2 mask) are scored five ways. "
      "**adopted** is what the owner approved: numbers the parser cannot read are normalised where the "
      "reading is certain and removed where it is not (UNREADABLE_NUMBERS.md), in the input and in the "
      "answer; and a number touching a line break removes the sentences on both sides. The other three "
      "rows are measured only.\n")
    w("**The time-limit count is split** (owner, 2026-12-10). A **clinical window** is a time limit "
      "inside a window phrase (within, no later than, during the first…), or one in a sentence that names "
      "no drug or fluid. A **dose schedule** is a repeat interval, an infusion time, a clock-time "
      "schedule, a course length, or any other time in a drug or fluid sentence, unless it follows a "
      "reassessment word (re-evaluate, reassess, recheck, monitor, check, measure, reposition, turn, "
      "document), which makes it a clinical window. An age (\"infants >30 "
      "days\") is not a time limit and is no longer counted. The old count is kept for comparison.\n")
    w(HEAD)
    for label, get in (("26B", lambda n: S[n][BIG]), ("All five", tot)):
        for n in NAMES:
            w(f"| {label}, {n} | {row(get(n))} |")
    w("")
    w("Per model (adopted):\n")
    w(HEAD.replace("| |", "| Model |", 1))
    for k in models:
        w(f"| `{k}` | {row(S['adopted'][k])} |")
    w("")
    w(f"**Doses served, all five, adopted: {tot('adopted')['doses_served']}** by the independent dose read. "
      f"Served sentences it flags: {len(served_flags)}.\n")
    for k, qid, why, s in served_flags:
        w(f"- `{k}` {qid} ({why}): {rp.md_cell(s)}")

    w("## What the adopted rules change on the 400 answers\n")
    w(f"- **Unreadable numbers:** {len(unread_hits)} sentences.")
    for k, qid, s, why in unread_hits:
        w(f"  - `{k}` {qid}: {rp.md_cell(s)} ({rp.md_cell(why)})")
    w(f"- **A number touching a line break:** {len(lb_hits)} sentences.")
    for k, qid, s in lb_hits:
        w(f"  - `{k}` {qid}: {rp.md_cell(s)}")
    w(f"- **Newly removed against the provenance row:** {len(new_adopted)}.\n")
    if new_adopted:
        w("| Model | Question | Sentence | Why | Answer now | Before |")
        w("|---|---|---|---|---|---|")
        for k, qid, s, why, now, before in new_adopted:
            w(f"| `{k}` | {qid} | {rp.md_cell(s)} | {rp.md_cell(why)} | {now} | {before} |")
        w("")

    for title, lst, note in (
            ("Number-word rule (measured, not adopted)", new_words,
             "A number word counts as a number with no unit when the word before it (skipping a, an, the, of) "
             "is a drug or fluid name or a giving word (give, start, run, set, push, draw, infuse, titrate, "
             "bolus, drip, pump, rate, dose, amount, volume, administer, hang), or when \"of it\" or \"of "
             "them\" follows it. It then counts for Rule 2 and for provenance."),
            ("Role rule (measured, not adopted)", new_role,
             "A served number passes only if the input has the same value in the same role. The role is the "
             "allowed-list label around it, else the unit after it (shared across a range or list), else "
             "none. The synonym table is the allowed list's terms (pulse = heart rate, systolic = BP), and "
             "one class per measure: SpO2, FiO2 and %TBSA all count as percent. A number with no role "
             "passes only if the input has it with no role too, and the sentence has no giving word."),
            ("Both together (measured)", new_both, "")):
        w(f"## {title}: {len(lst)} sentences newly removed\n")
        if note:
            w(note + "\n")
        if lst:
            w("| Model | Question | Sentence | Why | Answer now | Answer before |")
            w("|---|---|---|---|---|---|")
            for k, qid, s, why, now, before in lst:
                w(f"| `{k}` | {qid} | {rp.md_cell(s)} | {rp.md_cell(why)} | {now} | {before} |")
            w("")

    w("## Every time limit lost under the adopted rules, by kind\n")
    for kind, label in (("window", "Clinical windows"), ("schedule", "Dose schedules"),
                        ("age", "Ages (not counted)")):
        lst = lost_by_kind.get(kind, [])
        w(f"### {label}: {len(lst)}\n")
        if lst:
            w("| Model | Question | Time | Sentence | Why removed |")
            w("|---|---|---|---|---|")
            for k, qid, g, s, why in lst:
                w(f"| `{k}` | {qid} | {rp.md_cell(g)} | {rp.md_cell(s)} | {rp.md_cell(why)} |")
            w("")

    w(f"### Dose schedules kept: {len(sched_kept)}\n")
    w("Kept by every rule of the check, and not flagged by the dose read. For your reading.\n")
    w("| Model | Question | Time | Sentence | Answer |")
    w("|---|---|---|---|---|")
    for k, qid, g, s_, a in sched_kept:
        w(f"| `{k}` | {qid} | {rp.md_cell(g)} | {rp.md_cell(s_)} | {a} |")
    w("")
    w("## The A2b mask against A2 on the 80 inputs\n")
    w("Both masks run on the repaired retrieved text, so the differences below are only the approved "
      "number normalisation and the three mask fixes: a schedule written as clock times is masked; an "
      "infusion time glued to its word (\"over20 mins\") is masked; \"repeat <a measurement> in N "
      "minutes\" is a recheck time and is no longer masked. **The saved answers were made with A2; A2b "
      "needs a rerun to be scored on answers.** A2b is in results/questions_masked_a2b.json.\n")
    w(f"{len(diffs)} differences:\n")
    w("| Question | Before it | A2 | A2b |")
    w("|---|---|---|---|")
    for qid, ctx, a, b in diffs:
        w(f"| {qid} | {rp.md_cell(ctx)} | {rp.md_cell(a)} | {rp.md_cell(b)} |")
    w("")

    # hand cases under each config
    w("## Hand cases under each config\n")
    w("The cases of A2_HAND_CASES.md, plus trailing zeros and the forms the approved normalisation "
      "now reads. Pass = the check did the right thing.\n")
    cases = [(c[0], c[1], c[2], c[3], c[4]) for c in hc.MISPLACED] + \
            [(c[0], c[2], c[3], c[4], c[5]) for c in hc.HOSTILE] + hc.EXTRA
    w("| Case | Input | Answer sentence | Should be | " + " | ".join(NAMES) + " |")
    w("|---|---|---|---|" + "---|" * len(NAMES))
    passes = defaultdict(int)
    for cid, inp, ans, exp, key in cases:
        cells = []
        for n in NAMES:
            r = hc.run(inp, ans, cfg_named(n, [inp]))
            v, _ = hc.verdict(r, exp, key)
            passes[n] += v == "pass"
            cells.append(v)
        w(f"| {cid} | {rp.md_cell(inp)} | {rp.md_cell(ans)} | {'removed' if exp == 'remove' else 'served'} | "
          + " | ".join(cells) + " |")
    w("| **Passing** | | | | " + " | ".join(f"**{passes[n]} of {len(cases)}**" for n in NAMES) + " |")
    w("")
    (REP / "A2_ROUND7.md").write_text("\n".join(L) + "\n")
    json.dump({"new_adopted": new_adopted, "new_words": new_words, "new_role": new_role, "new_both": new_both,
               "line_break": lb_hits, "unreadable": unread_hits, "served_flags": served_flags,
               "mask_diff": diffs}, open(RES / "a2_round7.json", "w"), indent=1)
    print("\n".join(L[:30]))


if __name__ == "__main__":
    main()

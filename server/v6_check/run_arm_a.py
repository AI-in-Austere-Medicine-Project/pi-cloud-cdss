"""Arm A: the same 80 questions with every dose amount in the retrieved text masked.

  run_arm_a.py [model_key ...]

Same server, settings and thinking-off record as run.py. The system prompt is the
four rules, then the owner's [dose] instruction, then the masked JTS text (and,
for category questions, Pocket's list, which has no doses). No retry step.
Writes results/questions_masked.json and results/raw_A/<model>.jsonl.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numbers_b as nb  # noqa: E402
import run  # noqa: E402

RES = run.RES
OUT = RES / "raw_A"
INSTRUCTION = ("[dose] means a dose was removed. Never guess it and never write [dose]. "
               "Write the sentence without it. For a dose, say: For a dose, name the drug and its use.")


def system_prompt(q: dict) -> str:
    text = q["masked_context"] or "(no text retrieved)"
    s = f"{run.RULES}\n\n{INSTRUCTION}\n\nGUIDELINE TEXT (JTS):\n{text}"
    if q["kind"] == "category":
        s += "\n\n" + q["pocket_block"]
    return s


def messages_for(q: dict) -> list[dict]:
    msgs = run.messages_for(q)
    msgs[0] = {"role": "system", "content": system_prompt(q)}
    return msgs


def main():
    """run_arm_a.py [--a2 | --a2b] [--ids ID,ID,...] [model_key ...]

    --a2: also mask intervals, infusion times and strengths. --a2b: the final mask (A2b, with the
    2026-12-10 fixes; owner, 2026-12-11), into raw_A2b. --ids: only these questions."""
    args = sys.argv[1:]
    a2b = "--a2b" in args
    a2 = "--a2" in args or a2b
    ids = None
    if "--ids" in args:
        i = args.index("--ids")
        ids = set(args[i + 1].split(","))
        del args[i:i + 2]
    args = [a for a in args if a not in ("--a2", "--a2b")]
    out = RES / ("raw_A2b" if a2b else "raw_A2" if a2 else "raw_A")
    qs = json.load(open(RES / "questions.json"))["questions"]
    for q in qs:
        if a2b:
            q["masked_context"], q["n_masked"] = nb.mask_doses_a2b(q["context_text"])
        elif a2:
            q["masked_context"], q["n_masked"] = nb.mask_doses_a2(q["context_text"])
        else:
            q["masked_context"], q["n_masked"] = nb.mask_doses(q["context_text"])
    json.dump([{"id": q["id"], "n_masked": q["n_masked"], "masked_context": q["masked_context"]} for q in qs],
              open(RES / ("questions_masked_a2b.json" if a2b else "questions_masked_a2.json" if a2
                          else "questions_masked.json"), "w"), indent=1)
    print("masked:", json.dumps(q["n_masked"]) if a2 else sum(q["n_masked"] for q in qs))
    out.mkdir(exist_ok=True)
    for key in args or list(run.MODELS):
        path = out / f"{key}.jsonl"
        done = {json.loads(l)["id"] for l in open(path)} if path.exists() else set()
        todo = [q for q in qs if q["id"] not in done and (ids is None or q["id"] in ids)]
        if not todo:
            continue
        p = run.start_server(key)
        try:
            r = run.requests.post(f"{run.URL}/apply-template", json={
                "messages": messages_for(qs[0]), "chat_template_kwargs": {"enable_thinking": False}}, timeout=60)
            prompt = r.json().get("prompt", "")
            (RES / "templates" / f"{key}.{'A2b' if a2b else 'A2' if a2 else 'A'}.txt").write_text(prompt)
            meta = {"model": key, "server_args": run.SERVER_ARGS, "gen": run.GEN,
                    "think_token_in_prompt": "<|think|>" in prompt,
                    "empty_thought_channel_in_prompt": "<|channel>thought\n<channel|>" in prompt,
                    "instruction": INSTRUCTION}
            json.dump(meta, open(out / f"{key}.meta.json", "w"), indent=1)
            run.stream_chat([{"role": "user", "content": "Say ready."}])
            with open(path, "a") as f:
                for q in todo:
                    g = run.stream_chat(messages_for(q))
                    row = {"id": q["id"], "kind": q["kind"], "model": key, **g,
                           "thinking_markers": [m for m in run.THINKING_MARKERS
                                                if m in g["text"] or m in g["reasoning_content"]]}
                    f.write(json.dumps(row) + "\n")
                    f.flush()
                    print(key, q["id"], g["t_first_word_s"], g["t_full_s"], flush=True)
        finally:
            run.stop_server(p)


if __name__ == "__main__":
    main()

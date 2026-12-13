"""The adopted number check and the A2b mask, run from the owner's Mac bench, pinned (v6 beta, 2026-12-13).

V6_CHECK_RULES.md appendix B names the bench as the reference implementation of sections 1 to 5.8: the
normalisation, the A2b mask (`numbers_b.mask_doses_a2b`) and the adopted check
(`rescore.apply` with `round7.cfg_named("adopted", inputs)`). The beta calls that code where it is, on the
Mac (V6_BENCH, default ~/edgecdss-v6-bench), rather than a retyped copy. The bench is not a git repository,
so every file it reads is pinned by sha256 in server/v6_bench_pin.json: a changed file stops the model lane
(Unavailable), it is never run unpinned.

Sections 5.9 (arithmetic), 5.10 (drugs not in Pocket), 6 and 6a are not in the bench: v6_lane.py has them.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import pathlib
import sys
import types

PIN_FILE = pathlib.Path(__file__).resolve().parent / "v6_bench_pin.json"
PIN = json.loads(PIN_FILE.read_text())

HOLD_TEXT = "For a dose, name the drug and its use."
NOT_IN_TEXT = "Not in the guidelines on this device."


class Unavailable(RuntimeError):
    """The bench is missing, or a file it reads is not the pinned file."""


def bench_dir() -> pathlib.Path:
    return pathlib.Path(os.environ.get("V6_BENCH", "~/edgecdss-v6-bench")).expanduser()


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mismatches(root: pathlib.Path | None = None) -> list:
    """The pinned files that are missing or changed under the bench."""
    root = root or bench_dir()
    out = []
    for rel, sha in PIN["files"].items():
        p = root / rel
        if not p.is_file() or _sha256(p) != sha:
            out.append(rel)
    return out


def verify(root: pathlib.Path | None = None) -> pathlib.Path:
    root = root or bench_dir()
    bad = mismatches(root)
    if bad:
        raise Unavailable(f"the bench at {root} is not the pinned bench: {', '.join(bad)}")
    return root


def available() -> bool:
    try:
        modules()
    except Unavailable:
        return False
    return True


@functools.lru_cache(maxsize=1)
def modules() -> types.SimpleNamespace:
    root = verify()
    sys.path.insert(0, str(root / "bench"))
    try:
        import numbers_b  # noqa: E402
        import numcheck  # noqa: E402
        import rescore  # noqa: E402
        import round7  # noqa: E402
    except Exception as e:  # pragma: no cover - a pinned bench that does not import
        raise Unavailable(f"the pinned bench does not import: {e}") from e
    assert numcheck.HOLD_TEXT == HOLD_TEXT and numcheck.NOT_IN_TEXT == NOT_IN_TEXT
    return types.SimpleNamespace(nc=numcheck, nb=numbers_b, rs=rescore, r7=round7)


def check(text: str, inputs: list) -> dict:
    """Sections 1 to 5.8 on `text`, with provenance read from `inputs` (the text the writer was given).
    The bench's result: {"final", "held", "sentences": [{"original", "outcome", ...}]}."""
    m = modules()
    return m.rs.apply(text, {}, m.r7.cfg_named("adopted", list(inputs)))


def split_checked(text: str, inputs: list | None = None) -> tuple:
    """(kept sentences, removed sentences), each as the check read it (normalised)."""
    r = check(text, inputs if inputs is not None else [text])
    kept = [x["original"] for x in r["sentences"] if x["outcome"] != "removed"]
    removed = [x["original"] for x in r["sentences"] if x["outcome"] == "removed"]
    return kept, removed


def mask(text: str) -> str:
    """The A2b mask (section 3): every dose amount becomes [dose]."""
    return modules().nb.mask_doses_a2b(text)[0]


def drugs_named(sentence: str) -> list:
    """Drugs and fluids the check's vocabulary finds (Pocket's names, drug_lexicon.json, fluids, blood)."""
    return modules().nc.drugs_named(sentence)


def sentences(text: str) -> list:
    """The check's sentence split, whole sentences only."""
    nc = modules().nc
    return [s.strip() for line in nc.split_sentences(text) for s in line if nc.is_sentence(s)]


def strip_marker(text: str) -> str:
    return modules().nc.strip_marker(text)


def normalize(text: str) -> str:
    return modules().rs.normalize_text(text)

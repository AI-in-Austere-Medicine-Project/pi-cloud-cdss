"""The adopted number check and the A2b mask, from server/v6_check/ (v6 beta; in the repo since 2026-12-15).

V6_CHECK_RULES.md appendix B names the bench as the reference implementation of sections 1 to 5.8: the
normalisation, the A2b mask (`numbers_b.mask_doses_a2b`) and the adopted check
(`rescore.apply` with `round7.cfg_named("adopted", inputs)`). That code ran from the bench folder on the Mac,
pinned by sha256; finding 14 (owner, 2026-12-15) moved it into the repo: server/v6_check/ holds the bench's
files byte for byte, except the data paths v6_check/PROVENANCE.json names. Nothing here reads the bench.

Sections 5.9 (arithmetic), 5.10 (drugs not in Pocket), 6 and 6a are not in the bench: v6_lane.py has them.
"""
from __future__ import annotations

import functools
import json
import pathlib
import re
import sys
import types

CHECK_DIR = pathlib.Path(__file__).resolve().parent / "v6_check"
PROVENANCE = json.loads((CHECK_DIR / "PROVENANCE.json").read_text())

HOLD_TEXT = "For a dose, name the drug and its use."
NOT_IN_TEXT = "Not in the guidelines on this device."


class Unavailable(RuntimeError):
    """The check does not import."""


def available() -> bool:
    try:
        modules()
    except Unavailable:
        return False
    return True


@functools.lru_cache(maxsize=1)
def modules() -> types.SimpleNamespace:
    if str(CHECK_DIR) not in sys.path:
        sys.path.insert(0, str(CHECK_DIR))
    try:
        import numbers_b  # noqa: E402
        import numcheck  # noqa: E402
        import rescore  # noqa: E402
        import round7  # noqa: E402
    except Exception as e:  # pragma: no cover - a check that does not import
        raise Unavailable(f"the number check does not import: {e}") from e
    for m in (numcheck, numbers_b, rescore, round7):
        if pathlib.Path(m.__file__).resolve().parent != CHECK_DIR:     # never a copy from elsewhere
            raise Unavailable(f"{m.__name__} imported from {m.__file__}, not {CHECK_DIR}")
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


_EXTRA_FILE = json.loads((pathlib.Path(__file__).resolve().parent / "v6_drug_names_extra.json").read_text())
EXTRA_NAMES = _EXTRA_FILE["names"]
AS_WRITTEN = _EXTRA_FILE.get("as_written", {})      # a brand, a misspelling or a misread letter -> the drug
# the owner's approved pairings (2026-12-21) are names too: found here, read as their drug by v6_pairings
PAIRED_NAMES = list(json.loads((pathlib.Path(__file__).resolve().parent / "v6_drug_pairings.json").read_text())["pairs"])
_EXTRA = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in sorted({*EXTRA_NAMES, *AS_WRITTEN, *PAIRED_NAMES}, key=len,
                                                                              reverse=True))
                    + r")(?![\w-])", re.I)
_AS_WRITTEN = {k.lower(): v for k, v in AS_WRITTEN.items()}


def drugs_named(sentence: str) -> list:
    """Drugs and fluids the check's vocabulary finds (Pocket's names, drug_lexicon.json, fluids, blood), then the
    names it does not know from v6_drug_names_extra.json (the drugs found by drug discovery, owner 2026-12-15 and
    2026-12-16). A name as a guideline writes it (as_written: "norepinepherine", "Ancef") is read as its drug."""
    found = list(modules().nc.drugs_named(sentence))
    have = {n.lower() for n in found}
    for m in _EXTRA.finditer(sentence or ""):
        n = m.group(1)
        if n == "TPA" or (n.lower() == "tpa" and n != "tPA"):
            continue                                   # "tPA" only as written: not the word "tpa" in a run
        n = _AS_WRITTEN.get(n.lower(), n)
        if n.lower() not in have:
            have.add(n.lower())
            found.append(n)
    return found


def sentences(text: str) -> list:
    """The check's sentence split, whole sentences only."""
    nc = modules().nc
    return [s.strip() for line in nc.split_sentences(text) for s in line if nc.is_sentence(s)]


def strip_marker(text: str) -> str:
    return modules().nc.strip_marker(text)


def normalize(text: str) -> str:
    return modules().rs.normalize_text(text)

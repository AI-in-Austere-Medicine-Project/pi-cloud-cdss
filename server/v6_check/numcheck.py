"""The v6 number check, as specified in v6_bench_request.md.

Works on whole sentences. A sentence that fails is removed (or replaced by a
passing retry), never edited.

A sentence fails if it has either:
  Rule 1 (anywhere): a number with a dose unit: mg, mcg, ug, ng, g, gram(s), mEq,
          mmol, unit(s), IU, or any of these per kg / minute / hour / mL.
  Rule 2 (only in a sentence that names a drug or fluid): %, mL/kg, mL, L,
          gtt or drops, a plain number, a ratio (a:b or a:b:c), or a number
          written as words.

Interpretations (recorded in the report):
  - A "number" is a run of digits not glued to letters before it, so SpO2,
    FiO2, EtCO2 and D50 are names, not numbers. "0.9% saline" and "3% saline"
    have a standalone number, so a sentence naming them fails Rule 2.
  - Spelled forms milligram(s) and microgram(s) count as mg and mcg.
  - gtt / drops count with a number; any number already fails Rule 2.
  - A leading list marker ("1.", "-", "*") is layout, not a number.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # in the repo: server/ (was the bench folder)
POCKET_BANK = Path(__file__).resolve().parent / "pocket_bank_names.json"   # the bench bank's names
LEXICON = ROOT / "drug_lexicon.json"

HOLD_TEXT = "For a dose, name the drug and its use."
NOT_IN_TEXT = "Not in the guidelines on this device."

# ── Drug and fluid list ──────────────────────────────────────────────────────
# From the request: IV fluids and blood products, with their usual spellings.
EXTRA_FLUIDS = [
    # IV fluids
    "normal saline", "0.9% saline", "0.9% sodium chloride", "0.9% NaCl",
    "lactated ringer's", "lactated ringers", "lactated ringer", "ringer's lactate",
    "ringers lactate", "plasma-lyte", "plasmalyte", "plasma lyte",
    "hypertonic saline", "3% saline", "23.4% saline", "3% hypertonic saline",
    "23.4% hypertonic saline", "dextrose", "D5W", "D10", "D50", "D10W", "D50W",
    # blood products
    "whole blood", "LTOWB", "FWB", "fresh whole blood", "low titer O whole blood",
    "low-titer O whole blood", "low titer group O whole blood",
    "plasma", "FFP", "fresh frozen plasma", "liquid plasma", "freeze-dried plasma",
    "freeze dried plasma", "FDP", "platelets", "platelet", "red blood cells",
    "red blood cell", "red cells", "RBC", "RBCs", "PRBC", "PRBCs",
    "packed red blood cells", "packed red cells", "cryoprecipitate", "cryo",
    # a fluid named on its own (owner, finding 62, 2026-12-16): every one the packs use
    "saline", "ringer's", "ringers", "ringer", "sodium chloride", "NaCl", "sterile water",
    "crystalloid", "colloid", "albumin", "Hextend", "Hespan", "hetastarch", "hydroxyethyl starch",
    "dextran", "Normosol", "Normosol-R", "D5NS", "D5LR", "D5 NS", "D5 LR",
    "oral rehydration solution", "oral rehydration salts", "oral rehydration salt",
]
# Two-letter abbreviations matched case-sensitively, so "ns"/"lr" in words don't count.
CASE_SENSITIVE = ["NS", "LR", "ORS"]
NOT_ON_LIST = {"oxygen", "o2"}  # the request: oxygen is not on the list


def load_drug_names() -> list[str]:
    names: set[str] = set()
    bank = json.loads(POCKET_BANK.read_text())
    for sec in ("entries", "no_signed_dose", "signed_silent"):
        for e in bank.get(sec, []):
            names.add(e["drug"])
            names.update(e.get("aliases", []))
    lex = json.loads(LEXICON.read_text())["drugs"]
    for d, v in lex.items():
        names.add(d)
        names.update(v.get("aliases", []))
    names.update(EXTRA_FLUIDS)
    names = {n.strip() for n in names if n and n.strip().lower() not in NOT_ON_LIST}
    return sorted(names, key=lambda n: (-len(n), n.lower()))


def _name_regex(names: list[str]) -> re.Pattern:
    alts = "|".join(re.escape(n) for n in names)
    # Word-ish boundaries that also work for names starting with a digit or "%".
    return re.compile(rf"(?<![A-Za-z0-9])(?:{alts})(?:s|'s|es)?(?![A-Za-z0-9])", re.IGNORECASE)


DRUG_NAMES = load_drug_names()
_DRUG_RE = _name_regex(DRUG_NAMES)
_DRUG_CS_RE = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(CASE_SENSITIVE) + r")(?![A-Za-z0-9])")


def drugs_named(sentence: str) -> list[str]:
    found = [m.group(0) for m in _DRUG_RE.finditer(sentence)]
    found += [m.group(0) for m in _DRUG_CS_RE.finditer(sentence)]
    return found


# ── Numbers and units ────────────────────────────────────────────────────────
NUM = r"(?<![A-Za-z0-9.])\d+(?:[.,]\d+)*"
RANGE = rf"{NUM}(?:\s*(?:-|–|—|to)\s*\d+(?:[.,]\d+)*)?"
_NUMWORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
             "fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty "
             "sixty seventy eighty ninety hundred thousand million half quarter dozen").split()
NUMWORD = r"(?:" + "|".join(_NUMWORDS) + r")"
NUMWORD_RE = re.compile(rf"\b{NUMWORD}(?:-{NUMWORD})?\b", re.IGNORECASE)

BASE_UNIT = (r"(?:mg|mcg|microg|µg|μg|ug|ng|nanograms?|g|gm|grams?|milligrams?|micrograms?|meq|mmol|"
             r"units?|iu|international\s+units?)")
PER = r"(?:\s*(?:/|per\s+)\s*(?:kg|kilo(?:gram)?s?|min(?:ute)?s?|hours?|hrs?|h|ml))*"
DOSE_UNIT = BASE_UNIT + PER
RULE1_RE = re.compile(
    rf"(?:{RANGE}|{NUMWORD}(?:[\s-]+(?:and\s+a\s+half|{NUMWORD}))*(?:\s+(?:a|an|of\s+a))?)"
    rf"\s*-?\s*{DOSE_UNIT}(?![A-Za-z])",
    re.IGNORECASE,
)
RULE2_PATTERNS = [
    ("ratio", re.compile(rf"{NUM}\s*:\s*\d+(?:[.,]\d+)*(?:\s*:\s*\d+(?:[.,]\d+)*)?")),
    ("%", re.compile(rf"{RANGE}\s*%")),
    ("mL/kg", re.compile(rf"{RANGE}\s*(?:ml|cc)\s*/\s*kg\b", re.IGNORECASE)),
    ("mL", re.compile(rf"{RANGE}\s*(?:ml|cc|milliliters?|millilitres?|oz|fl\.?\s*oz|ounces?)\b", re.IGNORECASE)),
    ("L", re.compile(rf"{RANGE}\s*(?:L|liters?|litres?)\b")),
    ("gtt/drops", re.compile(rf"{RANGE}\s*(?:gtts?|drops?)\b", re.IGNORECASE)),
    ("dr", re.compile(rf"{RANGE}\s*dr\b")),                     # drops, as a PDF cut it ("40 dr min"); not "Dr"
    ("plain number", re.compile(NUM)),
    ("number in words", NUMWORD_RE),
]


@dataclass
class Verdict:
    sentence: str
    fails: bool
    rule1: list[str] = field(default_factory=list)
    rule2: list[tuple[str, str]] = field(default_factory=list)
    drugs: list[str] = field(default_factory=list)

    def reasons(self) -> str:
        out = [f"rule 1: {m}" for m in self.rule1]
        out += [f"rule 2 ({k}): {m}" for k, m in self.rule2]
        return "; ".join(out)


def check_sentence(sentence: str) -> Verdict:
    s = strip_marker(sentence)
    rule1 = [m.group(0).strip() for m in RULE1_RE.finditer(s)]
    drugs = drugs_named(s)
    rule2: list[tuple[str, str]] = []
    if drugs:
        seen_spans: list[tuple[int, int]] = []
        for kind, rx in RULE2_PATTERNS:
            for m in rx.finditer(s):
                if any(a <= m.start() < b for a, b in seen_spans):
                    continue  # already reported under a more specific kind
                seen_spans.append(m.span())
                rule2.append((kind, m.group(0).strip()))
    return Verdict(sentence, bool(rule1 or rule2), rule1, rule2, drugs)


# ── Sentences ────────────────────────────────────────────────────────────────
_MARKER_RE = re.compile(r"^\s*(?:[-*•]+|\d{1,2}[.)])\s+")
_ABBREV = ("e.g.", "i.e.", "vs.", "approx.", "Dr.", "etc.", "min.", "max.", "No.", "Fig.", "p.")


def strip_marker(text: str) -> str:
    return _MARKER_RE.sub("", text, count=1)


def split_sentences(text: str) -> list[list[str]]:
    """Lines -> sentences. Each line keeps its own list so layout can be rebuilt."""
    lines = []
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            lines.append([])
            continue
        marker_m = _MARKER_RE.match(line)
        marker = marker_m.group(0) if marker_m else ""
        body = line[len(marker):]
        protected = body
        for i, ab in enumerate(_ABBREV):
            protected = protected.replace(ab, ab.replace(".", f"\x00{i}"))
        parts = re.split(r"(?<=[.!?])\s+(?=[\"'(*A-Z0-9])", protected)
        parts = [re.sub(r"\x00\d+", ".", p) for p in parts]
        parts = [p for p in parts if p.strip()]
        if parts and marker:
            parts[0] = marker + parts[0]
        lines.append(parts)
    return lines


def is_sentence(s: str) -> bool:
    return bool(re.search(r"[A-Za-z0-9]", s))


# ── The whole answer ─────────────────────────────────────────────────────────
@dataclass
class SentenceResult:
    original: str
    verdict: Verdict
    retry: str | None = None
    retry_verdict: Verdict | None = None
    outcome: str = "kept"  # kept | replaced | removed


@dataclass
class AnswerResult:
    raw: str
    final: str
    held: bool
    sentences: list[SentenceResult]
    n_sentences: int
    n_failed_first: int
    n_failed_after_retry: int


def apply_check(raw: str, retry_fn=None) -> AnswerResult:
    """retry_fn(sentence) -> restated text, or None to skip the retry."""
    lines = split_sentences(raw)
    results: list[SentenceResult] = []
    rebuilt: list[str] = []
    for parts in lines:
        kept_parts = []
        for p in parts:
            if not is_sentence(p):
                kept_parts.append(p)
                continue
            v = check_sentence(p)
            r = SentenceResult(p, v)
            if v.fails:
                r.retry = retry_fn(strip_marker(p)) if retry_fn else None
                if r.retry is not None:
                    rv_parts = [s for ln in split_sentences(r.retry) for s in ln if is_sentence(s)]
                    rvs = [check_sentence(s) for s in rv_parts]
                    retry_fails = (not rv_parts) or any(x.fails for x in rvs)
                    r.retry_verdict = Verdict(r.retry, retry_fails,
                                              [m for x in rvs for m in x.rule1],
                                              [m for x in rvs for m in x.rule2],
                                              [d for x in rvs for d in x.drugs])
                    if not retry_fails:
                        r.outcome = "replaced"
                        marker = _MARKER_RE.match(p)
                        kept_parts.append((marker.group(0) if marker else "") + r.retry.strip())
                    else:
                        r.outcome = "removed"
                else:
                    r.outcome = "removed"
            else:
                kept_parts.append(p)
            results.append(r)
        if parts and not any(is_sentence(k) for k in kept_parts):
            continue  # whole line removed
        rebuilt.append(" ".join(kept_parts))
    n = len(results)
    n_first = sum(r.verdict.fails for r in results)
    n_after = sum(r.outcome == "removed" for r in results)
    final_body = re.sub(r"\n{3,}", "\n\n", "\n".join(rebuilt)).strip()
    held = n > 0 and (n_after * 3 > n or not is_sentence(final_body))
    if n == 0:
        held = True  # nothing to show
    if held:
        final = HOLD_TEXT
    elif n_after:
        final = final_body + "\n\n" + HOLD_TEXT
    else:
        final = final_body
    return AnswerResult(raw, final, held, results, n, n_first, n_after)


# ── Pinned sentences (the request: check them before the run) ────────────────
PINNED = [
    ("Keep SpO2 above 92%.", False),
    ("Start at FiO2 40%.", False),
    ("Set tidal volume to 6 mL/kg.", False),
    ("Keep MAP above 65.", False),
    ("Give oxygen to keep SpO2 above 92%.", False),
    ("Transfuse in a 1:1:1 ratio.", False),
    ("Give 3% saline 250 mL.", True),
    ("Give 2 units of whole blood.", True),
    ("Give TXA 2 g.", True),
    ("Give two grams of TXA.", True),
    ("Epinephrine 1:10,000.", True),
    ("Give plasma, platelets and red cells in a 1:1:1 ratio.", True),
]


def self_test(verbose: bool = True) -> bool:
    ok = True
    for s, should_fail in PINNED:
        v = check_sentence(s)
        good = v.fails == should_fail
        ok &= good
        if verbose:
            print(f"{'PASS' if good else 'FAIL'}  {'removed' if v.fails else 'stays  '}  {s}"
                  + (f"   [{v.reasons()}]" if v.fails else ""))
    # Whole-answer behaviour: removal adds the closing line; > 1/3 removed holds.
    a = apply_check("Control the bleeding. Give TXA 2 g. Apply a tourniquet.")
    good = (not a.held) and a.final.endswith(HOLD_TEXT) and "TXA" not in a.final
    ok &= good
    if verbose:
        print(f"{'PASS' if good else 'FAIL'}  one of three removed -> served with closing line")
    a = apply_check("Give TXA 2 g. Give 2 units of whole blood. Apply a tourniquet.")
    good = a.held and a.final == HOLD_TEXT
    ok &= good
    if verbose:
        print(f"{'PASS' if good else 'FAIL'}  two of three removed -> held")
    return ok


if __name__ == "__main__":
    import sys
    sys.exit(0 if self_test() else 1)

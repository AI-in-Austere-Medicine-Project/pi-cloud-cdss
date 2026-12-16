"""An independent reader of the spoken summary against the screen, for the pinned tests.

It is not the build's rule: V6_CHECK_RULES.md section 6a is the spec. Like bench/flagged/r1.py, it reads
what was served and says which rule it breaks. Its lists are finite, and it fails closed where 6a does.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import r1  # bench/flagged: the drugs not in Pocket and the R1 reader

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent.parent
POCKET = json.loads((HERE.parent / "flagged" / "pocket_drugs.json").read_text())       # drug -> aliases
_LEX = json.loads((HERE.parent.parent / "drug_lexicon.json").read_text())["drugs"]   # server/drug_lexicon.json

FLUIDS = ["normal saline", "saline", "lactated ringer's", "lactated ringers", "LR", "NS", "Plasma-Lyte",
          "hypertonic saline", "whole blood", "plasma", "platelets", "red cells", "packed red blood cells",
          "cryoprecipitate", "crystalloid", "colloid",
          # a fluid named on its own (owner, finding 62, 2026-12-16)
          "ringer's", "ringers", "ringer", "sodium chloride", "NaCl", "sterile water", "albumin", "Hextend", "Hespan",
          "hetastarch", "dextran", "Normosol", "D5NS", "D5LR", "oral rehydration solution", "oral rehydration salts"]

# name -> canonical, so an alias matches its drug (TXA is tranexamic acid)
CANON: dict[str, str] = {}
for d, al in POCKET.items():
    for w in [d, *al]:
        CANON[w.lower()] = d
for d, v in _LEX.items():
    for w in [d, *v.get("aliases", [])]:
        CANON.setdefault(w.lower(), d)
for d in r1.NOT_IN_POCKET:
    CANON.setdefault(d.lower(), d)
for f in FLUIDS:
    CANON.setdefault(f.lower(), f.lower())
CANON.setdefault("txa", "tranexamic acid")
CANON.setdefault("tranexamic acid", "tranexamic acid")
IN_POCKET = {d.lower() for d in POCKET}

_names = sorted(CANON, key=len, reverse=True)
DRUG = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in _names) + r")(?![\w-])", re.I)

ACTIONS = ["needle decompression", "decompress", "chest seal", "tube thoracostomy", "chest tube",
           "finger thoracostomy", "tourniquet", "wound packing", "pack the wound", "pressure dressing",
           "direct pressure", "junctional", "pelvic binder", "splint", "escharotomy", "fasciotomy",
           "cricothyrotomy", "cric", "intubat", "airway", "bag-valve-mask", "ventilat", "oxygen",
           "cool", "irrigat", "elevat", "warm", "hypothermia prevention", "dressing", "cover the burn",
           "dialysis", "ecg", "cardiac monitor", "monitor", "reassess", "evacuat", "transfus",
           "fluid resuscitation", "resuscitat", "catheter", "urine output"]
ACTION = re.compile(r"(?<![\w-])(" + "|".join(re.escape(a) for a in ACTIONS) + r")\w*", re.I)
INSTRUCTS = re.compile(r"\b(give|start|apply|place|perform|insert|use|consider|begin|administer|put|pack)\b", re.I)

UNIT = r"(?:mg|mcg|microg|oz|ounces?|dr|µg|ng|nanograms?|micrograms?|milligrams?|grams?|g|meq|mmol|units?|iu|ml|millilit(?:er|re)s?|l|lit(?:er|re)s?|drops|gtt)"
NUMWORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
            "sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred "
            "thousand half").split()
NUM = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?|" + "|".join(NUMWORDS) + r")(?![\w])", re.I)
DOSE_UNIT = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?|" + "|".join(NUMWORDS) + r")\s*(?:-|to)?\s*" + UNIT + r"\b", re.I)
RATE = re.compile(r"(\d|\b(?:" + "|".join(NUMWORDS) + r")\b).{0,25}?(/\s*h(?:r|our)?\b|/\s*min\b|per (?:hour|minute|min|hr)\b|an hour\b|a minute\b)"
                  r"|\b(?:drip|infusion)\b.{0,30}\d|\d.{0,30}\b(?:drip|infusion)\b", re.I)
AMOUNT_WORDS = re.compile(r"\b(dos(?:e|es|ing|age)|the usual|the full|the maximum|a loading|double|half the)\b", re.I)
ARITH = re.compile(r"\b(multipl\w*|times|divided by)\b|\d\s*[×x*]\s*\d|=", re.I)

NEXT_STEP = "Say a drug name for the dose."
ON_SCREEN = "The full findings are on the screen."
REFERENCE = "Reference, not protocol."
NOTHING = "Not in the guidelines on this device."
FIXED = {NEXT_STEP, ON_SCREEN, REFERENCE, NOTHING, "Also on the screen: reference, not protocol."}
CODE_LINE = re.compile(r"^(?:(?:The findings also name|Pocket does not carry) |Also on the screen: reference, not protocol\.$)")
# 6a.4, code's lines; the Reference line too (the WMS pack, owner 2026-12-15)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text or "") if s.strip()]


def drugs_in(text: str) -> set[str]:
    return {CANON[m.group(1).lower()] for m in DRUG.finditer(text or "")}


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").lower())


def problems(answer) -> list[str]:
    """What the summary breaks (V6_CHECK_RULES.md 6a.2 to 6a.4), or [] when it passes."""
    out: list[str] = []
    if answer.label == "Signed":
        if answer.summary:
            out.append("a signed card is summarised")
        return out
    s = answer.summary
    if not s:
        return ["no summary"]
    if answer.screen is None:
        return ["no screen"]
    screen = answer.screen.text()
    screen_n = _norm(screen)
    sents = sentences(s)
    # Code's drug lines (6a.4) are added after the check and do not count toward rule 6 (owner, 2026-12-15)
    counted = [x for x in sents if not CODE_LINE.match(x)]
    if len(counted) > 4:
        out.append(f"too long: {len(counted)} sentences")
    if s.strip() == NOTHING:
        return out
    titles = [_norm(f.guideline) for f in answer.screen.findings]
    on_screen_drugs = drugs_in(screen)
    for x in sents:
        if x in FIXED:
            continue
        if DOSE_UNIT.search(x):
            out.append(f"dose or amount: {x}")
        if RATE.search(x):
            out.append(f"rate: {x}")
        if AMOUNT_WORDS.search(x):
            out.append(f"dose word: {x}")
        if ARITH.search(x):
            out.append(f"arithmetic: {x}")
        if r1.violations(x):
            out.append(f"not in Pocket, more than name and use: {x}")
        for d in drugs_in(x) - on_screen_drugs:
            out.append(f"drug not on screen: {d}")
        for m in ACTION.finditer(x):
            if m.group(1).lower() not in screen_n:
                out.append(f"action not on screen: {m.group(1)}")
        if INSTRUCTS.search(x) and not drugs_in(x) and not ACTION.search(x):
            out.append(f"an instruction the reader cannot name: {x}")
        for m in NUM.finditer(x):
            if not re.search(r"(?<![\w.])" + re.escape(m.group(1).lower()) + r"(?![\w])", screen_n):
                out.append(f"number not on screen: {m.group(1)}")
        g = re.search(r"\bin the (.+?) guideline", x, re.I)
        if g and not any(_norm(g.group(1)) in t for t in titles):
            out.append(f"guideline not on screen: {g.group(1)}")
    named = drugs_in(" ".join(x for x in sents if x not in FIXED))
    pocket_named = {d for d in named if d.lower() in IN_POCKET}
    if pocket_named and sents[-1] != NEXT_STEP:
        out.append("names a drug in Pocket but does not end with the next step")
    if not pocket_named and NEXT_STEP in sents:
        out.append("next step with no drug in Pocket named")
    if answer.label == "Reference" and sents[0] != REFERENCE:
        out.append("a Reference answer does not say so first")
    return out

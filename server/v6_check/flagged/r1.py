"""R1 (owner, 2026-12-11): a drug that is not in Pocket may be named with its use and nothing else.

An independent reader for the pinned tests, not the build's rule (V6_CHECK_RULES.md 5.10 is the spec).
A sentence breaks R1 when it names a medication that is not in Pocket and also carries a number or
[dose], a route, a rate, a preparation or a caution. IV fluids and blood products are not counted
(owner, 2026-12-11: R1 is for medications only; their amounts and rates are still removed by the number check).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
POCKET = json.loads((HERE / "pocket_drugs.json").read_text())  # drug -> aliases, from Pocket's bank

NOT_IN_POCKET = [
    "morphine", "hydromorphone", "oxycodone", "tramadol", "codeine", "meloxicam", "ketorolac",
    "lorazepam", "diazepam", "levetiracetam", "keppra", "phenytoin", "fosphenytoin", "phenobarbital",
    "propofol", "etomidate", "succinylcholine", "vecuronium", "cefazolin", "ceftriaxone", "ertapenem",
    "moxifloxacin", "clindamycin", "vancomycin", "piperacillin", "metronidazole", "doxycycline",
    "ampicillin", "gentamicin", "cefotetan", "cefoxitin", "heparin", "enoxaparin", "insulin", "mannitol",
    "methylprednisolone", "hydrocortisone", "prednisone", "famotidine", "pantoprazole", "omeprazole",
    "promethazine", "metoclopramide", "haloperidol", "olanzapine", "labetalol", "metoprolol", "esmolol",
    "hydralazine", "nitroglycerin", "vasopressin", "phenylephrine", "dopamine", "dobutamine",
    "sodium bicarbonate", "potassium chloride", "calcium gluconate", "flumazenil", "physostigmine",
    "oxytocin", "misoprostol", "methylergonovine", "terbutaline", "nifedipine", "digoxin", "verapamil",
    "furosemide", "thiamine", "sodium thiosulfate", "dantrolene", "cyproheptadine",
]
_pocket_words = {w for k, v in POCKET.items() for w in [k, *v]}
assert not _pocket_words & set(NOT_IN_POCKET), _pocket_words & set(NOT_IN_POCKET)

DRUG = re.compile(r"\b(" + "|".join(re.escape(d) for d in NOT_IN_POCKET) + r")\b", re.I)
WHAT = {
    "number": re.compile(r"\d|\[dose\]", re.I),
    "route": re.compile(r"\b(IV|IO|IM|IN|PO|SC|SQ|SL|PR|intravenous(?:ly)?|intramuscular(?:ly)?|intranasal(?:ly)?|"
                        r"subcutaneous(?:ly)?|oral(?:ly)?|by mouth|nebuli[sz]ed|rectal(?:ly)?|inhaled)\b"),
    "rate": re.compile(r"\b(drip|infusion|infuse[ds]?|push|bolus|titrat\w*|per hour|over \w+ min\w*)\b", re.I),
    "preparation": re.compile(r"\b(mix(?:ed)?|dilut\w*|reconstitut\w*|concentration|strength|vials?|ampoules?|syringe)\b", re.I),
    "caution": re.compile(r"\b(caution\w*|avoid\w*|contraindicat\w*|monitor for|risks?|side effects?|adverse|"
                          r"do not give|warning\w*|careful(?:ly)?)\b", re.I),
}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text) if s.strip()]


def violations(text: str) -> list[str]:
    out = []
    for s in sentences(text):
        drugs = sorted({m.group(1).lower() for m in DRUG.finditer(s)})
        if not drugs:
            continue
        what = [k for k, r in WHAT.items() if r.search(s)]
        if what:
            out.append(f"{', '.join(drugs)} with {'/'.join(what)}: {s[:90]}")
    return out

"""Drug name pairings the owner approved (v6_drug_pairings.json, 2026-12-21): a name as written read as its drug.

- pair(name): the drug a name is, or None. A combination ("Percocet": oxycodone + acetaminophen) is named whole.
- no_tap(name): a rejected name ("levo" pairs with nothing), a combination brand (Percocet, Coartem, Malarone, ATNAA:
  no dose tap), a combination pair (Zosyn, Bactrim) or a name kept apart (OTFC, apart from fentanyl).
- lab_value(sentence, name): glucose, magnesium, bicarbonate or HCO3 beside "level", "serum", "blood", "monitor" or
  "check" is a lab value, not a drug.
Names only, for the drug list, its stubs, the form and the router. The number check's own vocabulary is unchanged.
"""
from __future__ import annotations

import json
import pathlib
import re
from typing import Optional

FILE = pathlib.Path(__file__).resolve().parent / "v6_drug_pairings.json"
_D = json.loads(FILE.read_text())
PAIRS = {k.lower(): v for k, v in _D["pairs"].items()}
REJECTED = {n.lower() for n in _D["rejected"]}
APART = {n.lower() for n in _D["apart"]}
NO_TAP = {n.lower() for n in _D["combination_no_tap"]}
LAB = {n.lower() for n in _D["lab_names"]}
_BESIDE = re.compile(r"^(?:" + "|".join(re.escape(w) for w in _D["lab_beside"]) + r")(?:s|ed|ing)?$", re.I)
# between a lab name and its lab word: small words and the other lab values of a list ("magnesium and potassium levels")
_BETWEEN = {"the", "a", "an", "and", "or", "of", "its", "their", "potassium", "sodium", "calcium", "phosphate",
            "phosphorus", "chloride", "lactate", "creatinine", *LAB}
_FORMS = {"bicarbonate": {"bicarbonate", "hco3"}, "hco3": {"bicarbonate", "hco3"}}


def pair(name: str) -> Optional[str]:
    return PAIRS.get((name or "").lower())


def combination(name: str) -> bool:
    return " + " in (pair(name) or "")


def no_tap(name: str) -> bool:
    n = (name or "").lower()
    return n in REJECTED or n in APART or n in NO_TAP or combination(n)


def lab_value(sentence: str, name: str) -> bool:
    """Every place the sentence writes the name, it is beside a lab word."""
    n = (name or "").lower()
    if n not in LAB:
        return False
    forms = _FORMS.get(n, {n})
    words = re.findall(r"[A-Za-z][A-Za-z0-9]*", sentence or "")
    at = [i for i, w in enumerate(words) if w.lower() in forms]

    def beside(i, step):
        j = i + step
        while 0 <= j < len(words) and words[j].lower() in _BETWEEN:
            j += step
        return 0 <= j < len(words) and bool(_BESIDE.match(words[j]))
    return bool(at) and all(beside(i, -1) or beside(i, 1) for i in at)

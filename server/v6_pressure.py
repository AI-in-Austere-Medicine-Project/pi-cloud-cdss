"""A low blood pressure as the medic says it: one list for the hemorrhagic shock card and the allergy question (owner, 2027-01-01;
finding 177). Low is a systolic under 90. Words only: no model, no drug, no dose.

The forms the code read before ("BP 78/44", "systolic is 80") are read as they were, by v6_rule0.systolic_under_90 and the allergy
words, so no card is lost. The forms added here are not read when denied, feared, aimed for or past."""
from __future__ import annotations

import re


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_WORD = r"(?:blood\s+pressure|bp|b\.p\.|pressures?|systolic|sbp)"
_IS = r"(?:(?:'s|is|was|now|of|at|only|just|about|around|like|maybe|reading|reads|running|sitting|down\s+to|dropped\s+to|dropping\s+to)\s*|[:=]\s*)*"
_UNIT = r"(?!\s*(?:/|over\b|-|%|s\b|percent|sec\w*|seconds?|min\w*|hours?|hrs?|days?|years?|yrs?|months?|weeks?|times|mg|mcg|ml|kg|kilos?|lbs?|pounds?|mm\b|french|fr\b)|\d|\.\d)"
_LOW = r"([3-8]\d)"
# "78/40", "80 over palp", "80 palp": the top number alone says it is a pressure
_PAIR = _rx(r"(?<![\w./-])([4-8]\d)\s*(?:/|\s+over\s+)\s*(\d{2})(?![\w/]|\.\d|\s*%)")
_PALP = _rx(rf"(?<![\w./-]){_LOW}\s*(?:/|over|by)?\s*(?:palp\w*)\b")
_AFTER = _rx(rf"\b{_WORD}\s*{_IS}(?<![\w./-]){_LOW}{_UNIT}")
_BEFORE = _rx(rf"(?<![\w./-]){_LOW}\s+(?:systolic|sbp)\b")
_IN_THE = _rx(rf"\b{_WORD}\s*{_IS}(?:in|into)\s+the\s+(?:(?:low|mid|high|upper)[\s-]+)?(?:[4-8]0|forties|fifties|sixties|seventies|eighties)(?:'?s)?\b")
# Said with no number. The allergy question's words, but for "shock"
WORDS = (r"\bhypotensi\w*|\b(?:bp|blood\s+pressure|pressure)\s+(?:(?:is|was|now|very|really|getting)\s+)*(?:low|dropping|falling|dropped|tanking|crashing|in\s+the\s+(?:toilet|tank))\b"
         r"|\blow\s+(?:bp|blood\s+pressure|pressure)\b")
_WORDS = _rx(WORDS)
# No pressure to be had is a low one (e). Not when the cuff is the reason, and not pressure held on a wound
_NONE = _rx(r"\b(?:can'?t|cannot|can\s+not|couldn'?t|could\s+not|unable\s+to|not\s+able\s+to)\s+(?:get|obtain|find|read|take|measure|hear)\s+"
            r"(?:(?:a|an|his|her|their|the|any)\s+(?:blood\s+pressure|bp|pressure)|blood\s+pressure|bp)\b(?!\s*(?:cuff|dressing|bandage|on\b))")
_CUFF = _rx(r"\bcuff\b[^,.;!?]*\b(?:broke\w*|won'?t|will\s+not|not\s+work\w*|doesn'?t|isn'?t|dead|busted|bad|failed)\b|\b(?:broken|busted|bad|dead)\s+(?:bp\s+)?cuff\b|\bno\s+(?:bp\s+)?cuff\b")

# Before it, in the same clause: denied, past, feared or aimed for
_NOT = _rx(r"(?:\b(?:no|not|never|denies|without|isn'?t|wasn'?t|aren'?t)\s+(?:(?:a|an|any|longer|really|that|very)\s+){0,2}"
           r"|\b(?:history\s+of|hx\s+of|h/o|permissive|target(?:ing)?|goal|keep\w*|maintain\w*|aim\w*|titrat\w*|until|if|should|risk\s+of|prevent\w*|avoid\w*|watch\w*\s+for)\b[^,.;!?]*)$")
_OTHER_PAIR = _rx(r"\b(?:insulin|mix\w*|ratio|nitrous|nitrox|cpr)\b")


def _said(rx: re.Pattern, t: str):
    return (m for m in rx.finditer(t) if not _NOT.search(re.split(r"[,;!?]|\.(?!\d)", t[:m.start()])[-1]))


def low(text: str) -> bool:
    """The turn states a low pressure now."""
    import v6_rule0
    t = " ".join((text or "").replace("\u2019", "'").split())
    if v6_rule0.systolic_under_90(t):
        return True
    if any(int(m.group(2)) < int(m.group(1)) and int(m.group(2)) >= 15 for m in _said(_PAIR, t)) and not _OTHER_PAIR.search(t):
        return True
    if any(True for rx in (_PALP, _AFTER, _BEFORE, _IN_THE, _WORDS) for _ in _said(rx, t)):
        return True
    return not _CUFF.search(t) and any(True for _ in _said(_NONE, t))

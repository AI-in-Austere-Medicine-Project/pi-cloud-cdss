"""A stated time that is not the patient's age (2026-12-24): how long he has been sick, how long ago something was, how far along a
pregnancy is. Read as an age, "36 weeks pregnant, no pulse" gave the child cardiac arrest card and child doses, and "80 kg, fever
for 5 days" dropped the weight. Words only: no model, no drug, no dose."""
from __future__ import annotations

import re

_N = (r"(?:\d{1,3}(?:\s*(?:-|to)\s*\d{1,3})?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a\s+few|several|couple(?:\s+of)?)")
_UNIT = r"(?:days?|weeks?|wks?|months?|mos?|years?|yrs?)"
_T = rf"{_N}\s*-?\s*{_UNIT}\b"
_NOT_OLD = r"(?!\s*-?\s*(?:old\b|of\s+age\b))"
_KID = r"(?:child|kid|infant|bab(?:y|ies)|toddler|newborn|neonate|boy|girl|son|daughter|peds|pediatric)"
_SICK = (r"(?:vomit\w*|pain|fever|febrile|cough\w*|diarrh\w*|sick|ill|symptoms?|nausea|bleeding|headaches?|swelling|rash|infection|sob|weak\w*|hurting|sore\w*"
         r"|constipat\w*|down|missing|admitted|deployed|diabet\w*|smok\w*|hypertensi\w*|htn|copd|asthma|dialysis|sober|clean|married)")
PREGNANT = re.compile(r"\bpregnan\w*|\bprego\b|\bgestation\w*|\bgravid\w*|\bg\d\s?p\d\b|\bin\s+labou?r\b|\bprimip\w*|\bmultip\w*", re.I)
_DOSING = re.compile(r"\bdos(?:e|es|ing|age)\b|\bhow\s+much\b", re.I)
_LIGHT = re.compile(r"\b(?:[1-3]?\d)(?:\.\d+)?\s*(?:kg|kgs|kilos?|kilograms?)\b", re.I)

_AFTER = re.compile(rf"\b(?:x|past|last|over|since|after|within|every|in|next|during|previous)\s*(?:the\s+)?(?:past\s+|last\s+|next\s+)?(?:about\s+|around\s+)?{_T}{_NOT_OLD}"
                    rf"|\bx\s?{_T}{_NOT_OLD}", re.I)
_FOR_SHORT = re.compile(rf"\bfor\s+(?:(?:the|about|around|over|almost|nearly)\s+)*(?:(?:past|last)\s+)?{_N}\s*-?\s*(?:days?|weeks?|wks?)\b{_NOT_OLD}", re.I)
_FOR_LONG = re.compile(rf"\bfor\s+(?:(?:the|about|around|over|almost|nearly)\s+)*(?:(?:past|last)\s+)?{_T}{_NOT_OLD}(?!\s*-?\s*{_KID}\b)", re.I)
_BEFORE = re.compile(rf"\b{_T}\s*-?\s*(?:ago|earlier|post[\s-]?op\w*|post[\s-]?partum|later|out\b|after|s/p|status\s+post|into|prior|before|history|hx|duration|since"
                     rf"|of\s+(?!age\b)\w+)", re.I)
_SICK_FOR = re.compile(rf"\b{_SICK}\s+(?:now\s+)?{_T}{_NOT_OLD}", re.I)
_FAR_ALONG = re.compile(rf"\b{_N}\s*-?\s*(?:weeks?|wks?|months?|mos?)\b{_NOT_OLD}(?!\s*-?\s*(?:\w+\s+)?{_KID}\b)", re.I)
_ONLY_ALONG = re.compile(rf"^\W*(?:(?:she'?s|she\s+is|about|around|at|yes|now)\W+)*{_N}\s*-?\s*(?:weeks?|wks?|months?|mos?)\b{_NOT_OLD}(?!\s*-?\s*(?:\w+\s+)?{_KID}\b)", re.I)


def without_times(text: str) -> str:
    """The turn without a stated time that is not an age: for reading the age, and for nothing else that is said."""
    t = (text or "").replace("\u2019", "'")
    out = _AFTER.sub(" ", t)
    out = _FOR_SHORT.sub(" ", out)
    if not (_DOSING.search(t) or _LIGHT.search(t)):       # "epi dose for 6 months, 8 kg" is an age
        out = _FOR_LONG.sub(" ", out)
    out = _SICK_FOR.sub(" ", _BEFORE.sub(" ", out))
    if PREGNANT.search(t):
        out = _FAR_ALONG.sub(" ", out)
    return out if out != t else text


_NOT_HER = re.compile(r"\b(?:not|isn'?t|never|no\s+longer|non-?|denies\s+being)\s*(?:been\s+)?$", re.I)


def pregnant(text: str) -> bool:
    """The turn says the patient is pregnant."""
    t = (text or "").replace("\u2019", "'")
    return any(not _NOT_HER.search(t[:m.start()]) for m in PREGNANT.finditer(t))


def along(text: str) -> bool:
    """"She's 36 weeks", once she is said to be pregnant."""
    return bool(_ONLY_ALONG.search((text or "").replace("\u2019", "'"))) and not PREGNANT.search(text or "")

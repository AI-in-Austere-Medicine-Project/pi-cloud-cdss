"""A stated time that is not the patient's age (2026-12-24): how long he has been sick, how long ago something was, how far along a
pregnancy is. Read as an age, "36 weeks pregnant, no pulse" gave the child cardiac arrest card and child doses, and "80 kg, fever
for 5 days" dropped the weight. Owner, 2026-12-24: a stated time is an age only with "old", "yo" or the like, or right beside the
person ("he's 8 months", "a boy, 9 years"). Any other is not read as one; when it is not clearly a time either, unclear() says so and
the router asks "Adult or child?". Words only: no model, no drug, no dose."""
from __future__ import annotations

import re

_TENS = r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[\s-](?:one|two|three|four|five|six|seven|eight|nine))?"
_WORDS = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_N = rf"(?:(?<![\d.])\d{{1,3}}(?:\.\d+)?(?:\s*(?:-|to)\s*\d{{1,3}})?|{_TENS}|{'|'.join(sorted(_WORDS, key=len, reverse=True))}|a\s+few|several|couple(?:\s+of)?)"
_UNIT = r"(?:days?|weeks?|wks?|months?|mos?|years?|yrs?)"
_T = rf"{_N}\s*-?\s*{_UNIT}\b"
_NOT_OLD = r"(?!\s*-?\s*(?:old\b|of\s+age\b))"
_KID = r"(?:child|kid|infant|bab(?:y|ies)|toddler|newborn|neonate|boy|girl|son|daughter|peds|pediatric)"
_SICK = (r"(?:vomit\w*|pain|fever|febrile|cough\w*|diarrh\w*|sick|ill|symptoms?|nausea|bleeding|headaches?|swelling|rash|infection|sob|weak\w*|hurting|sore\w*"
         r"|constipat\w*|down|missing|admitted|deployed|diabet\w*|smok\w*|hypertensi\w*|htn|copd|asthma|dialysis|sober|clean|married)")
PREGNANT = re.compile(r"\bpregnan\w*|\bprego\b|\bgestation\w*|\bgravid\w*|\bg\d\s?p\d\b|\bin\s+labou?r\b|(?<!ventricular )(?<!atrial )(?<!muscle )(?<!premature )\bcontractions?\b(?!\s+of\b)|\bcontracting\b|\bwater\s+broke\b|\bprimip\w*|\bmultip\w*", re.I)
_AFTER = re.compile(rf"\b(?:x|past|last|over|since|after|within|every|in|next|during|previous)\s*(?:the\s+)?(?:past\s+|last\s+|next\s+)?(?:about\s+|around\s+)?{_T}{_NOT_OLD}"
                    rf"|\bx\s?{_T}{_NOT_OLD}", re.I)
_FOR_SHORT = re.compile(rf"\bfor\s+(?:(?:the|about|around|over|almost|nearly)\s+)*(?:(?:past|last)\s+)?{_N}\s*-?\s*(?:days?|weeks?|wks?)\b{_NOT_OLD}", re.I)
_FOR_LONG = re.compile(rf"\bfor\s+(?:(?:the|about|around|over|almost|nearly)\s+)*(?:(?:past|last)\s+)?{_T}{_NOT_OLD}(?!\s*-?\s*{_KID}\b)", re.I)
_BEFORE = re.compile(rf"\b{_T}\s*-?\s*(?:ago|earlier|post[\s-]?op\w*|post[\s-]?partum|later|out\b|after|s/p|status\s+post|into|prior|before|history|hx|duration|since"
                     rf"|of\s+(?!age\b)\w+)", re.I)
_SICK_FOR = re.compile(rf"\b{_SICK}\s+(?:now\s+)?{_T}{_NOT_OLD}", re.I)
_FAR_ALONG = re.compile(rf"\b{_N}\s*-?\s*(?:weeks?|wks?|months?|mos?)\b{_NOT_OLD}(?!\s*-?\s*(?:\w+\s+)?{_KID}\b)", re.I)
_ONLY_ALONG = re.compile(rf"^\W*(?:(?:she'?s|she\s+is|about|around|at|yes|now)\W+)*{_N}\s*-?\s*(?:weeks?|wks?|months?|mos?)\b{_NOT_OLD}(?!\s*-?\s*(?:\w+\s+)?{_KID}\b)", re.I)


# "On warfarin 6 years": how long he has taken it, said of him or at the start of a clause
_TAKING = re.compile(rf"(?:(?:^|[,;.])\s*|\b(?:is|was|been|currently|patient|pt|he|she|they|'s|and)\s+)(?:on|taking|takes|took|using|uses)\s+(?:(?!{_T})[\w-]+\s+){{0,3}}?(?!(?:an?|the|my|this|our|for|about|{_KID})\s)[\w-]+\s+{_T}{_NOT_OLD}", re.I)
_DOSE_FOR = re.compile(r"\b(?:dos(?:e|es|ing|age)(?:\s+of\s+[\w-]+)?|how\s+much(?:\s+[\w-]+)?)\s+$", re.I)

# ── when a stated time is an age ──
_TIME = re.compile(rf"\b{_T}(?:\s+(?:and\s+)?{_T})*", re.I)
_OLD = re.compile(r"\s*-?\s*(?:old\b|of\s+age\b)", re.I)
_GROWN = re.compile(r"\b(?:adults?|grown|m[ae]n|wom[ae]n|soldiers?|marines?|sailor|airman|mother|mom|mum|father|dad|husband|wife|grand(?:ma|pa|mother|father))\b", re.I)
_SOMEONE = r"(?:pt|patient|casualty|victim|males?|females?)"
_ABOUT = r"(?:(?:is|was|now|about|around|only|just|like|maybe|almost|nearly|roughly|approximately)\s+)*"
_BESIDE_HIM = re.compile(rf"\b(?:(?P<she>she)|he|they|it)(?:'s|'re|\s+is|\s+are|\s+was)\s+{_ABOUT}$", re.I)
_BESIDE_KID = re.compile(rf"\b{_KID}(?:'s)?\s*[,:-]?\s*{_ABOUT}$", re.I)
_BESIDE_SOMEONE = re.compile(rf"\b(?:{_SOMEONE}(?:'s)?|age[ds]?(?:\s+of)?|turned)\s*[,:-]?\s*{_ABOUT}$", re.I)
_THEN_KID = re.compile(rf"\s*-?\s*(?:{_KID}|(?P<any>{_SOMEONE}))\b", re.I)
_THEN_WORD_KID = re.compile(rf"\s+(?!and\b|with\b|of\b|on\b|for\b)\w+\s+(?:{_KID}|{_SOMEONE})\b", re.I)
_THEN_COMMA_WHO = re.compile(rf"\s*,\s*(?:{_KID}|{_SOMEONE})\b", re.I)
_HOW_LONG = re.compile(r"\s*(?:on|sober|clean|free|retired|married|in\s+(?:remission|recovery|service|the))\b", re.I)
_LIGHT_NEXT = re.compile(r"\s*,?\s*(?:and\s+)?(?P<kg>\d{1,3}(?:\.\d+)?)\s*(?:kg|kgs|kilos?|kilograms?)\b", re.I)
_LIGHT_BEFORE = re.compile(r"(?P<kg>\b\d{1,3}(?:\.\d+)?)\s*(?:kg|kgs|kilos?|kilograms?)\s*,?\s*(?:and\s+)?$", re.I)
_START = re.compile(r"(?:^|[,;.:!?])\s*(?:and\s+|uh+\s+|um+\s+)*$", re.I)
_END = re.compile(r"\s*(?:$|[,;.:!?])")
_NO_WORDS = re.compile(r"\b(?:uh+|um+|yes|yeah|okay|ok|age|aged|its|it'?s|about|around|maybe|like|he'?s|she'?s|they'?re|weigh\w*|and|\d{1,3}(?:\.\d+)?\s*(?:kg|kgs|kilos?|kilograms?|lbs?|pounds?))\b|[^\w]", re.I)


def number(said: str) -> float:
    """"3", "2 to 3" or "twenty five" as a number; the first of two."""
    m = re.match(r"\s*(\d+(?:\.\d+)?)", said)
    if m:
        return float(m.group(1))
    tens = {w: 10 * (k + 2) for k, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
    n = 0
    for w in re.findall(r"[a-z]+", said.lower()):
        if w in tens:
            n += tens[w]
        elif w in _WORDS:
            n += _WORDS.index(w) + 1
        else:
            break
    return n or 3                               # "a few", "several"


def _said(t: str, m) -> str:
    """"age", "time" or "unclear" for one stated time, once what is clearly a time was taken out."""
    before, after = t[:m.start()], t[m.end():]
    if _OLD.match(after):
        return "age"
    if _HOW_LONG.match(after):
        return "time"
    unit = re.search(rf"{_UNIT}\s*$", m.group(0), re.I).group(0).lower()
    first = re.match(rf"({_N})\s*-?\s*({_UNIT})", m.group(0), re.I)
    n, u = number(first.group(1)), first.group(2)[0].lower()
    if u == "y" and n >= 18:                    # adult, whichever it is
        return "age"
    short = u in "dw"
    if _BESIDE_KID.search(before) or (_THEN_KID.match(after) and (not short or not _THEN_KID.match(after).group("any"))):
        return "age"
    if _GROWN.search(t):
        return "time"                           # "a marine, 6 years": he is said to be an adult
    him = _BESIDE_HIM.search(before)
    if him:
        weeks = n if u == "w" else n * 4.4 if u == "m" else 0
        return "unclear" if him.group("she") and 5 <= weeks <= 43 else "age"       # her pregnancy, or her age
    if short:
        return "unclear"
    if _BESIDE_SOMEONE.search(before) or (not unit.endswith("s") and _THEN_WORD_KID.match(after)):
        return "age"
    start = bool(_START.search(before))
    if start and _THEN_COMMA_WHO.match(after):
        return "age"
    kg = _LIGHT_NEXT.match(after) or _LIGHT_BEFORE.search(before)
    if kg and float(kg.group("kg")) < 40 and (start or _LIGHT_BEFORE.search(before) or "," not in after[:kg.end()]
                                              or re.search(r"\b(?:dos\w+|for)\s+(?:an?\s+)?$", before, re.I)):
        return "age"                            # "6 years, 20 kg"
    if not _NO_WORDS.sub("", f"{before} {after}"):
        return "age"                            # the whole turn: the answer to "Age?"
    if start and _END.match(after) and re.search(rf"\b{_KID}\b", t, re.I):
        return "age"                            # "child seizing, 6 years"
    return "unclear"


def _read(text: str) -> tuple:
    """(the turn without the stated times that are not an age, whether one of them is unclear)."""
    t = (text or "").replace("\u2019", "'")
    out = _AFTER.sub(" ", t)
    out = _FOR_SHORT.sub(" ", out)
    out = _FOR_LONG.sub(lambda m: m.group(0) if _DOSE_FOR.search(m.string[:m.start()]) else " ", out)      # "epi dose for 6 months, 8 kg" is an age
    out = _TAKING.sub(" ", _SICK_FOR.sub(" ", _BEFORE.sub(" ", out)))
    if PREGNANT.search(t):
        out = _FAR_ALONG.sub(" ", out)
    kinds = [(m, _said(out, m)) for m in _TIME.finditer(out)]
    for m, kind in reversed(kinds):
        if kind != "age":
            out = f"{out[:m.start()]} {out[m.end():]}"
    return (out if out != t else text), any(k == "unclear" for _, k in kinds)


def without_times(text: str) -> str:
    """The turn without a stated time that is not an age: for reading the age, and for nothing else that is said."""
    return _read(text)[0]


def unclear(text: str) -> bool:
    """The turn states a time that may be the patient's age or may not ("6 years, no pulse", "pilot 7 years")."""
    return _read(text)[1]


_NOT_HER = re.compile(r"\b(?:not|isn'?t|never|no\s+longer|non-?|denies\s+being)\s*(?:been\s+)?$", re.I)


def pregnant(text: str) -> bool:
    """The turn says the patient is pregnant."""
    t = (text or "").replace("\u2019", "'")
    return any(not _NOT_HER.search(t[:m.start()]) for m in PREGNANT.finditer(t))


def along(text: str) -> bool:
    """"She's 36 weeks", once she is said to be pregnant."""
    return bool(_ONLY_ALONG.search((text or "").replace("\u2019", "'"))) and not PREGNANT.search(text or "")

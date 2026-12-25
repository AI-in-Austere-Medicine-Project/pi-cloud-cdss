"""A stated time that is not the patient's age (2026-12-24): how long he has been sick, how long ago something was, how far along a
pregnancy is. Read as an age, "36 weeks pregnant, no pulse" gave the child cardiac arrest card and child doses, and "80 kg, fever
for 5 days" dropped the weight. Owner, 2026-12-24: a stated time is an age only with "old", "yo" or the like, or right beside the
person ("he's 8 months", "a boy, 9 years"). Any other is not read as one; when it is not clearly a time either, unclear() says so and
the router asks "Adult or child?". Words only: no model, no drug, no dose.

read() is the one age reader (owner, 2026-12-24): the cards, the record and the dose all take the age from it, or from the turn as it
writes it out (without_times: "he's 6" is "he's 6 year old", "born 3 days ago" is "3 day old"), so they cannot disagree."""
from __future__ import annotations

import dataclasses
import functools
import re
from typing import Optional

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


# ── ages said other ways, written out as "N year old" (owner, 2026-12-24) ──
CHILD_WORD = re.compile(r"\b(?:child|kid|infant|baby|toddler|newborn|neonate|pre-?emies?|premies?|p(?:a)?ediatric|peds)\b", re.I)
ADULT_WORD = re.compile(r"\badult\b|\bgrown\b|\bman\b|\bwoman\b|\bsoldier\b|\bmarine\b", re.I)
_SEX_WORD = re.compile(r"\b(?:male|female)\b", re.I)
_LOW, _HIGH = r"(?:first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)", r"(?:sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|6th|7th|8th|9th|10th|11th|12th)"
_NOT_PUPIL = r"(?!\s+(?:teacher|aide|class(?:room)?|bus|burns?|degree|av\b|block|sprain|strain|tear|heart))"
SCHOOL = re.compile(rf"\b(?:kindergart[ae]?n+er|kindergartener|{_LOW}[\s-]+grader|pre-?schooler|elementary[\s-]school(?:er|\s+(?:kid|student|boy|girl|child))|grade[\s-]schooler"
                    rf"|school[\s-]?(?:boy|girl|child|kid)|little\s+(?:boy|girl|one|kid)|kiddo|youngster"
                    rf"|in\s+(?:the\s+)?(?:kindergarten|pre-?k|pre-?school|elementary\s+school|{_LOW}\s+grade|grade\s+[1-5]))\b{_NOT_PUPIL}", re.I)
_MAYBE = re.compile(rf"\b(?:{_HIGH}[\s-]+grader|in\s+(?:the\s+)?(?:{_HIGH}\s+grade|(?:middle|high|junior\s+high)\s+school)|(?:middle|high|junior\s+high)[\s-]school(?:er|\s+(?:kid|student|boy|girl))"
                    rf"|{_LOW}\s+grade(?=\s*(?:[,;.]|$))|kindergarten"
                    r"|teen(?:s|ager|age|aged)?|adolescent|juvenile|minor(?=\s*(?:$|[,;.]))|(?<!oh )(?:boy|girl)|(?:my|our)\s+(?:son|daughter|nephew|niece|grand(?:son|daughter|child)))\b", re.I)
_TEACHES = re.compile(r"\b(?:teach\w*)\b", re.I)
_NUM = rf"(?:(?<![\d./:$#])\d{{1,3}}(?![\d/:'\"%\w]|\.\d)|\b(?:{_TENS}|{'|'.join(sorted(_WORDS, key=len, reverse=True))})\b)"
_OR = rf"(?:\s*(?P<dash>-)\s*{_NUM}|\s+(?:to|or)\s+{_NUM})?"
_ROUGH = r"(?:(?:now|only|just|like|maybe|probably|almost|nearly|roughly|approximately|about|around|turning|aged?)\s+)*"
_WHO = (rf"(?:\b(?P<she>she)|\b(?:he|she|they|{_KID}|{_SOMEONE}|{_GROWN.pattern[2:-2]}|nephew|niece|grandson|granddaughter|grandchild|brother|sister|student|friend))(?:'s|'re|\s+is|\s+are)")
_HE_IS = re.compile(rf"{_WHO}\s+{_ROUGH}(?P<n>{_NUM}){_OR}", re.I)
_AGE_IS = re.compile(rf"(?<!under )(?<!over )(?<!above )(?<!below )(?<!until )(?<!since )(?<!at )(?<!from )(?<!by )(?<!before )(?<!after )"
                     rf"\b(?:age[ds]?(?:\s+(?:is|of))?|turned)\s*[:=,]?\s*{_ROUGH}(?P<n>{_NUM}){_OR}", re.I)
_OTHER_AGE = re.compile(rf"\bage[ds]?\s*[:=,]?\s*{_ROUGH}{_NUM}{_OR}(?:\s*-?\s*{_UNIT}\b)?", re.I)      # "under age 6": Pocket would read it
# "Timmy is 6": a name, or something that was measured
_MEASURED = (r"(?:pain|gcs|score|sats?|spo2|saturation|o2|oxygen|hr|rr|rate|resps?|respirations?|bp|pressure|map|systolic|diastolic|pulse|temp(?:erature)?|glucose|sugar|bgl|weight|height|time|count|number|level|dose"
             r"|lactate|potassium|k|sodium|na|calcium|hemoglobin|hgb|hb|ph|inr|etco2|co2|tidal|it|this|that|there|what|which|depth|size|length|width|dilation|station|total|tbsa|burns?|apgar|rass|avpu|scale|max|min|flow|peep|fio2"
             r"|volume|here|where|he|she|they|age|name|room|bed|eta|distance|output|drip|setting|tube|gauge|ratio|index|interval|cap|refill|day|week|month|year|grade|class|stage|phase|step|line)")
_NAME_IS = re.compile(rf"\b(?!{_MEASURED}\b)[a-z]{{2,}}(?:'s|\s+is)\s+{_ROUGH}(?P<n>{_NUM}){_OR}", re.I)
_COMMA_IS = re.compile(rf"\b(?:{_KID}|{_SOMEONE}|man|woman)\s*,\s*(?P<n>{_NUM})(?=\s*(?:[,;.!?]|$))", re.I)
_SEX_N = re.compile(rf"\b(?:male|female|boy|girl)\s+(?P<n>{_NUM})(?=\s*(?:[,;.!?]|$))|(?P<m>{_NUM})\s*,?\s*(?:male|female|boy|girl)\b(?=\s*(?:[,;.!?]|$|(?:with|who|no|not|has|and|in\s+cardiac)\b))", re.I)
_PT_N = re.compile(rf"\b(?:pt|patient)\s+(?P<n>{_NUM})(?=\s*(?:[,;.!?]|$|(?:has|is|with|no|not)\b))", re.I)
_ALONE_N = re.compile(rf"(?:^|[,;])\s*(?P<n>{_NUM})(?=\s*(?:[,;]|$))", re.I)
_A_UNIT = re.compile(rf"\s*-?\s*{_UNIT}\b", re.I)
_NOT_AN_AGE = re.compile(r"\s*(?:-\s*)?(?:f(?:oo|ee)?t|inch(?:es)?|kg|kgs|kilos?|kilograms?|lbs?|pounds?|grams?|stone|out\s+of|of|over|on\s+(?:the|a|his|her)|percent|minutes?|mins?|hours?|hrs?|seconds?|secs?"
                         r"|times|points?|degrees?|miles?|mi|met(?:er|re)s?|kilomet(?:er|re)s?|km|clicks?|klicks?|cm|centimet(?:er|re)s?|mm|mg|mcg|ml|cc|lit(?:er|re)s?|lpm|beats?|breaths?|am|pm|o'?clock"
                         r"|weeks?|patients?|casualties|people|guys|shots?|rounds?|th|st|nd|rd|cent)\b|\s*[/%'\"]", re.I)
_GOES_ON = re.compile(r"\s*(?:$|[,;.!?]|(?:and(?!\s+\d)|with|who|that|not|no|has|had|hasn't|hadn't|isn't|is|having|can't|cannot|won't|but|weigh\w*|pulseless|apneic|unresponsive|unconscious|chok\w*|seiz\w*|bleeding|burned|shot|hit"
                      r"|fell|coughing|crying|allergic|turning|blue|barely|gasping|limp|also|now|today|\d{1,3}(?:\.\d+)?\s*(?:kg|kgs|kilos?|kilograms?|lbs?|pounds?)|in\s+(?:cardiac\s+)?arrest|in\s+(?:kindergarten|school))\b)", re.I)
_YO = re.compile(rf"\b({_N})\s*-?\s*(?:y\s*/\s*o|y\.\s*o\.?|yo|y\s+o)\s*(?P<sex>[mf])?(?![\w/])", re.I)
_Y_SEX = re.compile(r"\b(\d{1,3})\s?y\s?/?\s?(?P<sex>[mf])\b", re.I)
_Y = re.compile(r"\b(\d{1,3})\s?y\b(?![/.])", re.I)
_MO = re.compile(r"\b(\d{1,2})\s*(?:m/o|mo(?=[mf]\b))\s*(?P<sex>[mf])?\b", re.I)
_DOL = re.compile(r"\b(?:dol|day\s+of\s+life)\s*#?\s*(\d{1,3})\b", re.I)
_A_YEAR = re.compile(r"\b(?:an?|one)[\s-]+(year|month|week|day)[\s-]+old\b", re.I)
# "Mother of a 6 year old", "6 year old's mother": the age is not said to be the patient's (owner, 2026-12-25)
PARENT = r"(?:mother|mom|mum|mama|father|dad|daddy|papa|parent|guardian|grand(?:mother|father|ma|pa|parent)|aunt|uncle|babysitter|nanny)"
_A_CHILD = rf"(?:{_N}\s*-?\s*{_UNIT}(?:[\s-]*old\b)?(?:\s+(?:{_KID}|male|female|patient|pt)\b)?|{_KID}\b)"
_PARENT_OF = re.compile(rf"\b{PARENT}\s+(?:of|to)\s+(?:(?!{_N}\b)[a-z']+\s+){{0,2}}?{_A_CHILD}(?:\s+(?:who(?:'s|\s+is)|that(?:'s|\s+is))\s+{_A_CHILD})?|\b(?:(?:an?|the|my|his|her)\s+)?{_A_CHILD}(?:'s|s')\s+{PARENT}\b", re.I)
_HALF = re.compile(rf"\b(?P<n>{_N}|an?)\s+(?:and\s+a\s+half|(?P<u>year|month)\s+and\s+a\s+half)[\s-]*(?P<v>years?|yrs?|months?|mos?)?\b", re.I)
_POINT = re.compile(r"\b(\d{1,2}\.\d)\s*-?\s*(?:years?|yrs?)\b", re.I)
_BORN_AGO = re.compile(rf"(?<![\w-])born\s+(?:(?!\d|just\b|{_N}\b)[a-z']+\s+){{0,3}}?(?:just\s+)?(?P<n>{_N}|half\s+an?|an?)\s*-?\s*(?P<u>minutes?|mins?|hours?|hrs?|{_UNIT[3:-1]})\s+ago\b", re.I)
_HOURS_OLD = re.compile(rf"\b{_N}\s*-?\s*(?:minutes?|mins?|hours?|hrs?)[\s-]+old\b", re.I)
_BORN_NOW = re.compile(r"(?<![\w-])(?:just\s+(?:been\s+|now\s+)?born\b(?:\s+(?:here|now))?|born\s+(?:(?!\d)[a-z']+\s+){0,3}?(?:just\s+now|today|tonight|this\s+(?:morning|afternoon|evening)|last\s+night|yesterday"
                       r"|(?:a\s+few\s+)?(?:moments?|minutes?|hours?)\s+ago))\b", re.I)
_BORN_IN = re.compile(r"(?<![\w-])born\s+(?:in\s+)?(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+(?:\d{1,2},?\s+)?)?(?P<y>(?:19|20)\d\d)\b", re.I)


def _half(m) -> str:
    n = 1 if re.match(r"an?$", m.group("n"), re.I) else number(m.group("n"))
    unit = (m.group("u") or m.group("v") or "").lower()
    if not unit:                                # "he's 6 and a half"
        return m.group("n")
    return f"{int((n + .5) * 12)} month" if unit.startswith("y") else f"{int(n)} month"


def _sexed(m, unit: str) -> str:
    sex = (m.groupdict().get("sex") or "").lower()
    return f"{int(number(m.group(1)))} {unit} old" + {"m": " male", "f": " female"}.get(sex, "")


def _written_out(t: str) -> tuple:
    """(the turn with every age said another way written "N year old", whether a number or a word may be an age)."""
    maybe = []
    t = _POINT.sub(lambda m: f"{round(float(m.group(1)) * 12)} month", _HALF.sub(_half, t))
    t = _A_YEAR.sub(lambda m: f"1 {m.group(1).lower()} old", t)
    t = _MO.sub(lambda m: _sexed(m, "month"), _Y_SEX.sub(lambda m: _sexed(m, "year"), _YO.sub(lambda m: _sexed(m, "year"), t)))
    t = _DOL.sub(lambda m: f"{m.group(1)} day old", _Y.sub(lambda m: f"{m.group(1)} years", t))

    def ago(m):
        unit = m.group("u").lower()
        if unit[0] == "h" or unit.startswith("min"):
            return "newborn"
        return f"{1 if re.match(r'an?$', m.group('n'), re.I) else int(number(m.group('n')))} {unit} old"
    t = _HOURS_OLD.sub("newborn", _BORN_NOW.sub("newborn", _BORN_AGO.sub(ago, t)))

    def born_in(m):
        if int(m.group("y")) <= 2007:           # grown, whatever this year is
            return "adult"
        maybe.append(m.group(0))
        return " "
    t = _BORN_IN.sub(born_in, t)
    if SCHOOL.search(t):
        if _GROWN.search(t) or _TEACHES.search(t):      # "my husband teaches second grade"
            maybe.append("school")
        else:
            t = SCHOOL.sub("child", t)
    elif _TEACHES.search(t) and re.search(rf"\b(?:{_LOW}\s+grade|kindergarten)\b", t, re.I):
        maybe.append("school")
    if _MAYBE.search(t):
        maybe.append("word")

    def bare(m, sure=False):
        g = m.groupdict()
        said = g.get("n") or g.get("m")
        n, after = number(said), m.string[m.end():]
        if _A_UNIT.match(after) or _NOT_AN_AGE.match(after) or not 0 < n <= 110:
            return m.group(0)
        if g.get("she") and n <= 10 and PREGNANT.search(m.string):       # how far along she is
            return m.group(0)
        if g.get("dash") and not sure or not (sure or _GOES_ON.match(after)):
            if n < 18:
                maybe.append(said)
            return m.group(0)
        k = m.start("n") if g.get("n") else m.start("m")
        k -= m.start()
        whole = m.group(0)
        tail = whole[k + len(said):] if g.get("m") else ""
        return f"{whole[:k]}{int(n)} year old{tail}"
    t = _AGE_IS.sub(lambda m: bare(m, True), t)
    t = _HE_IS.sub(bare, t)
    t = _COMMA_IS.sub(lambda m: bare(m, True), t)
    t = _SEX_N.sub(lambda m: m.group(0) if number(m.group("n") or m.group("m")) == 1 else bare(m, True), t)
    if any(0 < number(m.group("n")) < 18 and _GOES_ON.match(t[m.end():]) and not _A_UNIT.match(t[m.end():]) for m in _NAME_IS.finditer(t)):
        maybe.append("a name")
    if any(number(m.group("n")) < 18 for m in _PT_N.finditer(t)):
        maybe.append("patient N")
    if any(0 < number(m.group("n")) < 18 for m in _ALONE_N.finditer(t)) and re.search(r"[a-z]", _ALONE_N.sub(" ", t), re.I):
        maybe.append("a number alone")
    return _OTHER_AGE.sub(lambda m: m.group(0) if re.match(r"\s*-?\s*old\b", t[m.end():], re.I) or re.search(_UNIT, m.group(0), re.I) else " ", t), bool(maybe)


def _length(span: str) -> tuple:
    """(years, as it is written out) of one stated age, "2 years 3 months" as one."""
    parts = [(number(a), b.lower()) for a, b in re.findall(rf"({_N})\s*-?\s*({_UNIT})\b", span, re.I)]
    per = {"y": 1.0, "m": 1 / 12, "w": 7 / 365, "d": 1 / 365}
    years = sum(n * per[u[0]] for n, u in parts)
    if len(parts) == 1:
        n, u = parts[0]
        return years, f"{n:g} {u}"
    if years >= 1 / 12:
        return years, f"{round(years * 12)} month"
    return years, f"{round(years * 365)} day"


@dataclasses.dataclass(frozen=True)
class Age:
    years: Optional[float]      # the stated age, or None
    kind: Optional[str]         # "child" (under 12, owner 2026-12-21), "adult", or None when it is not said
    unclear: bool               # something said may be the age, and nothing else says adult or child
    text: str                   # the turn with its age written out and every other time taken out


@functools.lru_cache(maxsize=512)
def read(text: str) -> Age:
    """The one age reader (owner, 2026-12-24)."""
    text = text or ""
    t = text.replace("\u2019", "'")
    out, maybe = _written_out(t)
    whose = bool(_PARENT_OF.search(out))
    maybe = maybe or whose
    out = _PARENT_OF.sub(" ", out)
    out = _AFTER.sub(" ", out)
    out = _FOR_SHORT.sub(" ", out)
    out = _FOR_LONG.sub(lambda m: m.group(0) if _DOSE_FOR.search(m.string[:m.start()]) else " ", out)      # "epi dose for 6 months, 8 kg" is an age
    out = _TAKING.sub(" ", _SICK_FOR.sub(" ", _BEFORE.sub(" ", out)))
    if PREGNANT.search(t):
        out = _FAR_ALONG.sub(" ", out)
    kinds = [(m, _said(out, m)) for m in _TIME.finditer(out)]
    ages = [_length(m.group(0))[0] for m, k in kinds if k == "age"]
    two = len({a < 12 for a in ages}) > 1       # "mother is 30, 6 year old son": whose card it is, is asked
    years = ages[0] if ages and not two else None
    first = next((m for m, k in kinds if k == "age"), None)
    kinds = [(m, "time" if k == "age" and (two or m is not first) else k) for m, k in kinds]      # Pocket reads the one age only
    for m, k in reversed(kinds):
        said = f" {_length(m.group(0))[1]}" if k == "age" else ""
        if said.strip() == m.group(0).lower():
            continue
        out = f"{out[:m.start()]}{said} {out[m.end():].lstrip(' ')}" if said else f"{out[:m.start()]} {out[m.end():]}"
    maybe = maybe or two or any(k == "unclear" for _, k in kinds)
    if two:
        kind = None
    elif years is not None:
        kind = "child" if years < 12 else "adult"
    elif CHILD_WORD.search(out):
        kind = "child"
    elif ADULT_WORD.search(out) or (_SEX_WORD.search(out) and not maybe):
        kind = "adult"
    else:
        kind = None
    return Age(years, kind, maybe and kind is None, out if out != t else text)


def without_times(text: str) -> str:
    """The turn with its age written out and without a stated time that is not an age: what the record and Pocket read."""
    return read(text).text


def unclear(text: str) -> bool:
    """The turn says something that may be the patient's age or may not ("6 years, no pulse", "pilot 7 years", "a boy")."""
    return read(text).unclear


_NOT_HER = re.compile(r"\b(?:not|isn'?t|never|no\s+longer|non-?|denies\s+being)\s*(?:been\s+)?$", re.I)


def pregnant(text: str) -> bool:
    """The turn says the patient is pregnant."""
    t = (text or "").replace("\u2019", "'")
    return any(not _NOT_HER.search(t[:m.start()]) for m in PREGNANT.finditer(t))


def along(text: str) -> bool:
    """"She's 36 weeks", or "she's 8", once she is said to be pregnant."""
    t = (text or "").replace("\u2019", "'")
    return bool(_ONLY_ALONG.search(t) or re.match(r"\s*she(?:'s|\s+is)\s+(?:about\s+)?\w+[\s.!]*$", t, re.I) and _HE_IS.search(t)) and not PREGNANT.search(text or "")

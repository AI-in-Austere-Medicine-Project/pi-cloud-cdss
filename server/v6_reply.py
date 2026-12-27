"""One reader for the replies to every question (owner, 2026-12-27). The answer is found anywhere in the reply, whatever words are around
it. "Not", "not anymore" and "I don't think so" turn it round. A reply that could mean two things is BOTH: it is asked once more, never
guessed. Words only: no model, no drug, no dose."""
from __future__ import annotations

import re

import v6_ages

BOTH = "both"           # it could mean two things
UNSURE = "unsure"


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_NOT_SURE = _rx(r"\b(?:not\s+(?:really\s+|too\s+|so\s+|100\s*%\s*)?(?:sure|certain)|unsure|no\s+(?:idea|clue)|idk|dunno|(?:do\s?n'?t|do\s+not)\s+know|can'?t\s+(?:tell|say)|cannot\s+(?:tell|say)"
                r"|could\s?n'?t\s+tell|hard\s+to\s+(?:say|tell)|who\s+knows|could\s+be\s+either|either\s+(?:one|way))\b|^\W*maybe\W*$")
_DOUBT = _rx(r"\b(?:i\s+)?(?:do\s?n'?t|do\s+not)\s+(?:really\s+)?(?:think|believe)\s+so\b|\bi\s+doubt\s+(?:it|that)\b|\bdoubt\s+(?:it|that)\b|\bprobably\s+not\b")
_A_QUESTION = _rx(r"^\W*(?:what|how|when|why|where|which|who|can|could|should|is\s+it\s+safe|do\s+i|does\s+(?:he|she)|did\s+(?:he|she)|is\s+(?:he|she))\b[^?]*\?\s*$")
# "yes" and "no" said as an answer: not "no pulse", "no change"
_AFTER = r"(?=\s*(?:$|[,.;:!?-]|(?:he|she|it|they|i|we|that|this|there|not|still|just|sir|ma'?am|man|doc|definitely|for\s+sure|same|different|new|another|the|his|her|medical|trauma)\b))"
_YES = rf"\b(?:yes|yeah|yea|yep|yup|yah|affirmative|correct|roger|uh[\s-]?huh|definitely|absolutely|for\s+sure)\b|^\W*(?:sure|right)\b{_AFTER}"
_NO = rf"\b(?:no|nope|nah|negative)\b{_AFTER}|^\W*n\W*$"
_NEGATOR = _rx(r"\b(?:not|no\s+longer|never|without|none|nobody|nothing|\w+n't|cannot|cant|dont|isnt|wasnt|hasnt|aint)\b|\bno\s+(?=\w|$)")
_NOT_ANYMORE = _rx(r"\bnot\s+(?:any\s?more|now|any\s+longer)\b|\bno\s+(?:longer|more)\b|\bnot\s+since\b")


# A turn that asks something is not a reply to the question
QUESTION = _rx(r"^\W*(?:what|how|when|where|which|why|should|can\s+(?:i|we|you)|do\s+(?:i|we)|is\s+it)\b")


def plain(text: str) -> str:
    return " ".join((text or "").replace("\u2019", "'").split()).lower()


def clauses(t: str) -> list:
    """The reply's parts, a leading yes or no on its own."""
    out = []
    for c in re.split(r"[,;!?]+|\.(?!\d)|\bbut\b|\bactually\b|\bi mean\b|\s-\s", t):
        m = re.match(r"^\s*((?:(?:um+|uh+|well|oh|ok(?:ay)?|so)\s+)*(?:yes|yeah|yea|yep|yup|no|nope|nah))\s+(?=(?:he|she|it|they|i|we|that|there|not|still|just|only|none|nothing|neither)\b)(.*)$", c)
        out += [m.group(1), m.group(2)] if m else [c]
    return [c.strip() for c in out if c.strip()]


# ── yes or no ──
def _polar(t: str, yes: str, no: str) -> set:
    """"yes" and "no" found in the reply. `yes`: the words that say it is so; `no`: that it is not. A negator before or "not anymore"
    after turns a `yes` word round, and a negator before a `no` word ("hasn't stopped") turns that one."""
    found = set()
    for c in clauses(t):
        got = set()
        spans = [m.span() for m in re.finditer(no, c)] if no else []
        for rx, label, other in ((yes, "yes", "no"), (no, "no", "yes")):
            for m in re.finditer(rx, c) if rx else ():
                if label == "yes" and any(a <= m.start() < b for a, b in spans):
                    continue
                before = c[:m.start()]
                turned = bool(_NEGATOR.search(before)) or label == "yes" and bool(_NOT_ANYMORE.search(c[m.end():]) or re.match(r"[\s\w]*?\b(?:stopped|quit|is over|'s over)\b", c[m.end():]))
                if _NOT_ANYMORE.fullmatch(c.strip(" .")):
                    turned = False
                got.add(other if turned else label)
        if not got and (_NOT_ANYMORE.search(c) or re.fullmatch(r"(?:it'?s\s+|he'?s\s+|she'?s\s+)?not(?:\s+(?:really|yet|at all|that|him|her))?", c)):
            got.add("no")
        if re.search(_YES, c):
            got.add("yes")
        if re.search(_NO, c):
            got.add("no")
        found |= got
    return found


def _one(found: set):
    return next(iter(found)) if len(found) == 1 else BOTH if found else None


def yes_no(text: str, yes: str = "", no: str = ""):
    """"yes", "no", "unsure", BOTH or None."""
    t = plain(text)
    if _A_QUESTION.match(t):
        return None
    if _NOT_SURE.search(t):
        return UNSURE
    if _DOUBT.search(t):
        rest = _DOUBT.sub(" ", t)
        return BOTH if "yes" in _polar(rest, yes, no) else "no"
    return _one(_polar(t, yes, no))


_SEIZING = r"\b(?:seiz\w*|siez\w*|shak(?:es?|ing|in)|jerk\w*|twitch\w*|convuls\w*|fit(?:ting|s)?|still\s+(?:going|happening|doing\s+it|at\s+it)|(?:is|he|she|they)\s+still\s+(?:is|are)|still\s+is)\b|^\W*(?:he|she|they)\s+(?:is|are)\W*$|\b(?:won'?t|will\s+not|not)\s+stop(?:ping)?\b"
_SEIZURE_DONE = (r"\b(?:(?:stopp?ed|stops?|quit\w*|done|finished)\s+(?:shaking|seizing|jerking|twitching|convulsing|fitting)|stopp?ed|quit|ceased|resolved|ended|post[\s-]?ictal|woke(?:\s+up)?"
                 r"|(?:(?:it|he|she|they)(?:'s|'re|\s+is|\s+are|\s+has)?\s+)(?:(?:now|all)\s+)?(?:over|done|finished|awake|talking))\b|^\W*(?:over|done|awake)\b")


def seizing(text: str):
    return yes_no(text, _SEIZING, _SEIZURE_DONE)


# "Feel one", "got a weak one", "carotid", "at 40"; "nothing", "gone"
_FELT = (r"\b(?:(?:feel(?:ing)?|felt|got|have|has|found|find)\s+(?:(?:a|an|the|his|her|very|still)\s+)*(?:(?:weak|faint|thready|strong|slow|fast|good)\s+)?(?:one|pulses?(?!\s*ox))(?=\s*(?:$|[,.;!?]|now\b|here\b|there\b|but\b|at\b|in\b|on\s+(?:his|her|the)\b))"
         r"|(?:weak|faint|thready|strong)\s+(?:one|pulse)|carotid|femoral|thready|bounding|palpable|it'?s\s+there|there(?:\s+is|'s)\s+(?:a\s+)?pulses?(?!\s*ox)|pulses?\s+(?:is\s+)?(?:there|back|present))\b")
_NONE_FELT = (r"^\W*(?:nothing|none|zero)\W*$|\b(?:feel(?:ing)?|felt|got|getting|find|finding|found)\b[^,.;]*\b(?:nothing|none)\b|\b(?:nothing|none)\s+(?:there|here|at\s+all)\b"
              r"|\b(?:it'?s\s+gone|gone|flat(?:\s*line\w*)?)\b")


def turned_since(text: str) -> bool:
    """"Not anymore", "no longer": what was so is not."""
    return bool(_NOT_ANYMORE.search(plain(text)))


def pulse(text: str):
    """"yes", "no", "unsure", "looking", BOTH or None."""
    t = plain(text)
    if re.search(r"\b(?:checking|hold\s+on|hang\s+on|stand\s?by|one\s+sec\w*|give\s+me\s+a\s+(?:sec\w*|moment)|let\s+me\s+(?:check|see|feel))\b", t):
        return "looking"
    if re.search(r"\b(?:radial|pedal|distal)\b", t) and not re.search(r"\b(?:carotid|femoral)\b", t):
        return None             # a pulse missing at a limb is not no pulse
    return yes_no(t, _FELT, _NONE_FELT)


_TRAUMA = (r"\b(?:shot|gsw|gunshot|stab\w*|blast\w*|ied|explosi\w*|bl[eo]wn?\s+up|shrapnel|frag\w*|crash\w*|wreck\w*|accident|collision|mvc|mva|rollover|hit\s+by|run\s+over|ran\s+over|struck|fell|fall(?:en|s)?|jumped|crush\w*"
           r"|amputat\w*|bleed\w*|blood\s+everywhere|trauma(?:tic)?|injur\w+|wound\w*|beat(?:en)?|assault\w*|ejected|hanging|hanged|(?:building|roof|wall)\s+collapsed|collapsed\s+on)\b")
_MEDICAL = (r"\b(?:medical|(?<!building )(?<!roof )(?<!wall )collapsed(?!\s+(?:lung|on))|just\s+(?:dropped|went\s+down|passed\s+out|keeled\s+over|stopped)|dropped\s+dead|keeled\s+over|heart\s+(?:attack|problem\w*|condition|trouble|disease|history)"
            r"|cardiac(?!\s+arrest)|chest\s+pain|overdos\w*|drown\w*|stroke|sick|illness|in\s+(?:his|her|their)\s+sleep)\b")


def trauma(text: str):
    """"trauma", "not trauma", "unsure", BOTH or None."""
    t = re.sub(r"\b(?:no|not\s+any)\s+(?:other|more|further)\b[^,.;!?]*", " ", plain(text))
    got = yes_no(t, _TRAUMA, "")
    medical = [m for m in re.finditer(_MEDICAL, t) if not _NEGATOR.search(re.split(r"[,.;!?]", t[:m.start()])[-1])]
    if got == UNSURE:
        return UNSURE
    found = {"yes", "no"} if got == BOTH else {got} - {None}
    if medical:
        found.add("no")
    return {"yes": "trauma", "no": "not trauma", BOTH: BOTH, None: None}[_one(found)]


# ── adult or child ──
_CHILD = r"\b(?:child|children|kid|kiddo|baby|infant|toddler|new[\s-]?born|neonate|pa?ediatric|peds|little\s+(?:one|guy|girl|boy|man|kid)|(?:young|small)\s+(?:boy|girl|one))\b"
_ADULT = r"\b(?:adult|grown(?:[\s-]?up)?|(?:old|older|elderly|big|grown|young)\s+(?:man|woman|guy|lady|male|female)|elderly|(?<!little )(?:man|woman|lady|gentleman)|(?:in\s+)?(?:his|her|their)\s+(?:twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties|20s|30s|40s|50s|60s|70s|80s|90s))\b"
_TEEN = r"\b(?:teen(?:s|ager|age|aged)?|adolescent|high\s+school\w*)\b"
_AGE_NUMBER = rf"\b(?:\d{{1,3}}|{v6_ages._NUM})\b(?!\s*(?:kg|kgs|kilo\w*|lbs?|pounds?|%|mg|ml|min\w*|sec\w*|hours?|days?|weeks?|months?))"


_ROUND = (r"(?:(?:um+|uh+|yeah|yes|yep|well|maybe|probably|about|around|like|roughly|almost|nearly|only|just|i(?:'d|\s+would)?\s+(?:think|say|guess)|he's|she's|they're|he\s+is|she\s+is"
          r"|the\s+(?:patient|kid|child)\s+is|looks?(?:\s+like)?|an?)\s+)*")
_IS_AN_AGE = re.compile(rf"^\W*{_ROUND}(?:\d{{1,3}}|{v6_ages._NUM})(?:\s*(?:-|or|to)\s*(?:\d{{1,3}}|{v6_ages._NUM}))?(?:[\s-]*(?:years?|yrs?|yo)(?:[\s-]*old)?)?"
                       r"(?:\s+(?:or\s+so|maybe|probably|ish|i\s+(?:think|guess)|years?))*\W*$")


def age(text: str):
    """("child" | "adult" | "teen" | "unsure" | BOTH | None, the age in years when one number says it)."""
    t = plain(text)
    if _A_QUESTION.match(t):
        return None, None
    if _NOT_SURE.search(t):
        return UNSURE, None
    found, years = set(), []
    if re.search(rf"\b(?:{v6_ages.PARENT})\b", t):
        found.add("adult")
        t = re.sub(rf"\b(?:{v6_ages.PARENT})\s+(?:of|with)\b[^,.;!?]*", " ", t)
    if re.search(r"\b\d+\s*(?:months?|weeks?|days?)\b|\b(?:months?|weeks?)\s+old\b", t):
        found.add("child")
    t = re.sub(r"\b(?:\d+|a|few|couple\s+of)\s*(?:-\s*)?(?:months?|weeks?|days?)(?:[\s-]*old)?\b", " ", t)
    for c in clauses(t):
        for rx, label, other in ((_CHILD, "child", "adult"), (_ADULT, "adult", "child"), (_TEEN, "teen", "teen")):
            for m in re.finditer(rx, c):
                found.add(other if _NEGATOR.search(c[:m.start()]) else label)
        for m in re.finditer(_AGE_NUMBER, c) if _IS_AN_AGE.match(c) else ():
            n = v6_ages.number(m.group(0))
            if n is None or n > 120 or m.group(0) == "one" and not re.match(r"\W*(?:year|yr)|\W*$", c[m.end():]):
                continue
            years.append(int(n))
            found.add("child" if n < 12 else "teen" if n < 18 else "adult")
    if "teen" in found and found <= {"teen", "adult"} and not years:
        found = {"teen"}
    return _one(found), years[0] if len(set(years)) == 1 and len(found) == 1 else None


# ── mother or baby ──
_BABY = r"\b(?:bab(?:y|ies)|infant|new[\s-]?born|neonate|little\s+(?:one|guy|girl|boy)|twins?|boy|girl|daughter|son|kid|child)\b"
_MOM = r"\b(?:mother|mom|mum|mama|woman|lady)\b"


def who(text: str):
    """"mother", "baby", "unsure", BOTH or None."""
    t = plain(text)
    if _A_QUESTION.match(t):
        return None
    if _NOT_SURE.search(t):
        return UNSURE
    found = set()
    for c in clauses(t):
        for rx, label, other in ((_BABY, "baby", "mother"), (_MOM, "mother", "baby")):
            for m in re.finditer(rx, c):
                found.add(other if _NEGATOR.search(c[:m.start()]) else label)
                if re.match(r"(?:'s|\s+is)\s+(?:fine|ok(?:ay)?|good|alright|all\s+right)\b", c[m.end():]):      # "the baby is fine": the other one?
                    found.add(other)
    return _one(found)


# ── new patient ──
def new_patient(text: str):
    """"yes", "no", "unsure", BOTH or None. Not "another guy is bagging him": a helper."""
    t = plain(text)
    if re.search(r"\b(?:is|'s)\s+(?:\w+\s+)?(?:bagging|holding|doing|helping|getting|calling|giving|on)\b", t):
        return None
    t = re.sub(r"\bno\s+(?:pulse|breath\w*|change|response|good|better|luck)\b", " ", t)
    return yes_no(t, r"\b(?:new\s+(?:one|patient|pt|guy|casualty|person)|(?:different|another)(?:\s+(?:one|patient|pt|guy|casualty|person|man|woman|lady|kid|child)\b|(?=\W*$))"
                     r"|second\s+(?:one|patient|guy|casualty)|some(?:one|body)\s+else|new\s+one|it'?s\s+new)\b", r"\bsame(?:\s+(?:one|patient|pt|guy|casualty|person))?\b")


# ── IM or infusion ──
_IM = r"(?<!')\bi\.?m\b(?!\s+(?:not|going|\w+ing)\b)|\bintramuscular\w*|\b(?:in\s+(?:the\s+|his\s+|her\s+)?)?(?:muscle|thigh)\b|\b(?:shot|jab|injection|auto[\s-]?injector|epi[\s-]?pen)\b"
_DRIP = r"\b(?:infusion|drip|hang(?:ing)?\s+(?:it|one|a\s+bag)|pump)\b"


def epi(text: str):
    """"IM", "infusion", "again" (IV, yes, no: neither one), BOTH or None."""
    t = plain(text)
    if _A_QUESTION.match(t):
        return None
    found = set()
    for c in clauses(t):
        for rx, label, other in ((_IM, "IM", "infusion"), (_DRIP, "infusion", "IM")):
            for m in re.finditer(rx, c):
                found.add(other if _NEGATOR.search(c[:m.start()]) else label)
    if found:
        return _one(found)
    if re.search(r"\b(?:iv|io|intravenous|push|bolus)\b", t) or re.search(_YES, t) or re.search(_NO, t) or _NOT_SURE.search(t):
        return "again"
    return None


# ── allergy signs ──
def allergy(text: str):
    """"yes", "no", "unsure", BOTH or None. A sign named is yes (v6_allergy)."""
    import v6_allergy
    t = plain(text)
    has, denied = v6_allergy.signs(t)
    if has:
        return "yes"
    got = yes_no(t, r"", r"^\W*(?:none|neither|nothing)(?:\s+(?:of\s+(?:those|that|them|it)|like\s+(?:that|this)))?\W*$|\b(?:just|only)\s+(?:(?:the|some|a)\s+)?(?:hives|rash|itch\w*)\b")
    if got is None and denied:
        return "no"
    return got


_READ = {"new": new_patient, "pulse": pulse, "who": who, "allergy": allergy, "epi": epi, "seizing": seizing, "trauma": trauma,
         "age": lambda t: age(t)[0]}


def read(ask: str, text: str):
    """The answer to the named question: its value, UNSURE, BOTH or None."""
    return _READ[ask](text)

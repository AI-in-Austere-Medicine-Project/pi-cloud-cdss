"""One reader for the replies to every question (owner, 2026-12-27). The answer is found anywhere in the reply, whatever words are around
it. "Not", "not anymore" and "I don't think so" turn it round. A reply that could mean two things is BOTH: it is asked once more, never
guessed. Owner, 2026-12-28: a "yeah" or "right" at the start is the answer only when the rest says nothing else; for who, how old and which way
to give it only "not" turns an answer round; a stated age is the answer, whoever says it. Words only: no model, no drug, no dose."""
from __future__ import annotations

import re

import v6_ages
import v6_pressure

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


_LEAD = _rx(r"^\W*(?:(?:um+|uh+|well|oh|ok(?:ay)?|so)\b[\s,]*)*(?P<yes>yes|yeah|yea|yep|yup|yah|right|sure|affirmative|correct|roger|uh[\s-]?huh|definitely|absolutely)\b(?P<rest>.*)$")
_LEAD_NO = _rx(r"^\W*(?:(?:um+|uh+|well|oh|ok(?:ay)?|so)\b[\s,]*)*(?:no|nope|nah|negative)(?:\s*[,.;:!-]+\s*|\s+(?=(?:he|she|it|they|his|her|same)\b))(?P<rest>.*)$")
# What may follow a yes and say nothing else: filler, and who the patient is
_NO_MORE = _rx(r"\b\d+(?:\.\d+)?\s*(?:kg|kgs|kilos?|kilograms?|lbs?|pounds?|(?:year|yr|month|week|day)s?(?:[\s-]*old)?|yo)\b|\b(?:he|she|it|they|there|that|this|i|we|you|got|get|does|do|did|has|have|had|is|are|am|was|one|an?|the|his|her|their"
               r"|s|re|m|ve|patient|pt|sir|ma|man|doc|definitely|absolutely|sure|for|think|so|still|now|right|correct|yes|yeah|yep|affirmative|please|just|really|very|pretty|barely|slightly|kind|sort|much|totally|for|of|course|copy|and|but|about|around|like|maybe"
               r"|weighs?|newborn|infant|baby|child|kid|adult|male|female|boy|girl|guy|woman|okay|ok|um+|uh+|all|too|indeed|i'm)\b|[^\w]")


def lead(text: str) -> tuple:
    """("yes" or "no" said first and with more after it, that more), else (None, "")."""
    t = plain(text)
    m, label = _LEAD.match(t), "yes"
    if m is None:
        m, label = _LEAD_NO.match(t), "no"
    rest = m.group("rest").strip(" ,.;:!-") if m else ""
    return (label, rest) if rest else (None, "")


def casual_yes(text: str) -> bool:
    """"Yeah" or "right" first, which may be only a word to start with. "Yes" is an answer."""
    m = _LEAD.match(plain(text))
    return bool(m) and m.group("yes") in ("yeah", "yea", "yep", "yup", "yah", "right", "sure") and not re.match(r"\W*but\b", m.group("rest"))


def says_more(rest: str) -> bool:
    """What follows a yes says something else. A helper named ("another guy is bagging him") does not."""
    import v6_record
    if v6_record.names_a_helper(rest):
        return False
    if re.search(r"\b(?:he|she|they)(?:'s|'re|\s+is|\s+are)\s+(?:ok|okay|all\s+right)\b", rest):
        return True
    return bool(_NO_MORE.sub("", rest))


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
    first, rest = lead(t)
    if first == "yes" and casual_yes(t) and says_more(rest) and not _polar(rest, yes, no):
        return BOTH                             # "yeah, the truck is here": asked again
    return _one(_polar(t, yes, no))


_SEIZING = r"\b(?:seiz\w*|siez\w*|shak(?:es?|ing|in)|jerk\w*|twitch\w*|convuls\w*|fit(?:ting|s)?|still\s+(?:going|happening|doing\s+it|at\s+it)|(?:is|he|she|they)\s+still\s+(?:is|are)|still\s+is)\b|^\W*(?:he|she|they)\s+(?:is|are)\W*$|\b(?:won'?t|will\s+not|not)\s+stop(?:ping)?\b"
_SEIZURE_DONE = (r"\b(?:(?:stopp?ed|stops?|quit\w*|done|finished)\s+(?:shaking|seizing|jerking|twitching|convulsing|fitting)|stopp?ed|quit|ceased|resolved|ended|post[\s-]?ictal|woke(?:\s+up)?"
                 r"|(?:(?:it|he|she|they)(?:'s|'re|\s+is|\s+are|\s+has)?\s+)(?:(?:now|all)\s+)?(?:over|done|finished|awake|talking))\b|^\W*(?:over|done|awake)\b")


# "It started again", after whatever was said before it
_AGAIN = _rx(r"\b(?:start(?:ed|ing|s)|(?:is|he's|she's|it's|they're)\s+(?:now\s+)?(?:going|at\s+it|doing\s+it|seizing|shaking|happening|off)|^\W*(?:going|happening))\s+(?:up\s+)?again\b|\banother\s+(?:one|seizure|fit)\s+(?:is\s+|has\s+)?(?:just\s+)?(?:start(?:ed|ing)|beg[au]n)\b|(?<!had )(?<!was )\b(?:having|here\s+comes|starting|into)\s+another\b(?:\s+(?:one|seizure|fit))?(?=\s*(?:$|[,.;!?]|now\b|right\b))")
_NOT_NOW = _rx(r"\b(?:if|when|before|until|unless|might|may|could|can|will|would|worried|afraid|\w+n't|not|never)\b[^,.;!?]*$")


def seizing(text: str):
    t = plain(text)
    if any(not _NOT_NOW.search(t[:m.start()]) for m in _AGAIN.finditer(t)) and not _A_QUESTION.match(t):
        return "yes"
    if _AGAIN.search(t):
        return BOTH                             # "it hasn't started again", "if it starts again"
    return yes_no(text, _SEIZING, _SEIZURE_DONE)


# "Feel one", "got a weak one", "carotid", "at 40"; "nothing", "gone"
_FELT = (r"\b(?:(?:feel(?:ing)?|felt|got|have|has|found|find)\s+(?:(?:a|an|the|his|her|very|still)\s+)*(?:(?:weak|faint|thready|strong|slow|fast|good)\s+)?(?:one|pulses?(?!\s*ox))(?=\s*(?:$|[,.;!?]|now\b|here\b|there\b|but\b|at\b|in\b|on\s+(?:his|her|the)\b))"
         r"|(?:weak|faint|thready|strong)\s+(?:one|pulse)|carotid|femoral|thready|bounding|palpable|it'?s\s+there|there(?:\s+is|'s)\s+(?:a\s+)?pulses?(?!\s*ox)|pulses?\s+(?:is\s+)?(?:there|back|present))\b")
_NONE_FELT = (r"^\W*(?:nothing|none|zero)\W*$|\b(?:\w+n't|cannot|cant|dont|not)\s+(?:(?:even|really|actually|still)\s+)*(?:feel|feeling|find|finding|get|getting|got)\s+(?:anything|any|it|a\s+thing)\b(?!\s+(?:wrong|else|unusual|abnormal|odd|weird|bad|broken|new|worse|\w+ing)\b)"
              r"|\bnothing\s+(?:at|on|in|from)\s+(?:(?:the|his|her|either)\s+)?(?:neck|carotids?|groin|femorals?)\b|\b(?:feel(?:ing)?|felt|got|getting|find|finding|found)\b[^,.;]*\b(?:nothing|none)\b|\b(?:nothing|none)\s+(?:there|here|at\s+all)\b"
              r"|\b(?:it'?s\s+gone|gone|flat(?:\s*line\w*)?)\b")


_AT_A_LIMB = _rx(r"\b(?:wrists?|foot|feet|ankles?|hands?|arms?|legs?|elbows?|knees?|toes?|fingers?|brachial)\b")


def turned_since(text: str) -> bool:
    """"Not anymore", "no longer": what was so is not."""
    return bool(_NOT_ANYMORE.search(plain(text)))


def pulse(text: str):
    """"yes", "no", "unsure", "looking", BOTH or None."""
    t = plain(text)
    if re.search(r"\b(?:checking|hold\s+on|hang\s+on|stand\s?by|one\s+sec\w*|give\s+me\s+a\s+(?:sec\w*|moment)|let\s+me\s+(?:check|see|feel))\b", t):
        return "looking"
    central = re.search(r"\b(?:carotid|femoral|neck|groin)\b", t)
    if re.search(r"\b(?:radial|pedal|distal)\b", t) and not central:
        return None             # a pulse missing at a limb is not no pulse
    import v6_rule0
    said = v6_rule0.pulse_said(t)
    if said == "no" or said is None and v6_rule0.arrest_now(t):     # "yeah, no pulse", "right, starting CPR"
        return "no"
    if said is None and v6_rule0.not_breathing(t) and lead(t)[0] == "yes":
        return BOTH             # "yeah, he's not breathing" says nothing of a pulse
    got = yes_no(re.sub(rf"\b{v6_rule0._STRENGTH}(?=\W*$)", "one", t) if lead(t)[0] == "yes" else t, _FELT, _NONE_FELT)
    if got == "no" and _AT_A_LIMB.search(t) and not central:
        return None
    return got


_TRAUMA = (r"\b(?:shot|gsw|gunshot|stab\w*|blast\w*|ied|explosi\w*|bl[eo]wn?\s+up|shrapnel|frag\w*|crash\w*|wreck\w*|accident|collision|mvc|mva|rollover|hit\s+by|run\s+over|ran\s+over|struck|fell|fall(?:en|s)?|jumped|crush\w*"
           r"|amputat\w*|bleed\w*|blood\s+everywhere|trauma(?:tic)?|injur\w+|wound\w*|beat(?:en)?|assault\w*|ejected|hanging|hanged|(?:building|roof|wall)\s+collapsed|collapsed\s+on)\b")
_MEDICAL = (r"\b(?:medical|(?<!building )(?<!roof )(?<!wall )collapsed(?!\s+(?:lung|on))|just\s+(?:dropped|went\s+down|passed\s+out|keeled\s+over|stopped)|dropped\s+dead|keeled\s+over|heart\s+(?:attack|problem\w*|condition|trouble|disease|history)"
            r"|cardiac(?!\s+arrest)|chest\s+pain|overdos\w*|drown\w*|stroke|sick|illness|in\s+(?:his|her|their)\s+sleep)\b")


# No bleeding or wound seen is no answer (owner, 2026-12-28)
_NONE_SEEN = _rx(r"\b(?:no|not|never|without|\w+n't|cannot|cant|dont)\s+(?:(?!but\b)[\w']+\s+){0,4}?(?:bleed\w*|blood|wounds?|wounded|injur\w*|holes?|bruis\w*|cuts?|marks?|deformit\w*)\b(?:(?!\bbut\b)[^,.;!?])*")


def trauma(text: str):
    """"trauma", "not trauma", "unsure", BOTH or None."""
    t = re.sub(r"\b(?:no|not\s+any)\s+(?:other|more|further)\b[^,.;!?]*", " ", plain(text))
    t = _NONE_SEEN.sub(" ", t)
    if re.search(r"\b(?:not|isn't|wasn't)\s+(?:a\s+)?medical\b", t):
        t = re.sub(r"\b(?:not|isn't|wasn't)\s+(?:a\s+)?medical\b", "trauma", t)
    got = yes_no(t, _TRAUMA, "")
    medical = [m for m in re.finditer(_MEDICAL, t) if not _NEGATOR.search(re.split(r"[,.;!?]", t[:m.start()])[-1])]
    if got == UNSURE:
        return UNSURE
    found = {"yes", "no"} if got == BOTH else {got} - {None}
    if medical:
        found.add("no")
    return {"yes": "trauma", "no": "not trauma", BOTH: BOTH, None: None}[_one(found)]


# ── one of two: only "not" right before it turns it round (owner, 2026-12-28) ──
_SMALL = r"(?:(?:an?|the|his|her|their|my|that|this|really|actually|even|for|doing|giving|going|using|with|in|about|like|it's|he's|she's|be)\s+){0,4}$"
_NOT_IT = _rx(rf"\b(?:not|isn't|ain't|aren't|wasn't|isnt|aint)\s+{_SMALL}")
_DENIED = _rx(rf"\b(?:no|never|without|none|neither|nobody|nothing|cannot|cant|dont|\w+n't)\s+(?:(?:think|say|want|have|give|need|do|use)\s+)?{_SMALL}")


def _named(before: str, label: str, other: str) -> str:
    """What naming one of the two means after these words: it, the other one, or BOTH when it is denied but not by "not"."""
    return other if _NOT_IT.search(before) else BOTH if _DENIED.search(before) else label


def _one_of(found: set):
    """A denied mention counts only when nothing else is named."""
    return _one(found - {BOTH} or found)


# ── adult or child ──
_CHILD = r"\b(?:child|children|kid|kiddo|baby|infant|toddler|new[\s-]?born|neonate|pa?ediatric|peds|little\s+(?:one|guy|girl|boy|man|kid)|(?:young|small)\s+(?:boy|girl|one))\b"
_ADULT = r"\b(?:adult|grown(?:[\s-]?up)?|(?:old|older|elderly|big|grown|young)\s+(?:man|woman|guy|lady|male|female)|elderly|(?<!little )(?:man|woman|lady|gentleman)|(?:in\s+)?(?:his|her|their)\s+(?:twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties|20s|30s|40s|50s|60s|70s|80s|90s))\b"
_TEEN = r"\b(?:teen(?:s|ager|age|aged)?|adolescent|high\s+school\w*)\b"
_AGE_NUMBER = rf"\b(?:\d{{1,3}}|{v6_ages._NUM})\b(?!\s*(?:kg|kgs|kilo\w*|lbs?|pounds?|%|mg|ml|min\w*|sec\w*|hours?|days?|weeks?|months?))"


_ROUND = (r"(?:(?:um+|uh+|yeah|yes|yep|well|maybe|probably|about|around|like|roughly|almost|nearly|only|just|i(?:'d|\s+would)?\s+(?:think|say|guess)|he's|she's|they're|he\s+is|she\s+is"
          r"|the\s+(?:patient|kid|child)\s+is|looks?(?:\s+like)?|an?)\s+)*")
_IS_AN_AGE = re.compile(rf"^\W*{_ROUND}(?:\d{{1,3}}|{v6_ages._NUM})(?:\s*(?:-|or|to)\s*(?:\d{{1,3}}|{v6_ages._NUM}))?(?:[\s-]*(?:years?|yrs?|yo)(?:[\s-]*old)?)?"
                       r"(?:\s+(?:or\s+so|maybe|probably|ish|i\s+(?:think|guess)|years?))*\W*$")


# Who says it is not who it is about: "her mom says she's 5", "9 according to mom" (owner, 2026-12-28)
_SAYS = _rx(r"(?:^|(?<=[,.;!?])|\b(?:and|but)\b)[^,.;!?]*?\b(?:says?|said|told\s+(?:me|us)|tells\s+(?:me|us)|thinks?|thought|guess(?:es|ed)|reckons?|claims?|swears|reports?|states?)\b(?:\s+that\b)?")
_BY_WHOM = _rx(r"\b(?:according\s+to|per|from)\s+(?:(?:the|his|her|their|a)\s+)?[\w-]+(?:'s)?")
_KIN = r"(?:the|his|her|their|a|my|our)"
_IS_THE_PARENT = _rx(rf"^\W*(?:(?:um+|uh+|yeah|yes|yep|no|well|it's|its|it\s+is|that's|he's|she's|he\s+is|she\s+is|this\s+is|the\s+(?:patient|pt)\s+is|patient's|patient\s+is)\s+)*(?:{_KIN}\s+)?{v6_ages.PARENT}(?:\s+of\b.*)?\W*$")
_PARENT_IS_N = _rx(rf"\b(?:{_KIN}\s+)?{v6_ages.PARENT}(?:'s|\s+is)\s+(?:(?:about|around|like|only|maybe)\s+)*\d+\b[^,.;!?]*")


def his_own(text: str) -> str:
    """The reply without a family member's age ("her mom is 30"): what may go in his record."""
    return re.sub(_PARENT_IS_N, " ", text.replace("\u2019", "'"))


def _without_who_says(t: str) -> str:
    return _BY_WHOM.sub(" ", _SAYS.sub(" ", t)) if not _NOT_SURE.search(t) else t


def age_words(text: str):
    """The one age the reply states, written out ("5 years old", "6 months old"), or None."""
    t = _PARENT_IS_N.sub(" ", _without_who_says(plain(text)))
    young = re.findall(rf"\b(\d{{1,2}}|{v6_ages._NUM})[\s-]*(month|week|day)s?\b", t)
    if young:
        return f"{int(v6_ages.number(young[0][0]))} {young[0][1]}s old" if len(young) == 1 else None
    years = age(text)[1]
    return f"{years} years old" if years is not None else None


def age(text: str):
    """("child" | "adult" | "teen" | "unsure" | BOTH | None, the age in years when one number says it). A stated age is the answer, whoever
    says it. A family word is an adult only when the patient is that person ("it's his dad"), not in "he's with his mom"."""
    t = plain(text)
    if _A_QUESTION.match(t):
        return None, None
    if _NOT_SURE.search(t):
        return UNSURE, None
    found, years = set(), []
    t = _PARENT_IS_N.sub(" ", _without_who_says(t))
    if any(_IS_THE_PARENT.match(c) for c in re.split(r"[,.;!?]", t)):
        found.add("adult")
        t = re.sub(rf"\b(?:{v6_ages.PARENT})\s+(?:of|with)\b[^,.;!?]*", " ", t)
    if re.search(r"\b\d+\s*(?:months?|weeks?|days?)\b|\b(?:months?|weeks?)\s+old\b", t):
        found.add("child")
    t = re.sub(r"\b(?:\d+|a|few|couple\s+of)\s*(?:-\s*)?(?:months?|weeks?|days?)(?:[\s-]*old)?\b", " ", t)
    for c in clauses(t):
        for rx, label, other in ((_CHILD, "child", "adult"), (_ADULT, "adult", "child"), (_TEEN, "teen", "teen")):
            for m in re.finditer(rx, c):
                found.add(_named(c[:m.start()], label, other))
        for m in re.finditer(_AGE_NUMBER, c) if _IS_AN_AGE.match(c) else ():
            n = v6_ages.number(m.group(0))
            if n is None or n > 120 or m.group(0) == "one" and not re.match(r"\W*(?:year|yr)|\W*$", c[m.end():]):
                continue
            years.append(int(n))
            found.add("child" if n < 12 else "teen" if n < 18 else "adult")
    if "teen" in found and found <= {"teen", "adult"} and not years:
        found = {"teen"}
    got = _one_of(found)
    return got, years[0] if len(set(years)) == 1 and got in ("child", "teen", "adult") else None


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
                found.add(_named(c[:m.start()], label, other))
                if re.match(r"(?:'s|\s+is)\s+(?:fine|ok(?:ay)?|good|alright|all\s+right)\b", c[m.end():]):      # "the baby is fine": the other one?
                    found.add(other)
    return _one_of(found)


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
_IM = r"(?<!')\bi\.?m\b(?!\s+(?:not(?!\s+work)|going|\w+ing)\b)|\bintramuscular\w*|\b(?:in\s+(?:the\s+|his\s+|her\s+)?)?(?:muscle|thigh)\b|\b(?:shots?|jabs?|injections?|auto[\s-]?injectors?|epi[\s-]?pens?)\b"
_DRIP = r"\b(?:infusion|drip|hang(?:ing)?\s+(?:it|one|a\s+bag)|pump)\b"


# Given already, or it did not work: not asked for (owner, 2026-12-28)
_HAD_IT = _rx(r"\b(?:already|gave|given|used|tried|(?:he|she|they|patient|pt)(?:'s)?\s+(?:got|had)|received|after|failed|failing|fails|(?:not|\w+n't)\s+(?:work|help|do|touch)\w*|no\s+(?:effect|change|response|help|better|improvement))\b")


# "Not another shot": one was given, and it does not say the infusion (owner, 2026-12-28)
_NOT_ANOTHER = _rx(r"\b(?:not|no|never|without|cannot|cant|dont|\w+n't)\s+(?:[\w']+\s+){0,4}?(?:another|more|second|third|extra|other|repeat)\s+(?:\w+\s+)?$")


def epi(text: str):
    """"IM", "infusion", "again" (IV, yes, no, or one already given: neither one), BOTH or None."""
    t = re.sub(r"\b(?:so|now|then)\b", ",", plain(text))
    if _A_QUESTION.match(t):
        return None
    found = set()
    for c in clauses(t):
        for rx, label, other in ((_IM, "IM", "infusion"), (_DRIP, "infusion", "IM")):
            for m in re.finditer(rx, c):
                found.add(BOTH if _HAD_IT.search(c) or _NOT_ANOTHER.search(c[:m.start()]) else _named(c[:m.start()], label, other))
    if found:
        return _one_of(found)
    if re.search(r"\b(?:iv|io|intravenous|push|bolus)\b", t) or re.search(_YES, t) or re.search(_NO, t) or _NOT_SURE.search(t):
        return "again"
    return None


# ── Pocket's questions (owner, 2027-01-01) ──
# Pocket reads "can't" as ket and "don't" as dilt, its sound-alikes for a voice: in a reply they are not a drug
_NOT_YET = _rx(r"\b(?:hang|hold)\s+on\b|\bone\s+(?:sec\w*|moment|minute)\b|\bstand\s?by\b|\blet\s+me\s+(?:check|see|look|find\s+out)\b|\bchecking\b|\bwait\b|\bnever\s?mind\b"
               r"|\bcan\s+not\s+(?:tell|say)\b")
_CONTRACTED = _rx(r"\b\w+n't\b|\b(?:cannot|cant|dont|nor)\b")


def to_pocket(text: str) -> tuple:
    """(the reply as Pocket may be sent it, that it said it has no answer yet, that it turns something down)."""
    t = " ".join((text or "").replace("\u2019", "'").split())
    left = _NOT_YET.sub(" ", _NOT_SURE.sub(" ", t))
    refused = bool(_NEGATOR.search(left))
    said = _CONTRACTED.sub(" ", left)
    return " ".join(said.split()), left != t, refused


# ── allergy signs ──
def _low_pressure(t: str) -> bool:
    """A systolic under 90 in the reply: "BP is 70 over 40", "70/40", "systolic is 80" (owner, 2026-12-28)."""
    pairs = [(int(a), int(b)) for a, b in re.findall(r"\b(\d{2,3})\s*(?:/|over)\s*(\d{2,3})\b", t)]
    alone = [int(a) for a in re.findall(r"\b(?:bp|pressure|systolic|sbp)\b\D{0,12}(\d{2,3})\b(?!\s*(?:/|over|%))", t)]
    return any(b < a < 90 for a, b in pairs) or any(30 <= a < 90 for a in alone) or v6_pressure.low(t)


def allergy(text: str):
    """"yes", "no", "unsure", BOTH or None. A sign named is yes (v6_allergy)."""
    import v6_allergy
    t = plain(text)
    has, denied = v6_allergy.signs(t)
    if has or _low_pressure(t):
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

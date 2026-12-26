"""A pulse or heartbeat said to be absent (owner, 2026-12-26; finding 154). One rule: any words that say it is absent, gone, lost, not felt or
not found mean no pulse. The sentence is read as three parts: what is looked for (a pulse, a heartbeat), where (the carotid, a wrist, below the
tourniquet), and the words that say it is not there, before it or after it.

Not no pulse: a pulse missing at a limb, a pulse oximeter, a weak pulse, a denial ("hasn't lost his pulse"), a doubt, and an unborn baby's
heartbeat. A missing radial pulse is its own answer: the medic is asked about a pulse. Words only: no model, no dose."""
from __future__ import annotations

import re

import v6_ages


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_LIMB = (r"(?:foot|feet|toes?|hands?|fingers?|arms?|forearms?|legs?|limbs?|wrists?|ankles?|knees?|elbows?|calf|calves|thighs?|stump|extremit\w*"
         r"|distal(?:ly)?|radial|pedal)")
_CENTRAL = r"(?:carotid|femoral|central|apical)"
_WRIST = r"(?:radial|brachial|ulnar)"
_FAR = r"(?:distal|pedal|dorsalis|pedis|dp|pt|posterior|tibial|popliteal|peripheral|foot|feet|toe|hand|finger|arm|forearm|leg|limb|wrist|ankle)"
_SIDE = r"(?:left|right|both|either|bilateral)"
_END = r"(?=\s*(?:$|[,.;:!?]|(?:and|but|or|so|now|at\s+all|either|anywhere|again|yet|what|then|on)\b))"

# What is looked for: never the oximeter, nor a finding about a pulse that is there
_PULSE = (r"(?:(?:pulses?|pulsations?|heart\s?beats?)\b(?![\s-]*(?:ox|sat|reading|deficit|pressure|width|wave|check|change|problem|issue|parado|less\b)))")
_ARTERY = rf"(?:carotids?|femorals?|radials?|brachials?){_END}"                  # "no carotid"
_WORD = rf"palpable|detectable|discernible|appreciable|obvious|spontaneous|more|{_CENTRAL}|{_WRIST}|{_FAR}|{_SIDE}|(?:signs?|evidence|trace|hint|sort|kind)\s+of|[\w-]+\s+(?:or|nor)"
_ANY = rf"(?:(?:a|an|any|single|{_WORD})\s+)*"
_HIS = rf"(?:(?:a|an|any|single|his|her|their|the|my|our|your|that|this|its|\w+'s|{_WORD})\s+)*"

# Where, after it: "in his foot", "felt in the foot", "below the tourniquet". Not a new statement ("no pulse, shot in the leg").
_NEW_WORDS = r"(?!(?:and|but|with|he|she|is|are|shot|stab\w*|hit|bleed\w*|blast\w*|gsw|crush\w*|burn\w*|amput\w*|trapped|wound\w*|injur\w*|fell|fall|broke\w*|fractur\w*|blown|missing|after|since|tourniquet|tq)\b)"
_WHERE = (rf"(?:\s+(?:(?:(?:motor|sensation|movement|feeling|sensory|or|and|no)\s+)*(?:and\s+(?:no\s+)?(?:cold|cool|pale|blue|numb\w*|sensation|movement|feeling|motor)\s+)?(?:{_NEW_WORDS}[\w']+\s+){{0,4}}?{_LIMB}\b"
          rf"|(?:{_NEW_WORDS}[\w']+\s+){{0,2}}?(?:below|distal\s+to|past|under|beyond)\s+(?:(?:the|his|her|that|a)\s+)?(?:tourniquet|splint|tq|fracture|injury|wound|break|knee|elbow|cast)\b)"
          r"|\s*,\s*(?:below|distal\s+to|past)\s+(?:the\s+)?(?:tourniquet|splint|tq)\b)")

# Not there, said before it
_CANT = (r"(?:can'?t|cannot|can\s+not|couldn'?t|could\s+not|unable\s+to|not\s+able\s+to|don'?t|do\s+not|doesn'?t|does\s+not|didn'?t|did\s+not|haven'?t|have\s+not|hasn'?t|has\s+not"
         r"|failed\s+to|no\s+longer|never|not|ain'?t|(?:nobody|no\s+one|none\s+of\s+us)(?:\s+(?:can|could|has))?)")
_ADVERB = r"(?:(?:even|seem|to|really|actually|currently|still|reliably|be|able|been|now|i|we)\s+)*"
_FEEL = r"(?:feel|feeling|felt|find|finding|found|palpat(?:e|ing|ed)|appreciat(?:e|ing|ed)|locat(?:e|ing|ed))"
_FIND = rf"(?:{_FEEL}|get|getting|got|gotten|detect(?:ing|ed)?|hear(?:ing|d)?|obtain(?:ing|ed)?|have|has|having|had|see(?:ing)?|pick(?:ing)?\s+up)"
_BEFORE = (rf"\b(?:no|zero|without|absent|missing|negative|non-?palpable|impalpable|undetectable)\s+{_ANY}{_PULSE}"
           rf"|\b(?:no|without)\s+{_ANY}{_ARTERY}|\blost\s+{_HIS}{_PULSE}"
           rf"|\b{_CANT}\s+{_ADVERB}{_FIND}\s+{_HIS}{_PULSE}|\b{_CANT}\s+{_ADVERB}{_FEEL}\s+{_HIS}{_ARTERY}"
           rf"|\bthere(?:\s+is\s+not|\s+isn'?t|'s\s+not|\s+ain'?t|\s+wasn'?t|\s+was\s+not|\s+aren'?t)\s+{_ANY}{_PULSE}"
           rf"|\b(?:don'?t|do\s+not|doesn'?t)\s+think\s+(?:that\s+)?(?:he|she|they|it|there|i|we)(?:'s|'ve)?\s+(?:(?:is|has|have|got|feel|felt|can)\s+)*{_ANY}{_PULSE}"
           rf"|\b(?:nothing|negative)\s+(?:on|at|for|from|with)\s+{_HIS}(?:pulse(?:\s+check)?(?![\s-]*(?:ox|deficit))|carotids?|femorals?)\b")
# Not there, said after it
_IS = r"(?:'s)?\s+(?:(?:is|are|was|were|has|have|now|just|all|completely|totally|suddenly|also|been|went|we|we've|i)\s+)*"
_GONE = (r"(?:gone(?!\s+(?:up|down|from|to|back|over|above|below)\b)|absent|lost|missing|disappeared|vanished|(?:went\s+)?away|zero\b|0(?!\s*(?:\.?\d|[-/+]|(?:to|of)\b))|none\b|nil\b|nonexistent|non-existent|undetectable"
         rf"|(?:non|un|im)-?\s?palpable|stopped{_END})")
_NOT_THERE = (r"(?:'s)?\s+(?:(?:is|was|are|were|can|could)\s+)?(?:now\s+)?(?:not|isn'?t|aren'?t|wasn'?t|can'?t|cannot|couldn'?t|never|no\s+longer)\s+(?:be\s+)?"
              r"(?:there|present|palpable|palpated|felt|found|detected|detectable|located|obtained|obtainable)\b")
_THEN = r"(?:\s*[,;:.?-]\s*|\s+)(?:(?:and|but|then|now|still|it'?s|its|it|is|we|i|he|she|got|just)\s+)*"
_NOTHING = (rf"(?:gone|(?:we\s+|he\s+)?lost\s+it|(?:found\s+|felt\s+|feel\s+|feeling\s+|getting\s+|there'?s\s+|there\s+(?:is|was)\s+)?(?:nothing|none|nada|nope|zilch)|zero|absent|negative|no|not\s+there"
            rf"|(?:can'?t|cannot|couldn'?t|didn'?t|don'?t|unable\s+to|not\s+able\s+to)(?:\s+{_ADVERB}{_FIND}\s+(?:one|it|any|anything))?"
            rf"|there\s*(?:isn'?t|is\s+not|wasn'?t|'s\s+not|was\s+not)(?:\s+(?:one|any|anything))?)(?:\s+(?:there|found|felt))?{_END}")
_AFTER = (rf"\b{_HIS}{_PULSE}(?:{_WHERE})?(?:{_IS}{_GONE}|{_NOT_THERE}|(?:\s+(?:was|were)\s+(?:there|present|good|strong|weak|thready|faint))?{_THEN}{_NOTHING})"
          rf"|\b{_HIS}pulse\s+check{_THEN}{_NOTHING}")
_HEART = (rf"\bheart(?:'s|\s+has|\s+just)*\s+(?:stopped|quit)(?:\s+beating\b|{_END})|\bheart(?:'s|\s+is)?\s+(?:not|isn'?t|no\s+longer)\s+beating\b")
_LESS = r"\bpulse(?:less\b|\s+less\b(?!\s+than))"

_ABSENT = _rx(rf"(?:{_AFTER}|{_BEFORE}|{_HEART}|{_LESS})(?P<where>{_WHERE})?")
_LIMB_HAS = _rx(rf"(?:^|[,.;!?])\s*(?:(?:his|her|the|that|left|right|injured)\s+)*{_LIMB}\s+(?:(?:has|is|still|now)\s+)*$")
_HAS_ONE = _rx(r"\b(?:has|got|there's|there\s+is|with|still|good|strong|weak|faint|thready|bounding|fast|rapid|slow|regular|steady|irregular)\s+(?:(?:a|an|his|her|the|good|strong|weak|carotid|femoral|radial)\s+)*$")
# Before it, in the same clause: denied, almost, or not known
_DENIED = _rx(r"(?:\b(?:not|never|almost|nearly|hasn'?t|haven'?t|didn'?t|isn'?t|wasn'?t)|n't)\s+(?:(?:yet|ever|actually|been)\s+)*$")
_DOUBT = _rx(r"\b(?:not\s+sure|unsure|whether|(?:check\w*|see|tell|know)\s+if)\b[^,.;!?]*$")
_FOUND_AFTER = _rx(rf"\b(?:found|feel|felt|have|has)\s+(?:it|one)(?:\s+now)?{_END}|\bgot\s+one\s+(?:now|back)\b")
_FETAL = _rx(r"\bf(?:o)?et(?:al|us)\b|\bunborn\b|\bin\s+utero\b")
_BORN = _rx(r"\bborn\b|\bdeliver\w*|\bbirth\b|\bcame\s+out\b|\bnewborn\b")
_BABY = _rx(r"\bbab(?:y|ies)\b")
_TOURNIQUET = _rx(r"\b(?:tourniquet|tq|splint)\b")


def _kind(t: str, m: re.Match) -> str:
    said, noun = m.group(0), re.search(r"heart\s?beat", m.group(0), re.I)
    if noun and (_FETAL.search(t) or v6_ages.pregnant(t) and _BABY.search(t) and not _BORN.search(t)):
        return "other"                      # an unborn baby's heartbeat
    before = t[:m.start()]
    verb = re.match(r"(?:lost|without|absent|missing|pulseless|pulse\s+less)\b", said, re.I)
    if verb and _DENIED.search(before) or _DOUBT.search(before):
        return "other"                      # "hasn't lost his pulse", "not sure if the pulse is gone"
    head = said[:m.start("where") - m.start()] if m.group("where") else said
    what = re.search(rf"{_PULSE}|\bpulseless", head, re.I)
    if m.group("where") or what and re.search(_WHERE, head[what.end():], re.I) or _LIMB_HAS.search(before):
        return "limb"
    if re.search(rf"\b{_CENTRAL[:-1]}|carotids|femorals)\b", head, re.I):
        return "no"
    if re.search(rf"\b(?:{_WRIST[3:-1]}|radials|brachials)\b", head, re.I) and not re.search(rf"\b(?:{_SIDE})\b", head, re.I):
        return "limb" if _TOURNIQUET.search(t) else "wrist"
    if re.search(rf"\b(?:{_FAR}|{_WRIST[3:-1]})\b", head, re.I):
        return "limb"
    return "no"


def absent(text: str) -> list:
    """[(start, end, kind)] for each time the words say a pulse is not there: "no" (no pulse), "wrist" (no radial pulse), "limb", or "other"."""
    t, out, at = text or "", [], 0
    while True:
        m = _ABSENT.search(t, at)
        if m is None:
            break
        kind = _kind(t, m)
        apart = re.search(rf"[,;:.?-]\s*(?:\w+\s+)*?{_NOTHING}$", m.group(0), re.I) or re.search(rf"\b{_NOTHING}$", m.group(0), re.I)
        noun = re.search(_PULSE, m.group(0), re.I)
        if apart and noun and not re.search(r"\bnow\b|\bgone\b|\blost\s+it\b", m.group(0), re.I) and _HAS_ONE.search(t[:m.start() + noun.start()]) \
                and not re.match(rf"(?:{_BEFORE})", m.group(0), re.I):
            at = m.start() + noun.end()     # "has a pulse, no"
            continue
        out.append((m.start(), m.end(), kind))
        at = max(m.end(), m.start() + 1)
    found = [m.start() for m in _FOUND_AFTER.finditer(t) if not re.search(r"(?:\b(?:not|never|cannot|no\s+longer)|n't|\bcant)\s+(?:\w+\s+)?$", t[:m.start()], re.I)]
    return [(a, b, "other" if k == "no" and any(f >= b for f in found) else k) for a, b, k in out]


def gone(text: str) -> list:
    """Where the words say there is no pulse."""
    return [(a, b) for a, b, k in absent(text) if k == "no"]


def wrist_only(text: str) -> bool:
    """No radial pulse, and nothing that says there is no pulse at all."""
    kinds = {k for _, _, k in absent(text)}
    return "wrist" in kinds and "no" not in kinds


def only_heartbeat(text: str) -> bool:
    """No pulse is said only as no heartbeat: in a pregnant patient it may be the baby's."""
    t = text or ""
    spans = gone(t)
    return bool(spans) and all(re.search(r"heart\s?beat", t[a:b], re.I) for a, b in spans)

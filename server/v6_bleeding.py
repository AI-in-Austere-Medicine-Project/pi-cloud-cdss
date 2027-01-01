"""Heavy bleeding (owner, 2026-12-26). One rule: any words that say the bleeding is bad, heavy, a lot, everywhere or won't stop are heavy
bleeding. The sentence is read as two parts, in either order: the bleeding or the blood, and how much of it or that it will not stop.

Not heavy bleeding: what is denied, stopped, past or feared, blood that is given or measured, and bleeding that is not from a wound (a nosebleed,
the gums, the gut), unless a limb or the groin is named too. Words only: no model, no dose."""
from __future__ import annotations

import re


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_BLEED = r"(?:bleed(?:s|ing|er|ers)?|bled|h(?:a)?emorr?h?ag\w*)"
_BLOOD = (r"(?:blood\b(?!\s+(?:pressure|sugar|glucose|gas|gases|products?|transfus\w*|types?|draws?|tests?|samples?|cultures?|thinners?|clots?|work|bank|bags?|cells?|donors?|drawn|taken|volume|count|alcohol|vessels?|flow)\b))")
_LOTS = r"(?:(?:a\s+(?:whole\s+)?(?:lot|ton|bunch)|lots|tons|loads|gallons|pools?|puddles?)\s+of|(?:so|too|that|this)\s+much|(?:one|two|three|four|a|\d+(?:\.\d+)?)\s+(?:lit(?:er|re)s?|pints?|quarts?)\s+of)"
_BAD = r"(?:bad|heavy|severe|massive|serious|major|huge|big|terrible|horrible|awful|crazy|insane|nasty|profuse|brisk|significant|excessive|uncontroll(?:ed|able)|non-?\s?stop|hard|fast|steady|worse)"
_VERY = r"(?:(?:really|real|pretty|very|so|super|quite|too|pretty\s+much|getting|much)\s+)*"
_END = r"(?=\s*(?:$|[,.;:!?]|over\s+(?:here|there)\b|(?:and|but|from|in|on|at|now|he|she|it|we|i|out|again|what|right|here|there|with|since)\b))"
_HOW = (rf"(?:{_VERY}{_BAD}{_END}|(?:badly|heavily|profusely|severely|massively|uncontroll\w*|everywhere|all\s+over|(?:a\s+(?:whole\s+)?(?:lot|ton)|a\s+good\s+bit|lots|(?:too|so)\s+much)\b(?!\s+(?:less|better|slower))|through\s+(?:the|his|her|it|every\w*|all)|out\s+of\s+control|to\s+death|non-?\s?stop"
        r"|like\s+(?:crazy|hell|mad|a\s+\w+))\b)")
_BETWEEN = r"(?:(?!(?:no|not|never|and|but|isn't|wasn't|less|pain|stopped|controlled|slow\w*)\b)[\w']+\s+){0,5}?"
_NO_STOP = (r"(?:(?:won'?t|will\s+not|do(?:es)?n'?t|does\s+not|isn'?t|is\s+not|ain'?t|not|hasn'?t|has\s+not|can'?t|cannot|can\s+not|couldn'?t|never)\s+(?:(?:be|been|even|really|get|yet)\s+)*"
            r"(?:stop\w*|quit\w*|slow\w*|controlled|contained|clot\w*|let(?:ting)?\s+up|under\s+control))")
_CANT = r"(?:can'?t|cannot|can\s+not|couldn'?t|could\s+not|unable\s+to|not\s+able\s+to|haven'?t\s+been\s+able\s+to|(?:nobody|no\s+one)\s+can)\s+(?:(?:seem|even|to|get|really)\s+)*"
_FLOWS = r"(?:pour(?:s|ing|ed)?|gush(?:es|ing|ed)?|spurt(?:s|ing|ed)?|squirt(?:s|ing|ed)?|pump(?:s|ing)|spray(?:s|ing|ed)?|shoot(?:s|ing)|pool(?:s|ing))"

_HEAVY = _rx(
    rf"\b(?:{_BAD}|badly|heavily|profusely|severely|massively)\s+(?:(?!(?:no|not|and|but|pain)\b)[\w'-]+\s+)?{_BLEED}\b|\b{_LOTS}\s+(?:[\w'-]+\s+){{0,2}}?(?:{_BLEED}\b|{_BLOOD})"           # "bad bleed", "lots of blood"
    rf"|\b{_BLEED}(?:'s)?\s+{_BETWEEN}{_HOW}|\b{_BLEED}\s+{_BETWEEN}{_NO_STOP}\b"                                                            # "bleeding from his leg real bad"
    rf"|\b{_NO_STOP}\s+(?:the\s+)?{_BLEED}\b|\bkeeps?\s+(?:on\s+)?bleeding\b"
    rf"|\b{_CANT}(?:(?:stop|control|slow|contain)\s+)?(?:(?:the|this|that|his|her|their|it|all|leg|arm)\s+)*(?:to\s+(?:stop|quit)\s+)?{_BLEED}(?:\s+{_BETWEEN}(?:to\s+stop|stopped|controlled|slowed|under\s+control))?\b"
    # "can't find the bleeding", "why isn't the bleeding stopping", "don't have the bleeding under control" (owner, 2026-12-28; finding 174)
    rf"|\b{_CANT}(?:find|locate|see)\s+(?:(?:where|the|this|that|his|her|their|source|of|is|it|it'?s|he|he'?s|she|she'?s|all|coming|from)\s+){{1,6}}?{_BLEED}\b(?!\s+(?:control|kit|card)\b)"
    rf"|\b(?:haven'?t|have\s+not|hasn'?t|has\s+not)\s+(?:been\s+able\s+to\s+)?(?:found|find|located|locate)\s+(?:(?:where|the|this|that|his|her|their|source|of|is|it|it'?s|he|he'?s|she|she'?s|all|coming|from)\s+){{1,6}}?{_BLEED}\b(?!\s+(?:control|kit|card)\b)"
    rf"|\b(?:isn'?t|won'?t|hasn'?t|doesn'?t|wouldn'?t)\s+(?:(?:the|this|that|his|her)\s+)?{_BLEED}\s+(?:(?!(?:and|but|not)\b)[\w']+\s+){{0,5}}?(?:stop\w*|slow\w*|clot\w*)\b"
    rf"|\b(?:do(?:es)?n'?t|do(?:es)?\s+not|haven'?t|have\s+not|hasn'?t|has\s+not)\s+(?:(?:got|gotten|have|had|get|yet|really|even)\s+)*(?:(?:the|this|that|his|her|all)\s+)+{_BLEED}\s+"
    rf"(?:(?!(?:and|but)\b)[\w']+\s+){{0,4}}?(?:under\s+control|controlled|stopped|contained)\b"
    rf"|\bblood\s+{_NO_STOP}\b|\bblood\s+(?:just\s+)?keeps\s+(?:on\s+)?(?:coming|pouring|flowing)\b|\bblood(?:'s)?\s+(?:(?:is|was|just|coming|going|that's|it's)\s+)*(?:everywhere|all\s+over|{_FLOWS}\b)|\b{_FLOWS}\s+(?:[\w']+\s+)?{_BLOOD}"
    rf"|\b(?:covered|soaked|drenched)\s+(?:in|with)\s+(?:\w+\s+)?{_BLOOD}|\blosing\s+(?:(?:his|her|their)\s+)?blood\s+{_VERY}(?:fast|quick\w*|rapidly)\b"
    rf"|\b{_BAD}\s+blood\s+loss\b|\bblood\s+loss\s+(?:is\s+)?{_VERY}{_BAD}{_END}")

# Before it, in the same clause: denied, past or feared
_NOT = _rx(r"(?:\b(?:no|not|without|denies|denied|never)|\b(?:is|are|was|were|does|do|did|has|have)n'?t)\s+(?:(?:a|an|any|really|actually|actively|currently|there|that|very|lose|losing|lost|see|seeing|have|having|had|been|real)\s+)*$"
           r"|\b(?:history\s+of|hx\s+of|h/o|risk\s+(?:of|for)|prevent\w*|avoid\w*|caus\w+|worried\s+about|watch\w*\s+for|in\s+case\s+of|no\s+longer|if\s+(?:there's|there\s+is|the|he\s+has|it's))\s+(?:(?:a|an|any|the)\s+)*$")
_HAD_STOP = _rx(r"\b(?:not|n't|won't|never|hasn't|can't|cannot|couldn't)\s+(?:\w+\s+){0,4}$")
_STOPPED = _rx(rf"(?:[,.;]\s*|\b(?:{_BLEED}|it|it's|that|now|but|finally)\s+)(?:(?:has|have|is|was|'s|now|it's|finally|all|mostly)\s+)*(?:stopped|controlled|under\s+control|resolved)(?=\s*(?:$|[,.;!]|(?:now|and|what|with|after)\b))")
_WONT = _rx(rf"\b{_NO_STOP}\b|\b{_CANT}(?:stop|control|slow|contain|get)?\b")
_NOT_FOUND = _rx(rf"\b{_CANT}(?:find|locate|see)\b")          # "can't find the bleeding, I think it stopped"
_ASKS_IF = _rx(r"^\W*(?:is|was|are)\s+(?:the|his|her|it|he|she)\b")
_LONG_AGO = _rx(r"^[^,.;!?]*\b(?:yesterday|last\s+(?:night|week|month|year))\b")
_BLOOD_GIVEN = _rx(r"\b(?:give|gave|giving|given|needs?|needed|transfus\w*|receiv\w*|order\w*|request\w*|carry|hang|hung)\s+(?:(?:him|her|them|the\s+patient|to|some|have)\s+)*$")
# Not from a wound: beside the words rule 0 leaves out already
_ELSEWHERE = _rx(r"\bgums?\b|\bdental\b|\btooth\b|\bteeth\b|\bnose\b|\bnasal\b|\bbrain\b|\bcerebral\b|\bhead\s+bleed|\bmenstrua\w*|\bperiods?\b|\burin\w*|\bpee\w*|\bstools?\b|\bpoop\w*|\bbowel\b|\bhematuria\b"
                 r"|\b(?:cough|vomit|puk|throw|spit)\w*\b[^,.;!?]*\bblood\b|\bblood\s+in\s+(?:his|her|the|their)?\s*(?:mouth|airway|throat|lungs?|sputum|vomit|eyes?|catheter|foley)\b")


# Bleeding that is denied (owner, 2026-12-28): "no massive hemorrhage", "he isn't bleeding", "massive hemorrhage: none". Not when how much is
# what is denied ("not bleeding much"), or when the words after it say that it bleeds ("no bleeding bad from his leg", said for "no, bleeding bad")
_DENY = r"(?:no|not|without|denies|denied|denying|negative\s+for|zero|isn'?t|aren'?t|ain'?t|(?:do|does|did)(?:n'?t|\s+not)\s+(?:see|have|find)(?!\s+the\b)|can(?:'?t|not)\s+(?:see|find)\s+any)"
_DENIED_OF = (r"(?:(?:any|a|an|active|actively|major|massive|severe|significant|serious|heavy|big|obvious|visible|external|internal|uncontrolled|catastrophic|arterial|pulsatile|gross|frank|life[\s-]threatening|signs?|evidence|of|see"
              r"|seeing|having|have|really|currently|there|limb|extremity|junctional)\s+)*")
_STILL_SAYS = (rf"(?!\s+(?:{_VERY}{_BAD}{_END}|{_HOW}|{_NO_STOP}|{_FLOWS}|much|a\s+lot|that|as|control\w*|under|stop\w*|slow\w*|kit|vessels?|sites?|points?|is\b|has\b))")
_DENIED = _rx(rf"\b{_DENY}\s+{_DENIED_OF}{_BLEED}\b(?:\s+out\b)?{_STILL_SAYS}(?:\s+(?:from|on|in|at|to)\s+(?:(?:his|her|the|their|left|right|upper|lower|either|any|back|of|both)\s+)*[a-z]+\b)?"
              rf"|\b(?:(?:active|major|massive|severe|significant|external|uncontrolled)\s+)*{_BLEED}\s*[:-]?\s*(?:is\s+)?(?:none|negative|nil|absent|denied)(?=\s*(?:$|[,.;!]))")
_POURS = _rx(r"(?<!not )(?<!isn't )(?<!nothing )\b(?:pour|gush|spurt|squirt|spray|soak|pool)\w*")


def asserted(text: str) -> str:
    """The turn without the bleeding it denies. "No bleeding from the arm but the thigh is gushing" is still bleeding: from the thigh."""
    t = (text or "").replace("\u2019", "'")
    left = _DENIED.sub(" ", t)
    return _DENIED.sub(" bleeding ", t) if left != t and _POURS.search(left) else left


def denied(text: str) -> bool:
    """The turn denies bleeding, and says none."""
    t = asserted(text)
    return t != (text or "").replace("\u2019", "'") and not _BLEEDS.search(t) and not heavy(t)


def heavy(text: str) -> bool:
    """The turn says there is heavy bleeding now."""
    t = " ".join(asserted(text).split())
    said = [m for m in _HEAVY.finditer(t) if not _NOT.search(t[:m.start()]) and not (re.search(r"\bblood\b", m.group(0), re.I) and _BLOOD_GIVEN.search(t[:m.start()]))]
    if not said or _ASKS_IF.search(t) or _LONG_AGO.search(t[said[-1].end():]):
        return False
    # "bleeding bad but it's stopped"; not "can't get it stopped"
    return not any(m.start() >= said[-1].start() and m.end() > said[-1].end() and not _HAD_STOP.search(t[:m.end()].rsplit(" ", 1)[0] + " ") for m in _STOPPED.finditer(t)) or bool(_WONT.search(_NOT_FOUND.sub(" ", t)))


# Blood from inside an ear is not a wound to press on: the search (owner, 2026-12-27). A cut ear or earlobe is the head
_EAR_INSIDE = _rx(rf"(?:\b{_BLEED}\b|\bblood\b)[^,.;!?]{{0,30}}?\b(?:from|out\s+of|inside|in)\s+(?:(?:his|her|the|their)\s+)?(?:(?:left|right|both)\s+)?ears?\b(?!\s*lobe)")
_EAR = _rx(r"\bears?\b(?!\s*lobe)")


def ear_inside(text: str) -> bool:
    return bool(_EAR_INSIDE.search(text or ""))


def not_a_wound(text: str) -> bool:
    return bool(_ELSEWHERE.search(text or "")) or ear_inside(text)


# Other words for a place, and words that only sound like one (owner, 2026-12-27: the whole body)
_SAID_AS = [(_rx(p), to) for p, to in (
    (r"\bunder\s+(?:(?:his|her|their|the)\s+)?(?:(?:left|right)\s+)?arm\b(?!s?\s+(?:is|bone))", "armpit"),
    (r"\b(?:throat|nape|collar\s?bones?|clavicles?|carotids?|jugulars?)\b", "neck"),
    (r"\bfemorals?\b(?!\s+(?:fracture|fx|shaft|neck|head))", "groin"),
    (r"\b(?:butt|butt?ock|ass|arse|bum)\s*-?\s*cheeks?\b", "buttock"),
    (r"\b(?:fingers?|finger\s?tips?|thumbs?|knuckles?)\b", "hand"),
    (r"\b(?:big\s+)?toes?\b", "foot"),
    (r"\b(?:\d+|" + r"ten|fifteen|twenty|thirty|forty|fifty|sixty|hundred" + r")[\s-]*(?:feet|foot|ft)\b", " "),      # how far he fell is no foot
    (r"\bribs?(?:\s*cage)?\b|\bflanks?\b", "chest"),
    (r"\b(?:below|above|behind)\s+(?:(?:his|her|the)\s+)?(?:(?:left|right)\s+)?knee\b", "leg"),
    (r"\b(?:below|above)\s+(?:(?:his|her|the)\s+)?(?:(?:left|right)\s+)?elbow\b", "arm"),
    (r"\b(?:crotch|pubic\w*|privates)\b", "groin"),
    (r"\b(?:give|lend)\s+(?:me|us)\s+a\s+hand\b|\bhand\s+(?:me|us|over)\b|\bon\s+(?:the\s+)?other\s+hand\b|\b(?:head|heading|headed|coming|going)\s+back\b", " "),
)]
_SIDE = _rx(r"\b(?:(?:his|her|their|the)\s+)?(?:(?:left|right)\s+side|side)\b(?!\s+of)(?=\W*(?:$|[,.;!?]|and\b|is\b|i\b))")


def _side_of_it(t: str, any_place: re.Pattern) -> str:
    """"Neck, left side" is the neck only (owner, 2026-12-28); "left side" alone is the chest, and "neck and left side" is both."""
    where = r"(?:\s*,?\s*(?:(?:it's|its|on|to|the|his|her)\s+)*)"
    t = re.sub(rf"((?:{any_place.pattern})){where}(?:left|right)\s+side\b", r"\1", t, flags=re.I)
    t = re.sub(rf"\b(?:left|right)\s+side{where}(?=(?:{any_place.pattern}))", " ", t, flags=re.I)
    return _SIDE.sub("chest", t)


_TQ = _rx(r"\b(?:tourniquets?|tq)(?:'s|\s+is)?\s+on\b|\b(?:applied|placed|used|put\s+on|threw\s+on|slapped\s+on)\s+(?:(?:a|the)\s+)?(?:tourniquet|tq)\b")
_TQ_NOT = _rx(r"\b(?:no|not|need\w*|where|without|don'?t|do\s+i|should)\b[^,.;!?]*\b(?:tourniquets?|tq)\b")
_FINE_PART = r"\s+(?:is|looks?|seems?|feels?)\s+(?:fine|ok(?:ay)?|good|alright|all\s+right|clear|intact|pale|cold|numb)\b"


# ── the place, said after it: "his leg", "left arm", "the groin" ──
_PLACE_WORDS = _rx(r"\b(?:it'?s|its|it|is|that'?s|on|in|from|at|to|of|the|his|her|their|my|a|an|left|right|both|upper|lower|inner|outer|near|around|high|up|down|and|or|just|mostly|mainly|um+|uh+|he'?s|she'?s|coming|out|bleeding|bleed|blood"
                   r"|wound|cut|laceration|gash|gsw|gunshot|shot|stab(?:bed)?|side|area|part|one|back\s+of|front\s+of|yes|yeah)\b")
_HEAD = r"(?:head|scalp|skull|face(?!\s*-?\s*(?:down|up|first)\b)|facial|forehead|(?:eye)?brow|temple|cheeks?|chin|jaw|lips?|ears?|mouth|tongue)"
_BACK = r"(?<!came )(?<!come )(?<!coming )(?<!\bis )(?<!'s )(?<!going )(?<!bleeding )back(?!\s+(?:of|to|in|again|up|on|down|from|at|here|there)\b)"
_OTHER = r"(?:shoulders?|hips?|buttocks?|butt|ass)"
_EYE = r"(?:eyes?|eye\s?balls?|eyelids?)"          # never "hold pressure": the search, as for a nose (2026-12-27)
_ELSE_ON_HIM = _rx(rf"\b(?:{_HEAD}|back|{_OTHER}|{_EYE})\b")
HEAD, BACK, OTHER, EYE = (_rx(rf"\b{p}\b") for p in (_HEAD, _BACK, _OTHER, _EYE))
_WOUND = _rx(r"\b(?:wound\w*|lac|lacs|lacerat\w*|cut|cuts|gash\w*|gsw|gunshot|shot|stab\w*|slash\w*|split|torn|hole|puncture\w*|shrapnel|frag\w*|amputat\w*|avuls\w*)\b")
_BLEEDS = _rx(rf"\b{_BLEED}\b|\bblood\b|\b{_FLOWS}\b")
_CLAUSE = re.compile(r"[,;:!?]+|\.(?!\d)|\b(?:and|but|while|with)\b", re.I)
_HANDS_ON = _rx(r"\b(?:tourniquets?|tq|pack\w*|pressure|dressing)\b")
_NOT_THERE = r"\b(?:not|isn't|ain't)\s+(?:(?:in|on|from|at|his|her|their|the|a|my|left|right)\s+)*"


def places(text: str, kinds: dict, bleeding: bool = False, reply: bool = False) -> set:
    """The places on the body the turn says the wound or the bleeding is: the names in `kinds` ({name: pattern}). A place counts in a part of
    the turn that says the wound or the bleeding, or that says only the place ("face is pale" does not count). `bleeding`: only the
    bleeding, never a wound alone. `reply`: the turn answers "where", so "not the leg" and "tourniquet on his leg" are read too."""
    t = " ".join(asserted(text).split())
    for rx, to in _SAID_AS:
        t = rx.sub(to, t)
    any_place = re.compile("|".join(f"(?:{rx.pattern})" for rx in kinds.values()), re.I)
    t = _side_of_it(t, any_place)
    if ear_inside(t) or reply and _EAR.search(t) and not _WOUND.search(t):
        t = _EAR.sub(" ", t)
    if reply:                               # any body part in the reply is the answer, unless it is said not to be it
        t = re.sub(rf"{_NOT_THERE}(?:{any_place.pattern})", " ", t, flags=re.I)
        t = re.sub(rf"(?:{any_place.pattern}){_FINE_PART}", " ", t, flags=re.I)
    out = set()
    for part in _CLAUSE.split(t):
        found = {k for k, rx in kinds.items() if rx.search(part)}
        if not found:
            continue
        wound = bool(_WOUND.search(part))
        if reply or _BLEEDS.search(part) or (wound and not bleeding) or (place_only(part, any_place) and not (wound and bleeding)):
            out |= found
    if reply and not out and _TQ.search(t) and not _TQ_NOT.search(t):
        out = {"limb"}                      # "I put a tourniquet on" is arm or leg
    return out - {"head"} if "eye" in out else out


def head_bleeds(text: str, any_place: re.Pattern) -> bool:
    """"His face is bleeding": a part of the turn says the bleeding and the head, face or eye, and nothing else."""
    return any((HEAD.search(p) or EYE.search(p)) and re.search(r"\bbleed", p, re.I) and place_only(p, any_place) for p in _CLAUSE.split((text or "").replace("\u2019", "'")))


def says_wound(text: str) -> bool:
    return bool(_WOUND.search(text or "") or _BLEEDS.search(asserted(text)))


# ── "he's bleeding": bleeding now, and nothing said of how much or where (owner, 2026-12-26) ──
_WHO = (r"(?:he|she|they|it|the|my|our|this|that|a|an|patient|pt|casualty|guy|man|woman|marine|soldier|kid|child|boy|girl|one|is|are|has|got|have|we|i|there|some|now|still|just|started|starting|start|to|actively|currently"
        r"|again|also|so|ok|okay|hey|um+|uh+|here|yes|wound|his|her|adult|male|female|'s|'re|'ve)")
_ALONE = _rx(rf"^\s*(?:{_WHO}\s+)*(?:bleed|bleeds|bleeding|bleeder)(?:\s+(?:now|again|here|still|somewhere|from\s+somewhere|right\s+now))*\s*$")
NEXT_WORDS = _rx(r"\b(?:now\s+)?what(?:'?s|\s+is)?\s+(?:next|now|else)\b|\bwhat\s+(?:do|should|can)\s+(?:i|we)\s+do(?:\s+(?:next|now))?\b\s*\??")
_OTHER_SAID = _rx(r"\b(?:internal\w*|a\s+little|a\s+bit|minor|slight\w*|small|ooz\w*|slow\w*|light\w*)\b")


def alone(text: str) -> bool:
    t = " ".join(NEXT_WORDS.sub(" , ", asserted(text)).split())
    if "?" in t or re.match(r"\W*(?:is|are|was|does|if|how|why|when|can|should)\b", t, re.I) or heavy(t) or not_a_wound(t) or _OTHER_SAID.search(t) or _STOPPED.search(t):
        return False
    return any(_ALONE.match(re.sub(r"('s|'re|'ve)\b", r" \1", p)) for p in _CLAUSE.split(t))


def place_only(text: str, place: re.Pattern) -> bool:
    """The turn names a place on the body and says nothing else."""
    t = " ".join((text or "").replace("\u2019", "'").split())
    if "?" in t or not (place.search(t) or _ELSE_ON_HIM.search(t)):
        return False
    rest = _PLACE_WORDS.sub(" ", _ELSE_ON_HIM.sub(" ", place.sub(" ", t)))
    return not re.search(r"\w", rest)

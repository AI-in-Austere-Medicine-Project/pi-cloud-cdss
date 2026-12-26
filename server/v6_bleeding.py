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
_END = r"(?=\s*(?:$|[,.;:!?]|(?:and|but|from|in|on|at|now|he|she|it|we|i|out|again|what|right|here|there|with|since)\b))"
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
    rf"|\bblood\s+{_NO_STOP}\b|\bblood\s+(?:just\s+)?keeps\s+(?:on\s+)?(?:coming|pouring|flowing)\b|\bblood(?:'s)?\s+(?:(?:is|was|just|coming|going|that's|it's)\s+)*(?:everywhere|all\s+over|{_FLOWS}\b)|\b{_FLOWS}\s+(?:[\w']+\s+)?{_BLOOD}"
    rf"|\b(?:covered|soaked|drenched)\s+(?:in|with)\s+(?:\w+\s+)?{_BLOOD}|\blosing\s+(?:(?:his|her|their)\s+)?blood\s+{_VERY}(?:fast|quick\w*|rapidly)\b"
    rf"|\b{_BAD}\s+blood\s+loss\b|\bblood\s+loss\s+(?:is\s+)?{_VERY}{_BAD}{_END}")

# Before it, in the same clause: denied, past or feared
_NOT = _rx(r"(?:\b(?:no|not|without|denies|denied|never)|\b(?:is|are|was|were|does|do|did|has|have)n'?t)\s+(?:(?:a|an|any|really|actually|actively|currently|there|that|very|lose|losing|lost|see|seeing|have|having|had|been|real)\s+)*$"
           r"|\b(?:history\s+of|hx\s+of|h/o|risk\s+(?:of|for)|prevent\w*|avoid\w*|caus\w+|worried\s+about|watch\w*\s+for|in\s+case\s+of|no\s+longer|if\s+(?:there's|there\s+is|the|he\s+has|it's))\s+(?:(?:a|an|any|the)\s+)*$")
_HAD_STOP = _rx(r"\b(?:not|n't|won't|never|hasn't|can't|cannot|couldn't)\s+(?:\w+\s+){0,4}$")
_STOPPED = _rx(rf"(?:[,.;]\s*|\b(?:{_BLEED}|it|it's|that|now|but|finally)\s+)(?:(?:has|have|is|was|'s|now|it's|finally|all|mostly)\s+)*(?:stopped|controlled|under\s+control|resolved)(?=\s*(?:$|[,.;!]|(?:now|and|what|with|after)\b))")
_WONT = _rx(rf"\b{_NO_STOP}\b|\b{_CANT}(?:stop|control|slow|contain|get)?\b")
_ASKS_IF = _rx(r"^\W*(?:is|was|are)\s+(?:the|his|her|it|he|she)\b")
_LONG_AGO = _rx(r"^[^,.;!?]*\b(?:yesterday|last\s+(?:night|week|month|year))\b")
_BLOOD_GIVEN = _rx(r"\b(?:give|gave|giving|given|needs?|needed|transfus\w*|receiv\w*|order\w*|request\w*|carry|hang|hung)\s+(?:(?:him|her|them|the\s+patient|to|some|have)\s+)*$")
# Not from a wound: beside the words rule 0 leaves out already
_ELSEWHERE = _rx(r"\bgums?\b|\bdental\b|\btooth\b|\bteeth\b|\bnose\b|\bnasal\b|\bbrain\b|\bcerebral\b|\bhead\s+bleed|\bmenstrua\w*|\bperiods?\b|\burin\w*|\bpee\w*|\bstools?\b|\bpoop\w*|\bbowel\b|\bhematuria\b"
                 r"|\b(?:cough|vomit|puk|throw|spit)\w*\b[^,.;!?]*\bblood\b|\bblood\s+in\s+(?:his|her|the|their)?\s*(?:mouth|airway|throat|lungs?|sputum|vomit|eyes?|catheter|foley)\b")


def heavy(text: str) -> bool:
    """The turn says there is heavy bleeding now."""
    t = " ".join((text or "").replace("\u2019", "'").split())
    said = [m for m in _HEAVY.finditer(t) if not _NOT.search(t[:m.start()]) and not (re.search(r"\bblood\b", m.group(0), re.I) and _BLOOD_GIVEN.search(t[:m.start()]))]
    if not said or _ASKS_IF.search(t) or _LONG_AGO.search(t[said[-1].end():]):
        return False
    # "bleeding bad but it's stopped"; not "can't get it stopped"
    return not any(m.start() >= said[-1].start() and not _HAD_STOP.search(t[:m.end()].rsplit(" ", 1)[0] + " ") for m in _STOPPED.finditer(t)) or bool(_WONT.search(t))


def not_a_wound(text: str) -> bool:
    return bool(_ELSEWHERE.search(text or ""))


# ── the place, said after it: "his leg", "left arm", "the groin" ──
_PLACE_WORDS = _rx(r"\b(?:it'?s|its|it|is|that'?s|on|in|from|at|to|of|the|his|her|their|my|a|an|left|right|both|upper|lower|inner|outer|near|around|high|up|down|and|or|just|mostly|mainly|um+|uh+|he'?s|she'?s|coming|out|bleeding|bleed|blood"
                   r"|wound|cut|laceration|gash|gsw|gunshot|shot|stab(?:bed)?|side|area|part|one|back\s+of|front\s+of|yes|yeah)\b")
_ELSE_ON_HIM = _rx(r"\b(?:head|scalp|face|cheek|back|shoulders?|hips?|buttocks?|butt|ass)\b")


def place_only(text: str, place: re.Pattern) -> bool:
    """The turn names a place on the body and says nothing else."""
    t = " ".join((text or "").replace("\u2019", "'").split())
    if "?" in t or not (place.search(t) or _ELSE_ON_HIM.search(t)):
        return False
    rest = _PLACE_WORDS.sub(" ", _ELSE_ON_HIM.sub(" ", place.sub(" ", t)))
    return not re.search(r"\w", rest)

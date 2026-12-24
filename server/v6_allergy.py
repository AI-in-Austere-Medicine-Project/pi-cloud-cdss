"""Anaphylaxis without the word (owner, 2026-12-23): an allergic reaction, hives, an insect sting, or a reaction to food or
medicine, WITH throat or tongue swelling, trouble breathing, wheezing, low blood pressure or shock, is the anaphylaxis card at
once. An allergic reaction or hives alone is asked about. Asthma alone, a past allergy, snake and animal bites, smoke and burns
are not. Words only: no model, no drug, no dose."""
from __future__ import annotations

import re

ASK = "Trouble breathing, throat or tongue swelling, or low blood pressure? Say yes or no."


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_FOOD = (r"(?:(?:pea|tree\s+|wal|chest|hazel)?nuts?|cashews?|almonds?|pecans?|pistachios?|shellfish|shrimps?|prawns?|crabs?|lobsters?"
         r"|crawfish|oysters?|clams?|mussels?|scallops?|seafood|fish|eggs?|milk|dairy|soy|wheat|sesame|strawberr(?:y|ies)|foods?)")
_MED = (r"(?:medicines?|medications?|meds|drugs?|pills?|antibiotics?|[a-z]+cillin|cef\w+|ceph\w+|ancef|rocephin|keflex|sulfa|bactrim"
        r"|vanco\w*|levaquin|cipro\w*|clindamycin|ibuprofen|motrin|advil|aspirin|naproxen|aleve|nsaids?|toradol|ketorolac|contrast"
        r"|vaccines?|antivenom)")
_OF_HIS = r"(?:(?:the|his|her|their|a|an|some|that|this)\s+)?"

# Said as an allergic reaction now
_REACTION = _rx(rf"\ballerg(?:ic|y)\s+reactions?\b|\bhives\b|\burticaria\w*|\banaphyla\w*|\b(?:food|drug|medication|medicine|antibiotic)\s+reaction\b"
                rf"|\breact(?:ion|ing|ed|s)\s+to\s+{_OF_HIS}(?:\w+\s+)?(?:{_FOOD}|{_MED}|stings?|bees?|wasps?)\b")
_WORD = _rx(r"\banaphyla\w*")
# "Reaction to" anything else: only with a sign
_REACTS = _rx(r"\breact(?:ion|ing|ed|s)\s+to\s+(?!(?:light|pain|voice|touch|stimul\w*|treatment|commands?|the\s+(?:light|pain)|a\s+(?:transfusion|call))\b)\w+")
_INSECT = r"(?:bee|wasp|hornet|yellow\s*jacket|fire\s*ant|ant|insect|bug)"
_STUNG = _rx(rf"\b{_INSECT}s?\s+(?:\w+\s+)?(?:stings?|stung|bites?|bit)\b|(?<!jellyfish )(?<!scorpion )\bstung\b(?!\s+by\s+(?:an?\s+|the\s+)?(?:\w+\s+)?(?:scorpion|jellyfish|(?:sting)?ray)\b)"
             rf"|\b(?:stings?|bites?|bitten)\s+(?:from|by|of)\s+(?:an?\s+|the\s+|some\s+)?{_INSECT}s?\b")
_ATE = _rx(rf"\b(?:ate|eaten|eating|after\s+(?:eating\s+)?)\s*(?:\w+\s+){{0,3}}?{_FOOD}\b")
_ATE_ANY = _rx(r"\b(?:ate|eaten|eating)\b")
_TOOK = _rx(rf"\b(?:gave|given|took|taken|taking|got|started|after|received|pushed|had|on)\s+(?:\w+\s+){{0,3}}?{_MED}\b")
_CHOKES = _rx(r"\bchok\w*|\bstuck\b|\blodged\b|\bswallowed\b")

# Not now, or not him: taken out before the turn is read
_PAST = _rx(r"\b(?:history\s+of|hx\s+of|h/o|prior|previous|past|used\s+to\s+(?:get|have))\b[^,.;!?]*"
            r"|\bhad\b[^,.;!?]*\b(?:last\s+(?:year|month|week)|years?\s+ago|months?\s+ago|weeks?\s+ago|as\s+a\s+(?:kid|child|baby)|once|before)\b"
            r"|(?:^|(?<=[,.;!?]))(?![^,.;!?]*\breaction)[^,.;!?]*\ballerg(?:y|ies)\b[^,.;!?]*")
_NO = r"\b(?:no|not|denies|without|never|isn'?t|aren'?t|doesn'?t|no\s+longer|zero)\s+(?:(?!(?:and|but|now)\b)[\w']+\s+){0,3}$"
_NEG = _rx(_NO)

_PART = r"(?:throat|tongue|airway|uvula)"
_SWELLS = r"(?:swell\w*|swollen|clos(?:ing|ed)|tight\w*|puff\w*|thick)"
_BE = r"(?:is|are|feels?|looks?|getting|gets|now|starting|started|to|really|very|so|all|a|bit|little|'s|and|lips?|face)"
SIGNS = {
    "swelling": _rx(rf"\b{_PART}(?:'s)?\s+(?:{_BE}\s+){{0,4}}{_SWELLS}\b|\b(?:swell\w*|swollen|tight(?:ness)?)\s+(?:(?:of|in|to|around|the|his|her|their|a|and|lips?|face)\s+){{0,4}}{_PART}\b"),
    "breathing": _rx(r"\b(?:trouble|difficulty|difficult|hard|hard\s+time|problems?|struggl\w+|labou?red|fighting|unable|can'?t|cannot|can\s+not|couldn'?t)\s+(?:(?:with|to|in|even|his|her|really|time)\s+)*(?:breath\w*|catch\s+(?:his|her|their)\s+breath)\b"
                     r"|\b(?:short(?:ness)?)\s+of\s+breath\b|\bbreathing\s+(?:is\s+)?(?:hard|difficult\w*|labou?red|bad(?:ly)?|trouble|problems?)\b|\bnot\s+breathing\s+(?:well|right|good|normal\w*)\b"
                     r"|\bsob\b|\bdyspn\w*|\bstridor\w*|\brespiratory\s+distress\b|\bgasping\b"),
    "wheezing": _rx(r"\bwheez\w*"),
    "pressure": _rx(r"\bhypotensi\w*|\b(?:bp|blood\s+pressure|pressure)\s+(?:(?:is|was|now|very|really|getting)\s+)*(?:low|dropping|falling|dropped|tanking|crashing|in\s+the\s+(?:toilet|tank))\b|\blow\s+(?:bp|blood\s+pressure|pressure)\b"
                    r"|(?<!electric )(?<!electrical )(?<!delivered a )(?<!gave a )\bshock\b(?!\s+(?:delivered|given|advised|him|her|at))|\bshocky\b"),
}
ALL = frozenset(SIGNS)
# Lip or face swelling is not a sign: after food, medicine or a sting it is asked about (owner, 2026-12-24)
_LIP = r"(?:lips?|face|facial)"
_LIP_SWELLS = _rx(rf"\b{_LIP}(?:'s)?\s+(?:(?:{_BE}|blue|red|itchy|tingling)\s+){{0,4}}(?:swell\w*|swollen|puff\w*)\b|\b(?:swell\w*|swollen|puffy)\s+(?:(?:of|in|to|around|up|the|his|her|their|a|and|lips?|face)\s+){{0,4}}{_LIP}\b")
_LIP_CAUSE = _rx(r"\b(?:hit|punch\w*|kick\w*|struck|slapped|fell|fall|elbowed|headbutt\w*|burn\w*|abscess\w*|tooth|teeth|dental|cellulitis|sinus\w*|fractur\w*|bit\s+(?:his|her|their))\b")
_ALLOWED = {"reaction": ALL, "stung": ALL, "reacts": ALL, "ate": ALL - {"pressure"}, "ate any": {"swelling"}, "took": {"swelling"}}
_FINE = _rx(r"\bbreathing\s+(?:is\s+)?(?:fine|ok(?:ay)?|normal\w*|well|easy|easily|good)\b")


def _plain(text: str) -> str:
    return " ".join((text or "").replace("\u2019", "'").split())


def signs(text: str) -> tuple:
    """(the signs the turn says he has now, the signs it says he does not have)."""
    import v6_rule0
    t = _plain(text)
    has, denied = set(), set()
    for name, rx in SIGNS.items():
        for m in rx.finditer(t):
            (denied if _NEG.search(t[:m.start()]) else has).add(name)
    if v6_rule0.systolic_under_90(t):
        has.add("pressure")
    if v6_rule0.not_breathing(t):
        has.add("breathing")
    elif _FINE.search(t):
        denied.add("breathing")
    return has, denied - has


def triggers(text: str) -> set:
    """What the turn says that could be an allergic reaction now: "word", "reaction", "stung", "reacts", "ate", "ate any", "took"."""
    t = _PAST.sub(" , ", _plain(text))
    said = lambda rx: any(not _NEG.search(t[:m.start()]) for m in rx.finditer(t))
    out = {k for k, rx in (("word", _WORD), ("reaction", _REACTION), ("stung", _STUNG), ("reacts", _REACTS), ("took", _TOOK)) if said(rx)}
    if not _CHOKES.search(t) or any(not _NEG.search(t[:m.start()]) for m in SIGNS["swelling"].finditer(t)):    # choking, but swollen
        out |= {k for k, rx in (("ate", _ATE), ("ate any", _ATE_ANY)) if said(rx)}
    return out


def lips(text: str) -> bool:
    """The turn says the lips or face are swelling, with no blow, burn or infection named for it."""
    t = _plain(text)
    return not _LIP_CAUSE.search(t) and any(not _NEG.search(t[:m.start()]) for m in _LIP_SWELLS.finditer(t))


def is_anaphylaxis(kinds, has) -> bool:
    return any(set(has) & set(_ALLOWED.get(k, ())) for k in kinds)


def now(text: str) -> bool:
    """The turn itself says an allergic reaction with one of the signs."""
    return is_anaphylaxis(triggers(text), signs(text)[0])


_NO_TO_IT = _rx(r"^\s*(?:no|nope|nah|n|negative|none|nothing|neither)\b|^\s*(?:it'?s\s+)?(?:just|only)\s+(?:the\s+|some\s+)?(?:hives|rash|itch\w*)\b|^\s*not\s+(?:that|really|yet|at\s+all)\b")
_YES_TO_IT = _rx(r"^\s*(?:yes|yeah|yep|yup|y|correct|affirmative)\b")


def reply(text: str):
    """The answer to ASK: "yes", "no", or None when it is not one."""
    has, denied = signs(text)
    if has:
        return "yes"
    if _YES_TO_IT.search(_plain(text)):
        return "yes"
    if _NO_TO_IT.search(_plain(text)) or (denied and len(_plain(text).split()) <= 8):
        return "no"
    return None

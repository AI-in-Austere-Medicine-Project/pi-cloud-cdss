"""Choking, as the medic says it (owner, 2026-12-23 and 2026-12-24). Kept off the card: a choking agent, smoke, strangling, choking on
blood, vomit or water, drowning, and choking that is over. Words only: no model, no dose."""
from __future__ import annotations

import re

import v6_ages


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_CHOKE = _rx(r"\bchok(?:ing|ed|es)\b|\b(?:fbao|foreign\s+body\s+(?:airway\s+)?obstruction)\b|\bheimlich\b(?!\s+(?:valve|chest|flutter|drain))"
             r"|\b(?:stuck|lodged|caught)\s+in\s+(?:his|her|their|the|my)\s+(?:airway|windpipe|trachea)\b")
_THROAT = _rx(r"\b(?:stuck|lodged|caught)\s+in\s+(?:his|her|their|the|my)\s+throat\b"
              # an object, not a poison: "swallowed a coin, can't breathe" (owner, 2026-12-24)
              r"|\bswallow(?:ed|ing)\s+(?:an?|the|his|her|their|some|one|two)\s+(?!(?:\w+\s+)?(?:pills|bottle|bunch|handful|lot|cup|glass|gulp|mouthful|bleach|acid|lye|poison\w*|gas\w*|fuel|diesel"
              r"|water|chemicals?|detergent|medications?|medicines?|meds|drugs?|tongue|blood|smoke|cleaner|antifreeze|alcohol|pesticides?|liquid|fluid|wasp|bee)\b)\w+")
_BAD_AIR = _rx(r"\b(?:can'?t|cannot|can\s+not|unable\s+to|not|couldn'?t|trouble|hard\s+time)\s+(?:breath\w*|speak|talk|cough|cry)\b|\bblue\b|\bcyano\w*|\bunresponsive\b|\bunconscious\b")
_FLUID = r"(?:blood|vomit\w*|emesis|puke|secretions?|saliva|spit|mucus|phlegm|sputum|water|fluids?|smoke|fumes?|gas(?:es)?|dust|tongue|teeth|tooth)"
_NOT = _rx(r"\bchoking[\s-]+(?:agents?|gas\w*|hazards?|games?|sensation)\b|\bphosgene\b|\bchlorine\b|\bstrang\w*|\bchoke[\s-]?hold\b|\bchoked\s+(?:out|up|by|with)\b|\bchok(?:ing|es)\s+up\b"
           rf"|\bchok(?:ing|ed|es)\s+(?:on|from)\s+(?:(?:his|her|their|the|own|a|some|lots?\s+of|all\s+that)\s+)*{_FLUID}\b|\b{_FLUID}\b[^,.;]*\bchok(?:ing|ed)\b"
           r"|\bdrown\w*|\bsubmer\w+|\b(?:from|of|in)\s+the\s+(?:water|pool|lake|river|sea|ocean|pond|surf)\b|\bhang(?:ed|ing)\b"
           r"|\bfeels?\s+like\s+(?:(?:he|she|they|i)(?:'?s|'?m|\s+is|\s+are)?\s+)?chok")
_BEFORE = _rx(r"\b(?:not|never|no|no\s+longer|denies|without|if|history\s+of|hx\s+of|isn'?t|wasn'?t|stopped|risk\s+of|prevent\w*|avoid\w*)\s+(?:actually\s+|really\s+)?$")
_PAST = _rx(r"\b(?:yesterday|earlier|ago|last\s+(?:night|week|month|year)|previously)\b")
_OUT = _rx(r"\bcoughed\s+(?:it|\w+(?:\s+\w+)?)\s+(?:up|out)\b|\b(?:it|food|object|\w+)\s+(?:came|popped|is|flew)\s+(?:back\s+)?(?:out|up)\b|\b(?:got|pulled|took|fished|suctioned)\s+(?:it|the\s+\w+)\s+(?:out|up)\b"
           r"|\b(?:cleared|removed|dislodged)\b|\b(?:airway\s+is|he'?s|she'?s)\s+clear\b|\bno\s+longer\s+choking\b|\bstopped\s+choking\b")
_OUT_NOT = _rx(r"\b(?:not|hasn'?t|haven'?t|didn'?t|won'?t|can'?t|cannot|until|if)\b[^,.;]*$")
_INFANT = _rx(r"\b(?:infants?|bab(?:y|ies)|new[\s-]?borns?|neonat\w*|pre-?emies?)\b")
_GROWN = _rx(r"\b(?:adults?|m[ae]n|wom[ae]n|males?|females?|mother|mom|mum|father|dad|husband|wife|grand\w+|soldiers?|marines?|sailor|airman|guy|toddler|teen\w*|elderly|pregnan\w*|prego)\b")


def _plain(text: str) -> str:
    return " ".join((text or "").replace("\u2019", "'").split())


def over(text: str) -> bool:
    """The object is said to be out, or he is said not to be choking any more."""
    t = _plain(text)
    return any(not _OUT_NOT.search(t[:m.start()]) for m in _OUT.finditer(t))


def now(text: str) -> bool:
    import v6_rule0
    t = _plain(text)
    hits = [m for m in _CHOKE.finditer(t) if not _BEFORE.search(t[:m.start()])]
    if not hits and _THROAT.search(t) and _BAD_AIR.search(t):
        hits = [True]
    return bool(hits) and not (_NOT.search(t) or _PAST.search(t) or over(t) or v6_rule0.trauma_only(t))


def words_age(text: str):
    """"infant", "over 1 year", or None when the words say neither, or both."""
    t = _plain(text)
    infant, grown = bool(_INFANT.search(t)), bool(_GROWN.search(t) or v6_ages.SCHOOL.search(t))
    return None if infant == grown else "infant" if infant else "over 1 year"

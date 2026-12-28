"""The signed list of clarifying questions (owner, 2026-12-26; v6_questions.json). The file says when each is asked, its words, its buttons and
what each answer opens. This reads the file, and has the two things a file cannot hold: whether a question is due (WHEN) and which answer a
reply is (READ). v6_router.Conversation asks them, all by the same code. Words only: no model, no dose. An unsigned list asks nothing."""
from __future__ import annotations

import json
import pathlib
import re
from typing import Optional

import v6_bleeding
import v6_reply

LIST = json.loads(pathlib.Path(__file__).with_name("v6_questions.json").read_text(encoding="utf-8"))
ELSEWHERE = "elsewhere"                         # the bleeding is not from a wound: the search, as before


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


def signed() -> bool:
    return LIST.get("signoff") is True


def get(qid: str) -> dict:
    return next(q for q in LIST["questions"] if q["id"] == qid)


def answer(qid: str, aid: str) -> dict:
    """A button's answer, or a place the list has words for and no button (an eye)."""
    return next(a for a in (*get(qid)["answers"], *get(qid).get("said_only", ())) if a["id"] == aid)


def ask(qid: str) -> dict:
    """The question for the page: its words are in the answer, its buttons here. A button says its own words."""
    return {"id": qid, "buttons": [{"label": a["button"], "say": a["button"]} for a in get(qid)["answers"]]}


# ── when a question is due ──

def _heavy_due(conv, text: str, decision) -> bool:
    return decision is None and not conv.pocket_open and not conv.places and not conv.bleeding_card_open() and v6_bleeding.alone(text)


def _place_due(conv, text: str, decision) -> bool:
    import v6_rule0
    return decision is not None and set(decision.threats) == {"limb_bleeding", "junctional_hemorrhage"} and not conv.places \
        and not v6_rule0.PLACE.search(text) and not v6_rule0.bleeding_places(text) and not conv._drug_asked(text)


WHEN = {"bleeding_heavy": _heavy_due, "bleeding_place": _place_due}


def due(conv, text: str, decision) -> Optional[str]:
    """The first question on the list that this turn needs, or None."""
    if not signed():
        return None
    return next((q["id"] for q in LIST["questions"] if q["id"] not in conv.settled and not (conv.pregnant and q["id"] == "bleeding_heavy")
                 and WHEN[q["id"]](conv, text, decision)), None)     # pregnant and only "bleeding": as before


# ── which answer a reply is ──
_NOT_SURE = _rx(r"^\W*(?:(?:i'?m|i\s+am|we'?re)\s+)?(?:not\s+(?:really\s+)?(?:sure|certain)|unsure|uncertain|no\s+(?:idea|clue)|idk|maybe|unknown|(?:(?:i|we)\s+)?(?:do\s?n'?t|do\s+not)\s+know"
                r"|(?:(?:i|we)\s+)?(?:can'?t|cannot|can\s+not)\s+(?:tell|see|find)|hard\s+to\s+(?:tell|see|say)|everywhere|all\s+over|(?:multiple|several|many|lots\s+of)\s+(?:places|spots|wounds))\b")
_YES = _rx(r"^\W*(?:yes|yeah|yep|yup|y|correct|affirmative|both)\b")
_NO = _rx(r"^\W*(?:no|nope|nah|n|negative|not\s+(?:really|heavy|bad|much|that\s+(?:bad|much|heavy)))\b"
          r"|\b(?:a\s+little|a\s+bit|slow\w*|ooz\w+|minor|small|trickl\w*|light|stopped|controlled|under\s+control|not\s+(?:heavy|bad|much))\b")


_DARK = _rx(r"\b(?:too|so|pretty|really)\s+dark\b|\bdark\s+(?:out|in)\s+here\b|\bcan(?:'?t|not)\s+see\s+(?:it|anything|a\s+thing|where)\b"
            r"|\b(?:it'?s|it\s+is)\s+(?:all\s+|just\s+)?dark(?=\s*(?:$|[,.;!]|(?:out|in\s+here|here|and|so|i|we|can'?t)\b))|(?<!he )(?<!she )(?<!they )\bcan(?:'?t|not)\s+see(?=\W*$|\s*[,.;!])")
_KEEPS_ON = _rx(r"\b(?:won'?t|wont|can'?t|cannot|can\s+not|couldn'?t|not|isn'?t|doesn'?t|hasn'?t|never|unable)\b[^,.;!?]*\bstop\w*|\b(?:spurt|squirt|pump|pour|gush|spray)\w*")
_NO_FIRST = _rx(r"^\W*(?:no|nope|nah)\b\W*")


def _elsewhere(text: str, places: set) -> bool:
    import v6_rule0
    return not places and (v6_bleeding.not_a_wound(text) or v6_rule0.bleeds_elsewhere(f"bleeding {text}")
                           or bool(re.search(r"\bears?\b(?!\s*lobe)", text, re.I)))


def _heavy_reply(text: str, places: set) -> Optional[tuple]:
    if _elsewhere(text, places):
        return (ELSEWHERE,)
    if places:
        return ("yes",)                         # the place was said: it is not asked for
    got = how_heavy(text)
    return None if got is None else (got,)


_HEAVY_WORDS = (r"\b(?:heavy|heavily|bad|badly|a\s+lot|lots|pouring|gushing|spurting|squirting|pumping|spraying|soaked|everywhere|worse|serious|massive"
                r"|profuse\w*|soak\w*|pool(?:s|ing|ed)|puls(?:es|ing|ating)|tons|loads|a\s+ton|won'?t\s+stop|not\s+stopping|keeps?\s+(?:on\s+)?(?:coming|bleeding|going))\b")
_LIGHT_WORDS = r"\b(?:a\s+little|a\s+bit|slow\w*|ooz\w+|minor|small|trickl\w*|light|stopped|controlled|under\s+control)\b"


def how_heavy(text: str) -> Optional[str]:
    """The reply to "Is it heavy, or won't it stop?": "yes", "no", "not_sure" or None, found anywhere in the reply."""
    if v6_bleeding.denied(text):
        return "no"
    if _NOT_SURE.search(text) or _DARK.search(text):
        return "not_sure"
    said = _NO_FIRST.sub("", text)              # "no, it won't stop"
    if _KEEPS_ON.search(said):
        return "yes"
    got = v6_reply.yes_no(text, _HEAVY_WORDS, _LIGHT_WORDS)
    if got == v6_reply.UNSURE:
        return "not_sure"
    if got in ("yes", "no"):
        return got
    if v6_bleeding.heavy(said) or v6_bleeding.heavy(f"bleeding {said}"):
        return "yes"
    return None


def _place_reply(text: str, places: set) -> Optional[tuple]:
    if _elsewhere(text, places):
        return (ELSEWHERE,)
    if places:
        return tuple(sorted(places - {"other"})) or ("not_sure",)       # a shoulder or a hip is on no button: both cards, as before
    return ("not_sure",) if _NOT_SURE.search(text) or _DARK.search(text) else None


READ = {"bleeding_heavy": _heavy_reply, "bleeding_place": _place_reply}


_SAY_AGAIN = _rx(r"^\W*(?:what|huh|pardon|sorry|excuse\s+me)\W*$")


def not_heard(qid: str, text: str) -> bool:
    """"What?": the question is said again. So is "what next" when no card is on the screen under it."""
    return bool(_SAY_AGAIN.match(text)) or not get(qid)["shows"] and not re.search(r"\w", v6_bleeding.NEXT_WORDS.sub(" ", text))


def read(qid: str, text: str, places: set) -> Optional[tuple]:
    """The answers a reply gives (two places are two), or None when it is not understood."""
    return READ[qid](" ".join((text or "").replace("\u2019", "'").split()), places)

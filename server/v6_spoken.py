"""The spoken form of a signed line (owner, 2026-12-13): by the same rules Pocket uses.

"Spoken form of a signed card: the signed text is unchanged on screen. The voice pauses at each line
break and says units as words, by the same rules Pocket uses. No punctuation is added to the signed
text." (V6_CHECK_RULES.md 6a.3.)

These are Pocket's rules for a signed procedure step, as the pinned Pocket says one: its
engine/words.py say_step (symbols, units and numbers in words, in that order, and a full stop at the
end of a line that has none: the pause) and then say_routes (route letters as they sound). They are
copied here, not imported, so a card can be said when Pocket is not installed;
tests/test_v6_rulings_1213.py checks every signed line against the pinned Pocket's own functions.
The signed text itself, on the screen and in the answer's lines, is never changed.
"""
from __future__ import annotations

import re

from spoken import number_words      # the same function Pocket's words.number_words copies

# Pocket engine/words.py: a signed procedure step said aloud (owner, 2026-11-20).
_STEP_SAY = [
    (r"≈\s*", "about "), (r"\s*→\s*", ", then "), (r"\bw/\s", "with "), (r"\s*&\s*", " and "),
    (r"<\s*", "under "), (r"(\d)\s*-\s*(\d)", r"\1 to \2"), (r"\b2nd\b", "second"),
    (r"(\d)\s*L/min\b", r"\1 litres per minute"), (r"(\d)\s*mg/kg\b", r"\1 milligrams per kilogram"),
    (r"(\d)\s*mg\b", r"\1 milligrams"), (r"(\d)\s*%", r"\1 percent"),
    (r"\bIAW\b", "in accordance with"),
]

# Pocket engine/words.py: routes as they sound (owner's choices by ear, 2026-11-19).
ROUTE_WORDS = {"IV": "eye vee", "IM": "eye em", "IO": "eye oh", "IN": "intranasal",
               "PO": "pee oh", "NEB": "nebuliser"}
_ROUTE = "|".join(ROUTE_WORDS)
_ROUTE_CHAIN = re.compile(r"(?<![A-Za-z/])[A-Z]{2,3}(?:/[A-Z]{2,3})+(?![A-Za-z/])")
_ROUTE_ONE = re.compile(rf"(?<![A-Za-z])({_ROUTE})(?![A-Za-z])")


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def say_step(text: str) -> str:
    for pattern, repl in _STEP_SAY:
        text = re.sub(pattern, repl, text)
    text = re.sub(r"(?<![A-Za-z\d.])\d+(?:\.\d+)?(?![A-Za-z\d])", lambda m: number_words(m.group(0)), text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if text[-1:] in ".?!\"" else text + "."    # a pause before what follows


def say_routes(text: str) -> str:
    def chain(m):
        parts = m.group(0).split("/")
        if not any(p in ROUTE_WORDS for p in parts):
            return m.group(0)
        return " or ".join(ROUTE_WORDS.get(p, p) for p in parts)
    starts = bool(text[:1].isupper())
    text = _ROUTE_CHAIN.sub(chain, text)
    text = _ROUTE_ONE.sub(lambda m: ROUTE_WORDS[m.group(1)], text)
    return _sentence(text) if starts else text


def say_line(text: str) -> str:
    """One signed line as it is said: Pocket's step rules, then its route words."""
    return say_routes(say_step(text))


def say_lines(lines: list) -> str:
    """A signed card as it is said: each line in turn, a pause at each line break."""
    return " ".join(say_line(ln["text"]) for ln in lines)

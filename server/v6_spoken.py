"""The spoken form of a signed line (owner, 2026-12-13): by the same rules Pocket uses.

"Spoken form of a signed card: the signed text is unchanged on screen. The voice pauses at each line
break and says units as words, by the same rules Pocket uses. No punctuation is added to the signed
text." (V6_CHECK_RULES.md 6a.3.)

Any signed line whose number or unit these rules cannot say cleanly fails its test, not read as written
(owner, 2026-12-13); unsaid() lists what is left.

These are Pocket's rules for a signed procedure step, as the pinned Pocket says one: its
engine/words.py say_step (symbols, units and numbers in words, in that order, and a full stop at the
end of a line that has none: the pause) and then say_routes (route letters as they sound). They are
copied here, not imported, so a card can be said when Pocket is not installed;
tests/test_v6_rulings_1213.py checks every signed line against the pinned Pocket's own functions.
The signed text itself, on the screen and in the answer's lines, is never changed.
"""
from __future__ import annotations

import json
import pathlib
import re

from spoken import number_words      # the same function Pocket's words.number_words copies

# Pocket engine/words.py (Pocket #90): a signed procedure step said aloud (owner, 2026-11-20), with the
# spoken numbers of 2026-12-13: ordinals, >= and <=, a measure in two units ("3.25in/8cm"), mL/kg, mmHg,
# cm H2O, hours ("24-48h"), inches, centimetres, millimetres, "> 30" and a ratio ("1:4").
_N = r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)"
_ORDINALS = ("zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
             "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
_STEP_SAY = [
    (r"(?<![A-Za-z\d.])(\d{1,2})(?:st|nd|rd|th)\b", lambda m: _ORDINALS[int(m.group(1))]),
    (r"\s*(?:>=|≥)\s*", " at least "), (r"\s*(?:<=|≤)\s*", " at most "),
    (_N + r"\s*(in|cm|mm)\s*/\s*(\d+(?:\.\d+)?)\s*(in|cm|mm)\b", r"\1 \2 or \3 \4"),
    (r"\bmL/kg\b", "millilitres per kilogram"), (r"\bmmHg\b", "millimetres of mercury"),
    (r"\bcm ?H2O\b", "centimetres of water"),
    (r"≈\s*", "about "), (r"\s*→\s*", ", then "), (r"\bw/\s", "with "), (r"\s*&\s*", " and "),
    (r"<\s*", "under "), (r"\s*>\s*(?=\d)", " over "), (r"(\d)\s*-\s*(\d)", r"\1 to \2"),
    (_N + r"\s*:\s*(\d+)(?!\d)", r"\1 to \2"),
    (_N + r"\s*(?:h|hr|hrs)\b", r"\1 hours"), (_N + r"\s*in\b(?!\s+\d)", r"\1 inches"),
    (_N + r"\s*cm\b", r"\1 centimetres"), (_N + r"\s*mm\b", r"\1 millimetres"),
    (r"(\d)\s*L/min\b", r"\1 litres per minute"), (r"(\d)\s*mg/kg\b", r"\1 milligrams per kilogram"),
    (r"(\d)\s*mg\b", r"\1 milligrams"), (r"(\d)\s*%", r"\1 percent"),
    (r"\bIAW\b", "in accordance with"),
]

_NUMBER_WORD = (r"(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen"
                r"|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy"
                r"|eighty|ninety|hundred)")
_UNSAID = re.compile(r"(?<![A-Za-z])\d+|[/+=<>≥≤%]|\w:\w*\d"
                     rf"|\b{_NUMBER_WORD}(?:-\w+)?\s+(?:mL|ml|kg|cm|mm|mcg|mg|h|hr|hrs|in|L)\b")


def unsaid(spoken: str) -> list:
    """Pocket #90's words.unsaid: what the voice could not say, in order. [] when clean."""
    return [m.group(0) for m in _UNSAID.finditer(spoken)]


# A signed line with "/", "+" or "=" between words is said by its own wording, once the owner signs it
# (owner, 2026-12-13): server/v6_spoken_lines.json, as Pocket's voice/spoken_lines.json.
SPOKEN_LINES = json.loads((pathlib.Path(__file__).resolve().parent / "v6_spoken_lines.json")
                          .read_text(encoding="utf-8"))["lines"]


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


def say_line_by_rules(text: str) -> str:
    """One signed line by Pocket's rules alone: its step rules, then its route words."""
    return say_routes(say_step(text))


def say_line(text: str) -> str:
    """One signed line as it is said: its signed wording if the owner has signed one, else the rules.
    A line the rules cannot say cleanly (unsaid) fails its test until its wording is signed."""
    entry = SPOKEN_LINES.get(text)
    if entry is not None and entry.get("signed") is True:
        return entry["spoken"]
    return say_line_by_rules(text)


def say_lines(lines: list) -> str:
    """A signed card as it is said: each line in turn, a pause at each line break."""
    return " ".join(say_line(ln["text"]) for ln in lines)

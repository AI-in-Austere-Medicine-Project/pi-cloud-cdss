"""V6_CHECK_RULES.md 5.11: a model sentence that states a ventilator setting is removed (owner, 2026-12-13).

"Test 46 and ventilator problems with no signed card: send them to the model lane, source shown, no
setting ever given." The model never states a ventilator setting (C5): only a signed vent card does.
A sentence states one when it names a ventilator setting and gives it a value: a number, in digits or
in words, in the same sentence, before or after the name ("Put him on 100% FiO2."). The rate counts only when the sentence is
about the ventilator, so "his respiratory rate is 28" stays. A sentence that names a setting with no
value ("check the PEEP valve") stays. A mode named with a verb that sets it is a setting with no
number ("switch the vent to pressure control"). Pure. Pinned by tests/test_v6_rulings_1213.py.
"""
from __future__ import annotations

import re

_SETTING = re.compile(r"\bpeep\b|\bfio2\b|tidal volume|\bvt\b|\bplateau\b|\bpplat\b|peak (?:airway )?pressure"
                      r"|\bi:e\b|inspiratory (?:time|pressure|flow)|pressure support|driving pressure"
                      r"|minute ventilation|\bmode\b", re.I)
_RATE = re.compile(r"\b(?:respiratory |breath(?:ing)? |vent(?:ilator)? )?rate\b|\brr\b", re.I)
_VENT = re.compile(r"\bvent\b|\bventilator\b|\bventilated\b|\bon the vent\b", re.I)
_NUMBER_WORDS = ("zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen"
                 "|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy"
                 "|eighty|ninety|hundred")
_VALUE = re.compile(rf"\d|\b(?:{_NUMBER_WORDS})\b", re.I)
_SETTING_WORDS = re.compile(r"\b(?:put|on|set|setting|increase|decrease|raise|lower|drop|turn|start|keep|target"
                            r"|titrate|change|adjust|up|down|to|at|of|under|below|above|over)\b", re.I)


# A mode is a setting with no number: "switch the vent to pressure control".
_MODE = re.compile(r"volume control|pressure control|pressure support|\bsimv\b|\bprvc\b|\bac/vc\b|\bcpap\b"
                   r"|\bbipap\b|\baprv\b", re.I)
_MODE_VERB = re.compile(r"\b(?:set|use|switch|change|start|put|go)\b", re.I)


def states_a_vent_setting(sentence: str) -> bool:
    s = " ".join((sentence or "").split())
    if _MODE.search(s) and _MODE_VERB.search(s):
        return True
    names = [m.end() for m in _SETTING.finditer(s)]
    if _VENT.search(s) or _SETTING.search(s):
        names += [m.end() for m in _RATE.finditer(s) if _VENT.search(s)]
    # The value may come before the setting's name ("Put him on 100% FiO2.") or after it.
    return bool(names) and bool(_VALUE.search(s)) and bool(_SETTING_WORDS.search(s))

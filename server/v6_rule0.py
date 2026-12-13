"""v6 routing rule 0: a life threat goes to signed content first (owner, 2026-12-12).

V6_PLAN.md section 2, rule 0, and section 2a. The life-threat list is here, in code: tension
pneumothorax; limb and junctional bleeding; hemorrhagic shock; failed airway; active seizure;
anaphylaxis. Each goes to its signed card, or, for a failed airway, to Pocket's signed
failed-airway steps. Rule 0 is checked before the search, before the model and before every
other routing rule, so a life threat said while Pocket has a question open still goes to its
card ("he's seizing" wins over an open "Weight?").

It reads the turn only, never earlier turns: "4yo with a seizure" said before "different patient
now ... tension pneumo" is not a seizure now.

A card is served word for word, labelled Signed, never summarised. Its drugs are taps to Pocket
("<drug> for <use>", as routing rule 2), so a card never carries a dose number. A card that is
not signed gets a fixed line naming the threat, and never the model.

Pure, apart from reading the card files: life_threats() and rule0() decide; first() serves rule 0
or hands the turn on, once, to the rest of the pipeline. Pinned by tests/test_v6_rule0.py.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib
import re
from typing import Callable, Optional

_SERVER = pathlib.Path(__file__).resolve().parent

# The list, in its serving order: massive bleeding, airway, breathing, circulation, then the rest.
THREATS = ("limb_bleeding", "junctional_hemorrhage", "failed_airway", "tension_pneumothorax",
           "hemorrhagic_shock", "anaphylaxis", "active_seizure")

CARDS = {
    "limb_bleeding": "v6_cards/limb_bleeding.json",
    "junctional_hemorrhage": "junctional_card.json",
    "tension_pneumothorax": "needle_decompression_card.json",
    "hemorrhagic_shock": "v6_cards/hemorrhagic_shock.json",
    "anaphylaxis": "v6_cards/anaphylaxis.json",
    "active_seizure": "v6_cards/active_seizure.json",
}
POCKET_STEPS = {"failed_airway": "failed airway"}      # what rule 0 says to Pocket

# A child stated in the turn is said to Pocket as one, in the words Pocket takes ("failed airway
# child 6 years"), so its child steps apply: the under-12 line for a child under 12 or of unknown
# age. An age of 18 or more is an adult. Read from this turn only, like the rest of rule 0.
_AGE = re.compile(r"\b(\d{1,2})\s*(?:-|\s)?(?:yo|y/o|y\.o\.|yrs?|years?)(?:[- ]?old)?\b", re.I)
_CHILD = re.compile(r"\b(?:child|kid|infant|baby|toddler|newborn|neonate|p(?:a)?ediatric|peds)\b", re.I)

NAMES = {"limb_bleeding": "Limb bleeding", "junctional_hemorrhage": "Junctional bleeding",
         "failed_airway": "Failed airway", "tension_pneumothorax": "Tension pneumothorax",
         "hemorrhagic_shock": "Hemorrhagic shock", "anaphylaxis": "Anaphylaxis",
         "active_seizure": "Active seizure"}

# A card's signed sections, in the order they are read. The needle card's TL;DR is a summary of
# its lines and is not read: a signed card is never summarised.
SECTIONS = ("do_this", "dont", "give", "then_with_dcr", "watch")
HEADINGS = {"do_this": "DO THIS", "dont": "DON'T", "give": "GIVE", "then_with_dcr": "THEN",
            "watch": "WATCH"}


# ── the words ───────────────────────────────────────────────────────────────

def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


# A statement about the past or a plan, not a threat now.
_NOT_NOW = r"(?:history of|hx of|h/o|prior|previous|past|known|no|not|without|anti-?)"

_TENSION_WORDS = _rx(r"\bten[st]?ion\s*(?:pneumo\w*|ptx)\b|\bneedle (?:his|her|their|the) chest\b"
                     r"|\bneedle decompress\w*")
_ABSENT_SOUNDS = _rx(r"\b(?:absent|no|decreased|diminished|reduced)\s+breath\s+sounds\b")
_TENSION_SIGN = _rx(r"\btrache\w*\s+(?:is\s+)?(?:deviat\w*|shift\w*)|\bjvd\b|distended neck veins"
                    r"|\bhypotensi\w*|\bbp\s+(?:is\s+)?(?:dropping|falling|low)\b|chest\s+(?:wound|trauma|injury)")

_AIRWAY = _rx(r"\bcric\b|cricothyro\w*|surgical airway|failed\s+(?:intubation|airway|igel|i-gel|sga|supraglottic)"
              r"|(?:can'?t|cannot|unable to)\s+(?:intubate|oxygenate|ventilate)|\bcico\b|\bcvco\b"
              r"|airway\s+(?:is\s+)?(?:complete(?:ly|d)?\s+)?(?:closed|obstructed|occluded)")

_SEIZURE = _rx(r"\b(?:seiz\w*|siez\w*|convuls\w*|fitting|status epilepticus|tonic[- ]clonic)")
_SEIZURE_NOT = _rx(rf"{_NOT_NOW}\s+(?:\w+\s+)?(?:seiz|siez|convuls)"
                   r"|(?:seiz|siez)\w*\s+(?:prophyla\w*|prevention|threshold|precautions)")

_ANAPHYLAXIS = _rx(r"\banaphyla\w*")
_ANAPHYLAXIS_NOT = _rx(rf"{_NOT_NOW}\s+(?:\w+\s+)?anaphyla")

# Bleeding that is happening now. A bare "hemorrhage" (TXA for hemorrhage) is not; a verb or a
# qualifier makes it so.
_SITE_LIMB = (r"leg|legs|thigh|calf|shin|knee|ankle|foot|feet|toe|arm|arms|forearm|elbow|wrist|hand"
              r"|finger|limb|extremit\w*|stump|amputat\w*|popliteal|brachial")
_SITE_JUNC = r"groin|inguinal|axilla\w*|armpit|neck|junctional"
_SITE_TORSO = r"abdom\w*|belly|stomach|chest|thorax|thoracic|pelvi\w*|torso|flank"
_LIMB = _rx(rf"\b(?:{_SITE_LIMB})\b")
_JUNC = _rx(rf"\b(?:{_SITE_JUNC})\b")
_TORSO = _rx(rf"\b(?:{_SITE_TORSO})\b")
_BLEED_NOW = _rx(r"bleeding out|bleed(?:ing)?\s+(?:heavily|badly|profusely|a lot)|h(?:a)?emorr?h?aging"
                 r"|(?:arterial|massive|major|active|uncontrolled|pulsatile|severe|life[- ]threatening)\s+"
                 r"(?:bleed\w*|h(?:a)?emorr?h?ag\w*)|exsanguinat\w*|spurting|won'?t stop bleeding"
                 r"|bleeding\s+(?:from|at|in)\b")
_BLEED_ANY = _rx(r"\bbleed\w*|h(?:a)?emorr?h?ag\w*")
_NOT_TRAUMA_BLEED = _rx(r"intracranial|subarachnoid|subdural|epidural|intraventricular|\bich\b|\bsah\b|stroke"
                        r"|\bgi\b|gastrointestinal|hematemesis|melena|rectal|vaginal|postpartum|\bpph\b"
                        r"|obstetric|placent\w*|miscarr\w*|pregnan\w*|prego|epistaxis|nose ?bleed|retinal"
                        r"|h(?:a)?emorrhoid|subconjunctival|h(?:a)?emorrhagic fever|dengue")
_SHOCK_SIGN = _rx(r"\bshock\w*|\bhypotensi\w*|\bbp\s+(?:is\s+)?(?:dropping|falling|low)\b")
_SBP = re.compile(r"\b(?:bp|blood pressure)\b\D{0,12}(\d{2,3})\s*/\s*\d{2,3}", re.I)
_SHOCK_NAMED = _rx(r"\bh(?:a)?emorrhagic shock\b|\bdamage control resuscitation\b|\bdcr\b")


def _low_sbp(text: str) -> bool:
    return any(int(m.group(1)) < 90 for m in _SBP.finditer(text))


def _bleeding(text: str) -> list:
    limb, junc, torso = bool(_LIMB.search(text)), bool(_JUNC.search(text)), bool(_TORSO.search(text))
    active = bool(_BLEED_NOW.search(text)) or (bool(_BLEED_ANY.search(text)) and (limb or junc or torso))
    if _NOT_TRAUMA_BLEED.search(text) and not (limb or junc):
        active = False
    named_shock = bool(_SHOCK_NAMED.search(text))
    shock = named_shock or (active and (bool(_SHOCK_SIGN.search(text)) or _low_sbp(text)))
    out = []
    if active:
        if limb:
            out.append("limb_bleeding")
        if junc:
            out.append("junctional_hemorrhage")
        if torso and not (limb or junc):
            shock = True                    # bleeding a tourniquet or packing cannot reach
        if not (limb or junc or torso) and not shock:
            out += ["limb_bleeding", "junctional_hemorrhage"]   # no site named: both cards
    if shock:
        out.append("hemorrhagic_shock")
    return out


def life_threats(text: str) -> list:
    """The life threats this turn names, in the list's order. [] when it names none."""
    t = " ".join((text or "").split())
    found = set(_bleeding(t))
    if _AIRWAY.search(t):
        found.add("failed_airway")
    if _TENSION_WORDS.search(t) or (_ABSENT_SOUNDS.search(t) and _TENSION_SIGN.search(t)):
        found.add("tension_pneumothorax")
    if _ANAPHYLAXIS.search(t) and not _ANAPHYLAXIS_NOT.search(t):
        found.add("anaphylaxis")
    if _SEIZURE.search(t) and not _SEIZURE_NOT.search(t):
        found.add("active_seizure")
    return [x for x in THREATS if x in found]


@dataclasses.dataclass(frozen=True)
class Rule0:
    threats: tuple
    cards: tuple            # the threats served by a card, in order
    pocket_say: Optional[str]


def rule0(text: str) -> Optional[Rule0]:
    """Rule 0's decision for this turn, or None when it names no life threat."""
    threats = life_threats(text)
    if not threats:
        return None
    cards = tuple(t for t in threats if t in CARDS)
    say = next((POCKET_STEPS[t] for t in threats if t in POCKET_STEPS), None)
    if say:
        say += _child_words(" ".join(text.split()))
    return Rule0(tuple(threats), cards, say)


def _child_words(text: str) -> str:
    """" child <n> years", " child", or "" for an adult or no age stated."""
    m = _AGE.search(text)
    if m:
        years = int(m.group(1))
        return f" child {years} years" if years < 18 else ""
    return " child" if _CHILD.search(text) else ""


# ── the cards ───────────────────────────────────────────────────────────────

def load_card(threat: str) -> dict:
    return json.loads((_SERVER / CARDS[threat]).read_text(encoding="utf-8"))


def _source(s: dict) -> str:
    return f"{s.get('source') or s.get('citation')}, p.{s.get('page')}"


def card_lines(card: dict) -> list:
    """The card's signed lines, in reading order: {section, text, sources, note?, tap?}."""
    out = []
    for key in SECTIONS:
        v = card.get(key)
        for x in (v if isinstance(v, list) else [v] if isinstance(v, dict) else []):
            line = {"section": key, "text": x["text"], "sources": [_source(s) for s in x.get("sources") or []]}
            if x.get("note"):
                line["note"] = x["note"]
            if x.get("tap"):
                line["tap"] = x["tap"]
            out.append(line)
    return out


def _written(cards: list) -> str:
    parts = []
    for card in cards:
        last = None
        for line in card_lines(card):
            if line["section"] != last:
                parts.append(HEADINGS[line["section"]])
                last = line["section"]
            parts.append(line["text"])
            parts += [f"  Source: {s}" for s in line["sources"]]
            if not line["sources"] and line.get("note"):
                parts.append(f"  {line['note']}")
        parts.append("")
    return "\n".join(parts).rstrip()


# ── serving ─────────────────────────────────────────────────────────────────

def pocket_from_session(session, portal) -> Callable[[str], dict]:
    """A Pocket session as rule 0 talks to it: say -> Pocket's turn as the /pocket page shows it."""
    def say(text: str) -> dict:
        turn = session.handle(text)
        asked = portal.choices(turn)
        return {"kind": turn.kind, "text": turn.written_text, "spoken": turn.text,
                "asks": asked["asks"], "choices": asked["choices"]}
    return say


def _fixed(line: str, threats) -> dict:
    return {"rule": 0, "threats": list(threats), "label": None, "lane": "card", "card_ids": [],
            "lines": [], "taps": [], "spoken": line, "written": line, "summary": None,
            "pocket": None, "model_called": False}


def answer(decision: Rule0, pocket: Optional[Callable[[str], dict]] = None) -> dict:
    """What rule 0 serves: the signed cards, word for word, or Pocket's first step."""
    if decision.pocket_say and not decision.cards:
        if pocket is None:
            return _fixed(f"{NAMES['failed_airway']}: Pocket's signed steps are not available.", decision.threats)
        turn = pocket(decision.pocket_say)
        return {"rule": 0, "threats": list(decision.threats), "label": "Signed", "lane": "pocket",
                "card_ids": [], "lines": [], "taps": [], "spoken": turn["spoken"], "written": turn["text"],
                "summary": None, "pocket": turn, "model_called": False}
    cards = []
    for threat in decision.cards:
        card = load_card(threat)
        if card.get("signoff") is not True:
            return _fixed(f"{NAMES[threat]}: no signed card exists yet.", decision.threats)
        cards.append(card)
    lines = [ln for c in cards for ln in card_lines(c)]
    taps = [{**ln["tap"], "say": f"{ln['tap']['drug']} for {ln['tap']['use']}"} for ln in lines if ln.get("tap")]
    out = {"rule": 0, "threats": list(decision.threats), "label": "Signed", "lane": "card",
           "card_ids": [c["id"] for c in cards], "lines": lines, "taps": taps,
           "spoken": " ".join(ln["text"] for ln in lines), "written": _written(cards),
           "summary": None, "pocket": None, "model_called": False}
    if decision.pocket_say:
        # A failed airway named with another threat: the cards, then Pocket's first step.
        if pocket is None:
            extra = f"{NAMES['failed_airway']}: Pocket's signed steps are not available."
            out["spoken"] += " " + extra
            out["written"] += "\n\n" + extra
        else:
            turn = pocket(decision.pocket_say)
            out["pocket"] = turn
            out["spoken"] += " " + turn["spoken"]
            out["written"] += "\n\n" + turn["text"]
    return out


def first(text: str, *, pocket: Optional[Callable[[str], dict]], then: Callable[[str], object]):
    """Rule 0, before everything else: its answer, or `then(text)`, the rest of the pipeline."""
    decision = rule0(text)
    if decision is None:
        return then(text)
    return answer(decision, pocket)

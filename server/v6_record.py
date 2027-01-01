"""v6 beta step 3: the patient record, kept by code (V6_PLAN.md section 14; owner, 2026-12-12, P5 and
decision 19; beta step 3, owner 2026-12-13).

- One record for the CDSS and Pocket. Weight, age, child or adult and conditions ARE Pocket's patient
  (its session's own), read from the medic's words with Pocket's parser, so the weight Pocket reads back
  is the weight the CDSS was given. What was given (as the medic states it) and the stated vital signs
  are kept here, beside it.
- The model sees the record as code writes it (line()), never the conversation.
- A new patient clears it, with Pocket's session (Pocket's A1 control, "new patient"). The phrases are a
  fixed list, matched as whole words anywhere in the turn; what follows the phrase belongs to the new
  patient. A phrase joins the list only with the owner's approval.

Numbers next to each other run together in Pocket's reading ("RR 30 4 year old" reads as 34 years), so
the patient's words are read clause by clause, with the stated vital signs taken out first.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

import v6_ages
import v6_oral
import vitals as _vitals

# V6_PLAN.md section 14: the first four ruled with decision 19, the last five approved the same day
# (owner, 2026-12-12).
NEW_PATIENT_PHRASES = ("new patient", "different patient", "next patient", "new casualty", "another patient",
                       "next casualty", "different casualty", "another casualty", "new pt",
                       "new session")                                   # owner, 2026-12-14 (blind read)
_PHRASE = re.compile(r"(?<!\w)(?:" + "|".join(p.replace(" ", r"\s+") for p in NEW_PATIENT_PHRASES) + r")(?!\w)",
                     re.I)
CLEARED = "New patient. The record is cleared."
LEAD = "New patient."


def new_patient(text: str) -> tuple:
    """(True, what follows the last phrase) when the turn starts a new patient, else (False, text)."""
    found = list(_PHRASE.finditer(text))
    if not found:
        return False, text
    return True, text[found[-1].end():].strip(" \t\r\n,.;:!-–—")


# A turn that introduces a patient ("have a marine", "got a casualty"): with a record, "New patient?" is asked
# first (owner, 2026-12-14, blind read cause 2).
INTRODUCES = re.compile(
    r"\b(?:have|got|i've\s+got|ive\s+got|there'?s|we've\s+got|now\s+have)\s+(?:a|an|another|one\s+more)\s+"
    r"(?:[\w'-]+\s+){0,2}?(?:patient|casualty|pt|marine|soldier|sailor|airman|guy|man|woman|female|male|child"
    r"|kid|boy|girl|baby|infant|newborn|neonate|preemie|person|civilian|local)s?\b", re.I)
ASK_NEW = "New patient?"
KEPT = "Same patient. The record is kept."
YES = re.compile(r"^\s*(?:yes|yeah|yep|yup|y|correct|affirmative|new(?:\s+(?:patient|one))?|different(?:\s+patient)?)\b"
                 r"[\s.!]*$", re.I)
# A plain yes, for every other question: "new patient" is never a yes to one (owner, 2026-12-22; finding 100)
PLAIN_YES = re.compile(r"^\s*(?:yes|yeah|yep|yup|y|correct|affirmative)\b[\s.!]*$", re.I)
NO = re.compile(r"^\s*(?:no|nope|nah|n|negative|same(?:\s+(?:patient|one|guy))?)\b[\s.!]*$", re.I)
# A plain no, for every other question: "same patient" answers none of them (owner, 2026-12-23; finding 108)
PLAIN_NO = re.compile(r"^\s*(?:no|nope|nah|n|negative)\b[\s.!]*$", re.I)
SAME = re.compile(r"^\s*(?:(?:yes|yeah|yep|no|nope|nah)\b[\s,.]*)?(?:(?:it'?s|it\s+is|he'?s|she'?s|still)\s+)?(?:the\s+)?"
                  r"same(?:\s+(?:patient|pt|one|guy|casualty|person))?[\s.!]*$", re.I)

# Another person named while a clinical question is open (owner, 2026-12-23; finding 109). "Another guy is bagging him" and
# "the other guy felt it" are helpers; "another one" is a person only as "got another one here".
_ANOTHER = re.compile(
    r"\b(?:another|a\s+second|second|2nd|a\s+third|third|one\s+more|next|(?:the|an)\s+other|other)\s+(?:[\w'-]+\s+){0,2}?"
    r"(?:patient|casualty|pt|victim|marine|soldier|sailor|airman|guy|man|woman|female|male|child|kid|boy|girl|baby|infant|newborn|neonate|preemie|person"
    r"|medic|civilian|local)s?\b|\b(?:have|got|there'?s)\s+another\s+one\s+(?:here|down|over\s+here)\b", re.I)
_HELPS = re.compile(r"^\s*(?:(?:is|are|was|who'?s|'s|just|now|already|right|over|here|there|with\s+(?:me|us))\s+)*(?:bagging|doing|holding|checking|helping|giving|feeling|ventilating|breathing\s+for"
                    r"|said|says|felt|feels|found|finds|checked|checks|can|bagged|got\s+(?:a|the|his|her)\s+pulse)\b", re.I)
_HERE = re.compile(r"\b(?:here|over|down|now|too|also|and|in|out|up|we|i|i've|we've|have|got|there'?s|there|is|just|the|ok|okay|hey|with|us)\b", re.I)


def another_person(text: str) -> Optional[str]:
    """The turn's words beside another person it names, or None when it names none."""
    t = (text or "").replace("\u2019", "'")
    for m in sorted([*_ANOTHER.finditer(t), *INTRODUCES.finditer(t)], key=lambda m: m.start()):
        if not _HELPS.match(t[m.end():]):
            return _HERE.sub(" ", t[:m.start()] + " " + t[m.end():])
    return None


def names_a_helper(text: str) -> bool:
    """Another person is named only as someone helping: "another guy is bagging him"."""
    return bool(_ANOTHER.search((text or "").replace("\u2019", "'"))) and another_person(text) is None


# ── the patient's words, read safely ─────────────────────────────────────────

_CLAUSES = re.compile(r"[,;.!?\n]+")


def without_vitals(text: str) -> str:
    """The turn with each stated vital sign cut out and a clause break in its place, so a vital's number
    never runs into a weight or an age, and without a stated time that is not an age ("36 weeks pregnant", "for 3 days")."""
    text = v6_ages.without_times(text)
    readings, _ = _vitals.parse_vitals(text)
    for raw in sorted({r.raw for r in readings.values() if r.raw}, key=len, reverse=True):
        text = re.sub(re.escape(raw).replace(r"\ ", r"\s+"), " , ", text, flags=re.I)
    return text


def clauses(text: str) -> list:
    return [c.strip() for c in _CLAUSES.split(without_vitals(text)) if c.strip()]


# ── what was given, as the medic states it ───────────────────────────────────

_GIVEN = re.compile(r"\b(?:gave|given|got|had|received|administered|pushed|on\s+board)\b", re.I)
_DENIED = re.compile(r"\b(?:no|not|never|without|yet|nothing)\b|n't\b", re.I)
_ASKED = re.compile(r"^\s*(?:can|could|should|shall|may|might|would|will|is|are|was|were|has|have|had|did|do|does"
                    r"|why|when|what|how|which)\b", re.I)


# "70 over 40" is "70/40" (owner, 2026-12-28; finding 170). Not an amount over a time: with no word for a pressure, not beside a drug or a rate
_OVER = re.compile(r"(?<![\w./-])(\d{2,3})(?:\s+|-)over(?:\s+|-)(\d{2,3})(?![\w/]|\.\d|\s*(?:%|(?:percent|min|mins|minutes?|sec|secs|seconds?|h|hr|hrs|hours?|days?|weeks?|months?|years?|yrs?|mg|mcg|ml|mls|kg|kgs"
                   r"|kilos?|lbs?|pounds?|of)\b))", re.I)
_PRESSURE = re.compile(r"\b(?:bp|b\.p\.?|pressures?|systolic|sbp|vitals)\b", re.I)
_AMOUNT = re.compile(r"\b(?:giv\w*|gave|run|running|ran|infus\w*|push\w*|bolus\w*|drip|hang|hung|dos\w+|rates?|mg|mcg|mls?|cc|units?|grams?)\b", re.I)


_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_SAID = rf"(?:{'|'.join(_TENS)})(?:[\s-]+(?:{'|'.join(_ONES)})\b)?"
# Only a number that starts right after the word for pressure: "one twenty over eighty" is 120, and is left as said
_IN_WORDS = re.compile(rf"(\b(?:bp|b\.p\.|blood\s+pressure|pressures?|systolic|sbp)\b(?:'s|\u2019s)?\s*(?:(?:is|was|now|of|at|about|around|like|only|just)\s+)*)"
                       rf"\b({_SAID})\b(?:(\s+over\s+|\s*/\s*)({_SAID})\b)?(?![\s-]*(?:hundred|thousand|{'|'.join(_ONES)})\b)", re.I)


def _figures(said: str) -> str:
    return str(sum(_TENS.get(w, 0) + _ONES.get(w, 0) for w in re.split(r"[\s-]+", said.lower())))


def pressure_slash(text: str, names_a_drug=lambda t: False) -> str:
    """The turn with "over" written "/" in a blood pressure, so every reader reads one form. A pressure in number words is written in figures
    first (finding 177)."""
    text = _IN_WORDS.sub(lambda m: m.group(1) + _figures(m.group(2)) + (m.group(3) + _figures(m.group(4)) if m.group(4) else ""), text or "")
    out, at = [], 0
    for m in _OVER.finditer(text or ""):
        a, b = int(m.group(1)), int(m.group(2))
        start = max(text.rfind(c, 0, m.start()) for c in ",;.!?\n") + 1
        end = min([i for i in (text.find(c, m.end()) for c in ",;.!?\n") if i >= 0] or [len(text)])
        part = text[start:end]
        if not (40 <= a <= 300 and 10 <= b <= 200 and a > b) or not _PRESSURE.search(part) and (b < 20 or _AMOUNT.search(part) or names_a_drug(part)):
            continue
        out += [text[at:m.start()], f"{a}/{b}"]
        at = m.end()
    return "".join(out) + (text or "")[at:]


# A trauma mechanism as the medic states it (owner, 2026-12-14: with a systolic under 90 stated, the
# hemorrhagic shock card). Words that also mean something else ("explosive diarrhea", "a shot of epi",
# "fell asleep") are not read as one.
TRAUMA = re.compile(
    r"\bfell\s+(?:off|from|down|out|through)\b|\b(?:a|the|after|from)\s+fall\b|\bfall\s+(?:off|from)\b"
    r"|\bgsw\b|\bgunshot\w*|\bshot\s+(?:in|to|through)\b|\bblast\b|\bied\b|\bexplosion\b"
    r"|\bmvc\b|\bmva\b|\brollover\b|\b(?:car|vehicle|motorcycle|helicopter)\s+(?:crash|accident|collision)\b"
    r"|\bstab(?:bed|bing| wound)?\b|\bcrush(?:ed|ing)?\b|\bamputat\w*|\bpenetrating\b|\bblunt\b"
    r"|\bshrapnel\b|\bfragmentation\b|\btrauma\b|\bpolytrauma\b"
    # a struck pedestrian, an ejection (owner, 2026-12-21; finding 86)
    r"|\b(?:hit|struck|run over|ran over|knocked down)\s+by\s+(?:an?\s+|the\s+)?(?:car|truck|vehicle|motorcycle|motorbike|bus|suv|van|tank|humvee|mrap|train|lorry)s?\b|\bpedestrian\s+(?:struck|hit|vs\.?|versus)\b|\bejected\b", re.I)


# A turn that asks something (owner, 2026-12-14: a turn that only describes the patient is recorded).
_ASKS = re.compile(
    r"\?|\b(?:what|how|why|when|which|where|who|whats|can|could|should|shall|may|might|would|will|is it|are there"
    r"|is there|do i|do we|tell|give|need|needs|want|help|recommend\w*|options?|treat|treatment|manage|management"
    r"|dose|dosing|ideas?|now what)\b", re.I)
_PATIENT = re.compile(
    r"\b\d+\s*(?:yo|y/o|yr|yrs|year|years|month|months)\b|\b(?:male|female|man|woman|boy|girl|child|infant|casualty"
    r"|patient|pt|soldier|he|she)\b|\b(?:injur\w*|wound\w*|fractur\w*|burn\w*|pain|bleed\w*)\b", re.I)


def describes_only(text: str) -> bool:
    """The turn describes a patient (vital signs, a mechanism, an age, an injury) and asks nothing."""
    t = " ".join((text or "").split())
    if not t or _ASKS.search(t):
        return False
    readings, _ = _vitals.parse_vitals(t)
    return bool(readings or TRAUMA.search(t)) and bool(_PATIENT.search(t) or readings)


CHILD_CEILING_KG = 40.0     # Pocket's PEDIATRIC_WEIGHT_CEILING_KG


class Record:
    """One patient. `api` is the router's PocketApi; `patient` returns Pocket's session's patient now
    (Pocket replaces it on "new patient")."""

    def __init__(self, api, patient: Callable[[], object]):
        self.api = api
        self._patient = patient
        self.given: list = []           # [{"drug": generic, "said": the clause as stated}]
        self._readings: dict = {}       # vitals.VitalReading by name
        self.mechanism: list = []       # trauma mechanisms as stated
        self.oral = v6_oral.State()     # nothing by mouth: mental status, swallowing, GCS (owner, 2026-12-22)

    # Pocket's half ───────────────────────────────────────────────────────────
    @property
    def patient(self):
        return self._patient()

    @property
    def weight_kg(self) -> Optional[float]:
        return self.patient.weight_kg

    @property
    def estimate_kg(self) -> Optional[float]:
        return self.patient.estimate_kg

    @property
    def age_years(self) -> Optional[float]:
        age = self.patient.age
        return age.years if age else None

    @property
    def conditions(self) -> list:
        return list(self.patient.conditions)

    def _state(self) -> tuple:
        p = self.patient
        return (p.weight_kg, p.estimate_kg, self.age_years, p.child_said, p.adult_said, tuple(p.conditions))

    def note_patient(self, text: str) -> bool:
        """Read weight, age, child or adult and conditions with Pocket's parser into Pocket's patient, for
        a turn Pocket itself did not read. True when the patient changed."""
        before = self._state()
        for clause in clauses(text):
            words = self.api.pocket_words(clause)
            if not words:
                continue
            p = self.api.portal.read(words, self.api.vocab)
            if p.unknown or not (p.weight or p.age or p.child or p.adult or p.conditions):
                continue
            self.patient.apply(p)
        return self._state() != before

    def child_drops_adult_weight(self, text: str) -> bool:
        """Owner, 2026-12-21, as Pocket's rule does for a child word: a turn that states a child (a child word, or
        an age under 18) and no weight drops a carried weight a child cannot have (40 kg and over), so the weight
        is asked again. A weight that fits a child stays. True when a weight was dropped."""
        child = weight = False
        for clause in clauses(text):
            words = self.api.pocket_words(clause)
            if not words:
                continue
            p = self.api.portal.read(words, self.api.vocab)
            weight = weight or bool(p.weight)
            child = child or bool(p.child) or bool(p.age and p.age.years < 18)
        if not child or weight:
            return False
        pt, dropped = self.patient, False
        if pt.weight_kg is not None and pt.weight_kg >= CHILD_CEILING_KG:
            pt.weight, dropped = None, True
        if pt.estimate_kg is not None and pt.estimate_kg >= CHILD_CEILING_KG:
            pt.estimate_kg, dropped = None, True
        return dropped

    def stated_kg(self, text: str) -> Optional[float]:
        """The weight this turn states, read by Pocket's parser, estimated or not; the last one when there are two."""
        kg = None
        for clause in clauses(text):
            words = self.api.pocket_words(clause)
            p = self.api.portal.read(words, self.api.vocab) if words else None
            if p is not None and p.weight:
                kg = p.weight.kg
        return kg

    @property
    def under_40(self) -> bool:
        """The weight on record, known or estimated, is one Pocket takes for a child's."""
        return any(kg is not None and kg < CHILD_CEILING_KG for kg in (self.weight_kg, self.estimate_kg))

    def adult_drops_low_weight(self) -> None:
        """Owner, 2026-12-28 (finding 168): "adult" answered over a weight under 40 kg drops that weight, and the child Pocket read from it."""
        self.patient.weight, self.patient.estimate_kg, self.patient.child_said = None, None, False

    # the CDSS's half ─────────────────────────────────────────────────────────
    @property
    def vitals(self) -> dict:
        return {k: r.value for k, r in self._readings.items()}

    def note(self, text: str) -> None:
        """What was given and the stated vital signs, from every turn."""
        self.oral.note(text)
        readings, _ = _vitals.parse_vitals(text)
        if readings:
            self._readings, _ = _vitals.merge(self._readings, readings)
        import v6_rule0
        for m in TRAUMA.finditer(v6_rule0._for_trauma(text)):      # "no trauma" is no mechanism (owner, 2026-12-25)
            if m.group(0).lower() not in self.mechanism:
                self.mechanism.append(m.group(0).lower())
        for clause in re.split(r"[,;.!?\n]+", text):
            if not clause.strip() or not _GIVEN.search(clause) or _DENIED.search(clause) or _ASKED.search(clause):
                continue
            for n in self.api.names_a_drug(clause):
                if n.get("drug") and not any(g["drug"] == n["drug"] for g in self.given):      # "got ROSC, lost him again": no drug
                    self.given.append({"drug": n["drug"], "said": clause.strip()})

    def vitals_text(self) -> str:
        """The stated vital signs as they were said, for D4's holds."""
        return ", ".join(dict.fromkeys(r.raw for r in self._readings.values() if r.raw))

    def hold_vitals_text(self) -> str:
        """vitals_text() for the holds: without a GCS the medic has since put behind the patient ("he's awake now")."""
        return ", ".join(dict.fromkeys(r.raw for n, r in self._readings.items()
                                       if r.raw and not (n == "gcs" and self.oral.gcs is None)))

    # the whole record ────────────────────────────────────────────────────────
    def clear(self) -> None:
        """The CDSS's half. Pocket's half is cleared by Pocket ("new patient")."""
        self.given, self._readings, self.mechanism = [], {}, []
        self.oral.new_patient()

    def is_empty(self) -> bool:
        p = self.patient
        return not (p.known or p.estimate_kg is not None or p.conditions or self.given or self._readings)

    def line(self) -> str:
        """The record as the model sees it: code's words, no earlier question or answer."""
        p, parts = self.patient, []
        if p.age:
            parts.append(f"{p.age.value:g} {p.age.unit}")
        if p.is_child:
            parts.append("child")
        elif p.adult_said:
            parts.append("adult")
        if p.weight_kg is not None:
            parts.append(f"{p.weight_kg:g} kg")
        elif p.estimate_kg is not None:
            parts.append(f"about {p.estimate_kg:g} kg (estimate)")
        parts += self.conditions
        if self.given:
            parts.append("given " + ", ".join(g["drug"] for g in self.given))
        if self._readings:
            parts.append(self.vitals_text())
        return "; ".join(parts)

    def as_dict(self) -> dict:
        return {"age_years": self.age_years, "weight_kg": self.weight_kg, "estimate_kg": self.estimate_kg,
                "conditions": self.conditions, "given": [dict(g) for g in self.given], "vitals": self.vitals,
                "mechanism": list(self.mechanism),
                "line": self.line()}

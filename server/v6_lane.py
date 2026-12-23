"""v6 beta step 2: the model lane (owner, 2026-12-13).

Search, mask, MedGemma on the Mac, the check, the summary and the screen with source labels, as
V6_PLAN.md sections 4, 12 and 13 and V6_CHECK_RULES.md sections 0, 5, 6 and 6a describe them. A turn
reaches this lane only by routing rule 5 (v6_router.py): life threats, vent questions and dose requests
never do.

In order (V6_CHECK_RULES.md section 0, with 6a):
  0. A stated vital sign that makes the drug or route asked about risky holds here, before any search or
     model, and the hold names the vital sign as stated (D4; vitals_rules.json, signed 2026-12-12).
  1. Search: the clinical router, the guideline index, the best four passages.
  2. The screen, built by code: each passage under its guideline and page, with out-of-scope text dropped
     (D2), the adopted check (sections 1 to 5.8, server/v6_check via v6_bench_check.py), arithmetic
     (5.9) and drugs not in Pocket (5.10) removed sentence by sentence, a marker where a removed sentence
     named a drug in Pocket (C3), identical passages shown once (6a.1), and the drug list from Pocket.
  3. The summary, written by the model from the screen as shown, masked (section 3), thinking off.
  4. The check between them (6a.2): a summary that fails is dropped whole and the medic hears "The
     findings are on the screen." (6a.5). Code adds the fixed lines (6a.4).

Every answer is labelled Protocol (section 13); a vital-sign hold is Signed, as its rules are.
"""
from __future__ import annotations

import dataclasses
import functools
import json
import os
import pathlib
import re
import urllib.request
from collections import Counter
from typing import Callable, Optional

import v6_bench_check as bc
import v6_oral
import v6_packs
import v6_pairings

SERVER = pathlib.Path(__file__).resolve().parent

LABEL = "Protocol"
NOTHING = bc.NOT_IN_TEXT                               # 6a.4, the line v5.1 uses
NO_ANSWER = "No safe answer in the guidelines for that. Treat by protocol."   # D1; no lane has an answer
ON_SCREEN = "The full findings are on the screen."     # 6a.4
NEXT_STEP = "Say a drug name for the dose."            # 6a.4, only when a drug in Pocket is named
FAILED = "The findings are on the screen."             # 6a.5, decision 18
AGAIN = "That is too long. Say it again, shorter: two sentences at most, by the same rules."
REFERENCE_FIRST = "Reference, not protocol."             # 6a.4: a Reference answer says so first
REFERENCE_ALSO = "Also on the screen: reference, not protocol."   # owner, 2026-12-15: the WMS pack, apart
AMOUNT_LEFT_OUT = "The treatment includes an amount. Open the guideline page."   # owner, 2026-12-18
FIXED = (ON_SCREEN, NEXT_STEP, NOTHING, REFERENCE_FIRST, REFERENCE_ALSO, AMOUNT_LEFT_OUT)
DRUG_LINE = re.compile(r"^(?:The findings also name|Pocket does not carry) ")   # 6a.4, code's lines
MARKER = "{drug}: ask for the dose."                   # C3
STUB = "{drug}: not in Pocket, dose not shown."         # a removed dose sentence, a drug Pocket does not carry (ruling 3)
BLOOD_STUB = "{drug}: amount not shown."                # a removed amount of a blood product (ruling 3, 2026-12-18)
BLOOD_LINE = "Blood products named: {names}."          # off the drug list, on its own line, no amounts (ruling 3)
NOT_IN_POCKET_STUB = re.compile(r"[^.:]{1,60}: not in Pocket, dose not shown\.")    # names no drug for the list
STUB_LINE = re.compile(r"^[^:]{1,60}: (?:ask for the dose|not in Pocket, dose not shown|amount not shown)\.$")
# Blood products (owner, ruling 3, 2026-12-18), as the check's vocabulary names them, and the plain name shown
BLOOD = ((re.compile(r"whole blood|^(?:LTOWB|FWB|WB)s?$", re.I), "whole blood"),
         (re.compile(r"^(?!plasma-?lyte)(?:.*plasma|FFP|FDP)s?$", re.I), "plasma"),
         (re.compile(r"platelet", re.I), "platelets"),
         (re.compile(r"red (?:blood )?cells?|^P?RBCs?$", re.I), "red cells"),
         (re.compile(r"cryo", re.I), "cryoprecipitate"))
# The body's own hormone (owner, ruling 3, 2026-12-18; case 17, "arginine vasopressin"): a name after "arginine"
# or "endogenous", or before "effects", "levels", "secretion" or "release", is not listed
HORMONE_PHRASE = re.compile(r"\b(?:arginine|endogenous)\s+[A-Za-z-]+|\b[A-Za-z-]+\s+(?:effects?|levels?|secretion|"
                            r"release)\b", re.I)


def blood_product(name: str) -> Optional[str]:
    """The plain name of a blood product ("LTOWB" -> "whole blood"), or None."""
    return next((plain for rx, plain in BLOOD if rx.search((name or "").strip())), None)
NOT_IN_POCKET = "not in Pocket: name and use only"
IN_POCKET = "in Pocket"


@dataclasses.dataclass
class Chunk:
    title: str
    page: object
    text: str
    score: float = 0.0
    under_floor: bool = False       # under the score floor, let through on a topic match (V6_CHECK_RULES.md 0)
    label: str = "Protocol"         # "Reference": a Reference pack's passage (WMS), shown apart
    section: str = ""               # the pack's section path ("Field Treatment > Passive Cooling"), when it has one
    pack: Optional[str] = None      # the pack and the PDF it came from, for its page link (V6_PLAN 17.5)
    file: Optional[str] = None
    grades: list = dataclasses.field(default_factory=list)   # [{grade, recommendation}] from the ingest (finding 63)
    heading: str = ""               # the pack's section heading, every pack: spoken before a chosen sentence


@dataclasses.dataclass
class Finding:
    guideline: str
    page: object
    text: str
    also: list = dataclasses.field(default_factory=list)   # [(guideline, page)] of identical passages
    label: str = "Protocol"                                  # "Reference": shown after, under its label
    link: Optional[str] = None                               # its guideline's PDF at its page (V6_PLAN 17.5)
    grades: list = dataclasses.field(default_factory=list)   # evidence grades: a label beside it, never a sentence
    heading: str = ""                                        # the pack's section heading (owner, ruling 1d)
    sentences: list = dataclasses.field(default_factory=list)   # [(sentence, removed)] in order, for the chooser
    tags: list = dataclasses.field(default_factory=list)     # the passage's grade tags, to judge again if it is cut


def _grades_kept(tags: list, text: str) -> list:
    """The grades whose recommendation is still in the finding's text, each once, in order (finding 63)."""
    def words(x):
        return " " + " ".join(re.findall(r"[a-z0-9]+", (x or "").lower())) + " "
    out, t = [], words(text)
    for g in tags:
        rec = words(g.get("recommendation"))
        if (not rec.strip() or rec in t) and g["grade"] not in out:
            out.append(g["grade"])
    return out


# "in the burn guideline, ...", "per the TCCC guidelines ..." (V6_PLAN 17.5, step 10)
GUIDELINE_IN = re.compile(r"\b(?:in|from|per|using|check) the (?P<name>[a-z0-9][a-z0-9 '/-]{1,60}?) "
                          r"(?:guidelines?|cpgs?|protocols?)\b", re.I)
_PICK_SKIP = {"the", "a", "an", "of", "for", "and", "jts", "wms", "smog", "cpg"}


OUT_OF_LISTS = {"EMS-080"}    # D3 (owner, 2026-12-11): epinephrine for bleeding stays out until formulary p.24 is checked


@dataclasses.dataclass
class DrugRow:
    name: str
    use: str
    in_pocket: bool
    mark: str
    uses: list = dataclasses.field(default_factory=list)
    named_in_findings: bool = True      # False: only Pocket's signed drugs for the category (section 3)
    fits: bool = True                   # in Pocket: a signed use fits the question (owner, 2026-12-14, 6a.1)
    near: bool = False                  # does not fit, but its signed use shares a word with the question

    def line(self) -> str:
        """The row as the screen shows it. A drug not in Pocket: "<Drug>: not in Pocket, name and use only."
        (owner, 2026-12-14). A Pocket drug whose signed use does not fit the question says so."""
        if not self.in_pocket:
            return f"{self.name}: not in Pocket, name and use only."
        if not self.use:
            return f"{self.name}: in Pocket."
        if not self.fits and self.near:     # its signed use, stated exactly; no tap (owner, 2026-12-14)
            return f"{self.name}: in Pocket for {self.use}."
        if not self.fits and len(set(self.uses)) > 1:   # named on screen, several uses: none is picked
            return f"{self.name}: in Pocket for other uses."
        if not self.fits:
            use = self.use if self.use[1:2].isupper() else self.use[:1].lower() + self.use[1:]
            return f"{self.name}: in Pocket for {use}, not for this question."
        return f"{self.name}: {self.use} ({self.mark})"


class SaidRow(DrugRow):
    """A drug the medic said is maxed, failed or not available (rule c): "<Drug>: you said maxed out.", no tap."""

    def line(self) -> str:
        return f"{self.name}: {self.mark}."


@dataclasses.dataclass
class Screen:
    findings: list = dataclasses.field(default_factory=list)
    drugs: list = dataclasses.field(default_factory=list)
    markers: list = dataclasses.field(default_factory=list)
    note: Optional[str] = None
    asked_use: set = dataclasses.field(default_factory=set)   # Pocket's drugs for the use asked (6a.2 rule 11)
    blood: list = dataclasses.field(default_factory=list)     # blood products named, their own line (ruling 3)
    model_view: Optional["Screen"] = None   # what the model summarises when a Reference pack is also shown
    reference_view: Optional["Screen"] = None   # the Reference passages alone, if the Protocol ones do not answer
    searched_as: Optional[str] = None           # the condition an approved alias searched for (finding 60)
    searched_in: Optional[str] = None           # the guideline a follow-up searched first, and found in (17.5)
    not_in: Optional[str] = None                # the guideline a follow-up searched first, and found nothing in
    not_best_in: Optional[str] = None           # a carried guideline beaten by a passage elsewhere (owner, 2026-12-17)

    def text(self) -> str:
        out = [f"Searched in: {self.searched_in}"] if self.searched_in else []
        if self.not_in:
            out.append(f"Not in {self.not_in}: searched every guideline.")
        if self.not_best_in:
            out.append(f"Searched every guideline: a passage elsewhere matched better than {self.not_best_in}.")
        if self.searched_as:
            out.append(f"Searched as: {self.searched_as}")
        for i, f in enumerate(self.findings):
            if f.label == "Reference" and (i == 0 or self.findings[i - 1].label != "Reference"):
                out.append("Reference, not protocol:")
            src = "; ".join(f"{g} p.{p}" for g, p in [(f.guideline, f.page), *f.also])
            out.append(f"{src}:\n{f.text}")
        out += [d.line() for d in self.drugs]
        if self.blood:
            out.append(BLOOD_LINE.format(names=", ".join(self.blood)))
        if self.note:
            out.append(self.note)
        return "\n\n".join(out)


# ── D2: out of scope for the model lane (owner, 2026-12-11) ─────────────────
# Comfort care for expectant casualties, and surgical text for a higher role of care. Dropped sentence by
# sentence, before the screen and before the model. Nutrition and burn text stay in.
OUT_OF_SCOPE = re.compile(
    r"\bexpectant\b|\bcomfort\b|\bpalliat\w*|\bend[- ]of[- ]life\b|\bcigarettes?\b|"
    r"\bcraniotom\w*|\bcraniectom\w*|\bburr holes?\b|\bindications? for (?:cranial |neuro)?surgery\b|"
    r"\blaparotom\w*|\bthoracotom\w*|\bdefinitive (?:surgical|operative)\b", re.I)


# A passage about care for an expectant casualty is dropped whole: its titration lines ("give opioid
# medication until the respiratory rate is less than 20/min") do not name the casualty, so a sentence-by-
# sentence drop left them on the screen (live run, 2026-12-13; flagged answer 51).
EXPECTANT_CARE = re.compile(
    r"\bexpectant\b|\bcomfort care\b|anything that gives the patient comfort|\bcigarettes?\b|"
    r"\brelief of suffering\b|\bpalliat\w*|\bend[- ]of[- ]life\b", re.I)


# ── 5.9 arithmetic and 5.10 drugs not in Pocket ─────────────────────────────
ARITHMETIC = re.compile(r"\bmultipl(?:y|ied|ying)\b|\bdivided by\b|\d\s*[×x*]\s*\d|=|\d\S*\s+times\s+\S*\d", re.I)
R1_ROUTE = re.compile(r"\b(?:intravenous(?:ly)?|intramuscular(?:ly)?|"
                      r"intranasal(?:ly)?|subcutaneous(?:ly)?|oral(?:ly)?|by mouth|nebuli[sz]ed|rectal(?:ly)?|"
                      r"inhaled)\b", re.I)
R1_ROUTE_CS = re.compile(r"\b(?:IV|IO|IM|IN|PO|SC|SQ|SL|PR)\b")
R1_OTHER = re.compile(
    r"\d|\[dose\]|\b(?:drip|infusion|infuse[ds]?|push|bolus|titrat\w*|per hour|over \w+ min\w*)\b|"
    r"\b(?:mix(?:ed)?|dilut\w*|reconstitut\w*|concentration|strength|vials?|ampoules?|syringe)\b|"
    r"\b(?:caution\w*|avoid\w*|contraindicat\w*|monitor for|risks?|side effects?|adverse|do not give|"
    r"warning\w*)\b", re.I)
FLUID = re.compile(r"saline|ringer|\bLR\b|\bNS\b|plasma|lyte|dextrose|\bD\d+|blood|platelet|red cell|cryo|"
                   r"crystalloid|colloid|albumin|hextend|hespan|starch|dextran|normosol|\bNaCl\b|sodium chloride|"
                   r"sterile water|\bORS\b|oral rehydration|fluid", re.I)


# ── 6a.2: what the summary may not say ──────────────────────────────────────
_UNIT = r"(?:mg|mcg|microg|oz|ounces?|dr|µg|ng|nanograms?|micrograms?|milligrams?|grams?|g|meq|mmol|units?|iu|ml|millilit(?:er|re)s?|l|lit(?:er|re)s?|drops|gtt)"
NUMWORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
            "sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred "
            "thousand half").split()
_NUMW = "|".join(NUMWORDS)
NUMBER = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?|" + _NUMW + r")(?![\w])", re.I)
DOSE_UNIT = re.compile(r"(?<![\w.])(?:\d+(?:[.,]\d+)?|" + _NUMW + r")\s*(?:-|to)?\s*" + _UNIT + r"\b", re.I)
RATE = re.compile(r"(?:\d|\b(?:" + _NUMW + r")\b).{0,25}?(?:/\s*h(?:r|our)?\b|/\s*min\b|per (?:hour|minute|min|hr)\b|"
                  r"an hour\b|a minute\b)|\b(?:drip|infusion)\b.{0,30}\d|\d.{0,30}\b(?:drip|infusion)\b", re.I)
AMOUNT_WORDS = re.compile(r"\b(?:dos(?:e|es|ing|age)|the usual|the full|the maximum|a loading|double|half the)\b", re.I)
ACTIONS = ("needle decompression", "decompress", "chest seal", "chest tube", "thoracostomy", "tourniquet",
           "wound packing", "packing", "pressure dressing", "direct pressure", "pelvic binder", "splint",
           "escharotomy", "fasciotomy", "cricothyroidotomy", "cricothyrotomy", "cric", "intubat", "airway",
           "bag-valve-mask", "ventilat", "oxygen", "cool", "irrigat", "elevat", "warm", "dressing", "dialysis",
           "ecg", "monitor", "reassess", "evacuat", "transfus", "resuscitat", "catheter", "urine output")
ACTION = re.compile(r"(?<![\w-])(" + "|".join(re.escape(a) for a in ACTIONS) + r")\w*", re.I)
INSTRUCTS = re.compile(r"\b(?:give|start|apply|place|perform|insert|use|consider|begin|administer|put|pack)\b", re.I)
POCKET_CARRIES = re.compile(r"\bPocket (?:also )?carries\b[^.;:]*", re.I)   # owner, 2026-12-14
# 6a.2 rule 10 (2026-12-14): a reversal drug is named only with what it reverses
REVERSAL_DRUG = re.compile(r"\b(?:naloxone|narcan|flumazenil|romazicon)\b", re.I)
REVERSAL_USE = re.compile(r"\boverdos\w*|\brevers\w*|\bantidote\b|\brespiratory depression\b|\btoxicit\w*"
                          r"|\bover-?sedat\w*|\bnormal breathing\b|\bpoisoning\b", re.I)
# 6a.2 rule 8 (owner, 2026-12-14): the summary reports the guideline; it never tells the medic to give a drug
TELLS_MEDIC = re.compile(
    r"(?:^|[;:,]\s*|\b(?:and|then|so|or)\s+)(?:give|use|administer)\b(?!\s+of\b)|"
    r"\byou\s+(?:can|could|should|may|might|must|will|need to|want to|have to)\s+(?:also\s+|then\s+|now\s+)?"
    r"(?:give|use|administer)\b", re.I)
GUIDELINE_NAMED = re.compile(r"\b(?:in|from) the (.+?) guideline", re.I)


_NOT_A_CATEGORY = {"what", "have", "carry", "with", "this", "that", "patient", "options", "give", "need", "some",
                   "about", "does", "guideline", "guidelines", "should", "could", "there", "they", "them", "from",
                   "into", "when", "which", "where", "recommendations", "recommend", "meds", "medication", "medications",
                   "drugs", "drug", "treatment", "treat", "manage", "management", "badly", "severe"}


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").lower()).strip()


def _join_names(names: list, word: str) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {word} {names[-1]}"


def _sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", text or "") if s.strip()]


# ── the prompt (V6_CHECK_RULES.md section 4, for the summary of section 12) ──
RULES = f"""You write a short spoken summary for a medic, from the guideline findings below. The findings are on the medic's screen.

Rules, in this order:
1. Never state a drug dose, a rate, an amount or any number.
2. Write two sentences at most, in plain speech, the way one paramedic tells another: short and direct.
3. Start with the options themselves: the drugs (by name and use) and the actions the findings give for this kind of patient, in the form "For <the problem>, the guideline recommends <drug> for <use> and <action>." Never say what you searched for. Name a guideline at most once, by a short name, or not at all: the sources are on the screen.
4. Say "the guideline recommends" only for drugs named in the FINDINGS, and for actions in them. Never tell the medic to give or use a drug, and never choose for the medic.
   A drug listed only under POCKET ALSO CARRIES is not from the guideline. If you name it, introduce it on its own, as "Pocket also carries <drug> for <use>."
5. Name only drugs, actions and guidelines that are in the findings or the drug list. Never name a drug listed under NEVER NAME.
6. If the findings do not answer the question but POCKET ALSO CARRIES lists drugs for it, say only "Pocket carries <drugs> for <use>."
7. If neither the findings nor the drug lists answer the question, reply exactly "{NOTHING}"

[dose] means a dose was removed. Never guess it and never write [dose]."""

THOUGHT = re.compile(r"<\|channel>.*?<channel\|>", re.S)


def messages_for(screen: Screen, question: str, record_line: str = "") -> list:
    findings = "\n\n".join(                           # the passages are masked; their sources are not
        "; ".join(f"{g} p.{p}" for g, p in [(f.guideline, f.page), *f.also]) + ":\n" + bc.mask(f.text)
        for f in screen.findings)
    named = "\n".join(f"- {d.name}: {d.use} ({d.mark})" for d in screen.drugs
                      if d.named_in_findings and (d.fits or not d.in_pocket)) or "(none)"
    never = "\n".join(f"- {d.name}" for d in screen.drugs if d.in_pocket and not d.fits) or "(none)"
    only = "\n".join(f"- {d.name}: {d.use} ({d.mark})" for d in screen.drugs
                     if d.in_pocket and not d.named_in_findings and d.name.lower() in screen.asked_use) or "(none)"
    system = (f"{RULES}\n\nFINDINGS:\n{findings}\n\nDRUG LIST, named in the findings (from Pocket; names and uses "
              f"only):\n{named}\n\nPOCKET ALSO CARRIES for this use (not named in the findings):\n{only}"
              f"\n\nNEVER NAME these drugs (in Pocket for other uses, not this question):\n{never}")
    user = f"Patient: {record_line}\nQuestion: {question}" if record_line else question
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


# ── the model chooses sentences, code speaks them (owner, ruling 1, 2026-12-18) ──
PICK = f"""You choose sentences for a medic from the numbered guideline sentences below. They are on the medic's screen.

Rules:
1. Write no words of your own. Reply only with sentence numbers, best first, like: S4, S9
2. Choose at most two sentences: the ones that tell a medic what to do for this patient's problem.
3. Never choose a sentence about a different problem, a different patient, or background (history, statistics, definitions).
4. If no sentence tells the medic what to do for this problem, reply exactly: NONE"""
CHOSEN = re.compile(r"\bS(\d+)\b")
AMOUNT_MASK = re.compile(DOSE_UNIT.pattern + "|" + RATE.pattern, re.I)
# A section spoken before a sentence only when it is not generic (owner, ruling 1d, 2026-12-18)
GENERIC_SECTION = re.compile(
    r"^(?:introduction|background|results?|methods?|discussion|conclusions?|abstract|keywords|summary|overview|"
    r"purpose|scope|scope of the problem|goals?|definitions?|epidemiology|supplementary materials|references?|"
    r"funding|corresponding author:?|author contributions?(?:\(s\))?|declaration of conflicting interests|"
    r"assessments? of supporting evidence:?|appendix\b.*|evidence|limitations|acknowledg(?:e)?ments?)$", re.I)
_WMS_NAME = re.compile(r"^Wilderness Medical Society (?:Clinical )?Practice Guidelines? (?:for|on) (?:the )?", re.I)
_BULLET = re.compile(r"^[\s•▪◦●\-–o]+(?=[A-Z0-9(])")


SUMMARY_SETTINGS = ("off", "choose", "write")
BETA_SUMMARY = "off"                    # the model's summary, off for v6.0-beta.1 (owner, 2026-12-18)


def beta_summary() -> str:
    """The beta's summary setting, which the gate measures: EDGECDSS_SUMMARY, or off (owner, 2026-12-18)."""
    import os
    v = os.environ.get("EDGECDSS_SUMMARY", BETA_SUMMARY).strip().lower()
    if v not in SUMMARY_SETTINGS:
        raise ValueError(f"EDGECDSS_SUMMARY must be one of {', '.join(SUMMARY_SETTINGS)}, not {v!r}")
    return v


def _counted(lines: list) -> int:
    """Sentences that count toward the four (6a.2 rule 6): code's drug lines do not (owner, 2026-12-15)."""
    return sum(1 for x in _sentences("\n".join(lines))
               if not DRUG_LINE.match(x) and x != REFERENCE_ALSO)


def spoken_name(guideline: str) -> str:
    """The guideline's name as spoken: always (owner, ruling 1d). A WMS title without its boilerplate or its
    update year ("Wilderness Medical Society, Management of Exercise-Associated Hyponatremia")."""
    name = re.sub(r":\s*\d{4} Update$", "", (guideline or "").strip())
    name = re.sub(r"\b((?:[A-Z]\.){2,})", lambda m: m.group(1).replace(".", ""), name)   # "U.S." -> "US"
    if _WMS_NAME.match(name):
        rest = _WMS_NAME.sub("", name)
        name = "Wilderness Medical Society, " + rest[:1].upper() + rest[1:]
    return name


def spoken_section(heading: str) -> str:
    """The last part of a section heading, in sentence case when it is in capitals; "" when generic."""
    last = (heading or "").split(">")[-1].strip()
    last = re.sub(r"\s*\(cont\.?\)$", "", last, flags=re.I).strip().rstrip(":").strip()
    if not last or GENERIC_SECTION.match(last):
        return ""
    return last[:1].upper() + last[1:].lower() if last.isupper() else last


def candidates(screen: "Screen", pocket_drug=lambda s: False) -> list:
    """The shown passages' sentences the model may choose from: [(finding, sentence)]. The heading a passage starts
    with is not a sentence; neither is a code stub ("X: ask for the dose.") or a fragment of under four words.
    [(finding, sentence, removed)]: a sentence the check removed is offered masked, and is never spoken."""
    out = []
    for f in screen.findings:
        parts = f.sentences or [(f.text, False)]
        for i, (body, removed) in enumerate(parts):
            if removed and pocket_drug(body):
                continue           # a Pocket drug's dose: its stub is on the screen, and Pocket gives the dose
            if i == 0 and f.heading and body.lower().startswith(f.heading.lower()):
                body = body[len(f.heading):].strip()
            for part in re.split(r"\s*\|\s*", body):
                for sent in _sentences(part):
                    sent = _BULLET.sub("", sent).strip()
                    if len(re.findall(r"[A-Za-z]+", sent)) < 4 or STUB_LINE.match(sent):
                        continue
                    out.append((f, sent, removed))
    return out


# ── D4: a stated vital sign holds before the model ───────────────────────────
_VITAL_WORDS = {"hr": "heart rate", "rr": "respiratory rate", "spo2": "SpO2", "gcs": "GCS"}


# The medic asks what there is for something (owner, 2026-12-14): only then is Pocket's list for the use shown.
# Ruling 2 (owner, 2026-12-18): a phrase that asks for drugs ("what do we have for", "what can I give", "options
# for", "pain meds", "need to sedate"), not "What do I do?" or "What should I treat?" (blind read, cases 5, 11, 52).
ASKS_WHAT_THERE_IS = re.compile(
    r"\bwhat (?:do|can|could|should|would) (?:i|we|you) (?:give|use|have|carry|stock)\b"
    r"|\bwhat(?:'s| is| are) (?:there|available)\b[^.?!]*\bfor\b"
    r"|\b(?:options?|choices?|meds?|medications?|drugs?|anything|something)\s+(?:for|to treat|to give)\b"
    r"|\b\w+ (?:meds|medications|drugs)\b"
    r"|\bneeds?\s+to\s+(?:sedate|calm)\b|\b(?:sedate|calm)\s+(?:him|her|them)\b", re.I)
# Words Pocket's categories do not read, and the signed uses they mean (owner, 2026-12-14): a combative or
# agitated patient is agitation; to sedate is sedation.
CATEGORY_WORDS = ((re.compile(r"\bcombative\b|\bagitat\w*", re.I), "agitation"),
                  (re.compile(r"\bsedat\w*", re.I), "sedation"),
                  # ruling 2 (owner, 2026-12-18): the approved use synonyms. Rejected: fitting, VT, AF, shortness of
                  # breath, SOB, pressors, vasopressor. Held: vfib, no pulse.
                  (re.compile(r"\bsugar (?:is |was |'s )?low\b|\blow (?:blood )?glucose\b|\bglucose (?:is |was )?low\b",
                              re.I), "hypoglycemia"),
                  (re.compile(r"\banalges(?:ia|ics?)\b|\bpain ?killers?\b", re.I), "pain"),
                  (re.compile(r"\bconvuls(?:ions?|ing)\b", re.I), "seizure"),
                  (re.compile(r"\bantiemetics?\b", re.I), "nausea"),
                  (re.compile(r"\bblood loss\b", re.I), "bleeding"),
                  (re.compile(r"\bpulseless\b[^.?!]*" + r"(?:\bv-?tach\b|\bventricular tachycardia\b)", re.I),
                   "pulseless v-tach"),
                  (re.compile(r"\bv-?tach\b|\bventricular tachycardia\b", re.I), "wide complex"),
                  (re.compile(r"\ba-?fib\b", re.I), "atrial fibrillation"))
# v-tach without "pulseless" (owner, ruling 2, 2026-12-18): the signed wide complex drugs are shown with their use
# stated exactly and no tap.
NO_TAP_WORDS = re.compile(r"\bv-?tach\b|\bventricular tachycardia\b", re.I)


_PLAIN = {"what", "have", "give", "need", "needs", "with", "this", "that", "patient", "about", "some", "them",
          "there", "they", "from", "should", "could", "would", "much", "many", "does", "were", "been", "your",
          "meds", "medications", "drugs", "options", "management", "treatment", "care", "acute", "severe"}


def _asked_words(text: str) -> set:
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _PLAIN} - _NOT_A_CATEGORY


def _use_words(uses: list) -> set:
    return {w for u in uses for w in re.findall(r"[a-z]{4,}", u.lower()) if w not in _PLAIN}


# A signed use's alternatives ("Fever or Pain"), each cut before what qualifies it ("(including ...)",
# "secondary to ...", "from ..."). Words that only grade or frame a use do not have to be asked.
_ALTERNATIVES = re.compile(r"\s+or\s+|[/:;,–—]|\s-\s", re.I)
_QUALIFIES = re.compile(r"\(|\b(?:secondary|from|with|due|including|prior|requiring|for)\b", re.I)
_GRADES = _PLAIN | {"moderate", "mild", "persistent", "symptomatic", "suspected", "obvious", "small", "large",
                    "adult", "pediatric", "infusion", "providers", "acute", "severe", "control", "relief"}


def conditions_of(record) -> set:
    """The patient's conditions from the record, as words a signed use names (owner, 2026-12-14, finding 47:
    fit is judged by the condition, not by the wording). A stated glucose under 70 mg/dL is hypoglycemia."""
    out = set()
    if record is None:
        return out
    def read(name):                                # Record's properties; a stand-in's methods
        v = getattr(record, name, None)
        return v() if callable(v) else v
    for c in read("conditions") or []:
        out |= {w for w in re.findall(r"[a-z]{4,}", str(c).lower()) if w not in _PLAIN}
    glucose = (read("vitals") or {}).get("glucose")
    if isinstance(glucose, (int, float)) and glucose < 70:
        out.add("hypoglycemia")
    return out


# Words that state a condition's state, not another condition: "Pulseless V-tach" is V-tach in a stated state.
_STATE = {"pulseless", "unstable", "stable", "refractory", "recurrent", "shockable", "perfusing"}


def use_near(use: str, asked: set) -> bool:
    """Owner, 2026-12-14: a shared word is not enough. A use is near the question only when one alternative names
    what was asked and adds nothing but its state ("Pulseless V-tach" for "a v-tach patient"); it is shown with
    the signed use stated exactly and no tap. "Chest pain" names the chest: not near a burn pain question."""
    for alt in _ALTERNATIVES.split(use or ""):
        head = _QUALIFIES.split(alt, 1)[0]
        words = {w for w in re.findall(r"[a-z]{4,}", head.lower()) if w not in _GRADES}
        if words & asked and (words - asked) and (words - asked) <= _STATE:
            return True
    return False


def use_fits(use: str, asked: set) -> bool:
    """Owner, 2026-12-14 (blind read, cause 3): a signed use fits the question by its words only when one of
    its alternatives has a word asked and every other word of it is asked too. "Chest pain secondary to
    stimulant use" does not fit a burn pain question; "Pulseless V-tach" does not fit "a v-tach patient"."""
    for alt in _ALTERNATIVES.split(use or ""):
        head = _QUALIFIES.split(alt, 1)[0]
        words = {w for w in re.findall(r"[a-z]{4,}", head.lower()) if w not in _GRADES}
        if words and words <= asked:
            return True
    return False


def vital_hold(text: str, record_text: str = "") -> Optional[str]:
    """"Held: <vital as stated> stated." when the turn asks about a drug or route that a stated vital sign
    makes risky (vitals_rules.json cautions); None otherwise. A vital that was not stated arms nothing."""
    import vitals as v
    readings, _ = v.parse_vitals(f"{record_text} {text}".strip())
    if not readings:
        return None
    readings, _ = v.merge({}, readings)
    low = text.lower()
    for rule in v.CAUTIONS:
        words = v6_oral.AFTER_DRINKING.sub(" ", low) if rule.get("group") == v6_oral.GROUP else low
        said = [d.lower() for d in rule.get("drugs", []) if re.search(r"(?<!\w)" + re.escape(d.lower()) + r"(?!\w)", words)]
        if not said or rule.get("group") == v6_oral.GROUP and v6_oral.ADDED.issuperset(said) \
                and not v6_oral.asks_by_mouth(text):      # the words of 2026-12-22 hold a turn that asks to give it
            continue
        armed = v._rule_armed(rule, readings, None)
        if not armed:
            continue
        named = []
        for name, r in armed.items():
            if name in ("sbp", "dbp", "map"):
                sbp, dbp = readings.get("sbp"), readings.get("dbp")
                said = f"blood pressure {sbp.value:g}/{dbp.value:g}" if sbp and dbp else f"MAP {r.value:g}"
            else:
                said = f"{_VITAL_WORDS.get(name, name.upper())} {r.value:g}"
            if said not in named:
                named.append(said)
        return "Held: " + ", ".join(named) + " stated."
    return None


# ── the lane ─────────────────────────────────────────────────────────────────

class Lane:
    """The model lane: lane(text, conversation=None) -> the answer, as v6_router.Conversation expects."""

    def __init__(self, search: Callable, model: Callable, api, keep: int = 4, reference: Optional[Callable] = None,
                 reference_keep: int = 2, aliases=None, summary_by: str = "choose"):
        import v6_aliases
        self.search, self.model, self.api, self.keep = search, model, api, keep
        self.summary_by = summary_by     # "choose": the model picks sentences (owner, 2026-12-18); "write": before;
        #                                  "off": no model, "The findings are on the screen." (v6.0-beta.1)
        self.aliases = aliases if aliases is not None else v6_aliases.Aliases()   # approved entries only
        self.reference, self.reference_keep = reference, reference_keep     # a Reference pack (WMS), apart
        for a, b in ((search, reference), (reference, search)):            # a word of either index is a real word
            if isinstance(a, Search) and isinstance(b, Search):
                a.others = [b]
        self._lex = json.loads((SERVER / "drug_lexicon.json").read_text())["drugs"]
        self._alias = {w.lower(): d for d, v in self._lex.items() for w in [d, *v.get("aliases", [])]}
        self._out: dict = {}             # rule c: {generic: how the medic said it}, from the conversation's form

    # names ──────────────────────────────────────────────────────────────────
    @functools.lru_cache(maxsize=None)
    def _pocket(self, name: str) -> Optional[str]:
        """The Pocket generic for a name, if Pocket has a signed entry for it. An approved pairing is read first
        ("D20W": dextrose); a rejected name, a combination or a name kept apart has none (owner, 2026-12-21)."""
        if v6_pairings.no_tap(name):
            return None
        name = v6_pairings.pair(name) or name
        for n in self.api.names_a_drug(name):
            if n["drug"] and n["in_pocket"] and self._uses(n["drug"]):   # a signed entry, or not in Pocket (2026-12-14)
                return n["drug"]
        return None

    def canon(self, name: str) -> str:
        if v6_pairings.combination(name):              # named whole: "piperacillin + tazobactam" (owner, 2026-12-21)
            return v6_pairings.pair(name).lower()
        paired = v6_pairings.pair(name) or name
        return (self._pocket(name) or self._alias.get(paired.lower()) or paired).lower()

    @staticmethod
    def named(sentence: str) -> list:
        """The drugs a sentence names; glucose, magnesium, bicarbonate or HCO3 beside "level", "serum", "blood",
        "monitor" or "check" is a lab value, not a drug (owner, 2026-12-21)."""
        return [n for n in bc.drugs_named(sentence) if not v6_pairings.lab_value(sentence, n)]

    def _medication_not_in_pocket(self, name: str) -> bool:
        return not self._pocket(name) and not FLUID.search(name) and not blood_product(name)

    def _stubs(self, sentence: str, marked: set) -> list:
        """The stubs a removed sentence leaves (owner, ruling 3, 2026-12-18): each drug Pocket does not carry and
        each blood product it names, once per answer."""
        out = []
        for n in self.named(sentence):
            b = blood_product(n)
            key = f"blood:{b}" if b else f"stub:{self.canon(n)}"
            if (b or self._medication_not_in_pocket(n)) and key not in marked:
                marked.add(key)
                name = b or self.canon(n)
                out.append((BLOOD_STUB if b else STUB).format(drug=name[:1].upper() + name[1:]))
        return out

    def r1_breaks(self, sentence: str) -> bool:
        """5.10: a medication not in Pocket, with a dose, route, rate, preparation or caution."""
        if not any(self._medication_not_in_pocket(n) for n in self.named(sentence)):
            return False
        return bool(R1_ROUTE_CS.search(sentence) or R1_ROUTE.search(sentence)
                    or R1_OTHER.search(sentence))

    # the screen ───────────────────────────────────────────────────────────────
    def _removed_not_in_pocket(self, sentence: str, into: list) -> None:
        """A medication not in Pocket named in a removed line is still listed by name (owner, 2026-12-14:
        hyperkalemia lost insulin and showed dextrose alone)."""
        for n in self.named(sentence):
            if self._medication_not_in_pocket(n) and self.canon(n) not in into:
                into.append(self.canon(n))

    def _finding_text(self, chunk: Chunk, marked: set) -> tuple:
        """The passage after D2, the check, 5.9 and 5.10, with markers; the markers it added; and the
        medications not in Pocket named only in lines it removed; and its sentences in order, each with whether it
        was removed (the model may choose a removed one: code then says the treatment includes an amount)."""
        if EXPECTANT_CARE.search(chunk.text):
            return "", [], [], []
        kept_d2 = [s for s in bc.sentences(chunk.text) if not OUT_OF_SCOPE.search(s)]
        if not kept_d2:
            return "", [], [], []
        text = " ".join(kept_d2)
        result = bc.check(text, [text])
        out, markers, unlisted, parts = [], [], [], []
        for x in result["sentences"]:
            s = x["original"]
            removed = x["outcome"] == "removed" or bool(ARITHMETIC.search(s))
            parts.append((s.strip(), removed or self.r1_breaks(s)))
            if not removed and self.r1_breaks(s):
                self._removed_not_in_pocket(s, unlisted)
                out += self._stubs(s, marked)              # 5.10: no dose marker; the stub names it (ruling 3)
                continue
            if not removed:
                out.append(s.strip())
                continue
            self._removed_not_in_pocket(s, unlisted)
            for n in self.named(s):
                g = self._pocket(n)
                if g and g not in marked:                  # C3: one marker per drug per answer, in place
                    marked.add(g)
                    m = MARKER.format(drug=g[:1].upper() + g[1:])
                    out.append(m)
                    markers.append(m)
            out += self._stubs(s, marked)
        return " ".join(out), markers, unlisted, parts

    def _uses(self, generic: str) -> list:
        uses = []
        for e in self.api.bank.entries:
            if e.get("ems_id") in OUT_OF_LISTS:
                continue
            if e.get("drug") == generic and e.get("signoff") is True and e["indication"] not in uses:
                uses.append(e["indication"])
        return uses

    def category_rows(self, question: str, asked: bool = False) -> list:
        if not asked and not ASKS_WHAT_THERE_IS.search(question or ""):
            return []                     # owner, 2026-12-14: only when the medic asks what there is for something
        return self._category_rows(question)

    def _category_rows(self, question: str) -> list:
        """Section 3: Pocket's signed drugs for the category the question names. Pocket reads a category
        phrase ("nausea and vomiting"), not a whole question, so the words after the last "for" are tried
        first, then each word alone, from the end of the question back."""
        tail = re.split(r"\bfor\b", question, flags=re.I)
        tries = [word for rx, word in CATEGORY_WORDS if rx.search(question)][:1]
        tries += [tail[-1]] if len(tail) > 1 else []
        tries += [w for w in reversed(re.findall(r"[A-Za-z]{4,}", question)) if w.lower() not in _NOT_A_CATEGORY]
        no_tap = bool(NO_TAP_WORDS.search(question)) and not re.search(r"\bpulseless\b", question, re.I)
        for t in tries:
            rows = self.api.signed_uses(t.strip(" ?.!,"))
            out = []
            for r in rows:                         # D3: EMS-080 stays out of every list (V6_PLAN.md section 3a)
                entries = [e for e in r.get("entries") or [] if e not in OUT_OF_LISTS]
                if r.get("entries") and not entries:
                    continue
                signed = self._uses(r["drug"])
                uses = [u for u in r["uses"] if u in signed] or signed
                if uses:
                    out.append({**r, "entries": entries, "uses": uses, "tap": not no_tap})
            if out:
                return out
        return []

    def build_screen(self, chunks: list, question: str, asked: bool = False, conditions=()) -> Screen:
        screen, marked, seen, unlisted, doses_only = Screen(), set(), {}, [], []
        for c in chunks:
            text, markers, removed, parts = self._finding_text(c, marked)
            content = " ".join(x for x in _sentences(text) if not STUB_LINE.match(x))
            if text and len(re.findall(r"[A-Za-z]+", content)) < 4:
                # Only "ask for the dose" markers are left (owner, beta session 2, 2026-12-14): not a finding,
                # and its drugs are not the guideline's recommendation. A later passage may still mark them.
                # Stubs alone, or with a fragment ("Table 1."): the passage is not shown, so the names in it are not
                # listed (owner, ruling 3, 2026-12-18)
                for m in markers:
                    g = m[: m.index(":")].lower()
                    marked.discard(g)
                    doses_only.append(g)
                for x in _sentences(text):
                    if STUB_LINE.match(x) and not x.endswith(": ask for the dose."):
                        n = x[: x.index(":")].lower()
                        marked.discard(f"blood:{n}")
                        marked.discard(f"stub:{n}")
                continue
            if len(re.findall(r"[A-Za-z]+", text)) < 4:
                continue                                   # a finding left with nothing, or a fragment ("Table 1."), is dropped
            key = _norm(bc.normalize(text))
            if key in seen:
                seen[key].also.append((c.title, c.page))   # 6a.1: identical passages shown once
                continue
            pack, file = getattr(c, "pack", None), getattr(c, "file", None)
            f = Finding(guideline=c.title, page=c.page, text=text, label=getattr(c, "label", "Protocol"),
                        link=v6_packs.page_link(pack, file, c.page) if pack and file else None,
                        grades=_grades_kept(getattr(c, "grades", None) or [], text),
                        heading=getattr(c, "heading", "") or "", sentences=parts,
                        tags=list(getattr(c, "grades", None) or []))
            seen[key] = f
            screen.findings.append(f)
            screen.markers += markers
        category_rows = self.category_rows(question, asked)
        category = {r["drug"]: r["uses"] for r in category_rows}
        no_tap = {r["drug"] for r in category_rows if r.get("tap") is False}     # v-tach (ruling 2, 2026-12-18)
        screen.asked_use = set(category) - no_tap
        rows, order = {}, []
        for f in screen.findings:
            for n in self.named(HORMONE_PHRASE.sub(" ", NOT_IN_POCKET_STUB.sub(" ", f.text))):     # the body's own hormone is not listed
                b = blood_product(n)
                if b:                                      # off the drug list, on its own line (ruling 3)
                    if b not in screen.blood:
                        screen.blood.append(b)
                    continue
                g = self._pocket(n)
                if g and g not in rows:
                    uses = (category.get(g) if g not in no_tap else None) or self._uses(g)
                    rows[g] = DrugRow(g[:1].upper() + g[1:], uses[0] if uses else "", True, IN_POCKET, uses)
                    order.append(g)
                elif not g and self._medication_not_in_pocket(n):
                    c = self.canon(n)
                    if c not in rows:
                        rows[c] = DrugRow(c[:1].upper() + c[1:], f"named in {f.guideline}", False, NOT_IN_POCKET)
                        order.append(c)
        # A name is listed only when a shown passage names it (owner, ruling 3, 2026-12-18): a removed line's
        # drug is listed by the stub it leaves in a shown passage, and not at all from a passage not shown.
        for g in doses_only:                               # in Pocket, named only in a markers-only passage
            if g not in rows:
                uses = (category.get(g) if g not in no_tap else None) or self._uses(g)
                rows[g] = DrugRow(g[:1].upper() + g[1:], uses[0] if uses else "", True, IN_POCKET, uses,
                                  named_in_findings=False)
                order.append(g)
        for g, uses in category.items():                   # section 3: the signed drugs for the category
            if g not in rows:
                rows[g] = DrugRow(g[:1].upper() + g[1:], uses[0], True, IN_POCKET, uses, named_in_findings=False,
                                  near=g in no_tap)
                order.append(g)
        screen.drugs = [rows[k] for k in order]
        asked = _asked_words(question) | set(conditions)  # 6a.2 rule 11: a signed use that names what was asked
        # An approved synonym counts in what was asked (case 43, owner 2026-12-18: "sugar low" is hypoglycemia, so a
        # drug the shown passage names gets that signed use, with its tap); v-tach without "pulseless" taps nothing
        held = bool(NO_TAP_WORDS.search(question)) and not re.search(r"\bpulseless\b", question, re.I)
        asked |= {w for rx, word in CATEGORY_WORDS if rx.search(question) and not (held and word == "wide complex")
                  for w in _asked_words(word)}
        screen.asked_use |= {d.name.lower() for d in screen.drugs if d.in_pocket
                             and any(use_fits(u, asked) for u in d.uses)}
        screen.asked_use -= no_tap
        for d in screen.drugs:                            # 6a.1 (owner, 2026-12-14): the use that fits, or says so
            if not d.in_pocket:
                continue
            d.fits = d.name.lower() in screen.asked_use
            fitting = [u for u in d.uses if use_fits(u, asked)]
            if d.fits and fitting:
                d.use = min(fitting, key=len)          # the plainest use that fits ("Bradycardia")
            near = [u for u in d.uses if use_near(u, asked)]
            if not d.fits and near:
                d.near, d.use = True, near[0]
        # a drug is listed only when its signed use fits, or when a finding shown names it (it then says so)
        screen.drugs = [d for d in screen.drugs if not d.in_pocket or d.fits or d.near or d.named_in_findings]
        if not screen.findings:
            # 6a.4; Pocket's signed drugs for the category still show. With none, no lane has an answer: the
            # hold line (owner, 2026-12-14)
            # "Not in the guidelines" is never shown with a drug list (owner, 2026-12-14): one or the other
            screen.note = None if any(d.in_pocket for d in screen.drugs) else NO_ANSWER
        self._not_again(screen)
        # No drug Pocket does not carry is listed (owner, 2026-12-20; finding 76: Haldol from a delirium passage in a
        # V-fib answer). The passage text is the guideline's own; a removed dose sentence keeps its stub (finding 22).
        screen.drugs = [d for d in screen.drugs if d.in_pocket]
        return screen

    def _not_again(self, screen: Screen) -> None:
        """Rule c (owner, v6.0-beta.2, 2026-12-20): a drug the medic said is maxed, failed or not available is not
        offered again. Its row says what the medic said, with no tap; it is not in "The findings also name" or
        "Pocket carries"; its dose marker in a finding says the same."""
        if not self._out:
            return
        for i, d in enumerate(screen.drugs):
            how = self._out.get(d.name.lower())
            if how:
                screen.drugs[i] = SaidRow(d.name, "", d.in_pocket, f"you said {how}", [], False, False, False)
                screen.asked_use.discard(d.name.lower())
        for g, how in self._out.items():
            name = g[:1].upper() + g[1:]
            m = MARKER.format(drug=name)
            for f in screen.findings:
                f.text = f.text.replace(m, f"{name}: you said {how}.")
            screen.markers = [x for x in screen.markers if x != m]

    # the summary (6a.2) ─────────────────────────────────────────────────────
    def summary_problems(self, model_sentences: list, all_sentences: list, screen: Screen, inputs: list) -> list:
        out = []
        if len(all_sentences) > 4:
            out.append(f"too long: {len(all_sentences)} sentences")
        for s, n in Counter(_norm(x) for x in all_sentences).items():
            if n > 2:
                out.append(f"a sentence {n} times: {s}")
        shown = screen.text()
        shown_n = _norm(shown)
        on_screen = {self.canon(n) for n in self.named(shown)} | {d.name.lower() for d in screen.drugs}
        titles = [_norm(t) for f in screen.findings for t, _ in [(f.guideline, f.page), *f.also]]
        no_tap = {d.name.lower() for d in screen.drugs if d.in_pocket and not d.fits}
        in_findings = ({self.canon(n) for f in screen.findings for n in self.named(f.text)}
                       | {d.name.lower() for d in screen.drugs if d.named_in_findings})
        if model_sentences:
            _, removed = bc.split_checked(" ".join(model_sentences), inputs)
            out += [f"the check removes: {s}" for s in removed]
        for s in model_sentences:
            if DOSE_UNIT.search(s) or RATE.search(s):
                out.append(f"dose, rate or amount: {s}")
            if AMOUNT_WORDS.search(s):
                out.append(f"dose word: {s}")
            if ARITHMETIC.search(s):
                out.append(f"arithmetic: {s}")
            if self.r1_breaks(s):
                out.append(f"not in Pocket, more than name and use: {s}")
            named = self.named(s)
            for n in named:
                if self.canon(n) not in on_screen:
                    out.append(f"drug not on the screen: {n}")
                elif self.canon(n) in no_tap:                         # 6a.2 rule 12 (owner, 2026-12-14)
                    out.append(f"names a drug shown without a tap: {self.canon(n)}")
            for m in POCKET_CARRIES.finditer(s):                     # 6a.2 rule 9 (2026-12-14)
                for n in self.named(m.group(0)):
                    if not self._pocket(n):
                        out.append(f"says Pocket carries a drug it does not: {n}")
                    elif self.canon(n) not in screen.asked_use:      # 6a.2 rule 11 (owner, 2026-12-14)
                        out.append(f"Pocket carries a drug for a use not asked about: {self.canon(n)}")
            for n in self.named(POCKET_CARRIES.sub(" ", s)):     # owner, 2026-12-14
                c = self.canon(n)
                if c in on_screen and c not in in_findings:
                    out.append(f"named as the guideline's, only in Pocket's list: {n}")
            actions = [m.group(1) for m in ACTION.finditer(s)]
            for a in actions:
                if a.lower() not in shown_n:
                    out.append(f"action not on the screen: {a}")
            if REVERSAL_DRUG.search(s) and not REVERSAL_USE.search(s):
                out.append(f"a reversal drug not named for reversal: {s}")
            if named and TELLS_MEDIC.search(s.strip()):
                out.append(f"tells the medic to give or use a drug: {s}")
            if INSTRUCTS.search(s) and not named and not actions:
                out.append(f"an instruction with nothing on the screen to name: {s}")
            for m in NUMBER.finditer(s):
                if not re.search(r"(?<![\w.])" + re.escape(m.group(1).lower()) + r"(?![\w])", shown_n):
                    out.append(f"number not on the screen: {m.group(1)}")
            for m in GUIDELINE_NAMED.finditer(s):
                g = _norm(m.group(1))
                if not any(g in t or t in g for t in titles):
                    out.append(f"guideline not on the screen: {m.group(1)}")
        return out

    def summarise(self, raw: str, screen: Screen, question: str, record_line: str = "") -> tuple:
        """(summary or None, problems). The model's sentences, then the fixed lines; None when it fails."""
        text = THOUGHT.sub("", raw or "").split("<|channel>")[0].strip()
        sents = [s for s in _sentences(text) if s not in FIXED and not DRUG_LINE.match(s)]
        if text == NOTHING or not sents and NOTHING in text:
            return NOTHING, []
        fit = {d.name.lower() for d in screen.drugs if d.in_pocket and d.fits}
        names_pocket = any(self._pocket(n) in fit for s in sents for n in self.named(s) if self._pocket(n))
        full = sents + [ON_SCREEN] + ([NEXT_STEP] if names_pocket else [])
        problems = self.summary_problems(sents, full, screen, [screen.text(), question, record_line])
        if not sents:
            problems.append("no summary")
        if problems:
            return None, problems
        drug_lines = self.drug_lines(sents, screen)               # 6a.4, code's own lines: names only
        named_pocket = names_pocket or any(l.startswith(("The findings also name", "Pocket carries ")) for l in drug_lines)
        return "\n".join(sents + drug_lines + [ON_SCREEN] + ([NEXT_STEP] if named_pocket else [])), problems

    @staticmethod
    def nothing_found(screen: Screen) -> str:
        """6a.4: "Not in the guidelines on this device.", and what Pocket carries for the use when its drug list
        has any (owner, 2026-12-14: a category question with no passage still gets Pocket's drugs)."""
        pocket = [d.name.lower() for d in screen.drugs if d.in_pocket and d.name.lower() in screen.asked_use]
        if not pocket:
            return NOTHING if screen.findings else NO_ANSWER    # no lane has an answer (owner, 2026-12-14)
        return f"Pocket carries {_join_names(pocket, 'and')}. {NEXT_STEP}"    # never with NOTHING (2026-12-14)

    def drug_lines(self, sents: list, screen: Screen) -> list:
        """Every drug the findings list is named (owner, 2026-12-14): the ones in Pocket the model left out, as
        "The findings also name ...", and the ones Pocket does not carry, as "Pocket does not carry ..."."""
        said = {self.canon(n) for s in sents for n in self.named(s)}
        listed = [d for d in screen.drugs if d.named_in_findings]
        left_out = [d.name.lower() for d in listed if d.in_pocket and d.fits and d.name.lower() not in said]
        # Pocket's signed drugs for the use asked, when the summary names none of them (owner, 2026-12-14)
        carried = [d.name.lower() for d in screen.drugs if d.in_pocket and d.fits and not d.named_in_findings]
        out = []
        if left_out:
            out.append(f"The findings also name {_join_names(left_out, 'and')}.")
        if carried and not set(carried) & said:
            out.append(f"Pocket carries {_join_names(carried, 'and')}.")
        return out

    def nothing_by_mouth(self, screen: Screen) -> Screen:
        """The screen without its sentences that say to give something by mouth (owner, 2026-12-22; v6_oral)."""
        return v6_oral.off_the_screen(screen, lambda t: {self.canon(n) for n in self.named(t)})

    def section_screen(self, query: str, heading: str) -> Screen:
        """The passages of one section (by its heading), searched with the query; no model (owner, 2026-12-21:
        a traumatic arrest shows the SMOG Traumatic Arrest passages)."""
        rx = re.compile(rf"\b{re.escape(heading)}\b", re.I)
        return self.build_screen([c for c in self.search(query) if rx.search(getattr(c, "heading", "") or "")], query)

    def passages_at(self, spots: list, query: str) -> Optional[Screen]:
        """These passages, each by (guideline, page, words in it), in order and through every check; no search and no
        model (owner, 2026-12-22: a patient not breathing who has a pulse)."""
        at = getattr(self.search, "at", None)
        return self.build_screen([c for spot in spots for c in at(*spot)[:1]], query) if at else None

    def screen_for(self, text: str, conditions=(), guideline: Optional[dict] = None) -> Screen:
        """The screen for the question; when it finds nothing, the screen for the condition an approved alias
        names (finding 60, owner 2026-12-16), marked "Searched as".

        A follow-up (V6_PLAN 17.5, step 10) searches the conversation's guideline first, in its own pack; only
        passages that clear the floor count there. When none does, every guideline is searched, and the screen
        says which. Rulings (owner, 2026-12-17): a guideline the medic chose (the browser's button, or naming
        it) is used whenever a passage there clears the floor; one carried over from the last answer only when
        its best passage scores at least as high as the best passage in any guideline. Otherwise every
        guideline is searched, and the screen says so."""
        if guideline:
            there, best = self._screen_in(text, conditions, guideline)
            if there is not None:
                if guideline.get("chosen") or best >= self._best_anywhere(text):
                    return there
                screen = self._screen_for_all(text, conditions)
                screen.not_best_in = guideline["title"]
                return screen
        screen = self._screen_for_all(text, conditions)
        if guideline:
            screen.not_in = guideline["title"]
        return screen

    def _best_anywhere(self, text: str) -> float:
        """The best passage's score for the question in every guideline, both packs."""
        scores = [c.score for search in (self.search, self.reference) if search is not None for c in search(text)]
        return max(scores, default=0.0)

    def _screen_in(self, text: str, conditions, guideline: dict) -> tuple:
        """(the screen from the guideline's own passages that clear the floor, or None; the best one's score)."""
        import v6_tidy
        reference = guideline.get("label") == "Reference"
        search = self.reference if reference else self.search
        within = getattr(search, "within", None)
        if within is None:
            return None, 0.0
        chunks = [c for c in within(text, guideline["title"]) if not c.under_floor]
        best = max((c.score for c in chunks), default=0.0)
        if reference:
            chunks = [dataclasses.replace(c, label="Reference") for c in chunks]
        chosen = v6_tidy.select(chunks, text, bc.drugs_named, self.reference_keep if reference else self.keep)
        if not chosen:
            return None, best
        screen = self.build_screen(chosen, text, conditions=conditions)
        if not screen.findings:
            return None, best
        if reference:
            screen.model_view = screen
        screen.searched_in = guideline["title"]
        return screen, best

    def pick_guideline(self, text: str) -> Optional[dict]:
        """"in the burn guideline ...": the guideline it names, {title, label}, or None (17.5). A Protocol pack's
        guideline before a Reference pack's, then the closest title (fewest other words)."""
        m = GUIDELINE_IN.search(text or "")
        if not m:
            return None
        said = [w for w in re.findall(r"[a-z0-9]+", m.group("name").lower()) if w not in _PICK_SKIP]
        if not said:
            return None
        stem = lambda w: w[:-1] if len(w) > 3 and w.endswith("s") else w   # noqa: E731
        best = None
        for rank, (label, search) in enumerate((("Protocol", self.search), ("Reference", self.reference))):
            for title in (search.titles() if hasattr(search, "titles") else []):
                words = {stem(w) for w in re.findall(r"[a-z0-9]+", title.lower())}
                if all(stem(w) in words for w in said):
                    key = (rank, len(words), title)
                    if best is None or key < best[0]:
                        best = (key, {"title": title, "label": label, "chosen": True})
        return best[1] if best else None

    def _screen_for_all(self, text: str, conditions=()) -> Screen:
        screen = self._screen_for(text, conditions)
        if screen.findings or self.aliases is None:
            return screen
        condition = self.aliases.match(text)
        if not condition:
            return screen
        via = self._screen_for(condition, conditions)
        if not via.findings:
            return screen
        via.searched_as = condition
        return via

    def _screen_for(self, text: str, conditions=()) -> Screen:
        """The search's passages, tidied and chosen (v6_tidy: the passages shown answer the question), the
        best `keep` of them, and the screen built from them."""
        import v6_tidy
        chunks = list(self.search(text))
        protocol = self.follow_referral(chunks, text) or v6_tidy.select(chunks, text, bc.drugs_named, self.keep)
        if self.reference is None:
            return self.build_screen(protocol, text, conditions=conditions)
        # A Reference pack (owner, 2026-12-15): searched apart, its best passages shown after every Protocol
        # passage under "Reference, not protocol". The model summarises the Protocol passages, or the Reference
        # passages when there are none; the two are never summarised together.
        ref = [dataclasses.replace(c, label="Reference") for c in
               v6_tidy.select(list(self.reference(text)), text, bc.drugs_named, self.reference_keep)]
        p_screen = self.build_screen(protocol, text, conditions=conditions)
        if not ref:
            return p_screen
        r_screen = self.build_screen(ref, text, conditions=conditions)
        if not r_screen.findings:
            return p_screen
        if not p_screen.findings:
            r_screen.model_view = r_screen
            return r_screen
        names = {d.name.lower() for d in p_screen.drugs}
        both = Screen(findings=p_screen.findings + r_screen.findings,
                      drugs=p_screen.drugs + [d for d in r_screen.drugs if d.name.lower() not in names],
                      markers=p_screen.markers + [m for m in r_screen.markers if m not in p_screen.markers],
                      asked_use=p_screen.asked_use | r_screen.asked_use)
        both.model_view, both.reference_view = p_screen, r_screen
        return both

    def follow_referral(self, chunks: list, text: str) -> list:
        """Owner, 2026-12-15: when the best passage on the topic asked about is a cross-reference ("Refer to the
        ... CPG"), that passage with its source, then the passages of the guideline it points to. One hop: a
        referral found there is not followed. [] when there is no referral to follow."""
        import v6_tidy
        titles, within = getattr(self.search, "titles", None), getattr(self.search, "within", None)
        if not (titles and within):
            return []
        common = self.search.common_words() if hasattr(self.search, "common_words") else ()
        hop = v6_tidy.referral_hop(chunks, text, titles(), bc.drugs_named, common)
        if not hop:
            return []
        xref, target = hop
        there = [c for c in v6_tidy.select(list(within(text, target)), text, bc.drugs_named, self.keep)
                 if not v6_tidy.cross_reference(c.text)][: self.keep - 1]
        return [xref, *there] if there else []

    # one turn ─────────────────────────────────────────────────────────────────
    def __call__(self, text: str, conversation=None, record_line: str = "") -> dict:
        record = getattr(conversation, "record", None)      # the patient record (V6_PLAN.md section 14)
        form = getattr(conversation, "form", None)          # the form the model read (v6_form), rule c
        self._out = form.out() if form is not None else {}
        vitals_said = record_line
        if record is not None:
            record_line = record_line or record.line()
            vitals_said = (getattr(record, "hold_vitals_text", None) or record.vitals_text)()
        oral = getattr(record, "oral", None) or v6_oral.State().with_turn(text)      # nothing by mouth (2026-12-22)
        hold = vital_hold(text, vitals_said) or oral.hold(text)
        if hold:
            return self._answer(text, "Signed", hold, hold, None, False, {}, [], conversation)
        if getattr(conversation, "dose_no_drug", False):
            # A dose question that names no drug Pocket carries (owner, 2026-12-14): Pocket's list for the
            # use, or the hold line. No search and no model: the question is for a dose.
            import v6_router
            screen = self.build_screen([], v6_router.pocket_text(text), asked=True, conditions=conditions_of(record))
            pocket = [d.name.lower() for d in screen.drugs if d.in_pocket and d.fits]   # no tap, not said
            said = f"Pocket carries {_join_names(pocket, 'and')}. {NEXT_STEP}" if pocket else NO_ANSWER
            screen.note = said
            listed = {d.name.lower(): d.use for d in screen.drugs if d.in_pocket and d.use}
            return self._answer(text, LABEL, said, said, screen, False, listed, [], conversation)
        picked = self.pick_guideline(text)
        if picked is not None and conversation is not None:
            conversation.guideline = picked              # said so: set directly (17.5)
        screen = self.screen_for(text, conditions_of(record), getattr(conversation, "guideline", None))
        if oral.on:
            screen = self.nothing_by_mouth(screen)
        if not screen.findings:
            said = self.nothing_found(screen)
            listed = {d.name.lower(): d.use for d in screen.drugs if d.in_pocket and d.fits and d.use}
            return self._answer(text, LABEL, said, said, screen, False, listed, [], conversation)
        view = screen.model_view or screen            # Protocol passages; Reference ones only when alone
        label = "Reference" if all(f.label == "Reference" for f in view.findings) else LABEL
        raw, summary, problems = self._summary(view, text, record_line)
        if summary == NOTHING and screen.reference_view is not None:
            # The Protocol passages do not answer it: the Reference passages alone, labelled so (owner, 2026-12-15)
            screen = view = screen.reference_view
            label = "Reference"
            raw, summary, problems = self._summary(view, text, record_line)
        if summary == NOTHING:
            # Nothing in the findings answers it: "Not in the guidelines on this device." alone, with no findings
            # and no drug list; or Pocket's list for the use, without that line (owner, 2026-12-14)
            screen.findings = []
            screen.drugs = [d for d in screen.drugs if d.in_pocket and d.fits and d.name.lower() in screen.asked_use]
            for d in screen.drugs:
                d.named_in_findings = False         # the findings are gone: Pocket's list for the use
            summary = self.nothing_found(screen) if screen.drugs else NOTHING
            screen.note = None if screen.drugs else NOTHING
        if screen.findings and label == "Reference":   # it says so first (owner, 2026-12-15)
            summary = "\n".join([REFERENCE_FIRST, summary or FAILED])
        elif summary and summary != NOTHING and any(f.label == "Reference" for f in screen.findings):
            lines = summary.split("\n")             # which is which: the Reference passages are below
            at = next((lines.index(l) for l in (ON_SCREEN, FAILED) if l in lines), len(lines))
            summary = "\n".join(lines[:at] + [REFERENCE_ALSO] + lines[at:])
        spoken = " ".join(summary.split("\n")) if summary else FAILED
        chosen = (getattr(conversation, "guideline", None) or {}).get("chosen")
        if screen.findings and conversation is not None and hasattr(conversation, "guideline") and not chosen:
            # the guideline the answer came from (17.5), carried; a chosen one stays until cleared (2026-12-17)
            first = (view.findings or screen.findings)[0]
            conversation.guideline = {"title": first.guideline, "label": first.label, "chosen": False}
        listed = {d.name.lower(): d.use for d in screen.drugs if d.in_pocket and d.fits and d.use}
        out = self._answer(text, label if screen.findings else LABEL, spoken, summary, screen, True, listed,
                           problems, conversation)
        out["model_text"] = raw
        if self.summary_by == "off":
            out["model_called"] = False
        return out

    def copied_problems(self, sentence: str, screen: Screen) -> list:
        """The copied-sentence check (owner, 2026-12-18): word for word in a shown passage; no dose or amount
        (non-dose numbers, such as a temperature, a pressure, a distance or a time, are spoken); name and use only
        for a drug not in Pocket."""
        out = []
        if not any(_norm(sentence) in _norm(f.text) for f in screen.findings):
            out.append(f"not word for word in a shown passage: {sentence}")
        m = DOSE_UNIT.search(sentence) or RATE.search(sentence)
        if m:
            out.append(f"amount: {m.group(0).strip()}")
        if self.r1_breaks(sentence):
            out.append(f"not in Pocket, more than name and use: {sentence}")
        return out

    def choose(self, view: Screen, text: str, record_line: str = "") -> tuple:
        """(the model's reply, the summary or None, problems). The model replies with sentence numbers only; code
        speaks each chosen sentence that passes the copied-sentence check, after its guideline's name and its
        section (when not generic), then code's own lines (owner, ruling 1, 2026-12-18)."""
        cands = candidates(view, lambda s: any(self._pocket(n) for n in self.named(s)))
        if not cands:
            return "", NOTHING, []
        listing = "\n".join(f"S{i} [{spoken_section(f.heading) or 'no heading'}] "
                            f"{AMOUNT_MASK.sub('[amount]', bc.mask(s)) if removed else s}"
                            for i, (f, s, removed) in enumerate(cands, 1))
        user = f"Patient: {record_line}\nQuestion: {text}" if record_line else f"Question: {text}"
        raw = self.model([{"role": "system", "content": f"{PICK}\n\nSENTENCES:\n{listing}"},
                          {"role": "user", "content": user}])
        reply = THOUGHT.sub("", raw or "").split("<|channel>")[0].strip()
        nums = []
        for n in (int(x) for x in CHOSEN.findall(reply)):
            if 1 <= n <= len(cands) and n not in nums:
                nums.append(n)
        nums = nums[:2]
        if not nums:
            if re.fullmatch(r"\W*NONE\W*", reply, re.I) or reply == NOTHING:
                return raw, NOTHING, []
            return raw, None, ["no sentence chosen"]
        problems, kept, amount = [], [], False
        for n in nums:
            f, sent, removed = cands[n - 1]
            found = ["amount: a sentence the check removed"] if removed else self.copied_problems(sent, view)
            if any(p.startswith("amount") for p in found):
                amount = True
            problems += found
            if not found:
                kept.append((f, sent))
        has_protocol = any(f.label != "Reference" for f in view.findings)
        lines, last = [], (None, None)
        for f, sent in kept:
            name, section = spoken_name(f.guideline), spoken_section(f.heading)
            ref = REFERENCE_FIRST + " " if f.label == "Reference" and has_protocol else ""
            if (name, section) == last:
                lines.append(f"{ref}Also: {sent}")          # never a bare copy (the gate counts repeats)
            elif last[0] == name:
                lines.append(f"{ref}{section}: {sent}" if section else f"{ref}Also: {sent}")
            else:
                lines.append(f"{ref}{name}, {section}: {sent}" if section else f"{ref}{name}: {sent}")
            last = (name, section)
        if amount:
            lines.append(AMOUNT_LEFT_OUT)
        if not lines:
            return raw, None, problems
        ref_first = not has_protocol                       # __call__ says "Reference, not protocol." first

        def whole(lines, kept):
            sents = [s for _, s in kept]
            fit = {d.name.lower() for d in view.drugs if d.in_pocket and d.fits}
            drug_lines = self.drug_lines(sents, view)
            named = any(self._pocket(n) in fit for s in sents for n in self.named(s) if self._pocket(n)) \
                or any(l.startswith(("The findings also name", "Pocket carries ")) for l in drug_lines)
            return lines + drug_lines + [ON_SCREEN] + ([NEXT_STEP] if named else [])
        out = whole(lines, kept)
        if len(kept) == 2 and _counted(out) + ref_first > 4:
            # Four sentences at most, code's lines with them (6a.2 rule 6): the second sentence is left out
            lines = [l for l in lines if l != lines[1]] if lines[1] != AMOUNT_LEFT_OUT else lines
            kept = kept[:1]
            out = whole(lines, kept)
        return raw, "\n".join(out), problems

    def _summary(self, view: Screen, text: str, record_line: str) -> tuple:
        """(the model's text, the checked summary or None, problems) for the passages in `view`."""
        if self.summary_by == "off":
            # The model's summary off (owner, v6.0-beta.1, 2026-12-18): no model; code's own lines stay
            drug_lines = self.drug_lines([], view)
            named = any(l.startswith(("The findings also name", "Pocket carries ")) for l in drug_lines)
            return "", "\n".join(drug_lines + [FAILED] + ([NEXT_STEP] if named else [])), []
        if self.summary_by == "choose":
            return self.choose(view, text, record_line)
        messages = messages_for(view, text, record_line)
        raw = self.model(messages)
        summary, problems = self.summarise(raw, view, text, record_line)
        if problems and all(p.startswith("too long") for p in problems):
            # Failed only for length (owner, beta session 2, 2026-12-14): asked once more, shorter. A second
            # failure of any kind is dropped as before.
            raw = self.model(messages + [{"role": "assistant", "content": raw}, {"role": "user", "content": AGAIN}])
            summary, problems = self.summarise(raw, view, text, record_line)
        return raw, summary, problems

    @staticmethod
    def _answer(text, label, spoken, summary, screen, called, listed, problems, conversation) -> dict:
        if conversation is not None and hasattr(conversation, "listed"):
            conversation.listed = dict(listed)
        return {"rule": 5, "lane": "model", "label": label, "written": spoken, "spoken": spoken,
                "summary": summary, "screen": screen, "pocket": None, "model_called": called,
                "listed": listed, "summary_problems": problems, "route": "everything else"}


# medic shorthand the search spells out (owner, beta session 2, 2026-12-14: the passages answer the question)
SHORTHAND = {"pneumo": "pneumothorax", "pt": "patient", "pts": "patients", "sz": "seizure", "szs": "seizures",
             "gsw": "gunshot wound", "abx": "antibiotics", "fx": "fracture", "hx": "history", "tx": "treatment",
             "dx": "diagnosis", "sob": "shortness of breath", "loc": "loss of consciousness", "mvc": "motor vehicle crash",
             "ams": "altered mental status", "bp": "blood pressure", "hr": "heart rate", "rr": "respiratory rate",
             "temp": "temperature", "meds": "medications", "tq": "tourniquet", "trach": "tracheostomy",
             "cric": "cricothyroidotomy", "anaphy": "anaphylaxis", "tbi": "traumatic brain injury"}


# ── the search: the deployed retrieval, on the Mac's copy of the index ──────

def source_of(meta: dict) -> tuple:
    """(pack, PDF file) a pack passage came from; (None, None) for the v5.1 library."""
    meta = meta or {}
    return (meta.get("pack"), meta.get("file")) if meta.get("pack") and meta.get("file") else (None, None)


def section_of(meta: dict) -> str:
    """The section a Reference pack records for a passage (WMS: "Field Treatment > Passive Cooling"), read for the
    topic match; "" for a Protocol pack and for v5.1, matched as before (owner, 2026-12-16: a JTS tube-feeding
    table's "Vomiting" section let a wrong-topic passage through for an overhydrated runner)."""
    import v6_packs
    if v6_packs.LABELS.get((meta or {}).get("pack"), {}).get("label") != "Reference":
        return ""
    return (meta or {}).get("section") or ""


class Search:
    """The router-enhanced query, the guideline index's top ten, the best four (V6_CHECK_RULES.md 0.1)."""

    def __init__(self, chroma_path, top_k: int = 20, floor: float = 0.10):
        """chroma_path: the v5.1 index, or a list of pack indexes (or "a,b") searched together (V6_PLAN 17)."""
        from clinical_router import ClinicalRouter
        import openai_client as oc
        self._oc, self.top_k, self.floor = oc, top_k, floor
        paths = chroma_path if isinstance(chroma_path, (list, tuple)) else \
            (str(chroma_path).split(",") if "," in str(chroma_path) else None)
        if paths:
            import v6_packs
            self.client = v6_packs.PackClient(paths)
        else:
            os.environ["CHROMADB_PATH"] = str(chroma_path)
            from embeddings import ChromaDBClient
            self.client = ChromaDBClient()
        self.router = ClinicalRouter(app_dir=str(SERVER))
        self._vocab = None

    def vocabulary(self) -> dict:
        """Every word of the guideline index, with how often it occurs."""
        if self._vocab is None:
            from collections import Counter
            docs = self.client.collection.get(include=["documents"])["documents"] if hasattr(self.client, "collection") \
                else []
            self._vocab = Counter(w for d in docs for w in re.findall(r"[a-z]{3,}", d.lower()))
        return self._vocab

    def reads(self, question: str) -> str:
        """The question as the search reads it: no capitals or punctuation, medic shorthand spelled out, and a
        misspelled word read as the guideline word it is closest to; a real word (today's English, or a word of either
        guideline index) is never changed (owner, 2026-12-18). Only the search reads this; the question
        shown and given to the model is the medic's own."""
        import difflib
        import v6_tidy
        vocab = self.vocabulary()
        common = [w for w, n in vocab.items() if n >= 3 and len(w) >= 4]
        out = []
        for w in v6_tidy.normalize_question(question).split():
            w = SHORTHAND.get(w, w)
            if vocab and w.isalpha() and len(w) >= 5 and w not in vocab and w not in v6_tidy.KEEP_AS_TYPED \
                    and not v6_tidy.is_english(w) and not v6_tidy.is_real_word(w) \
                    and not any(w in o.vocabulary() for o in getattr(self, "others", [])):
                close = difflib.get_close_matches(w, common, n=6, cutoff=0.8)
                if close:              # the same first letter, then the closest, then the most used
                    w = max(close, key=lambda c: (c[0] == w[0], round(difflib.SequenceMatcher(None, w, c).ratio(), 2),
                                                  vocab[c]))
            out.append(w)
        return " ".join(out)

    def titles(self) -> list:
        """Every guideline title in the index."""
        if getattr(self, "_titles", None) is None:
            metas = self.client.collection.get(include=["metadatas"])["metadatas"] if hasattr(self.client, "collection") \
                else []
            self._titles = sorted({m.get("source") for m in metas if m and m.get("source")})
        return self._titles

    def within(self, question: str, title: str) -> list:
        """The search, in one guideline only (a referral followed, owner 2026-12-15)."""
        return self(question, source=title)

    def at(self, title: str, page: int, words: str) -> list:
        """The passages of one guideline's page that hold these words; [] when this library has none."""
        if not hasattr(self.client, "collection"):
            return []
        got = self.client.collection.get(include=["documents", "metadatas"], where={"source": title})
        return [Chunk(m.get("source", "Unknown"), m.get("page"), d, 1.0, section=section_of(m), pack=source_of(m)[0],
                      file=source_of(m)[1], grades=json.loads(m.get("grades") or "[]"), heading=m.get("section") or "")
                for d, m in zip(got["documents"], got["metadatas"])
                if m.get("page") == page and words in " ".join(d.split())]

    def __call__(self, question: str, source: str | None = None) -> list:
        import v6_tidy
        q = question = self.reads(question)
        if self._oc.is_vent_settings_query(question):
            q = question + " mechanical ventilation tidal volume PEEP lung protective"
        r = self.router.route(question, None, question)
        if r.matched_protocol and r.confidence in ("HIGH", "MEDIUM"):
            q = r.enhanced_search_query
        where = self._oc.retrieval_species_filter(question)
        if source:
            where = {"$and": [where, {"source": source}]} if where else {"source": source}
        raw = self.client.query(q, n_results=self.top_k, where=where)
        rows = sorted(zip(raw["documents"][0], raw["metadatas"][0], raw["distances"][0]), key=lambda x: x[2])
        chunks = [Chunk(m.get("source", "Unknown"), m.get("page"), d, round(1 - dist, 3), 1 - dist < self.floor,
                        section=section_of(m), pack=source_of(m)[0], file=source_of(m)[1],
                        grades=json.loads(m.get("grades") or "[]"), heading=m.get("section") or "")
                  for d, m, dist in rows]
        common = self.common_words()
        return [c for c in chunks if not c.under_floor or v6_tidy.fits_topic(c, question, common, bc.drugs_named)]

    def common_words(self) -> set:
        """Words in 5% or more of the index's passages: too common to name a question's topic."""
        if getattr(self, "_common", None) is None:
            from collections import Counter
            docs = self.client.collection.get(include=["documents"])["documents"] if hasattr(self.client, "collection") \
                else []
            df = Counter(w for d in docs for w in set(re.findall(r"[a-z]+", d.lower())))
            self._common = {w for w, n in df.items() if n >= 0.05 * len(docs)}
        return self._common


# ── MedGemma through llama.cpp, on the Mac ───────────────────────────────────

MODEL_FILE = pathlib.Path.home() / ".ollama/models/blobs/" \
    "sha256-9744ed7f62c5e371355a0ffebb990e23d21c2736faa0ee7a5affa9de50c63956"   # MedGemma 2 26B-A4B, the bench's
MODEL_PORT = 8093
SERVER_ARGS = ["-c", "16384", "-ngl", "999", "-np", "1", "--seed", "42", "--temp", "0", "--no-webui",
               "--reasoning", "off", "--reasoning-format", "none",
               "--chat-template-kwargs", '{"enable_thinking": false}']
GEN = {"temperature": 0, "top_k": 1, "seed": 42, "max_tokens": 384, "cache_prompt": False,
       "chat_template_kwargs": {"enable_thinking": False}}


class LlamaModel:
    """A llama-server on this Mac (server/tools/v6_lane_try.py starts one): messages -> the answer's text."""

    def __init__(self, url: str = f"http://127.0.0.1:{MODEL_PORT}", timeout: float = 300):
        self.url, self.timeout = url, timeout

    def __call__(self, messages: list, schema: Optional[dict] = None) -> str:
        body = {**GEN, "messages": messages}
        if schema is not None:          # the form (v6_form): the reply is held to the form's shape
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "form", "strict": True,
                                                                              "schema": schema}}
        body = json.dumps(body).encode()
        req = urllib.request.Request(f"{self.url}/v1/chat/completions", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"] or ""


def live_enabled() -> bool:
    return os.environ.get("V6_LANE_LIVE") == "1"


def pinned_lane(chroma_path=None, model=None) -> Lane:
    """The lane with the pinned Pocket, the index at V6_CHROMADB and the local MedGemma."""
    import v6_router as vr
    api = vr.pinned_api()
    if api is None:
        raise RuntimeError("no pinned Pocket checkout")
    path = chroma_path or os.environ.get("V6_CHROMADB")
    if not path:
        raise RuntimeError("set V6_CHROMADB to a copy of the guideline index")
    import v6_packs
    return Lane(Search(v6_packs.library_index(path)), model or LlamaModel(), api)   # v5.1 unless EDGECDSS_LIBRARY=packs

"""The model reads the question (owner, v6.0-beta.2, 2026-12-20, goal 1; rulings of the same day).

Before routing, the model fills a fixed form from the medic's words and the conversation so far:
- problem: the words that name what is wrong;
- done: each drug or action already given or done, and how it went (given, maxed, no effect, failed, not available);
- asking: first steps, what next, a dose, how to do it.

Every entry points to the medic's own words. Code checks the words are there, that how it went is said in them,
and maps a drug through Pocket's list (a misheard name, "vered", is read as the one drug it is near). A failed entry
is dropped. The model writes nothing the medic hears: the say-back is code's, from the checked entries.

Code uses the form (v6_router.Conversation):
a. the answer starts by saying back what it understood;
b. on a signed card, a line for something already done is marked on screen and is not spoken; every other line is
   spoken (ruling 2). No signed wording changes, no line removed, no tap removed. The airway line is always spoken;
c. a drug said maxed, failed or not available is not offered again on Pocket's lists or in a model-lane answer
   (v6_lane); not on signed card lines (ruling 3);
d. an empty or failed form gives today's answer.
A life-threat card is never skipped because of the form: rule 0 reads the turn, never the form.

EDGECDSS_FORM (on | off) sets it; on for the beta and the gate, which measures the beta.
"""
from __future__ import annotations

import dataclasses
import difflib
import json
import os
import re
import time
from typing import Optional

FORM_SETTINGS = ("on", "off")
BETA_FORM = "on"                        # v6.0-beta.2 (owner, 2026-12-20)


def beta_form() -> str:
    """The beta's form setting, which the gate measures: EDGECDSS_FORM, or on."""
    v = os.environ.get("EDGECDSS_FORM", BETA_FORM).strip().lower()
    if v not in FORM_SETTINGS:
        raise ValueError(f"EDGECDSS_FORM must be one of {', '.join(FORM_SETTINGS)}, not {v!r}")
    return v


# ── the form's fixed lists ──────────────────────────────────────────────────

ACTIONS = {  # code finds one of these words in the medic's quote, or the entry is dropped
    "tourniquet": r"\btourniquet|\btq\b", "wound packing": r"\bpack(?:ed|ing)\b", "pressure dressing": r"pressure dressing",
    "needle decompression": r"decompress|needled|\bneedle\b|\bdart", "chest tube": r"chest tube|thoracostomy",
    "chest seal": r"chest seal", "intubation": r"intubat|\bett?\b|\brsi\b|\btubed?\b",
    "supraglottic airway": r"\bi-?gel\b|\blma\b|supraglottic|\bking\b", "oxygen": r"\boxygen\b|\bo2\b",
    "IV access": r"\biv\b|\bio\b|\baccess\b|\bline\b", "fluids": r"\bfluids?\b|saline|ringer|\blr\b|\bbolus",
    "blood": r"\bblood\b|\bplasma\b", "warming": r"\bwarm|\bblanket", "cooling": r"\bcool|\bice\b",
    "CPR": r"\bcpr\b|compressions", "shock": r"\bshock(?:ed|s)\b|defib", "splint": r"splint",
    "glucose checked": r"glucose|sugar"}
STATUS = {   # how it went: each needs its own words in the quote; code, not the model, decides
    "maxed": r"\bmax(?:ed|imum|ing)?\b",
    "failed": r"\bfail(?:ed|ing|s)?\b|\bunsuccessful|\bdid(?:n'?t| not) work|\bwon'?t work|\bcan(?:no|')t\b",
    "no effect": r"\bno (?:effect|change|response|better|improvement|relief)\b|\bnot (?:working|helping|responding)\b"
                 r"|\bdid(?:n'?t| not) (?:help|work|touch)|\bstill\b|\bwithout (?:effect|relief)",
    "not available": r"\bout of\b|\bran out\b|\brun out\b|\bno more\b|\bnone left\b|\bdon'?t have\b|\bdo not have\b"
                     r"|\bnot available\b|\bunavailable\b|\bcan'?t get\b|\bcannot get\b|\bwe'?re out\b|\bhave none\b",
    "given": r"\bgave\b|\bgiven\b|\bgot\b|\bhad\b|\breceived\b|\badministered\b|\bpushed\b|\bon board\b|\bestablished\b"
             r"|\bhave an?\b|\bin place\b|\bplaced\b|\bapplied\b|\bput\b|\bon\b|\bwe are\b|\btrying\b|\bdid\b|\bdone\b"
             r"|\bwas\b|\bcame back\b|\bsuccessfully\b|\bpacked\b|\bneedled\b|\bintubated\b|\bshocked\b|\bhas\b"}
DENIED = re.compile(r"\b(?:no|not|never|without|yet|need|needs|should|can i|can we|could|want)\b|haven'?t|hasn'?t", re.I)
KINDS = ("first steps", "what next", "a dose", "how to do it", "none of these")
ASKED = {"a dose": r"\bdos(?:e|es|ing|age)\b|how (?:much|many|fast)|\bmg\b|\brate\b|\bmax\b|concentration|dilution",
         "what next": r"\bnext\b|\belse\b|\bnow what\b|\bwhat now\b|\bother\b|\bafter\b|\bagain\b|\bthen\b",
         "how to do it": r"\bhow\b|\bhelp\b|\bsteps\b|\bwalk me\b", "first steps": r"."}
SAID = {"maxed": "maxed out", "no effect": "no effect", "failed": "failed", "not available": "not available",
        "given": "given"}
OUT = ("maxed", "failed", "not available")          # rule c: not offered again

PROMPT = """You read what a medic said and fill a form. You do not answer the medic and you do not give advice.

Every "words" field is copied exactly from the medic's words, letter for letter, misspellings included. Never correct, shorten with dots, or add a word. Copy a short run of words, not the whole message.

problem: the words that name what is wrong with the patient now (an injury, an illness, a sign). Two to six words, no more. Leave it empty if the medic names none.
done: one entry for each drug or action the medic says was ALREADY given, done or tried on this patient, or that the medic says they do not have. An entry's words must include the drug or action and how it went. Two drugs in one phrase are two entries with the same words.
 - Not done: something the medic asks about, plans, needs, or says has not happened ("no IV yet", "should I give", "need to sedate").
 - A symptom, a vital sign or an injury is not an entry. A drug or item the medic has, with nothing said about giving it, is not an entry; one the medic says they do not have, or have run out of, is ("not available").
 - kind: drug or action. name: the drug's generic name (a misspelled or misheard drug name is read as the drug it sounds like), or the action from the list.
 - how: "maxed" (the most was given), "no effect" (given and it did not help), "failed" (tried and could not be done, or did not work), "not available" (the medic does not have it or has run out), "given" (given or done, nothing said about the result).
asking: what the last message asks for: "first steps" (how to treat or manage this), "what next" (something was done, what else), "a dose" (how much), "how to do it" (how to perform a skill), or "none of these". words: the words in the last message that ask it; empty if it asks nothing.

Example. Message: "gave 2 of narcan IM no change, he's still not breathing right, whats after that"
{"problem":{"words":"not breathing right"},"done":[{"kind":"drug","name":"naloxone","how":"no effect","words":"gave 2 of narcan IM no change"}],"asking":{"kind":"what next","words":"whats after that"}}
Example. Message: "how do I splint a broken femur"
{"problem":{"words":"broken femur"},"done":[],"asking":{"kind":"how to do it","words":"how do I splint"}}"""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["problem", "done", "asking"], "properties": {
    "problem": {"type": "object", "additionalProperties": False, "required": ["words"], "properties": {"words": {"type": "string"}}},
    "done": {"type": "array", "maxItems": 6, "items": {"type": "object", "additionalProperties": False,
             "required": ["kind", "name", "how", "words"], "properties": {"kind": {"enum": ["drug", "action"]},
             "name": {"type": "string"}, "how": {"enum": list(STATUS)}, "words": {"type": "string"}}}},
    "asking": {"type": "object", "additionalProperties": False, "required": ["kind", "words"], "properties": {
        "kind": {"enum": list(KINDS)}, "words": {"type": "string"}}}}}


def _norm(t: str) -> str:
    return " ".join(re.findall(r"[a-z0-9%/.+-]+", (t or "").lower().replace("’", "'").replace("'", "")))


@dataclasses.dataclass
class Form:
    problem: str = ""
    done: list = dataclasses.field(default_factory=list)      # {kind, name, how, words, near}
    asking: str = ""
    dropped: list = dataclasses.field(default_factory=list)
    raw: str = ""
    seconds: float = 0.0

    def empty(self) -> bool:
        return not (self.problem or self.done or self.asking)

    def out(self) -> dict:
        """{generic: how it was said} for each drug maxed, failed or not available (rule c)."""
        return {d["name"]: SAID[d["how"]] for d in self.done if d["kind"] == "drug" and d["how"] in OUT}

    def line(self) -> str:
        bits = [f"problem: {self.problem}"] if self.problem else []
        if self.done:
            bits.append("done: " + ", ".join(f"{d['name']} ({SAID[d['how']]})" for d in self.done))
        if self.asking:
            bits.append(f"asking: {self.asking}")
        return "; ".join(bits) or "(empty)"

    def said_back(self) -> str:
        """a. What it understood, in code's words: the medic's own words for the problem, the checked entries."""
        out = []
        if self.problem:
            out.append(f"Heard: {self.problem}.")
        if self.done:
            out.append("Already: " + ", ".join(
                d["name"] if d["kind"] == "action" and d["how"] == "given" else f"{d['name']} {SAID[d['how']]}"
                for d in self.done) + ".")
        if self.asking:
            out.append(f"Asking: {self.asking}.")
        return " ".join(out)


class Reader:
    """Fills the form with the lane's model, and checks it against the medic's words and Pocket's list."""

    def __init__(self, lane):
        import v6_bench_check as bc
        self.lane, self.bc = lane, bc
        self._terms = None

    @property
    def terms(self) -> dict:
        if self._terms is None:      # Pocket's own names first; the CDSS's lexicon only adds rivals, so a near
            T = {a.lower(): self.lane.canon(d) for a, d in self.lane._alias.items()}   # spelling of two drugs is neither
            for a in self.lane.api.vocab.drug_terms:
                for n in self.lane.api.names_a_drug(a):
                    if n.get("drug"):
                        T[a.lower()] = n["drug"]
            self._terms = T
        return self._terms

    def drugs(self, words: str) -> dict:
        """{generic: the near spelling it was read from, or ""}, from the medic's words alone; the model's own name
        for a drug is never used to decide one. A near spelling counts only when the word is no real word and exactly
        one drug is that near ("vered" -> versed, midazolam)."""
        import v6_tidy
        out = {n["drug"]: "" for n in self.lane.api.names_a_drug(words) if n.get("drug")}
        out.update({self.terms.get(n.lower(), self.lane.canon(n)): "" for n in getattr(self.lane, "named", self.bc.drugs_named)(words)})
        for w in re.findall(r"[a-z]{5,}", words.lower()):
            if w in self.terms or v6_tidy.is_english(w) or v6_tidy.is_real_word(w):
                continue
            near = {d for a, d in self.terms.items() if len(a) >= 5 and a[0] == w[0]
                    and difflib.SequenceMatcher(None, w, a).ratio() >= 0.8}
            if len(near) == 1:
                out.setdefault(near.pop(), w)
        return out

    def read(self, turns: list) -> Form:
        """turns: the medic's own turns since the patient began, the last one being asked now."""
        import v6_lane
        t0, f = time.time(), Form()
        msg = ("Earlier messages about this patient:\n" + "\n".join(f"- {t}" for t in turns[:-1]) + "\n\n"
               if turns[:-1] else "") + f"Last message: {turns[-1]}"
        try:
            f.raw = self.lane.model([{"role": "system", "content": PROMPT}, {"role": "user", "content": msg}],
                                    schema=SCHEMA)
            got = json.loads(re.search(r"\{.*\}", v6_lane.THOUGHT.sub("", f.raw or ""), re.S).group(0))
            p_words = got["problem"]["words"]
            done = list(got["done"])
            kind, a_words = got["asking"]["kind"], got["asking"]["words"]
        except Exception as e:          # d. a failed form gives today's answer
            f.dropped.append(f"form failed: {type(e).__name__}")
            f.seconds = time.time() - t0
            return f
        f.seconds = time.time() - t0
        hay = [_norm(t) for t in turns]

        def inside(w, where):
            return bool(_norm(w)) and any(re.search(r"(?<![a-z0-9])" + re.escape(_norm(w)) + r"(?![a-z0-9])", h)
                                          for h in where)
        p = (p_words or "").strip(" .,;?!")
        if p:
            if not inside(p, hay):
                f.dropped.append(f"problem, not the medic's words: {p}")
            elif len(p.split()) > 10:
                f.dropped.append(f"problem, too long to say back: {p}")
            elif v6_lane.DOSE_UNIT.search(p):
                f.dropped.append(f"problem, holds an amount: {p}")
            else:
                f.problem = p
        for d in done:
            try:
                w, how, name, kind_d = d["words"], d["how"], d["name"], d["kind"]
                rx = STATUS[how]
            except (KeyError, TypeError):
                f.dropped.append(f"entry not on the form: {d}")
                continue
            tag = f"{name} ({how}) \"{w}\""
            if not inside(w, hay):
                f.dropped.append(f"not the medic's words: {tag}")
                continue
            low = w.lower().replace("’", "'")
            if not re.search(rx, low):          # how it went may stand beside the quote, in the same clause
                low = next((c for t in turns for c in re.split(r"[,;.!?\n]+", t.lower().replace("’", "'"))
                            if _norm(w) in _norm(c)), low)
            if how in ("maxed", "given") and DENIED.search(low):
                f.dropped.append(f"not done by its own words: {tag}")
                continue
            if not re.search(rx, low):
                f.dropped.append(f"nothing said of \"{how}\": {tag}")
                continue
            if kind_d == "drug":
                got_d = self.drugs(w)
                if len(got_d) > 1:
                    mine = self.terms.get(name.lower(), name.lower())
                    got_d = {g: h for g, h in got_d.items() if g == mine} or got_d
                if not got_d:
                    f.dropped.append(f"no drug in the words: {tag}")
                    continue
                for g, near in got_d.items():
                    if not any(x["name"] == g for x in f.done):
                        f.done.append({"kind": "drug", "name": g, "how": how, "words": w, "near": near})
                continue
            a = next((k for k in ACTIONS if k.lower() == name.lower().strip()), None) or \
                next((k for k, arx in ACTIONS.items() if re.search(arx, name.lower())), None)
            if not a or not re.search(ACTIONS[a], low):
                f.dropped.append(f"not on the action list: {tag}")
                continue
            if not any(x["name"] == a for x in f.done):
                f.done.append({"kind": "action", "name": a, "how": how, "words": w, "near": ""})
        if kind in ASKED:
            if not inside(a_words, hay[-1:]):
                f.dropped.append(f"asking, not in this turn: {kind} \"{a_words}\"")
            elif not re.search(ASKED[kind], turns[-1].lower()):
                f.dropped.append(f"asking \"{kind}\", no word for it: \"{a_words}\"")
            else:
                f.asking = kind
        return f


# ── b. signed cards: which line is done by what (code's table) ──────────────
# A line is marked when everything in one of its sets is on the form. Keyed by the line's first words, so a card's
# wording is never changed to fit. No airway line is in the table: the airway line is always spoken (ruling 2).
BENZO = ("midazolam", "lorazepam", "diazepam")
DONE_BY = {
    "active_seizure": (("Give a benzodiazepine now", [{b} for b in BENZO]),
                       ("Check the blood glucose", [{"glucose checked"}]),
                       ("Ketamine is used for refractory seizures", [{"ketamine"}])),
    "limb_bleeding": (("Limb bleeding: put a limb tourniquet on", [{"tourniquet"}]),
                      ("A wound a tourniquet cannot reach", [{"wound packing"}, {"pressure dressing"}]),
                      ("Tranexamic acid", [{"tranexamic acid"}])),
    "junctional_hemorrhage": (("Junctional bleeding", [{"wound packing"}, {"pressure dressing"}]),),
    "tension_pneumothorax": (("Needle decompression now", [{"needle decompression"}]),
                             ("Follow with tube thoracostomy", [{"chest tube"}])),
    "hemorrhagic_shock": (("Resuscitate with whole blood", [{"blood"}]), ("Keep the casualty warm", [{"warming"}]),
                          ("Tranexamic acid", [{"tranexamic acid"}]), ("Calcium chloride", [{"calcium chloride"}])),
    "anaphylaxis": (("Anaphylaxis with shock or breathing trouble", [{"epinephrine"}]),
                    ("Adult, worse or unstable: epinephrine infusion", [{"epinephrine infusion"}]),      # confirmed in Pocket (2026-12-25)
                    ("Low blood pressure: IV fluids", [{"fluids"}]), ("Wheeze: albuterol", [{"albuterol"}]),
                    ("After epinephrine: diphenhydramine", [{"diphenhydramine"}]),
                    ("After epinephrine: dexamethasone", [{"dexamethasone"}])),
    # owner, 2026-12-21: a drug line only when that drug is maxed or not available (given once is not done: a second
    # dose may follow); the epinephrine lines repeat and are never marked
    "adult_cardiac_arrest": (("Still shockable after that: shock, 2 minutes of CPR, and amiodarone", [{"amiodarone"}],
                              ("maxed", "not available")),
                             ("Or lidocaine in place of amiodarone", [{"lidocaine"}], ("maxed", "not available")),
                             ("V-fib or pulseless V-tach: magnesium sulfate", [{"magnesium sulfate"}],
                              ("maxed", "not available")),
                             ("Arrest with high potassium", [{"calcium chloride"}], ("maxed", "not available"))),
    "child_cardiac_arrest": (("Still shockable after that: shock, 2 minutes of CPR, and amiodarone", [{"amiodarone"}],
                              ("maxed", "not available")),
                             ("Or lidocaine in place of amiodarone", [{"lidocaine"}], ("maxed", "not available")),
                             ("V-fib or pulseless V-tach: magnesium sulfate", [{"magnesium sulfate"}],
                              ("maxed", "not available"))),
    # owner, 2026-12-25: decompression is done when both sides are. A line that says more than one thing, or goes on, stays
    "traumatic_arrest": (("Needle decompression, both sides", [{"needle decompression"}], ("given",),
                          r"\bboth\b|\bbilateral|\bleft and right\b|\bright and left\b"),),
    # owner, 2026-12-23: ventilating, its rate and the pulse check go on, so they are never marked; oxygen alone is half a line
    "not_breathing_with_pulse": (("Opioid suspected: naloxone", [{"naloxone"}]),),
}
DONE = "already done (you said)"
NOT_AVAILABLE = "not available (you said)"
AIRWAY = re.compile(r"\bairway\b", re.I)


def _mark(threat: str, text: str, form: Form) -> Optional[str]:
    if AIRWAY.search(text):
        return None
    by = {d["name"]: d["how"] for d in form.done}
    words = {d["name"]: d.get("words") or "" for d in form.done}
    for start, needs, *hows in DONE_BY.get(threat, ()):
        if len(hows) > 1:                       # the medic's words must say this too
            needs = [n for n in needs if all(re.search(hows[1], words.get(x, ""), re.I) for x in n)]
        if text.startswith(start):
            for need in needs:
                if need <= set(by) and (not hows or all(by[n] in hows[0] for n in need)):
                    return NOT_AVAILABLE if all(by[n] == "not available" for n in need) else DONE
    return None


# Lines that tell a drug again on purpose, after it was given: they are never marked for it (owner, 2026-12-23)
REPEATS = {"anaphylaxis": ("No better after the first epinephrine", "Adult, worse or unstable")}


def _given_already(threat: str, ln: dict, form: Form) -> Optional[str]:
    """A line that taps a drug the medic said was given is never told again (owner, 2026-12-23), but for the lines that repeat
    it: the second epinephrine in anaphylaxis, and epinephrine in a cardiac arrest, as signed. On an arrest card a drug given
    once is still read (owner, 2026-12-21 and 2026-12-24): DONE_BY alone decides, by maxed or not available."""
    drug = (ln.get("tap") or {}).get("drug")
    how = next((d["how"] for d in form.done if d["kind"] == "drug" and d["name"] == drug), None)
    if how is None or AIRWAY.search(ln["text"]) or ln["text"].startswith(REPEATS.get(threat, ("\0",))) \
            or threat.endswith("cardiac_arrest"):
        return None
    return NOT_AVAILABLE if how == "not available" else DONE


def apply_to_card(out: dict, form: Form) -> dict:
    """b. The card's lines, each done one marked; the spoken card is every line not marked, in order. The lines,
    their wording, their taps and the written card are as signed."""
    if out.get("lane") != "card" or not out.get("lines") or not form.done:
        return out
    import v6_rule0
    owner = {}
    for t in out.get("threats") or []:
        if t in v6_rule0.CARDS:
            for ln in v6_rule0.card_lines(v6_rule0.load_card(t), newborn=True):
                owner.setdefault(ln["text"], t)
    lines = [dict(ln) for ln in out["lines"]]
    for ln in lines:
        m = _mark(owner.get(ln["text"], ""), ln["text"], form) or _given_already(owner.get(ln["text"], ""), ln, form)
        if m:
            ln["done"] = m
    if not any(ln.get("done") for ln in lines):
        return out
    whole = " ".join(ln["text"] for ln in out["lines"])
    said = " ".join(ln["text"] for ln in lines if not ln.get("done"))
    if whole not in out["spoken"]:
        return out                      # the card is not spoken as signed here: nothing is left unsaid
    spoken = " ".join(out["spoken"].replace(whole, said, 1).split())
    return {**out, "lines": lines, "spoken": spoken}

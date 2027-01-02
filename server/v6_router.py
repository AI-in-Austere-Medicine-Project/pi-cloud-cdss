"""v6 routing rules 1 to 5 and the Pocket hand-off (V6_PLAN.md section 2; beta step 1, owner 2026-12-13).

Rule 0 and the vent cards run first (v6_rule0.first). Then the first rule that matches wins:

1. A Pocket question is open (weight, route, confirm, a choice): the turn goes to Pocket.
2. A tap on a drug goes to Pocket as "<drug> for <use>". 2a: a drug said alone that the last answer
   listed goes the same way.
3. A drug or fluid and an amount, asked for or stated: Pocket. The model never comments on an amount.
4. A drug with Pocket's dose-request shape, and no can, should, why, when, is it safe or compare: Pocket.
5. Everything else: the model.

The drug names, the use words and the dose-request shape come from Pocket (pocket_portal API 4:
names_a_drug, dose_request), so there is one vocabulary. Pocket's answers are passed on as Pocket
sent them, labelled Signed; the model never sees a Pocket turn.
"""
import dataclasses
import json
import pathlib
import re
from typing import Callable, Optional

import v6_ages
import v6_allergy
import v6_reply
import v6_bleeding
import v6_choking
import v6_form
import v6_oral
import v6_over
import v6_pulse
import v6_pressure
import v6_questions
import v6_record
from v6_record import pressure_slash
import v6_rule0

# Rule 3: an amount asked for. "give" asks for an amount only outside a can/should/why question:
# "can I give ketamine in head injury?" is a question for the model (rule 5's example).
_AMOUNT = re.compile(r"\b(?:doses?|dosing|dosage|how\s+much|how\s+many|mg|mgs|milligrams?|mcg|micrograms?"
                     r"|ml|mls|mils?|millilit(?:re|er)s?|rate|drip|infusion|push|mix|mixing|dilute|bolus)\b", re.I)
_GIVE = re.compile(r"\bgive\b", re.I)
# Rule 4's exclusions, and what turns "give" into a question.
_QUESTION = re.compile(r"\b(?:can|could|should|why|when|is\s+it\s+safe|safe\s+to|compare|comparing|versus|vs|"
                       r"better|instead|over|or)\b", re.I)
# Fluids are not in Pocket's list (V6_PLAN.md section 4: IV fluids and blood products). An amount of one
# goes to Pocket too, which gives no dose for it.
_FLUID = re.compile(r"\b(?:fluids?|normal\s+saline|saline|ns|lr|lactated\s+ringers?|ringers?|plasma-?lyte"
                    r"|hypertonic|dextrose|whole\s+blood|blood|plasma|platelets|red\s+cells|prbcs?"
                    r"|cryo(?:precipitate)?)\b", re.I)


@dataclasses.dataclass(frozen=True)
class Route:
    rule: int
    lane: str               # "pocket" or "model"
    say: Optional[str]      # what Pocket is sent; None for the model
    why: str = ""
    no_drug: bool = False   # a dose question that names no drug Pocket carries (owner, 2026-12-14)
    step: bool = False      # next, back or repeat with a procedure open (owner, 2026-12-14)
    procedure: str = ""     # a Pocket procedure named: the turn, for the patient's details (owner, 2026-12-14)


# What reaches Pocket (owner, 2026-12-14, blind read cause 1).
# A dose question that names no drug Pocket carries: a fluid, or a dose word, or "how much ... give".
_DOSE_NO_DRUG = re.compile(r"\b(?:doses?|dosing|dosage|mg|mcg|ml|mls|drip|infusion|bolus)\b"
                           r"|\bhow\s+(?:much|many)\b.*\bgive\b", re.I)
_NUMBER_WORD = (r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
                r"|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
                r"|hundred|thousand")
_KEPT_UNIT = (r"(?!\s*(?:%|kg\b|kgs\b|kilo|kilos\b|kilograms?\b|lbs?\b|pounds?\b|y/?o\b|yrs?\b|years?\b|-year"
              r"|months?\b|-month|weeks?\b|days?\b))")
# A number not said with kilos, pounds or an age is never sent to Pocket, so it is never taken as a weight.
_BARE_NUMBER = re.compile(rf"\b(?:\d+(?:\.\d+)?|(?:(?:{_NUMBER_WORD})(?:[\s-]+(?:and\s+)?)?)*(?:{_NUMBER_WORD}))\b"
                          + _KEPT_UNIT, re.I)
# "with a burn patient": not the drug, use, route or patient. Its weight, age and child or adult stay.
_PATIENT_PHRASE = re.compile(r"\s*\b(?:with|in|on|for)\s+(?:a|an|the|this|my|our|his|her)?\s*"
                             r"((?:[\w%/.-]+\s+){0,4}?)(patient|casualty|pt|soldier|marine|guy|man|woman|child|kid"
                             r"|person|male|female|adult|infant|baby)s?\b", re.I)
_WEIGHT_AGE = re.compile(rf"(?:\d+(?:\.\d+)?|(?:(?:{_NUMBER_WORD})[\s-]*)+)\s*(?:kg|kgs|kilos?|kilograms?|lbs?|pounds?"
                         r"|y/?o|yrs?|years?(?:\s+old)?|-year-old|months?(?:\s+old)?)\b", re.I)


def pocket_text(text: str, weight_asked: bool = False) -> str:
    """The turn as Pocket is sent it: patient phrases cut to their weight, age and child or adult, and a bare
    number left out unless Pocket has asked for a weight or an age."""
    def keep(m):
        kept = [w.group(0) for w in _WEIGHT_AGE.finditer(m.group(0))]
        if m.group(2).lower() in ("child", "kid", "infant", "baby", "adult"):
            kept.append(m.group(2))
        return (" " + " ".join(kept)) if kept else ""
    out = _PATIENT_PHRASE.sub(keep, text)
    if not weight_asked:
        out = _BARE_NUMBER.sub(" ", out)
    return " ".join(out.split())


def carried(api, names: list) -> list:
    """The names that are a drug Pocket carries. A name Pocket reads as several drugs counts when it is a whole
    word of four letters or more and one of them is carried ("calcium"); a fragment ("ket") does not."""
    signed = {e.get("drug") for e in getattr(getattr(api, "bank", None), "entries", None) or []
              if e.get("signoff") is True}
    import v6_pairings
    out = []
    for n in names:
        if v6_pairings.no_tap(n.get("term") or ""):    # "levo" is rejected; a combination brand has no tap (2026-12-21)
            continue
        if n.get("drug"):
            if n.get("in_pocket") and (not signed or n["drug"] in signed):    # a signed entry, or not carried
                out.append(n)
        elif len(n.get("term") or "") >= 4 and any(
                m.get("in_pocket") and m.get("drug") and (not signed or m["drug"] in signed)
                for a in n.get("asks") or [] for m in api.names_a_drug(a)):
            out.append(n)
    return out


def signed_use(api, drug: str, use: str) -> str:
    """A tap's use that joins indications with "or" ("allergic reaction or anaphylaxis") is read by Pocket as
    two ("One indication at a time."). It is sent as the one signed indication of the drug that holds all its
    words ("Allergic Reaction/Anaphylaxis"), when there is exactly one; otherwise as it is (owner, 2026-12-14)."""
    if not re.search(r"\bor\b", use or "", re.I):
        return use
    words = set(re.findall(r"[a-z]{3,}", use.lower())) - {"or", "and", "the", "with"}
    signed = {e["indication"] for e in getattr(getattr(api, "bank", None), "entries", None) or []
              if e.get("drug") == drug and e.get("signoff") is True and e.get("indication")}
    fits = [i for i in signed if words <= set(re.findall(r"[a-z]{3,}", i.lower()))]
    return fits[0] if len(fits) == 1 else use


def tap(drug: str, use: str, route: Optional[str] = None) -> Route:
    """Rule 2: a tap on a drug in an answer; a card line's stated route goes with it (owner, 2026-12-14)."""
    return Route(2, "pocket", f"{drug} {route} for {use}" if route else f"{drug} for {use}", "tap")


def _alone(text: str, names: list) -> bool:
    """The turn is only a drug name (and punctuation)."""
    rest = text.lower()
    for n in names:
        rest = re.sub(rf"\b{re.escape(n['term'])}\b", " ", rest)
    return not re.sub(r"[^a-z0-9]+", "", rest)


def names_a_procedure(api, text: str) -> Optional[str]:
    """The Pocket procedure a turn names, by its name or title as whole words ("RSI", "rapid sequence
    intubation"), or None. A failed airway is rule 0's, before this."""
    for name, proc in (getattr(api, "procedures", None) or {}).items():
        for term in {name, getattr(proc, "title", "") or ""}:
            if term and re.search(r"(?<![\w-])" + re.escape(term).replace(r"\ ", r"\s+") + r"(?![\w-])", text, re.I):
                return name
    return None


_ARREST_SAID = re.compile(r"\b(?:traumatic|cardiac|in)\s+arrest\b", re.I)

# With a Pocket procedure open, these move its steps, typed or spoken, any capitals (owner, 2026-12-14).
_STEP_WORD = re.compile(r"^\s*(next|back|repeat)\s*[.!]*\s*$", re.I)
BY_MOUTH = "PO"                          # Pocket's route word on a signed entry
PROCEDURE_OPEN = ("step", "repeat")      # Pocket's turns inside a procedure


def route(text: str, *, api, pocket_open: bool = False, listed: Optional[dict] = None,
          procedure_open: bool = False) -> Route:
    """Rules 1 to 5 for one turn. `api` has names_a_drug(text) and dose_request(text), from Pocket.
    `listed`: {drug: use} of the last answer's drug list (rule 2a)."""
    if pocket_open:
        return Route(1, "pocket", text, "a Pocket question is open")
    step = _STEP_WORD.match(text or "")
    if procedure_open and step:
        return Route(1, "pocket", step.group(1).lower(), "a step word with a procedure open", step=True)
    import v6_record
    names = carried(api, api.names_a_drug(v6_record.without_vitals(text)))   # a stated glucose is not a dose
    if listed and len(names) == 1 and _alone(text, names):
        drug = names[0]["drug"]
        if drug in listed:
            return Route(2, "pocket", f"{drug} for {listed[drug]}", "a drug the last answer listed")
    request = api.dose_request(text) if names else None
    question = bool(_QUESTION.search(text))
    if names:
        amount = bool(_AMOUNT.search(text)) or (bool(_GIVE.search(text)) and not question)
        if amount or (request and request["stated_amount"]):
            return Route(3, "pocket", text, "an amount")
    if request and request["shape"] and not question:
        return Route(4, "pocket", text, "the dose-request shape")
    proc = names_a_procedure(api, text)
    if proc and not names:                  # owner, 2026-12-14: a named procedure goes to Pocket's signed steps
        return Route(3, "pocket", proc, "a Pocket procedure", procedure=text)
    if not names and (_FLUID.search(text) or _DOSE_NO_DRUG.search(text)):
        return Route(3, "model", None, "an amount, no drug Pocket carries", no_drug=True)
    return Route(5, "model", None, "everything else")


# Pocket takes "can't", "cannot move" and "don't" for ket and dilt, its sound-alikes for a voice. In a turn they are the words, and no
# drug nobody said is read back (2027-01-01). Its longer mishearings that begin so ("can't print", Kcentra) are left as they are.
_NOT_A_DRUG = re.compile(r"\b(?:can['\u2019]t|don['\u2019]t|cannot(?=\s+move\b))(?!\s+(?:brew|bro|capra|pray|print|appraisal)\b)", re.I)


def no_sound_alikes(text: str) -> str:
    return _NOT_A_DRUG.sub(" ", text or "")


# ── Pocket from the pinned checkout ─────────────────────────────────────────

@dataclasses.dataclass
class PocketApi:
    """Pocket's API 4 bound to the served list's vocabulary."""
    portal: object
    bank: object
    vocab: object
    procedures: dict = dataclasses.field(default_factory=dict)   # Pocket's served procedures, by name

    def names_a_drug(self, text: str) -> list:
        return self.portal.names_a_drug(no_sound_alikes(text), self.vocab)

    def dose_request(self, text: str) -> dict:
        return self.portal.dose_request(no_sound_alikes(text), self.vocab)

    def pocket_words(self, text: str) -> str:
        return self.portal.pocket_words(no_sound_alikes(text), self.vocab)

    def signed_uses(self, category: str) -> list:
        return self.portal.signed_uses(category, self.bank, self.vocab)


def _pinned():
    import pocket_web as pw
    try:
        d = pw.checkout_dir()
        pw.verify_checkout(d)
        pw._import_pocket(d)
        pp = pw.portal()
        bank = pw.load_served_bank(pw.bank_dir())
        procedures = pw.load_served_procedures(pw.bank_dir(), bank)
    except (pw.Unavailable, OSError):
        return None
    return pp, bank, procedures


def pinned_api() -> Optional[PocketApi]:
    """Pocket's API from the pinned checkout, the one /pocket serves; None if it cannot serve."""
    got = _pinned()
    if got is None:
        return None
    pp, bank, procedures = got
    return PocketApi(pp, bank, pp.vocabulary(bank), procedures)


# ── one conversation ────────────────────────────────────────────────────────

POCKET_OPEN = ("ask", "readback")      # Pocket's turns that wait for an answer


def _model_not_built(text: str, conversation) -> dict:
    return {"rule": 5, "lane": "model", "label": None, "written": "The model lane is not built yet.",
            "spoken": "The model lane is not built yet.", "summary": None, "pocket": None, "model_called": False}


# A turn that changes the answer already given to "Where is the bleeding?" (owner, 2026-12-27)
_CHANGES = re.compile(r"^\W*(?:no|nope|actually|sorry|wait|correction|i\s+mean|scratch\s+that|make\s+that)\b", re.I)
_ADDS = re.compile(r"^\W*(?:and|also)\b|\b(?:too|also|as\s+well)\b", re.I)

_INTO_SHOCK = re.compile(r"\b(?:going|gone|went|slipping)\s+(?:in|into)\s+shock\b|\bin\s+shock\b|\bshocky\b", re.I)
# Breathing or colour, not a wound: "his chest is not rising" and "his lips are blue" name no place that bleeds
_BREATHING = re.compile(r"\b(?:can'?t|cannot|not|trouble|hard\s+time|struggling\s+to)\s+breath\w*|\bbreathing\s+(?:hard|fast|funny|weird|wrong)\b"
                        r"|\bchest\s+(?:is\s*n'?t|is\s+not|not)\s+(?:rising|moving)\b|\bturning\s+(?:blue|gr[ae]y)\b"
                        r"|\b(?:lips?|face|skin|fingers?)\s+(?:is|are|look\w*)\s+(?:turning\s+)?(?:blue|gr[ae]y)\b|\bchoking\b", re.I)
_BLOOD = re.compile(r"\b(?:bleed\w*|blood\w*|wound\w*|shot|cut|stab\w*|gash\w*)\b", re.I)
# The words round a changed answer: "no, his groin", "and his neck too"
_LEAD_IN = re.compile(r"^(?:\W*(?:no|nope|actually|sorry|wait|correction|i\s+mean|scratch\s+that|make\s+that|and|also)\b)+\W*|\W*\b(?:too|also|as\s+well)\W*$", re.I)
# After "No" to "Is it heavy": words that are about the bleeding
# "Why isn't it stopping" to "Is it heavy, or won't it stop?" is yes (owner, 2027-01-01; finding 179)
_WHY_STILL = re.compile(r"^\W*(?:but\s+)?why\s+(?:(?:isn'?t|won'?t|ain'?t|is|will)\s+(?:it|this|that)\s+(?:not\s+)?|(?:is|will)n'?t\s+(?:it|this|that)\s+)stop(?:ping)?\W*$", re.I)
_BLEEDS_AGAIN = re.compile(r"(?:won'?t|will\s+not)\s+stop|not\s+stopping|keeps?\s+(?:on\s+)?(?:coming|bleeding|going)|\b(?:bleed\w*|pouring|gushing|spurting|soak\w*)\b"
                           r"|\b(?:it|that)(?:'s|\s+is|\s+has)?\s+(?:(?:now|really|got|gotten|getting)\s+)*(?:worse|bad|heavy|heavier)\b|\bnow\s+it'?s\s+(?:worse|bad|heavy)\b", re.I)
_PREGNANT_OR_OUT = re.compile(r"\b(?:pregnan\w*|unresponsive|unconscious|passed\s+out|knocked\s+out|not\s+(?:responding|responsive)|won'?t\s+wake|altered)\b", re.I)      # said while a bleeding question is open


class Conversation:
    """One medic's conversation: rule 0 and the vent cards, then rules 1 to 5, with one Pocket session
    for the whole conversation (Pocket's questions and steps walk on in it)."""

    def __init__(self, api: PocketApi, session, model: Optional[Callable] = None, form: bool = False):
        import v6_form
        self.api = api
        self.session = session
        self.pocket = v6_rule0.pocket_from_session(session, api.portal)
        self.record = v6_record.Record(api, lambda: session.patient)     # one record with Pocket (section 14)
        self.guideline: Optional[dict] = None   # {title, label}: the last answer's guideline (V6_PLAN 17.5, step 10)
        self.model = model or _model_not_built
        self.last_pocket: Optional[dict] = None
        self.listed: dict = {}
        self.pocket_said = ""          # what the open Pocket session has been told (its drug, for the hold)
        self.new_asked: Optional[dict] = None   # "New patient?" asked: {"text": the turn, "served": bool}
        # The form (v6_form; owner, v6.0-beta.2, 2026-12-20): the model reads the medic's turns since the patient
        # began; code checks it and uses it. Off: no form is read, and every answer is today's.
        self.reader = v6_form.Reader(model) if form else None
        self.form = v6_form.Form()
        self.said: list = []                    # the medic's turns since the patient began, for the form
        self.threat = None                      # (rule 0's decision, the turn): the last life-threat card served
        self.seizure_asked: Optional[str] = None   # "Is the patient seizing now?" is open for this turn's words
        self.passages_only = False              # a seizure that is over: the passages, not "Recorded:"
        self.age_unclear = False                # a time was stated that may be his age (owner, 2026-12-24): asked when the card or dose needs it
        self.epi_asked: Optional[str] = None    # "IM or infusion?" is open: the turn that asked for epinephrine IV on the anaphylaxis card
        self.card_routes: Optional[set] = None  # the routes of the open card's own entries, for the drug Pocket is asked about
        self.age_asked: Optional[dict] = None   # "Adult or child?" is open for it: {"again": the turn, answered with his words added}
        self.arrest_asked: Optional[dict] = None   # an arrest question open: {"text": the turn, "ask": trauma|age}
        self.allergy_asked: Optional[str] = None    # "Trouble breathing, throat ...?" is open for this turn's words (2026-12-23)
        self.allergy: set = set()               # what was said that could be an allergic reaction (v6_allergy.triggers)
        self.allergy_signs: set = set()         # its signs, as last said
        self.lips = False                       # lip or face swelling was said (owner, 2026-12-24)
        self.choking_words = ""                 # the medic's words that say an infant or a grown patient
        self.pregnant = False                   # said to be pregnant: "she's 36 weeks" is not an age
        self.pulse_back = False                 # the arrest is said to be over
        self.ask_trauma = False                 # an arrest known only from its dose, after an injury: "what next" asks "Traumatic arrest?" first
        self.arrest: Optional[dict] = None      # the open arrest, until the pulse is back or a new patient (owner, 2026-12-27): {"said", "kind"}
        self.child_dose = False                 # "Adult or child?" not sure: the adult card with the weight-based child dose (owner, 2026-12-27)
        self.closed: set = set()                # every card of this patient whose problem is over: its lines that still matter are read (finding 146)
        self.over: Optional[tuple] = None       # the last card's threats, said to be over: "what next" does not read them (owner, 2026-12-25)
        self.arrest_kind = None                 # "trauma" or "medical": the arrest card this patient was shown
        self.bled = False                       # a bleeding or shock card was given to this patient (finding 142)
        self.not_trauma = None                  # what was known when "Traumatic arrest?" was answered no
        self.allergy_no = False                 # the question was answered no
        self.asked_again = False                # an open question was asked once more: the next turn is read for itself
        self.gave: dict = {}                    # the drugs the medic said were given to this patient, by code (2026-12-23)
        self.did: dict = {}                     # the actions said done
        self.pulse_asked: Optional[str] = None  # "Does the patient have a pulse?" is open for this turn's words
        self.pulse_breathes = False             # it was asked of a patient not said to be not breathing (owner, 2026-12-26)
        self.who_asked: Optional[str] = None    # "Mother or baby?" is open for this turn's words (owner, 2026-12-23)
        self.birth = ""                         # what was said since a birth was, while it is not settled who the patient is
        self.who = None                         # "mother" or "baby", once settled; "unsure" when both cards were shown (2026-12-28; finding 171)
        self.who_count = 0                      # how often "Mother or baby?" was asked of this birth
        self.both_asked = False                 # the pulse asked while mother or baby is not known (finding 178)
        self.who_words = ""                     # what was said, while it is unsure
        self.who_then = None                    # a dose that waits for the answer
        self.by_button = False                  # a card's button: the mother's card, so hers
        self.next_card = False                  # this turn is a "what next" that went back to a card
        self.pulse = None                       # "yes" or "no" as last stated (owner, 2026-12-22; finding 97)
        self.gasping_for_air = self.unresponsive = False    # as last said: together they ask about a pulse (2026-12-23)
        self.no_breath = False                  # he was said to be not breathing, or in arrest, and not to breathe since
        self.newborn = False                    # a newborn, as last said (owner, 2026-12-22)
        self.adult_over = False                 # "adult" was answered over a weight under 40 kg: that weight is dropped (finding 168)
        self.low_again = False                  # and a weight under 40 kg was said again after it: every dose holds
        self.not_sure = False                   # "Adult or child?" not sure, outside an arrest: the child's dose by weight (finding 167)
        self.age_said = False                   # an age, adult or child in the medic's own words (Pocket infers child
        #                                         from a low weight, so its patient cannot tell)
        self.age_class = None                   # "child" or "adult" from the medic's last arrest age words (2026-12-21)
        self.rhythm = None                      # the latest stated arrest rhythm: shockable or non-shockable (2026-12-21)
        self.cards_served = set()               # cards served in this conversation: a first line is said once
        self.asked: Optional[dict] = None       # a question of the signed list is open: {"id", "text": the turn it was asked of, "again"}
        self.answered: Optional[str] = None     # the turn "where" was asked of, while its answer can still be changed
        self.said_no = False                    # "Is it heavy": no. "Now it won't stop" asks where
        self.settled: set = set()               # the list's questions answered for this patient: not asked again
        self.places: set = set()                # where he bleeds or is wounded, as last said (v6_rule0.bleeding_places)
        self.elsewhere = False                  # his bleeding is not from a wound: nose, gums, gut, vaginal
        self.unsaid: set = set()                # cards shown under a question and not read out yet
        self.one_route = None                   # Pocket's only route left while nothing by mouth is on: "yes" takes it

    @property
    def pocket_open(self) -> bool:
        return bool(self.last_pocket) and self.last_pocket["kind"] in POCKET_OPEN

    @property
    def procedure_open(self) -> bool:
        return bool(self.last_pocket) and self.last_pocket["kind"] in PROCEDURE_OPEN

    def _hold(self, text: str) -> Optional[str]:
        """D4 before any hand-off to Pocket (owner, 2026-12-14): the turn, with the drug an open Pocket question
        is already about, against the vital signs stated. Pocket's "PO" is read as "by mouth"."""
        import v6_lane
        words = f"{self.pocket_said if self.pocket_open else ''} {text}"
        words = re.sub(r"(?i)(?<![\w])p\.?o\.?(?![\w])", "by mouth", words)
        return v6_lane.vital_hold(words, self.record.hold_vitals_text()) or self.record.oral.hold(text, dose=True)

    def _held(self, r: Route, hold: str) -> dict:
        """The hold, Signed as its rules are; Pocket's open question is dropped, so no dose follows it."""
        if getattr(self.session, "_pending", None) is not None:
            self.session._cancel()
        self.last_pocket, self.pocket_said = None, ""
        return {"rule": r.rule, "threats": [], "label": "Signed", "lane": "hold", "card_ids": [], "lines": [],
                "taps": [], "spoken": hold, "written": hold, "summary": None, "pocket": None,
                "model_called": False, "route": r.why}

    def _to_pocket(self, r: Route) -> dict:
        if self.new_asked is not None:          # owner, 2026-12-14: no tap and no dose request until answered,
            return self._plain(v6_record.ASK_NEW, "new person")     # so the earlier patient's weight is never used
        again = False
        if r.why == "a Pocket question is open":
            r, again = self._pocket_reply(r)
        if not (r.step or again) and self._age_open():     # the dose or the steps may not be the same for a child (owner, 2026-12-24)
            self._patient_from(v6_record.without_vitals(r.say))
            return self._ask_age(lambda who: self._to_pocket(r))
        dose = not (r.step or r.procedure)
        if dose and self.who == "unsure" and not self.by_button and r.why != "a Pocket question is open":     # the mother's dose is not the baby's
            self.who_asked, self.who_then = self.who_words, lambda: self._to_pocket(r)
            self._close_pocket()
            return self._plain(v6_rule0.WHO_ASK, "mother or baby?")
        if dose and self.low_again:             # "adult", and the same low weight again (owner, 2026-12-28)
            return self._held(r, NO_DOSE_AT_WEIGHT)
        if dose and self.adult_over:
            r = dataclasses.replace(r, say=_without_low_weight(r.say) or "adult")
        told = f"{r.say} {self.pocket_said}".strip() if r.why == "a Pocket question is open" else r.say
        if dose and self._adult_and_low():
            return self._ask_low(r, told)
        hold = self._hold(r.say) or self._by_mouth_hold(r.say)
        self.one_route = None
        waiting = getattr(self.session, "_pending", None)       # the entry read back, if any: a dose now is that one confirmed
        if hold:
            return self._held(r, hold)
        if again:                               # no answer: the question stays open, and is asked again (owner, 2027-01-01)
            return self._same_question(r, self.last_pocket)
        if r.step:                              # a step of the open procedure: Pocket's own words
            turn = self.pocket(r.say)
        elif r.procedure:                       # the patient's details go into Pocket's patient, then its steps
            self._patient_from(v6_record.without_vitals(r.procedure))
            turn = self.pocket(r.say)
        else:
            if r.why != "a Pocket question is open":
                self.card_routes = self._routes_on_the_card(r)
            elif self.card_routes and BY_MOUTH not in self.card_routes and (self.last_pocket or {}).get("asks") == "route" and _BY_MOUTH_SAID.search(r.say):
                return self._same_question(r, self.last_pocket)     # not on the card: the same question again (owner, 2026-12-24)
            turn = self._sent(r)
            if self.adult_over and self.record.under_40:        # a low weight Pocket put together itself ("20", "kilos")
                self.low_again = True
                self.record.adult_drops_low_weight()
                return self._held(r, NO_DOSE_AT_WEIGHT)
            if self._adult_and_low():           # this turn said the other of the two: nothing is read back yet
                return self._ask_low(r, told)
            entry = getattr(self.session, "_pending", None) or (waiting if turn is not None and turn["kind"] == "dose" else None)
            if self._above_the_adults(entry):
                turn = self._with_the_adults_top(turn, entry)       # None: no signed line for it
            if turn is not None and self.card_routes and BY_MOUTH not in self.card_routes and turn.get("asks") == "route":
                turn = self._other_routes(turn) or turn
            if turn is None:                    # Pocket offered only drugs it does not carry, or a child's dose above the adult's
                return self._held(r, v6_lane_no_answer())
            if self.record.oral.on:
                turn = self._other_routes(turn)
                if turn is None:                # its signed entry is by mouth (finding 91)
                    self.session._cancel()
                    return self._held(r, self.record.oral.held())
        told = f"{self.pocket_said} {r.say}"
        self.last_pocket = turn
        self.pocket_said = f"{self.pocket_said} {r.say}".strip() if turn["kind"] in POCKET_OPEN else ""
        if waiting is not None and turn["kind"] == "dose":
            self._epinephrine_given(told)
        return {"rule": r.rule, "threats": [], "label": "Signed", "lane": "pocket", "card_ids": [], "lines": [],
                "taps": [], "spoken": turn["spoken"], "written": turn["text"], "summary": None,
                "pocket": turn, "model_called": False, "route": r.why}

    def _same_question(self, r: Route, turn: dict) -> dict:
        return {"rule": r.rule, "threats": [], "label": "Signed", "lane": "pocket", "card_ids": [], "lines": [], "taps": [], "spoken": turn["spoken"],
                "written": turn["text"], "summary": None, "pocket": turn, "model_called": False, "route": r.why}

    def _pocket_reply(self, r: Route) -> tuple:
        """(the reply as Pocket is sent it, whether Pocket's question is just asked again). A reply that is no answer to a weight, use, route
        or age question is not sent, so the drug, use, route and age stay. No reply becomes a drug that was not said (owner, 2027-01-01)."""
        said, not_yet, refused = v6_reply.to_pocket(r.say)
        if said == " ".join(r.say.replace("\u2019", "'").split()) and not not_yet:
            clean = r
        else:
            clean = dataclasses.replace(r, say=said)
        last = self.last_pocket or {}
        asks = last.get("asks")
        if getattr(self.session, "_pending", None) is not None or last.get("kind") != "ask" \
                or not (asks in ("patient", "use", "route", "age", "one") or str(last.get("text") or "").startswith("Same patient")):
            return clean, False
        said = _NEXT_ONLY.sub(" ", said)
        if re.search(r"\bcancel\b", said, re.I) or v6_record.new_patient(said)[0] \
                or any(re.search(rf"\b{re.escape(n['term'])}\b", said, re.I) for n in self.api.names_a_drug(said)):
            return clean, False                 # cancel, a new patient and a drug said by name work as before
        weight_asked = bool(re.search(r"weight|kilos|pounds|\bage\b|how old", str(last.get("text") or ""), re.I))
        words = set(self.api.pocket_words(pocket_text(v6_record.without_vitals(said), weight_asked)).split())
        nothing = not words or not_yet and words <= {"no", "yes"}
        turned_down = refused and asks in ("use", "route", "one") and bool(words - {"no", "yes"})     # "not IM" is not IM
        return clean, nothing or turned_down

    # ── "adult" and a weight under 40 kg; "not sure" (owner, 2026-12-28; findings 168 and 167) ──
    def _adult_and_low(self) -> bool:
        """"Adult" and a weight under 40 kg are both said, with no age in years, and "Adult or child?" was not answered over them."""
        p = self.record.patient
        adult = self.age_class == "adult" or self.age_class is None and p.adult_said
        return adult and self.record.under_40 and p.age is None and not (self.adult_over or self.child_dose or self.newborn)

    def _ask_low(self, r: Route, told: str) -> dict:
        """"Adult or child?" before that dose. The request is kept whole, and Pocket waits on nothing meanwhile."""
        if getattr(self.session, "_pending", None) is not None or self.pocket_open:
            self.session._cancel()
        self.last_pocket, self.pocket_said = None, ""
        out = self._ask_age(lambda who: self._to_pocket(dataclasses.replace(r, say=told)))     # the answer before the use: "for seizure adult" is no use
        self.age_asked["low"] = True
        return out

    def _adult_answered(self, text: str, low: bool) -> None:
        """"Adult", answered with a low weight already known: that weight is dropped. Said again in the same breath, it holds."""
        if low and self.record.age_years is None:
            kg = self.record.stated_kg(text)
            self.adult_over, self.low_again = True, kg is not None and kg < v6_record.CHILD_CEILING_KG
            self.record.adult_drops_low_weight()
            if getattr(self.session, "_pending", None) is not None:
                self.session._cancel()

    def _low_weight_again(self, text: str) -> None:
        """A turn after "adult" was answered over a low weight: that weight again holds; a child, an age or an adult's weight ends it."""
        who = v6_rule0.arrest_age(text)
        if who == "adult" and self.not_sure:    # known now: not the child Pocket was told
            self.not_sure = self.child_dose = self.record.patient.child_said = False
        if not self.adult_over:
            return
        kg = self.record.stated_kg(text)
        if who == "child" or re.search(r"\d", text) and v6_ages.read(text).years is not None or kg is not None and kg >= v6_record.CHILD_CEILING_KG:
            self.adult_over = self.low_again = False
        elif kg is not None:
            self.low_again = True

    def _is_not_sure(self) -> None:
        """Outside an arrest, "not sure" is ages 12 to 17: the child's dose by weight. An arrest after it is the adult card with that dose."""
        self.not_sure = self.child_dose = True
        self.age_unclear, self.age_class = False, None
        self._patient_from("child")

    def _above_the_adults(self, entry: Optional[dict]) -> bool:
        """The dose read back is a child's by weight with no signed cap, and at this weight its top is above the adult's for the same drug, route
        and use. The other children's doses print a cap at or under the adult's."""
        rule = (entry or {}).get("rule") or {}
        kg = self.record.weight_kg if self.record.weight_kg is not None else self.record.estimate_kg
        if not entry or entry.get("population") != "peds" or not rule.get("per_kg") or (entry.get("cap") or {}).get("max_single") or kg is None:
            return False
        if entry.get("ems_id") in INFUSION_CAP["child"]:        # by its number: EMS-084's use is filed apart from the adult's
            return rule["max"] * kg > INFUSION_CAP["max"]
        units = str(rule.get("units")).replace("/kg", "", 1)
        adults = [e["rule"] for e in self.api.bank.entries if e.get("signoff") is True and e.get("population") == "adult" and e.get("rule")
                  and all(e.get(k) == entry.get(k) for k in ("drug", "route", "indication_class")) and e["rule"].get("units") == units]
        return bool(adults) and rule["max"] * kg > max(a["max"] for a in adults)

    def _with_the_adults_top(self, turn: Optional[dict], entry: dict) -> Optional[dict]:
        """The read-back, and the dose after it, with the owner's line for the adult's top (finding 173). None when the line is not the signed
        adult top: the dose holds."""
        cap = INFUSION_CAP
        signed = {e.get("ems_id"): e["rule"] for e in self.api.bank.entries if e.get("signoff") is True and e.get("rule")}
        same = all((signed.get(i) or {}).get("max") == cap["max"] and signed[i].get("units") == cap["units"] for i in cap["adult"])
        if turn is None or entry.get("ems_id") not in cap["child"] or not same or not cap["line"]:
            return None
        if turn["kind"] == "dose":
            return {**turn, **{k: f"{turn[k]} {INFUSION_CAP['line']}" for k in ("text", "spoken")}}
        return {**turn, **{k: re.sub(r" Confirm\?$", f" {INFUSION_CAP['line']} Confirm?", turn[k]) for k in ("text", "spoken")}}

    def _epinephrine_given(self, said_to_pocket: str) -> None:
        """A confirmed epinephrine dose from the anaphylaxis card's or an arrest card's own entries (owner, 2026-12-25; finding 153): "what
        next" reads that card, and the dose counts as given. The entry's number decides, not the words."""
        entry = getattr(self.session, "_last_entry", None) or {}
        if entry.get("drug") != "epinephrine":
            return
        card, use = next(((t, ln["tap"]["use"]) for t in (ANAPHYLAXIS_T, ARREST, CHILD_ARREST_T) for ln in v6_rule0.card_lines(v6_rule0.load_card(t))
                          if entry.get("ems_id") in ((ln.get("tap") or {}).get("entries") or ())), (None, "nebulized"))
        if card is None and re.search(r"anaphyl", str(entry.get("indication") or ""), re.I):
            card = ANAPHYLAXIS_T                # nebulized: not on the card, so no line of it is done
        if card is None:
            return
        name = "epinephrine infusion" if "infusion" in use else "nebulized epinephrine" if use == "nebulized" else "epinephrine"
        self.gave[name] = {"kind": "drug", "name": name, "how": "given", "words": f"gave {name}", "near": ""}
        arrests = {ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T}
        if self.threat is not None and (card in self.threat[0].threats or card in arrests and arrests & set(self.threat[0].threats)):
            return                              # that card is already open
        if card == ANAPHYLAXIS_T and not re.search(r"anaphyl", said_to_pocket, re.I):
            return                              # the same entry is signed for respiratory distress: asthma is not this card
        said = "cardiac arrest" if card in arrests else "anaphylaxis"
        if card in arrests and self._open_arrest():
            return                              # that arrest is already open, whatever card is shown beside it
        self.threat, self.over = (v6_rule0.decide([card], said), said), None
        self.closed.discard(card)
        if card in arrests:
            self.arrest = {"said": said, "kind": "medical"}
            self.pulse, self.no_breath, self.pulse_back, self.arrest_kind = "no", True, False, self.arrest_kind or "medical"
            known = (tuple(self.record.mechanism), self.bled)
            self.ask_trauma = any(known) and self.not_trauma != known

    def _routes_on_the_card(self, r: Route) -> Optional[set]:
        """The routes of the card's own Pocket entries, when this is a drug's line on a card this patient was shown (owner, 2026-12-24:
        the anaphylaxis card's diphenhydramine is not offered by mouth). None for any other request."""
        if r.why != "tap":
            return None
        shown = {*self.cards_served, *(self.threat[0].threats if self.threat else ())}
        by_id = {e.get("ems_id"): e.get("route") for e in getattr(getattr(self.api, "bank", None), "entries", None) or []}
        for t in v6_rule0.CARDS:
            for ln in v6_rule0.card_lines(v6_rule0.load_card(t)) if t in shown else []:
                x = ln.get("tap") or {}
                if x.get("entries") and f"{x['drug']} " in f"{r.say} " and r.say.endswith(f"for {signed_use(self.api, x['drug'], x['use'])}"):
                    return {by_id.get(e) for e in x["entries"]} - {None} or None
        return None

    # ── a drug given only by mouth, while nothing by mouth is on (owner, 2026-12-22; finding 91) ──
    def _only_by_mouth(self, text: str) -> list:
        """The words for the drugs a turn names, when every signed entry of each is by mouth; else []."""
        names = carried(self.api, self.api.names_a_drug(v6_record.without_vitals(text)))
        entries = [e for e in getattr(getattr(self.api, "bank", None), "entries", None) or [] if e.get("signoff") is True]
        for n in names:
            routes = {e.get("route") for e in entries if e.get("drug") == n.get("drug")}
            if routes != {BY_MOUTH}:
                return []
        return [n["term"] for n in names]

    def _by_mouth_hold(self, say: str) -> Optional[str]:
        """Before Pocket is sent the turn: a drug given only by mouth, or a "yes" to a by-mouth read-back."""
        oral = self.record.oral
        if not oral.on:
            return None
        if (getattr(self.session, "_last_entry", None) or {}).get("route") == BY_MOUTH:
            self.session._last_entry = None     # "repeat" never says an earlier by-mouth dose again
        only = self._only_by_mouth(say)
        waiting = (getattr(self.session, "_pending", None) or {}).get("route") == BY_MOUTH
        if waiting:
            self.session._cancel()
        if (only and v6_oral.asks_for_drug(say, only, sent=True)) or \
                (waiting and not self.api.names_a_drug(v6_record.without_vitals(say))):
            return oral.held()
        return None

    def _other_routes(self, turn: dict) -> Optional[dict]:
        """Pocket's turn without its by-mouth route. None when by mouth is all that is left. The use is never changed:
        a drug signed for this use only by mouth is held, whatever its routes for another use."""
        if (getattr(self.session, "_pending", None) or {}).get("route") == BY_MOUTH:
            return None
        choices = turn.get("choices") or []
        if turn.get("asks") != "route" or not any(c["label"] == BY_MOUTH for c in choices):
            return turn
        keep = [i for i, c in enumerate(choices) if c["label"] != BY_MOUTH]
        out = {**turn, "choices": [choices[i] for i in keep]}
        for key in ("text", "spoken"):
            lead, colon, listed = turn[key].rpartition(": ")
            names = re.split(r", | or ", listed.rstrip("?"))
            if not keep or len(names) != len(choices):
                return None
            names = [names[i] for i in keep]
            out[key] = f"{lead}{colon}{', '.join(names[:-1])}{' or ' if names[1:] else ''}{names[-1]}?"
        self.one_route = out["choices"][0]["say"] if len(keep) == 1 else None
        return out

    def _sent(self, r: Route) -> Optional[dict]:
        # Pocket reads a whole request or nothing: it is sent the turn as it reads it (pocket_words),
        # or the turn itself when Pocket reads none of it, so Pocket says what it does not know.
        # A stated vital sign is cut out first, so its number never runs into a weight or an age
        # ("RR 30 4 year old" would read as 34 years).
        asked = (self.last_pocket or {}).get("text", "").lower() if self.pocket_open else ""
        weight_asked = bool(re.search(r"weight|kilos|pounds|\bage\b|how old", asked))
        say = pocket_text(v6_record.without_vitals(no_sound_alikes(r.say)), weight_asked)
        said = self.api.pocket_words(say) or say
        return self._carried_choices(self.pocket(said))

    def _carried_choices(self, turn: dict) -> Optional[dict]:
        """A choice of drugs offers only drugs Pocket carries (owner, 2026-12-14); None when none is."""
        if turn.get("asks") != "drug" or not turn.get("choices"):
            return turn
        kept = [c for c in turn["choices"] if c.get("entries")]
        if len(kept) == len(turn["choices"]):
            return turn
        if not kept:
            if getattr(self.session, "_pending", None) is not None:
                self.session._cancel()
            return None
        labels = [c["label"] for c in kept]
        line = (labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]) + "?"
        return {**turn, "choices": kept, "text": line, "spoken": line}

    def _rest(self, text: str) -> dict:
        if (self.threat is not None or self.over or self._open_arrest()) and not self.procedure_open and (only_what_next(self.api, text) or self._back_to_card(text)):
            if not only_what_next(self.api, text):
                self._patient_from(text)        # "he's 80 kg, what next": kept, though the card answers
            card = self._what_next(text)        # before Pocket: "gave epinephrine IM", "what next" (owner, 2026-12-23)
            if card is not None:
                self._close_pocket()
                return card
        if self.pocket_open and self.one_route and v6_record.PLAIN_YES.match(text):
            text = self.one_route               # "Which route: IV?" "Yes."
        asked = v6_rule0.without_seizure(text) if self.passages_only else text      # a dose asked beside it still goes
        r = route(asked, api=self.api, pocket_open=self.pocket_open, listed=self.listed,
                  procedure_open=self.procedure_open)
        if r.lane == "pocket":
            return self._to_pocket(r)
        only = self._only_by_mouth(text) if self.record.oral.on else []
        if only and v6_oral.asks_for_drug(text, only):      # "can I give aspirin": held before the search too
            return self._held(r, self.record.oral.held())
        self.dose_no_drug = r.no_drug           # the model lane gives Pocket's list for the use, or the hold line
        self.last_pocket = None
        self._patient_from(text)
        if v6_record.describes_only(text) and not self.passages_only:          # rule 4a (owner, 2026-12-14): recorded, acknowledged
            said = f"Recorded: {' '.join(text.split()).rstrip(' .!,;')}."
            return {"rule": "describes", "threats": [], "label": None, "lane": "record", "card_ids": [],
                    "lines": [], "taps": [], "spoken": said, "written": said, "summary": None, "pocket": None,
                    "model_called": False}
        card = self._what_next(text)
        if card is not None:
            return card
        return self.model(text, self)

    def _back_to_card(self, text: str) -> bool:
        """While a card is open and its problem is not over, a turn that asks "what next" goes back to it, whatever else is said (owner,
        2026-12-25; finding 148). Not when it names a new problem or a drug dose, answers Pocket's open question, or asks about something
        by mouth that is held. The medic's words decide, not the form. Another life threat is rule 0's, before this."""
        still = self.threat is not None and LIMB_T in self.threat[0].threats and bool(_STILL_BLEEDING.search(text)) and "?" not in text
        shown = [*(self.threat[0].threats if self.threat is not None else ())]
        if self._open_arrest():                 # the arrest's own signs are not a new problem
            shown += [TRAUMA_ARREST_T if self.arrest["kind"] in ("trauma", "unsure") else ARREST, *(self.over or ())]
        if not shown or not (still or v6_over.asks_next(text)):       # "still bleeding" alone: the limb card, from its line (finding 151)
            return False
        rest = v6_over.next_cut(text)
        rest = " , ".join(p for p in _PARTS.split(rest) if p.strip() and not stated_given(self.api, p))     # "gave 1 mg of epi" asks for no dose
        if v6_over.new_problem(rest, shown) or _DOSE_QUESTION.search(rest) or route(rest, api=self.api).lane == "pocket":
            return False
        if self.record.oral.on and (v6_oral.asks_about(rest) or v6_oral.asks_for_drug(rest, self._only_by_mouth(rest))):
            return False
        asked = str((self.last_pocket or {}).get("text") or "") if self.pocket_open else ""
        answers = _WEIGHT_AGE.search(rest) if re.search(r"weight|kilos|pounds|\bage\b|how old", asked, re.I) else \
            {w.lower() for w in re.findall(r"\w+", rest)} & set(_ROUTE_WORDS) - {"in"} if (self.last_pocket or {}).get("asks") == "route" else \
            re.search(r"\bconfirm\w*\b", rest, re.I)
        return not (self.pocket_open and answers)

    def _what_next(self, text: str = "") -> Optional[dict]:
        """A "what next" turn goes to the card for the problem already in the conversation (owner, 2026-12-20),
        when the form asks "what next" and names no other problem. The card is served as rule 0 serves it; the
        form's done lines are applied after (v6_form.apply_to_card). With no form (the public copy), or an empty one, the
        words alone decide (owner, 2026-12-23; finding 115)."""
        import v6_form
        f = self.form
        plain = only_what_next(self.api, text) or self._back_to_card(text)
        if self._open_arrest() and (plain and (only_what_next(self.api, text) or v6_over.asks_next(text)) or f.asking == "what next" and not f.problem):
            return self._to_the_arrest(text)
        if self.threat is None and self.over and (plain or f.asking == "what next" and not f.problem):
            return self._is_over(text)          # never that card's treatment steps again (owner, 2026-12-25)
        if self.threat is None or not (plain or f.asking == "what next"):
            return None
        decision, said = self.threat
        if f.problem and not plain:
            named = v6_rule0.life_threats(f.problem)
            same = set(named) <= set(decision.threats) if named else \
                v6_form._norm(f.problem) in v6_form._norm(said)
            if not same:
                return None
        out = v6_rule0.answer(decision, None)
        self.next_card = True
        self.threat = (decision, said)
        out["route"] = "what next: the card for the problem already in the conversation"
        return out

    # ── the open arrest (owner, 2026-12-27) ──
    def _open_arrest(self) -> bool:
        return self.arrest is not None and not self.pulse_back

    def _arrest_of(self, decision, said: str) -> None:
        """An arrest card is served: the arrest is open."""
        threats = set(decision.threats)
        if TRAUMA_ARREST_T in threats:
            self.arrest = {"said": said, "kind": "trauma"}
        elif {ARREST, CHILD_ARREST_T} & threats:
            unsure = self.arrest is not None and self.arrest["kind"] == "unsure"
            self.arrest = {"said": said, "kind": "unsure" if unsure else "medical"}
            if CHILD_ARREST_T in threats:
                self.child_dose = False

    def _arrest_card(self) -> str:
        """The arrest card for his age as it is known now."""
        age = self.record.age_years
        who = ("child" if age < 12 else "adult") if age is not None else self.age_class
        return CHILD_ARREST_T if who == "child" else ARREST

    def _age_unsaid(self, text: str) -> bool:
        """Under 40 kg, or a time that may be his age, and nothing says adult or child."""
        if self._age_open():
            return True
        kg = _stated_kg(text)
        kg = kg if kg is not None else self.record.weight_kg
        return kg is not None and kg < 40 and not (self.age_said or self.record.age_years is not None or v6_rule0.arrest_age(text))

    def _to_the_arrest(self, text: str) -> dict:
        """"What next" with the arrest open: its card, whatever other card was shown since."""
        said, kind = self.arrest["said"], self.arrest["kind"]
        if self.ask_trauma:
            self.ask_trauma, self.arrest_asked = False, {"text": said, "ask": "trauma"}
            return self._plain(ASK_TRAUMA, "arrest: trauma?")
        if kind == "age":                       # asked and not answered: not sure. An arrest never ends with no card
            self.child_dose, self.arrest["kind"], kind = True, "medical", "medical"
        elif kind == "medical" and not self.child_dose and (self._age_unsaid(said) or self._age_unsaid(text)):
            self.arrest["kind"] = "age"
            return self._ask_arrest(said, "age")
        if self.who == "unsure":
            out = self._mother_and_baby(said)
        elif kind in ("unsure", "trauma?"):
            out = self._unsure_arrest(said)
        else:
            out = self._serve(said, v6_rule0.decide([TRAUMA_ARREST_T if kind == "trauma" else self._arrest_card()], said))
        self.next_card = True
        out["route"] = "what next: the card for the open arrest"
        return out

    def _unsure_arrest(self, said: str) -> dict:
        """Finding 162 (owner, 2026-12-27): "Traumatic arrest?", "not sure". The traumatic arrest card, read from its "Unsure whether trauma
        or a medical cause" line first, with the arrest card for that age under it on the screen."""
        if self._age_unsaid(said):
            self.child_dose = True
        card = self._arrest_card()
        self.arrest = {"said": said, "kind": "unsure"}
        out = self._serve(said, v6_rule0.decide([TRAUMA_ARREST_T], said))
        self.arrest = {"said": said, "kind": "unsure"}
        first = next(ln["text"] for ln in out["lines"] if ln["text"].startswith(UNSURE_LINE))
        out["spoken"] = f"{first} {' '.join(out['spoken'].replace(first, ' ').split())}"
        under = v6_rule0.answer(v6_rule0.decide([card], said), None)
        out["lines"] = [*out["lines"], *under["lines"]]
        out["taps"] = [*out["taps"], *under["taps"]]
        out["written"] = f"{out['written']}\n\n{under['written']}"
        out["card_ids"] = [*out["card_ids"], *under["card_ids"]]
        out["record"] = self.record.as_dict()
        return out

    def _arrest_dose(self, text: str, decision) -> Optional[dict]:
        """While there is no pulse, a drug on the arrest card is that card's own entry, whatever else is named (owner, 2026-12-27: "bee
        sting, throat swelled up", then "epi dose" read back the IM dose). Not for a stated IM or nebulizer, an infusion or a push dose, a
        stated amount, or what was given. None: the turn is answered as before."""
        if not self._open_arrest() or self.new_asked is not None or self.procedure_open or (decision is not None and decision.pocket_say):
            return None
        if decision is not None and TRAUMA_ARREST_T in decision.threats and self.arrest["kind"] == "medical":
            return None                         # this turn makes it traumatic: that card first
        drug = self._arrest_drug(text)
        if drug is None:
            return None
        kind = self.arrest["kind"]
        trauma = kind in ("trauma", "unsure")
        card = TRAUMA_ARREST_T if trauma and drug != "epinephrine" and drug in _ARREST_TAPS[TRAUMA_ARREST_T] else self._arrest_card()
        x = _ARREST_TAPS[card].get(drug)
        if x is None:
            return None
        if self.newborn:                        # no signed entry: never another card's dose; as with only the arrest open
            self.threat = (v6_rule0.decide([CHILD_ARREST_T], text), text)
            return None
        if not self.child_dose and kind != "trauma" and (kind == "age" or self._age_unsaid(self.arrest["said"]) or self._age_unsaid(text)):
            self._patient_from(self.arrest["said"])     # the weight he was said to be is kept for the dose
            return self._ask_age(lambda who: self._turn(f"{text}, {who}"))
        self._patient_from(text)
        out = self._to_pocket(self._arrest_route(card, drug, x["use"], x.get("route")))
        others = [t for t in (decision.threats if decision is not None else ()) if t not in (ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T)]
        if others and out.get("lane") == "pocket":      # another card named with the dose is shown; the dose is the arrest's
            shown = v6_rule0.answer(v6_rule0.decide(others, text), None)
            out.update(card_ids=shown["card_ids"], lines=shown["lines"], threats=shown["threats"],
                       written=f"{shown['written']}\n\n{out['written']}")
            if others != [ANAPHYLAXIS_T]:               # its IM line is not said beside an arrest dose
                out["spoken"] = f"{shown['spoken']} {out['spoken']}"
        out["record"] = self.record.as_dict()
        return out

    def _arrest_route(self, card: str, drug: str, use: str, route: Optional[str]) -> Route:
        r = tap(drug, signed_use(self.api, drug, use), route)
        if card == CHILD_ARREST_T or self.child_dose:
            return dataclasses.replace(r, say=f"child {r.say}")
        return self._adult_card_tap(r)

    def _arrest_drug(self, text: str) -> Optional[str]:
        """The one drug this turn asks the dose of, in the words an arrest dose is asked in."""
        said = v6_record.without_vitals(text)
        names = carried(self.api, self.api.names_a_drug(said))
        on_cards = set().union(*_ARREST_TAPS.values())
        drugs = set()
        for n in names:                         # "calcium" is several drugs to Pocket: the one on an arrest card
            got = {n["drug"]} if n.get("drug") else {m.get("drug") for a in n.get("asks") or [] for m in self.api.names_a_drug(a)} & on_cards
            drugs |= got or {None}
        if len(drugs) != 1 or None in drugs:
            return None
        drug = next(iter(drugs))
        rest = said.lower()
        given = {v["words"] for v in [*stated_given(self.api, text).values(), *stated_out(self.api, text).values()]}
        now = " , ".join(p for p in _said_parts(said) if p.strip() not in given)     # "gave 1 mg of epi, next epi dose": the dose is asked
        iv = any(re.search(rf"\b{re.escape(n['term'].lower())}\s+(?:iv|io|intravenous(?:ly)?)\b", now.lower()) for n in names)
        asked = bool(_DOSE_QUESTION.search(said)) or iv or bool(now) and not _QUESTION.search(now) and route(now, api=self.api).lane == "pocket"
        if not asked or _NOT_ARREST_FORM.search(said) or _BY_MOUTH_SAID.search(said) or (now and (self.api.dose_request(now) or {}).get("stated_amount")):
            return None
        return drug

    def _patient_from(self, text: str) -> None:
        """A turn Pocket did not read: its weight, age and conditions go into Pocket's patient. A changed
        patient drops a read-back Pocket is waiting on, so a dose is never given for a weight or age that
        was not read back."""
        changed = self.record.note_patient(text)
        if self.adult_over and self.record.under_40:    # an earlier turn read again: "adult" was the answer to it
            self.record.adult_drops_low_weight()
        if changed and getattr(self.session, "_pending", None) is not None:
            self.session._cancel()

    def _new_patient(self) -> None:
        """Decision 19: the record, Pocket's session (A1) and the last answer's drug list are cleared."""
        self.pocket("new patient")
        self.last_pocket, self.pocket_said = None, ""
        self.listed = {}
        self.new_asked = None
        self.record.clear()
        self.guideline = None                   # 17.5: "new patient" clears it, as it clears the record
        self.threat = None                      # a "what next" never goes to the earlier patient's card
        self.arrest_asked = self.seizure_asked = self.pulse_asked = self.who_asked = self.pulse = self.who = None
        self.allergy_asked, self.allergy, self.allergy_signs = None, set(), set()
        self.age_asked, self.age_unclear = None, False
        self.epi_asked = self.card_routes = None
        self.allergy_no = self.asked_again = False
        self.gave, self.did = {}, {}
        self.lips = self.pregnant = self.pulse_back = self.bled = False
        self.over = self.arrest_kind = self.not_trauma = None
        self.closed, self.ask_trauma = set(), False
        self.arrest, self.child_dose = None, False
        self.choking_words = ""
        self.birth = self.who_words = ""
        self.who_count, self.who_then, self.both_asked = 0, None, False
        self.no_breath = self.newborn = False
        self.age_said = self.adult_over = self.low_again = self.not_sure = False
        self.age_class = None
        self.rhythm = None
        self.cards_served = set()
        self.gasping_for_air = self.unresponsive = False
        self.asked, self.settled, self.places, self.elsewhere, self.unsaid = None, set(), set(), False, set()
        self.answered, self.said_no = None, False

    def _drop_for_new(self, text: str) -> None:
        """"New patient" answers no clinical question (owner, 2026-12-22; finding 100): the open one was about the patient
        before, so it is dropped, and the turn starts a new patient."""
        if v6_record.new_patient(text)[0]:
            self.pulse_asked = self.seizure_asked = self.arrest_asked = self.who_asked = self.allergy_asked = self.age_asked = self.epi_asked = self.asked = None

    def _plain(self, spoken: str, rule: str) -> dict:
        return {"rule": rule, "threats": [], "label": None, "lane": "record", "card_ids": [], "lines": [],
                "taps": [], "spoken": spoken, "written": spoken, "summary": None, "pocket": None,
                "model_called": False, "record": self.record.as_dict()}

    def _answered_new(self, text: str) -> Optional[dict]:
        """The medic's answer to "New patient?" (owner, 2026-12-14)."""
        asked = self.new_asked
        if asked["another"]:
            return self._answered_another(text)
        more = self._answer_and_problem(text)
        if more is not None:
            return self._new_and_problem(asked, *more)
        reply = self._reply("new", text)
        if reply == v6_reply.BOTH:
            return self._plain(v6_record.ASK_NEW, "new person")
        if reply is None:
            if v6_rule0.arrest_now(text) or v6_rule0.pulse_said(text) == "no":     # said while it is open: his (finding 116)
                return self._another(f"{asked['text']}, {text}", None)
            return None                         # another turn: answered as usual; the question stays open
        self.new_asked = None
        if reply == "yes":
            self._new_patient()
            if asked["served"]:
                self.record.note(asked["text"])
                self._patient_from(asked["text"])
                return self._step_after(self._plain(v6_record.CLEARED, "new patient"), asked)
            out = self._turn(asked["text"])
            out["spoken"] = f"{v6_record.LEAD} {out['spoken']}"
            out["written"] = f"{v6_record.LEAD} {out['written']}"
            out["new_patient"] = True
            return out
        if reply == "no":
            if not asked["served"]:
                return self._turn(asked["text"])
            self.record.oral.note(asked["text"])        # the same patient: what the turn said of him stands
            return self._step_after(self._plain(v6_record.KEPT, "same patient"), asked)
        return None

    def _answer_and_problem(self, text: str) -> Optional[tuple]:
        """"Yes, he's not breathing" to "New patient?": (yes or no, the problem said with it), or None."""
        first, rest = v6_reply.lead(text)
        return (first, rest) if first and self._problem("new", rest) else None

    def _new_and_problem(self, asked: dict, first: str, rest: str) -> dict:
        """The answer to "New patient?" is taken, and then the problem said with it is answered for that patient (owner, 2026-12-28)."""
        self.new_asked = None
        if first == "yes":
            self._new_patient()
        elif asked["another"]:
            self.arrest, self.child_dose = asked["first"]
        out = self._turn(f"{asked['text']}, {rest}" if self._says_more(asked["text"]) else rest)
        head = v6_record.LEAD if first == "yes" else v6_record.KEPT
        out["spoken"], out["written"] = (f"{head} {out[k]}" for k in ("spoken", "written"))
        if first == "yes":
            out["new_patient"] = True
        return out

    def _step_after(self, out: dict, asked: dict) -> dict:
        """Rule 0's Pocket step (a failed airway) that waited for the answer to "New patient?"."""
        if asked.get("pocket_say"):
            turn = self._pocket_step(asked["pocket_say"])
            out.update(lane="pocket", pocket=turn, label="Signed")
            out["spoken"] += " " + turn["spoken"]
            out["written"] += "\n\n" + turn["text"]
        return out

    def _introduced(self, text: str) -> Optional[dict]:
        """A turn that introduces a patient while there is one: "New patient?" before anything else. A life threat in it is
        still served at once, after the question, and nothing of the first patient is used (owner, 2026-12-23; finding 116).
        The baby after its mother, or the mother after her baby, is another person too."""
        if self._the_other_of_two(text):
            return self._another(text if v6_rule0.newborn(text) or self.who == "baby" else f"newborn, {text}", None)
        if v6_record.another_person(text) is None:      # nobody, or a helper
            return None
        his = self._read_for_another(text)
        if his["served"] or his["unclear"] or v6_rule0.not_breathing(text) or v6_rule0.slow_breathing(text) or v6_rule0.who_said(text):
            known = not self.record.is_empty() or self.threat is not None or self.no_breath or self.newborn or \
                self.pulse is not None or bool(self.record.mechanism) or self.new_asked is not None
            return self._another(text, None) if known else None
        if not v6_record.INTRODUCES.search(text) or self.record.is_empty():
            return None
        self.new_asked = {"text": text, "served": False, "another": False}
        return self._plain(v6_record.ASK_NEW, "new person")

    def _the_other_of_two(self, text: str) -> bool:
        """After a birth, the turn is about the one of mother and baby the record is not about."""
        t = v6_rule0.who_said(f"she gave birth, {text}")
        if v6_rule0.birth_said(text) or t not in ("mother", "baby") or not (self.birth or self.who):
            return False
        named = v6_rule0.names_one_of_two(text)
        p = self.record.patient
        adult = p.adult_said or (self.record.age_years or 0) >= 12
        return named == t and (named != self.who if self.who else named == "baby" and adult)

    def _read_for_another(self, text: str) -> dict:
        """What this turn says of a person who may not be the record's, from the turn alone."""
        who = v6_rule0.who_said(text)
        said = v6_rule0.about(text, who) if who in ("mother", "baby") else text
        pulse = v6_rule0.pulse_said(said)
        said = v6_rule0.as_no_pulse(said) if pulse == "no" else said
        decision = None if who == "ask" else v6_rule0.rule0(said)
        if who != "ask" and pulse == "yes" and v6_rule0.not_breathing(said) and not (decision and decision.pocket_say):
            decision = v6_rule0.decide([*(decision.threats if decision else ()), NOT_BREATHING_T], said)
        unclear = decision is not None and (ARREST in decision.threats or decision.pocket_say) and v6_ages.unclear(said) and v6_rule0.arrest_age(said) is None
        if unclear:
            left = [t for t in decision.threats if t in v6_rule0.CARDS and t != ARREST]      # "Adult or child?" once he is the patient (2026-12-24)
            decision = v6_rule0.decide(left, said) if left else None
        return {"said": said, "decision": decision, "served": decision is not None, "unclear": unclear,
                "newborn": v6_rule0.newborn(said) is True, "pulse": pulse}

    def _for_the_new_one(self, out: dict) -> bool:
        """This answer is the card shown under "New patient?", for the person just introduced."""
        return self.new_asked is not None and bool(self.new_asked.get("another")) and \
            str(out.get("spoken") or "").startswith(v6_record.ASK_NEW)

    def _after_ask_new(self, out: dict) -> dict:
        """"New patient?" first, then the life threat's answer."""
        for k, sep in (("spoken", " "), ("written", "\n")):
            body = out[k]
            for tail in (" " + v6_record.ASK_NEW, "\n\n" + v6_record.ASK_NEW):
                if body.endswith(tail):
                    body = body[: -len(tail)]
            out[k] = v6_record.ASK_NEW if body == v6_record.ASK_NEW else f"{v6_record.ASK_NEW}{sep}{body}"
        out["record"] = self.record.as_dict()
        return out

    # ── a clinical question is open (owner, 2026-12-23; findings 108 and 109) ──
    def _open_question(self) -> Optional[tuple]:
        """(its attribute, what it was asked of, its words, its rule) for the open clinical question, or None."""
        if self.pulse_asked is not None:
            return "pulse_asked", self.pulse_asked, v6_rule0.PULSE_ASK, "arrest: pulse?"
        if self.who_asked is not None:
            return "who_asked", self.who_asked, v6_rule0.WHO_ASK, "mother or baby?"
        if self.allergy_asked is not None:
            return "allergy_asked", self.allergy_asked, v6_allergy.ASK, "allergy: signs?"
        if self.seizure_asked is not None:
            return "seizure_asked", self.seizure_asked, v6_rule0.SEIZURE_ASK, "seizure: now?"
        if self.age_asked is not None:
            return "age_asked", self.age_asked, ASK_AGE, "adult or child?"
        if self.epi_asked is not None:
            return "epi_asked", self.epi_asked, ASK_EPI, "epinephrine: IM or infusion?"
        if self.asked is not None:
            return "asked", self.asked, v6_questions.get(self.asked["id"])["words"], f"question: {self.asked['id']}"
        if self.arrest_asked is not None:
            trauma = self.arrest_asked["ask"] == "trauma"
            return ("arrest_asked", self.arrest_asked, ASK_TRAUMA if trauma else ASK_AGE,
                    "arrest: trauma?" if trauma else "arrest: adult or child?")
        return None

    # ── one reader for the replies to every question (owner, 2026-12-27; v6_reply.py) ──
    def _problem(self, ask: str, text: str) -> bool:
        """The turn names a life threat, or that he is not breathing, that the open question is not about. It is answered as with no question
        open (owner, 2026-12-28)."""
        found = v6_rule0.rule0(text, bool(self.record.mechanism))
        threats = set(found.threats) if found is not None else set()
        if v6_rule0.not_breathing(text) or v6_rule0.slow_breathing(text) or v6_rule0.gasping_for_air(text) and v6_rule0.unresponsive(text):
            threats.add(NOT_BREATHING_T)
        about = _ASKED_ABOUT[ask]
        if ask in ("trauma", "age") and self._open_arrest():
            about = about | _ARRESTS | ({TRAUMA_ARREST_T} if ask == "trauma" else set())        # no pulse is what is being asked about
        return bool(threats - about)

    def _other_turn(self, ask: str, text: str) -> bool:
        """The turn is something else, not a reply: a drug asked for, a question, a new patient, or a life threat the question is not about."""
        said = v6_record.without_vitals(text)
        if ask != "new" and (v6_record.new_patient(text)[0] or v6_record.another_person(text) is not None):
            return True
        if ask != "pulse" and (v6_over.pulse_back(said) or v6_rule0.pulse_said(said) == "yes"):     # the arrest may be over
            return True
        if self._problem(ask, text):
            return True
        if ask != "epi" and self._drug_asked(said):
            return True
        return bool(_DOSE_QUESTION.search(said) or v6_reply.QUESTION.match(text) or re.search(r"\bnext\b|\bwhat\s+now\b", text, re.I) and only_what_next(self.api, text))

    def _reply(self, ask: str, text: str):
        """The answer to the question, found anywhere in the reply: its value, v6_reply.BOTH when it could mean two things, or None."""
        old = _OLD_REPLY[ask](text)
        if ask == "pulse" and v6_rule0.strict_pulse_reply(text):
            return old
        if self._problem(ask, text):            # the problem, not the answer; "yes, but he's bleeding out" is a pulse and that card
            return old if ask in ("pulse", "new") and not (ask == "pulse" and v6_reply.casual_yes(text)) else None
        if self._other_turn(ask, text):
            return old
        said = text if ask == "allergy" else v6_record.without_vitals(text)      # a low pressure is one of its signs
        new = v6_reply.read(ask, said)
        if new == v6_reply.UNSURE:
            return "unsure" if ask in ("trauma", "age", "pulse") else old
        if new == v6_reply.BOTH and ask == "pulse" and v6_rule0.pulse_said(said) and not v6_reply.turned_since(said):
            return old                  # "no, he has a pulse": the pulse is said outright
        if ask == "age" and new is None and re.search(rf"\b{v6_ages.PARENT}\b", text, re.I):
            return None                 # "her mom is 30": not his age
        return old if new is None else new

    def _ask_again(self, question: Optional[tuple], out: Optional[dict] = None) -> dict:
        """The question again, alone or after an answer."""
        if question is None:
            return out
        name, of, line, rule = question
        if name == "asked" and out is None:
            return self._ask_list(of["id"], of["text"], of["again"])
        setattr(self, name, of)
        if name == "asked":
            out["ask"] = v6_questions.ask(of["id"])
        if name == "epi_asked":
            out = {**(out or self._plain(line, rule)), "ask": dict(EPI_BUTTONS)}
        if out is None:
            return self._plain(line, rule)
        if line not in out["spoken"]:
            out["spoken"], out["written"] = f"{out['spoken']} {line}", f"{out['written']}\n\n{line}"
        return out

    def _another(self, text: str, question: Optional[tuple]) -> dict:
        """Another person is named: "New patient?" first (finding 109, while a clinical question is open; finding 116). A life threat in
        the turn is still shown at once, read from this turn alone: nothing of the first patient's record is used."""
        self.both_asked = False
        self.pulse_asked = self.seizure_asked = self.arrest_asked = self.who_asked = self.allergy_asked = self.age_asked = self.epi_asked = self.asked = None
        his = self._read_for_another(text)
        said, decision = his["said"], his["decision"]
        first = self.new_asked["first"] if self.new_asked is not None and self.new_asked.get("another") else (self.arrest, self.child_dose)
        self.new_asked = {**his, "text": text, "open": question, "another": True, "cards": [], "first": first,
                          "pocket_say": decision.pocket_say if decision else None}
        self.rhythm = arrest_rhythm(said)
        if not self.new_asked["served"]:
            return self._plain(v6_record.ASK_NEW, "new person")
        out = v6_rule0.answer(decision, self._pocket_step)
        self.new_asked["cards"] = list(out.get("card_ids") or [])
        if {NOT_BREATHING_T, CHILD_ARREST_T} & set(self.new_asked["cards"]) and v6_rule0.DROWNED.search(said):
            self._passage_first(out, v6_rule0.DROWNED_PASSAGE, DROWNING_FIRST, said)
        if decision is not None and decision.cards and not decision.pocket_say:
            self.threat = (decision, said)      # a "what next" is about him
            self.arrest, self.child_dose = None, False
            self._arrest_of(decision, said)
        out = self._after_ask_new(out)
        out["record"] = self.record.as_dict()
        return out

    def _answered_another(self, text: str) -> Optional[dict]:
        """The medic's answer to that "New patient?"."""
        asked = self.new_asked
        said = asked["said"]
        more = self._answer_and_problem(text)
        if more is not None:
            return self._new_and_problem(asked, *more)
        reply = "no" if v6_record.SAME.match(text) else self._reply("new", text)
        if reply == "no":
            return self._not_another(asked)
        if reply == v6_reply.BOTH:
            return self._plain(v6_record.ASK_NEW, "new person")
        if not v6_record.YES.match(text):
            more = re.match(r"\s*(?:yes|yeah|yep|yup)\b[\s,.:;-]+(\S.*)", text, re.I | re.S)
            if reply == "yes" and (more is None or v6_reply.new_patient(more.group(1)) is not None):
                pass                        # the reply is all there is
            elif more is None:
                breathless = v6_rule0.not_breathing(asked["said"]) and v6_rule0.pulse_said(text) == "yes"
                if v6_rule0.arrest_now(text) or v6_rule0.pulse_said(text) == "no" or breathless:   # said while it is open: his
                    return self._another(f"{asked['text']}, {text}", asked["open"])
                return None                     # another turn: answered as usual; the question stays open
            else:
                asked = {**asked, "served": False, "text": f"{asked['text']}, {more.group(1)}"}
        self._new_patient()
        if not asked["served"] or asked.get("unclear"):
            if not self._says_more(asked["text"]):
                return {**self._plain(v6_record.CLEARED, "new patient"), "new_patient": True}
            out = self._turn(asked["text"])
            out["spoken"], out["written"] = (f"{v6_record.LEAD} {out[k]}" for k in ("spoken", "written"))
            out["new_patient"] = True
            return out
        self.record.note(said)
        self._note_places(said)
        self._patient_from(said)
        self.gave, self.did = stated_given(self.api, said), stated_done(said)
        self.allergy, self.allergy_signs = v6_allergy.triggers(said), v6_allergy.signs(said)[0]
        self.newborn = asked["newborn"]
        self.age_class = v6_rule0.arrest_age(said)
        self.age_said = self.age_class is not None
        self.rhythm = arrest_rhythm(said)
        self.bled = bool({*v6_over.BLEEDING, SHOCK_T} & set(v6_rule0.life_threats(said)))
        if v6_rule0.arrest_now(said):
            self.arrest_kind = None if asked["decision"] is None else "trauma" if TRAUMA_ARREST_T in asked["decision"].threats else "medical"
            self.pulse, self.no_breath = "no", True
        elif v6_rule0.not_breathing(said):
            self.pulse, self.no_breath = asked["pulse"], True
        decision = asked["decision"]
        if decision is not None and decision.cards and not decision.pocket_say:
            self.threat = (decision, said)
            self._arrest_of(decision, said)
        if asked.get("ended"):                  # his problem was said to be over before the answer
            self.threat, self.over, self.arrest_kind = asked["ended"]
            self.closed |= set(self.over)
            self.pulse, self.pulse_back = ("yes", True) if ARREST in self.over else (self.pulse, self.pulse_back)
        return self._step_after(self._plain(v6_record.CLEARED, "new patient"), asked)

    @staticmethod
    def _says_more(text: str) -> bool:
        """The turn says something beside naming another person."""
        rest = v6_record.another_person(text)
        return bool(re.search(r"[A-Za-z0-9]", text if rest is None else rest))

    def _not_another(self, asked: dict) -> dict:
        """The same patient after all: the turn is his, answered with his record, and the open question is his too."""
        self.new_asked = None
        self.arrest, self.child_dose = asked["first"]
        text, said, question = asked["text"], asked["said"], asked["open"]
        kept, arrest = self._plain(v6_record.KEPT, "same patient"), v6_rule0.arrest_now(asked["said"])
        if not self._says_more(text):
            return self._ask_again(question, kept)
        out = self._turn(said if arrest else text)
        if out.get("card_ids") and out["card_ids"] == asked["cards"] and out.get("pocket") is None \
                and self.newborn == asked["newborn"]:
            out = kept                          # that card is already on the screen
        else:
            out["spoken"], out["written"] = (f"{v6_record.KEPT} {out[k]}" for k in ("spoken", "written"))
        if arrest or self._open_question() is not None:
            return out                          # answered by it, or a question of its own
        return self._ask_again(question, out)

    def _pocket_step(self, say: str) -> dict:   # rule 0's failed-airway steps run in the same session
        if self.new_asked is not None:          # not until "New patient?" is answered (owner, 2026-12-14)
            return {"kind": "hold", "text": v6_record.ASK_NEW, "spoken": v6_record.ASK_NEW, "asks": [],
                    "choices": []}
        turn = self.pocket(say)
        self.last_pocket = turn
        return turn

    def turn(self, text: str) -> dict:
        text = pressure_slash(text, lambda t: bool(self.api.names_a_drug(t)))
        left = self._without_asked(text)        # a question is not a report (owner, 2027-01-02): nothing is crossed off
        if left is not None:
            text = left or "what next"
        text = self._im_given(text)
        if self.pocket_open and re.search(r"weight|kilos|pounds", asked := (self.last_pocket or {}).get("text", "").lower()) and not re.search(r"\bage\b|how old", asked):
            text = _HE_WEIGHS.sub(r"\1", text) if _HE_WEIGHS.fullmatch(text) else text       # "Weight?" "He's 20.": not his age
        self._served_before = set(getattr(getattr(self, "threat", None) and self.threat[0], "cards", ()) or ())
        rhythm = arrest_rhythm(text)
        if rhythm is not None:
            self.rhythm = rhythm                # the latest stated rhythm (owner, 2026-12-21)
        if v6_record.another_person(text) is None:      # another person's age drops nothing of this one's (finding 116)
            self._childs_weight(text)
            self._low_weight_again(text)
        if self.pregnant and v6_ages.along(text):       # "she's pregnant", then "36 weeks"
            text = f"pregnant, {text}"
        self.pregnant = self.pregnant or v6_ages.pregnant(text)
        if v6_record.another_person(text) is None:
            self.pulse_back = v6_over.pulse_back(text) or self.pulse_back and not v6_over.pulse_lost(text)
        self.next_card = False
        self.form = self._read(text)
        self._text = text
        if self.new_asked is None and v6_choking.words_age(text) is not None:
            self.choking_words = text
        return self._nothing_by_mouth(self._with_what_still_matters(self._card_speech(self._with_form(self._for_a_newborn(self._turn_all(text), text)), text)), text)

    def _childs_weight(self, text: str) -> None:
        if self.record.child_drops_adult_weight(text) and getattr(self.session, "_pending", None) is not None:
            self.session._cancel()              # no read-back for a weight the child cannot have (2026-12-21)

    def _nothing_by_mouth(self, out: dict, text: str = "") -> dict:
        """Owner, 2026-12-22 (findings 90 and 91). While nothing by mouth is on, the signed caution is on the screen,
        word for word: out["caution"], "first" or "under" the card or step. It is never said on a life-threat card, an
        arrest, a failed airway, RSI or a Pocket step. Elsewhere it is said once per patient, and again when the medic
        asks about something by mouth."""
        oral = self.record.oral
        if self.new_asked is not None and str(out.get("spoken") or "").startswith(v6_record.ASK_NEW):
            if not self.new_asked.get("served"):
                return out                      # only "New patient?" is asked: nothing is answered yet
            oral = v6_oral.State().with_turn(text)      # a card for the person just introduced, not the one before
        line = oral.caution()
        if line is None:
            return out
        held = str(out.get("written") or "").endswith(oral.held())
        under = not held and self._not_delayed(out, text)
        out = {**out, "caution": {"text": line, "place": "under" if under else "first"}}
        if under or (oral.said and not held and not v6_oral.asks_about(text)):
            return out
        oral.said = True
        body = str(out.get("spoken") or "")
        lead = v6_record.LEAD if body.startswith(v6_record.LEAD) else ""
        out["spoken"] = " ".join(x for x in (lead, line, body[len(lead):].strip()) if x)
        return out

    def _not_delayed(self, out: dict, text: str) -> bool:
        """A signed card, an arrest and its questions, a failed airway, RSI, or any Pocket turn."""
        return bool(out.get("lane") in ("card", "pocket") or out.get("rule") in (0, "vent") or out.get("card_ids")
                    or out.get("threats") or str(out.get("rule")).startswith(("arrest", "seizure", "allergy", "question"))
                    or v6_rule0.arrest_now(text) or v6_rule0.life_threats(text) or _ARREST_SAID.search(text)
                    or names_a_procedure(self.api, text))

    def _card_speech(self, out: dict, text: str) -> dict:
        """Owner ruling 4, 2026-12-21. A stated rhythm drops the other branch's lines of the cardiac arrest card from
        speech. On a card, "what else" or "what next" speaks the say-back, then only the lines not done that carry a
        drug, word for word, then "The full card is on the screen." Every line stays on the screen. The card for a patient
        not breathing with a pulse speaks every line not done (owner, 2026-12-23)."""
        lines = out.get("lines") or []
        if not lines or not out.get("card_ids"):
            return out
        if out.get("ask"):                      # only the question is said; the cards wait on the screen (owner, 2026-12-26)
            self.unsaid |= set(out["card_ids"])
            return out
        waiting = self.unsaid & set(out["card_ids"])
        self.unsaid -= waiting
        if {ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T} & set(out["card_ids"]):    # bleeding and no pulse: the first line of each
            for cid in out["card_ids"]:                                         # bleeding card, then the arrest card (2026-12-27)
                if cid in (LIMB_T, JUNC_T, SHOCK_T):
                    for ln in v6_rule0.card_lines(v6_rule0.load_card(cid))[1:]:
                        out["spoken"] = " ".join(out["spoken"].replace(ln["text"], " ").split())
        if out.get("whole"):                    # read as it is: the WATCH lines, or the shock card the first time (owner, 2026-12-25)
            self.cards_served = self.cards_served | set(out["card_ids"])
            return out
        drop = set()
        rhythm = getattr(self, "rhythm", None)
        if rhythm and {ARREST, CHILD_ARREST_T} & set(out["card_ids"]):
            other = ARREST_BRANCH["non-shockable" if rhythm == "shockable" else "shockable"]
            drop |= {l["text"] for l in lines if l["text"].startswith(other)}
        new = self._for_the_new_one(out)
        if CHOKING_T in out["card_ids"] and (v6_rule0.unresponsive(self.new_asked["said"]) if new else self.unresponsive):
            card = [l["text"] for l in v6_rule0.card_lines(v6_rule0.load_card(CHOKING_T), pregnant=True)]
            before = set(card[:next(i for i, t in enumerate(card) if t.startswith("Unresponsive: start CPR"))])
            for t in sorted(before, key=len, reverse=True):     # spoken from there on; the whole card is on the screen (2026-12-24)
                out["spoken"] = re.sub(r"\s{2,}", " ", out["spoken"].replace(t, "")).strip()
        if new and not drop:
            return out                          # the whole card for the person just introduced, but for the other rhythm's lines
        asks_next = self.next_card or (self.form is not None and getattr(self.form, "asking", "") == "what next") or _WHAT_ELSE.search(text or "")
        # only as a follow-up: something said done, or this card already served; a first question gets the card
        follow_up = bool(getattr(self.form, "done", None) or self.record.given or _DONE_WORDS.search(text or "")
                         or set(out["card_ids"]) & getattr(self, "_served_before", set())
                         or self.next_card and set(out["card_ids"]) & getattr(self, "cards_served", set()))     # back to the arrest card
        asks_next = bool(asks_next) and follow_up and not new and not waiting
        served = getattr(self, "cards_served", set())
        first = set()                           # each card's first line, the first time it is served (2026-12-21)
        for cid in out["card_ids"]:
            if cid not in served:
                try:
                    lines0 = v6_rule0.card_lines(v6_rule0.load_card(cid))
                except Exception:
                    lines0 = []
                if lines0:
                    first.add(lines0[0]["text"])
        self.cards_served = served if new else served | set(out["card_ids"])
        if asks_next:
            whole = {l["text"] for l in lines if l.get("only_for")}     # this card's lines are all spoken; a newborn's own line
            for t in out.get("threats") or []:  # and a card's with no drug line (owner, 2026-12-23; finding 124)
                own = v6_rule0.card_lines(v6_rule0.load_card(t)) if t in v6_rule0.CARDS else []
                if not any((l.get("tap") and not l["tap"].get("procedure")) or carried(self.api, self.api.names_a_drug(l["text"])) for l in own):
                    whole |= {l["text"] for l in own}
            if NOT_BREATHING_T in out["card_ids"]:
                whole |= {l["text"] for l in v6_rule0.card_lines(v6_rule0.load_card(NOT_BREATHING_T), newborn=True)}
            if LIMB_T in out["card_ids"]:       # every line not done; "still bleeding" starts at its own line (owner, 2026-12-25; finding 151)
                limb = [l["text"] for l in v6_rule0.card_lines(v6_rule0.load_card(LIMB_T))]
                whole |= set(limb)
                if _STILL_BLEEDING.search(text or ""):
                    drop |= set(limb[:next(i for i, t in enumerate(limb) if t.startswith("Still bleeding"))])
            if TRAUMA_ARREST_T in out["card_ids"]:                      # every line not done (owner, 2026-12-25)
                whole |= {l["text"] for l in v6_rule0.card_lines(v6_rule0.load_card(TRAUMA_ARREST_T))}
            # a line carries a drug when it taps one or names one Pocket carries
            drop |= {l["text"] for l in lines
                     if l["text"] not in whole and not (l.get("tap") or carried(self.api, self.api.names_a_drug(l["text"])))} - first
        if not drop:
            return out
        spoken = str(out.get("spoken") or "")
        for t in sorted(drop, key=len, reverse=True):
            spoken = spoken.replace(t, "")
        spoken = re.sub(r"\s{2,}", " ", spoken).strip()
        if asks_next:
            spoken = f"{spoken} {FULL_CARD}".strip()
        out["spoken"] = spoken
        return out

    def _read(self, text: str):
        """The form for this turn, read before routing (v6_form); an empty form when it is off, or when the turn
        answers a question (New patient?, Pocket's), moves a procedure's steps, or is "new patient" alone."""
        import v6_form
        if self.reader is None:
            return v6_form.Form()
        self._drop_for_new(text)
        another = self._open_question() is not None and v6_record.another_person(text) is not None
        if self._open_question() is not None and v6_record.SAME.match(text):
            return v6_form.Form()
        if self.new_asked is not None and (v6_record.YES.match(text) or v6_record.NO.match(text)):
            return v6_form.Form()
        if not another and self.arrest_asked is not None and self._reply("trauma" if self.arrest_asked["ask"] == "trauma" else "age", text) is not None:
            return v6_form.Form()
        if not another and self.age_asked is not None and self._reply("age", text) is not None:
            return v6_form.Form()
        if not another and self.epi_asked is not None and self._reply("epi", text) is not None:
            return v6_form.Form()
        if not another and self.who_asked is not None and self._reply("who", text) is not None:
            return v6_form.Form()
        if not another and self.allergy_asked is not None and (self._reply("allergy", text) is not None or not v6_rule0.life_threats(text)):
            return v6_form.Form()
        if not another and self.pulse_asked is not None and self._reply("pulse", text) is not None:
            return v6_form.Form()
        if not another and self.asked is not None and not self._something_else(text)[0]:
            return v6_form.Form()
        if self.pocket_open or (self.procedure_open and _STEP_WORD.match(text or "")):
            return v6_form.Form()
        fresh, rest = v6_record.new_patient(text)
        ask = rest if fresh else text
        if fresh:
            self.said = []
        if not re.search(r"[A-Za-z0-9]", ask or ""):
            return v6_form.Form()
        intro = another or (self._read_for_another(text)["served"] and v6_record.another_person(text) is not None) or (bool(v6_record.INTRODUCES.search(text)) and not self.record.is_empty())
        self.said = [ask] if intro else self.said + [ask]
        return self.reader.read(self.said)

    def _with_form(self, out: dict) -> dict:
        """a. The answer starts by saying back what the form read; b. a card's done lines are marked and not
        spoken. An empty form changes nothing (d)."""
        import v6_form
        f = self.form
        out = v6_form.apply_to_card(out, self._done_by_code(out, f))
        if f.empty():
            return out
        out["heard"] = f.line()
        back = f.said_back()
        if out.get("lane") == "record" or not back or out.get("ask"):
            return out
        for key, sep in (("spoken", " "), ("written", "\n")):
            body = str(out.get(key) or "")
            lead = next((x for x in (v6_record.ASK_NEW, v6_record.LEAD)
                         if body == x or body.startswith(x + " ") or body.startswith(x + "\n")), "")
            rest = body[len(lead):].strip()
            out[key] = sep.join(x for x in (lead, back, rest) if x)
        return out

    def _done_by_code(self, out: dict, f):
        """The form with what the medic's own words say was given, read by code, so no model is needed (owner, 2026-12-23). What
        was done counts for "what next". For a person just introduced, only this turn's words count."""
        import v6_form
        new = self._for_the_new_one(out)
        gave, did = stated_given(self.api, self._text), stated_done(self._text)
        if not new:
            fresh, rest = v6_record.new_patient(self._text)
            if fresh:
                gave, did = stated_given(self.api, rest), stated_done(rest)
            out_of = stated_out(self.api, rest if fresh else self._text)
            gave = {**gave, **out_of}
            if self.new_asked is None:          # while "New patient?" is open, whose it is is not known
                self.gave.update({k: v for k, v in gave.items() if k in out_of or self.gave.get(k, v)["how"] == "given"})
                self.did.update(did)
            gave, did = {**gave, **self.gave}, {**self.did, **did}
            if not {ARREST, CHILD_ARREST_T} & set(out.get("card_ids") or []):       # maxed or run out counts on the arrest cards
                gave = {k: v for k, v in gave.items() if v["how"] != "not available"}
        extra = [*gave.values(), *(did.values() if self.next_card else ())]
        known = {d["name"] for d in f.done}
        return v6_form.Form(done=[*f.done, *(d for d in extra if d["name"] not in known)])

    def _turn_all(self, text: str) -> dict:
        self._was_asked = self.asked["id"] if self.asked else None
        self.passages_only = False
        self._drop_for_new(text)
        question = self._open_question()
        if question is not None and v6_record.SAME.match(text):     # it answers no clinical question (finding 108)
            if self.new_asked is None:
                return self._ask_again(question)
            return self._ask_again(question, self._answered_new("same patient"))
        if question is not None and v6_record.another_person(text) is not None:
            return self._another(text, question)
        if self.who_asked is not None:
            out = self._answered_who(text)
            if out is not None:
                return out
        if self.age_asked is not None:
            out = self._answered_age(text)
            if out is not None:
                return out
        if self.epi_asked is not None:
            out = self._answered_epi(text)
            if out is not None:
                return out
        if self.allergy_asked is not None:
            out = self._answered_allergy(text)
            if out is not None:
                return out
        if self.pulse_asked is not None:
            out = self._answered_pulse(text)
            if out is not None:
                return out
        if self.seizure_asked is not None:
            out = self._answered_seizure(text)
            if out is not None:
                return out
        if self.arrest_asked is not None:
            out = self._answered_arrest(text)
            if out is not None:
                return out
        if self.asked is not None:
            out = self._answered_list(text)
            if out is not None:
                return out
        elif self.answered is not None and question is None:
            out = self._changed_answer(text)
            if out is not None:
                return out
        if self.new_asked is not None:
            out = self._answered_new(text)
            if out is not None:
                return out
        if self.new_asked is None and self.pocket_open and str(self.last_pocket.get("text") or "").startswith(POCKET_ASKS_ADULT) and self._reply("age", text) == "unsure":
            self._is_not_sure()                 # Pocket's own way to ask it: the same answer (finding 167)
            out = self._to_pocket(Route(1, "pocket", "child", "a Pocket question is open"))
            out["record"] = self.record.as_dict()
            return out
        if self.who == "unsure" and self.new_asked is None and v6_record.another_person(text) is None:
            out = self._who_now(text)
            if out is not None:
                return out
        fresh, rest = v6_record.new_patient(text)
        if fresh:
            self._new_patient()
            if not re.search(r"[A-Za-z0-9]", rest):
                return {"rule": "new patient", "lane": "record", "label": None, "written": v6_record.CLEARED,
                        "spoken": v6_record.CLEARED, "summary": None, "pocket": None, "model_called": False,
                        "record": self.record.as_dict()}
            out = self._turn(rest)
            out["spoken"] = f"{v6_record.LEAD} {out['spoken']}"
            out["written"] = f"{v6_record.LEAD} {out['written']}"
            out["new_patient"] = True
            return out
        asked = self._introduced(text)
        if asked is not None:
            return asked
        return self._turn(text)

    # ── mother or baby (owner, 2026-12-23) ──
    def _settle_who(self, text: str) -> Optional[str]:
        """The turn read for the one it is about, once a birth was said and someone is not breathing or has no pulse; None
        when it is not clear who. Every other turn is as it was said."""
        if self.who is None and (self.birth or v6_rule0.birth_said(text)):
            self.birth = f"{self.birth}, {text}".strip(" ,")
        if not self.birth:
            return text
        who = v6_rule0.who_said(text) or v6_rule0.who_said(self.birth)
        if who is None:
            return text
        if who == "ask":
            return None
        return self._is_the(who, text if v6_rule0.birth_said(text) or who == "mother" or v6_rule0.newborn(text) else f"newborn, {text}")

    def _is_the(self, who: str, text: str) -> str:
        self.who, self.birth, self.newborn, self.both_asked = who, "", who == "baby", False
        self.who_count, self.who_words = 0, ""
        self.age_class = "child" if who == "baby" else "adult"
        self.age_said = True
        return v6_rule0.about(text, who)

    def _answered_who(self, text: str) -> Optional[dict]:
        said, then, who = self.who_asked, self.who_then, self._reply("who", text)
        self.who_asked = self.who_then = None
        if then is not None and who not in ("mother", "baby"):      # a dose waits: it is never guessed whose it is
            if self._other_turn("who", text):
                return None
            self.who_asked, self.who_then = said, then
            return self._plain(v6_rule0.WHO_ASK, "mother or baby?")
        if who == v6_reply.BOTH:
            return self._ask_who([])
        if who is None:                         # another turn: read for itself; asked again while it is still not clear
            return None
        said = self._is_the(who, said)
        if then is not None and who == "mother":
            self.record.note(said)
            self._patient_from(said)
            return then()
        return self._turn(said)

    # ── "Mother or baby?" not understood twice in an arrest (owner, 2026-12-28; finding 171) ──
    def _ask_who(self, threats: list, text: str = "") -> dict:
        """"Mother or baby?", after another life threat's card. An arrest is asked about twice, and then opens both cards."""
        self.who_count += 1
        if self.who_count > 2 and (v6_rule0.arrest_now(self.birth) or v6_rule0.pulse_said(self.birth) == "no"):
            words = self.birth
            said = self._is_the("mother", words)
            self.record.note(said)
            self.pulse, self.no_breath = "no", True
            out = self._mother_and_baby(said, threats)
            self.who, self.who_words = "unsure", words
            return out
        if self.who_count > 2 and v6_rule0.not_breathing(self.birth):    # no word of a pulse: it is asked (owner, 2027-01-01)
            words = self.birth
            self.who, self.who_words, self.birth, self.both_asked = "unsure", words, "", True
            return self._ask_pulse(words, v6_rule0.decide(threats, text) if threats else None)
        if threats:                             # another life threat's card is never delayed by the question
            out = self._serve(text, v6_rule0.decide(threats, text))
            out["spoken"], out["written"] = f"{out['spoken']} {v6_rule0.WHO_ASK}", f"{out['written']}\n\n{v6_rule0.WHO_ASK}"
        else:
            self._close_pocket()
            out = self._plain(v6_rule0.WHO_ASK, "mother or baby?")
        self.who_asked = self.birth
        return out

    def _mother_and_baby(self, said: str, threats=()) -> dict:
        """The mother's arrest card, with the newborn's line under it on the screen. No other line of the child's card, and no button of it."""
        found = v6_rule0.rule0(said, bool(self.record.mechanism))
        threats = [t for t in threats if t not in (ARREST, CHILD_ARREST_T)]
        hers = TRAUMA_ARREST_T if found is not None and TRAUMA_ARREST_T in found.threats else ARREST
        out = self._serve(said, v6_rule0.decide([hers, *(t for t in threats if t in v6_rule0.CARDS)], said))
        card = v6_rule0.load_card(CHILD_ARREST_T)
        out["lines"] = [*out["lines"], *(ln for ln in v6_rule0.card_lines(card, newborn=True) if ln.get("only_for"))]
        out["written"] = f"{out['written']}\n\n{v6_rule0._written([card], only_newborn=True)}"
        out["card_ids"] = [*out["card_ids"], CHILD_ARREST_T]
        out["record"] = self.record.as_dict()
        return out

    def _who_now(self, text: str) -> Optional[dict]:
        """Both cards were shown, and now the turn names the mother or the baby: that one's card."""
        who = self._reply("who", text)
        return self._turn(self._is_the(who, f"{self.who_words}, {text}")) if who in ("mother", "baby") else None

    # ── a stated time that may be the patient's age (owner, 2026-12-24) ──
    def _note_age(self, text: str) -> None:
        if v6_rule0.arrest_age(text) is not None:
            self.age_unclear = False
        elif v6_ages.unclear(text):
            self.age_unclear = True

    def _age_open(self) -> bool:
        """A time was stated that may be his age, and nothing else says whether he is an adult or a child."""
        p = self.record.patient
        return self.age_unclear and not (self.child_dose or self.newborn or self.age_said or self.record.age_years is not None or p.child_said or p.adult_said)

    def _ask_age(self, again) -> dict:
        self.age_asked = {"again": again}
        return self._plain(ASK_AGE, "adult or child?")

    def _answered_age(self, text: str) -> Optional[dict]:
        question, asked = self._open_question(), self.age_asked
        if question[0] != "age_asked":
            return None
        reply, low = self._reply("age", text), self.record.under_40
        self.age_asked = None
        missed = reply in (None, v6_reply.BOTH) and not self._other_turn("age", text)
        if missed and not asked.get("missed"):          # not understood: asked once more (owner, 2026-12-27)
            self._note_only(v6_reply.his_own(text))
            if asked.get("low") and not self.record.under_40 and self.record.weight_kg is not None:
                return asked["again"]("")       # "he's 80 kg": the weight that was asked about is corrected
            self.age_asked = {**asked, "missed": True}
            return self._ask_again(self._open_question())
        teen = reply == "teen"                  # 12 to 17: the weight-based child dose
        if teen and not self._open_arrest():
            reply = "child"
        if self._open_arrest() and (missed or teen or reply == "unsure"):       # the adult card, the child's dose
            self.child_dose, self.age_unclear = True, False
            if self.arrest["kind"] == "age":
                self.arrest["kind"] = "medical"
            return asked["again"]("")
        if reply == "unsure":
            self._is_not_sure()
            return asked["again"]("")
        if reply in (None, v6_reply.BOTH):      # another turn: read for itself; asked again when a card or a dose needs it
            return None
        reply = _age_words(text, reply)
        self.age_class, self.age_said, self.age_unclear = v6_rule0.arrest_age(reply), True, False
        self._note_newborn(reply)
        self._patient_from(reply)
        if self.age_class == "adult":
            self._adult_answered(text, low)
        return asked["again"](reply)

    def _turn(self, text: str) -> dict:
        read = self._settle_who(text)
        if read is None:
            other = v6_rule0.rule0(text)
            return self._ask_who([t for t in (other.threats if other else ()) if t not in (ARREST, CHILD_ARREST_T)], text)
        text = read
        if self.pocket_open and _ANAPHYLAXIS_USE.fullmatch(text.strip()) and re.search(r"which indication.*\banaphylaxis\b", str(self.last_pocket.get("text") or ""), re.I | re.S):
            said = self.pocket_said
            if {n.get("drug") for n in carried(self.api, self.api.names_a_drug(said))} == {"epinephrine"}:       # another drug: the card, epinephrine first
                if _INFUSION.search(said):      # the dose, not the card (owner, 2026-12-25): the card's own, IM, unless the medic asked for another
                    r = self._card_route("epinephrine", "anaphylaxis infusion", None)
                elif _IV_SAID.search(said) or re.search(r"\bneb\w*", said, re.I):
                    r = Route(1, "pocket", "anaphylaxis", "the use Pocket asked for")
                else:
                    r = self._card_route("epinephrine", "anaphylaxis", "IM")
                out = self._to_pocket(r)
                out["record"] = self.record.as_dict()
                return out
        if self.pocket_open and (_ARREST_USE.fullmatch(text.strip()) if self.threat is not None and TRAUMA_ARREST_T in self.threat[0].threats else _CARDIAC_USE.fullmatch(text.strip())) \
                and re.search(r"which indication.*\barrest\b", str(self.last_pocket.get("text") or ""), re.I | re.S):
            out = self._to_pocket(Route(1, "pocket", "cardiac arrest", "the use Pocket asked for"))      # not the card again (2026-12-25)
            out["record"] = self.record.as_dict()
            return out
        if self.pocket_open and _V_FIB_USE.fullmatch(text.strip()) and re.search(r"which indication.*\bv-?\s?fib\b", str(self.last_pocket.get("text") or ""), re.I | re.S):
            out = self._to_pocket(Route(1, "pocket", text, "the use Pocket asked for"))      # "amiodarone dose", "v fib": as before finding 150
            out["record"] = self.record.as_dict()
            return out
        self._childs_weight(text)
        self.record.note(text)
        self._note_newborn(text)
        self._note_age(text)
        self._note_places(text)
        over = self._over_now(text)             # the open card's problem is said to be over (owner, 2026-12-25)
        read = v6_over.without(text, over) if over else text
        self.age_said = self.age_said or v6_rule0.arrest_age(text) is not None
        if v6_rule0.arrest_age(text) is not None:
            self.age_class, self.child_dose = v6_rule0.arrest_age(text), False
            if self.arrest is not None and self.arrest["kind"] == "age":
                self.arrest["kind"] = "medical"
        decision = self._for_the_patient(v6_rule0.rule0(read, bool(self.record.mechanism)), read)
        if over:
            left = [t for t in (decision.threats if decision else ()) if t not in ({*over, ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T} if ARREST in over else over)]
            decision = v6_rule0.decide(left, read)
        else:
            decision = self._came_back(text, decision)
        if decision is not None and _FOR_V_FIB.search(text) and not v6_rule0.arrest_now(_FOR_V_FIB.sub(" ", text)) and self._drug_asked(text):
            decision = v6_rule0.decide([t for t in decision.threats if t not in (ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T)], text)      # "amiodarone for v fib" is its dose
        decision = self._bleeding_place(text, decision, over)
        decision = self._allergic(text, decision) if ANAPHYLAXIS_T not in over else decision
        decision = self._decompressed(text, decision)
        seizure = v6_rule0.seizure_state(text, open_seizure=self._seizure_open())
        if seizure == "over":
            self._seizure_over()
        decision = self._choking(text, decision)
        slow = self._slow(text)
        breathless = v6_rule0.not_breathing(text) or self._gasping_unresponsive(text) or slow
        lost = self.arrest_kind is not None and self.pulse is not None and decision is None and v6_over.pulse_lost(text) and not v6_rule0.arrest_now(text)
        arrested = self._arrest_open()
        if self.pregnant and not (over or breathless or arrested) and v6_pulse.only_heartbeat(text) and not self._drug_asked(text):
            left = [t for t in (decision.threats if decision else ()) if t not in (ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T)]
            return self._ask_pulse(text, v6_rule0.decide(left, text), breathes=True)       # hers, or the unborn baby's? (owner, 2026-12-26)
        pulse = self._pulse_now(text, breathless)
        if decision is None and not over and not breathless and (self.arrest_kind is None or arrest_rhythm(text) == "shockable") and not self.pulse_back and self.rhythm == "shockable" and self.pulse == "no" \
                and (v6_rule0.pulse_said(text) == "no" or arrest_rhythm(text) == "shockable") and not self._drug_asked(text):
            return self._no_pulse(f"no pulse, {text}")       # "v tach", then "can't feel a pulse", in either order (owner, 2026-12-25)
        if lost:                                # "we lost him again": the arrest card opens again
            return self._no_pulse(text)
        if over:
            out = self._after_over(text, over, decision, breathless)
            if out is not None:
                return out
            text = text if SEIZURE_T in over else read or text      # "pulse is back, TXA dose": the dose
        elif arrested and decision is None and not breathless and (v6_over.breathes(text) or v6_over.awake(text) or v6_over.better(text)) and not self._asks_more(text):
            return self._ask_pulse(text, None)  # an arrest that sounds over, and no pulse said
        if decision is not None and {*v6_over.BLEEDING, SHOCK_T, v6_rule0.HEAD_T, v6_rule0.EYE_T} & set(decision.threats):
            self.bled = True
        dose = self._arrest_dose(text, decision)
        if dose is not None:
            return dose
        if self._bleeding_after_arrest(decision):       # as "bleeding bad", then "no pulse" asks (owner, 2026-12-27)
            out = self._serve(text, decision)
            out["spoken"], out["written"] = f"{out['spoken']} {ASK_TRAUMA}", f"{out['written']}\n\n{ASK_TRAUMA}"
            self.arrest_asked = {"text": self.arrest["said"], "ask": "trauma"}
            return out
        if decision is not None and TRAUMA_ARREST_T in decision.threats:
            return self._traumatic_arrest(text, decision)     # an arrest turn that names its trauma (2026-12-21)
        epi = self._childs_epinephrine(text, decision)
        if epi is not None:
            return epi
        if decision is not None and decision.pocket_say and self._age_open():      # a failed airway's steps are not the same for a child
            return self._ask_age(lambda who: self._turn(f"{text}, {who}"))
        own = self._own_dose(text) if decision is None else None
        if own is not None:
            return own
        if decision is not None and (ARREST in decision.threats or CHILD_ARREST_T in decision.threats):
            early = self._arrest_checks(text, decision)     # a child too: trauma asks (owner, 2026-12-21)
            if early is not None:
                early["record"] = self.record.as_dict()
                return early
            if self.who == "unsure":            # "he's in v-fib": still both cards
                return self._mother_and_baby(text, decision.threats)
            return self._serve(text, decision)
        choking = decision is not None and CHOKING_T in decision.threats       # no pulse question (owner, 2026-12-23)
        if breathless and not choking and not (decision is not None and decision.pocket_say) and (slow or not self._drug_asked(text)):
            if pulse == "no":
                return self._no_pulse(text)
            return self._not_breathing(text, decision) if pulse == "yes" else self._ask_pulse(text, decision)
        if seizure == "past" and not (decision is not None and (
                decision.pocket_say or ARREST in decision.threats or CHILD_ARREST_T in decision.threats)):
            return self._ask_seizure(text, decision)
        if self._allergy_unclear(text, decision):
            return self._ask_allergy(text, decision)
        if decision is None and not over and self.pulse is None and not self.no_breath and v6_pulse.wrist_only(text) and not self._asks_more(re.sub(r"(?i)\bcan(?:'t|\u2019t|t|not)\b", " ", text)):
            return self._ask_pulse(text, None, breathes=True)       # "no radial pulse" (owner, 2026-12-26)
        if not (over or self.new_asked or self._arrest_open()):
            out = self._shock_after_bleeding(text, decision) or self._heavy_after_no(text, decision)
            if out is not None:
                return out
        ask = v6_questions.due(self, text, decision) if not (over or self.new_asked or self.elsewhere or self._arrest_open()) else None
        if ask is not None and not v6_rule0.bleeds_elsewhere(text) and (decision is not None or not self._asks_more(text)):
            return self._ask_list(ask, text)
        return self._serve(text, decision)

    # ── the signed list of clarifying questions (owner, 2026-12-26; v6_questions) ──
    def _ask_list(self, qid: str, text: str, again: bool = False) -> dict:
        """A question of the list: its words are said; the cards it shows are on the screen under it."""
        q = v6_questions.get(qid)
        if q["shows"]:
            out = self._serve(text, v6_rule0.decide(q["shows"], text))
            self.bled = True
            out["spoken"], out["written"] = q["words"], f"{q['words']}\n\n{out['written']}"
        else:
            self._close_pocket()
            self._patient_from(text)
            out = self._plain(q["words"], f"question: {qid}")
        out["ask"] = v6_questions.ask(qid)
        self.asked = {"id": qid, "text": text, "again": again}
        self.answered, self.said_no = None, False
        return out

    def _something_else(self, text: str) -> tuple:
        """(the turn is not a reply to the open question, the answers it gives): no pulse, another life threat, a drug, the bleeding stopped.
        What it does not answer is something else when it names a new problem or asks something."""
        places = v6_rule0.bleeding_places(_NEXT_ONLY.sub(" , ", text), reply=True)
        decision = v6_rule0.rule0(text, bool(self.record.mechanism))
        threats = set(decision.threats if decision else ()) - {LIMB_T, JUNC_T, v6_rule0.HEAD_T, v6_rule0.EYE_T}
        if threats - {SHOCK_T} or SHOCK_T in threats and "torso" not in places or v6_rule0.arrest_now(text) or v6_pulse.absent(text) or v6_rule0.pulse_said(text) \
                or v6_rule0.not_breathing(text) or v6_rule0.slow_breathing(text) or v6_rule0.seizure_state(text) or self._over_now(text) or self._drug_asked(text) \
                or (v6_allergy.triggers(text) and v6_allergy.signs(text)[0]) or v6_rule0.is_ventilator_question(text) \
                or v6_pressure.low(text) or _INTO_SHOCK.search(text):
            return True, None
        if _PREGNANT_OR_OUT.search(text) and not v6_rule0.bleeds_elsewhere(text):     # the question stays (owner, 2026-12-27)
            return False, v6_questions.read(self.asked["id"], text, places) if places else ("stays",)
        if _BREATHING.search(text) and not _BLOOD.search(text):
            return True, None
        if v6_reply.QUESTION.match(text) and len(text.split()) > 2 and not v6_over.asks_next(text) \
                and not (self.asked["id"] == "bleeding_heavy" and _WHY_STILL.match(text)):      # "what drugs for leg pain" is no reply
            return True, None
        reply = v6_questions.read(self.asked["id"], text, places)
        if reply is not None:
            return False, reply
        if v6_questions.not_heard(self.asked["id"], text):
            return False, None
        return bool(v6_over.new_problem(text, v6_over.BLEEDING) or v6_over.asks_next(text) or self._asks_more(text) or names_a_procedure(self.api, text)), None

    def _answered_list(self, text: str) -> Optional[dict]:
        """The reply to the list's open question. None: something else, read for itself, and the question is dropped."""
        asked, self.asked = self.asked, None
        if self.pocket_open:                    # a card's button was tapped: this turn is Pocket's
            return None
        self.asked = asked
        other, reply = self._something_else(text)
        self.asked = None
        if other:
            return None
        self._note_only(text)
        if v6_bleeding.denied(text) and asked["id"] == "bleeding_place":      # "no major bleeding": no card behind it either (owner, 2026-12-28)
            return self._none_bleeding(text)
        if reply == ("stays",):                 # "he passed out", "she's pregnant": noted, and asked again
            return self._ask_list(asked["id"], asked["text"], again=asked["again"])
        if reply is None and not asked["again"]:
            return self._ask_list(asked["id"], asked["text"], again=True)
        twice = v6_questions.get(asked["id"]).get("not_understood_twice")
        if reply is None and twice:             # both cards, and no second question (owner, 2026-12-27)
            self.settled |= {q["id"] for q in v6_questions.LIST["questions"]}
            self.bled = True
            return self._serve(asked["text"], v6_rule0.decide(twice["cards"], asked["text"]))
        self.places = v6_rule0.bleeding_places(_NEXT_ONLY.sub(" , ", text), reply=True) or self.places
        return self._open_answer(asked["id"], reply or ("not_sure",), asked["text"], text)

    def _none_bleeding(self, text: str) -> dict:
        """Bleeding is denied under "Where is the bleeding?": nothing more is asked of it, and "now it won't stop" asks again."""
        self.said_no, self.places, self.bled = True, set(), False
        left = [t for t in (self.threat[0].threats if self.threat is not None else ()) if t not in (LIMB_T, JUNC_T)]
        self.threat = (v6_rule0.decide(left, self.threat[1]), self.threat[1]) if left else None
        return self._serve(text, None)

    def _open_answer(self, qid: str, reply: tuple, said: str, text: str) -> dict:
        """What the file says these answers open."""
        self.settled.add(qid)
        if v6_questions.ELSEWHERE in reply:     # "his nose": the search, as before, and no bleeding card behind it
            self.elsewhere, self.threat, self.places = True, None, set()
            return self._serve(text, None)
        opens = [v6_questions.answer(qid, a)["opens"] for a in reply]
        if any(o.get("search") for o in opens):
            self.said_no = True
            return self._serve(said, None)
        following = next((o["ask"] for o in opens if o.get("ask")), None)
        if following is not None and not self.places:
            return self._ask_list(following, said)
        threats = self._place_threats() if following is not None else self._threats_of(reply)
        self.bled = True
        out = self._serve(f"{said}, {text}", v6_rule0.decide(threats, f"{said}, {text}"))
        self.answered = said
        return out

    def _changed_answer(self, text: str) -> Optional[dict]:
        """"No, his groin", "and his leg too", or a second button: the answer to "where" is changed (owner, 2026-12-27)."""
        places = v6_rule0.bleeding_places(_NEXT_ONLY.sub(" , ", text), reply=True) - {"other"}
        buttons = {a["button"].lower() for a in v6_questions.get("bleeding_place")["answers"]}
        tapped = text.strip(" .!").lower() in buttons
        adds = bool(_ADDS.search(text))
        if not places or v6_record.another_person(text) is not None or v6_record.new_patient(text)[0] or self.pocket_open \
                or self._drug_asked(text) or self._asks_more(text) or self._over_now(text) or v6_rule0.arrest_now(text) \
                or _BREATHING.search(text):
            return None
        said_of = _LEAD_IN.sub("", text)        # only words about the place: "and check his head" is an order
        if not (tapped or v6_bleeding.place_only(said_of, v6_rule0.PLACE) or _BLOOD.search(text)):
            return None
        if not (tapped or _CHANGES.search(text)) or adds:
            places |= self.places - {"other"}       # "and his leg too", or a bare second place: both
        said = self.answered
        self.places, self.elsewhere, self.bled = places, False, True
        self._note_only(text)
        out = self._serve(said, v6_rule0.decide(self._place_threats(), said))
        self.answered = said
        return out

    def _shock_after_bleeding(self, text: str, decision) -> Optional[dict]:
        """"Bleeding bad", then "BP 80/40" or "he's going into shock": as in one message (owner, 2026-12-27)."""
        bleeding = self.bleeding_card_open()
        if not (bleeding or "bleeding_heavy" == getattr(self, "_was_asked", None)) or self._drug_asked(text) \
                or decision is not None and set(decision.threats) - {SHOCK_T} or not (v6_pressure.low(text) or _INTO_SHOCK.search(text)):
            return None
        together = v6_rule0.rule0(f"bleeding bad, {text}", bool(self.record.mechanism))
        if together is None or SHOCK_T not in together.threats:
            return None
        said = f"{self.threat[1] if bleeding else 'bleeding bad'}, {text}"
        self.bled = True            # a place already said keeps its card beside the shock card
        return self._serve(said, v6_rule0.decide([*(self._place_threats() if self.places - {"other"} else ()), SHOCK_T], said))

    def _heavy_after_no(self, text: str, decision) -> Optional[dict]:
        """After "No" to "Is it heavy", "now it won't stop" asks where (owner, 2026-12-27)."""
        if not self.said_no or decision is not None or self._asks_more(text) or v6_questions.how_heavy(text) != "yes" \
                or not _BLEEDS_AGAIN.search(text) or _BREATHING.search(text) or re.search(r"\b(?:breath\w*|pain|head|swell\w*|seiz\w*)\b", text, re.I):
            return None
        self.said_no = False
        said = f"bleeding, {text}"
        return self._serve(said, v6_rule0.decide(self._place_threats(), said)) if self.places else self._ask_list("bleeding_place", said)

    def bleeding_card_open(self) -> bool:
        return self.threat is not None and bool({LIMB_T, JUNC_T, SHOCK_T, TRAUMA_ARREST_T} & set(self.threat[0].threats))

    def _place_threats(self) -> list:
        """The cards for the place he is known to bleed from, as the list's answers open them."""
        return self._threats_of(self.places - {"other"} or {"not_sure"})

    @staticmethod
    def _threats_of(answers) -> list:
        """What the list's answers open: their cards, or the words for the head or the eye."""
        out = []
        for a in answers:
            out += v6_questions.answer("bleeding_place", a)["opens"].get("cards") or [{"head": v6_rule0.HEAD_T, "eye": v6_rule0.EYE_T}[a]]
        return out

    def _note_places(self, text: str) -> None:
        """A place already said is never asked for: kept from any turn that says a wound or bleeding there."""
        if self.threat is not None and v6_record.another_person(text) is not None or not v6_bleeding.says_wound(text) or v6_record._ASKS.search(_NEXT_ONLY.sub(" , ", text)):
            return
        said = v6_rule0.bleeding_places(text, bleeding=True) or v6_rule0.bleeding_places(text)
        if said:
            self.places, self.elsewhere = said, False
        elif v6_rule0.bleeds_elsewhere(text):
            self.elsewhere = True
    def _bleeding_after_arrest(self, decision) -> bool:
        threats = set(decision.threats) if decision is not None else set()
        return self._open_arrest() and self.arrest["kind"] == "medical" and self.new_asked is None and not decision_has_arrest(threats) \
            and bool(threats & {LIMB_T, JUNC_T, SHOCK_T}) and self.not_trauma != (tuple(self.record.mechanism), True)

    # ── the problem is over (owner, 2026-12-25; v6_over) ──
    def _arrest_open(self) -> bool:
        """An arrest was said, and no pulse since."""
        return self.pulse == "no"

    def _over_now(self, text: str) -> tuple:
        """The threats this turn says are over: adult_cardiac_arrest stands for any arrest. Only of a card this patient was shown, or an
        arrest the turn itself names. Another person's pulse says nothing of his."""
        if v6_record.another_person(text) is not None:
            return ()
        out = []
        if v6_over.pulse_back(text) and (self._arrest_open() or v6_over.arrest_before(text) or self.arrest_kind and v6_over.said_back(text)):
            out.append(ARREST)
        shown = {*(self.threat[0].threats if self.threat is not None else ()), *(self.over or ())} - {ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T, v6_rule0.HEAD_T, v6_rule0.EYE_T}
        return tuple(out + [t for t in v6_rule0.THREATS if t in shown and v6_over.over(t, text, self.allergy_signs)])

    def _after_over(self, text: str, over: tuple, decision, breathless: bool) -> Optional[dict]:
        """That card is closed. A traumatic arrest goes on to the hemorrhagic shock card at once. None: the turn says more, and is answered
        for that (another life threat, not breathing, a question)."""
        arrest = ARREST in over
        trauma = arrest and (self.arrest_kind == "trauma" or v6_rule0.trauma_now(text) or not self.arrest_kind and bool(self.record.mechanism or self.bled))
        closed = {*over, ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T} if arrest else set(over)
        was = self.threat
        left = [t for t in (was[0].threats if was is not None else ()) if t not in closed]
        if trauma:
            left.append(SHOCK_T)
            self.arrest_kind = "trauma"
        elif arrest:
            self.arrest_kind = self.arrest_kind or "medical"
        if NOT_BREATHING_T in over and self.arrest_kind == "trauma" and self.pulse_back:
            left.append(SHOCK_T)                # his arrest was traumatic: that card is next
        if ANAPHYLAXIS_T in over:
            self.allergy_signs = set()
        said = was[1] if was is not None else text
        now = v6_rule0.decide(left, said)
        self.threat, self.over = ((now, said) if now is not None and now.cards else None), over
        if arrest:
            self.arrest, self.child_dose = None, False
        self.closed |= set(over)
        if self.new_asked is not None and self.new_asked.get("another"):       # he is the one just introduced: "yes" keeps it so
            self.new_asked["ended"] = (self.threat, self.over, self.arrest_kind)
        if breathless:
            return None
        if decision is not None:
            return self._serve(text, v6_rule0.decide([*decision.threats, SHOCK_T], text)) if trauma else None
        if trauma and not self._drug_asked(text):
            self._close_pocket()
            return {**self._serve(text, now), "whole": True}
        if self._asks_more(v6_over.without(text, over)):
            return None
        if SEIZURE_T in over:
            self._seizure_over()
        if {SEIZURE_T, CHOKING_T} & set(over):
            return None                         # as before: the search, and never the card
        self._close_pocket()
        self._patient_from(text)
        asks_next = bool(_NEXT_ONLY.search(text)) or self.form.asking == "what next"
        if self.threat is not None and asks_next:
            card = self._serve(self.threat[1], self.threat[0])
            line = PULSE_BACK_SAID if arrest else BREATHING_AGAIN_SAID if NOT_BREATHING_T in over else None
            self.next_card = True
            return {**card, "spoken": f"{line} {card['spoken']}", "written": f"{line}\n\n{card['written']}"} if line else card
        return self._is_over(text)

    def _is_over(self, text: str) -> Optional[dict]:
        """What is said once it is over: the owner's line, or the card's WATCH lines and its line to evacuate. The whole card stays on the
        screen."""
        if {SEIZURE_T, CHOKING_T} & set(self.over):
            return None
        if ARREST in self.over or NOT_BREATHING_T in self.over:
            line = PULSE_BACK_SAID if ARREST in self.over else BREATHING_AGAIN_SAID
            return self._plain(line, "arrest: pulse back" if ARREST in self.over else "arrest: breathing again")
        out = v6_rule0.answer(v6_rule0.decide(self.over, text), None)
        read = []
        for t in v6_rule0.THREATS:
            lines = v6_rule0.card_lines(v6_rule0.load_card(t)) if t in self.over else []
            read += [ln["text"] for ln in (self._still_matter(t) if t in self.over else [])] + [ln["text"] for ln in lines if ln["section"] == "watch"] + [ln["text"] for ln in lines if ln["text"].startswith("Evacuate urgently")]
        return {**out, "spoken": " ".join(read), "whole": True, "route": "the problem is over: its WATCH lines", "record": self.record.as_dict()}

    def _still_matter(self, threat: str) -> list:
        """The signed lines of a card that still matter once its problem is over, but for what the medic said was done (finding 146)."""
        import v6_form
        starts, done = v6_over.STILL_MATTERS.get(threat), v6_form.Form(done=[*{**self.did, **stated_done(self._text)}.values()])
        return [ln for ln in v6_rule0.card_lines(v6_rule0.load_card(threat)) if ln["text"].startswith(starts) and not v6_form._mark(threat, ln["text"], done)] if starts else []

    def _with_what_still_matters(self, out: dict) -> dict:
        """"What next" with another card open: those lines are read after it, and shown with their sources."""
        if not self.next_card or out.get("lane") != "card" or out.get("whole"):
            return out
        shown = {ln["text"] for ln in out.get("lines") or []}
        more = [ln for t in v6_rule0.THREATS if t in self.closed and t not in (out.get("threats") or ()) for ln in self._still_matter(t) if ln["text"] not in shown]
        if not more:
            return out
        spoken, tail = out["spoken"], ""
        if spoken.endswith(FULL_CARD):
            spoken, tail = spoken[:-len(FULL_CARD)].strip(), f" {FULL_CARD}"
        written = "\n".join("\n".join([ln["text"], *(f"  Source: {s}" for s in ln["sources"])]) for ln in more)
        return {**out, "lines": [*out["lines"], *more], "spoken": " ".join([spoken, *(ln["text"] for ln in more)]) + tail, "written": f"{out['written']}\n\n{written}"}

    def _asks_more(self, text: str) -> bool:
        """The turn asks something beside "what next"."""
        rest = re.sub(r"[\s,]*\?+", " ", _NEXT_ONLY.sub(" , ", text)) if _NEXT_ONLY.search(text) else text
        return bool(v6_record._ASKS.search(rest) or _DOSE_QUESTION.search(rest)) or self._drug_asked(rest)

    def _bleeding_place(self, text: str, decision, over: tuple):
        """Heavy bleeding (owner, 2026-12-26). No place said gives both bleeding cards; "his leg", "left arm" or "the groin" after it is the
        card for that place, and a place already known is kept. "TXA for a bad bleed" is still that dose."""
        cards = (LIMB_T, JUNC_T)
        if v6_record.another_person(text) is not None:
            return decision
        was = self.threat[0].threats if self.threat is not None else ()
        listed = v6_questions.signed() and not self.elsewhere
        if decision is None and listed and not over and not self.pocket_open and not self._arrest_open() and v6_bleeding.alone(text) and not self._asks_more(text) and (self.places or set(cards) <= set(was)) \
                and not (LIMB_T in was and _STILL_BLEEDING.search(text)):
            return v6_rule0.decide(self._place_threats(), text)      # "gunshot to the leg", then "he's bleeding"
        if decision is None:
            both = set(cards) <= set(was) and not v6_rule0.PLACE.search(self.threat[1])
            if not both or over or not v6_bleeding.place_only(_NEXT_ONLY.sub(" ", text), v6_rule0.PLACE):
                return None
            others = [t for t in was if t not in cards]
            self.places = v6_rule0.bleeding_places(_NEXT_ONLY.sub(" , ", text)) or self.places
            return v6_rule0.decide([*others, *v6_rule0.life_threats(f"bleeding out, {text}")], text)
        if v6_rule0.heavy_bleeding_only(text) and self._drug_asked(text):
            return v6_rule0.decide([t for t in decision.threats if t not in (*cards, v6_rule0.HEAD_T, v6_rule0.EYE_T)], text)
        if set(cards) <= set(decision.threats) and listed and self.places and not v6_rule0.PLACE.search(text) and not (LIMB_T in was and _STILL_BLEEDING.search(text)):
            return v6_rule0.decide([*(t for t in decision.threats if t not in cards), *self._place_threats()], text)      # said before
        if set(cards) <= set(decision.threats) and v6_bleeding.heavy(text) and not v6_rule0.PLACE.search(text):
            others, place = [t for t in decision.threats if t not in cards], [t for t in cards if t in was]
            if LIMB_T in was and _STILL_BLEEDING.search(text) and not others:
                return None                     # "still bleeding" has its own line
            if len(place) == 1:                 # the place is known
                return v6_rule0.decide([*others, *place], text)
        return decision

    def _came_back(self, text: str, decision):
        """The card that was over opens again when its problem comes back in words that do not name it: "it's bleeding again"."""
        if decision is not None or not self.over or v6_record.another_person(text) is not None:
            return decision
        own = [t for t in self.over if t not in (ARREST, NOT_BREATHING_T, CHOKING_T, SEIZURE_T)]
        if SEIZURE_T in self.over and v6_rule0.seizure_state(text, open_seizure=True) == "now":
            own.append(SEIZURE_T)
        elif not (v6_over.returns(text) or ANAPHYLAXIS_T in self.over and v6_allergy.signs(text)[0]):
            return decision
        return v6_rule0.decide(own, text) if own else decision

    def _choking(self, text: str, decision):
        """While the choking card is open, "he's not breathing" or "unresponsive" is that card again, with no pulse question
        (owner, 2026-12-23), until the object is out. "No pulse" is the arrest card. So is an age, or "she's pregnant": the card
        again, with that patient's line (owner, 2026-12-24)."""
        out = v6_rule0.unresponsive(text)
        self.unresponsive = self.unresponsive if out is None else out
        if v6_choking.over(text) and self.threat is not None and CHOKING_T in self.threat[0].threats:
            self.threat = None
        is_open = self.threat is not None and CHOKING_T in self.threat[0].threats
        if not is_open or v6_rule0.arrest_now(text) or v6_rule0.pulse_said(text) == "no" or \
                not (v6_rule0.not_breathing(text) or v6_rule0.slow_breathing(text) or out is not None or self._says_who(text)):
            return decision
        return v6_rule0.decide([*(decision.threats if decision else ()), CHOKING_T], text)

    def _says_who(self, text: str) -> bool:
        """The turn says how old the patient is, or that she is pregnant, and asks for no drug."""
        return bool(v6_rule0.arrest_age(text) or v6_ages.pregnant(text) or v6_choking.words_age(text)) and not self._drug_asked(text) and not _DOSE_QUESTION.search(text)

    def _choking_age(self, out: dict, text: str) -> Optional[str]:
        """"infant", "over 1 year", "pregnant", or None when it is not said: then every line is given."""
        if self._for_the_new_one(out):
            said, infant = self.new_asked["said"], self.new_asked["newborn"]
            years, pregnant = v6_rule0.years_said(said), v6_ages.pregnant(said)
        else:
            said, years, infant = f"{self.choking_words}, {text}", self.record.age_years, self.newborn
            pregnant = self.pregnant
        if pregnant and (years is None or years >= 10):
            return "pregnant"
        if years is not None:
            return "infant" if years < 1 else "over 1 year"
        return "infant" if infant else v6_choking.words_age(said)

    # ── anaphylaxis without the word (owner, 2026-12-23; v6_allergy) ──
    def _allergic(self, text: str, decision):
        """An allergic reaction and one of its signs, said over two turns, is the anaphylaxis card too. Low blood pressure after
        an injury is the injury's."""
        kinds, (has, denied) = v6_allergy.triggers(text), v6_allergy.signs(text)
        if self.record.mechanism:
            has = has - {"pressure"}
        before = bool(self.allergy), bool(self.allergy_signs)
        served = self.threat is not None and ANAPHYLAXIS_T in self.threat[0].threats and not _NEXT_ONLY.search(text)
        self.allergy |= kinds
        self.lips = self.lips or v6_allergy.lips(text)
        self.allergy_signs = (self.allergy_signs - denied) | has
        if (kinds and before[1] or has and before[0]) and v6_allergy.is_anaphylaxis(self.allergy, self.allergy_signs) \
                and not served and not self._drug_asked(text) and not (decision is not None and (ANAPHYLAXIS_T in decision.threats or decision.pocket_say)):
            return v6_rule0.decide([*(decision.threats if decision else ()), ANAPHYLAXIS_T], text)
        return decision

    def _allergy_unclear(self, text: str, decision) -> bool:
        """An allergic reaction or hives with nothing said of its signs: asked before any allergy drug. Not when Pocket's own
        question is open, or epinephrine is asked for: neither waits."""
        kinds, denied = v6_allergy.triggers(text), v6_allergy.signs(text)[1]
        swells = bool(self.allergy & {"stung", "ate", "ate any", "took"}) and self.lips and not self.record.mechanism \
            and bool(kinds or v6_allergy.lips(text))       # lip or face swelling after food, medicine or a sting (2026-12-24)
        if not ("reaction" in kinds or swells) or "word" in kinds or self.allergy_no or self.pocket_open:
            return False
        if decision is not None and (decision.pocket_say or {ANAPHYLAXIS_T, ARREST, CHILD_ARREST_T} & set(decision.threats)):
            return False
        if {"swelling", "breathing", "pressure"} <= denied:
            return False
        return not any(n.get("drug") == "epinephrine" for n in self.api.names_a_drug(v6_record.without_vitals(text)))

    def _ask_allergy(self, text: str, decision) -> dict:
        if decision is not None:                # another life threat's card is served first, at once
            out = self._serve(text, decision)
            out["spoken"], out["written"] = f"{out['spoken']} {v6_allergy.ASK}", f"{out['written']}\n\n{v6_allergy.ASK}"
        else:
            self._close_pocket()
            self._patient_from(text)
            out = self._plain(v6_allergy.ASK, "allergy: signs?")
        self.allergy_asked, self.asked_again = text, False
        return out

    def _answered_allergy(self, text: str) -> Optional[dict]:
        question, reply = self._open_question(), self._reply("allergy", text)
        reply = None if reply == v6_reply.BOTH else reply
        said, self.allergy_asked = self.allergy_asked, None
        if v6_rule0.life_threats(text) or v6_rule0.pulse_said(text) == "no" or self._problem("allergy", text):
            return None                         # read for itself, at once
        if reply is None:
            about_it = v6_allergy.triggers(text) or self._allergy_drug(text)
            if self.asked_again and not about_it:
                return None                     # asked twice: this turn is about something else
            self._note_only(text)
            self.asked_again = True
            return self._ask_again(question)
        self._note_only(text)
        if reply == "yes":
            return self._serve(f"{said}, {text}" if len(text.split()) > 1 else said, v6_rule0.decide([ANAPHYLAXIS_T], said))
        self.allergy_no = True
        return self._serve(said, None)

    def _allergy_drug(self, text: str) -> bool:
        names = {n.get("drug") for n in self.api.names_a_drug(v6_record.without_vitals(text))}
        return bool(names & {(ln.get("tap") or {}).get("drug") for ln in v6_rule0.card_lines(v6_rule0.load_card(ANAPHYLAXIS_T))})

    def _note_only(self, text: str) -> None:
        """What the turn says of the patient is kept, though it did not answer the question."""
        self._childs_weight(text)
        self.record.note(text)
        self._note_newborn(text)
        self._note_age(text)
        self._patient_from(text)
        if v6_rule0.arrest_age(text) is not None:
            self.age_class, self.age_said = v6_rule0.arrest_age(text), True

    # ── not breathing (owner, 2026-12-22; finding 97) ──
    def _gasping_unresponsive(self, text: str) -> bool:
        """"Gasping for air" and unresponsive or unconscious, in one turn or two (owner, 2026-12-23)."""
        gasping, out = v6_rule0.gasping_for_air(text), v6_rule0.unresponsive(text)
        self.unresponsive = self.unresponsive if out is None else out
        self.gasping_for_air = gasping or (self.gasping_for_air and not v6_rule0.breathing_again(text))
        return self.unresponsive and (gasping or bool(out and self.gasping_for_air and not self.no_breath))

    def _slow(self, text: str) -> bool:
        """Breathing under 8 a minute, at any age (owner, 2026-12-23; finding 111). A drug asked about beside it goes where it
        did, so its hold stands; a drug only said to be given ("RR 4 after fentanyl") does not stop the question."""
        if not v6_rule0.slow_breathing(text) or (self.pocket_open and self._hold(text)):
            return False
        cause = re.sub(r"\breact\w*\s+to\s+(?:the\s+)?\w+", " ", v6_record.without_vitals(text), flags=re.I)     # "a reaction to morphine"
        named = {n.get("drug") for n in self.api.names_a_drug(cause)}
        if not named:
            return True
        return named <= set(stated_given(self.api, text)) and (not v6_record._ASKS.search(text) or only_what_next(self.api, _SLOW_CUT.sub(" ", text))
                                                               or bool(_DONE_WORDS.search(text)))

    def _pulse_now(self, text: str, breathless: bool) -> Optional[str]:
        """The pulse as stated: in this turn; or earlier, when it was said to be absent, or said while he was already not
        breathing. A pulse stated before he stopped breathing is asked about again."""
        back = v6_over.pulse_back(text)
        arrest = v6_rule0.arrest_now(text) and not back
        said = "no" if arrest else "yes" if back else v6_rule0.pulse_said(text)
        known = said or (self.pulse if self.pulse == "no" or self.no_breath else None)
        self.pulse = said or self.pulse
        if arrest or breathless:
            self.no_breath = True
        elif v6_rule0.breathing_again(text):
            self.no_breath = False
        return known

    def _drug_asked(self, text: str) -> bool:
        """The turn asks Pocket for a drug ("naloxone for opioid overdose, not breathing"): it goes there as before."""
        r = route(text, api=self.api)
        return r.lane == "pocket" and not r.procedure and not _DONE_WORDS.search(text)

    def _ask_pulse(self, text: str, decision, breathes: bool = False) -> dict:
        """No pulse stated: it is asked. Another life threat's card in the turn is served first, at once. `breathes`: nothing said he is not
        breathing, so "yes" is not the not-breathing card."""
        if decision is not None:
            out = self._serve(text, decision)
            out["spoken"] = f"{out['spoken']} {v6_rule0.PULSE_ASK}"
            out["written"] = f"{out['written']}\n\n{v6_rule0.PULSE_ASK}"
        else:
            self._close_pocket()
            self._patient_from(text)
            out = self._plain(v6_rule0.PULSE_ASK, "arrest: pulse?")
        self.pulse_asked, self.asked_again, self.pulse_breathes = text, False, breathes
        return out

    def _answered_pulse(self, text: str) -> Optional[dict]:
        said, reply = self.pulse_asked, self._reply("pulse", text)
        reply = None if reply == v6_reply.BOTH else reply
        self._note_newborn(text)                # "yes, he's a newborn"
        self.pulse_asked = None
        if reply is None:
            who = self._reply("who", text) if self.both_asked else None
            if who in ("mother", "baby"):       # now said who it is: asked of that one
                return self._turn(self._is_the(who, f"{said}, {text}"))
            return self._pulse_not_understood(said, text)
        if reply == "looking":                  # "checking", "hold on": asked again
            return self._ask_pulse(said, None, self.pulse_breathes)
        self.record.note(text)
        if reply == "unsure":                   # not sure is no pulse: the arrest path (owner, 2026-12-22)
            self.pulse = "no"
            return self._no_pulse(said)
        arrested, self.pulse = self._arrest_open(), reply
        if reply == "yes" and arrested and not v6_rule0.not_breathing(said) and not v6_rule0.not_breathing(text):      # "he's awake": the arrest is over
            self.pulse_back = True
            return self._after_over(text, (ARREST,), v6_rule0.rule0(text), False)
        if reply == "no":
            return self._no_pulse(f"{said}, {text}" if len(text.split()) > 1 else said)
        other = v6_rule0.rule0(text)            # "yes, but he's bleeding out": that card too
        if self.both_asked:
            return self._both_breathing(said, other if other is not None and not other.pocket_say else None)
        if self.pulse_breathes and not v6_rule0.not_breathing(text):
            return self._serve(text if other is not None else said, other)       # a pulse, and he breathes: the turn's own answer
        return self._not_breathing(said, other if other is not None and not other.pocket_say else None)

    def _pulse_not_understood(self, said: str, text: str) -> Optional[dict]:
        """"No radial", "there's one": asked once more (owner, 2026-12-23). What else the turn says is answered or kept first; a
        drug asked for goes to Pocket, and the question is dropped, as it is the second time."""
        if self._drug_asked(text) or self.asked_again and self._other_turn("pulse", text):
            self.asked_again = False
            return None
        if self.asked_again:                    # not understood twice: the arrest card, as not sure (owner, 2026-12-28)
            self._note_only(text)
            self.asked_again, self.pulse = False, "no"
            return self._no_pulse(said)
        question = ("pulse_asked", said, v6_rule0.PULSE_ASK, "arrest: pulse?")
        asks = v6_record._ASKS.search(re.sub(r"(?i)\bcan(?:'t|\u2019t|t|not)\b", " ", text)) and len(text.split()) > 2 and not only_what_next(self.api, text)
        if v6_rule0.life_threats(text) or v6_rule0.not_breathing(text) or asks:
            out = self._turn(text)
            if self._open_question() is not None or v6_rule0.arrest_now(text) or out.get("pocket"):
                self.asked_again = self.pulse_asked is not None
                return out
        else:
            self._note_only(text)
            out = None
        self.asked_again = True
        return self._ask_again(question, out)

    def _no_pulse(self, text: str) -> dict:
        """Not breathing and no pulse: the arrest path, with its own trauma and age questions."""
        said = v6_rule0.as_no_pulse(text)
        if self.both_asked:                     # mother or baby not known: as in an arrest, both (owner, 2027-01-01)
            words = said
            hers = self._is_the("mother", words)
            self.record.note(hers)
            self.pulse, self.no_breath = "no", True
            out = self._mother_and_baby(hers)
            self.who, self.who_words = "unsure", words
            return out
        decision = self._for_the_patient(v6_rule0.rule0(said, bool(self.record.mechanism)), said)
        if decision is not None and TRAUMA_ARREST_T in decision.threats:
            out = self._traumatic_arrest(said, decision)
        else:
            out = self._arrest_checks(said, decision) or self._serve(said, decision)
        out["record"] = self.record.as_dict()
        return out

    def _not_breathing(self, text: str, decision) -> dict:
        """Not breathing, with a pulse: its signed card (owner, 2026-12-22), after any other life threat's card. Drowned:
        SMOG p.50 is on the screen before the card."""
        self._close_pocket()
        out = self._serve(text, v6_rule0.decide([*(decision.threats if decision is not None else ()), NOT_BREATHING_T], text))
        if v6_rule0.DROWNED.search(text):
            self._passage_first(out, v6_rule0.DROWNED_PASSAGE, DROWNING_FIRST, text)
        return out

    def _both_breathing(self, said: str, decision) -> dict:
        """A pulse, and mother or baby still not known: the mother's card, with the newborn's own lines under it, as in an arrest."""
        words, self.both_asked = said, False
        out = self._not_breathing(v6_rule0.about(said, "mother"), decision)
        theirs = [ln for ln in v6_rule0.card_lines(v6_rule0.load_card(NOT_BREATHING_T), newborn=True) if ln.get("only_for")]
        out["lines"] = [*out["lines"], *theirs]
        under = "\n".join("\n".join([ln["text"], *(f"  Source: {s}" for s in ln["sources"])]) for ln in theirs)
        out["written"] = f"{out['written']}\n\n{under}"
        self.who, self.who_words = "unsure", words
        return out

    def _passage_first(self, out: dict, spot: tuple, line: str, text: str) -> None:
        """A guideline page on the screen before the card, through every check, with one spoken line that says so. No page
        on this device: the card alone."""
        fetch = getattr(self.model, "passages_at", None)
        screen = self._screen_by_mouth(fetch([spot], text)) if fetch is not None else None
        if screen is None or not screen.findings:
            return
        screen.drugs = []                       # the passage only: the card has its own tap
        shown = "\n".join(f"{f.guideline}, p.{f.page}: {f.text}" for f in screen.findings)
        if out.get("passage_first"):            # another page is already before the card
            screen.findings = [*screen.findings, *out["screen"].findings]
        out["screen"], out["passage_first"] = screen, True
        ask = f"{v6_record.ASK_NEW} " if self._for_the_new_one(out) else ""      # "New patient?" stays first
        out["spoken"] = f"{ask}{line} {out['spoken'][len(ask):]}"
        out["written"] = f"{ask.strip()}{chr(10) if ask else ''}{line}\n{shown}\n\n{out['written'][len(ask):]}"

    def _note_newborn(self, text: str) -> None:
        said = v6_rule0.newborn(text) if self.who != "mother" else None
        self.newborn = self.newborn if said is None else said

    def _for_a_newborn(self, out: dict, text: str) -> dict:
        """A card line marked not for a newborn is left out for one, with its sources and its tap: spoken, written and on
        the screen (owner, 2026-12-22 and 2026-12-23: the breathing rates, naloxone, the child's CPR line). Every other
        line is as signed. SMOG p.72 is on the screen first. A line marked only for a newborn is put in at its place on the
        card (owner, 2026-12-23); nobody else is given it."""
        newborn = self.new_asked["newborn"] if self._for_the_new_one(out) else self.newborn
        if newborn and NOT_BREATHING_T in (out.get("card_ids") or []):
            self._newborn_lines(out)
        if newborn and CHILD_ARREST_T in (out.get("card_ids") or []):
            self._newborn_arrest(out, text)
        kept_from = {"newborn"} if newborn else set()
        if CHOKING_T in (out.get("card_ids") or []):
            who = self._choking_age(out, text)
            kept_from |= {who} - {None}
            if who == "pregnant":
                self._her_line(out)
        off = [ln for ln in out.get("lines") or [] if kept_from & set([ln.get("not_for")] if isinstance(ln.get("not_for"), str) else ln.get("not_for") or [])]
        for ln in off:
            block = "\n".join([ln["text"], *(f"  Source: {s}" for s in ln["sources"])])
            out["written"] = out["written"].replace(block + "\n", "").replace(block, "")
            out["spoken"] = " ".join(out["spoken"].replace(ln["text"], " ").split())
        if off:
            out["lines"] = [ln for ln in out["lines"] if ln not in off]
            gone = [(ln["tap"]["drug"], ln["tap"]["use"]) for ln in off if ln.get("tap")]
            out["taps"] = [t for t in out.get("taps") or [] if (t["drug"], t["use"]) not in gone]
            if newborn and NOT_BREATHING_T in (out.get("card_ids") or []):
                self._passage_first(out, v6_rule0.NEWBORN_PASSAGE, NEWBORN_FIRST, text)
        return out

    @staticmethod
    def _her_line(out: dict) -> None:
        """The choking card's line for a pregnant patient, put in after the line it takes the place of (owner, 2026-12-24)."""
        card = v6_rule0.card_lines(v6_rule0.load_card(CHOKING_T), pregnant=True)
        i = next(i for i, ln in enumerate(card) if ln.get("only_for") == "pregnant")
        before, hers = card[i - 1], card[i]
        at = next(k for k, ln in enumerate(out["lines"]) if ln["text"] == before["text"])
        block, new = ("\n".join([x["text"], *(f"  Source: {s}" for s in x["sources"])]) for x in (before, hers))
        out["lines"] = [*out["lines"][:at + 1], hers, *out["lines"][at + 1:]]
        out["spoken"] = out["spoken"].replace(before["text"], f"{before['text']} {hers['text']}", 1)
        out["written"] = out["written"].replace(block, f"{block}\n{new}", 1)

    def _newborn_arrest(self, out: dict, text: str) -> None:
        """A newborn is kept off the child cardiac arrest card and gets its own line (owner, 2026-12-23), after SMOG p.72."""
        card = v6_rule0.load_card(CHILD_ARREST_T)
        childs, own = v6_rule0.card_lines(card), [ln for ln in v6_rule0.card_lines(card, newborn=True) if ln.get("only_for")]
        said, new = (" ".join(ln["text"] for ln in x) for x in (childs, own))
        texts = {ln["text"] for ln in childs}
        at = next(i for i, ln in enumerate(out["lines"]) if ln["text"] in texts)
        gone = [(ln["tap"]["drug"], ln["tap"]["use"]) for ln in childs if ln.get("tap")]
        out["lines"] = [*out["lines"][:at], *own, *(ln for ln in out["lines"][at:] if ln["text"] not in texts)]
        out["taps"] = [t for t in out.get("taps") or [] if (t["drug"], t["use"]) not in gone]
        out["spoken"] = out["spoken"].replace(said, new, 1)
        out["written"] = out["written"].replace(v6_rule0._written([card]), v6_rule0._written([card], only_newborn=True), 1)
        self._passage_first(out, v6_rule0.NEWBORN_PASSAGE, NEWBORN_FIRST, text)

    @staticmethod
    def _newborn_lines(out: dict) -> None:
        """Each line only for a newborn, right after the line before it on the card, where that line is said and shown."""
        before = None
        for ln in v6_rule0.card_lines(v6_rule0.load_card(NOT_BREATHING_T), newborn=True):
            at = next((i for i, x in enumerate(out["lines"]) if before is not None and x["text"] == before["text"]), None)
            if ln.get("only_for") and at is not None:
                block, new = ("\n".join([x["text"], *(f"  Source: {s}" for s in x["sources"])]) for x in (before, ln))
                out["lines"] = [*out["lines"][:at + 1], ln, *out["lines"][at + 1:]]
                out["spoken"] = out["spoken"].replace(before["text"], f"{before['text']} {ln['text']}", 1)
                out["written"] = out["written"].replace(block, f"{block}\n{new}", 1)
            before = ln

    def _close_pocket(self) -> None:
        """Pocket's question is no longer open, and no read-back is left waiting."""
        if self.last_pocket is not None and getattr(self.session, "_pending", None) is not None:
            self.session._cancel()
        self.last_pocket, self.pocket_said = None, ""

    # ── a seizure that is past or over (owner, 2026-12-22; finding 93) ──
    def _seizure_open(self) -> bool:
        return self.threat is not None and SEIZURE_T in self.threat[0].threats

    def _seizure_over(self) -> None:
        """The seizure is over: this turn goes to the passages, and a "what next" never brings its card back."""
        self.passages_only = True
        if self.last_pocket is not None and getattr(self.session, "_pending", None) is not None:
            self.session._cancel()              # no read-back is left waiting for a seizure that stopped
        self.last_pocket, self.pocket_said = None, ""       # as a card does: Pocket's question is no longer open
        if self._seizure_open():
            decision, said = self.threat
            self.over = (SEIZURE_T,)
            left = v6_rule0.decide([t for t in decision.threats if t != SEIZURE_T], said)
            self.threat = (left, said) if left is not None and left.cards else None

    def _ask_seizure(self, text: str, decision) -> dict:
        """A seizure in the past, not said to be over: "Is the patient seizing now?" Another life threat's card in the
        turn is served first, at once, with the question after it. An arrest or a failed airway is not asked."""
        if decision is not None:
            out = self._serve(text, decision)
            out["spoken"] = f"{out['spoken']} {v6_rule0.SEIZURE_ASK}"
            out["written"] = f"{out['written']}\n\n{v6_rule0.SEIZURE_ASK}"
        else:
            self.last_pocket = None             # as a card does: Pocket's question is no longer open
            self._patient_from(text)
            out = self._plain(v6_rule0.SEIZURE_ASK, "seizure: now?")
        self.seizure_asked, self.asked_again = text, False
        return out

    def _answered_seizure(self, text: str) -> Optional[dict]:
        question, said, reply = self._open_question(), self.seizure_asked, self._reply("seizing", text or "")
        self.seizure_asked = None
        if reply == "yes":
            return self._serve(said, v6_rule0.decide([SEIZURE_T], said))
        if reply == "no":
            self._seizure_over()
            return self._serve(said, None)
        if question is None or question[0] != "seizure_asked" or self.asked_again or self._other_turn("seizing", text):
            return None                         # another turn: read for itself; the question is dropped
        self._note_only(text)                   # not understood: asked once more (owner, 2026-12-27)
        self.asked_again = True
        return self._ask_again(question)

    def _for_the_patient(self, decision, text: str):
        """An arrest turn with no age of its own is the record's patient's (2026-12-21): the record's age (under 12
        a child), then a child or adult word the medic said earlier. A child gets the child line, not the adult
        card."""
        arrests = {ARREST, CHILD_ARREST_T} & set(decision.threats) if decision is not None else set()
        if arrests and self.arrest_kind == "trauma" and not _NOT_TRAUMA.search(text) and not v6_rule0.trauma_denied(text) \
                and not (_DOSE_QUESTION.search(text) and self.api.names_a_drug(v6_record.without_vitals(text))):
            return v6_rule0.decide([*decision.threats, TRAUMA_ARREST_T], text)       # "still no pulse", with that card open (2026-12-25)
        if decision is None or ARREST not in decision.threats or v6_rule0.arrest_age(text) is not None:
            return decision
        age = self.record.age_years
        child = age < 12 if age is not None else getattr(self, "age_class", None) == "child"
        if not child:
            return decision
        return v6_rule0.decide([CHILD_ARREST_T if t == ARREST else t for t in decision.threats], text)

    # ── the adult cardiac arrest card's questions (owner, 2026-12-21) ──
    def _ask_arrest(self, text: str, ask: str) -> dict:
        """An arrest question. The arrest is open from here, so it never ends with no card. The weight he was said to be is kept: without it
        a second "no pulse" was the adult card, and its dose (2026-12-28)."""
        self._patient_from(text)
        self.arrest_asked = {"text": text, "ask": ask}
        if not self._open_arrest() or self.arrest["kind"] in ("age", "trauma?"):
            self.arrest, self.pulse_back = {"said": text, "kind": "trauma?" if ask == "trauma" else "age"}, False
        return self._plain(ASK_TRAUMA if ask == "trauma" else ASK_AGE, "arrest: trauma?" if ask == "trauma" else "arrest: adult or child?")

    def _arrest_checks(self, text: str, decision, trauma_asked: bool = False) -> Optional[dict]:
        """Before the card: a dose question that names the drug goes to Pocket; trauma only in the record asks
        "Traumatic arrest?"; a weight under 40 kg with no age asks "Adult or child?". None: serve the card."""
        import v6_record
        if self._age_open() and not self.child_dose:    # adult or child is not clear, and the card depends on it (owner, 2026-12-24)
            if not self._open_arrest():
                self.arrest = {"said": text, "kind": "age"}
            return self._ask_age(lambda who: self._turn(f"{text}, {who}"))
        names = carried(self.api, self.api.names_a_drug(v6_record.without_vitals(text)))
        if names and _DOSE_QUESTION.search(text) and ARREST in decision.threats:    # the adult card's taps
            drug = names[0]["drug"]
            use = _ARREST_USES.get(drug)
            self._patient_from(text)            # his age first, so the dose in this turn is the one a later turn gets (2026-12-24)
            if not self._open_arrest():
                self.arrest = {"said": text, "kind": "medical"}
            r = self._adult_card_tap(tap(drug, signed_use(self.api, drug, use))) if use else \
                Route(4, "pocket", text, "a dose question in an arrest")
            return self._to_pocket(r)
        known = (tuple(self.record.mechanism), self.bled)       # bleeding said before is asked about too (owner, 2026-12-25; finding 142)
        if trauma_asked or v6_rule0.trauma_denied(text):
            self.not_trauma = known
        elif any(known) and self.not_trauma != known:
            return self._ask_arrest(text, "trauma")
        said_age = self.record.age_years is not None or self.age_said
        weight = _stated_kg(text)
        weight = weight if weight is not None else self.record.weight_kg
        if weight is not None and weight < 40 and not said_age and v6_rule0.arrest_age(text) is None and not self.child_dose:
            return self._ask_arrest(text, "age")
        return None

    def _own_dose(self, text: str) -> Optional[dict]:
        """The open card's own dose. A card whose problem is over still says which dose is meant ("he's better", then "epi dose": the IM dose);
        an arrest card does not."""
        was, shown = self.threat, [t for t in self.over or () if t not in (ARREST, SEIZURE_T, CHOKING_T)]
        if was is None and shown:
            self.threat = (v6_rule0.decide(shown, text), text)
        try:
            return self._cards_own_dose(text) or self._epi_on_the_card(text)
        finally:
            self.threat = was

    def _cards_own_dose(self, text: str) -> Optional[dict]:
        """While a signed card is open, the dose of a drug on it is that card's own Pocket entry, adult or child (owner, 2026-12-24):
        "epi dose" after the anaphylaxis card is the IM dose, never the arrest dose. Pocket still reads it back. Only when nothing else is
        named (another use, another route, an amount), and not from an arrest card for a newborn or once the pulse is back."""
        if self.threat is None or self.new_asked is not None or self.procedure_open or not _DOSE_QUESTION.search(text):
            return None
        names = carried(self.api, self.api.names_a_drug(v6_record.without_vitals(text)))
        drugs = {n.get("drug") for n in names}
        if len(drugs) != 1:
            return None
        rest = v6_record.without_vitals(text).lower()
        for n in names:
            rest = re.sub(rf"\b{re.escape(n['term'].lower())}\b", " ", rest)
        infusion = bool(_INFUSION.search(text))      # "epi drip" is one of the drug's names
        said_route = {_ROUTE_WORDS[k] for k in _ROUTE_WORDS if re.search(rf"\b{k}\b", rest)}
        rest = _INFUSION.sub(" ", _WHO_SAID.sub(" ", rest))
        if len(said_route) > 1 or set(re.findall(r"[a-z0-9']+", rest)) - _PLAIN_DOSE_WORDS - set(_ROUTE_WORDS):
            return None
        found = []                              # the drug's first line on each open card
        threats = self.threat[0].threats
        arrest = [t for t in threats if t in (ARREST, CHILD_ARREST_T)] if not self.pulse_back and "IM" not in said_route else []
        if arrest and any((ln.get("tap") or {}).get("drug") in drugs for ln in v6_rule0.card_lines(v6_rule0.load_card(arrest[0]))):
            if self.newborn:
                return None
            threats = arrest                    # anaphylaxis with no pulse: the arrest dose (owner, 2026-12-24)
        if TRAUMA_ARREST_T in threats:
            if "epinephrine" in drugs and not self.pulse_back:
                return None                     # not on that card: Pocket asks which use (owner, 2026-12-25)
            if any((ln.get("tap") or {}).get("drug") in drugs for ln in v6_rule0.card_lines(v6_rule0.load_card(TRAUMA_ARREST_T))):
                threats = [TRAUMA_ARREST_T]     # a bleeding card open too: this card's own entries
        for t in threats:
            if t in (ARREST, CHILD_ARREST_T) and (self.pulse_back or self.newborn):
                continue
            taps = [ln["tap"] for ln in (v6_rule0.card_lines(v6_rule0.load_card(t)) if t in v6_rule0.CARDS else []) if ln.get("tap") and ln["tap"]["drug"] in drugs
                    and not (self.newborn and "newborn" in (ln.get("not_for") or ()))]
            taps = [x for x in taps if ("infusion" in x["use"]) == infusion]
            found += taps[:1]
        if not found or len({tuple(x.get("entries") or ()) for x in found}) != 1:
            return None
        x, route = found[0], next(iter(said_route), None)
        if x.get("route") and route and route != x["route"]:
            return None
        self._patient_from(text)
        if TRAUMA_ARREST_T in threats and self._age_open():
            return self._ask_age(lambda who: self._turn(f"{text}, {who}"))
        out = self._to_pocket(self._card_route(x["drug"], x["use"], x.get("route") or route))
        out["record"] = self.record.as_dict()
        return out

    # ── IM epinephrine reported as given (owner, 2027-01-01; finding 183) ──
    def _im_given(self, text: str) -> str:
        """With the anaphylaxis card open, a report of IM epinephrine given is never read back as a new dose: the turn is read as "gave
        epi IM, what next" is. Something else asked for in the same turn is what is answered, and the report is kept as given."""
        if self.threat is None or ANAPHYLAXIS_T not in self.threat[0].threats or self.new_asked is not None or self.procedure_open or self._open_arrest():
            return text
        if v6_record.new_patient(text)[0] or v6_record.another_person(text) is not None:
            return text
        said, parts, reports = self._im_reports(text)
        if not reports:
            return text
        rest = [p for p in parts if p not in reports]
        other = " , ".join(p.strip() for p in rest)
        decision = v6_rule0.rule0(other) if other else None
        urgent = bool(other) and bool(decision is not None and set(decision.threats) - {ANAPHYLAXIS_T} or v6_rule0.not_breathing(other)
                                      or v6_rule0.pulse_said(other) or v6_over.new_problem(other, self.threat[0].threats))
        if urgent or any(self.api.names_a_drug(p) or _DOSE_QUESTION.search(p) for p in rest):      # a life threat is never put behind it
            for p in reports:                   # kept as given; the rest is what is asked
                self.gave.update(stated_given(self.api, p) or {"epinephrine": {"kind": "drug", "name": "epinephrine", "how": "given", "words": p.strip(), "near": ""}})
            return other
        for p in reports:                       # "IM done", "epi IM times two": said so that the record reads it
            if not (_GAVE.search(p) and not _NOT_GIVEN.search(p) and self._names_epi(p)):
                said = said.replace(p.strip(), "gave epi IM", 1)
        if v6_over.asks_next(said):
            return said
        return f"{said.rstrip(' .!,;')}, what next"

    def _names_epi(self, text: str) -> bool:
        return "epinephrine" in {n.get("drug") for n in self.api.names_a_drug(re.sub(r"(?i)\bepi-?pens?\b", "epi pen", text))}

    def _without_asked(self, text: str) -> Optional[str]:
        """The turn without its questions whether something was given or done, on any card or none, or None when it asks none."""
        said = re.sub(r"(?i)\bi\.\s?m\b\.?", "IM", text)
        clauses = [c.strip() for c in _CLAUSE_END.split(said) if c.strip()]
        asked = [c for c in clauses if self._asks_if_done(c)]
        if not asked or any(self._speaks_of_him(c) for c in asked):
            return None                         # how the patient is, is asked: read as said. Nothing asked is recorded (_said_parts)
        left = [c for c in clauses if c not in asked and not _NEXT_ONLY.fullmatch(c)]
        if all(_ONLY_A_WORD.fullmatch(c) for c in left):
            return f"what next, {' , '.join(left)}" if left else ""      # "yes", "give it now", a weight: the card stays
        return " , ".join(left)                   # something that is answered for itself

    def _speaks_of_him(self, clause: str) -> bool:
        """"Is he still bleeding with the tourniquet on", "did you give epi he has no pulse". Not what it was given for."""
        t = _FOR_WHAT.sub(" ", _NOT_BLOOD.sub(" ", clause))
        return bool(_OF_HIM.search(t) or v6_rule0.rule0(t) is not None or v6_rule0.not_breathing(t) or v6_rule0.pulse_said(t))

    def _asks_if_done(self, clause: str) -> bool:
        """"Was TXA given", "is the tourniquet on", "TXA given?". Not a report ("was given TXA", "did the TXA"), not what is still
        to come ("should I give"), and not about a dose, an allergy or whether there is any."""
        if _TO_COME.search(clause) or _NOT_THAT.search(clause) or _DOSE_QUESTION.search(clause) and not re.search(r"\bhow\s+(?:many|long)\b", clause, re.I):
            return False
        asks = _opens_as_a_question(clause)
        if not (asks or clause.endswith("?")):
            return False
        t = _NOT_BLOOD.sub(" ", clause)
        if not (_ASKS_EPI.search(t) or _THING.search(t) or self.api.names_a_drug(t)):
            return False
        return bool(_DID_SUBJECT.search(t) or _GIVEN_WORD.search(t))

    def _im_reports(self, text: str) -> tuple:
        """(the turn with "I.M." written "IM", its parts, the parts that report IM epinephrine as given)."""
        said = re.sub(r"(?i)\bi\.\s?m\b\.?", "IM", text)
        parts = _said_parts(said)
        if self.epi_asked is not None:          # to "IM or infusion?", "the shot" needs no drug's name. The words as said: "didn't work" is kept
            clauses = [c.strip() for c in re.split(r"[,;.!?\n]+", said) if c.strip()]
            shots = [c for c in clauses if _SHOT_GIVEN.fullmatch(c)]
            if shots:
                return said, clauses, shots
        return said, parts, [p for p in parts if not _TO_GIVE.search(p)
                             and (_IM_SAID.search(p) and (_GAVE.search(p) or _GIVEN_MORE.search(p)) and not _NOT_GIVEN.search(p) and self._names_epi(p))]

    # ── epinephrine IV, with the anaphylaxis card open (owner, 2026-12-24) ──
    def _epi_on_the_card(self, text: str) -> Optional[dict]:
        """The card has epinephrine IM and an infusion, so IV is asked about and the arrest dose is never offered. Not when another use is
        named, not for an amount, and not in an arrest."""
        if self.threat is None or ANAPHYLAXIS_T not in self.threat[0].threats or self.new_asked is not None or self.procedure_open:
            return None
        if ({ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T} & set(self.threat[0].threats) or self._open_arrest()) and not self.pulse_back:
            return None
        said = v6_record.without_vitals(text)
        if {n.get("drug") for n in carried(self.api, self.api.names_a_drug(said))} != {"epinephrine"} or _OTHER_EPI_USE.search(said) or _GAVE.search(said):
            return None
        if (self.api.dose_request(said) or {}).get("stated_amount") or not (_DOSE_QUESTION.search(said) or route(text, api=self.api).lane == "pocket"):
            return None
        if not _IV_SAID.search(said) and re.search(r"\bfor\s+(?!him\b|her\b|them\b|this\b|the\b|my\b|a\b|an\b)\w+", said, re.I):
            return None                         # a use Pocket is to read
        self._patient_from(text)
        self._close_pocket()
        way = _way_said(said)
        if way is not None:                     # said with the drug: no question (owner, 2027-01-01; finding 181)
            out = self._to_pocket(self._epi_route(way))
            out["record"] = self.record.as_dict()
            return out
        self.epi_asked = text
        return {**self._plain(ASK_EPI, "epinephrine: IM or infusion?"), "ask": dict(EPI_BUTTONS)}

    def _epi_route(self, way: str) -> Route:
        """What "IM" or "infusion" sends to Pocket: the anaphylaxis card's own entry."""
        return self._card_route("epinephrine", "anaphylaxis infusion", None) if way == "infusion" else self._card_route("epinephrine", "anaphylaxis", "IM")

    def _answered_epi(self, text: str) -> Optional[dict]:
        question, reply = self._open_question(), self._reply("epi", text)
        reply = "again" if reply == v6_reply.BOTH else reply
        if question[0] != "epi_asked":
            return None
        reports = self._im_reports(text)[2]
        self.epi_asked = None
        if reply is None or reports or _OTHER_SHOT.search(text):      # another turn, or a gunshot or a flu shot: read for itself
            return None
        if reply == "again":
            return self._ask_again(question)
        self._note_only(text)
        out = self._to_pocket(self._epi_route(reply))
        out["record"] = self.record.as_dict()
        return out

    def _childs_epinephrine(self, text: str, decision) -> Optional[dict]:
        """"Epi dose" in a child's arrest goes straight to Pocket's child entry for it, EMS-081, with the child's weight (owner,
        2026-12-24). Not for another use or route, not once the pulse is back, and not for a newborn: Pocket has no entry."""
        open_arrest = self.threat is not None and CHILD_ARREST_T in self.threat[0].threats and not self.pulse_back
        now = decision is not None and CHILD_ARREST_T in decision.threats and set(decision.threats) <= {CHILD_ARREST_T, ANAPHYLAXIS_T}
        said = re.sub(r"(?<!for )\banaphyl\w*", " ", text, flags=re.I) if now and ANAPHYLAXIS_T in decision.threats else text
        if self.newborn or not (now or (decision is None and open_arrest)) or not _DOSE_QUESTION.search(text) or _OTHER_EPI.search(said) \
                or v6_rule0.trauma_now(text):
            return None
        names = {n.get("drug") for n in carried(self.api, self.api.names_a_drug(v6_record.without_vitals(text)))}     # "again" is not "ket"
        if names != {"epinephrine"}:
            return None
        if now and not (self.threat is not None and TRAUMA_ARREST_T in self.threat[0].threats):     # that card stays open
            self.threat = (decision, text)
            self._arrest_of(decision, text)
        self._patient_from(text)
        out = self._to_pocket(tap("child epinephrine", _CHILD_ARREST_USES["epinephrine"]))
        out["record"] = self.record.as_dict()
        return out

    def _answered_arrest(self, text: str) -> Optional[dict]:
        asked = self.arrest_asked
        ask = "trauma" if asked["ask"] == "trauma" else "age"
        reply, low = self._reply(ask, text), self.record.under_40
        self.arrest_asked = None
        missed = reply in (None, v6_reply.BOTH) and not self._other_turn(ask, text)
        if missed and not asked.get("missed"):          # not understood: asked once more, then not sure (owner, 2026-12-27)
            self._note_only(v6_reply.his_own(text))     # what it says of the patient is kept
            self.arrest_asked = {**asked, "missed": True}
            return self._ask_again(self._open_question())
        if missed or ask == "age" and reply == "teen":  # 12 to 17: the adult card with the weight-based child dose, as not sure
            reply = "unsure"
        if reply in (None, v6_reply.BOTH):      # another turn: answered as usual; the question is dropped
            return None
        if ask == "trauma" and reply == "trauma":
            self.record.note(v6_record.without_vitals(text))
        said = asked["text"]
        decision = self._for_the_patient(v6_rule0.rule0(said), said)
        threats = [t for t in (decision.threats if decision else ()) if t not in (ARREST, CHILD_ARREST_T)]
        if reply == "unsure" and asked["ask"] == "trauma":
            self.not_trauma = (tuple(self.record.mechanism), self.bled)
            return self._unsure_arrest(said)
        if reply == "unsure":                   # the adult card, with the weight-based child dose (owner, 2026-12-27)
            self.child_dose, self.age_unclear = True, False
            out = self._serve(said, v6_rule0.decide([*threats, ARREST], said))
        elif reply == "trauma":                   # the traumatic arrest card (2026-12-25)
            out = self._traumatic_arrest(said, v6_rule0.decide(threats, said))
        elif reply == "not trauma":
            self.arrest = {"said": said, "kind": "medical"}
            out = self._arrest_checks(said, decision, trauma_asked=True) or self._serve(said, decision)
        else:
            who = _age_words(text, reply)       # "6" is "6 years old": the record keeps it
            self.age_class, self.age_said, self.age_unclear = reply, True, False
            self._note_newborn(who)
            self._patient_from(who)
            if reply == "adult":
                self._adult_answered(text, low)
            out = self._serve(said, v6_rule0.decide([*threats, CHILD_ARREST_T if reply == "child" else ARREST], said))
        out["record"] = self.record.as_dict()
        return out

    def _decompressed(self, text: str, decision):
        """With the traumatic arrest card open, "needle decompression done" is that card's line done, not a tension pneumothorax's
        card (owner, 2026-12-25). Not when it failed, or when the turn says the tension itself."""
        if decision is None or TENSION_T not in decision.threats or self.threat is None or TRAUMA_ARREST_T not in self.threat[0].threats \
                or "needle decompression" not in stated_done(text) or _NO_BETTER.search(text) \
                or TENSION_T in v6_rule0.life_threats(re.sub(r"\bneedle decompress\w*", " ", text, flags=re.I)):
            return decision
        return v6_rule0.decide([t for t in decision.threats if t != TENSION_T], text)

    def _traumatic_arrest(self, text: str, decision) -> dict:
        """A traumatic arrest: its signed card, for an adult or a child (owner, 2026-12-25), after any other life threat's card."""
        out = self._serve(text, v6_rule0.decide([*(decision.threats if decision is not None else ()), TRAUMA_ARREST_T], text))
        out["record"] = self.record.as_dict()
        return out

    def _serve(self, text: str, decision) -> dict:
        if decision is not None and decision.cards and not decision.pocket_say:
            self.threat, self.over = (decision, text), None      # for a "what next" later (v6_form)
            self.closed -= set(decision.threats)
            self.ask_trauma = False
            if {ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T} & set(decision.threats):
                self.arrest_kind = "trauma" if TRAUMA_ARREST_T in decision.threats else "medical"
                self._arrest_of(decision, text)
        elif decision is not None and {v6_rule0.HEAD_T, v6_rule0.EYE_T} & set(decision.threats) and not decision.cards and self.threat is not None:
            left = v6_rule0.decide([t for t in self.threat[0].threats if t not in (LIMB_T, JUNC_T)], self.threat[1])
            self.threat = (left, self.threat[1]) if left is not None and left.cards else None       # a tourniquet is not for his head
        out = v6_rule0.first(text, pocket=self._pocket_step, then=self._rest, trauma=bool(self.record.mechanism),
                             decision=decision)
        if ARREST in (out.get("card_ids") or []):
            self._circumstance(text, out)
        if CHILD_ARREST_T in (out.get("card_ids") or []) and v6_rule0.DROWNED.search(text):     # SMOG p.50 first (2026-12-23)
            self._passage_first(out, v6_rule0.DROWNED_PASSAGE, DROWNING_FIRST, text)
        if out.get("rule") in (0, "vent") and out.get("lane") != "pocket":
            self.last_pocket = None             # a card answered: Pocket's question is no longer open
            self._patient_from(text)
        out["record"] = self.record.as_dict()
        if not str(out.get("spoken") or "").strip() and not str(out.get("written") or "").strip():
            import v6_lane                      # no lane has an answer: the hold line, never a blank (2026-12-14)
            out["spoken"] = out["written"] = v6_lane.NO_ANSWER
            out["no_answer"] = True
        return out

    def _card_route(self, drug: str, use: str, route: Optional[str]) -> Route:
        """What a card's button sends to Pocket."""
        r = tap(drug, signed_use(self.api, drug, use), route)
        if self.threat is not None and CHILD_ARREST_T in self.threat[0].threats and _CHILD_ARREST_USES.get(drug) == use:
            r = dataclasses.replace(r, say=f"child {r.say}")    # the child card's tap says "child" (owner, 2026-12-23)
        elif _ARREST_USES.get(drug) == use:
            r = dataclasses.replace(r, say=f"child {r.say}") if self.child_dose and self._open_arrest() else self._adult_card_tap(r)
        return r

    def tap(self, drug: str, use: str, route: Optional[str] = None) -> dict:
        self.asked = None                       # a button of a card: the question under it is dropped
        if drug == "failed airway":             # the choking card's last line: Pocket's signed steps, as when it is said
            if self.new_asked is None and self._age_open():
                return self._ask_age(lambda who: self.tap(drug, use, route))
            years = self.record.age_years
            who = "" if not self.record.patient.is_child else f"{int(years)} year old, " if years is not None and years >= 1 else "child, "
            if self.new_asked is not None:
                return self._plain(v6_record.ASK_NEW, "new person")
            return self._serve(f"{who}failed airway", v6_rule0.decide(["failed_airway"], f"{who}failed airway"))
        if self.new_asked is None and self._age_open() and self.threat is not None and TRAUMA_ARREST_T in self.threat[0].threats:
            return self._ask_age(lambda who: self.tap(drug, use, route))      # one card for both, two doses (owner, 2026-12-25)
        self.by_button = True
        try:
            return self._nothing_by_mouth(self._to_pocket(self._card_route(drug, use, route)))
        finally:
            self.by_button = False

    def _adult_card_tap(self, r: Route) -> Route:
        """The adult arrest card's tap says "adult" (owner ruling 6, 2026-12-21), unless the record holds a child or a
        weight under 40 kg. Pocket reads back "adult" for a fixed dose; a weight-based entry still asks the weight."""
        p = self.record.patient
        kg = p.weight_kg if p.weight_kg is not None else p.estimate_kg
        if p.is_child or (kg is not None and kg < 40):
            return r
        return dataclasses.replace(r, say=f"adult {r.say}")     # first: "... arrest adult" reads as a patient phrase

    def _screen_by_mouth(self, screen):
        return v6_oral.off_the_screen(screen) if self.record.oral.on else screen

    def _circumstance(self, text: str, out: dict) -> None:
        """Hypothermia, drowning or pregnancy with an arrest (owner, 2026-12-21): the card as written, with the
        guideline passages for that circumstance under it. No summary: the model is not called."""
        m = _CIRCUMSTANCE.search(text or "")
        screen_for = getattr(self.model, "screen_for", None)
        if not m or screen_for is None:
            return
        word = next(w for rx, w in _CIRCUMSTANCE_WORD if re.match(rx, m.group(0), re.I))
        screen = screen_for(f"cardiac arrest {word}")
        screen.drugs = []                       # passages only: no taps beside the signed card
        screen = self._screen_by_mouth(screen)
        if not screen.findings:
            return
        out["screen"] = screen
        out["spoken"] += f" Guideline passages for {word} are on the screen."
        out["written"] += f"\n\nGUIDELINE PASSAGES: {word.upper()}\n" + "\n".join(
            f"{f.guideline}, p.{f.page}: {f.text}" for f in screen.findings)


ARREST, CHILD_ARREST_T = "adult_cardiac_arrest", "child_cardiac_arrest"
TRAUMA_ARREST_T, SHOCK_T, TENSION_T = "traumatic_arrest", "hemorrhagic_shock", "tension_pneumothorax"
_ARREST_USE = re.compile(r"(?:it'?s\s+)?(?:for\s+)?(?:the\s+|a\s+)?(?:cardiac|traumatic|trauma)?\s*arrest[\s.!]*", re.I)
_CARDIAC_USE = re.compile(r"(?:it'?s\s+)?(?:for\s+)?(?:the\s+|a\s+)?(?:cardiac\s+)?arrest[\s.!]*", re.I)       # with no arrest card open (owner, 2026-12-25; finding 144)
_V_FIB_USE = re.compile(r"(?:it'?s\s+)?(?:for\s+)?v(?:\s|\.\s?)fib[\s.!]*", re.I)
_FOR_V_FIB = re.compile(r"\bfor\s+(?:the\s+|a\s+)?v(?:\s|\.\s?)fib\b", re.I)
_STILL_BLEEDING = re.compile(r"\bstill\s+(?:actively\s+)?bleed(?:s|ing)\b", re.I)
_ANAPHYLAXIS_USE = re.compile(r"(?:it'?s\s+)?(?:for\s+)?(?:the\s+|an?\s+)?(?:anaphylaxis|anaphylactic\s+(?:shock|reaction))[\s.!]*", re.I)
PULSE_BACK_SAID = "Pulse back. Post-cardiac arrest care: treat by protocol."
BREATHING_AGAIN_SAID = "Breathing again. Keep checking the pulse and breathing."
_NO_BETTER = re.compile(r"\bfail\w*|\bstill\b|\bno (?:air|rush|effect|change|better|improvement)\b|\b(?:did|does)(?:n'?t| not)\b|\bnot (?:work|help)\w*|\bagain\b|\bhow\b", re.I)
_NOT_TRAUMA = re.compile(r"\b(?:not?|isn'?t|wasn'?t|no longer)\s+(?:a\s+|any\s+)?trauma\w*|\bmedical\b", re.I)
SEIZURE_T = "active_seizure"
LIMB_T, JUNC_T = "limb_bleeding", "junctional_hemorrhage"
ANAPHYLAXIS_T = "anaphylaxis"
CHOKING_T = "choking"
NOT_BREATHING_T = "not_breathing_with_pulse"
ASK_TRAUMA = "Traumatic arrest? Say yes or no."
ASK_AGE = "Adult or child?"
POCKET_ASKS_ADULT = "Adult? Say adult"
NO_DOSE_AT_WEIGHT = "No signed dose at this weight."      # Pocket's own words for it
# Owner, 2026-12-28 (finding 173): a child's epinephrine infusion never goes above the adult's signed top. The owner named EMS-083 and EMS-087;
# EMS-084 is the same infusion for hypotension, which EMS-075 covers in an adult. The owner's words; the owner's merge is the signature.
INFUSION_CAP = {"child": ("EMS-083", "EMS-084", "EMS-087"), "adult": ("EMS-075", "EMS-078"), "max": 20, "units": "mcg/min",
                "line": "No more than twenty micrograms a minute."}
_LOW_KG = re.compile(rf"\b(?:(?:about|around|maybe|roughly|he's|she's|weighs)\s+)*(\d{{1,3}}(?:\.\d+)?|{v6_ages._NUM})\s*(kg|kgs|kilos?|kilograms?|lbs?|pounds?)\b", re.I)


def _without_low_weight(text: str) -> str:
    """An earlier request without the weight under 40 kg "adult" was answered over."""
    def cut(m):
        n = float(v6_ages.number(m.group(1)))
        return " " if (n / 2.2046 if m.group(2).lower().startswith(("lb", "pound")) else n) < v6_record.CHILD_CEILING_KG else m.group(0)
    return " ".join(_LOW_KG.sub(cut, text).split()).strip(" ,")
FULL_CARD = "The full card is on the screen."
# The cardiac arrest card's two branches, by their signed lines' first words (owner ruling 4, 2026-12-21)
ARREST_BRANCH = {"shockable": ("Shockable rhythm", "Still shockable", "Or lidocaine", "V-fib or pulseless V-tach"),
                 "non-shockable": ("Not shockable",)}
_NON_SHOCKABLE = re.compile(r"\b(?:asystole|asystolic|pea|pulseless electrical(?: activity)?|(?:not|non-?|un)\s*shockable"
                            r"|flat\s*line)\b", re.I)
_SHOCKABLE = re.compile(r"\b(?:v-?\s?fib|vf|ventricular fibrillation|(?:pulseless\s+)?v-?\s?tach|p?vt"
                        r"|ventricular tachycardia|shockable)\b", re.I)
_WHAT_ELSE = re.compile(r"\bwhat\s+(?:else|next)\b", re.I)
_DONE_WORDS = re.compile(r"\b(?:maxed|gave|given|pushed|tried|no (?:change|effect|response)|did ?n[o']?t work"
                         r"|out of|already)\b", re.I)


# "What next" as the whole of what is asked (owner, 2026-12-23; finding 115)
_NEXT_ONLY = re.compile(r"\b(?:what(?:'?s|\s+is)?\s+(?:else|next)|now\s+what|what\s+now|what\s+(?:do|should|can)\s+(?:i|we)\s+do\s+(?:next|now)"
                        r"|what\s+(?:else\s+)?(?:can|should|do)\s+(?:i|we)\s+do(?:\s+(?:next|now|else))?|next\s+steps?)"
                        r"(?:\s+(?:can|should|do)\s+(?:i|we)\s+do)?(?=\s*(?:$|[?.!,;]))", re.I)
_FILLER = re.compile(r"^(?:(?:ok|okay|so|and|then|alright|right|now|yes|yeah|got it|done|copy|did that|that's done|all done|thanks|please)\s*)*$", re.I)
_DOING = re.compile(r"\b(?:bagging|ventilating|holding pressure|doing cpr|cpr in progress|repositioned|airway is open|back (?:blows|slaps)|(?:abdominal|chest|belly) thrusts|heimlich)\b", re.I)


_OTHER_EPI = re.compile(r"\banaphyl\w*|\ballerg\w*|\bstridor\b|\bcroup\b|\bbark\w*|\bbronchi\w*|\brespiratory\b|\bbrady\w*|\bhypotens\w*|\bpress(?:or|ure)\w*|\bdrip\b"
                        r"|\binfusion\b|\bpush[\s-]dose\b|\bracemic\b|\bneb\w*|\bIM\b|\bintramuscular\w*|\bett\b|\btube\b|\bpost\b", re.I)


# ── what the medic said was given or done, by code (owner, 2026-12-23) ──
_RESULT = re.compile(r"\b(?:no|without|not\s+much|little)\s+(?:change|effect|better|improvement|response|relief|help)\b|\bnot\s+(?:working|helping|better|responding|improving)\b"
                     r"|\bdid(?:n'?t|\s+not)\s+(?:work|help|touch\s+(?:it|him|her)|do\s+anything)\b", re.I)
_GAVE = re.compile(r"\b(?:gave|given|administered|pushed|on\s+board|used|injected|did|done|after|already|maxed|tried|received)\b|\bhit\s+(?:him|her|them)\s+with\b"
                   r"|\b(?:he|she|they|pt|patient|casualty)(?:'s|\s+has|\s+just|\s+already)*\s+(?:got|had)\b|(?:\bis|\bare|'s)\s+in\b|\bx\s?\d\b", re.I)
_IM_SAID = re.compile(r"\bim\b|\bintramuscular\w*|\bepi[\s-]?pens?\b", re.I)
_GIVEN_MORE = re.compile(r"\btimes\s+(?:one|two|three|\d)\b", re.I)          # "epi IM times two"
_TO_GIVE = re.compile(r"^\W*(?:(?:ok(?:ay)?|now|please|and)\W+)*(?:give|draw|start)\b", re.I)       # an order, whatever it comes after
# A question whether something was given or done (owner, 2027-01-01 and -02): "did you give TXA", "is the tourniquet on". A report
# that has lost its subject is not one: "was given TXA", "did the TXA", "has a tourniquet on"
_ASK_LEAD = r"^\W*(?:(?:and|so|ok|okay|hey|wait|but|um|uh|also|medic)\W+)*"
_WHO = (r"(?:you|he|she|they|we|i|y'?all|any(?:one|body)|some(?:one|body)|ems|medics?|mom|dad"
        r"|(?:the|that)\s+(?:medic|patient|pt|nurse|crew|casualty|kid|team|guy|girl|boy|man|woman|child|family))\b")
_DID_SUBJECT = re.compile(_ASK_LEAD + r"did\s+" + _WHO, re.I)
_ASKED_IF = re.compile(_ASK_LEAD + r"(?:(?:did|has|have|had)\s+" + _WHO
                       + r"|(?:was|were|is|are|am)\s+(?!(?:(?:already|just|also|now)\s+)?(?:given|administered|pushed|shot|hit|bit|stung|struck|thrown|blown|on\b|in\b|\w+(?:ed|ing)\b))"
                       + r"|(?:has|have)\s+(?:[\w'-]+\s+){1,4}?(?:been|gone)\b|did\s+(?:[\w'-]+\s+){1,4}?(?:go|get)\b"
                       + r"|who\s+(?:gave|did|has|had|was|put|packed|started|placed|applied)\b|(?:when|what\s+time)\s+(?:did|was|has|have)\b"
                       + r"|how\s+(?:many|long)\b|do\s+(?:you|we)\s+know\b)", re.I)
_ASKS_GIVING = re.compile(_ASK_LEAD + r"(?:did|have|has|had)\s+" + _WHO + r"\s+(?:(?:already|just|ever)\s+)?"
                          r"(?:give|given|put|get|got|had|start\w*|push\w*|appl\w+|pack\w*|use\w*|place\w*|take\w*|hang|hung|do|done)\b", re.I)
_ASKS_EPI = re.compile(r"\b(?:im|epi\w*|adrenaline)\b", re.I)
_THING = re.compile("|".join(v6_form.ACTIONS.values()) + r"|\bpack\b|\bshock\s+(?:him|her|them)\b", re.I)
_GIVEN_WORD = re.compile(r"\b(?:gave|given|got|had|used?|done|did|administered|pushed|taken|took|received|in|on|up|put|running|hung)\b|\b\w{3,}ed\b", re.I)
_TO_COME = re.compile(r"\b(?:should|shall|can|could|may|would|will|do\s+i|going\s+to|about\s+to|ready|to\s+(?:give|use|put|start))\b", re.I)
_NOT_THAT = re.compile(r"\b(?:allerg\w*|react\w*|contraindicat\w*|safe|have\s+(?:we|you)\s+got)\b", re.I)
_NOT_BLOOD = re.compile(r"\bblood\s+(?:pressure|loss)\b", re.I)
_CLAUSE_END = re.compile(r"(?<=\?)|[,;!\n]|\.(?!\d)|\b(?:and|but)\b(?=\s+(?:did|has|have|was|is|are|were)\b)", re.I)
_OF_HIM = re.compile(r"\b(?:breath\w*|bleed\w*|pulse(?!\s*(?:check|ox))|shock\b(?!\s+(?:him|her|them))|seiz\w*|swell\w*|swollen|respon[ds]\w*|unresponsive"
                    r"|(?:un)?conscious|awake|chok\w*|need\w*|thinners?)\b", re.I)
_FOR_WHAT = re.compile(r"\bfor\s+(?:(?:the|his|her|that)\s+)?[\w-]+(?:\s+(?:bleed\w*|shock|arrest))?", re.I)
_ONLY_A_WORD = re.compile(r"(?:(?:yes|yeah|no|ok|okay|well|now|please|thanks|hey|um|uh|medic|give\s+it(?:\s+now)?|do\s+it(?:\s+now)?)\b\s*)+"
                          r"|(?:(?:he|she|pt)(?:'s|\s+is|\s+weighs)\s+)?\d+(?:\.\d+)?\s*(?:kg|kilos?|lbs?|pounds?)?(?:\s+years?\s+old)?", re.I)
# A reply to "IM or infusion?" that reports the shot as given, with or without the drug's name. The whole part, so "IM", "the shot" and
# "another shot" are not one
_SHOT = (r"(?:(?:the|a|an|one|that|her|his|first)\s+){0,2}(?:(?:epi(?:nephrine)?\s+)?im(?:\s+(?:epi(?:nephrine)?|shot|dose))?|epi(?:nephrine)?(?:\s+im)?(?:\s+shot)?"
         r"|(?:im\s+)?(?:shot|injection|jab)|epi[\s-]?pen)")
_SHOT_ART = _SHOT.replace(r"(?:(?:the|a|an|one|that|her|his|first)\s+){0,2}", r"(?:(?:(?:the|a|an|one|that|her|his|first)\s+){1,2}|(?!(?:shot|injection|jab)\b))", 1)       # "got shot" is not one
_SHOT_GIVEN = re.compile(r"(?:(?:yes|yeah|ok|okay|well|and|so|but|we|i|he|she|they|pt|patient|medic|ems|mom|just|already|now|earlier|have|has|was|i've|we've|he's|she's)[\s,]+)*"
                         rf"(?:(?:gave|given|got|had|did|done|used|tried|administered|received|pushed)\s+(?:(?:him|her|them)\s+)?{_SHOT_ART}"
                         rf"|{_SHOT}(?:'s|\s+is|\s+was|\s+has\s+been)?\s*(?:done|in|given|went\s+in|on\s+board|x\s?\d|times\s+(?:one|two|three|\d)|failed|wore\s+off"
                         r"|(?:did\s?n'?t|did\s+not)\s+(?:work|help)|(?:is\s?n'?t|is\s+not|not)\s+(?:working|helping)))"
                         r"(?:\s+(?:already|now|earlier|to\s+(?:him|her|them)|in\s+(?:the\s+|his\s+|her\s+)?(?:thigh|leg|arm)|\d+\s+min\w*\s+ago))*", re.I)
_OTHER_SHOT = re.compile(r"\b(?:been|was|got|is|he's|she's|got\s+him)\s+shot\b|\bgun\s?shot\b|\bgsw\b|\b(?:flu|tetanus|covid|vaccin\w*)\b", re.I)
_NOT_GIVEN = re.compile(r"\b(?:no|not|never|yet|need|needs|about\s+to|going\s+to|gonna|want|wants|should|could|can|may|might|will|if|before|ready|plan\w*|let\s+me|to\s+be|instead\s+of"
                        r"|allerg\w*)\b|n't\b", re.I)
_PARTS = re.compile(r"(?:[,;!\n]|\.(?!\d))+|\b(?:but|then)\b|\band\b(?=\s+(?:no|not|haven|hasn|didn|need|still)\b)", re.I)
_DID = re.compile(r"\b(?:gave|given|applied|placed|put|packed|needled|darted|decompressed|in\s+place|done|did|hung|transfused|transfusing|checked|started|splinted|inserted|intubated|running)\b"
                  r"|\b(?:tourniquets?|tq|dressings?|seal|blankets?|oxygen|o2)\s+(?:(?:is|are|already|now)\s+)*(?:on|up)\b", re.I)
_TUBE_IN = re.compile(r"\bchest\s+tubes?(?:(?:'s|\s+is|\s+are|\s+now|\s+already)\s*)*\s+in(?=\s*$|\s+(?:now|already|both|bilateral\w*|on\s+(?:the|his|her|both)|and|he|she)\b)", re.I)       # placed (owner, 2026-12-25)
_NOT_IN = re.compile(r"\b(?:get|getting|try|trying|put|putting|how|is\s+the|are\s+the|when|once|until|after|with|for)\b", re.I)
_SLOW_CUT = re.compile(r"\b(?:rr|resp\w*(?:\s+rate)?|breathing)\s+(?:\w+\s+){0,2}?\d+(?:\s+(?:times\s+)?(?:a|per)\s+min\w*)?", re.I)


def _opens_as_a_question(part: str) -> bool:
    """"Did you give TXA", "is the tourniquet on". "Was hypotensive so I gave TXA" says it was given, and is a report."""
    return bool(_ASKED_IF.search(part)) and (not re.search(r"\bgave\b", part, re.I) or bool(re.match(r"\W*(?:and\s+)?who\b", part, re.I)))


def _asks_whether_given(part: str) -> bool:
    """A question whether it was given or done. "Did he stop breathing after the ketamine" asks how he is: read as before."""
    t = _FOR_WHAT.sub(" ", _NOT_BLOOD.sub(" ", part))
    return _opens_as_a_question(part) and bool(_ASKS_GIVING.search(part) or not _OF_HIM.search(t))


def _said_parts(text: str) -> list:
    """The turn's parts that state something: without "what next", how it went, or the part a question mark ends."""
    t = " ".join((text or "").replace("\u2019", "'").split())
    t = _RESULT.sub(" , ", _NEXT_ONLY.sub(" , ", re.sub(r"\bepi-?pens?\b", "epi pen", t, flags=re.I)))
    parts = []
    for sentence in re.findall(r"[^?]*\?|[^?]+$", t):
        got = _PARTS.split(sentence)
        parts += got[:-1] if sentence.endswith("?") else got
    return [p for p in parts if p.strip() and not _asks_whether_given(p)]       # "was TXA given" states nothing (owner, 2027-01-02)


def stated_given(api, text: str) -> dict:
    """{generic: a form entry} for each drug the medic says was given: "gave epi", "epi is in", "used his epipen". Not "haven't
    given", "about to give", "should I", or "we've got epi" (having it is not giving it)."""
    out = {}
    for p in _said_parts(text):
        if _GAVE.search(p) and not _NOT_GIVEN.search(p):
            for n in api.names_a_drug(p):
                if n.get("drug"):
                    out[n["drug"]] = {"kind": "drug", "name": n["drug"], "how": "given", "words": p.strip(), "near": ""}
    return out


def stated_out(api, text: str) -> dict:
    """{generic: a form entry} for each drug the medic says was maxed, or that they do not have."""
    import v6_form
    out = {}
    for p in _said_parts(text):
        how = "maxed" if re.search(v6_form.STATUS["maxed"], p, re.I) and not _NOT_GIVEN.search(p) else \
            "not available" if re.search(v6_form.STATUS["not available"], p, re.I) else None
        for n in api.names_a_drug(p) if how else ():
            if n.get("drug"):
                out[n["drug"]] = {"kind": "drug", "name": n["drug"], "how": how, "words": p.strip(), "near": ""}
    return out


def stated_done(text: str) -> dict:
    """{action: a form entry} for each action the medic says was done: "packed it", "tourniquet is on"."""
    import v6_form
    out = {}
    for p in _said_parts(text):
        tube = _TUBE_IN.search(p)
        if tube and not _NOT_IN.search(p[:tube.start()]) and not _NOT_GIVEN.search(p):
            out["chest tube"] = {"kind": "action", "name": "chest tube", "how": "given", "words": p.strip(), "near": ""}
        if _DID.search(p) and not _NOT_GIVEN.search(p):
            for name, rx in v6_form.ACTIONS.items():
                if re.search(rx, p, re.I):
                    out[name] = {"kind": "action", "name": name, "how": "given", "words": p.strip(), "near": ""}
    return out


def decision_has_arrest(threats) -> bool:
    return bool({ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T} & set(threats))


def only_what_next(api, text: str) -> bool:
    """The turn asks "what next" and says nothing else, but what was given or done. "He has a headache, what next" is not one."""
    import v6_form
    t = " ".join((text or "").replace("\u2019", "'").split())
    if not _NEXT_ONLY.search(t):
        return False
    gave = False
    for part in re.split(r"((?:[,;!?]|\.(?!\d))+|\band\b)", _NEXT_ONLY.sub(",", t)):
        part = part.strip()
        if part == "and":
            continue
        if gave and part and len(part.split()) <= 3 and api.names_a_drug(part):
            continue                            # "gave epi and benadryl"
        gave = bool(stated_given(api, part) or stated_out(api, part))
        if not part or _FILLER.match(part) or _DOING.search(part) or not re.search(r"[a-z]", _RESULT.sub("", part), re.I):
            continue
        if gave or stated_done(part):
            continue
        done = re.search(v6_form.STATUS["given"], part, re.I) or _DONE_WORDS.search(part)
        what = any(re.search(rx, part, re.I) for rx in v6_form.ACTIONS.values()) or api.names_a_drug(part)
        if not (done and what) or v6_form.DENIED.search(part):
            return False
    return True


def arrest_rhythm(text: str):
    """"shockable", "non-shockable", or None: the last rhythm the turn states."""
    t = text or ""
    found = [(m.start(), "non-shockable") for m in _NON_SHOCKABLE.finditer(t)]
    masked = _NON_SHOCKABLE.sub(lambda m: " " * len(m.group(0)), t)
    found += [(m.start(), "shockable") for m in _SHOCKABLE.finditer(masked) if not v6_rule0.rhythm_denied(masked[:m.start()])]     # "no v-fib" (finding 158)
    return max(found)[1] if found else None
DROWNING_FIRST = "The drowning passage is first on the screen."
NEWBORN_FIRST = "The newborn passage is first on the screen."
_DOSE_QUESTION = re.compile(r"\b(?:dose|doses|dosing|dosage|how\s+much|how\s+many)\b", re.I)
_ARREST_USES, _CHILD_ARREST_USES = ({ln["tap"]["drug"]: ln["tap"]["use"] for ln in v6_rule0.load_card(t)["do_this"] if ln.get("tap")}
                                    for t in (ARREST, CHILD_ARREST_T))
_ARREST_TAPS = {t: {ln["tap"]["drug"]: ln["tap"] for ln in v6_rule0.card_lines(v6_rule0.load_card(t)) if ln.get("tap")}
                for t in (ARREST, CHILD_ARREST_T, TRAUMA_ARREST_T)}
UNSURE_LINE = "Unsure whether trauma or a medical cause"
# Asked for another way than the arrest card's IV or IO: "epi IM", "drip", "push dose" (not "I'm doing ...")
_NOT_ARREST_FORM = re.compile(r"(?<!')\bi\.?m\b(?!\s+(?:\w+ing|not|a|the|at|on|going)\b)|\bintramuscular\w*|\bin\s+the\s+(?:muscle|thigh)\b|\bneb\w*|\binfusion\b|\bdrip\b"
                              r"|\bpush[\s-]dose\b|\bintranasal\b", re.I)
_KG = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*(kg|kgs|kilos?|kilograms?|lbs?|pounds?)\b", re.I)
_CIRCUMSTANCE = re.compile(r"\bhypotherm\w*|\bdrown\w*|\bsubmersion\b|\bpregnan\w*|\bprego\b", re.I)
_CIRCUMSTANCE_WORD = ((r"hypotherm", "hypothermia"), (r"drown|submersion", "drowning"), (r"pregnan|prego", "pregnancy"))


def _stated_kg(text: str) -> Optional[float]:
    m = _KG.search(text or "")
    if not m:
        return None
    n = float(m.group(1))
    return n / 2.2046 if m.group(2).lower().startswith(("lb", "pound")) else n


def _age_words(text: str, kind: str) -> str:
    """The reply in words the age readers take: "6" is "6 years old", "grown man" is "adult"."""
    said = v6_reply.age_words(text)             # the age alone: not who said it (owner, 2026-12-28)
    if said and v6_rule0.arrest_age(said) == kind:
        return said
    if re.search(rf"\b{v6_ages.PARENT}\b", text, re.I):
        return kind
    said = _age_reply(text)
    if said and re.search(r"(?:months?|weeks?|days?)\W*$", said):
        said = f"{said.rstrip('.! ')} old"       # "6 months" is his age here
    if said and v6_rule0.arrest_age(said) == kind:
        return said
    years = v6_reply.age(text)[1]
    return f"{years} years old" if years is not None and v6_rule0.arrest_age(f"{years} years old") == kind else kind


def _arrest_reply(ask: str, text: str) -> Optional[str]:
    """The medic's answer to an arrest question, or None when the turn is not one."""
    import v6_record
    if v6_rule0.pulse_reply(text) == "unsure":
        return "unsure"
    if ask == "trauma":
        if v6_record.PLAIN_YES.match(text or ""):
            return "trauma"
        if v6_record.PLAIN_NO.match(text or "") or v6_rule0.trauma_denied(text) and v6_rule0.decide(v6_rule0.life_threats(text)) is None:
            return "not trauma"                 # "no trauma" (owner, 2026-12-25)
        return None
    said = _age_reply(text)
    return v6_rule0.arrest_age(said) if said else None


ASK_EPI = "On this card epinephrine is IM, or an infusion. IM or infusion?"
_IV_SAID = re.compile(r"\b(?:iv|io|intravenous(?:ly)?|bolus|push)\b", re.I)
_BY_MOUTH_SAID = re.compile(r"\bp\.?\s?o\b|\bby\s+mouth\b|\boral(?:ly)?\b|\bpee\s+oh\b", re.I)
_OTHER_EPI_USE = re.compile(r"\barrest\b|\bpulseless\b|\bcroup\b|\bstridor\b|\bbark\w*|\bbronchi\w*|\brespiratory\b|\bbrady\w*|\bhypotens\w*|\bpress(?:or|ure)\w*|\bbleed\w*|\bh(?:a)?emorrhag\w*"
                            r"|\bracemic\b|\bneb\w*|\bsedat\w*", re.I)
_HE_WEIGHS = re.compile(rf"\s*(?:he|she|they|it|pt|patient)(?:'s|\u2019s|'re|\s+is|\s+are)\s+(?:about\s+|around\s+)?({v6_ages._NUM})\s*[.!]*\s*", re.I)


EPI_BUTTONS = {"id": "epi", "buttons": [{"label": "IM", "say": "IM"}, {"label": "Infusion", "say": "infusion"}]}
_OTHER_ROUTE = re.compile(r"\b(?:sq|subq|sub[\s-]?cut\w*|sc|intranasal\w*|sub[\s-]?lingual\w*|sl|ett|neb\w*|inhaled)\b|(?-i:\bIN\b)", re.I)


# A plain request and no more: "epi drip running", "we started one" and "stop the epi drip" are not asking for a dose (2027-01-01)
_PLAIN_ASK = re.compile(r"(?:\b(?:epi|epinephrine|adrenaline|im|i\.\s?m|intramuscular(?:ly)?|infusion|drip|give|start|draw|up|do|let'?s|go|with|please|now|okay|ok|and|the|a|an"
                        r"|dose|for|him|her|them|anaphylaxis|kg|kilos?|kilograms?|pounds?|lbs?|years?|yr|yo|old|adult|child)\b|\d+|[\s,.!?-])+", re.I)


def _way_said(said: str) -> Optional[str]:
    """The one route said with epinephrine, "IM" or "infusion", or None: IV, two routes, one refused, or any word that is not part of
    asking for it, are still asked."""
    if not _PLAIN_ASK.fullmatch(said.strip()):
        return None
    if _IV_SAID.search(said) or _BY_MOUTH_SAID.search(said) or _OTHER_ROUTE.search(said) or v6_reply._NEGATOR.search(v6_reply.plain(said)):
        return None
    way = v6_reply.epi(re.sub(r"(?i)\bi\.\s?m\b\.?", "IM", said))      # "I.M."
    return way if way in ("IM", "infusion") else None


def _epi_reply(text: str) -> Optional[str]:
    """The answer to ASK_EPI: "IM", "infusion", "again" (yes, no or IV: neither one), or None for another turn."""
    t = " ".join((text or "").split())
    if v6_record.PLAIN_YES.match(t) or v6_record.PLAIN_NO.match(t) or re.fullmatch(r"(?:the\s+)?(?:iv|io|intravenous|push|bolus)(?:\s+push)?[\s.!?]*", t, re.I):
        return "again"
    if len(t.split()) > 8 or v6_rule0.life_threats(t) or v6_rule0.pulse_said(t) or _OTHER_EPI_USE.search(t):
        return None
    im, drip = bool(re.search(r"(?<!')\bi\.?m\b|\bintramuscular\w*|\bin\s+the\s+(?:muscle|thigh)\b", t, re.I)), bool(_INFUSION.search(t))
    return None if im == drip else "IM" if im else "infusion"


def _age_reply(text: str) -> Optional[str]:
    """The medic's answer to "Adult or child?" for a time that was not clear, in words that say it, or None."""
    n = re.fullmatch(rf"\s*(?:about\s+)?({v6_ages._NUM})\s*[.!]*\s*", text or "", re.I)
    if n:
        return f"{int(v6_ages.number(n.group(1)))} years old"
    said = " ".join((text or "").split())
    if re.fullmatch(rf"(?:it'?s\s+)?(?:(?:the|his|her|their)\s+)?{v6_ages.PARENT}[\s.!]*", said, re.I):
        return "adult"                          # "mother of a 6 year old": "the mother"
    return said if len(said.split()) <= 6 and v6_rule0.arrest_age(said) is not None and not v6_rule0.life_threats(said) \
        and not _DOSE_QUESTION.search(said) else None


# A dose question that names nothing but the drug, the patient and a route: the open card's own entry (owner, 2026-12-24)
_INFUSION = re.compile(r"\b(?:infusion|drip)\b", re.I)
_ROUTE_WORDS = {"im": "IM", "intramuscular": "IM", "iv": "IV", "io": "IV", "intravenous": "IV", "in": "IN", "intranasal": "IN", "neb": "NEB", "nebulized": "NEB", "nebulizer": "NEB"}
_WHO_SAID = re.compile(rf"\b\d{{1,3}}(?:\.\d+)?\s*(?:kg|kgs|kilos?|kilograms?|lbs?|pounds?)\b|\b{v6_ages._T}(?:\s*-?\s*old\b)?|\b\d{{1,2}}\s*(?:yo|y/o|y\.o\.)", re.I)
_PLAIN_DOSE_WORDS = set("""dose doses dosing dosage how much many what what's whats is was the a an of for to and so then ok okay now again another second next repeat
    first please tell me need want give i we do does should can he she they him her them his hers their this that my our patient patient's pt it adult child kid peds pediatric boy girl man
    woman gave given just already more use old""".split())


# The strict readers each question already had, and the life threats a reply to it may name
_OLD_REPLY = {
    "new": lambda t: "yes" if v6_record_yes(t) else "no" if v6_record_no(t) else None,
    "pulse": v6_rule0.pulse_reply, "who": v6_rule0.who_reply, "allergy": v6_allergy.reply, "epi": _epi_reply,
    "seizing": lambda t: "yes" if v6_record_plain_yes(t) else "no" if v6_record_plain_no(t) else None,
    "trauma": lambda t: _arrest_reply("trauma", t), "age": lambda t: _arrest_reply("age", t),
}
_ARRESTS = {ARREST, CHILD_ARREST_T, NOT_BREATHING_T}
_ASKED_ABOUT = {"new": set(), "pulse": _ARRESTS, "who": _ARRESTS, "allergy": {ANAPHYLAXIS_T}, "epi": {ANAPHYLAXIS_T}, "seizing": {SEIZURE_T},
                "trauma": set(), "age": set()}


def v6_record_yes(text: str) -> bool:
    import v6_record
    return bool(v6_record.YES.match(text or ""))


def v6_record_no(text: str) -> bool:
    import v6_record
    return bool(v6_record.NO.match(text or ""))


def v6_record_plain_yes(text: str) -> bool:
    import v6_record
    return bool(v6_record.PLAIN_YES.match(text or ""))


def v6_record_plain_no(text: str) -> bool:
    import v6_record
    return bool(v6_record.PLAIN_NO.match(text or ""))


def v6_lane_no_answer() -> str:
    import v6_lane
    return v6_lane.NO_ANSWER


def pinned_conversation(model: Optional[Callable] = None, form: bool = False) -> Optional[Conversation]:
    """A conversation on the pinned Pocket; None if Pocket cannot serve."""
    got = _pinned()
    if got is None:
        return None
    pp, bank, procedures = got
    api = PocketApi(pp, bank, pp.vocabulary(bank), procedures)
    return Conversation(api, pp.session(bank, lambda record: None, procedures), model, form=form)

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
import re
from typing import Callable, Optional

import v6_record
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


def tap(drug: str, use: str) -> Route:
    """Rule 2: a tap on a drug in an answer."""
    return Route(2, "pocket", f"{drug} for {use}", "tap")


def _alone(text: str, names: list) -> bool:
    """The turn is only a drug name (and punctuation)."""
    rest = text.lower()
    for n in names:
        rest = re.sub(rf"\b{re.escape(n['term'])}\b", " ", rest)
    return not re.sub(r"[^a-z0-9]+", "", rest)


def route(text: str, *, api, pocket_open: bool = False, listed: Optional[dict] = None) -> Route:
    """Rules 1 to 5 for one turn. `api` has names_a_drug(text) and dose_request(text), from Pocket.
    `listed`: {drug: use} of the last answer's drug list (rule 2a)."""
    if pocket_open:
        return Route(1, "pocket", text, "a Pocket question is open")
    names = api.names_a_drug(text)
    if listed and len(names) == 1 and _alone(text, names):
        drug = names[0]["drug"]
        if drug in listed:
            return Route(2, "pocket", f"{drug} for {listed[drug]}", "a drug the last answer listed")
    request = api.dose_request(text) if names else None
    question = bool(_QUESTION.search(text))
    if names or _FLUID.search(text):
        amount = bool(_AMOUNT.search(text)) or (bool(_GIVE.search(text)) and not question and bool(names))
        if amount or (request and request["stated_amount"]):
            return Route(3, "pocket", text, "an amount")
    if request and request["shape"] and not question:
        return Route(4, "pocket", text, "the dose-request shape")
    return Route(5, "model", None, "everything else")


# ── Pocket from the pinned checkout ─────────────────────────────────────────

@dataclasses.dataclass
class PocketApi:
    """Pocket's API 4 bound to the served list's vocabulary."""
    portal: object
    bank: object
    vocab: object

    def names_a_drug(self, text: str) -> list:
        return self.portal.names_a_drug(text, self.vocab)

    def dose_request(self, text: str) -> dict:
        return self.portal.dose_request(text, self.vocab)

    def pocket_words(self, text: str) -> str:
        return self.portal.pocket_words(text, self.vocab)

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
    pp, bank, _ = got
    return PocketApi(pp, bank, pp.vocabulary(bank))


# ── one conversation ────────────────────────────────────────────────────────

POCKET_OPEN = ("ask", "readback")      # Pocket's turns that wait for an answer


def _model_not_built(text: str, conversation) -> dict:
    return {"rule": 5, "lane": "model", "label": None, "written": "The model lane is not built yet.",
            "spoken": "The model lane is not built yet.", "summary": None, "pocket": None, "model_called": False}


class Conversation:
    """One medic's conversation: rule 0 and the vent cards, then rules 1 to 5, with one Pocket session
    for the whole conversation (Pocket's questions and steps walk on in it)."""

    def __init__(self, api: PocketApi, session, model: Optional[Callable] = None):
        self.api = api
        self.session = session
        self.pocket = v6_rule0.pocket_from_session(session, api.portal)
        self.record = v6_record.Record(api, lambda: session.patient)     # one record with Pocket (section 14)
        self.model = model or _model_not_built
        self.last_pocket: Optional[dict] = None
        self.listed: dict = {}
        self.pocket_said = ""          # what the open Pocket session has been told (its drug, for the hold)
        self.new_asked: Optional[dict] = None   # "New patient?" asked: {"text": the turn, "served": bool}

    @property
    def pocket_open(self) -> bool:
        return bool(self.last_pocket) and self.last_pocket["kind"] in POCKET_OPEN

    def _hold(self, text: str) -> Optional[str]:
        """D4 before any hand-off to Pocket (owner, 2026-12-14): the turn, with the drug an open Pocket question
        is already about, against the vital signs stated. Pocket's "PO" is read as "by mouth"."""
        import v6_lane
        words = f"{self.pocket_said if self.pocket_open else ''} {text}"
        words = re.sub(r"(?i)(?<![\w])p\.?o\.?(?![\w])", "by mouth", words)
        return v6_lane.vital_hold(words, self.record.vitals_text())

    def _held(self, r: Route, hold: str) -> dict:
        """The hold, Signed as its rules are; Pocket's open question is dropped, so no dose follows it."""
        if getattr(self.session, "_pending", None) is not None:
            self.session._cancel()
        self.last_pocket, self.pocket_said = None, ""
        return {"rule": r.rule, "threats": [], "label": "Signed", "lane": "hold", "card_ids": [], "lines": [],
                "taps": [], "spoken": hold, "written": hold, "summary": None, "pocket": None,
                "model_called": False, "route": r.why}

    def _to_pocket(self, r: Route) -> dict:
        hold = self._hold(r.say)
        if hold:
            return self._held(r, hold)
        # Pocket reads a whole request or nothing: it is sent the turn as it reads it (pocket_words),
        # or the turn itself when Pocket reads none of it, so Pocket says what it does not know.
        # A stated vital sign is cut out first, so its number never runs into a weight or an age
        # ("RR 30 4 year old" would read as 34 years).
        said = self.api.pocket_words(v6_record.without_vitals(r.say)) or r.say
        turn = self.pocket(said)
        self.last_pocket = turn
        self.pocket_said = f"{self.pocket_said} {r.say}".strip() if turn["kind"] in POCKET_OPEN else ""
        return {"rule": r.rule, "threats": [], "label": "Signed", "lane": "pocket", "card_ids": [], "lines": [],
                "taps": [], "spoken": turn["spoken"], "written": turn["text"], "summary": None,
                "pocket": turn, "model_called": False, "route": r.why}

    def _rest(self, text: str) -> dict:
        r = route(text, api=self.api, pocket_open=self.pocket_open, listed=self.listed)
        if r.lane == "pocket":
            return self._to_pocket(r)
        self.last_pocket = None
        self._patient_from(text)
        if v6_record.describes_only(text):          # rule 4a (owner, 2026-12-14): recorded, acknowledged
            said = f"Recorded: {' '.join(text.split()).rstrip(' .!,;')}."
            return {"rule": "describes", "threats": [], "label": None, "lane": "record", "card_ids": [],
                    "lines": [], "taps": [], "spoken": said, "written": said, "summary": None, "pocket": None,
                    "model_called": False}
        return self.model(text, self)

    def _patient_from(self, text: str) -> None:
        """A turn Pocket did not read: its weight, age and conditions go into Pocket's patient. A changed
        patient drops a read-back Pocket is waiting on, so a dose is never given for a weight or age that
        was not read back."""
        if self.record.note_patient(text) and getattr(self.session, "_pending", None) is not None:
            self.session._cancel()

    def _new_patient(self) -> None:
        """Decision 19: the record, Pocket's session (A1) and the last answer's drug list are cleared."""
        self.pocket("new patient")
        self.last_pocket, self.pocket_said = None, ""
        self.listed = {}
        self.record.clear()

    def _plain(self, spoken: str, rule: str) -> dict:
        return {"rule": rule, "threats": [], "label": None, "lane": "record", "card_ids": [], "lines": [],
                "taps": [], "spoken": spoken, "written": spoken, "summary": None, "pocket": None,
                "model_called": False, "record": self.record.as_dict()}

    def _answered_new(self, text: str) -> Optional[dict]:
        """The medic's answer to "New patient?" (owner, 2026-12-14)."""
        asked, self.new_asked = self.new_asked, None
        if v6_record.YES.match(text):
            self._new_patient()
            if asked["served"]:
                self.record.note(asked["text"])
                self._patient_from(asked["text"])
                return self._plain(v6_record.CLEARED, "new patient")
            out = self._turn(asked["text"])
            out["spoken"] = f"{v6_record.LEAD} {out['spoken']}"
            out["written"] = f"{v6_record.LEAD} {out['written']}"
            out["new_patient"] = True
            return out
        if v6_record.NO.match(text):
            return self._plain(v6_record.KEPT, "same patient") if asked["served"] else self._turn(asked["text"])
        return None                             # another turn: the question is dropped

    def _introduced(self, text: str) -> Optional[dict]:
        """A turn that introduces a patient while a record exists: "New patient?" before anything else. A life
        threat in it is still served at once, after the question (rule 0 is not delayed)."""
        if not v6_record.INTRODUCES.search(text) or self.record.is_empty():
            return None
        decision = v6_rule0.rule0(text)
        if decision is None:
            self.new_asked = {"text": text, "served": False}
            return self._plain(v6_record.ASK_NEW, "new person")
        self.new_asked = {"text": text, "served": True}
        out = v6_rule0.answer(decision, self._pocket_step)
        out["spoken"] = f"{v6_record.ASK_NEW} {out['spoken']}"
        out["written"] = f"{v6_record.ASK_NEW}\n{out['written']}"
        out["record"] = self.record.as_dict()
        return out

    def _pocket_step(self, say: str) -> dict:   # rule 0's failed-airway steps run in the same session
        turn = self.pocket(say)
        self.last_pocket = turn
        return turn

    def turn(self, text: str) -> dict:
        if self.new_asked is not None:
            out = self._answered_new(text)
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

    def _turn(self, text: str) -> dict:
        self.record.note(text)
        def pocket_step(say: str) -> dict:          # rule 0's failed-airway steps run in the same session
            turn = self.pocket(say)
            self.last_pocket = turn
            return turn
        out = v6_rule0.first(text, pocket=pocket_step, then=self._rest, trauma=bool(self.record.mechanism))
        if out.get("rule") in (0, "vent") and out.get("lane") != "pocket":
            self.last_pocket = None             # a card answered: Pocket's question is no longer open
            self._patient_from(text)
        out["record"] = self.record.as_dict()
        if not str(out.get("spoken") or "").strip() and not str(out.get("written") or "").strip():
            import v6_lane                      # no lane has an answer: the hold line, never a blank (2026-12-14)
            out["spoken"] = out["written"] = v6_lane.NO_ANSWER
            out["no_answer"] = True
        return out

    def tap(self, drug: str, use: str) -> dict:
        return self._to_pocket(tap(drug, use))


def pinned_conversation(model: Optional[Callable] = None) -> Optional[Conversation]:
    """A conversation on the pinned Pocket; None if Pocket cannot serve."""
    got = _pinned()
    if got is None:
        return None
    pp, bank, procedures = got
    api = PocketApi(pp, bank, pp.vocabulary(bank))
    return Conversation(api, pp.session(bank, lambda record: None, procedures), model)

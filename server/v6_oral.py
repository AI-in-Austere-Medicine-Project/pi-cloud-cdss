"""Nothing by mouth (owner, 2026-12-22; finding 90; V6_CHECK_RULES.md section 0).

The signed cautions of the oral_route_aspiration group (vitals_rules.json) are on while the medic's words, in this
turn or the record, say the patient has altered mental status, cannot swallow or is not protecting the airway, or has
a GCS of 8 or less. While one is on: it is on the screen, word for word, and said once per patient and whenever the
medic asks about something by mouth, but never on a life-threat card, an arrest or a Pocket step; every guideline
sentence that says to give food, drink, sugar or medicine by mouth is off the screen (one that says not to stays); and
a turn that asks to give something by mouth, or for a drug given only by mouth, is held. It is off when the medic later says the patient is awake, alert or able to swallow,
and "new patient" clears it. Code reads the medic's words; no model does.
"""
from __future__ import annotations

import dataclasses
import re
from typing import Optional

import vitals

GROUP = vitals.ORAL_ROUTE_GROUP


def _rx(p: str):
    return re.compile(p, re.I)


def _plain(text: str) -> str:
    return " ".join((text or "").replace("\u2019", "'").split())


# ── what the medic says of the patient ───────────────────────────────────────

_NOT_ABLE = (r"(?:can'?t|cannot|can\s+not|could\s*n'?t|could\s+not|won'?t|will\s+not|would\s*n'?t|unable\s+to|"
             r"not\s+able\s+to|is\s*n'?t\s+able\s+to|too\s+[\w-]+(?:\s+(?:and|or)\s+[\w-]+)?\s+to)")
_WHOSE = r"(?:(?:his|her|their|the|an|own|open|a)\s+){0,2}"
# "won't wake": these hold their own negation
_WONT_WAKE = (r"(?:can'?t|cannot|can\s+not|could\s*n'?t|won'?t|will\s+not|would\s*n'?t|unable\s+to|not\s+able\s+to)\s+"
              r"(?:be\s+)?(?:(?:get|seem\s+to\s+get)\s+(?:him|her|them)\s+to\s+)?(?:wake|woken|waken|awaken)\b"
              r"|\b(?:not|is\s*n'?t|ain'?t)\s+waking\b")
_NO_ANSWER = (r"(?:not|is\s*n'?t|ain'?t|no\s+longer|stopped)\s+responding\b(?!\s+(?:well\s+)?to\s+(?!pain|voice|verbal|"
              r"stimul|touch|me\b|us\b|questions|commands|name|his|her))")
_DRAGGED = "".join(rf"(?<!{w}\s)" for w in ("him", "her", "them", "pulled", "came", "come", "dragged", "left", "went", "it's"))
_LEVEL = r"(?:level\s+of\s+consciousness|loc)"
_LESS = r"(?:decreas(?:ed|ing)|reduced|depressed|diminished|lowered)"
AMS = _rx(r"\b(?:altered(?!\s+(?:sensation|gait|vision|taste|anatomy|dos))|ams|confused|confusion|disorient(?:ed|ation)"
          r"|disorientated|obtund(?:ed|ation)|somnolen(?:t|ce)|drowsy|drowsiness|letharg(?:ic|y)|stupor(?:ous)?"
          r"|unconsc?ious(?:ness)?|unresponsive(?:ness)?(?!\s+to\s+(?!pain|voice|verbal|stimul|touch))"
          r"|post-?\s?ictal|(?<!almost\s)(?<!nearly\s)pass(?:ed|ing)\s+out"
          r"|sleepy|(?:hard|difficult)\s+to\s+(?:wake|waken|awaken|rouse|arouse)|knocked\s+out(?!\s+(?:\w+\s+){0,3}?(?:teeth|tooth|"
          r"power|comms|lights?|radios?|engine|windows?|generator)\b)|" + _DRAGGED + r"out\s+cold"
          r"|" + _LESS + r"\s+" + _LEVEL + r"|" + _LEVEL + r"\s+(?:is\s+|has\s+)?" + _LESS +
          r")\b|\b(?:" + _WONT_WAKE + r")|\b" + _NO_ANSWER)
SWALLOW = _rx(r"\b" + _NOT_ABLE + r"\s+(?:even\s+)?(?:safely\s+)?swallow\b|\b(?:not|is\s*n'?t)\s+swallowing\b"
              r"|\b(?:not|is\s*n'?t|ain'?t)\s+(?:able\s+to\s+)?(?:protect|maintain)(?:ing)?\s+" + _WHOSE + r"airway\b"
              r"|\b" + _NOT_ABLE + r"\s+(?:protect|maintain)\s+" + _WHOSE + r"airway\b"
              r"|\bairway\s+(?:is\s+)?(?:not\s+(?:being\s+)?|un)protected\b|\bairway\s+is\s*n'?t\s+protected\b"
              r"|\bunprotected\s+airway\b|\b(?:trouble|difficulty)\s+(?:in\s+|with\s+)?swallowing\b")
_OWN_NEGATION = _rx(_WONT_WAKE + "|" + _NO_ANSWER + r"|(?!.*(?:trouble|difficulty)\s).*(?:swallow|airway)")
# "Confused about the dosing" is the medic, unless the words before say it is the patient
_THE_JOB = _rx(r"^\s+(?:about|over|as\s+to|regarding|(?:by|on|with)\s+(?:the|this|which|what|how)(?=[^,;.!?]{0,25}\b(?:dos|"
               r"concentration|protocol|guideline|card|calculation|dilution|math|step|do\b)))\b[^,;.!?]{0,40}?\b(?:dos(?:e|es|ing|age)|drugs?|meds?|"
               r"medications?|medicines?|concentrations?|volumes?|dilution|calculations?|math|protocols?|guidelines?|cards?|"
               r"steps?|instructions?|orders?|answers?|rates?|routes?|app|screen|give|do)\b")
_THE_PATIENT = _rx(r"\b(?:he|she|they|pt|patient|casualty|soldier|marine|child|man|woman|kid)(?:'s|'re|\s+(?:is|are|was|seems?|"
                   r"looks?|acts?|sounds?|gets?|became|remains))?\s+(?:(?:a\s+(?:bit|little)|very|so|still|really|now|more|"
                   r"getting|acting|also)\s+)*$")
# A negation or a history right before the word, with only these words between: not said of the patient now
_FILLER = (r"(?:\s+(?:any|a|at|all|been|be|longer|signs?|evidence|episodes?|hx|history|of|or|nor|and|really|very|overtly|"
           r"previous|prior|past|acutely|altered|mental|status|ams|confused|confusion|disoriented|drowsy|drowsiness|"
           r"sleepy|hard|lethargic|lethargy|obtunded|somnolent|unconscious|unresponsive|postictal|stuporous))*\s+$")
_NEGATED = _rx(r"(?:\b(?:not|no|never|without|denies|denied|nor|neither)|n't)" + _FILLER)
_HISTORY = _rx(r"\b(?:history|hx|h/o)(?:\s+of)?" + _FILLER)
_BECOMES = _rx(r"\b(?:if|in\s+case|unless)\b[^,.;!?]*\b(?:becomes?|gets?|goes|turns|starts?)\s+(?:[\w-]+\s+){0,2}$")
_NOT_HIM = _rx(r"\b(?:make|makes|making)\s+(?:him|her|them|patients?|people|you|me|us)\s+(?:\w+\s+)?$"
               r"|\b(?:i|we)\s+(?:feel|get|am|are|was|were)\s+(?:\w+\s+)?$|\b(?:we're|we\s+are)\s+all\s+$"
               r"|\b(?:medic|doc|crew|team|driver|provider|nurse|pilot)(?:'s|\s+(?:is|are|feels?|seems?))\s+(?:\w+\s+)?$|\b(?:got|has|have|had|makes?|made|making)\s+(?:me|us)\s+(?:so\s+)?$|\bme\s+$|\b(?:i'?m|i\s+am|we'?re|we\s+are|i\s+was)\s+(?:(?:a\s+bit|a\s+little|so|still|really|just|getting)\s+)?$"
               r"|\bpupils?\s+(?:(?:is|are|both|fixed|dilated|blown|and)\s+)*$"
               r"|\b(?:shock|hypotension|bleeding|pain|seizures?|fever)\s+(?:(?:is|that|was)\s+)?$")
_PAST = _rx(r"\b(?:was|were|had\s+been|initially|earlier|previously|at\s+first|found|before)\b")

_WHO = r"(?:he|she|they|pt|patient|casualty|(?:the|my|this)\s+\w+)"
_AWAKE = _rx(r"\b(?:awake|alert)\b|\bable\s+to\s+(?:safely\s+)?swallow\b|\b" + _WHO +
             r"\s+can\s+(?:now\s+)?(?:safely\s+)?swallow\b")
# Said beside "awake", these take it back: "awake but not alert", "awake but won't follow commands"
_NOT_ALERT = _rx(r"(?:\bnot\b|n't\b)\s+(?:(?:really|fully|very|quite|all\s+that|completely)\s+)?"
                 r"(?:awake|alert|oriented|making\s+(?:any\s+)?sense|follow\w*|answer\w*|respond\w*|talking|speaking|with\s+it)\b")
# The clause does not say the patient is awake now: denied, partly, wished for, asked, conditional or past
_NOT_AWAKE = _rx(r"\b(?:not|never|no|barely|hardly|scarcely|half|semi|partly|partially|somewhat|less|more|if|when|whenever|"
                 r"once|until|till|unless|before|after|keep|keeping|kept|stay|staying|stays|trying|try|to\s+be|was|were|"
                 r"had\s+been|earlier|previously|history|wait|should\s+be|needs?\s+to|gets?|getting|becomes?|intermittently|"
                 r"sometimes|briefly|occasionally|only|whether|sure|check|ensure|assess|maybe|think|hope|hopefully)\b|n't\b"
                 r"|^\W*(?:is|are|was|does|do|did|how|what|why|which|can|could|should|will|would)\b"
                 r"|\balert\s+(?:the|medevac|command|evac|a|my|them|everyone|someone|hq|higher)\b"
                 r"|\balert\s+to\s+(?:voice|verbal|pain|touch|loud)\b|\boriented\s*(?:x|times|to)\s*(?:0|1|2|zero|one|two|self|name|person)\b"
                 r"|\b(?:awake|alert)\W*\w*\s*\?$")
_CLAUSE = re.compile(r"[,;.!\n]+|(?<=\?)|\s+(?:but|though|although|however|yet)\s+", re.I)


def _clauses(text: str) -> list:
    return [c.strip() for c in _CLAUSE.split(text) if c.strip()]


def _said(rx, text: str) -> list:
    """[(clause number, the words as said, put in the past)]: each mention that is said of the patient now."""
    found = []
    for i, clause in enumerate(_clauses(text)):
        for m in rx.finditer(clause):
            before = clause[:m.start()]
            own = _OWN_NEGATION.match(m.group(0))      # "won't wake" is no denial
            if re.match("confus", m.group(0), re.I) and _THE_JOB.search(clause[m.end():]) and not _THE_PATIENT.search(before):
                continue
            if (not own and _NEGATED.search(before)) or _HISTORY.search(before) or _BECOMES.search(before) \
                    or _NOT_HIM.search(before):
                continue
            past = _PAST.search(before) or re.match(r"(?:passed|knocked)\s", m.group(0), re.I)       # "passed out, awake now"
            found.append((i, m.group(0).lower(), bool(past)))
    return found


def _awake_at(text: str) -> list:
    """[(clause number, "now" said)]: each clause that says the patient is awake, alert or able to swallow."""
    return [(i, bool(re.search(r"\bnow\b", c, re.I))) for i, c in enumerate(_clauses(text))
            if _AWAKE.search(c) and not _NOT_AWAKE.search(c)]


@dataclasses.dataclass
class State:
    """What the record holds of the patient's mental status and airway, in the medic's words."""
    ams: Optional[str] = None
    swallow: Optional[str] = None
    gcs: Optional[object] = None        # the last stated GCS reading; dropped when the patient is later awake
    said: bool = False                  # the caution was said to this patient's medic once

    def note(self, text: str) -> None:
        t = _plain(text)
        ams, swallow, awake = _said(AMS, t), _said(SWALLOW, t), _awake_at(t)
        gcs = vitals.parse_vitals(t)[0].get("gcs")
        low = gcs is not None and vitals._rule_armed(_rule("depressed_gcs_oral_route"), {"gcs": gcs}) is not None
        if awake and not low and not _NOT_ALERT.search(t):
            # In one turn "confused" wins over "awake", unless it is put in the past ("was unconscious, awake now") or
            # "now awake" comes after it
            now = max((i for i, n in awake if n), default=-1)
            ams, swallow = ([s for s in x if not s[2] and s[0] >= now] for x in (ams, swallow))
            if not ams and not swallow:
                self.clear()
                return
        self.ams = ams[-1][1] if ams else self.ams
        self.swallow = swallow[-1][1] if swallow else self.swallow
        self.gcs = gcs if gcs is not None else self.gcs

    def clear(self) -> None:
        self.ams = self.swallow = self.gcs = None

    def new_patient(self) -> None:
        self.clear()
        self.said = False

    def with_turn(self, text: str) -> "State":
        now = dataclasses.replace(self)
        now.note(text)
        return now

    # the signed rules ────────────────────────────────────────────────────────
    def _armed(self) -> Optional[dict]:
        readings = {"gcs": self.gcs} if self.gcs is not None else {}
        flags = {"ams_stated": bool(self.ams), "swallow_stated": bool(self.swallow)}
        return next((r for r in vitals.CAUTIONS if r.get("group") == GROUP
                     and vitals._rule_armed(r, readings, flags) is not None), None)

    @property
    def on(self) -> bool:
        return self._armed() is not None

    def caution(self) -> Optional[str]:
        """The signed caution, word for word; the first armed rule of the group speaks. None: the rule is off."""
        rule = self._armed()
        if rule is None:
            return None
        return rule["caution"].format(gcs=f"{self.gcs.value:g}" if self.gcs is not None else "")

    def hold(self, text: str, dose: bool = False) -> Optional[str]:
        """"Held: <as stated> stated." when the turn asks to give something by mouth while the rule is on."""
        return self.held() if self.on and asks_by_mouth(text, dose) else None

    def held(self) -> str:
        """The hold of the armed rule, as the medic stated it."""
        said = f"GCS {self.gcs.value:g}" if self._armed()["id"] == "depressed_gcs_oral_route" else self.ams or self.swallow
        return f"Held: {said} stated."


def _rule(rule_id: str) -> dict:
    return next(r for r in vitals.CAUTIONS if r["id"] == rule_id)


# ── the medic asks to give something by mouth ────────────────────────────────

_ASK = _rx(r"\b(?:can|could|should|shall|may|might|ok|okay|alright|safe|give|giving|let|letting|allow|allowed|offer|try|"
           r"start|push|feed|wants?|wanting|asking\s+for|asks\s+for|needs?|about|dose|how\s+(?:much|many)|do\s+(?:i|we))\b"
           r"|\?\s*$")
# The words tell of the past, of what the patient cannot or did not do, or name something else
_TELLS = _rx(r"(?:\b(?:after|from|been|was|were|while|since|stopped|started|had|not|never|nothing|nil|no|without|by|on|of|bad|"
             r"spoiled|difficulty|trouble|pain|painful|choked|choking|choke|too\s+[\w-]+\s+to|unable\s+to|nothing\s+to|"
             r"able\s+to|enough\s+to|can'?t|cannot|won'?t|refus\w+(?:\s+to)?|hasn'?t|isn'?t|n't)\s+(?:safely\s+|even\s+)?"
             r"(?:the\s+|a\s+|any\s+|his\s+|her\s+|their\s+)?)$")
_NAMES_ELSE = _rx(r"^\s*(?:ox\b|poison\w*|allerg\w*|borne|bolus|a\s+lot\b|heav\w+|too\s+much|driv\w+)")


# Added to the signed by-mouth words on 2026-12-22. With a GCS of 8 or less the earlier words hold wherever they are
# said, as before; these hold when the medic asks to give something by mouth ("choked on food" asks nothing).
ADDED = frozenset(("eat", "eating", "food", "feed", "sip", "sips", "oral intake", "po",
                   "water", "juice", "soda", "coffee", "tea", "milk", "pill", "tablet",
                   "sugar", "honey", "candy", "gatorade", "sports drink", "ors", "ice chips"))
# Water also washes, cools and is fallen into, and a pill is also something he took: these ask only when they are given
_DRINKS = r"(?:(?:water|juice|soda|coffee|tea|milk|pill|tablet|honey|gatorade|sports\s+drink|ice\s+chip)s?|cand(?:y|ies)|ors)"
# Sugar is also a blood test: it is an ask only when it is given, never when it is low, checked or his own
_SUGAR = _rx(r"\b(?:give|giving|given|offer|feed|(?:can|could|may|let|should)\s+(?:he|she|they|him|her|them|the\s+\w+)\s+(?:have|take|eat|get)|"
             r"rub|put|smear|needs?|wants?|try|let\s+(?:him|her|them)\s+(?:suck|chew|lick)\s+on)\b"
             r"(?:\s+(?!(?:blood|low|high|his|her|their|for|with|by|from|without|check|a|me|us|on|if|when|to|dextrose|d\d+|iv)\b)[\w'-]+){0,4}"
             r"\s+(?:a\s+(?=sugar\s+(?:packet|cube|tablet|pill|drink)))?sugar\b(?!\s*(?:is|was|of|level|reading|check|came|low|high|drop\w*|"
             r"fell|under(?!\s+(?:\w+\s+)?tongue)|below|over|above|control|at|test|[:=<>\d]))|^\W*(?:is|would)\s+(?:some\s+)?sugar\s+(?:ok|okay|safe|fine|alright)\b")
_MOUTH = _rx(r"\b(?:rub|put|smear|squirt)\b[^,;.!?]*\b(?:gums?|mouth|tongue|lips?|cheeks?)\b|\b(?:suck|chew|lick)\s+on\b")
_ON_THE_WAY = (r"(?:\s+(?:(?:cup|glass|bottle|sip|bit|mouthful|drop|lot|little|couple|can)s?\s+of\b"
               r"|(?!(?:with|in|into|from|on|onto|under|off|out|using|use|for|of|at|by|as|to|and|me|us|sterile|keep|avoid|without|"
               r"not|no|purif\w*|treat\w*|filter\w*|boil\w*|find|check|heat|irrigat\w*|flush\w*|cool\w*|bad)\b)[\w'%-]+)){0,6}\s+$")
_GIVE_A_DRINK = _rx(r"\b(?:give|giving|given|have|having|offer|let|drink|take|get|wants?|asking\s+for|asks\s+for|needs?|about|try|"
                    r"start|push)\b" + _ON_THE_WAY)
_NOT_NOW = _rx(r"\b(?:after|since|was|were|been|already|took|gave|drank|don'?t|do\s+not|not\s+to|never|if|had)\b(?![^?]*\bcan\s+(?:i|he|she|we|they)\b)")
_NOT_A_DRINK = _rx(r"^[\w-]*\s*(?:immersion|baths?|temperature|rescue|soluble|bottles?|jel|gel|flush|irrigation|heater|filter|"
                   r"purif\w*|submersion|exposure|intoxication|iv\b|by\s+(?:iv|tube)|(?:to|for)\s+(?:the\s+)?(?:irrigat\w*|wash\w*|cool\w*|"
                   r"rins\w*|clean\w*|flush\w*|burns?\b|wounds?\b|eyes?\b))|^\s+(?:dressings?|bandages?|gauze)\b"
                   r"|^\s+on\s+(?:(?:the|his|her|a)\s+)?(?:\w+\s+)?(?:burns?|wounds?|cuts?|ulcers?|skin|dressings?)\b")
_DRINK_OK = _rx(r"^\s*(?:is|are|would|will)\s+(?:(?:some|a|the|any|plain|cold|warm)\s+)*" + _DRINKS +
                r"\s+(?:be\s+)?(?:ok|okay|alright|safe|fine|allowed|good)\b|\bhow\s+(?:much|many)\s+" + _DRINKS +
                r"\s+(?:can|could|should|do|may)\s+(?:i|we|he|she|they)\s+(?:give|have|drink|take)\b"
                r"|^\W*(?:(?:just|some|a|the|any|little|more|plain|cold|warm|sugar|orange|apple)\s+){0,3}" + _DRINKS + r"\W*$")


# What he did before, never an ask: it holds nothing, with a GCS of 8 or less too (owner, 2026-12-22)
AFTER_DRINKING = _rx(r"\bafter\s+drinking\s+(?:(?:a|some|the|lots?|too|much|lot|of|bad|dirty)\s+){0,4}water\b")


def _asks_a_drink(clause: str, dose: bool = False) -> bool:
    """The clause asks to give water, juice, soda, coffee, tea, milk, a pill or a tablet (owner, 2026-12-22)."""
    if _NOT_NOW.search(clause):
        return False
    if _DRINK_OK.search(clause) or _SUGAR.search(clause):
        return True
    for m in re.finditer(rf"(?<![\w-])({_DRINKS})(?![\w-])", clause, re.I):
        if _NOT_A_DRINK.search(clause[m.end():]) or m.group(1) == "ORs":      # operating rooms
            continue
        if _MOUTH.search(clause) or _GIVE_A_DRINK.search(clause[:m.start()]) or (dose and re.match("pill|tablet", m.group(1), re.I)):
            return True
    return False


# A drug given only by mouth (finding 91): asked for, not already taken
_TOOK = _rx(r"\b(?:took|takes|taking|taken|on|overdos\w*|od|od'?d|allerg\w*|ingest\w*|swallowed|after|already|had|gave|"
            r"(?:was|been|were)\s+given|daily|history|hx|too\s+much|too\s+many)\b")


def asks_for_drug(text: str, names: list, sent: bool = False) -> bool:
    """The turn asks for one of the drugs named, not telling of one he took. `sent`: it is on its way to Pocket."""
    for clause in re.findall(r"[^,;.!?\n]+[?]?", _plain(text)):
        if any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", clause, re.I) for n in names) and not _TOOK.search(clause) \
                and (sent or _ASK.search(clause) or len(re.findall(r"\w+", clause)) <= 3):
            return True
    return False


def asks_about(text: str) -> bool:
    """The turn asks about something by mouth, so the caution is said again: to give it, or whether to keep him NPO."""
    return asks_by_mouth(text) or bool(re.search(r"\bnpo\b|\bnothing\s+by\s+mouth\b", text or "", re.I))


def terms() -> list:
    return _rule("stated_ams_oral_route").get("drugs", [])


def asks_by_mouth(text: str, dose: bool = False) -> bool:
    """The turn asks to give something by mouth: a signed by-mouth word, in a clause that asks or orders it, or said
    alone. "after drinking a lot of water" and "too drowsy to swallow" tell of the patient; they ask nothing. `dose`:
    the turn is on its way to Pocket, so it is an order already ("acetaminophen PO for fever")."""
    words = "|".join(re.escape(t) for t in sorted(terms(), key=len, reverse=True)
                     if not re.fullmatch(_DRINKS + "|sugar|ice chips", t, re.I))
    for clause in re.findall(r"[^,;.!?\n]+[?]?", re.sub(r"(?i)(?<!\w)p\.o\.(?!\w)", "PO", _plain(text))):
        if _asks_a_drink(clause, dose):
            return True
        for m in re.finditer(rf"(?<!\w)(?:{words})(?!\w)", clause, re.I):
            before, after = clause[:m.start()], clause[m.end():]
            if m.group(0).lower() == "swallow" and not re.search(r"\b(?:give|have|let|make)\b", before, re.I):
                continue                        # "can he swallow?" asks about the patient
            if _TELLS.search(before) or _NAMES_ELSE.search(after):
                continue
            if dose or _ASK.search(clause) or len(re.findall(r"\w+", clause)) <= 3:
                return True
    return False


# ── a guideline sentence that says to give something by mouth ────────────────

_NOT_THE_ROUTE = (r"(?:cavit|airway|mucos|intubat|temperature|thermom|hygiene|care\b|exam|(?:hyper)?secret|surg|trauma|ulcer|"
                  r"endotrach|gastric|and\s+maxillo|maxillo|lesion|injur|bleed|opening|tissue|thrush|candid|cancer|flora|"
                  r"structure|wound|lacerat|swab|contracep|commissure|suction|decontam|tube|mask|(?:or|and|/)\s*nas|nasal|"
                  r"pharyn|burn|history|report|present|transmission|vestib|region|competen|anti-?coagul|bioavail|absorp|"
                  r"iron\s+absorp|/\s*dental)")
_ROUTE = _rx(r"\bby\s+mouth\b|(?<!trans\s)(?<!trans-)\borally\b|(?<!fecal-)(?<!intra-)\boral\b(?!\s*(?:&|and|or|/)\s*nasal\s+airways?\b|\s*,\s*axillary\b)(?!\s*" + _NOT_THE_ROUTE + r")"
             r"|\bper\s+os\b|(?-i:\bORS\b)|\bONS\b|\bwater\s*\+\s*salt\s*\+\s*sugar\b|\bODT\b|\bable\s+to\s+(?:safely\s+)?swallow\b|\btaken\s+with\s+(?:food|meals|water)\b|\bdisintegrating\b"
             r"|\b(?:glucose|dextrose|sugar)\s+(?:gel|paste|tablets?|tabs?|packets?|cubes?)\b|\bsips?\b|\bsipping\b"
             r"|\b(?:teaspoons?|tsp|tablespoons?|tbsp)\b[^.]{0,25}\b(?:sugar|salt|honey)\b|\bsugary\b|\bactivated\s+charcoal\b"
             r"|\bpill\s+pack\b|\b(?:\d+|one|two|three|four|take|taking|mg)\s+(?:tablets?|tabs?|pills?)\b|\blozenges?\b"
             r"|\bchew(?:ed|ing|able)?\b(?!\s+(?:tobacco|gum))|\bg(?:rams?)?\s+(?:of\s+)?(?:carbohydrates?|CHO)\b")
_PO = _rx(r"(?<![\w-])(?:po|p\.o\.)(?![\w-]|\s?box\b|\s+values?\b)")
_TAKES = _rx(r"\b(?:eat|eats|eating|drink|drinks|drinking(?!\s+water\b)|snacks?|meals?|candy|juice|soda|honey|broth|bouillon|"
             r"soup|beverages?)\b")
_FOODS = (r"(?:foods?|water|liquids?|carbohydrates?|sugars?|salts?|caffeine|coffee|tea|milk|calories|nutrition)")
_FLUIDS = r"(?:fluids?|hydration|rehydration|electrolytes?)"
_GIVES = _rx(r"\b(?:give|giving|given|provid\w+|offer\w*|receiv\w+|encourag\w+|consum\w+|ingest(?:ing)?|supplement\w*\s+with)\s+"
             r"(?:[\w/-]+\s+){0,3}?" + _FOODS + r"\b"
             r"|\b(?:offer\w*|encourag\w+|push|drink\w*|(?:intake|consumption)\s+of)\s+(?:[\w/-]+\s+){0,3}?" + _FLUIDS + r"\b"
             r"|\b(?:" + _FOODS + "|" + _FLUIDS + r")\s+(?:intake|consumption|ingestion|ad\s+lib\w*)\b"
             r"|\bcarbohydrate\b[^.]*\bintake\b|\bfoods?\s*(?:,|and|or|and/or)\s*(?:water|liquids?|fluids?|drinks?)\b"
             r"|\b(?:liquids?|water|fluids?|drinks?)\s*(?:,|and|or|and/or)\s*foods?\b")
# Not a mouth's: by a vein or a tube, or water that washes, cools or is being made safe
_NOT_BY_MOUTH = _rx(r"\b(?:iv|io|intravenous\w*|i\.v\.|intraosseous|infus\w*|parenteral\w*|bolus\w*|irrigat\w*|crystalloid\w*|"
                    r"tube|enteral\w*|nasogastric|ngt?|ogt?|wash\w*|soap|rins\w*|immers\w*|sterile|disinfect\w*|purif\w*|"
                    r"filter\w*|bath\w*|shower\w*|cool\w*|contaminat\w*|inspection)\b")
# The word is about something else in the whole sentence
_ELSEWHERE = ((_rx(r"\bhoney\b"), _rx(r"\bdressings?\b|\bwounds?\b|\btopical\w*\b|\bantimicrobial\b")),
              (_rx(r"\b(?:drink\w*|beverages?)\b"), _rx(r"\balcohol\w*\b|\bbinge\b|\bdrinkers?\b|\bunhealthy\b")),
              (_rx(r"\bpo\b"), _rx(r"\bpco\b|\btco\b|\bblood\s+gas\w*\b")),
              (_rx(r"\b(?:tablets?|tabs?|pills?)\b"), _rx(r"\bformaldehyde\b|\biodine\b|\bchlorine\b|\bfeeding\s+tube\b|\bdisinfect\w*")))
# The sentence says not to, or says the patient cannot: "do not give", "nothing by mouth", "unable to take PO"
_NEG = (r"(?:\b(?:not|never|nothing|nil|npo|avoid\w*|withh[eo]ld\w*|cannot|(?<!or\s)without|refrain\w*|stop\w*|discontinu\w*|"
        r"unable|inability|contraindicat\w*|discourag\w*|prohibit\w*|restrict\w*|limit\w*|rather\s+than|instead\s+of|"
        r"intoleran\w*|over)\b|n't\b)")
_REFUSES = _rx(_NEG + r"(?:[\s/,]+(?!(?:unless|until|if|but|when|once|then)\b)[^\s,;:.]+){0,9}?[\s/,(]*$"
               r"|\bno(?:\s+[^\s,;:.]+){0,4}?[\s/,(]*$"       # "no food or drink", not "no wheeze: <a drug> 25 mg PO"
               r"|\b(?:risks?|dangers?)\s+of\s+(?:[\w-]+\s+){0,2}$")
_REFUSED_AFTER = _rx(r"^\s*(?:fluids?\s+|intake\s+)?(?:restrictions?|limitation)\b|^(?:\s*(?!\((?:im|iv|io|in|pr)\b)[\w/()][\w/()-]*){0,6}?\s+(?:(?:is|are|be)\s+(?:absolutely\s+|relatively\s+|strictly\s+)?"
                     r"(?:contraindicated|avoided|withheld|restricted|reduced|stopped|discouraged|prohibited)|(?:should|must|may|can|is|are)\s*"
                     r"(?:not|n't)\b|cannot\b|not\s+(?:recommended|possible|tolerated|feasible|available|an\s+option|safe)\b)")
_DOUBLE = _rx(r"\b(?:do\s+not|don't|never|not|without|no\s+(?:need|reason)\s+to)\s+(?:delay\w*|withhold\w*|wait\w*|hesitate|"
              r"restrict\w*|limit\w*|avoid|stop)\b|\bnot\s+only\b")
# A new instruction starts a new clause: "do not give plain water, provide oral fluids"
_NEW_CLAUSE = _rx(r"[;:]|\.\s|\s[-\u2013\u2014]\s|(?:,|\band\b|\bthen\b)\s*(?:then|but|give|use|consider|administer|provide|offer|encourage|"
                  r"start|begin|have|let|allow|able|switch|transition|convert|change|resume|continue)\b")


def _mentions(sentence: str):
    for rx in (_ROUTE, _PO, _TAKES) + (() if _NOT_BY_MOUTH.search(sentence) else (_GIVES,)):
        for m in rx.finditer(sentence):
            if not any(word.search(m.group(0)) and other.search(sentence) for word, other in _ELSEWHERE):
                yield m


def by_mouth(sentence: str) -> bool:
    """The sentence says to give food, drink, sugar or medicine by mouth. One that only says not to, or that the
    patient cannot, does not."""
    s = _plain(sentence)
    for m in _mentions(s):
        clause = _NEW_CLAUSE.split(s[:m.start()])[-1]
        if _DOUBLE.search(clause) or not (_REFUSES.search(clause) or _REFUSED_AFTER.search(s[m.end():])):
            return True
    return False


# A guideline table or bullet list reaches the screen as one long "sentence": each cell and each bullet is judged alone
_PIECE = re.compile(r"(?=[\uf0b7\u2022\u25aa\u25e6\u25cf\uf0a7]\s?)|(?<=\|)(?=\s)")


def pieces(sentence: str) -> list:
    return [p for p in _PIECE.split(sentence) if p]


def without_by_mouth(sentence: str) -> str:
    """The sentence with each piece that says to give something by mouth left out; "" when nothing is left."""
    if not by_mouth(sentence):
        return sentence
    kept = [p for p in pieces(sentence) if not by_mouth(p)]
    out = "".join(kept).strip()
    return out if re.search(r"[A-Za-z]{3}", out) and not by_mouth(out) else ""


def _text_without(text: str) -> str:
    import v6_bench_check as bc
    lines = [[without_by_mouth(x) for x in line] for line in bc.modules().nc.split_sentences(text)]
    return "\n".join(filter(None, (" ".join(x.strip() for x in line if x.strip()) for line in lines)))


def off_the_screen(screen, names=None):
    """The lane's screen with every sentence that says to give something by mouth taken off its passages; the rest of
    each passage, Pocket's drugs and their taps stay. `names`: sentence -> the drugs it names. A passage with nothing
    else to say is not shown."""
    import v6_lane
    done: dict = {}

    def finding(f):
        if id(f) not in done:
            text = _text_without(f.text) if any(True for _ in _mentions(_plain(f.text))) else f.text
            said = " ".join(x for x in v6_lane._sentences(text) if not v6_lane.STUB_LINE.match(x))
            if text != f.text and len(re.findall(r"[A-Za-z]+", said)) < 4:
                done[id(f)] = None
            else:
                done[id(f)] = dataclasses.replace(
                    f, text=text, grades=v6_lane._grades_kept(f.tags, text) if f.tags else f.grades,
                    sentences=[(y, r) for y, r in ((without_by_mouth(x), r) for x, r in f.sentences) if y])
        return done[id(f)]

    screens: dict = {}                  # a Reference screen shown alone is its own model_view

    def one(s):
        if s is None or id(s) in screens:
            return screens.get(id(s))
        findings = [g for g in map(finding, s.findings) if g is not None]
        out = screens[id(s)] = dataclasses.replace(s, findings=findings)
        out.model_view, out.reference_view = one(s.model_view), one(s.reference_view)
        if names is not None and [f.text for f in s.findings] != [f.text for f in findings]:
            shown = {n for f in findings for n in names(f.text)}      # "The findings also name" only what they still name
            out.drugs = [dataclasses.replace(d, named_in_findings=d.named_in_findings and d.name.lower() in shown)
                         for d in s.drugs]
        if s.findings and not findings:
            out.note = None if any(d.in_pocket for d in out.drugs) else v6_lane.NO_ANSWER
        return out
    return one(screen)

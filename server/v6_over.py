"""The problem is over, as the medic says it (owner, 2026-12-25): the pulse is back, he breathes again, he is better, the bleeding stopped.
Words only: no model, no dose. What is asked, hoped for, doubted or denied is not said ("if we get ROSC", "no ROSC yet", "a pulse with
compressions"), a part of it is not over ("a little better", "better but still wheezing"), and what is said last stands."""
from __future__ import annotations

import re

import v6_allergy
import v6_rule0


def _rx(p: str) -> re.Pattern:
    return re.compile(p, re.I)


_NEXT = _rx(r"\b(?:now\s+)?what(?:'?s|\s+is)?\s+(?:next|else|now)\b(?!\s+(?:after|once|when|if|with|for|about)\b)|\bnow\s+what\b|\bnext\s+steps?\b(?!\s+(?:after|once|when|if|with|for)\b)"
            r"|\bwhat\s+(?:do|should|can)\s+(?:i|we)\s+do(?:\s+(?:next|now))?(?=\s*(?:$|[?.!,;]))")
# In the same clause, before it: not said of him now
_MAYBE = _rx(r"\b(?:if|whether|when|once|until|till|unless|before|in\s+case|no|not|never|without|\w+n't|cannot|try|tries|trying|tried|hop(?:e|es|ing)|want|wants|need|needs|wait\w*|check\w*|look\w*|for|sure|unsure"
             r"|think|maybe|might|may|would|will|should|could|(?:do|does)(?!\s*$)|did|how|almost|nearly|get|bring|thought|chances?|odds|lost(?=\s*$)|is\s+there|have\s+(?:we|you|they)|(?:is|are|has)\s+(?:he|she|it|they|the|his|her|their|breath|bleeding)|what\b.*\bafter)\b(?:(?!\bbut\b)[^,.;!?])*$")
_ASKED = _rx(r"[^,.;!]*\?")


def plain(text: str) -> str:
    return _NEXT.sub(" , ", " ".join((text or "").replace("\u2019", "'").split()))


def _said(rx: re.Pattern, t: str) -> list:
    return [m for m in rx.finditer(t) if not re.search(r"(?:^|[,.;!?])\s*(?:are|did|does)\s+$", t[:m.start()], re.I) and not _MAYBE.search(t[:m.start()]) and not _ASKED.match(t[m.end():])]


# ── the pulse ──
_BACK = _rx(r"\brosc\b|\breturn\s+of\s+(?:spontaneous\s+)?circulation\b|\bpulses?\s+(?:(?:is|are|has|have|just|now)\s+)*(?:come\s+|came\s+)?(?:back|returned|restored)\b|\b(?:regained|restored)\s+(?:a\s+|his\s+|her\s+|the\s+)?pulses?\b|\bpositive\s+pulses?\b"
            r"|\bheart(?:'s|\s+is)?\s+beating(?:\s+again)?\b|\b(?:got|have)\s+(?:him|her|them|'?em|it|(?:the|my|our)\s+(?:patient|pt|casualty|guy|kid|child|baby|boy|girl|man|woman))\s+back\b(?!\s+(?:in(?!\s+(?:\w+\s+){1,2}(?:min\w*|sec\w*))|on(?!\s+(?:\w+\s+){1,3}shock)|to|into|at|inside|from|under|out)\b)"
            r"|\b(?:he|she)(?:'s|\s+is|\s+came)\s+back(?=\s*(?:$|[,.;!]))")
_HAD = _rx(r"\b(?:had|monitor|ekg|ecg)\b[^,.;!?]*$")
_NOT_SO = _rx(r"\s*(?:(?:was|is|has|been)\s+)*(?:not|never|lost|briefly)\b|\s*of\s+(?:0|zero)\b")      # "ROSC not achieved"
_LOST = _rx(r"\blost\s+(?:it|him|her|them)\b|\bre-?\s?arrest(?:ed|ing|s)?\b|\barrested\s+again\b|\b(?:it|pulse)(?:'s|\s+is)\s+gone\b")


_ONE_TIME = _rx(r"\bonce\b(?=\s+and\b)")            # "shocked once and got him back" is a count, not "once we get him back"


def _back_at(text: str):
    """(the words, where it was last said to be back) or None."""
    t = _ONE_TIME.sub(" ", v6_rule0._CARDIOPULMONARY.sub("cardiac arrest", plain(text)))
    back = [m for m in _said(_BACK, t)]
    back += [m for m in _said(v6_rule0._PULSE_YES, t) if not _HAD.search(t[:m.start()]) and not v6_rule0.WITH_CPR.match(t[m.end():])]
    gone = [m for m in v6_rule0._PULSE_NO.finditer(t) if not v6_rule0._SITE_PULSE.search(t[m.start():m.end() + 60])]
    back = [m for m in back if not _NOT_SO.match(t[m.end():]) and not any(a.start() < m.end() and m.start() < a.end() for a in gone)]
    if not back:
        return None
    m = max(back, key=lambda m: m.end())
    after = t[m.end():]
    if any(g.start() >= m.end() for g in gone) or _LOST.search(after) or v6_rule0.arrest_now(after):
        return None
    return t, m


def pulse_back(text: str) -> bool:
    """The turn says his pulse is back, or that he has one, and not that he lost it after."""
    return _back_at(text) is not None


def said_back(text: str) -> bool:
    """In words that say it came back: "ROSC", "pulse is back", not only "has a pulse"."""
    at = _back_at(text)
    return at is not None and bool(_said(_BACK, at[0]))


def arrest_before(text: str) -> bool:
    """The same turn names the arrest that is over: "he was pulseless, now has a pulse"."""
    at = _back_at(text)
    return at is not None and v6_rule0.arrest_now(at[0][:at[1].start()])


def pulse_lost(text: str) -> bool:
    """After a pulse that was back: it is gone again, in any words."""
    t = plain(text)
    return not pulse_back(t) and (v6_rule0.arrest_now(t) or v6_rule0.pulse_said(t) == "no" or bool(_said(_LOST, t)))


# ── he is better ──
_WHO = r"(?:he|she|they|it|pt|patient|casualty|kid|child|baby|guy|everything|vitals|breathing)"
_IS = r"(?:'s|'re|\s+is|\s+are|\s+has|\s+have|\s+was|\s+been|\s+looks?|\s+looking|\s+seems?|\s+feels?|\s+feeling|\s+doing|\s+got|\s+gotten|\s+now|\s+all|\s+much|\s+a\s+lot|\s+way|\s+really|\s+totally|\s+completely|\s+finally|\s+breathing)*"
_END = r"(?=\s*(?:$|[,.;:!?]|(?:now|and|so|then|after|since|today|again|but)\b))"
_BETTER = _rx(rf"\b{_WHO}{_IS}\s+(?:better|fine|ok(?:ay)?|good|stable|stabili[sz]ed|normal|recovered|back\s+to\s+normal){_END}"
              rf"|\b{_WHO}{_IS}\s+better(?=\s+with\b)"
              rf"|(?:^|[,.;!]\s*)(?:(?:much|all|a\s+lot|feeling|doing|looking|breathing)\s+)*better\s+now\b|^\W*(?:much\s+|all\s+)?better\W*$|\bbreathing\s+(?:better|easier|fine|normally)\s+now\b")
_IS_HE = _rx(r"\b(?:is|are|was|has|does|did)\s*$")
_PART = _rx(r"\b(?:a\s+little|little|a\s+bit|bit|slightly|somewhat|some|kinda|kind\s+of|getting|barely|starting)\b[^,.;!?]*$")
_STILL = _rx(r"\bstill\b|\bexcept\b|\bbut\b(?!\s*(?:$|[,.;]|now\b))|\bthen\s+(?:it\s+|he\s+|she\s+)?(?:started|came|got\s+worse)\b|\bagain\b")


def better(text: str) -> bool:
    t = plain(text)
    return not _STILL.search(t) and any(not _IS_HE.search(t[:m.start()]) and not _PART.search(m.group(0)) and not _PART.search(t[:m.start()]) for m in _said(_BETTER, t))


def awake(text: str) -> bool:
    """Awake, talking or conscious: he breathes, and he is not seizing."""
    t = plain(text)
    return v6_rule0.unresponsive(t) is False and bool(_said(v6_rule0._RESPONSIVE, t)) or bool(_said(_rx(r"\b(?:woke|waking)\s+up\b|\bcame\s+to\b(?=\s*(?:$|[,.;!]))"), t))


# ── breathing ──
_BREATHES = _rx(r"\bspontaneous\s+(?:breath\w*|respirations?|resps?)\b|\b(?:respirations?|resps?|breathing)\s+(?:(?:are|is|have|has)\s+)?(?:back|returned|resumed)\b"
                r"|\bbreathing\s+(?:spontaneously|normally|well|fine|better)\b|\btaking\s+(?:his\s+|her\s+)?(?:own\s+)?breaths\b")
_WEAKLY = _rx(r"\s*for\b|[^,.;!?]*\b(?:barely|hardly|shallow\w*|slow\w*|irregular\w*|weak\w*|poor\w*|labou?red|a\s+little|a\s+bit|on\s+and\s+off|bag|bagging|bvm|tube|vent|ventilator|assist\w*|help)\b")


def breathes(text: str) -> bool:
    """The turn says he breathes again by himself."""
    t = v6_rule0._NO_BREATH.sub(",", plain(text))
    if v6_rule0.not_breathing(text) or v6_rule0.slow_breathing(text):
        return False
    return any(not _WEAKLY.match(t[m.end():]) for rx in (v6_rule0._BREATHES_AGAIN, _BREATHES) for m in _said(rx, t))


# ── each card's own words ──
_GONE = r"(?:(?:has|have|is|are|was|'s|now|all|finally|completely|just|been)\s+)*"
_IT = _rx(rf"\b(?:it|that)(?:'s)?\s+{_GONE}(?:stopped|over|resolved|gone|fixed|controlled|under\s+control|went\s+away){_END}")
_BLEED_OVER = _rx(rf"\b(?:bleed(?:ing)?|h(?:a)?emorrhage)(?:'s)?\s+(?:from\s+(?:\w+\s+){{1,3}}?)?{_GONE}(?:stopped|controlled|under\s+control|contained|resolved)\b|\bstopped\s+(?:the\s+|his\s+|her\s+|all\s+(?:the\s+)?)?bleeding\b"
                  r"|\b(?:got|have)\s+(?:the\s+|his\s+|her\s+)?bleeding\s+(?:stopped|controlled|under\s+control)\b|\bh(?:a)?emostasis\b")
_BLEED_NONE = _rx(r"\b(?:no\s+longer|not|isn't)\s+bleeding(?:\s+(?:any\s?more|now))?(?=\s*(?:$|[,.;!]))|\bno\s+more\s+bleeding\b")
_SHOCK_OVER = _rx(rf"\bshock\s+{_GONE}(?:resolved|over|gone|better)\b|\bout\s+of\s+shock\b")
_SHOCK_NONE = _rx(r"\b(?:no\s+longer|not|isn't)\s+(?:in\s+shock|shocky)(?:\s+any\s?more)?\b")
_TENSION_OVER = _rx(rf"\bbreath\s+sounds\s+{_GONE}(?:back|equal|normal|good|present|returned|improved)\b|\b(?:tension|pneumo\w*|ptx)\s+{_GONE}(?:resolved|relieved|released|gone|fixed|over|better)\b"
                    rf"|\blung\s+{_GONE}(?:back\s+)?(?:up|re-?expanded)\b")
_ALLERGY_OVER = _rx(rf"\b(?:reaction|symptoms|anaphylaxis)\s+{_GONE}(?:resolved|over|gone|stopped|better|went\s+away|cleared)\b|\bno\s+more\s+symptoms\b")
_SIGN_OVER = {"swelling": _rx(rf"\bswelling\s+{_GONE}(?:gone|went\s+(?:down|away)|down|resolved|better)\b|\bno\s+more\s+swelling\b"),
              "wheezing": _rx(rf"\bwheez\w*\s+{_GONE}(?:gone|stopped|resolved|cleared|better)\b|\bno\s+(?:more|longer)\s+wheezing\b|\blungs\s+{_GONE}clear\b"),
              "breathing": _rx(r"\bbreathing\s+(?:is\s+)?(?:fine|ok(?:ay)?|normal\w*|well|easy|easily|easier|good|better)\b"),
              "pressure": _rx(rf"\b(?:bp|pressure)\s+{_GONE}(?:back\s+up|normal|up|better|good)\b")}
BLEEDING = ("limb_bleeding", "junctional_hemorrhage")


def over(threat: str, text: str, signs=()) -> bool:
    """This open card's problem is said to be over. `signs`: the anaphylaxis signs said before, each of which must be gone when only a
    sign is named."""
    t = plain(text)
    if threat in BLEEDING:
        return not _STILL.search(t) and bool(_said(_BLEED_OVER, t) or _BLEED_NONE.search(t) and not _rx(r"\bif\b|\?").search(t) or _said(_IT, t)) or better(text)
    if better(text):
        return True
    if threat == "not_breathing_with_pulse":
        return breathes(text) or awake(text)
    if threat == "choking":
        return breathes(text)
    if threat == "active_seizure":
        return awake(text)
    if _STILL.search(t):
        return False
    if threat == "hemorrhagic_shock":
        return bool(_said(_SHOCK_OVER, t) or _SHOCK_NONE.search(t))
    if threat == "tension_pneumothorax":
        return bool(_said(_TENSION_OVER, t) or _said(_IT, t))
    if threat == "anaphylaxis":
        if _said(_ALLERGY_OVER, t) or _said(_IT, t):
            return True
        gone = {k for k, rx in _SIGN_OVER.items() if _said(rx, t)}
        return bool(gone) and not (set(signs) | v6_allergy.signs(without(text, ("anaphylaxis",)))[0]) - gone
    return False


_OWN = {"hemorrhagic_shock": (_SHOCK_OVER, _SHOCK_NONE), "tension_pneumothorax": (_TENSION_OVER,), "anaphylaxis": (_ALLERGY_OVER, *_SIGN_OVER.values()),
        **{t: (_BLEED_OVER, _BLEED_NONE) for t in BLEEDING}}


def without(text: str, threats) -> str:
    """The turn without the parts that say these are over, so "leg bleeding is controlled" is not read as bleeding now."""
    rxs = [rx for t in threats for rx in _OWN.get(t, ())]
    parts = re.split(r"[,;!?\n]+|\.(?!\d)|\b(?:but|and|then|now)\b", (text or "").replace("\u2019", "'"))

    def says_it(p):
        return any(rx.search(p) for rx in rxs) or better(p) or "adult_cardiac_arrest" in threats and pulse_back(p) or "not_breathing_with_pulse" in threats and (breathes(p) or awake(p))
    return ", ".join(p.strip() for p in parts if p.strip() and not says_it(p))


# ── it comes back ──
_RETURNS = _rx(r"\b(?:worse|worsening|relaps\w+|rebound\w*|recurr\w+)\b|\b(?:it|symptoms|swelling|bleeding|wheezing|shock|reaction|hives|tension)(?:'s|'re)?\s+(?:(?:is|are|has|have|just|now)\s+)*(?:back|return\w*|coming\s+back|came\s+back"
               r"|start(?:ed|ing)\s+(?:back\s+)?(?:up\s+)?again)\b|\b(?:bleeding|wheezing|swelling|seizing)\s+again\b|\bre-?bleed\w*")


def returns(text: str) -> bool:
    return bool(_said(_RETURNS, plain(text)))


# ── "what next" while the card is open (owner, 2026-12-25; finding 148) ──
# It goes back to the open card, whatever else is said, unless a new problem is named. So this lists problems, and never the words
# of the same one: what is not here is the open card's.
_NEXT_ANY = _rx(_NEXT.pattern.split(r"|\bnow\s+what")[0].replace("|else", "") + r"|\bnow\s+what\b|\bnext\s+steps?\b(?!\s+(?:after|once|when|if|with|for)\b)|\bwhat\s+else\b(?=\s*(?:$|[?.!,;]))"
                r"|\bwhat(?:'?s|\s+is)?\s+(?:next|now)\s+(?:for|with)\s+(?:him|her|them|this\s+(?:one|guy|patient))\b"
                r"|\bwhat\s+(?:else\s+)?(?:do|should|can)\s+(?:i|we)\s+do(?:\s+(?:next|now|else))?(?=\s*(?:$|[?.!,;]))")
_BODY = r"(?:arm|leg|wrist|ankle|hip|femur|tibia|rib|ribs|neck|back|jaw|nose|hand|foot|finger|toe|collarbone|clavicle|pelvis|shoulder|knee|elbow|skull|bone|bones|humerus|spine)"
_PROBLEMS = {
    "pain": r"\b(?:pain|pains|painful|ache|aches|aching|hurts?|hurting|headaches?|migraines?|cramps?|cramping|colic)\b",
    "injury": rf"\bfractur\w*|\bbro(?:ke|ken)\s+(?:\w+\s+)?{_BODY}\b|\b{_BODY}\s+(?:is|looks)\s+broken\b|\bdislocat\w*|\bsprain\w*|\bburns?\b|\bburned\b(?!\s+through)|\blacerat\w*|\beviscerat\w*|\bimpaled\b|\bavuls\w*"
              r"|\b(?:head|brain|spinal|spine|neck|eye|pelvic|abdominal|chest|crush|blast|inhalation)\s+(?:injur\w+|trauma|wound)|\binjur(?:y|ies)\b|\bconcuss\w*|\btbi\b|\bcompartment\s+syndrome\b|\b(?:blown|unequal)\s+(?:\w+\s+)?pupils?\b"
              r"|\bflail\b|\b(?:snake|spider|scorpion|dog|animal|tick)\s*-?bit\w*|\bbitten\b|\bstung\b|\belectrocut\w*|\bfrostbit\w*",
    "bleeding": r"\bbleed(?:s|ing)?\b|\bh(?:a)?emorrhag\w*|\bnosebleed\w*|\bepistaxis\b|\b(?:coughing|throwing|vomiting)\s+(?:up\s+)?blood\b",
    "breath": r"\b(?:can'?t|cannot|can\s+not|trouble|difficulty|hard\s+time|struggling\s+to)\s+breath\w*|\bshort(?:ness)?\s+of\s+breath\b|\bsob\b|\brespiratory\s+(?:distress|failure)\b",
    "airway illness": r"\basthma\w*|\bcopd\b|\bcroup\b|\bpneumonia\b|\bpulmonary\s+(?:edema|embol\w+)|\bsmoke\s+inhalation\b",
    "wheeze": r"\bwheez\w*|\bstridor\w*|\bbronchospasm\b",
    "chest": r"\bpneumo(?!nia)\w*|\bh(?:a)?emo-?thorax\b|\btamponade\b|\bcollapsed\s+lung\b",
    "rhythm": r"\bv(?:\s|-)?(?:fib|tach)\b|\bventricular\s+(?:fibrillation|tachycardia)\b|\bvf\b|\bp?vt\b|\btorsad\w*|\basystol\w*",
    "heart": r"\bheart\s+(?:attack|failure|block)\b|\bstemi\b|\ba(?:\s|-)?(?:fib|flutter)\b|\bsvt\b|\bbradycard\w*",
    "shock": r"\b(?:in|into)\s+shock\b|\bshocky\b",
    "nerves": r"\bstrok(?:e|es|ing\s+out)\b|\bfacial\s+droop\w*|\bslurr\w+|\bparaly[sz]\w*|\bcombative\b|\bagitated\b|\bpanic\s+attack\b|\bpsychotic\b|\bsuicid\w*",
    "fits": r"\bseiz(?:ing|ures?|ed)\b|\bconvuls\w*",
    "sugar": r"\bhypoglyc\w*|\bhyperglyc\w*|\b(?:low|high)\s+(?:blood\s+)?(?:sugar|glucose)\b|\bdka\b|\bdiabetic\b",
    "potassium": r"\bhyperkal\w*",
    "poison": r"\boverdos\w*|\bod'?e?d\b|\bpoison\w*|\bwithdrawal\b|\bnerve\s+agent\b|\bcyanide\b|\borganophosph\w*|\bcarbon\s+monoxide\b",
    "cold or heat": r"\bhypotherm\w*|\bheat\s*-?(?:stroke|exhaustion|injury)\b|\bhypertherm\w*",
    "water": r"\bdrown\w*",
    "illness": r"\bfever\w*|\bfebrile\b|\bsepsis\b|\bseptic\b|\binfect(?:ed|ion)\b|\bmeningitis\b|\bmalaria\b|\bdehydrat\w*|\bdiarrh\w*",
    "stomach": r"\bvomit\w*|\bthr(?:ew|owing)\s+up\b|\bpuk(?:ed|ing)\b|\bnause\w*",
    "skin": r"\bhives\b|\brash\w*|\burticaria\b|\bitch\w*",
    "wound": r"\b(?:another|second|new|other|more)\s+(?:\w+\s+)?(?:wounds?|holes?|injury|injuries)\b",
    "allergy": r"\ballergic\b(?!\s+to\b)|\banaphyla\w*",
    "birth": r"\bin\s+lab(?:o|ou)r\b|\bcontractions\b|\b(?:pre-?)?eclampsia\b|\bmiscarr\w*|\bwater\s+broke\b|\bcrowning\b",
}
_PROBLEMS = {k: _rx(v) for k, v in _PROBLEMS.items()}
_ARRESTS = {"rhythm", "potassium", "breath", "shock"}
# Each card's own signs: said again, they are the same problem
_SAME = {"adult_cardiac_arrest": _ARRESTS, "child_cardiac_arrest": _ARRESTS, "traumatic_arrest": _ARRESTS | {"bleeding", "chest", "wound"},
         "limb_bleeding": {"bleeding"}, "junctional_hemorrhage": {"bleeding"}, "hemorrhagic_shock": {"bleeding", "shock", "wound"},
         "anaphylaxis": {"breath", "wheeze", "skin", "allergy", "stomach", "shock"}, "tension_pneumothorax": {"chest", "breath", "shock"},
         "not_breathing_with_pulse": {"breath"}, "choking": {"breath", "wheeze"}, "active_seizure": {"fits"}}
_NONE_OF_IT = _rx(r"\b(?:no|not|denies|without|isn't|wasn't|never|no\s+more|any|history\s+of|hx\s+of|h/o)\s+(?:\w+\s+){0,2}$")


def asks_next(text: str) -> bool:
    """The turn asks "what next", whatever else it says. "What next after ROSC" asks about something else."""
    return bool(_NEXT_ANY.search(" ".join((text or "").replace("\u2019", "'").split())))


def next_cut(text: str) -> str:
    """The turn without "what next"."""
    return _NEXT_ANY.sub(" , ", " ".join((text or "").replace("\u2019", "'").split()))


def new_problem(text: str, threats) -> bool:
    """The turn names a problem that is not one of the open cards' own. One it denies ("no headache") is not named."""
    same = set().union(*(_SAME.get(t, set()) for t in threats))
    return any(not _NONE_OF_IT.search(text[:m.start()]) for k, rx in _PROBLEMS.items() if k not in same for m in rx.finditer(text))


# Signed lines that still matter once the problem is over, by their first words (owner, 2026-12-25; finding 146)
STILL_MATTERS = {"limb_bleeding": ("Write down the time the tourniquet went on", "Convert a tourniquet"), "tension_pneumothorax": ("Follow with tube thoracostomy",)}

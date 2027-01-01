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

A ventilator question goes to the signed vent cards (C5, row 3b-5), after rule 0 and before
everything else: a signed card is served word for word, labelled Signed; a settings question that
names no physiology is asked which; any other ventilator question, an alarm or a device included
(those cards are not signed), gets NO_VENT_CARD and no settings. The model never states a setting.

Pure, apart from reading the card files: life_threats() and rule0() decide; ventilator() serves the
vent cards; first() serves rule 0, then the vent cards, or hands the turn on, once, to the rest of
the pipeline. pinned_pocket() is Pocket's failed-airway steps from the pinned checkout, one session.
Pinned by tests/test_v6_rule0.py and tests/test_v6_rule0_wiring.py.
"""
from __future__ import annotations

import dataclasses
import json
import pathlib
import re
from typing import Callable, Optional

import v6_ages
import v6_allergy
import v6_bleeding
import v6_pressure
import v6_choking
import v6_pulse
import v6_questions

_SERVER = pathlib.Path(__file__).resolve().parent

# The list, in its serving order: massive bleeding, airway, breathing, circulation, then the rest.
THREATS = ("limb_bleeding", "junctional_hemorrhage", "choking", "failed_airway", "tension_pneumothorax",
           "hemorrhagic_shock", "adult_cardiac_arrest", "child_cardiac_arrest", "anaphylaxis", "active_seizure",
           "traumatic_arrest",              # after any other life threat's card, bleeding first (owner, 2026-12-21 and 2026-12-25)
           "not_breathing_with_pulse")      # after any other life threat; the router names it, never the words alone

CARDS = {
    "choking": "v6_cards/choking.json",                                 # owner, 2026-12-24
    "limb_bleeding": "v6_cards/limb_bleeding.json",
    "junctional_hemorrhage": "junctional_card.json",
    "tension_pneumothorax": "needle_decompression_card.json",
    "hemorrhagic_shock": "v6_cards/hemorrhagic_shock.json",
    "anaphylaxis": "v6_cards/anaphylaxis.json",
    "active_seizure": "v6_cards/active_seizure.json",
    "adult_cardiac_arrest": "v6_cards/adult_cardiac_arrest.json",
    "child_cardiac_arrest": "v6_cards/child_cardiac_arrest.json",       # under 12; a newborn gets its own line (2026-12-23)
    "traumatic_arrest": "v6_cards/traumatic_arrest.json",               # adults and children (owner, 2026-12-25)
    "not_breathing_with_pulse": "v6_cards/not_breathing_with_pulse.json",
}
POCKET_STEPS = {"failed_airway": "failed airway"}      # what rule 0 says to Pocket

# A child stated in the turn is said to Pocket as one, in the words Pocket takes ("failed airway
# child 6 years"), so its child steps apply: the under-12 line for a child under 12 or of unknown
# age. An age of 18 or more is an adult. Read from this turn only, like the rest of rule 0.
_AGE = re.compile(r"\b(\d{1,2})\s*(?:-|\s)?(?:yo|y/o|y\.o\.|yrs?|years?)(?:[- ]?old)?\b", re.I)      # to cut an age out; v6_ages.read reads it

_ORDER = (*THREATS[:2], "head_bleeding", "eye_bleeding", *THREATS[2:])
HEAD_T = "head_bleeding"                      # no card: the signed line on the question list (owner, 2026-12-26)
EYE_T = "eye_bleeding"                        # no card: its own signed line (owner, 2026-12-27)
NAMES = {"head_bleeding": "Head or face bleeding", "eye_bleeding": "Eye bleeding", "choking": "Choking", "limb_bleeding": "Limb bleeding", "junctional_hemorrhage": "Junctional bleeding",
         "failed_airway": "Failed airway", "tension_pneumothorax": "Tension pneumothorax",
         "hemorrhagic_shock": "Hemorrhagic shock", "anaphylaxis": "Anaphylaxis",
         "active_seizure": "Active seizure", "adult_cardiac_arrest": "Adult cardiac arrest",
         "child_cardiac_arrest": "Child cardiac arrest",
         "traumatic_arrest": "Traumatic arrest", "not_breathing_with_pulse": "Not breathing, with a pulse"}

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

# Over, now or past (owner, 2026-12-22; finding 93). What is said last of the seizure stands: "stopped, now seizing
# again" is now. A seizure word with nothing said of its time is now, as before, so the card is never lost to a doubt.
_FIT = r"(?:seiz|siez|convuls)\w*|fitting"
_FITTING = r"(?:seizing|siezing|convulsing|fitting)"
# After "stopped" or "over", only these: not "stopped breathing", "over 5 minutes", "all over his body"
_THEN = (r"(?=\s*(?:$|[,.;:!?)-]|(?:and|but|now|then|so|with|after|before|on|by|about|around|at|just|a|an|\d+|what|how|when|he|she|"
         r"they|for|already|completely|again|spontaneously|prior|en|in|since|while|thanks|per)\b))")
_OVER_THEN = r"(?=\s*(?:$|[,.;:!?)-]|(?:now|then|so|but|what|how|he|she|they|with|after|and(?!\s+over))\b))"
_HELPS = r"(?:(?:has|have|had|is|was|are|were|'s|just|now|finally|already|all|both|since|then|and|it|that|he|she|they|which|but|also|then)\s+)*"
_STOPPED = r"(?:stopped|ended|resolved|ceased|subsided|terminated|finished|quit|broke)"
_NOT_IT = (r"(?:(?!\b(?:bleed\w*|breath\w*|cpr|pulse|compressions?|truck|car|vehicle|infusion|drip|iv|not|never|hasn't|haven't|didn't|"
           r"isn't|won't|can't|get|need|until|unless|if|once|before)\b)[^,.;!?])")
_SEIZURE_OVER = _rx(
    rf"\b(?:{_FIT})\b{_NOT_IT}{{0,45}}?\b{_STOPPED}\b{_THEN}"
    rf"|\b(?:{_FIT})(?:'s|\s+(?:is|was|are|were|has\s+been|now|finally|appears|seems))+\s+(?:all\s+)?over\b{_OVER_THEN}"
    rf"|\b(?:sei|sie)zures?\s+over\b{_OVER_THEN}|\bconvulsions?\s+over\b{_OVER_THEN}"
    rf"|(?:^|[,.;!?]\s*|\b(?:and|but|then)\s+){_HELPS}(?:it|that|he|she|they|pt|patient)?(?:'s|\s)*{_HELPS}{_STOPPED}{_THEN}"
    rf"|\b(?:it|that|they)(?:'s|'re|\s+(?:is|was|are|were|has\s+been))\s+(?:(?:now|all|finally|already)\s+)*over\b{_OVER_THEN}"
    rf"|\b(?:stopped|quit|done|finished|ceased)\s+(?:{_FITTING}|having\s+(?:a\s+|any\s+)?(?:{_FIT}))\b"
    rf"|\b(?:stopped|ended|broke|terminated|aborted)\s+(?:the|his|her|their|that|this)\s+(?:{_FIT})\b"
    rf"|\b(?:no\s+longer|not|isn't|ain't|aren't|wasn't)\s+(?:actively\s+|currently\s+|still\s+)?(?:{_FITTING}|having\s+(?:a\s+|any\s+)?(?:{_FIT}))\b"
    r"|(?<!was )(?<!were )\bpost-?\s?ictal\b(?!\s+between)")
_SEIZURE_NOW = _rx(
    rf"\b(?:won't|will\s+not|can't|cannot|not|never|hasn't|haven't|didn't|did\s+not|doesn't|isn't|has\s+not|wouldn't)\s+(?:yet\s+|been\s+|be\s+)?"
    rf"(?:stop\w*|end\w*|over|resolv\w*|break\w*|quit\w*)\b(?:\s+(?:{_FITTING}))?"
    rf"|\bstatus\s+(?:epilepticus|{_FIT})|\bin\s+status\b"
    rf"|\b(?:still|active|having|has|with)\s+(?:(?:a|an|another|active|having)\s+)*(?:{_FIT})\b"
    r"|\b(?:seized|siezed|convulsed)\s+again\b|\bstill\s+(?:going|happening|jerking|shaking|twitching)\b"
    r"|\b(?:jerking|shaking|twitching)\s+again\b"
    r"|(?<!not )(?<!n't )\bhaving\s+(?:another(?:\s+one)?(?=\s*(?:$|[,.;:!?]|(?:now|right|and|but)\b))|one\s+(?:right\s+)?now\b)|\banother(?:\s+one)?\s+(?:(?:just|has|is|now)\s+)*(?:started|starting|began|beginning|now)\b"   # owner, 2026-12-22
    rf"|\b(?:another|second|new)\s+(?:{_FIT})\b|\b(?:{_FITTING})\b"
    r"|\b(?:start\w*|began|begin\w*|happening|going|doing\s+it|at\s+it)\s+(?:back\s+)?(?:up\s+)?again\b|\b(?:recurred|restarted|came\s+back|has\s+returned)\b")
_AGO = r"(?:\bago\b|\bearlier\b|\byesterday\b|\blast\s+(?:night|week|month)\b|\bthis\s+(?:morning|afternoon)\b|\bpreviously\b)"
_SEIZURE_PAST = _rx(
    rf"\b(?:had|'d)\s+(?:(?:a|an|another|one|two|three|\d+|some|several|multiple|his|her|their|first|second|brief|short|small|big|"
    rf"witnessed|active|febrile|epileptic|eclamptic|withdrawal|partial|full|generalized|grand|mal|tonic|clonic|focal|possible|single)[\s-]+)*(?:{_FIT})\b"
    rf"|\b(?:seized|siezed|convulsed)\b"
    rf"|\b(?:was|were|had\s+been)\s+(?:still\s+|actively\s+|just\s+)?(?:{_FITTING}|having\s+(?:a|an|another)?\s*(?:\w+\s+)?(?:{_FIT}))\b"
    rf"|\b(?:after|from|following|post|s/p)[\s-]+(?:(?:a|an|the|his|her|their|this|that)\s+)?(?:{_FIT})\b"
    rf"|\b(?:{_FIT})\s+lasted\b|\bwas\s+post-?\s?ictal\b"
    rf"|\b(?:{_FIT})\b(?:(?!\b(?:start\w*|began|begun|onset|since|still|now|ongoing|continu\w*)\b)[^,.;!?]){{0,30}}?{_AGO}")
# "What if he seizes again", "prevent another seizure", "the first one stopped", "is it over?": not said of him now
_SEIZURE_ASIDE = _rx(
    rf"\b(?:if|in\s+case|should\s+(?:he|she|they))\b[^,.;!?]*?(?:{_FIT}|(?:start|happen|come|occur)\w*\s+(?:back|again))(?:\s+again)?"
    rf"|\b(?:prevent\w*|avoid\w*|stop|risk\s+of|worried\s+about|watch\s+for|expect)\s+(?:(?:a|an|another|any|more|the|further|new|second|next)\s+)*(?:{_FIT})\b"
    r"|\b(?:first|earlier|previous|prior|last|other)\s+(?:one|seizure)\s+(?:has\s+|had\s+)?(?:stopped|ended|is\s+over|was\s+over)\b"
    r"|\b(?:if|in\s+case|worried|risk|prevent\w*|avoid\w*|keep\w*|chance)\b[^,.;!?]*?\bhaving\s+(?:another|one)\b"
    rf"|(?:^|[,.;!?]\s*)(?:is|has|did|was)\s+(?:it|he|she|the|his|her)\b[^?.;!]*\?"
    rf"|\b(?:history\s+of|hx\s+of|h/o|known)\s+(?:a\s+|an\s+)?(?:\w+\s+)?(?:{_FIT})")
_WANTED = _rx(r"\b(?:get|getting|need|want|until|unless|once|before|if|make|making)\b[^,.;!?]*$")
_BEGAN = _rx(r"\b(?:start\w*|began|begun|been|still|keeps?|is|are)\s+(?:to\s+)?$|'s\s+$")
# Said of no seizure at all (owner, 2026-12-22; finding 96): taken out of the turn before it is read, so "denies seizures,
# seizing now" is now. "Never had a seizure before" is a first one as often as none: it is still asked about.
_NO_SEIZURE = _rx(
    r"\b(?:seizure|convulsion)s?[\s-]+free\b|\banti[\s-]*(?:seizure|convuls)\w*"
    rf"|\bden(?:y|ies|ied|ying)\s+(?:(?:any|having|had|a|ever|recent|prior|previous|history|of)\s+)*(?:{_FIT})\b"
    r"|\bden(?:y|ies|ied|ying)\s+(?:\w+\s+){1,3}or\s+(?:any\s+)?(?:seizure|convulsion)s?\b"
    r"|\b(?:(?:did|has|have|had|does|do)(?:\s+not|n't)|never|not)\s+(?:(?:ever|actually|really)\s+)?"
    rf"(?:seize|convulse|(?:have|had|having)\s+(?:(?:a|an|any|another|more|actual)\s+)*(?:{_FIT}))\b(?!\s+(?:before|until|till|prior))")
# "On seizure meds" (owner, 2026-12-22; finding 103); "what seizure meds do I give" is not this
_SEIZURE_MEDS = _rx(r"\b(?:on|takes?|taking|took|off|missed|misses|missing|skipped|forgot|prescribed|out\s+of)\s+(?:(?:a|any|his|her|their|the|my|daily|some|all|home)\s+)*"
                    r"(?:seizure|convulsion)s?\s+(?:meds?|medications?|medicines?|drugs?|pills?|tablets?)\b")
_SHAKING = _rx(r"\b(?:shaking|jerking|twitching)\b")
SEIZURE_ASK = "Is the patient seizing now? Say yes or no."


def seizure_state(text: str, open_seizure: bool = False) -> Optional[str]:
    """"now", "over", "past" (said as past, and not said to be over) or None (no seizure in the turn). `open_seizure`:
    the seizure card was served in this conversation, so "it stopped" is about the seizure."""
    t = " ".join((text or "").replace("\u2019", "'").split())
    t = " ".join(_NO_SEIZURE.sub(" ", t).split())
    on_meds = bool(_SEIZURE_MEDS.search(t))
    t = " ".join(_SEIZURE_MEDS.sub(" ", t).split())
    named = bool(_SEIZURE.search(t))
    if on_meds and not named and not open_seizure:      # "on seizure meds, still shaking", "... and is having one now"
        return "now" if _SHAKING.search(t) or seizure_state(t, open_seizure=True) == "now" else None
    if not named and not open_seizure and not re.search(r"\bpost-?\s?ictal\b", t, re.I) \
            and not re.search(r"^\W*(?:it\s+)?stopped\b.*\bagain\b", t, re.I):
        return None
    asides = [m.span() for m in _SEIZURE_ASIDE.finditer(t)]
    said = []
    for rank, (state, rx) in enumerate((("now", _SEIZURE_NOW), ("past", _SEIZURE_PAST), ("over", _SEIZURE_OVER))):
        said += [(m.start(), m.end(), state, rank) for m in rx.finditer(t)
                 if not any(a <= m.start() and m.end() <= b or a < m.end() and m.start() < b and state != "past" for a, b in asides)]
    # "How do I get this seizure stopped" asks for it; "started seizing 10 minutes ago" is not past
    said = [x for x in said if not (x[2] == "over" and _WANTED.search(t[:x[0]]) or x[2] == "past" and re.match(_FIT, t[x[0]:], re.I)
                                 and _BEGAN.search(t[:x[0]]))]
    # "was seizing" and "stopped seizing" hold "seizing": the wider reading stands. "Stopped 5 minutes ago" is over
    said = [x for x in said if not any(y is not x and y[0] <= x[0] and x[1] <= y[1] and (y[1] - y[0]) > (x[1] - x[0])
                                       and (y[2], x[2]) != ("past", "over") for y in said)]
    timed = [x for x in said if x[2] != "past"]
    if timed:
        return max(timed, key=lambda x: (x[1], x[3]))[2]
    if not named:
        return None
    if _SEIZURE_NOT.search(t):
        return None
    return "past" if said else "now"


def without_seizure(text: str) -> str:
    """The turn without its clauses about a seizure: "midazolam stopped the seizure" is no dose request."""
    return ", ".join(c.strip() for c in re.split(r"[,;.!?\n]+|\bbut\b", text or "")
                     if c.strip() and seizure_state(c, open_seizure=True) is None)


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
# "Bleeding out", in any spelling, is bleeding now, whatever else the turn says (owner, 2026-12-14).
_BLEEDING_OUT = _rx(r"\bble+?d(?:ing|in|n|en)?\s*(?:o\s*u\s*t|otu|uot|ot|oot|outt)\b")
_NOT_TRAUMA_BLEED = _rx(r"intracranial|subarachnoid|subdural|epidural|intraventricular|\bich\b|\bsah\b|stroke"
                        r"|\bgi\b|gastrointestinal|hematemesis|melena|rectal|vaginal|postpartum|\bpph\b"
                        r"|obstetric|placent\w*|miscarr\w*|pregnan\w*|prego|epistaxis|nose ?bleed|\bgums?\b|retinal"
                        r"|h(?:a)?emorrhoid|subconjunctival|h(?:a)?emorrhagic fever|dengue")
_SHOCK_SIGN = _rx(r"\bshock\w*|\bhypotensi\w*|\bbp\s+(?:is\s+)?(?:dropping|falling|low)\b")
_SBP = re.compile(r"\b(?:bp|blood pressure)\b\D{0,12}(\d{2,3})\s*/\s*\d{2,3}", re.I)
_SHOCK_NAMED = _rx(r"\bh(?:a)?emorrhagic shock\b|\bdamage control resuscitation\b|\bdcr\b")


# "No pulse ox" is not "no pulse" (owner, 2026-12-22; finding 101)
_NOT_OX = r"(?![\s-]*ox)"
# Cardiopulmonary arrest is a cardiac arrest, and is read as those words (owner, 2026-12-22; finding 102)
_CARDIOPULMONARY = _rx(r"\bcardio[\s-]*(?:pulmonary|respiratory)\s+arrest\b")


# Cardiac arrest now (owner, 2026-12-21; PR #378's proposal with the owner's changes).
_ARREST = _rx(r"\bcardiac\s+arrest\b|\bin\s+arrest\b|\barrested\b|\bcoding\b|\bcode\s+blue\b"
              r"|\b(?:doing|started|starting|performing|giving)\s+cpr\b|\bcpr\s+(?:in\s+progress|started|ongoing)\b"
              r"|\bpvt\b|\basystol\w*|\bflat\s?-?lin\w*"
              r"|\bpea\b(?![- ]?siz)|pulseless\s+electrical\s+activity")
# "Coded" and "traumatic arrest" (owner, 2026-12-22; finding 94); each mention is read with the words right before it
_NONTRAUMA_ARREST = r"|\b(?:a-?|non-?\s?)trauma(?:tic)?\s+arrest\b|\bmedical\s+arrest\b"      # named with no other arrest word (owner, 2026-12-25)
_CODED = _rx(r"(?<!color[ -])(?<!colour[ -])\b(?:coded|coding)\b(?!\s+(?:tape|tag|label|message|radio|traffic|signal|system))"
             r"|\btrauma(?:tic)?\s+arrest\b" + _NONTRAUMA_ARREST)
_NOT_CODED = _rx(r"(?:\b(?:not|never|no|without|denies|history\s+of|hx\s+of|h/o|prior|previous|past)|n't)\s+"
                 r"(?:(?:in|a|an|any|actually|been|yet)\s+)*$|\b(?:message|traffic|tape|tag|map|text|signal)\s+(?:is|was|are)\s+$")
# An arrest in a crew's words (owner, 2026-12-26; finding 154): "we have an arrest", "working a code", "starting compressions", "no signs of life"
_WHOSE = r"(?:(?:cardiac|medical|full|witnessed|unwitnessed|trauma(?:tic)?|pa?ediatric|peds?|child|infant|newborn|neonatal|adult)\s+)"
_CREW = _rx(rf"\b(?:have|got|has|having|working|running|witnessed|with|in|is|'s)\s+(?:an?|another|the|this)\s+{_WHOSE}*arrest\b(?!\s+(?:warrant|record))"
            r"|\b(?:witnessed|unwitnessed|pa?ediatric|peds?|child|infant|newborn|neonatal|adult|full)\s+arrest\b"
            rf"|\b(?:(?:working|running|work|run)\s+(?:an?|another|the|this)\s+(?:full\s+)?|(?:have|got|in|of)\s+(?:an?|another)\s+)(?:(?!full){_WHOSE})*code\b(?!\s+(?:stroke|stemi|sepsis|status|word|number|for|to|sheet|cart|team|bag"
            r"|book|red|yellow|green|black|gr[ae]y|white|pink|orange|brown|silver|purple|one|two|three|\d))"
            r"|\b(?:pa?ediatric|peds?|child|infant|trauma(?:tic)?|cardiac)\s+code\b(?!\s+(?:status|sheet|cart|team|bag|book|word|number|activation|alert|level|page|pager|room|bay))"
            r"|\b(?:doing|started|starting|performing|giving|began|beginning|continuing|resum(?:ed|ing))\s+(?:chest\s+)?compressions\b|\b(?:compressions|(?<!no )(?:arrest|code))\s+(?:(?:are|is)\s+)?in\s+progress\b|\bcompressions\s+(?:(?:are|is)\s+)?(?:being\s+done|started|ongoing|going|under\s?way)\b"
            r"|\b(?:no|without|zero|(?:not|\w+n't|cannot|can't)\s+(?:show\w*|have|see\w*|find\w*))\s+(?:(?:any|obvious|apparent|other|visible)\s+)*(?:signs?|evidence)\s+of\s+life\b")
# "No vitals", "no circulation" (owner, 2026-12-26; finding 161): not when they were not taken, he is awake or has a pulse, or a limb is named with it
_VITALS = r"(?:vitals|vital\s+signs)"
_NOT_TAKEN = (r"(?!\s*\?|(?:\s+(?!(?:and|but)\b)[\w']+){0,3}?\s+(?:yet|taken|taking|recorded|obtained|available|documented|charted|chart|given|reported|done|checked|needed|to\s+(?:give|report|send)|for\s+(?:you|him|her|them|this|that|the\s+(?:patient|pt|guy|chart|report))|change\w*|monitor|on\s+file)\b)")
_NO_VITALS = _rx(rf"\b(?:no|zero|absent)\s+{_VITALS}\b{_NOT_TAKEN}|\b{_VITALS}\s+(?:(?:are|is|were|all|now)\s+)*(?:absent|gone)\b|\blost\s+(?:his\s+|her\s+|their\s+|the\s+|all\s+)?{_VITALS}\b")
_NO_CIRCULATION = _rx(r"\b(?:no|zero|absent)\s+(?:(?:signs?|evidence)\s+of\s+)?circulation\b")
_A_LIMB = _rx(rf"\b{v6_pulse._LIMB}\b|\b(?:tourniquet|tq|splint|cast)\b")
# The police, not the heart: "police arrested him", "arrested by the MPs"
_BY_POLICE = _rx(r"\barrested\s+(?:(?:him|her|them|someone)\b|(?:the|a|this|that)\s+(?:guy|man|woman|driver|suspect|shooter|patient|kid|person|gunman|attacker)\b"
                 r"|by\s+(?:the\s+)?(?:\w+\s+)?(?:police|cops?|mps?|officers?|sheriff\w*|deput\w+|troopers?|security|feds|authorities)\b)")
_NOT_CREW = _rx(r"\b(?:stopped|quit|held|holding|paus\w+|done|after|before)\s+$")
_ARREST_SLIP = _rx(r"\b[bv][\s-]fib\b")       # speech-to-text: only with an arrest word in the turn
# "V fib", with a space, as speech writes it (owner, 2026-12-25; finding 150), and "v-fib", "VF" and the full words (2026-12-26; finding 155):
# an arrest, but not when it is denied or past
_V_FIB = _rx(r"(?:\bv(?:\s|-|\.\s?)?fib\b|\bvf\b|\bventricular\s+fibrillation\b)(?!\s+(?:(?:has|is|was)\s+)?(?:resolved|converted|stopped|broke|gone|over|earlier|before|yesterday)\b)")
_NOT_V_FIB = _rx(r"(?:\b(?:no|not|never|without|denies|history\s+of|hx\s+of|h/o|prior|previous|past|out\s+of|no\s+longer)|n't)\s+(?:(?:in|a|an|any)\s+)*$")
_V_TACH = _rx(r"\bv(?:\s|-|\.\s?)?tach\w*|\bventricular\s+tachy\w*|\bvt\b")       # an arrest only with no pulse
_PULSE_LESS = _rx(r"\bpulse\s+less\b")
_SLIP_CONTEXT = _rx(r"arrest|\bcpr\b|pulseless|\bshock\w*|defib\w*")
_ARRESTED_BLEEDING = _rx(r"(?:bleed\w*|h(?:a)?emorrh\w*)\s+(?:\w+\s+){0,2}?arrested|arrested\s+(?:\w+\s+){0,2}?(?:bleed\w*|h(?:a)?emorrh\w*)")
_ARREST_NOT = _rx(rf"{_NOT_NOW}\s+(?:\w+\s+)?(?:cardiac\s+)?arrest"
                  r"|post[- ]?(?:cardiac[- ])?arrest|\brosc\b|return\s+of\s+(?:spontaneous\s+)?circulation")
# Trauma named in this turn: the trauma path, not this card
_TRAUMA_NOW = _rx(r"\btrauma(?:tic)?\s+arrest\b|\btrauma(?:tic)?\b|\btcca\b|\bblast\w*|\bied\b|\bgsw\b|\bgunshot\b"
                  r"|\b(?:was|got|been|gets|is)\s+shot\b|\bshot\s+(?:in|to|through)\b|\bstab(?:bed|bing)?\b|\bstab\s+wounds?\b"
                  r"|\bmvc\b|\bmva\b|\brollover\b|\b(?:car|vehicle|motorcycle|helicopter|aircraft|plane)\s+crash\w*"
                  r"|\bfell\b|\bfall\b|\bfalls\b|\bamputat\w*|\bexplosi\w*|\bshrapnel\b|\bfragment\w*"
                  r"|\bpenetrating\b|\bblunt\b"
                  r"|\b(?:hit|struck|run over|ran over|knocked down)\s+by\s+(?:an?\s+|the\s+)?(?:car|truck|vehicle|motorcycle|motorbike|bus|suv|van|tank|humvee|mrap|train|lorry)s?\b|\bpedestrian\s+(?:struck|hit|vs\.?|versus)\b|\bejected\b")    # a struck pedestrian, an ejection (finding 86)


# "No trauma" is not trauma (owner, 2026-12-25; finding 143): taken out of the turn before it is read for trauma
_NO_TRAUMA = (r"\b(?:no|not|without|denies|zero|isn't|isnt|wasn't|never)\s+(?:(?:a|an|any|obvious|apparent|visible|external|known|clear|real|signs?|evidence|history|indication|of|or|and|major|acute|recent"
              r"|significant|physical|blunt|penetrating|injur(?:y|ies)|wounds?|from|due|to|caused|by|related{0})\s+)*trauma(?:tic)?\b(?!\s+(?:team|cent(?:er|re)|bay|surgeon|kit|bag|shears|pads?|dressings?|hospital|doc)\b)"
              r"(?:\s+(?:injur\w+|mechanism|arrest))?|\b(?:a-?|non-?\s?)trauma(?:tic)?\b")
_DENIES_TRAUMA = _rx(_NO_TRAUMA.replace("{0}", ""))
_NO_SUCH_TRAUMA = _rx(_NO_TRAUMA.replace("{0}", r"|other|more|further|head|neck|chest|abdominal|facial|spinal"))      # "no head trauma" denies that one only
_FALLS = _rx(r"\b(?:fell|fall|falls)\b")


def trauma_denied(text: str) -> bool:
    return bool(_DENIES_TRAUMA.search(" ".join((text or "").replace("\u2019", "'").split())))


def _for_trauma(text: str) -> str:
    """The turn as it is read for trauma: without the trauma it denies, and then without a fall alone ("fell down, no trauma")."""
    t = " ".join((text or "").replace("\u2019", "'").split())
    return _NO_SUCH_TRAUMA.sub(" ", _FALLS.sub(" ", t) if trauma_denied(t) else t)


def rhythm_denied(before: str) -> bool:
    """The words right before a rhythm deny it, or put it in the past: "no v-fib", "history of v-fib"."""
    return bool(_NOT_V_FIB.search(before))


def _no_vitals(t: str) -> list:
    """Where the turn says he has no vital signs or no circulation, in any part of it that is not about a limb."""
    if pulse_said(t) == "yes" or unresponsive(t) is False:
        return []
    return [m.start() for m in _NO_VITALS.finditer(t)] + ([] if _A_LIMB.search(t) else [m.start() for m in _NO_CIRCULATION.finditer(t)])


def arrest_now(text: str) -> bool:
    """The turn names a cardiac arrest happening now."""
    t = " ".join((text or "").split())
    t = _CARDIOPULMONARY.sub("cardiac arrest", t.replace("\u2019", "'"))
    if _ARREST_NOT.search(t):
        return False
    hits = [m for m in _ARREST.finditer(t)]
    named = False
    for m in hits:
        w = m.group(0).lower()
        if w == "coding" or (w == "in arrest" and re.search(r"n't\s+$", t[:m.start()])):
            continue                        # "coding" is read below; "isn't in arrest"
        if w == "arrested" and (_ARRESTED_BLEEDING.search(t) or _BY_POLICE.match(t, m.start())):
            continue
        named = True
    named = named or bool(v6_pulse.gone(t))         # any words for no pulse (owner, 2026-12-26; finding 154)
    named = named or bool(_no_vitals(t))            # owner, 2026-12-26; finding 161
    named = named or any(not _NOT_CODED.search(t[:m.start()]) for m in _CODED.finditer(t))
    named = named or any(not _NOT_CODED.search(t[:m.start()]) and not _NOT_CREW.search(t[:m.start()]) for m in _CREW.finditer(t))
    named = named or any(not _NOT_V_FIB.search(t[:m.start()]) for m in _V_FIB.finditer(t))
    named = named or bool(_V_TACH.search(t) and (pulse_said(t) == "no" or _PULSE_LESS.search(t)))
    if not named and _SLIP_CONTEXT.search(t):
        named = any(not _NOT_V_FIB.search(t[:m.start()]) for m in _ARREST_SLIP.finditer(t))
    return named


def trauma_only(text: str) -> bool:
    """A trauma mechanism named in the turn, without bleeding: a neck wound's choking is not a foreign body's."""
    return bool(_TRAUMA_NOW.search(_for_trauma(text)))


def trauma_now(text: str) -> bool:
    t = " ".join((text or "").split())
    return bool(_TRAUMA_NOW.search(_for_trauma(t)) or (_bleeding(t) and not trauma_denied(t)))


def arrest_age(text: str):
    """"child" (under 12, owner 2026-12-21, as for a failed airway), "adult" (12 or over, or said), or None."""
    return v6_ages.read(text).kind


# ── not breathing (owner, 2026-12-22; finding 97) ──
PULSE_ASK = "Does the patient have a pulse? Say yes or no."
_FOR_AIR = r"\s+for\s+(?:(?:his|her|their|some|a)\s+)?(?:air|breath)\b"
_NO_BREATH = _rx(
    r"(?:\b(?:not|no\s+longer|isn't|isnt|ain't|aint|wasn't)\s+(?:(?:even|actually|really)\s+)?|\b(?:stopped|quit|ceased)\s+)breath(?:ing|in)\b"
    r"(?!\s+(?:well|normal\w*|good|great|fine|ok(?:ay)?|fast|hard|easy|easily|enough|adequate\w*|much|deep\w*|heav\w*|proper\w*"
    r"|effective\w*|comfortabl\w*|correct\w*|efficient\w*|very|too|so|as|like|over|above|against|through|for"
    r"|right(?!\s+(?:now|after|when|before|here))))"
    # "his breathing stopped", "breathing has stopped" (owner, 2026-12-28); not "trouble breathing stopped", "he's breathing stopped the bleeding"
    r"|(?<!trouble )(?<!difficulty )(?<!problems )(?<!problem )(?<!pain )(?<!rescue )(?<!mouth )(?<!he's )(?<!she's )(?<!\bis )\b(?:breathing|respirations?|resps)(?:'s)?\s+"
    r"(?:(?:has|have|had|is|are|just|now|suddenly|completely|totally|all|then)\s+)*(?:stopped|quit|ceased)\b(?!\s+(?:(?!during\b)\w+ing|the(?!\s+(?:minute|moment|second|last|other))|his|her|it|him)\b)"
    r"|\bapn(?:o?e|i)ic\b(?!\s+(?:oxygenat\w*|period|time|threshold))|\bresp(?:iratory|\.)?\s+arrest\b"
    # owner, 2026-12-22: these too
    r"|(?<!sleep )(?<!sleep-)(?<!alarm )\bapno?ea\b(?!\s*(?:monitor|test|machine|threshold|alarm|hypopnea|of\s+prematurity))"
    r"|\b(?:no|zero)\s+(?:spontaneous\s+)?(?:respirations?|resps?)\b(?!\s+(?:distress|rate|symptom\w*|issue\w*|problem\w*|complaint\w*|effort|depression))"
    r"|\b(?:resp(?:iratory|iration|\.)?\s+rate|rr|respirations?|resps?)\s*(?:(?:is|are|was|now|at|of|[:=])\s*)*(?:0(?![\d.]*\d|\s*(?:-|/|to\b|of\b)\s*\d)|zero\b)"
    r"|\b(?:won'?t|will\s+not)\s+breathe\b(?!\s+(?:well|deep\w*|normal\w*|properly|enough|right|through|in\b|easy|easily|fast\w*|slow\w*|over|with))"
    r"|\bagonal\s+(?:breath\w*|resp\w*|gasp\w*)|\bbreath\w*\s+(?:is\s+|are\s+)?agonal\w*|\bagonal(?=\s*,)"
    rf"|\bgasping\b(?!{_FOR_AIR})"            # owner, 2026-12-23: "gasping for air" is gasping_for_air()
    r"|\b(?:barely|hardly)\s+breath(?:ing|in|es)\b(?!\s+(?:through|hard|fast))")       # findings 111 and 117
# Right before it: not said of him now
_NO_BREATH_NOT = _rx(
    r"(?:\b(?:not|never|no|no\s+longer|without|denies|history\s+of|hx\s+of|h/o|prior|previous|past|risk\s+of|prevent\w*|avoid\w*|caus\w+"
    r"|becom\w+|mak(?:e|es|ing)|watch\w*\s+for|monitor\w*\s+for|(?:c|bi)pap\s+for|if\s+(?:he|she|they|it)\s+(?:goes|go|went|gets|has|had))|n't)\s+"
    r"(?:(?:in|into|a|an|any|actually|been|yet|him|her|them|the\s+patient|ever|had)\s+)*$")
_BREATHES_AGAIN = _rx(
    r"\b(?:started|began|resumed)\s+(?:to\s+breathe\b|breathing\b|(?:back\s+)?(?:up\s+)?again\b)|\b(?:is|he's|she's|now|back\s+to)\s+breathing\b(?!\s+for)"
    r"|\bbreathing\s+(?:again|now|fine|on\s+(?:his|her|their)\s+own|has\s+(?:returned|resumed)|(?:is|came)\s+back)\b")
_SITE = r"(?:carotid|femoral|central|palpable|detectable)"
_ALONE = rf"(?:(?:only|just)\s+(?:(?:a|an|the)\s+)?(?:(?:good|strong|weak|faint|thready)\s+)?(?:{_SITE}|radial)(?:\s+(?:one|pulses?))?|(?:{_SITE}|radial)\s+only)"   # "carotid only"
_STRENGTH = r"(?:good|strong|weak|faint|thready|bounding|palpable|slow|fast|rapid|regular|irregular|steady)"
_PULSE_YES = _rx(
    rf"\b(?:has|have|having|got|with|there's|there\s+is|feel|found|still)\s+(?:(?:a|an|still|very|{_STRENGTH}|{_SITE}|radial)\s+)*pulses?\b{_NOT_OX}"
    rf"|\b{_STRENGTH}\s+(?:(?:{_SITE}|radial)\s+)?pulses?\b{_NOT_OX}"
    rf"|\bpulses?\s+(?:(?:is|are|of|at|rate)\s+)*(?:[1-9]\d{{1,2}}\b|present\b|intact\b|there\b|back\b|{_STRENGTH}\b)")
# In the same clause, before it: asked about, unsure, or before now
_PULSE_UNSURE = _rx(r"\b(?:if|whether|sure|unsure|does|do|did|check\w*|look\w*|think|maybe|might|may|had|not|no|never|without|is\s+there|\w+n't|can'?t|cannot)\b(?:(?!\bbut\b)[^,.;!?])*$")


WITH_CPR = _rx(r"\s*(?:with|during|on|from)\s+(?:\w+\s+)?(?:compressions?|cpr|monitor|ekg|ecg)\b")       # not a pulse of his own (2026-12-25)


def _plain_words(text: str) -> str:
    return _CARDIOPULMONARY.sub("cardiac arrest", " ".join((text or "").replace("\u2019", "'").split()))


def not_breathing(text: str) -> bool:
    """The turn says the patient is not breathing now, and not that he breathes again after it."""
    t = _plain_words(text)
    said = [m for m in _NO_BREATH.finditer(t) if not _NO_BREATH_NOT.search(t[:m.start()])]
    return bool(said) and not any(m.start() >= said[-1].end() for m in _BREATHES_AGAIN.finditer(t))


# "Gasping for air" asks about a pulse only when he is also said to be unresponsive or unconscious (owner, 2026-12-23)
_GASPING_FOR_AIR = _rx(rf"\bgasping{_FOR_AIR}")
_UNRESPONSIVE = _rx(r"\b(?:(?<!almost )(?<!nearly )passed\s+out|(?<!arm )(?<!leg )(?<!hand )(?<!foot )(?<!side )went\s+limp|lost\s+consciousness|(?<!almost )(?<!nearly )fainted|blacked\s+out|knocked\s+out|out\s+cold"
                    r"|(?:won'?t|will\s+not|not|can'?t\s+get\s+(?:him|her|them)\s+to)\s+wak(?:e|ing)(?:\s+(?:him|her|them))?(?:\s+up)?"
                    r"|(?<!lung )(?<!lungs )(?<!has )(?<!veins )collapsed(?!\s+(?:lung|vein|trachea|airway|building|structure|tent|roof|wall))"
                    r"|unresponsive|unconscious|non-?\s?responsive|not\s+(?:responsive|conscious)|not\s+responding(?!\s+to\s+(?!(?:voice|pain|us|me|commands?)\b)))\b")
_UNRESPONSIVE_NOT = _rx(r"\b(?:not|never|no\s+longer|if|\w+n't)\s+(?:\w+\s+)?$")
_RESPONSIVE = _rx(r"(?<!not )(?<!non )(?<!non-)\b(?:conscious|responsive|awake|alert|talking)\b")


def years_said(text: str) -> Optional[float]:
    """The age the turn's own words state, in years, or None."""
    return v6_ages.read(text).years


def gasping_for_air(text: str) -> bool:
    t = _plain_words(text)
    return any(not _NO_BREATH_NOT.search(t[:m.start()]) for m in _GASPING_FOR_AIR.finditer(t))


def unresponsive(text: str) -> Optional[bool]:
    """Said to be unresponsive or unconscious: True; said to be awake: False; the last one said; None when it says neither."""
    t = _plain_words(text)
    found = [(m.start(), not _UNRESPONSIVE_NOT.search(t[:m.start()])) for m in _UNRESPONSIVE.finditer(t)]
    found += [(m.start(), bool(_UNRESPONSIVE_NOT.search(t[:m.start()]))) for m in _RESPONSIVE.finditer(t)]
    return max(found)[1] if found else None


def breathing_again(text: str) -> bool:
    return bool(_BREATHES_AGAIN.search(_NO_BREATH.sub(",", _plain_words(text))))


def pulse_said(text: str) -> Optional[str]:
    """"yes", "no", or None when the turn does not state it; the last one stated stands. A pulse missing at a limb is not
    "no", a heart rate or a pressure is not a pulse felt, and a doubt ("not sure he has a pulse") is not stated."""
    t = _plain_words(text)
    no = v6_pulse.absent(t)                 # read whole: "no respirations or pulse"
    t = _NO_BREATH.sub(lambda m: ",".ljust(len(m.group(0))), t)
    found = [(b, "no") for a, b, kind in no if kind == "no"]
    for m in _PULSE_YES.finditer(t):
        asked = re.match(r"[^,.;!]*\?", t[m.end():])
        if not asked and not WITH_CPR.match(t[m.end():]) and not _PULSE_UNSURE.search(t[:m.start()]) and not any(a < m.end() and m.start() < b for a, b, _ in no):
            found.append((m.end(), "yes"))
    return max(found)[1] if found else None


_FILL = rf"(?:he|she|they|it|there|'s|is|are|does|do|has|have|got|a|an|one|but|very|carotid|femoral|radial|barely|{_STRENGTH})"
_REPLY_YES = _rx(rf"^\s*(?:(?:yes|yeah|yep|yup|y|correct|affirmative)(?:\s*[,.;:!-].*|\s+sir|(?:\s*{_FILL}\b)*)"
                 rf"|(?:{_FILL}\s*\b)*(?:barely|{_STRENGTH})(?:\s+one)?|(?:he|she|they)\s+(?:does|do)|there\s+is(?:\s+one)?"
                 r"|(?:(?:he|she|they|i|we)(?:'s|'ve)?\s+)?(?:has|have|got|feel|found)\s+one"
                 rf"|(?:(?:it'?s|it\s+is|very)\s+)*{_STRENGTH}(?:\s*,\s*|\s+and\s+|\s+but\s+)(?:{_STRENGTH}|there|present)|there\s+but\s+{_STRENGTH})[\s.!]*$")
# "Carotid only", "no, just a carotid", "no radial, carotid only", "only a femoral, weak"
_REPLY_ALONE = _rx(rf"^\s*(?:(?:yes|yeah|yep|no|nope)[\s,.]+)?(?:no\s+(?:radial|pedal|distal|peripheral)(?:\s+pulses?)?[\s,]+(?:but\s+)?)?"
                   rf"(?:(?:it'?s|there'?s)\s+)?{_ALONE}(?:[\s,]+(?:(?:and|but|very|it'?s)\s+)*{_STRENGTH})*[\s.!]*$")
# "Carotid", "yes at 40", "femoral", "at 40" (owner, 2026-12-23; findings 112 and 117)
_REPLY_FELT = _rx(r"^\s*(?:(?:a\s+)?(?:carotid|femoral)(?:\s+pulse)?|(?:(?:yes|yeah|yep|yup)[\s,]+(?:(?:it'?s|at|about|around|of|rate)\s+)*|(?:(?:it'?s)\s+)?(?:at|about|around)\s+)[1-9]\d{0,2}(?:\s*(?:bpm|beats(?:\s+(?:a|per)\s+minute)?))?)[\s.!]*$")
_REPLY_NO = _rx(r"^\s*(?:(?:no|nope|nah|n|negative)(?:\s*[,.;:!-].*|\s+sir)?|not\s+really|none|nothing|zero|no\s+(?:carotid|femoral)(?:\s+pulses?)?"
                r"|(?:no\s+)?(?:he|she|they|it)\s+(?:doesn'?t|don'?t|does\s+not|hasn'?t)(?:\s+(?:have|got)\s+(?:one|any))?"
                r"|(?:no\s+)?there\s+(?:isn'?t|is\s+not|is\s+none)(?:\s+(?:one|any))?"
                r"|(?:no\s+)?(?:i\s+)?(?:can'?t|cannot|don'?t)\s+(?:feel|find|get)\s+(?:one|it|any)"
                r"|(?:not|none|nothing)\s+(?:(?:that|one|any|which)\s+)*(?:i|we)\s+can\s+(?:feel|find|get|palpate|detect|tell))[\s.!]*$")
# Not sure is no pulse (owner, 2026-12-22); still looking is asked again
_REPLY_UNSURE = _rx(r"^\s*(?:(?:i'?m|i\s+am)\s+)?(?:not\s+sure|unsure|no\s+idea|idk|(?:i\s+)?(?:do\s?n'?t|do\s+not)\s+know|(?:i\s+)?(?:can'?t|cannot)\s+tell|(?:i\s+)?(?:do\s?n'?t|do\s+not)\s+think\s+so|(?:not\s+sure\s*,\s*)?maybe)"
                    rf"(?:\s+(?:if|whether)?\s*(?:(?:he|she|they|there|it|i|we)(?:'s)?\s+)(?:(?:does|do|is|has|have|feel|a|an|one|any|{_SITE})\s*)*(?:pulses?)?)?[\s.!]*$")
# Not sure (owner, 2026-12-23; findings 112 and 117): "I think so", "I think he has a pulse"
_REPLY_THINKS = _rx(rf"^\s*(?:(?:yes|yeah|yep)[\s,]+)?(?:i\s+)?(?:do\s?n'?t\s+|do\s+not\s+)?think\s+(?:so|(?:that\s+)?(?:he|she|they|it|there|i|we)(?:'s|'ve)?\s+"
                    rf"(?:(?:is|has|have|got|does|feel|felt|still|a|an|{_SITE}|{_STRENGTH})\s+)*(?:pulse|one))[\s.!]*$")
_REPLY_LOOKING = _rx(r"^\s*(?:(?:i'?m|i\s+am)\s+)?(?:checking|hold\s+on)[\s.!]*$")


def strict_pulse_reply(text: str) -> bool:
    """The whole reply is one of the forms read exactly: a pulse felt at one place, not sure, or still looking."""
    t = _plain_words(text)
    return any(rx.match(t) for rx in (_REPLY_LOOKING, _REPLY_ALONE, _REPLY_FELT, _REPLY_UNSURE, _REPLY_THINKS))


def pulse_reply(text: str) -> Optional[str]:
    """The answer to PULSE_ASK: "yes", "no", "unsure" (taken as no pulse), "looking" (asked again), or None when the turn
    is not one."""
    t = _plain_words(text)
    if _REPLY_LOOKING.match(t):
        return "looking"
    if _REPLY_ALONE.match(t) or _REPLY_FELT.match(t):
        return "yes"
    if _REPLY_UNSURE.match(t) or _REPLY_THINKS.match(t):
        return "unsure"
    stated = pulse_said(t)
    if stated:
        return stated
    if _REPLY_YES.match(t):
        return "yes"
    return "no" if _REPLY_NO.match(t) else None


def as_no_pulse(text: str) -> str:
    """The turn as the arrest path reads it once the pulse is said to be absent: "not breathing, no pulse"."""
    out = text if arrest_now(text) else f"{text}, no pulse"
    return out if arrest_now(out) else f"{_ARREST_NOT.sub(' ', text)}, no pulse"


# A newborn (owner, 2026-12-22 and 2026-12-23): the card's lines marked not_for "newborn" are left out,
# and those marked only_for "newborn" put in
_PREEMIE = r"(?:pre-?emies?|premies?|premature\s+(?:baby|infant|newborn|neonate|boy|girl|twins?))"
_NEWBORN = _rx(rf"\b{_PREEMIE}\b" r"|\b(?:new[\s-]?born|neonat\w*|just\s+(?:been\s+)?born|born\s+(?:just\s+now|(?:\w+\s+){1,2}(?:minutes?|mins?|hours?|hrs?)\s+ago))\b"
               r"|\b\d{1,3}\s*-?\s*(?:minutes?|mins?|hours?|hrs?)[\s-]+old\b")
_DAYS_OLD = _rx(rf"\b({v6_ages._N})\s*-?\s*(days?|weeks?|wks?)\b")      # what without_times left is an age: "baby 5 days" (2026-12-24)
_CAME_OUT = _rx(r"\bbab(?:y|ies)\s+(?:(?:has|just|finally)\s+)*came\s+out\b(?!\s+(?:of|from)\b)")      # "baby came out blue" (2026-12-23)
_OF_THE_MOTHER = _rx(r"\b(?:mother|mom|mum|woman|wife)\b")


def newborn(text: str) -> Optional[bool]:
    """A newborn (up to 28 days) in the turn: True; another age stated: False; None when it does not say."""
    a = v6_ages.read(text)
    t = " ".join(a.text.split())
    if a.years is not None:
        return a.years * 365 < 28.5
    if _CAME_OUT.search(t):
        return True
    if _NEWBORN.search(t):
        return None if _OF_THE_MOTHER.search(t) else True
    return False if a.kind == "adult" else None


# ── mother or baby (owner, 2026-12-23) ──
WHO_ASK = "Mother or baby?"
_BABY = r"(?:bab(?:y|ies)|infants?|new[\s-]?borns?|neonates?|pre-?emies?|premies?|twins?|boy|girl)"
_MOM = r"(?:mother|mom|mum|mama|woman|wife|female|lady)"
_HAVING = rf"(?:(?:a|an|the|her|his|our|my|their)\s+)?(?:(?!not\b)[\w-]+\s+){{0,2}}?{_BABY}(?:\s+(?:boy|girl))?"
_BIRTH = _rx(rf"\b(?:gave|given|giving)\s+birth(?:\s+to\s+(?P<b1>{_HAVING}))?\b|\bdelivered\s+(?P<b2>{_HAVING})\b"
             rf"|\bjust\s+had\s+(?P<b3>{_HAVING})\b|\bjust\s+delivered\b(?=\s*(?:$|[,.;:!?]|(?:and|but|now|at|by|he|she|it|not|no|isn'?t)\b))")
_SHE_HAD = _rx(rf"\b(?:she|{_MOM})\s+(?:(?:has|just|recently)\s+)*had\s+(?P<b4>(?:a|her|the)\s+baby)\b")
_MOTHER_OF = _rx(rf"\b({_MOM})\s+(?:of|with)\s+(?:(?:a|an|the|her)\s+)?(?:[\w-]+\s+){{0,2}}?{_BABY}\b")     # "mother of a newborn"
_SEGMENT = re.compile(r"\s*(?:[,;:!?]|\.(?!\d))\s*|\s+(and|but|while)\s+", re.I)
_SAID_OF = _rx(rf"\b(?:(?P<baby>{_BABY}|he|him|his|it|one)|(?P<mother>{_MOM})|(?P<she>she|her))\b")
_SHE_BABY = _rx(r"\b(?:girl|daughter)\b")


def _births(t: str) -> list:
    out = list(_BIRTH.finditer(t))
    return out + [m for m in _SHE_HAD.finditer(t) if not any(m.start() < b.end() and b.start() < m.end() for b in out)]


def birth_said(text: str) -> bool:
    """The turn says a birth just happened, or names a newborn beside its mother: the patient may be either."""
    t = _plain_words(text)
    return bool(_births(t)) or bool(_NEWBORN.search(t) and re.search(rf"\b{_MOM}\b", t, re.I) and not _DAYS_OLD.search(v6_ages.without_times(t)))


def _dying(seg: str):
    """Where a turn's part says not breathing, no pulse, an arrest or slow breathing; None when it does not."""
    at = [m.start() for rx in (_NO_BREATH, _ARREST, _CODED, _CREW, _V_FIB) for m in rx.finditer(seg)] + [a for a, _ in v6_pulse.gone(seg)] + _no_vitals(seg)
    if slow_breathing(seg):
        at.append(0)
    return min(at) if at else None


def _segments(t: str) -> list:
    """[(the word that joins it to the one before, its words)]"""
    out, at, join = [], 0, ""
    for m in _SEGMENT.finditer(t):
        out.append((join, t[at:m.start()]))
        at, join = m.end(), (m.group(1) or ",").lower()
    out.append((join, t[at:]))
    return [(j, s) for j, s in out if s.strip()]


def who_said(text: str) -> Optional[str]:
    """After a birth, who the turn says is not breathing or has no pulse: "baby", "mother", or "ask" when it is not clear.
    None when it says no birth, or nothing of the kind."""
    t = _MOTHER_OF.sub(r"\1", _plain_words(text))
    if not birth_said(t):
        return "mother" if birth_said(text) and _dying(t) is not None else None
    births = _births(t)
    names_baby = any(v for m in births for v in m.groupdict().values()) or bool(_NEWBORN.search(t))
    without = t
    for m in sorted(births, key=lambda m: -m.start()):
        without = without[:m.start()] + (" \x01 " if any(m.groupdict().values()) else " \x02 ") + without[m.end():]
    hers = bool(re.search(rf"\b(?:she|her|patient|pt|{_MOM})\b", without, re.I))        # someone else gave birth, not the medic
    acted = any(re.search(rf"\b(?:she|patient|pt|{_MOM})\b[^\x01\x02]*[\x01\x02]", s, re.I) for _, s in _segments(without))
    found = set()
    for join, seg in _segments(without):
        at = _dying(seg)
        if at is None:
            continue
        marks = [(m.start(), m.lastgroup) for m in _SAID_OF.finditer(seg)] + [(m.start(), "baby") for m in re.finditer("\x01", seg)]
        before, after = [k for i, k in sorted(marks) if i <= at], [k for i, k in sorted(marks) if i > at]
        who = before[-1] if before else after[0] if after else None
        if who == "she":
            who = "mother" if acted and not _SHE_BABY.search(t) else "ask"
        elif who is None:
            carried_on = join == "and" and re.match(r"\s*(?:is|isn'?t|has|had|stopped|quit|does|can)\b", seg, re.I)
            who = "mother" if carried_on and acted else "baby" if names_baby and not hers else "ask"
        found.add(who)
    return None if not found else found.pop() if len(found) == 1 else "ask"


def names_one_of_two(text: str) -> Optional[str]:
    """"baby" or "mother" when the turn names one of them by that word, and not both."""
    t = _plain_words(text)
    b, m = bool(re.search(rf"\b{_BABY}\b", t, re.I)), bool(re.search(r"\b(?:mother|mom|mum|mama)\b", t, re.I))
    return "baby" if b and not m else "mother" if m and not b else None


def who_reply(text: str) -> Optional[str]:
    """The answer to WHO_ASK: "mother", "baby", or None."""
    t = _plain_words(text)
    m = re.match(rf"^\s*(?:(?:it'?s|its|it\s+is)\s+)?(?:(?:the|her)\s+)?(?:(?P<baby>{_BABY})|(?P<mother>{_MOM}))(?:'s\b.*|\s+(?:is|isn'?t|has)\b.*|[\s.!]*)$", t, re.I)
    return m.lastgroup if m else None


def about(text: str, who: str) -> str:
    """The turn read for the one it is about, so the other's age, sex or "baby" is never taken as the patient's."""
    t = _MOTHER_OF.sub(r"\1", _plain_words(text))
    if who == "baby":
        births, keep = _births(t), []
        for _, seg in _segments(t):
            mom = re.search(rf"\b(?:she|{_MOM})\b", seg, re.I)
            if mom and _dying(seg) is None:
                continue
            keep.append(re.sub(rf"\b(?:(?:a|the|her)\s+)?{_MOM}(?:'s)?\b", " ", seg, flags=re.I) if mom else seg)
        kept = ", ".join(" ".join(k.split()) for k in keep)
        if births:
            kept = _AGE.sub(" ", kept) if re.search(rf"\b(?:{_MOM}|she)\b", t, re.I) else kept
        return kept if newborn(kept) else f"newborn, {kept}"
    t = _BIRTH.sub("gave birth", _SHE_HAD.sub("she gave birth", t))
    keep = [s for _, s in _segments(t) if not re.search(rf"\b{_BABY}\b", s, re.I)]
    return ", ".join(keep) or "gave birth"


# ── an adult breathing under 8 a minute (owner, 2026-12-23; finding 111) ──
_RATE_END = r"(?![\d.]*\d|\s*(?:-|/|to\b)\s*\d|\s*(?:hours?|hrs?|minutes?|mins?|days?|lit(?:er|re)s?|l|lpm|%|percent|mm)\b)"
_PER_MIN = r"(?:times\s+|breaths?\s+)?(?:a|per|/|every)\s*min(?:ute)?\b"
_SLOW = _rx(rf"\b(?:resp(?:iratory|iration|\.)?\s*rate|rate\s+of\s+breathing|breathing\s+rate|rr|respirations?|resps?)\s*(?:(?:is|are|was|now|only|just|at|of|down\s+to|dropped\s+to|about|around|[:=])\s*)*([1-7]){_RATE_END}"
            rf"|\bbreathing\s+(?:(?:only|just|at|about|around|maybe)\s+)*([1-7])(?:\s*{_PER_MIN}|\s+times\b|{_RATE_END}(?=\s*(?:$|[,.;!?])))"
            rf"|\b([1-7])\s+breaths?\s+(?:a|per)\s+min(?:ute)?\b")
# A rate he is given, not his own
_GIVEN_BREATHS = _rx(r"\b(?:bag(?:ging|ged|s)?|bvm|vent|vents|ventilat\w*|give|giving|deliver\w*|set\s+(?:at|to|the)|settings?|assist\w*|squeez\w*)\b")


def slow_breathing(text: str) -> bool:
    """A breathing rate of his own from 1 to 7 a minute. Whether he is an adult is the caller's to know."""
    t = _plain_words(text)
    return any(not _GIVEN_BREATHS.search(s) and _SLOW.search(s) for s in re.split(r"[;!?]|\.(?!\d)|,", t))


# Drowning: SMOG p.50 is on the screen before the card
_SMOG = "U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines SMOG"
DROWNED = _rx(r"\bdrown\w*|\bsubmer\w+|\b(?:pulled|out|rescued)\s+(?:\w+\s+)?(?:from|of)\s+(?:the\s+|a\s+)?(?:water|lake|river|pool|sea|ocean|surf|pond)\b")
DROWNED_PASSAGE = (_SMOG, 50, "If unconscious and not breathing, immediately perform 5 rescue breaths")
# A newborn: SMOG p.72 is on the screen before the card (owner, 2026-12-23)
NEWBORN_PASSAGE = (_SMOG, 72, "provide PPV via BVM: 30-60 breaths/min")


def _low_sbp(text: str) -> bool:
    return any(int(m.group(1)) < 90 for m in _SBP.finditer(text))


_SYSTOLIC = re.compile(r"\b(?:sbp|systolic)\b\D{0,10}?(\d{2,3})\b", re.I)


def systolic_under_90(text: str) -> bool:
    """A systolic under 90 stated in this turn: "BP 78/44", "SBP 76", "systolic is 80"."""
    return _low_sbp(text) or any(int(m.group(1)) < 90 for m in _SYSTOLIC.finditer(text))


PLACE = _rx(rf"\b(?:{_SITE_LIMB}|{_SITE_JUNC}|{_SITE_TORSO})s?\b")


def heavy_bleeding_only(text: str) -> bool:
    """Bleeding now, known only from the words for how much it is (owner, 2026-12-26)."""
    t = " ".join(v6_bleeding.asserted(text).split())
    return v6_bleeding.heavy(t) and not _BLEED_NOW.search(t) and not _BLEEDING_OUT.search(t) and not (_BLEED_ANY.search(t) and PLACE.search(t))


_PLACES = {"limb": _LIMB, "junction": _JUNC, "torso": re.compile(f"(?:{_TORSO.pattern})|(?:{v6_bleeding.BACK.pattern})", re.I), "head": v6_bleeding.HEAD, "other": v6_bleeding.OTHER, "eye": v6_bleeding.EYE}


def bleeding_places(text: str, bleeding: bool = False, reply: bool = False) -> set:
    """Where the turn says the wound or the bleeding is: "limb", "junction", "torso", "head" (the question list's answers), "eye" or "other"."""
    return v6_bleeding.places(text, _PLACES, bleeding, reply)


def bleeds_elsewhere(text: str) -> bool:
    """Bleeding that is not from a wound: a nosebleed, the gums, the gut, vaginal or in pregnancy."""
    return bool(re.search(r"bleed|blood|h(?:a)?emorr?h|epistaxis|melena", text or "", re.I)) and bool(v6_bleeding.not_a_wound(text) or _NOT_TRAUMA_BLEED.search(text))


_HOW_FAR = _rx(r"\b(?:\d+|ten|fifteen|twenty|thirty|forty|fifty|sixty|hundred)[\s-]*(?:feet|foot|ft)\b")


def _bleeding(text: str) -> list:
    if v6_questions.signed():                   # what is denied opens no card, and "fell 30 feet" is no foot (owner, 2026-12-28)
        text = _HOW_FAR.sub(" ", v6_bleeding.asserted(text))
    limb, junc, torso = bool(_LIMB.search(text)), bool(_JUNC.search(text)), bool(_TORSO.search(text))
    active = bool(_BLEED_NOW.search(text)) or (bool(_BLEED_ANY.search(text)) and (limb or junc or torso))
    active = active or v6_bleeding.heavy(text) and (limb or junc or not v6_bleeding.not_a_wound(text))      # in any words (owner, 2026-12-26)
    active = active or v6_questions.signed() and not v6_bleeding.not_a_wound(text) and v6_bleeding.head_bleeds(text, PLACE)       # "his face is bleeding"
    if _NOT_TRAUMA_BLEED.search(text) and not (limb or junc):
        active = False
    if v6_bleeding.ear_inside(text) and not (limb or junc or torso):        # the search (owner, 2026-12-27)
        active = False
    if _BLEEDING_OUT.search(text):
        active = True
    named_shock = bool(_SHOCK_NAMED.search(text))
    shock = named_shock or (active and (bool(_SHOCK_SIGN.search(text)) or _low_sbp(text) or v6_pressure.low(text)))
    out = []
    if active:
        listed = v6_questions.signed()          # a head, a back and two places, as the signed question list opens them (owner, 2026-12-26)
        said = bleeding_places(text) if listed else set()
        too = bleeding_places(text, bleeding=True) if listed else set()
        if limb:
            out.append("limb_bleeding")
        if junc:
            out.append("junctional_hemorrhage")
        if (torso or "torso" in said) and not (limb or junc) or "torso" in too:
            shock = True                    # bleeding a tourniquet or packing cannot reach
        if "eye" in (too if limb or junc or torso else said):
            out.append(EYE_T)
        elif "head" in (too if limb or junc or torso else said):
            out.append(HEAD_T)
        elif not (limb or junc or torso) and not shock:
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
    if (_ANAPHYLAXIS.search(t) and not _ANAPHYLAXIS_NOT.search(t)) or v6_allergy.now(t):    # without the word (2026-12-23)
        found.add("anaphylaxis")
    if v6_choking.now(t):
        found.add("choking")
    if seizure_state(t) == "now":
        found.add("active_seizure")
    if arrest_now(t):
        found.add("traumatic_arrest" if trauma_now(t) else "child_cardiac_arrest" if arrest_age(t) == "child" else "adult_cardiac_arrest")
    return [x for x in _ORDER if x in found]


@dataclasses.dataclass(frozen=True)
class Rule0:
    threats: tuple
    cards: tuple            # the threats served by a card, in order
    pocket_say: Optional[str]


def rule0(text: str, trauma: bool = False) -> Optional[Rule0]:
    """Rule 0's decision for this turn, or None when it names no life threat. `trauma`: the record shows a
    trauma mechanism; with a systolic under 90 stated in this turn, that is hemorrhagic shock (owner,
    2026-12-14)."""
    threats = life_threats(text)
    if trauma and "hemorrhagic_shock" not in threats and v6_pressure.low(text):
        threats = [x for x in _ORDER if x in {*threats, "hemorrhagic_shock"}]
    return decide(threats, text)


def decide(threats, text: str = "") -> Optional[Rule0]:
    """Rule 0's decision for these threats, in the list's order; None when there are none. Choking with no pulse is the arrest
    card; with an airway that cannot be ventilated, the failed airway steps; with a throat swelling from an allergy, that card.
    A pulse does not take a choking patient off the choking card (owner, 2026-12-23). A traumatic arrest has its own card, in place
    of the adult's or the child's arrest card (owner, 2026-12-25)."""
    threats = set(threats)
    if "traumatic_arrest" in threats:
        threats -= {"adult_cardiac_arrest", "child_cardiac_arrest", "choking"}
    if threats & {"adult_cardiac_arrest", "child_cardiac_arrest", "failed_airway", "anaphylaxis"}:
        threats -= {"choking"}
    if "choking" in threats:
        threats -= {"not_breathing_with_pulse"}
    threats = [x for x in _ORDER if x in threats]
    if not threats:
        return None
    cards = tuple(t for t in threats if t in CARDS)
    say = next((POCKET_STEPS[t] for t in threats if t in POCKET_STEPS), None)
    if say:
        say += _child_words(" ".join(text.split()))
    return Rule0(tuple(threats), cards, say)


def _child_words(text: str) -> str:
    """" child <n> years", " child", or "" for an adult or no age stated."""
    a = v6_ages.read(text)
    if a.years is None:
        return " child" if a.kind == "child" else ""
    if a.years >= 18:
        return ""
    return f" child {int(a.years)} years" if a.years >= 1 else " child"


# ── the cards ───────────────────────────────────────────────────────────────

def load_card(threat: str) -> dict:
    return json.loads((_SERVER / CARDS[threat]).read_text(encoding="utf-8"))


def _source(s: dict) -> str:
    if s.get("not_protocol"):               # not a JTS or SMOG page, and it says so (owner, 2026-12-22)
        return (f"{s['for']}: " if s.get("for") else "") + s["source"] \
            + (f", section {s['section']}" if s.get("section") else "") + f". {s['not_protocol']}"
    return f"{s.get('source') or s.get('citation')}, p.{s.get('page')}"


# A route a signed card line states ("epinephrine IM now"): its tap carries it, so Pocket does not ask
# (owner, 2026-12-14). Only one route stated is carried.
_ROUTE = re.compile(r"\b(IM|IV|IO|IN|NEB|PO)\b|\b(intramuscular|intravenous|intraosseous|intranasal|nebuli[sz]ed|by mouth)\b")
_ROUTE_WORD = {"intramuscular": "IM", "intravenous": "IV", "intraosseous": "IO", "intranasal": "IN",
               "nebulised": "NEB", "nebulized": "NEB", "by mouth": "PO"}


def stated_route(text: str):
    found = {m.group(1) or _ROUTE_WORD[m.group(2).lower()] for m in _ROUTE.finditer(text or "")}
    return found.pop() if len(found) == 1 else None


def card_lines(card: dict, newborn: bool = False, pregnant: bool = False) -> list:
    """The card's signed lines, in reading order: {section, text, sources, note?, tap?}. A line marked only for a newborn
    is left out unless `newborn` asks for it (owner, 2026-12-23)."""
    out = []
    for key in SECTIONS:
        v = card.get(key)
        for x in (v if isinstance(v, list) else [v] if isinstance(v, dict) else []):
            if x.get("only_for") and not ((newborn and x["only_for"] == "newborn") or (pregnant and x["only_for"] == "pregnant")):
                continue
            line = {"section": key, "text": x["text"], "sources": [_source(s) for s in x.get("sources") or []]}
            if x.get("note"):
                line["note"] = x["note"]
            if x.get("not_for"):
                line["not_for"] = x["not_for"]
            if x.get("only_for"):
                line["only_for"] = x["only_for"]
            if x.get("tap"):
                line["tap"] = dict(x["tap"])
                route = stated_route(x["text"])
                if route:
                    line["tap"]["route"] = route
            out.append(line)
    return out


def _written(cards: list, only_newborn: bool = False) -> str:
    parts = []
    for card in cards:
        last = None
        for line in ([ln for ln in card_lines(card, newborn=True) if ln.get("only_for")] if only_newborn else card_lines(card)):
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
    lines_said = [v6_questions.answer("bleeding_place", a) for t, a in ((HEAD_T, "head"), (EYE_T, "eye")) if t in decision.threats]
    if lines_said and not decision.cards:
        out = _fixed(" ".join(a["opens"]["say"] for a in lines_said), decision.threats)
        out["written"] = "\n".join([out["written"], *(f"  Source: {_source(s)}" for a in lines_said for s in a["sources"])])
        return out
    cards = []
    for threat in decision.cards:
        card = load_card(threat)
        if card.get("signoff") is not True:
            return _fixed(f"{NAMES[threat]}: no signed card exists yet.", decision.threats)
        cards.append(card)
    lines = [ln for c in cards for ln in card_lines(c)]
    taps = [{**ln["tap"], "say": " ".join(filter(None, [ln["tap"]["drug"], ln["tap"].get("route")]))
             + f" for {ln['tap']['use']}"} for ln in lines if ln.get("tap")]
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
    for a in lines_said:                        # beside another place's card: its label says which place it is about
        line = f"{a.get('button') or a.get('label')}: {a['opens']['say']}"
        out["spoken"] = f"{out['spoken']} {line}"
        out["written"] = "\n".join([f"{out['written']}\n\n{line}", *(f"  Source: {_source(s)}" for s in a["sources"])])
    return out


def pinned_pocket() -> Optional[Callable[[str], dict]]:
    """Pocket's signed steps from the pinned checkout, as one session; None if it cannot serve them.

    The same checkout, bank and procedures the /pocket page serves (pocket_web). Keep the returned
    callable for the whole conversation: Pocket's steps walk on in its session.
    """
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
    if not procedures:
        return None
    return pocket_from_session(pp.session(bank, lambda record: None, procedures), pp)


# ── the vent cards (C5) ─────────────────────────────────────────────────────

NO_VENT_CARD = "Ventilator: no signed card matches this question. No settings are given."

# A ventilator question: a ventilator setting named, or the ventilator named with a settings,
# alarm or device word. "Ventilated" alone is not one ("ketamine for a ventilated patient").
_VENT_NOUN = _rx(r"\bvents?\b|\bventilators?\b|\bventilated\b|\bmechanical(?:ly)?\s+ventilat\w*")
_VENT_PARAM = _rx(r"\bpeep\b|\bfio2\b|tidal volume|\bplateau\b|\bpplat\b|peak (?:airway )?pressures?"
                  r"|\bsimv\b|\bprvc\b|\bac/vc\b|pressure control|volume control|\bi:e\b|auto-?peep"
                  r"|driving pressure|minute ventilation")
_VENT_ASK = _rx(r"\bsettings?\b|\bset\s*up\b|\bsetup\b|\bset the\b|\bstart\w*\b|\binitial\b|\bmode\b"
                r"|\balarm\w*|\bdesat\w*|\bfighting\b|\bbucking\b|\bstacking\b|\bdisconnect\w*|\bleak\w*"
                r"|\bchange\b|\badjust\w*|\btitrat\w*")

VENT_SETTINGS = (("mode", "Mode"), (None, "VT"), ("rate_strategy", "Rate"), ("peep", "PEEP"), ("fio2", "FiO2"))
VENT_SECTIONS = (("titrate_on", "TITRATE"), ("watch_for", "WATCH FOR"), ("evac_if", "EVAC IF"))


def is_ventilator_question(text: str) -> bool:
    t = " ".join((text or "").split())
    if _VENT_PARAM.search(t):
        return True
    if not _VENT_NOUN.search(t):
        return False
    import vent_module as vm
    return bool(_VENT_ASK.search(t)) or vm.named_device(t) is not None


def vent_lines(card: dict) -> list:
    """A physiology card's signed lines, in reading order. Its TL;DR is a summary and is not read.
    The tidal volume is per kilo of ideal body weight: rule 0 reads the turn only, and has no record."""
    import vent_module as vm
    s = card["initial_settings"]
    refs = [str(r) for r in card.get("references") or []]
    out = []
    for key, label in VENT_SETTINGS:
        text = vm._vt_line(s.get("vt_ml_per_kg_ibw"), vm.dosing_basis(None)) if key is None \
            else f"{label}: {s.get(key)}"
        out.append({"section": "settings", "text": text, "sources": refs})
    for key, _ in VENT_SECTIONS:
        out += [{"section": key, "text": str(x), "sources": refs} for x in vm._as_list(card.get(key))]
    out.append({"section": "assumes", "text": str(card["escape_hatch"]), "sources": refs})
    return out


def _vent_fixed(line: str) -> dict:
    return {**_fixed(line, []), "rule": "vent", "lane": "vent"}


def ventilator(text: str) -> Optional[dict]:
    """The vent cards' answer to a ventilator question (C5), or None when it is not one."""
    if not is_ventilator_question(text):
        return None
    import vent_module as vm
    t = " ".join(text.split())
    hit = vm.dispatch(t)
    if vm.looks_like_vent_trouble(t) and (hit is None or hit[0] != "troubleshooting"):
        return _vent_fixed(NO_VENT_CARD)        # an alarm is not a settings question
    if hit is None:
        ask = vm.physiology_gate(t)
        return _vent_fixed(ask or NO_VENT_CARD)
    family, card = hit
    if family != "physiology":                  # alarm and device cards: none signed (2026-12-13)
        return _vent_fixed(NO_VENT_CARD)
    lines = vent_lines(card)
    written = [str(card.get("title") or card["id"]).upper(), "", "SETTINGS"]
    written += [ln["text"] for ln in lines if ln["section"] == "settings"]
    for key, heading in VENT_SECTIONS + (("assumes", "ASSUMES"),):
        written += ["", heading] + [ln["text"] for ln in lines if ln["section"] == key]
    written += ["", vm.source_line(card, "physiology").replace("**", "")]
    return {"rule": "vent", "threats": [], "label": "Signed", "lane": "vent", "card_ids": [card["id"]],
            "lines": lines, "taps": [], "spoken": " ".join(ln["text"] for ln in lines),
            "written": "\n".join(written), "summary": None, "pocket": None, "model_called": False}


_UNSET = object()


def first(text: str, *, pocket: Optional[Callable[[str], dict]], then: Callable[[str], object],
          trauma: bool = False, decision=_UNSET):
    """Rule 0, then the vent cards, before everything else; otherwise `then(text)`, the rest. `decision`: rule 0's
    decision already made for this turn (the arrest questions, owner 2026-12-21)."""
    if decision is _UNSET:
        decision = rule0(text, trauma)
    if decision is not None:
        return answer(decision, pocket)
    vent = ventilator(text)
    if vent is not None:
        return vent
    return then(text)

"""v6 beta: the passages shown answer the question asked (owner, beta sessions 1 and 2, 2026-12-14).

The search returns the guideline index's best twenty passages. Before the screen is built they are tidied
and chosen here, and the best four are kept:
  - split words are repaired ("pro- vides" -> "provides"; "vacuum- assisted" -> "vacuum-assisted";
    "partial- or" stays), footnote numbers stuck to punctuation are dropped ("available;2" -> "available;"),
    and so is the page header "Guideline Only/Not a Substitute for Clinical Judgment 4";
  - overlapping passages of one guideline are merged into one;
  - a passage is cut where a section that is never shown starts (performance monitoring, references, a
    packing or supply list), and each passage is trimmed to whole sentences;
  - a passage of a kind never shown is dropped: a title or contributor page, a table of contents, a
    reference list, a supply or packing list, background statistics, performance monitoring;
  - the rest are ranked: on the question's topic first; for a treatment question, a treatment or
    management passage first; then the search's own score.
The question is read without capitals or punctuation, so "How do I treat hyperkalemia?" and "how do i
treat hyperkalemia" choose the same passages. Nothing is added: every word shown was in a passage.
"""
from __future__ import annotations

import dataclasses
import functools
import pathlib
import re

FRONT_MATTER = re.compile(r"\bContributors\b|\bFirst Publication Date\b|\bPublication Date:|\bSupersedes:|"
                          r"\bSUMMARY OF CHANGES\b", re.I)
HEADER = re.compile(r"Guideline Only/Not a Substitute for Clinical Judgment\s*\d*\s*", re.I)
SPLIT = re.compile(r"\b([A-Za-z]+)-\s+([a-z]+)\b")
FOOTNOTE = re.compile(r"(?<=[a-z\)])([.;,:])\d{1,2}(?=\s|$)")
CONJ = {"and", "or", "to", "nor", "versus", "vs"}
SENT_END = re.compile(r"[.!?][\"')\]]?(?=\s+[\"'(\[]?[A-Z])")

# ── sections and passages never shown ────────────────────────────────────────
NEVER_SHOWN_FROM = re.compile(                    # a passage is cut where one of these sections starts
    r"PERFORMANCE IMPROVEMENT|Performance Improvement \(PI\)|\bPI MONITORING\b|POPULATION OF INTER\s?EST|"
    r"\bREFERENCES\b|\bReferences\s+1\.\s|"
    r"SUGGESTED PACKING LIST|PACKING LIST|Packing List|"
    r"\b(?:Related|Miscellaneous|Sterilization|Recommended|Medical|Additional) Supplies\b|\bSUPPLIES\b|"
    r"For additional information including National Stock Number|\bNSN\b")
LEADER_DOTS = re.compile(r"\.{8,}|(?:\. ){6,}")
CONTENTS = re.compile(r"TABLE OF CONTENTS|Table of Contents")
CITATION = re.compile(r"\b[A-Z][a-z]+ [A-Z]{1,3}(?:, [A-Z][a-z]+ [A-Z]{1,3}){2,}|\bet al\b|\b(?:19|20)\d\d\s?;\s?\d|\bdoi\b|\bPMID\b|\bJ Trauma\b|\bMil Med\b|\bAccessed\b|"
                      r"\bJ Spec Oper Med\b|\bCrit Care\b|\bAnn Surg\b|\bJAMA\b|\bN Engl J Med\b")
PERFORMANCE = re.compile(r"PERFORMANCE IMPROVEMENT|INTENT \(EXPECTED OUTCOMES\)|PERFORMANCE/ADHERENCE|"
                         r"\bDATA SOURCE\b|SYSTEM REPORTING|POPULATION OF INTER\s?EST", re.I)
SUPPLIES = re.compile(r"PACKING LIST|\bSupplies\b|\bSUPPLIES\b|\bNSN\b|National Stock Number|"
                      r"\bEQUIPMENT NOTES\b|\bKit contents\b", re.I)
STATISTIC = re.compile(r"\d+(?:\.\d+)?\s?%|\bincidence\b|\bprevalence\b|\bDoDTR\b|\bretrospective\w*|\bprospective\b|"
                       r"\bcohort\b|\bstud(?:y|ies)\b|\bdata\b|\bmortality\b|\bodds ratio\b|\bp\s?[<=]\s?0?\.\d|"
                       r"\bOf the \d+|\bn\s?=\s?\d+|\brate of\b|\btrials?\b|\bliterature\b|\bconflicts?\b", re.I)
INSTRUCTION = re.compile(
    r"\b(?:give|giving|administer\w*|treat(?:ed)? with|should (?:be )?(?:given|treated|managed|used|considered|"
    r"performed|started|placed|applied|monitored|receive)|recommend\w*|consider\w*|indicated|initiate\w*|apply|"
    r"perform|first[- ]line|management (?:of|includes|is|consists)|treatment (?:of|includes|is|with|consists))\b|"
    r"(?-i:\b(?:MANAGEMENT|TREATMENT|THERAPY|INTERVENTIONS?)\b)", re.I)
# a step to take: an imperative at the start of a sentence or list item, "should"/"must", or a procedure
STEP = re.compile(r"(?:^|[.:;!?▪•]\s+|\d\.\s+)(?:Obtain|Establish|Use|Place|Monitor|Assess|Recogni[sz]e|Apply|Perform|"
                  r"Insert|Start|Begin|Maintain|Ensure|Avoid|Check|Control|Keep|Remove|Elevate|Splint|Pack|Secure|"
                  r"Prepare|Transfuse|Resuscitate|Decompress|Ventilate|Intubate|Evacuate|Reassess|Titrate|Limit|Treat|"
                  r"Identify|Stop|Cover|Irrigate|Cool|Warm|Protect|Prevent|Aggressively)\b|"
                  r"\b(?:should|must)\b|\b(?:needle decompression|chest tube|thoracostomy|tourniquet|wound packing|"
                  r"pressure dressing|pelvic binder|cricothyroidotomy|intubat\w*|surgical airway|transfusion|"
                  r"fluid resuscitation|whole blood|escharotomy|fasciotomy|splint\w*|airway management)\b")

def _drug_words() -> frozenset:
    """Drug names and their aliases, as words: the search never reads one as another word."""
    import json
    import pathlib
    try:
        lex = json.loads((pathlib.Path(__file__).resolve().parent / "drug_lexicon.json").read_text())["drugs"]
    except (OSError, ValueError, KeyError):
        return frozenset()
    return frozenset(w for d, v in lex.items() for name in [d, *v.get("aliases", [])]
                     for w in re.findall(r"[a-z0-9]+", name.lower()))


KEEP_AS_TYPED = _drug_words()

# The body's own hormone (owner, ruling 3, 2026-12-18): a name after "arginine" or "endogenous", or before
# "effects", "levels", "secretion" or "release", is not a drug named. Also "secretion of <name>" and
# "<name> hormone" ("antidiuretic hormone", which the check reads as vasopressin): case 17's own wording
HORMONE_PHRASE = re.compile(r"\b(?:arginine|endogenous)\s+[A-Za-z-]+|\b[A-Za-z-]+\s+(?:effects?|levels?|secretion|"
                            r"release|hormones?)\b(?!\s+of\b)|\b(?:effects?|levels?|secretion|release) of\s+[A-Za-z-]+", re.I)
FLUID = re.compile(r"saline|ringer|\bLR\b|\bNS\b|plasma|lyte|dextrose|\bD\d+|blood|platelet|red cell|cryo|"
                   r"crystalloid|colloid|albumin|hextend|hespan|starch|dextran|normosol|\bNaCl\b|sodium chloride|"
                   r"sterile water|\bORS\b|oral rehydration|fluid", re.I)

JUNK = ("contributors", "contents", "references", "supplies", "statistics", "performance")
TREATMENT = "treatment"

# a question that asks what something is, rather than what to do (every other question is a treatment one)
ABOUT_Q = re.compile(r"^(?:what (?:is|are|does|causes)|why\b|define\b|explain\b|how does\b|what s the (?:difference|definition)|"
                     r"tell me about\b|what are the (?:signs|symptoms|causes|types|stages))")
TREAT_Q = re.compile(r"\b(?:treat\w*|give|giving|manag\w*|options?|drugs?|medications?|meds|therap\w*|do for|"
                     r"what (?:do|can|should) (?:i|we)|how (?:do|should|can) (?:i|we)|next step|what now|"
                     r"approach|care for|control)\b", re.I)
_STOP = {"what", "with", "have", "this", "that", "patient", "give", "about", "does", "should", "could", "there",
         "they", "them", "from", "into", "when", "which", "where", "treat", "treatment", "options", "need",
         "some", "badly", "severe", "manage", "management", "guideline", "guidelines", "recommendations", "your",
         "much", "many", "after", "before", "best", "doing", "going", "know", "tell", "next", "then", "will", "would",
         "patients", "casualty", "soldier", "guys", "help", "right", "just", "like", "more", "other", "also"}


@functools.lru_cache(maxsize=1)
def _words() -> frozenset:
    try:
        with open("/usr/share/dict/words") as f:
            return frozenset(w.strip().lower() for w in f)
    except OSError:
        return frozenset()


def _real_words() -> frozenset:
    try:
        with open(pathlib.Path(__file__).resolve().parent / "v6_english_words.txt", encoding="utf-8") as f:
            return frozenset(w.strip() for w in f if w.strip())
    except OSError:
        return frozenset()


REAL_WORDS = _real_words()


def is_real_word(word: str) -> bool:
    """A word of today's English (SCOWL en_US, server/v6_english_words.txt): the search never reads it as another
    word (owner, 2026-12-18: "hiker" was read as "thicker", "tonight" as "tight")."""
    return word.lower() in REAL_WORDS


def is_english(word: str) -> bool:
    """Medic slang that is an English verb with an ending ("tanking", "bucking"): read as typed. The word
    list is a large old dictionary ("tention" is in it), so a bare word is not taken as English."""
    w, words = word.lower(), _words()
    if not words or not re.search(r"(?:ing|ed)$", w):
        return False
    return any(x in words for x in (re.sub(r"(?:ing|ed)$", "", w), re.sub(r"(?:ing|ed)$", "e", w),
                                    re.sub(r"(\w)\1(?:ing|ed)$", r"\1", w)))


def _join(m: re.Match) -> str:
    a, b = m.group(1), m.group(2)
    if b.lower() in CONJ:
        return m.group(0)                                  # "partial- or full-thickness"
    words = _words()
    joined = (a + b).lower()
    stems = {joined, re.sub(r"(?:es|s|ed|d|ing)$", "", joined), re.sub(r"(?:s|d)$", "", joined)}
    if stems & words or (a.lower() not in words and words):
        return a + b                                       # "pro- vides", "veteri- nary"
    return f"{a}-{b}"                                      # "vacuum- assisted"


def normalize_question(question: str) -> str:
    """The question without capitals or punctuation: the search and the ranking read this."""
    q = re.sub(r"['\u2019]", "", (question or "").lower())          # "he's" and "hes" alike
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]|_", " ", q)).strip()


LETTER_SPACED = re.compile(r"\b(?:[A-Za-z] ){2,}[A-Za-z]\b")      # "T C C C", "A P P E N D I X"
CHANGES = re.compile(r"\bMAJOR UPDATES\b|(?:^|\d\.\s+)(?:Addition of|Added|Changed|Updated|Revised|Removed|Simplified|"
                     r"Provided a broader|Incorporated|Replaced)\b")
AUTHORS = r"\b[A-Z][a-z]+(?:-[A-Z][a-z]+)? [A-Z]{1,3}(?:, [A-Z][a-z]+(?:-[A-Z][a-z]+)? [A-Z]{1,3}){2,}"
CITATION_SENTENCE = re.compile(
    AUTHORS + r"|\bet al\b|\b\d+\(\d+\):\s?\d+|\b(?:19|20)\d\d\s*(?:[A-Z][a-z]{2}[^;.]{0,12})?;\s*\d+|\bVol\.? \d+|\bdoi\b|\bPMID\b|"
    r"\b(?:J|Ann|Am J|Mil Med|Crit Care|Br J|N Engl J|Annals of)\b[^.]{0,60}\b(?:19|20)\d\d\b|"
    r"^\d{1,3}\.\s+[A-Z][a-z]+ [A-Z]{1,3},|"
    r"^(?:J|Ann|Am J|Mil Med|Crit Care|Br J|N Engl J Med|JAMA|Lancet|Injury|Shock|Transfusion)\b[^.]{0,40}\.?$")
YEAR_VOLUME = re.compile(r"\b(?:19|20)\d\d\s*(?:[A-Z][a-z]{2}[^;.]{0,12})?;\s*\d+|\b\d+\(\d+\):\s?\d+(?:-\d+)?")
STATISTIC_SENTENCE = re.compile(
    r"\d+(?:\.\d+)?\s?%|\bOf (?:the|these) [\d,]+|\bn\s?=\s?\d|\bincidence\b|\bprevalence\b|\bmortality\b|"
    r"\bDoDTR\b|\bretrospective\w*|\bstud(?:y|ies)\b|\bdata\b|\bleading cause\b|\bmost common cause\b|"
    r"\bper 100,?000\b|\bcohort\b|\btrials?\b", re.I)


def clean(text: str) -> str:
    t = HEADER.sub(" ", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    t = LETTER_SPACED.sub(lambda m: m.group(0).replace(" ", ""), t)
    t = SPLIT.sub(_join, t)
    return FOOTNOTE.sub(r"\1", t)


def _sentences(text: str) -> list:
    return [x for x in re.split(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])", text) if x.strip()]


def is_citation(sentence: str) -> bool:
    return bool(CITATION_SENTENCE.search(sentence.strip()))


def is_statistic(sentence: str, names_drugs=lambda t: []) -> bool:
    """Background statistics: a figure or a study, and nothing to do and no drug."""
    return bool(STATISTIC_SENTENCE.search(sentence)) and not INSTRUCTION.search(sentence) \
        and not STEP.search(sentence) and not names_drugs(sentence)


def drop_background(text: str, names_drugs=lambda t: []) -> str:
    """The passage without citation sentences and background-statistics sentences."""
    return " ".join(x for x in _sentences(text) if not is_citation(x) and not is_statistic(x, names_drugs))


def cut_never_shown(text: str) -> str:
    """The passage up to where a section that is never shown starts."""
    m = NEVER_SHOWN_FROM.search(text)
    return text[: m.start()].strip() if m else text


def whole_sentences(text: str) -> str:
    """The passage from its first whole sentence to its last; "" when there is none."""
    t = text.strip()
    if t and not re.match(r"[\"']?[A-Z]", t):              # starts mid-sentence: "(Role 3-4), where ..."
        m = SENT_END.search(t)
        t = t[m.end():].strip() if m else ""
    t = re.sub(r"\s+\d{1,2}\.$", "", t)                     # a list number left at the end: "... 1."
    if t and not re.search(r"[.!?][\"')\]]?$", t):          # ends mid-sentence
        ends = list(re.finditer(r"[.!?][\"')\]]?(?=\s)", t))
        t = t[: ends[-1].end()].strip() if ends else ""
    return t


def kind(text: str, names_drugs=lambda t: []) -> str:
    """What kind of passage this is: one of JUNK, "treatment" (treatment or management) or "other"."""
    if FRONT_MATTER.search(text) or len(CHANGES.findall(text)) >= 2:
        return "contributors"                              # a title, contributor or summary-of-changes page
    if LEADER_DOTS.search(text) or CONTENTS.search(text):
        return "contents"
    sents = _sentences(text)
    entries = max(len(YEAR_VOLUME.findall(text)), len(re.findall(r"\bet al\b", text)), len(re.findall(AUTHORS, text)))
    cited = sum(len(x) for x in sents if is_citation(x))      # by length: one citation splits into pieces
    if entries >= 2 or (sents and cited * 5 >= len(text) * 3):      # a list, not one citation
        return "references"
    if PERFORMANCE.search(text):
        return "performance"
    if SUPPLIES.search(text):
        return "supplies"
    drugs = names_drugs(text)
    instructions = len(INSTRUCTION.findall(text)) + len(STEP.findall(text))
    stats = len(STATISTIC.findall(text))
    stat_sents = sum(1 for x in sents if is_statistic(x, names_drugs))
    if not drugs and ((stats >= 3 and stats > 2 * instructions) or (sents and stat_sents * 5 >= len(sents) * 3)):
        return "statistics"
    if drugs or instructions >= 2:
        return TREATMENT
    return "other"


def _overlap(a: str, b: str, least: int = 40) -> int:
    """The length of the longest end of a that is the start of b (at least `least`), else 0."""
    for k in range(min(len(a), len(b)), least - 1, -1):
        if a.endswith(b[:k]):
            return k
    return 0


def _pages(p, q):
    if p == q:
        return p
    try:
        lo, hi = sorted([int(str(p).split("-")[0]), int(str(q).split("-")[-1])])
        return f"{lo}-{hi}"
    except ValueError:
        return f"{p}, {q}"


def merge(chunks: list) -> list:
    out = []
    for c in chunks:
        for i, o in enumerate(out):
            if o.title != c.title:
                continue
            a, b = o.text, c.text
            if b in a:
                joined = a
            elif a in b:
                joined = b
            elif _overlap(a, b):
                joined = a + b[_overlap(a, b):]
            elif _overlap(b, a):
                joined = b + a[_overlap(b, a):]
            else:
                continue
            out[i] = dataclasses.replace(o, text=joined, page=_pages(o.page, c.page), score=max(o.score, c.score))
            break
        else:
            out.append(c)
    return out


def topic_words(question: str) -> set:
    return {w[:6] for w in re.findall(r"[a-z0-9]{4,}", normalize_question(question)) if w not in _STOP}


def _rank(chunk, question: str, names_drugs) -> tuple:
    q = topic_words(question)
    low = (chunk.text + " " + chunk.title).lower()
    on_topic = sum(1 for w in q if w in low)
    q_read = normalize_question(question)
    treatment_q = bool(TREAT_Q.search(q_read)) or not ABOUT_Q.search(q_read)
    treatment = treatment_q and kind(chunk.text, names_drugs) == TREATMENT
    drugs = treatment and bool(names_drugs(chunk.text))     # of two treatment passages, the one naming drugs
    # The body's own hormone ("arginine vasopressin", "insulin levels") is not a medication named (owner, ruling 3
    # and search piece d, 2026-12-18: case 17); medication-first stays for a medication given (DOSE-12)
    medications = treatment and any(not FLUID.search(n) for n in names_drugs(HORMONE_PHRASE.sub(" ", chunk.text)))
    return (on_topic > 0, treatment, on_topic, medications, chunk.score)   # of two treatment passages, the one
                                                                            # naming a medication first


XREF = re.compile(r"\b(?:see|refer to)\b[^.]{0,160}?\b(?:CPGs?|guidelines?|appendix)\b", re.I)


def cross_reference(text: str) -> bool:
    """A passage that opens by sending the reader elsewhere: "Refer to the ... CPG", "See the JTS ... CPG"."""
    first = next((x for x in _sentences(text) if len(x.split()) >= 5), "")    # past a heading fragment
    return bool(XREF.search(first))


REFERRAL = re.compile(r"\b(?:see|refer to)\s+(?:the\s+)?(?:JTS\s+)?(?P<n>[^.;:]+?)\s*(?:[.;:]|$)", re.I)
_NOT_A_NAME = {"cpg", "cpgs", "guideline", "guidelines", "jts", "the", "for", "and", "during", "with", "clinical",
               "practice"}


def _name_words(text: str) -> set:
    return {_root(w) for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _NOT_A_NAME}


def referral(text: str):
    """The guideline a cross-reference passage sends the reader to, as it names it; None for any other passage
    (owner, 2026-12-15). An appendix is not a guideline."""
    if not cross_reference(text):
        return None
    first = next((x for x in _sentences(text) if len(x.split()) >= 5), "")
    m = REFERRAL.search(first)
    if not m or not XREF.search(m.group(0)) or m.group("n").lower().startswith("appendix"):
        return None
    return m.group("n").strip()


def referral_target(name: str, titles) -> str | None:
    """The library's guideline that a referral names: the title holding at least three quarters of the name's
    words (two words or more), the closest first. None when no guideline in the library is named."""
    want = _name_words(name)
    if len(want) < 2:
        return None
    best = None
    for title in titles:
        have = _name_words(title)
        hit = len(want & have)
        if hit / len(want) >= 0.75:
            key = (hit / len(want), hit / max(1, len(have)))
            if best is None or key > best[0]:
                best = (key, title)
    return best[1] if best else None


def referral_hop(chunks: list, question: str, titles, names_drugs=lambda t: [], common=()):
    """(the referral passage, the guideline it names) when the best passage on the topic asked about is a
    cross-reference to another guideline in the library, else None (owner, 2026-12-15). The topic: a word of the
    question that a guideline's title names; the best passage: the highest score among that guideline's passages
    over the floor, about what was asked for."""
    words = {_root(w) for w in re.findall(r"[a-z]{4,}", normalize_question(question)) if w not in _STOP
             and w not in common}
    ask = asked_for(question)
    over = [c for c in chunks if not getattr(c, "under_floor", False) and (not ask or about(c, ask))]
    # A referral passage is seen before tidy()'s filters: the burn guideline's (p.9) also asks for a supply of
    # analgesics and would be dropped as a supplies list.
    refs = [dataclasses.replace(c, text=whole_sentences(cut_never_shown(clean(c.text)))) for c in over]
    refs = [c for c in refs if referral(c.text) and kind(c.text, names_drugs) not in ("contributors", "contents",
                                                                                        "references")]
    seen = {(c.title, c.page) for c in refs}
    kept = sorted(refs + [c for c in tidy(over, question, names_drugs) if (c.title, c.page) not in seen],
                  key=lambda c: c.score, reverse=True)
    best = next((c for c in kept if _stems(c.title) & words), None)
    if best is None:
        return None
    name = referral(best.text)
    target = referral_target(name, titles) if name else None
    if not target or target == best.title:
        return None
    return best, target


def _xref_after_treatment(ranked: list, names_drugs) -> list:
    """Owner, 2026-12-15: a cross-reference passage is shown after every passage that treats."""
    treats = [i for i, c in enumerate(ranked) if not cross_reference(c.text) and kind(c.text, names_drugs) == TREATMENT]
    if not treats:
        return ranked
    last = treats[-1]
    moved = [c for i, c in enumerate(ranked) if i < last and cross_reference(c.text)]
    rest = [c for c in ranked if not any(c is m for m in moved)]
    at = next(i for i, c in enumerate(rest) if c is ranked[last]) + 1
    return rest[:at] + moved + rest[at:]


def tidy(chunks: list, question: str = "", names_drugs=lambda t: []) -> list:
    """Every passage worth showing, best first."""
    cleaned = [dataclasses.replace(c, text=clean(c.text)) for c in chunks]
    kept = []
    for c in merge(cleaned):
        whole = whole_sentences(cut_never_shown(c.text))
        if not whole or kind(whole, names_drugs) in JUNK:
            continue                                       # judged whole first: a reference list split into
        t = whole_sentences(drop_background(whole, names_drugs))   # sentences hides its citations
        if t and len(t.split()) >= 4 and kind(t, names_drugs) not in JUNK:     # not a fragment: "Table 1."
            kept.append(dataclasses.replace(c, text=t))
    ranked = sorted(kept, key=lambda c: _rank(c, question, names_drugs), reverse=True)
    return _xref_after_treatment(ranked, names_drugs)


# ── what was asked for (owner, 2026-12-14, live test) ───────────────────────
# "Hes burned really bad, have an IV, need RSI meds": the ask is RSI; the burn is a side detail. The ask is what
# follows "need", "what ... for" or "how do I treat"; without one, the search is unchanged.
_ASK = re.compile(
    r"\b(?:need|needs|needing|want|wants|looking for|require|requires)\s+(?P<a>[^,.;?!]+)"
    r"|\bwhat\b(?P<h>[^.?!]*?)\bfor\s+(?P<b>[^,.;?!]+)"
    r"|\bhow (?:do|should|can|would) (?:i|we)\s+(?:treat|manage|handle|give|do|perform)\s+(?P<c>[^,.;?!]+)", re.I)
_NOT_THE_ASK = {"meds", "med", "medication", "medications", "drugs", "drug", "recommendations", "options", "help",
                "info", "information", "guidance", "some", "any", "the", "an", "a", "for", "with", "this", "that",
                "patient", "casualty", "him", "her", "them", "it", "to", "do", "give", "treat", "treatment", "management",
                "we", "have", "can", "use", "there", "and", "is", "are", "my", "his", "our", "something", "anything",
                "now", "please", "asap", "stat", "dose", "doses", "dosing", "dosage", "amount", "much", "many",
                "what", "whats", "what's", "carry", "carries", "stock", "got", "can", "could", "should", "would", "you", "i", "us", "need", "needs"}
# Another word for the same thing, so a passage naming the ask by its other word counts.
_SAME = {"rsi": {"rapid", "sequence", "rsi"}, "bleed": {"bleed", "hemorrhage", "haemorrhage", "hemorrhag"},
         "pain": {"pain", "analgesia", "analgesic"}, "hemorrhage": {"bleed", "hemorrhage", "haemorrhage"},
         "txa": {"txa", "tranexamic"}, "sedate": {"sedat", "agitat", "restrain"}}


def asked_for(question: str) -> set:
    """The roots of what the question asks for; empty when it asks for nothing."""
    def words(phrase):
        return {_root(w) for w in re.findall(r"[a-z]{3,}", (phrase or "").lower()) if w not in _NOT_THE_ASK
                and w not in _STOP}
    out = set()
    for m in _ASK.finditer(question or ""):
        if m.group("b") is not None:            # "what's the TXA dose for <a wound>": the thing named first
            out |= words(m.group("h")) or words(m.group("b"))
        else:
            out |= words(m.group("a") or m.group("c"))
    return out


def _same(a: str, b: str) -> bool:
    """The same word, or one a longer form of the other ("tach", "tachycardia"; "sedate", "sedation")."""
    n = min(5, len(a), len(b))
    return a == b or (n >= 4 and a[:n] == b[:n])


def about(chunk, ask: set) -> bool:
    """Whether a passage is about what was asked for: its title or text names it, or another word for it."""
    have = {_root(w) for w in re.findall(r"[a-z]{3,}", f"{chunk.title} {chunk.text}".lower())}
    return any(_same(x, h) for a in ask for x in {a} | _SAME.get(a, set()) for h in have)


def select(chunks: list, question: str, names_drugs=lambda t: [], keep: int = 4) -> list:
    """The passages shown: the best `keep` of tidy(); a page under the score floor only after every page over it.
    When the question asks for something, only passages about it are shown (owner, 2026-12-14)."""
    ask = asked_for(question)
    if ask:
        chunks = [c for c in chunks if about(c, ask)]
    over = tidy([c for c in chunks if not getattr(c, "under_floor", False)], question, names_drugs)
    under = tidy([c for c in chunks if getattr(c, "under_floor", False)], question, names_drugs)
    seen = {(c.title, c.page) for c in over}
    return (over + [c for c in under if (c.title, c.page) not in seen])[:keep]


HEADING = re.compile(r"^((?:[A-Z][A-Z/&'\-]+[ ,]*){1,6})")


def _root(w: str) -> str:
    """A whole word without an -s, -es, -ed or -ing ending: "burned" is "burn", "medications" is not "medical"."""
    for end in ("ing", "es", "ed", "s"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[: -len(end)]
    return w


# Irregular forms a medic says, read as the word a guideline names (owner, search piece a, 2026-12-18)
_IRREGULAR = {"frozen": "freeze", "froze": "freeze", "bitten": "bite", "stung": "sting", "burnt": "burn",
              "broken": "break", "broke": "break", "swollen": "swell", "fallen": "fall", "drank": "drink",
              "drunk": "drink", "struck": "strike", "eaten": "eat", "caught": "catch", "torn": "tear",
              "thrown": "throw", "blown": "blow", "hung": "hang", "bled": "bleed", "worn": "wear"}
_STEM_ENDS = ("ations", "ation", "ions", "ion", "ings", "ing", "ies", "es", "ed", "s", "ate", "e")


def stem(word: str) -> str:
    """A word's stem: its irregular form read as the plain word, then one ending off ("freezing", "freeze" and
    "frozen" are "freez"; "sedation" and "sedate" are "sedat"). "medical" is not "medic" ("medications")."""
    w = _IRREGULAR.get(word.lower(), word.lower())
    for end in _STEM_ENDS:
        if w.endswith(end) and len(w) - len(end) >= 4:
            w = w[: -len(end)]
            break
    return w.rstrip("e") if len(w) > 4 else w


def _stems(text: str) -> set:
    return {_root(w) for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in _STOP}


def fits_topic(chunk, question: str, common: set, names_drugs=lambda t: []) -> bool:
    """A page under the score floor matches the question's topic (owner, 2026-12-14): its guideline's title or
    its own heading names a word of the question that is not common in the index, and it is a treatment
    passage. A word that only appears in the text is not enough."""
    text = clean(chunk.text)
    if kind(text, names_drugs) != TREATMENT:
        return False
    words = {w for w in re.findall(r"[a-z]{4,}", normalize_question(question)) if w not in _STOP and w not in common}
    head = HEADING.match(text)
    # Its own heading: in capitals at the start of the text, or the section the pack records (owner, 2026-12-16:
    # WMS headings are in title case, "Passive Cooling", "Ultraviolet Keratitis (aka Snow Blindness)").
    named = _stems(chunk.title) | _stems(head.group(1) if head else "")
    asked = {_root(w) for w in words}
    section = _stems(getattr(chunk, "section", "") or "")       # a Reference pack's own section (v6_lane.section_of)
    # Word stems (owner, search piece a, 2026-12-18): "frozen" names "Freezing Cold Injuries"
    stemmed = {stem(w) for w in words} & {stem(w) for w in re.findall(r"[a-z]{4,}", f"{chunk.title} "
                                                                   f"{head.group(1) if head else ''}".lower())}
    return bool(asked & named) or bool(stemmed) or any(_same(a, s) for a in asked for s in section)

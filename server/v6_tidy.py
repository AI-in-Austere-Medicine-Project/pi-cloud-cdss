"""v6 beta: the findings as the medic reads them (owner, first beta session, 2026-12-14; visual, v6-beta).

Before the screen is built, the retrieved passages are tidied:
  - split words are repaired ("pro- vides" -> "provides"; "vacuum- assisted" -> "vacuum-assisted";
    "partial- or" stays), and footnote numbers stuck to punctuation are dropped ("available;2" ->
    "available;"), with the page header "Guideline Only/Not a Substitute for Clinical Judgment 4";
  - overlapping passages of one guideline are merged into one;
  - title and contributor pages are dropped;
  - each passage is trimmed to whole sentences (a cut-off start or end is dropped);
  - the most relevant passage comes first.
Nothing is added: every word left was in a passage. Numbers are only ever removed.
"""
from __future__ import annotations

import dataclasses
import functools
import re

FRONT_MATTER = re.compile(r"\bContributors\b|\bFirst Publication Date\b|\bPublication Date:|\bSupersedes:|"
                          r"\bSUMMARY OF CHANGES\b", re.I)
HEADER = re.compile(r"Guideline Only/Not a Substitute for Clinical Judgment\s*\d*\s*", re.I)
SPLIT = re.compile(r"\b([A-Za-z]+)-\s+([a-z]+)\b")
FOOTNOTE = re.compile(r"(?<=[a-z\)])([.;,:])\d{1,2}(?=\s|$)")
CONJ = {"and", "or", "to", "nor", "versus", "vs"}
SENT_END = re.compile(r"[.!?][\"')\]]?(?=\s+[\"'(\[]?[A-Z])")
TREAT_Q = re.compile(r"\b(?:treat\w*|give|giving|manag\w*|options?|drugs?|medications?|meds|therap\w*|"
                     r"what (?:do|can|should) (?:i|we)|how do (?:i|we))\b", re.I)
TREAT_P = re.compile(r"\b(?:management|treatment|therapy|give|administer|consider|recommend\w*|suggest)\b", re.I)
_STOP = {"what", "with", "have", "this", "that", "patient", "give", "about", "does", "should", "could", "there",
         "they", "them", "from", "into", "when", "which", "where", "treat", "treatment", "options", "need",
         "some", "badly", "severe", "manage", "management", "guideline", "guidelines", "recommendations"}


@functools.lru_cache(maxsize=1)
def _words() -> frozenset:
    try:
        with open("/usr/share/dict/words") as f:
            return frozenset(w.strip().lower() for w in f)
    except OSError:
        return frozenset()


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


def clean(text: str) -> str:
    t = HEADER.sub(" ", text or "")
    t = re.sub(r"\s+", " ", t).strip()
    t = SPLIT.sub(_join, t)
    return FOOTNOTE.sub(r"\1", t)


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


def _relevance(chunk, question: str, names_drugs) -> tuple:
    q = {w[:6] for w in re.findall(r"[a-z]{4,}", question.lower()) if w not in _STOP}
    low = chunk.text.lower()
    overlap = sum(1 for w in q if w in low)
    if not TREAT_Q.search(question):
        return (0, 0, overlap, chunk.score)
    # a treatment question: a passage that names drugs first, then one with more treatment words
    return (min(len(set(names_drugs(chunk.text))), 3), len(TREAT_P.findall(chunk.text)), overlap, chunk.score)


def tidy(chunks: list, question: str = "", names_drugs=lambda t: []) -> list:
    cleaned = [dataclasses.replace(c, text=clean(c.text)) for c in chunks]
    kept = []
    for c in merge(cleaned):
        if FRONT_MATTER.search(c.text):
            continue                                       # a title or contributor page
        t = whole_sentences(c.text)
        if t:
            kept.append(dataclasses.replace(c, text=t))
    return sorted(kept, key=lambda c: _relevance(c, question, names_drugs), reverse=True)

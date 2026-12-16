"""Drug discovery, a step of every pack build (owner, 2026-12-16).

Each drug-like word in a pack's served passages that the number check's vocabulary does not know is listed, and
the build fails if a word beside a dose unit is unknown. The vocabulary is the check's (Pocket's names,
drug_lexicon.json, fluids and blood) with v6_drug_names_extra.json, the drugs found by this step and added by
name only: a drug that Pocket does not carry is named with its use only. A word beside a dose that is not a drug
is recorded, with why, in v6_drug_words_reviewed.json; a build never decides that by itself.

    drug_like(word)          a drug's shape: a pharmacological stem, or a word beside a dose
    discover(passages)       {"drug_like": {...}, "unknown_beside_dose": {...}}
    check(passages)          raises DrugsUnknown when a word beside a dose is unknown
"""
from __future__ import annotations

import collections
import functools
import json
import pathlib
import re

import v6_bench_check as bc

HERE = pathlib.Path(__file__).resolve().parent
REVIEWED = HERE / "v6_drug_words_reviewed.json"

# The stems of drug names (USAN and INN stems, the common ones): a word with one is drug-like.
STEMS = re.compile(
    r"(?:^(?:cef|ceph(?!al))\w*|cillin|mycin|micin|cycline|floxacin|penem|bactam|azole|conazole|vir|olol|pril|sartan|dipine|"
    r"statin|prazole|tidine|caine|azepam|zolam|barbital|fentanil|orphine|orphan|profen|fenac|coxib|sone|olone|"
    r"asone|terol|tropium|afil|parin|xaban|gatran|teplase|plase|mab|setron|triptan|peridol|apine|oxetine|"
    r"triptyline|pramine|curium|curonium|dronate|gliptin|formin|lukast|semide|thiazide|ketamine|etomidate|"
    r"fol|oxone|exone|amide|dazole|vudine|quine|quinine|prost|tocin|pressin|lipressin|glycerin|sulfa\w*|"
    r"antivenom|antitoxin|immune globulin|vaccine|toxoid)$", re.I)
ROUTES = {"iv", "io", "im", "po", "sq", "sc", "subq", "sl", "pr", "in", "inh", "neb", "et", "ett", "prn", "bid", "tid",
          "qid", "qd", "qhs", "hs", "stat", "ivp", "ivpb", "cri", "max", "kg", "min", "hr", "hrs", "mcg", "mg", "ml",
          "tbsa", "ebv", "map", "sbp", "gcs", "picc", "ett", "ngt", "ogt"}
SKIP = {"of", "per", "in", "and", "or", "to", "the", "a", "an", "by", "with", "for", "at", "as", "is", "be", "then",
        "up", "than", "every", "each", "over", "dose", "doses", "maximum", "total", "initial"}
WORD = re.compile(r"[A-Za-z][A-Za-z0-9'\-]*[A-Za-z0-9]")
UNIT_POWER = re.compile(r"(?i:kg|ml|dl|l|h|hr|d|min|g)-1")      # WMS writes mg·kg-1 for mg/kg
BOUNDARY = re.compile(r"(?:[.;:!?](?=\s)|\n|•|▪|○|\|)")


class DrugsUnknown(RuntimeError):
    """A word beside a dose unit is unknown: the build fails."""

    def __init__(self, words: dict):
        self.words = words
        super().__init__("unknown beside a dose: " + ", ".join(sorted(words)))


@functools.lru_cache(maxsize=1)
def reviewed() -> dict:
    return json.loads(REVIEWED.read_text())["not_drugs"]


@functools.lru_cache(maxsize=1)
def _dictionary() -> frozenset:
    try:
        with open("/usr/share/dict/words") as f:
            return frozenset(w.strip().lower() for w in f)
    except OSError:
        return frozenset()


def plain_word(word: str) -> bool:
    """An English word, with its usual endings, or one made of English words joined by hyphens."""
    d = _dictionary()
    w = word.lower().strip("'-")

    def one(x):
        return any(y in d for y in (x, x[:-1] if x.endswith("s") else "", x[:-2] if x.endswith("es") else "",
                                    x[:-2] if x.endswith("ed") else "", x[:-1] if x.endswith("ed") else "",
                                    x[:-3] if x.endswith("ing") else "", x[:-3] + "e" if x.endswith("ing") else "",
                                    x[:-2] if x.endswith("ly") else "") if y)
    parts = [p for p in w.split("-") if p]
    return bool(parts) and all(one(p) or p.isdigit() for p in parts)


def known(word: str) -> bool:
    return bool(bc.drugs_named(word))


def _served(passages):
    for p in passages:
        p = p if isinstance(p, dict) else p.__dict__
        if p.get("scope", "in") == "in":
            yield p


def _neighbours(text: str):
    """(word, dose, context) for each dose amount with no known drug or fluid name beside it."""
    nb, rs = bc.modules().nb, bc.modules().rs
    t = rs.prepare_input(text)
    for m in nb._dose_matches(t):
        before = BOUNDARY.split(t[max(0, m.start() - 60):m.start()])[-1]
        after = re.split(r"[,)\]]", BOUNDARY.split(t[m.end():m.end() + 30])[0])[0]
        if bc.drugs_named(before + " " + after):
            continue
        bw = [w for w in WORD.findall(before) if w.lower() not in SKIP][-1:]
        aw = [w for w in WORD.findall(after) if w.lower() not in SKIP][:1]
        ctx = re.sub(r"\s+", " ", f"{before}[{m.group(0)}]{after}").strip()
        for w in bw + aw:
            yield w, m.group(0), ctx


def glued(word: str) -> str | None:
    """A known drug read with one footnote letter glued to it ("ciprofloxacina"), or a letter of the word
    before ("cAcetazolamide"): the drug's name, else None. The check does not see the drug in such a word."""
    tries = []
    if re.search(r"[a-z][a-h]$", word):                       # a footnote letter after the name
        tries.append(word[:-1])
    if re.match(r"[a-z][A-Z][a-z]", word):                    # the last letter of the word before
        tries.append(word[1:])
    for w in tries:
        if len(w) >= 5 and known(w):
            return w
    return None


def unknown(word: str) -> bool:
    w = word.lower()
    footnoted = len(w) >= 5 and re.search(r"[a-z][a-h]$", w) and plain_word(w[:-1])   # "watere": water, note e
    return not (len(w) < 3 or w in ROUTES or w in reviewed() or known(word) or plain_word(word) or footnoted
                or glued(word) or UNIT_POWER.fullmatch(w) or re.fullmatch(r"[\d\-]+", w))


def discover(passages) -> dict:
    """Drug-like words the vocabulary does not know, and unknown words beside a dose, each with its count and
    the first place it is found."""
    like, beside, stuck = collections.OrderedDict(), collections.OrderedDict(), collections.OrderedDict()

    def add(into, w, where):
        k = w.lower()
        if k not in into:
            into[k] = {"word": w, "count": 0, "first": where}
        into[k]["count"] += 1

    for p in _served(passages):
        where = {"guideline": p["guideline"], "page": p["page_start"]}
        for w in set(WORD.findall(p["text"])):
            if len(w) >= 6 and not known(w) and glued(w):
                add(stuck, w, {**where, "drug": glued(w)})
            elif len(w) >= 6 and STEMS.search(w) and not known(w) and w.lower() not in reviewed():
                add(like, w, where)
        for w, dose, ctx in _neighbours(p["text"]):
            if unknown(w):
                add(beside, w, {**where, "text": ctx})
                add(like, w, where)
    return {"drug_like": dict(sorted(like.items())), "unknown_beside_dose": dict(sorted(beside.items())),
            "glued_letter": dict(sorted(stuck.items()))}


def report(found: dict, title: str) -> str:
    L = [f"# Drug discovery: {title}", "",
         f"Drug-like words not in the vocabulary: {len(found['drug_like'])}. "
         f"Unknown words beside a dose: {len(found['unknown_beside_dose'])} (the build fails if any).", "",
         "## Unknown beside a dose", ""]
    for k, v in found["unknown_beside_dose"].items():
        f = v["first"]
        L.append(f"- **{v['word']}** ({v['count']}): {f['guideline']} p.{f['page']}: {f['text']}")
    L += ["", "## A known drug with a letter glued to it (the check does not see the drug)", ""]
    for k, v in found.get("glued_letter", {}).items():
        L.append(f"- {v['word']} = {v['first']['drug']} ({v['count']}): {v['first']['guideline']} p.{v['first']['page']}")
    L += ["", "## Drug-like, not in the vocabulary", ""]
    for k, v in found["drug_like"].items():
        L.append(f"- {v['word']} ({v['count']}): {v['first']['guideline']} p.{v['first']['page']}")
    return "\n".join(L) + "\n"


def check(passages, out_dir: pathlib.Path | None = None, title: str = "") -> dict:
    """discover(), written beside the build when out_dir is given; DrugsUnknown when a word beside a dose is
    unknown."""
    found = discover(passages)
    if out_dir is not None:
        (out_dir / "drug_discovery.json").write_text(json.dumps(found, indent=1))
        (out_dir / "drug_discovery.md").write_text(report(found, title or out_dir.name))
    if found["unknown_beside_dose"]:
        raise DrugsUnknown(found["unknown_beside_dose"])
    return found

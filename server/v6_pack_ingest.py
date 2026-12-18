"""The pack ingest, V6_PLAN.md section 17.4: read pages, drop front and back matter, cut at section headings, keep
tables as tables, tag each passage, index the ones in scope, report. Built beside the current library, never over it.

The pure steps (strip_running, headings_from_toc, blocks, cut, scope_of) work on Line records so they are tested
without a PDF; read_pdf turns a PDF into Lines and tables with pdfplumber.
"""
from __future__ import annotations

import collections
import dataclasses
import datetime
import hashlib
import json
import pathlib
import re
import statistics

import v6_packs as vp

TIER = re.compile(r"^[\W_]*(minimum|better|best|better\s*/\s*best)\s*:", re.I)   # PFC tiers (owner, 2026-12-15)
TIER_LEAST = 200      # a tier starts its own passage once the one before holds this much
LIMIT = 1100          # characters a passage may hold before it is cut at a line boundary (v5.1 cut at ~900)


@dataclasses.dataclass
class Line:
    page: int
    text: str
    size: float = 11.0
    bold: bool = False
    top: float = 0.0
    table: list | None = None        # a table: rows of cells, set on the one Line that stands for it
    font: str = ""                   # the font most of its characters are set in (journal packs only)


@dataclasses.dataclass
class Passage:
    pack: str
    guideline: str
    cpg_id: str
    version: str
    file: str
    section: str
    page_start: int
    page_end: int
    kind: str                        # text | table
    text: str
    scope: str = "in"                # in | out:expectant | out:higher_role | held:icu_order_set
    why: str = ""
    grades: list = dataclasses.field(default_factory=list)   # [{grade, recommendation}] (finding 63)

    @property
    def id(self) -> str:
        h = hashlib.sha1(f"{self.file}|{self.page_start}|{self.section}|{self.text}".encode()).hexdigest()[:16]
        return f"{self.pack}-{h}"


# ── 3. running headers and footers ─────────────────────────────────────────────────────────────────────────────

def _shape(t: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", t)).strip().lower()


def strip_running(lines: list, share: float = 0.4) -> tuple:
    """Lines that repeat (digits aside) on `share` or more of the pages are running headers or footers: dropped."""
    pages = {ln.page for ln in lines}
    if len(pages) < 3:
        return lines, []
    seen = collections.Counter(s for s in {(ln.page, _shape(ln.text)) for ln in lines if ln.table is None})
    on = collections.Counter(s for _, s in seen)
    running = {s for s, n in on.items() if n >= max(3, share * len(pages)) and len(s) < 120}
    keep = [ln for ln in lines if ln.table is not None or _shape(ln.text) not in running]
    return keep, sorted(running)


# ── 4. headings, and front and back matter ─────────────────────────────────────────────────────────────────────

LEADER = re.compile(r"^(.*?\S)\s*\.{4,}\s*\d*\s*$")
PLAIN_TOC = re.compile(r"^(.{3,80}?)\s+(\d{1,3})$")
CONT = re.compile(r"\s*\(cont\.?\)\s*$", re.I)


def norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def headings_from_toc(lines: list) -> list:
    """The table of contents' entries, in order: [(heading, top level)]. A top-level entry is in capitals."""
    out = []
    for ln in lines:
        m = LEADER.match(ln.text)
        if m:
            h = m.group(1).strip()
            out.append((h, h.upper() == h and any(c.isalpha() for c in h)))
    if len(out) >= 3:
        return out
    # Contents without leaders ("SEIZURE 48"): ten or more lines in capitals with a page number, in order, in the
    # first ten pages (SMOG).
    alt = [(m.group(1).strip(), int(m.group(2)), ln) for ln in lines if ln.page <= 10 and ln.table is None
           for m in [PLAIN_TOC.match(ln.text.strip())] if m and capitals(m.group(1))]
    nums = [n for _, n, _ in alt]
    if len(alt) >= 10 and sum(b >= a for a, b in zip(nums, nums[1:])) >= 0.9 * (len(nums) - 1):
        for _, _, ln in alt:
            ln.toc = True
        return [(h, True) for h, _, _ in alt]
    return []                                     # one dotted line is not a table of contents


# Sections that are not clinical guidance: dropped at load, each with its reason (section 17.4 step 4).
DROP = [
    (r"^references?$|^bibliography$|^works cited$", "references"),
    (r"performance improvement|\bpi\b monitoring", "performance improvement monitoring"),
    (r"off[- ]label", "the off-label uses notice"),
    (r"telemedicine\s*/\s*teleconsultation|^appendix [a-z]+ telemedicine", "the teleconsultation appendix"),
    (r"abbreviations|acronyms", "abbreviations"),
    (r"class viii", "a supply list"),
    (r"summary of (changes|updates)|^rapid updates", "the summary of changes"),
    (r"^contributors$|^table of contents$", "front matter"),
    (r"editors? note|are found at the following website|approval page", "front matter"),
]


def drop_reason(heading: str) -> str:
    n = norm(heading)
    for pat, why in DROP:
        if re.search(pat, n):
            return why
    return ""


def key(t: str) -> str:
    """A heading's key: letters and digits only, so "E X E C U T I V E  S U M M A R Y" is "executivesummary"."""
    return re.sub(r"[^a-z0-9]", "", t.lower())


def spaced(t: str) -> bool:
    """Letter-spaced, as "E X E C U T I V E  S U M M A R Y"."""
    toks = t.split()
    return len(toks) >= 5 and sum(len(x) == 1 for x in toks) >= 0.8 * len(toks)


def despace(t: str) -> str:
    """"E X E C U T I V E  S U M M A R Y" -> "EXECUTIVE SUMMARY" (two spaces or more part the words)."""
    if not spaced(t):
        return t.strip()
    words = re.split(r"\s{2,}", t.strip())
    return " ".join(w.replace(" ", "") for w in words) if len(words) > 1 else t.replace(" ", "")


CONNECTOR = re.compile(r"(\b(and|or|of|for|the|in|with|to)|[&/,:(-])$", re.I)


def capitals(t: str) -> bool:
    letters = [c for c in t if c.isalpha()]
    return len(letters) >= 4 and all(c.isupper() for c in letters)


def heading_like(ln: Line, body: float) -> bool:
    """Set like a heading: short, starting with a capital (not a bullet), bold or larger, and not a sentence."""
    t = ln.text.strip()
    words = len(despace(t).split()) if spaced(t) else len(t.split())
    return bool(ln.table is None and t and len(t) <= 140 and (t[0].isupper() or re.match(r"\d{1,2}\.\s+[A-Z]", t)) and (ln.bold or ln.size >= body + 1.5)
                and not t.endswith((",", ";")) and words <= 16)


def body_size(lines: list) -> float:
    sizes = collections.Counter(round(ln.size) for ln in lines if ln.table is None and len(ln.text) > 40)
    return float(sizes.most_common(1)[0][0]) if sizes else 11.0


@dataclasses.dataclass
class Section:
    path: str
    lines: list
    dropped: str = ""
    joinable: bool = False         # its heading may run on to the next line
    exact: bool = False            # its heading is the contents' own wording


def sections(lines: list) -> tuple:
    """The guideline cut at its headings. A heading is a line the table of contents names (letter-spaced or wrapped
    over two lines), or a bold line in capitals set like one (an appendix the contents skip, a subheading). Before
    the first heading the contents name, everything is front matter. A section DROP names is dropped, with the
    subsections under it. Returns (kept sections, dropped [(what, pages, reason)])."""
    toc_entries = headings_from_toc(lines)
    toc_lines = {id(ln) for ln in lines if LEADER.match(ln.text) or getattr(ln, "toc", False)} if toc_entries \
        else set()
    toc = {key(h): (h, t) for h, t in toc_entries}
    body = body_size(lines)
    last_toc_page = max((ln.page for ln in lines if id(ln) in toc_lines), default=0)

    def match(t, size=0.0):
        """(TOC heading, top level, exact) or None."""
        k = key(CONT.sub("", t))
        if k in toc:
            return (*toc[k], True)
        if len(k) >= 20:
            for tk, v in toc.items():
                if tk.startswith(k[:20]):
                    return (*v, False)
        if size >= TITLE_SIZE:                  # a page title that starts with a contents heading (owner, 2026-12-15):
            named = [tk for tk in toc if len(tk) >= 5 and k.startswith(tk)]   # "MIDAZOLAM (Trade Name: Versed)"
            if named:
                return (*toc[max(named, key=len)], True)
        return None

    out, dropped, front = [], [], []
    cur, top_path, seen_top, started = None, "", set(), False
    prev = None
    for ln in lines:
        if id(ln) in toc_lines:
            continue
        if not started and toc_entries and ln.page < last_toc_page:
            front.append(ln)
            continue
        m = match(ln.text, ln.size) if heading_like(ln, body) and toc_entries else None
        if toc_entries:
            own = heading_like(ln, body) and capitals(ln.text) and started
        else:                                       # no contents: larger lines are sections, short bold ones under
            own = heading_like(ln, body) and (ln.size >= body + 2 or (ln.bold and len(ln.text.split()) <= 8
                                                                      and not ln.text.rstrip().endswith(".")))
        if cur is not None and prev is cur and own and m is None and not key(ln.text).startswith("appendix") \
                and not cur.lines and (cur.joinable or CONNECTOR.search(cur.path) or
                                       re.match(r"(and|or|of|&)\b", ln.text.strip(), re.I)):
            if not cur.exact:                                     # a heading wrapped over two lines
                cur.path = cur.path + " " + despace(ln.text)
            cur.joinable = False
            prev = cur
            continue
        if (m or own) and cur is not None and CONT.search(ln.text) and \
                key(CONT.sub("", ln.text)) == key(top_path):
            prev = None                                    # "SEIZURE (cont.)": the same section goes on
            continue
        if m or own:
            h = m[0] if m is not None and m[2] else despace(ln.text)
            top = (m is not None and m[1]) or key(h).startswith("appendix") or (m is None and spaced(ln.text)) \
                or (not toc_entries and ln.size >= body + 2) or bool(drop_reason(h))
            if top and key(h) in seen_top:
                top = False                                     # a repeated heading inside an appendix
            if top:
                seen_top.add(key(h))
                top_path, path = h, h
                why = drop_reason(h)
            else:
                path = f"{top_path} > {h}" if top_path else h
                why = drop_reason(h) or (drop_reason(top_path) if top_path else "")
            cur = Section(path, [], why)
            cur.joinable = m is not None and not m[2]
            cur.exact = m is not None and m[2]
            out.append(cur)
            started = True
            prev = cur
            continue
        prev = None
        if cur is None:
            front.append(ln)
        else:
            cur.lines.append(ln)
    if front:
        dropped.append(("front matter", sorted({ln.page for ln in front}), "before the first section"))
    kept = []
    for s_ in out:
        if s_.dropped:
            dropped.append((s_.path, sorted({ln.page for ln in s_.lines}), s_.dropped))
        elif s_.lines:
            kept.append(s_)
    if not out:                                      # no heading found: one section per page, reported
        by = collections.defaultdict(list)
        for ln in front:
            by[ln.page].append(ln)
        kept = [Section(f"page {p}", ls) for p, ls in sorted(by.items())]
        dropped = [("(no headings found: cut by page)", sorted(by), "")]
    return kept, dropped


# ── 5 and 6. passages, and tables as tables ────────────────────────────────────────────────────────────────────

def contents_table(rows: list) -> bool:
    """A table of contents set as a table: most rows end in a page number."""
    rows = [[c for c in r if (c or "").strip()] for r in rows]
    rows = [r for r in rows if r]
    return len(rows) >= 5 and sum(bool(re.fullmatch(r"\d{1,3}", r[-1].strip())) for r in rows) >= 0.7 * len(rows)


TITLE_SIZE = 18.0
BRANCH = re.compile(r"^\s*(yes|no)\s*[:.]?\s*$", re.I)


def table_lines(rows: list, page: int, top: float, whole_page: bool = False) -> list:
    """The Lines a table found on a page stands for (owner, 2026-12-15). A layout table, a box holding the page
    (its first row one cell, most rows one cell), is read as text: its first row is the page's title, its one-cell
    rows are lines, and only runs of rows with two or more cells stay a table. A grid table stays one table.
    Merged-cell spans (None) are dropped in a layout table's rows; an empty cell ("") is always kept, so no value
    moves into another column. A column empty in every row is dropped."""
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if not rows:
        return []
    filled = [[c for c in r if c is not None and c.strip()] for r in rows]
    first = filled[0][0].strip().split() if len(filled[0]) == 1 else []
    titled = bool(first) and len(re.sub(r"[^A-Za-z]", "", first[0])) >= 4 and capitals(first[0])
    branches = any(len(f) == 1 and BRANCH.match(f[0]) for f in filled)     # a YES/NO flowchart stays a table
    if not (titled and not branches and (whole_page or 2 * sum(len(f) <= 1 for f in filled) >= len(rows))):
        width = max(len(r) for r in rows)
        cols = [j for j in range(width) if any(j < len(r) and (r[j] or "").strip() for r in rows)]
        return [Line(page, "[table]", top=top, table=[[(r[j] if j < len(r) else "") or "" for j in cols] for r in rows])]
    out, group = [], []

    def add(ln):
        ln.top = top + 0.01 * len(out)          # in the table's own order, at its place on the page
        out.append(ln)

    def flush():
        if group:
            add(Line(page, "[table]", table=list(group)))
            group.clear()
    for i, (r, f) in enumerate(zip(rows, filled)):
        if len(f) >= 2:
            cells = []
            for c in (c for c in r if c is not None):
                if not (c.strip() == "" and cells and cells[-1].strip() == ""):   # a run of empty cells is one
                    cells.append(c)
            group.append(cells)
            continue
        flush()
        for k, t in enumerate(x for x in (re.sub(r"[ \t]+", " ", y).strip() for y in f[0].split("\n")) if x):
            title = i == 0 and k == 0
            add(Line(page, t, TITLE_SIZE if title else 11.0, title))
    flush()
    return out


def table_text(rows: list) -> list:
    """A table as rows of "| a | b |", with the header repeated on each piece that is over the limit."""
    def row(r):
        return "| " + " | ".join(re.sub(r"\s+", " ", c or "").strip() for c in r) + " |"
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if not rows:
        return []
    head, rest = row(rows[0]), [row(r) for r in rows[1:]]
    pieces, cur = [], [head]
    for r in rest:
        if len("\n".join(cur + [r])) > LIMIT and len(cur) > 1:
            pieces.append("\n".join(cur))
            cur = [head]
        cur.append(r)
    pieces.append("\n".join(cur))
    return pieces


# ── finding 59 (owner, 2026-12-16): words split at a line end, and footnote letters glued to a drug name ──────
def _known(word: str) -> bool:
    import v6_bench_check as bc
    return any(n.lower() == word.lower() for n in bc.drugs_named(word))


def _word(word: str) -> bool:
    import v6_drug_discovery as dd
    return dd.plain_word(word) or _known(word)


def _line_end(m: re.Match) -> str:
    """A word split at a line end: rejoined when the whole is a word or a drug ("doxy-" "cycline"); otherwise the
    hyphen is the word's own ("life-" "threatening")."""
    a, b = m.group(1), m.group(2)
    return a + b if _word(a + b) or not (_word(a) and _word(b)) else f"{a}-{b}"


FOOTNOTE_AFTER = re.compile(r"\b([A-Za-z][a-z]{3,})([a-h])\b")           # "ciprofloxacina", "Ertapenemb"
LETTER_BEFORE = re.compile(r"\b([a-z])([A-Z][a-z]{3,})\b")               # "cAcetazolamide"
LETTER_APART = re.compile(r"\b([a-z]) ([a-z]{4,})\b")                    # "n aloxone" in letter-spaced text


def mend(text: str) -> str:
    """A footnote letter glued to a drug's name comes off, and a letter split from one goes back on. Only when the
    word as read is not a drug and the mended word is."""
    def after(m):
        w = m.group(0)
        return m.group(1) if not _known(w) and _known(m.group(1)) else w

    def before(m):
        w = m.group(0)
        return m.group(2) if not _known(w) and _known(m.group(2)) else w

    def apart(m):
        return m.group(1) + m.group(2) if _known(m.group(1) + m.group(2)) and not _known(m.group(2)) else m.group(0)
    return LETTER_APART.sub(apart, LETTER_BEFORE.sub(before, FOOTNOTE_AFTER.sub(after, text)))


# ── ruling 1c (owner, 2026-12-18): footnote letters, run-in headings and bullets, cleaned at ingest ──────────────
# Code now speaks a passage's sentences word for word, so a sentence must read as one: "Collapsea" is "Collapse",
# a run-in heading ends before its text, and a bullet item ends before the next.
FOOTNOTE_WORD = re.compile(r"\b([A-Za-z][a-z]{3,})([a-h])((?:,[a-h])*)\b(?!-)")   # "Collapsea", "Seizuresa", "Comaa"
GENUS = re.compile(r"[A-Z][a-z]+(?:us|a|ella|um|ia|es|is)")
FOOTNOTE_MARK = re.compile(r"(?<=[a-z][.,;:])([a-h](?:,[a-h])*)(?=\s|$)")     # "is variable.a,b It ..."
BULLET_GLYPH = re.compile(r"^\s*[\uf0a7\uf0b7•▪■◦●]\s*")
_SMALL = {"a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "if", "is", "at", "by", "with", "from", "as"}


def _real(word: str) -> bool:
    """A word of today's English, a plain word with its endings, or a drug."""
    import v6_tidy
    return v6_tidy.is_real_word(word) or _word(word)


def _footnote(m: re.Match) -> str:
    """"Collapsea" -> "Collapse": the letter comes off when the word as read is not a word and without it is.
    Letters after a comma ("outputa,b") are always footnotes. A species name is kept ("Streptococcus pneumoniae",
    "Salmonella enterica"): a lower-case word after a capitalised one, or a word ending in "ae"."""
    w, base = m.group(0), m.group(1)
    whole = m.group(1) + m.group(2)
    before = m.string[:m.start()].rstrip().split(" ")[-1] if m.start() else ""
    species = whole.endswith("ae") or (whole[:1].islower() and GENUS.fullmatch(before or "") is not None)
    if m.group(3) and _real(base):
        return base
    if not species and not _real(whole) and _real(base):
        return base
    return w


def run_in_heading(line: str, nxt: str = "") -> bool:
    """A heading in title case on its own line, before its text ("Prevent Rewarming if Refreezing Is Possible").
    A heading in capitals is the section's own and is read as one already. Not a heading: a line with a period or
    a colon, one that ends on "for", "of" or "the", one that starts with a number or a sign, or one before a line
    that is not a sentence (a table's header row)."""
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", line)
    if not 2 <= len(words) <= 10 or re.search(r"[.:;!?,)]", line) or not re.match(r"\s*[A-Z]", line):
        return False
    if words[-1].lower() in _SMALL:
        return False
    big = [w for w in words if w.lower() not in _SMALL]
    if not (len(big) >= 2 and all(w[:1].isupper() and not w.isupper() for w in big)):
        return False
    return not nxt or (re.match(r"\s*[A-Z]", nxt) is not None and len(nxt.split()) >= 6)


def clean_lines(lines: list) -> list:
    """The passage's lines with footnote letters off words, a period after a run-in heading, and each bullet
    item ended with a period before the next item (a bullet glyph is not kept)."""
    out = []
    for i, line in enumerate(lines):
        t = FOOTNOTE_MARK.sub("", FOOTNOTE_WORD.sub(_footnote, line))
        bullet = bool(BULLET_GLYPH.match(t))
        t = BULLET_GLYPH.sub("", t)
        if bullet and out and re.search(r"[A-Za-z0-9)]$", out[-1]):
            out[-1] += "."                                  # the item before ends where this one starts
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if not bullet and nxt and run_in_heading(t, nxt) and not run_in_heading(nxt):
            t += "."
        out.append(t)
    return out


# ── evidence grades (owner, finding 63, 2026-12-16) ───────────────────────────────────────────────────────────
# A guideline's evidence-grade line ("Grade: Strong recommendation, low-quality evidence.", "Recommendation grade:
# 1C.") comes out of the passage's text and is attached to its recommendation, the sentence before it, as a tag.
# The tag is shown as a small label beside the passage; it is never spoken and never counted as a sentence.

_GRADE_LABEL = re.compile(r"[ \t]*\bG?rade:(?:\s*\bG?rade:)*[ \t]*")
_QUALITY = r"(?:high|moderate|low|very[\s-]+low)"
_GRADE_PHRASE = re.compile(
    rf"[ \t]*\(\s*(?P<ps>strong|weak)\s+recommend\w*,?\s+(?P<pq>{_QUALITY})[\s-]+quality(?:\s+evide\w*)?\s*\)"
    rf"|\b(?P<s>[Ss]trong|[Ww]eak)\s+recommend\w*,?\s+(?P<q>{_QUALITY})[\s-]+quality(?:\s+evide\w*)?\.?"
    r"|[ \t]*\((?P<pk>Recommendation|Evidence)\s+grade:\s*(?P<pc>[12I][ABC]|Expert opinion)\s*\)"
    r"|\b(?P<k>Recommendation|Evidence)\s+grade:\s*(?P<c>[12I][ABC]|Expert opinion)\b\.?", re.I)
_GRADE_REACH = 40          # how far before a grade's words its "Grade:" label may stand (a PDF column can cut in)


def _recommendation(before: str) -> str:
    """The last sentence of the text before a grade: the recommendation it grades."""
    b = before.rstrip()
    cut = max((m.end() for m in re.finditer(r"[.!?]\s+", b)), default=0)
    return b[cut:].strip()


def grade_tags(text: str) -> tuple:
    """(text without its evidence-grade lines, [{"grade", "recommendation"}]). Text with no grade is unchanged."""
    tags, spans, prev = [], [], 0
    for m in _GRADE_PHRASE.finditer(text):
        kind, code = m.group("k") or m.group("pk"), m.group("c") or m.group("pc")
        if code:
            code = code[0].replace("I", "1") + code[1:] if len(code) == 2 else code[:1].upper() + code[1:].lower()
            grade = f"{kind.capitalize()} grade: {code}"
        else:
            q = re.sub(r"[\s-]+", " ", (m.group("q") or m.group("pq")).lower())
            grade = f"{(m.group('s') or m.group('ps')).capitalize()} recommendation, {q}-quality evidence"
        labels = [x for x in _GRADE_LABEL.finditer(text, max(prev, m.start() - _GRADE_REACH), m.start())]
        start = labels[-1].start() if labels else m.start()
        if labels:
            spans.append(labels[-1].span())     # the label comes off; any words cut in after it stay
        spans.append((m.start(), m.end()))
        tags.append({"grade": grade, "recommendation": _recommendation(text[prev:start])})
        prev = m.end()
    if not tags:
        return text, []
    out, at = [], 0
    for a, b in spans:
        out.append(text[at:a])
        at = b
    out.append(text[at:])
    t = re.sub(r"[ \t]+\n", "\n", "".join(out))
    return re.sub(r"\n\s*\n", "\n", t).strip(), tags


def passages(sec: Section) -> list:
    """[(kind, text, page_start, page_end)]: text cut at line boundaries under LIMIT, each table on its own."""
    out, buf = [], []

    def flush():
        if buf:
            t = mend(re.sub(r"([A-Za-z]+)-\n([a-z]+)", _line_end, "\n".join(clean_lines([x.text for x in buf])))
                     .strip())
            if t:
                out.append(("text", t, buf[0].page, buf[-1].page))
            buf.clear()
    for ln in sec.lines:
        if ln.table is not None:
            flush()
            if contents_table(ln.table):
                continue
            for piece in table_text(ln.table):
                out.append(("table", mend(piece), ln.page, ln.page))
            continue
        if buf and TIER.match(ln.text) and len("\n".join(x.text for x in buf)) >= TIER_LEAST:
            flush()                             # each tier its own passage; the goal stays with the first
        if buf and len("\n".join(x.text for x in buf)) + len(ln.text) > LIMIT:
            cut = max((i for i, x in enumerate(buf) if x.text.rstrip().endswith((".", ":"))
                       and not re.search(r"grade:\s*$", x.text, re.I)), default=len(buf) - 1)
            while cut > 0 and buf[cut].text.rstrip().endswith("-"):
                cut -= 1                                # never inside a word split at the line end (finding 59)
            head, rest = buf[: cut + 1], buf[cut + 1:]
            buf[:] = head
            flush()
            buf.extend(rest)
        buf.append(ln)
    flush()
    return out


# ── 7. scope at load (section 17.7) ────────────────────────────────────────────────────────────────────────────

HIGHER_ROLE_GUIDELINES = {"ID20", "ID38", "ID68", "ID71", "ID76", "ID30"}   # surgical throughout (section 17.7)
HIGHER_ROLE = re.compile(r"\b(operative (technique|management|approach)|surgical (technique|management|approach|"
                         r"procedure)|intraoperative|laparotomy|thoracotomy technique|craniectomy|craniotomy|"
                         r"splenectomy|vascular (repair|shunt)|damage control surgery|neurosurg)", re.I)
EXPECTANT = re.compile(r"\bexpectant\b.*\b(comfort|palliat)|\b(comfort|palliat)\w*\b.*\bexpectant\b|"
                       r"\bend[- ]of[- ]life\b|\bpalliative care\b", re.I | re.S)
ORDER_SET = re.compile(r"\border sets?\b|\badmission orders\b|\bstanding orders?\b", re.I)   # headings only (owner)
VETERINARY = re.compile(r"\bMWD\b|\bK9\b|\bcanine\b|working dog", re.I)
BLANK_FORM = re.compile(r"review and approval page|standing order sheet|request card|casualty care \(?tccc\)? card|"
                        r"\bdd form \d+", re.I)


def blank_form(page_text: str) -> bool:
    """A blank form page (an approval page, an order sheet, a casualty card): left out at load (owner, 2026-12-14)."""
    return bool(BLANK_FORM.search(page_text[:300]))


def scope_of(cpg_id: str, section: str, text: str) -> tuple:
    """(scope, why) for one passage."""
    if VETERINARY.search(section):
        return "out:veterinary", "military working dog care"
    if EXPECTANT.search(section) or EXPECTANT.search(text):
        return "out:expectant", "comfort care for expectant casualties"
    if ORDER_SET.search(section):
        return "held:icu_order_set", "an intensive-care order set, for the owner's ruling"
    if cpg_id in HIGHER_ROLE_GUIDELINES:
        return "out:higher_role", "a surgical guideline for a higher role"
    if HIGHER_ROLE.search(section):
        return "out:higher_role", "surgical text for a higher role"
    return "in", ""


# ── reading a PDF ──────────────────────────────────────────────────────────────────────────────────────────────

# ── image pages read with macOS's own text recognition (owner, 2026-12-15: the named page only) ─────────────────

READ_IMAGE = {   # file -> {page: what it is}. Each page's text was checked by eye against its image before it is listed.
    "US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf":
        {53: "Adult bradyarrhythmia (ALS 2020), image only; checked against the page image 2026-12-15"},
}
READER = pathlib.Path(__file__).resolve().parent / "tools" / "v6_read_image.swift"
MISREAD = [(re.compile(r"\bSpO,(?=\s)"), "SpO2"),                       # a subscript 2 read as a comma
           (re.compile(r"(?<![A-Za-z])[ßB](?=-adrenergic)"), "β"),
           (re.compile(r"\b(type|class|grade|stage|phase) Il\b", re.I), r"\1 II")]
NOT_TEXT = re.compile(r"^\s*(\d{1,3}|copyright\b.*|american red cross|training services)\s*$", re.I)


def image_lines(rows: list, page: int, height: float) -> list:
    """Recognised lines ({text, x0, x1, top, bottom}, as fractions of the page) as Lines in reading order: each box
    (lines under one another at the same left edge) read whole, boxes in the order they start down the page.
    Page numbers and the copyright line are dropped; the known misreads are put right."""
    blocks = []
    for r in sorted(rows, key=lambda r: (r["top"], r["x0"])):
        t = r["text"].strip()
        if not t or NOT_TEXT.match(t):
            continue
        for a, b in MISREAD:
            t = a.sub(b, t)
        near = [b for b in blocks if abs(b[-1]["x0"] - r["x0"]) <= 0.07 and -0.012 <= r["top"] - b[-1]["bottom"] <= 0.035
                and not BRANCH.match(b[-1]["text"])]       # a YES / NO label stays on its own until it is placed
        r = dict(r, text=t)
        if near and not BRANCH.match(t):
            min(near, key=lambda b: abs(b[-1]["x0"] - r["x0"])).append(r)
        else:
            blocks.append([r])
    for lab in [b for b in blocks if len(b) == 1 and BRANCH.match(b[0]["text"])]:   # YES / NO: with its box
        mid = (lab[0]["x0"] + lab[0]["x1"]) / 2
        under = [b for b in blocks if b is not lab and b[0]["x0"] <= mid <= max(r["x1"] for r in b)
                 and 0 <= b[0]["top"] - lab[0]["bottom"] <= 0.06]
        if under:
            box = min(under, key=lambda b: b[0]["top"])
            box[0] = dict(box[0], text=f"{lab[0]['text'].strip().rstrip(':.').upper()}: {box[0]['text']}")
            blocks.remove(lab)
    out = []
    for b in sorted(blocks, key=lambda b: (round(b[0]["top"], 2), b[0]["x0"])):
        for r in b:
            title = (r["bottom"] - r["top"]) * height / 0.75 >= TITLE_SIZE    # only the page's title is a heading
            out.append(Line(page, r["text"], TITLE_SIZE + 2 if title else 11.0, title, top=r["top"] * height))
    return out


def read_image(path, page: int) -> list:
    """One page read from its image, on this Mac (nothing is sent anywhere)."""
    import json as _json
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-r", "200", "-png", str(path), f"{d}/p"],
                       check=True)
        png = next(pathlib.Path(d).glob("p*.png"))
        got = subprocess.run(["swift", str(READER), str(png)], check=True, capture_output=True, text=True).stdout
    return _json.loads(got)


def gutter(chars, width: float):
    """The x of the gap between two columns of text, or None (owner, 2026-12-15: the WMS guidelines are
    two-column journal articles; read across, their lines interleaved). The gap is in the middle fifth of the
    page, crossed by almost no characters (a title may cross it), with a quarter or more of the text each side."""
    if len(chars) < 200:
        return None
    w = int(width) + 1
    cover = [0] * w
    for c in chars:
        for x in range(max(0, int(c["x0"])), min(w - 1, int(c["x1"])) + 1):
            cover[x] += 1
    least = max(3, 0.01 * len(chars))
    lo, hi = int(width * 0.4), int(width * 0.6)
    run, best = [], []
    for x in range(lo, hi + 1):
        if cover[x] <= least:
            run.append(x)
            if len(run) > len(best):
                best = list(run)
        else:
            run = []
    if len(best) < 4:
        return None
    g = best[len(best) // 2]
    left = sum(1 for c in chars if c["x1"] <= g)
    right = sum(1 for c in chars if c["x0"] >= g)
    if min(left, right) < 0.25 * len(chars):
        return None
    return float(g)


TWO_COLUMN_PACKS = {"wms"}       # journal articles; JTS and SMOG pages are read as before


# ── mixed columns (owner, 2026-12-17) ─────────────────────────────────────────────────────────────────────────
# A page whose two columns were read into one text: lines that jump the same wide gap. Any pack: a JTS equipment
# list set in two columns, figure captions side by side, or a WMS page whose gutter was missed or misplaced (the
# left column's line ends read into the right: "Strong recommendaes, or tion"). Such a page is read again one
# column at a time; a page one gutter does not part (a table of three columns) is left out, and listed.
MIXED_GAP = 9.0          # points between two characters of one line: wider than any word space in these PDFs
MIXED_ALIGN = 12.0       # lines whose gaps are this close jump the same gutter
MIXED_LINES = 4          # this many lines, or more, make a page mixed
_MARKER = re.compile(r"^(?:\(?[ivxlcdm]{1,5}[.)]|\(?[a-zA-Z][.)]|\(?\d{1,3}[.)]|[•▪■◦\uf0a7–-])$", re.I)
_BULLET = re.compile(r"^\s*(?:\uf0a7|•|▪|■|–|-|\d{1,2}[.)]|[a-zA-Z][.)]|\([a-zA-Z0-9]\))\s")


def _in_boxes(ln: dict, boxes) -> bool:
    mid, xm = (ln["top"] + ln["bottom"]) / 2, (ln["x0"] + ln["x1"]) / 2
    return any(b[1] <= mid <= b[3] and b[0] <= xm <= b[2] for b in boxes)


def _gaps(ln: dict) -> list:
    """Where the text resumes after every gap of MIXED_GAP or more inside a line (a column's text starts flush,
    where its line ends do not), with three characters or more to its left. The gap after a lone bullet or list
    letter is its item's indent, not a gutter."""
    return [r for _, r in _gap_pairs(ln)]


def _gap_pairs(ln: dict) -> list:
    """(where the text stops, where it resumes) for each gap _gaps reads."""
    ch = sorted((c for c in ln["chars"] if (c.get("text") or "a").strip()), key=lambda c: c["x0"])
    out = []
    for i in range(3, len(ch) - 1):
        if ch[i]["x0"] - ch[i - 1]["x1"] < MIXED_GAP:
            continue
        if ch[i - 1]["x0"] - ch[i - 2]["x1"] > 1.5 or ch[i - 1]["text"].startswith("(cid:"):
            continue                                     # a lone bullet or list letter before the gap: its indent
        j = i - 1
        while j > 0 and ch[j]["x0"] - ch[j - 1]["x1"] <= 1.5:
            j -= 1
        if _MARKER.match("".join(c["text"] for c in ch[j:i])):
            continue                                     # "ii." or "(a)" before the gap: a list item's indent
        out.append((ch[i - 1]["x1"], ch[i]["x0"]))
    return out


def _spans(ln: dict, x: float) -> bool:
    """The line jumps a gap of MIXED_GAP or more that holds x."""
    ch = sorted((c for c in ln["chars"] if (c.get("text") or "a").strip()), key=lambda c: c["x0"])
    return any(ch[i - 1]["x1"] <= x <= ch[i]["x0"] and ch[i]["x0"] - ch[i - 1]["x1"] >= MIXED_GAP
               for i in range(1, len(ch)))


def mixed_gutter(lines: list, boxes=()):
    """The x of the gutter MIXED_LINES or more lines jump, or None: the page's columns were read as one text.
    It stands just left of where the right column's text starts."""
    xs = [x for ln in lines if not _in_boxes(ln, boxes) for x in _gaps(ln)]
    best = []
    for x in xs:
        near = [y for y in xs if abs(y - x) <= MIXED_ALIGN]
        if len(near) > len(best):
            best = near
    return min(best) - 1.0 if len(best) >= MIXED_LINES else None


def table_across(lines: list, x: float, boxes=()) -> bool:
    """Short cells either side of the gap and no list markers: a table (a term and its definition, WMS
    abbreviations and certifications; rows of data), which is right read across, row by row. Two columns of
    text fill their width; two columns of a list carry its markers."""
    spanning = [ln for ln in lines if not _in_boxes(ln, boxes) and _spans(ln, x)]
    if not spanning:
        return False
    margin = min(ln["x0"] for ln in lines)
    fill = [max((c["x1"] for c in ln["chars"] if c["x1"] <= x), default=margin) - margin for ln in spanning]
    bullets = sum(bool(_BULLET.match(" ".join(w) + " ")) for ln in spanning
                  for w in (_words_of(ln, 0, x), _words_of(ln, x, 1e9)) if w)
    return statistics.median(fill) < 0.5 * (x - margin) and bullets < 0.25 * len(spanning)


def misplaced(lines: list, x: float, g: float, boxes=()) -> bool:
    """A page split at gutter g whose lines still jump a gap at x, near the page's middle: the split was misplaced
    when those lines start or stop at g, cut there (the left column's line ends read into the right: "Strong recommendaes, or
    tion"). Otherwise they are a table inside one column, read row by row as tables are."""
    spanning = [ln for ln in lines if not _in_boxes(ln, boxes) and _spans(ln, x)]
    cut = sum(1 for ln in spanning if abs(ln["x0"] - g) < 6 or abs(ln["x1"] - g) < 6)
    return bool(spanning) and cut >= 0.5 * len(spanning)


def table_crosses(lines: list, x: float, boxes=()) -> bool:
    """The lines that jump the gutter share a second gap: rows of a table that crosses it (JTS "Good | Better |
    Best"; a list in each half of a table). One gutter does not part such a page."""
    spanning = [ln for ln in lines if not _in_boxes(ln, boxes) and _spans(ln, x)]
    other = [r for ln in spanning for left, r in _gap_pairs(ln) if not left <= x <= r]
    return any(sum(1 for h in other if abs(h - g) <= MIXED_ALIGN) >= MIXED_LINES for g in other)


def _words_of(ln: dict, x0: float, x1: float) -> list:
    """The words of a line between x0 and x1 (its text split where the characters are)."""
    out, cur, last = [], "", None
    for c in sorted(ln["chars"], key=lambda c: c["x0"]):
        if not (x0 <= (c["x0"] + c["x1"]) / 2 < x1):
            continue
        t = c.get("text") or ""
        if not t.strip() or (last is not None and c["x0"] - last > 1.5):
            if cur:
                out.append(cur)
            cur = t.strip()
        else:
            cur += t
        last = c["x1"]
    return out + ([cur] if cur else [])


def read_columns(p, x: float, tol: dict, boxes=()) -> tuple:
    """(lines, raw lines, place): the page read again, top to bottom in blocks. A block of lines that cross the
    gutter whole (a title, a full-width paragraph) is read across; a block of lines that jump it, or stand on one
    side, is read one column, then the other. Each line's top becomes its place in that order (at or below the
    page's height, so never inside a table's box); place(top, right) gives a table's."""
    across = sorted((ln for ln in p.extract_text_lines(return_chars=True, **tol) if not _in_boxes(ln, boxes)),
                    key=lambda ln: ln["top"])

    def split(ln):              # a running header or footer is read whole, as on every other page
        if ln["top"] < 0.07 * float(p.height) or ln["bottom"] > 0.93 * float(p.height):
            return False
        return _spans(ln, x) or ln["x1"] <= x + 2 or ln["x0"] >= x - 2
    blocks = []
    for ln in across:
        if blocks and blocks[-1][0] == split(ln):
            blocks[-1][1].append(ln)
        else:
            blocks.append((split(ln), [ln]))
    out, raw, spans, at = [], [], [], float(p.height)
    W, H = float(p.width), float(p.height)
    for is_split, group in blocks:
        t, b = max(0.0, min(ln["top"] for ln in group) - 0.5), min(H, max(ln["bottom"] for ln in group) + 0.5)
        h = b - t
        if not is_split:
            parts = [(group, at)]
            spans.append((t, b, at, at))
            at += h + 1
        else:
            got = []
            for x0, x1, base in ((0.0, x, at), (x, W, at + h + 1)):
                got.append(([ln for ln in p.within_bbox((x0, t, x1, b)).extract_text_lines(return_chars=True, **tol)
                             if not _in_boxes(ln, boxes)], base))
            parts = got
            spans.append((t, b, at, at + h + 1))
            at += 2 * h + 2
        for lines, base in parts:
            for ln in lines:
                raw.append(ln)
                out.append({**ln, "top": base + ln["top"] - t, "bottom": base + ln["bottom"] - t})

    def place(top: float, right: bool = False) -> float:
        for t, b, left_at, right_at in spans:
            if t <= top <= b:
                return (right_at if right else left_at) + top - t
        return top
    return out, raw, place


def bold_font(fontname: str, journal: bool = False) -> bool:
    """A bold font. A journal's fonts may be named with a .B or .BI ending, not "Bold" (owner, 2026-12-16: the
    older WMS layout's headings); JTS and SMOG are read as before."""
    if "Bold" in fontname:
        return True
    return journal and bool(re.search(r"\.B(?:I)?$", fontname))


def journal_headings(lines: list) -> list:
    """The older WMS journal layout sets its headings at body size, in capitals, in a font of their own
    ("PREHOSPITAL ASSESSMENT AND TREATMENT"): such a line is a heading, read as bold. Capitals in the body font
    (an abbreviation, a table) are not."""
    fonts = collections.Counter(ln.font for ln in lines if ln.table is None and len(ln.text) > 40)
    if not fonts:
        return lines
    body_font = fonts.most_common(1)[0][0]
    body = body_size(lines)
    return [dataclasses.replace(ln, bold=True) if (ln.table is None and ln.font and ln.font != body_font
                                                   and not ln.bold and capitals(ln.text) and abs(ln.size - body) < 0.6
                                                   and len(ln.text.split()) <= 10) else ln
            for ln in lines]


# A list marker set lower (or higher) than the text it marks (owner, 2026-12-18): SMOG's sub-bullet "o" is set in
# Courier New beside Arial text, 4.26 points below it; more than the 3 points that make one line, so it was read as a
# line of its own, after its text ("Active Seizure Administer Midazolam ... or o 10 mg IM"), or dropped. A lone
# marker whose text starts within reach to its right, a line's height or less off, is moved onto that line.
MARKERS = set("o•▪■◦○●·–-*➢►✓")
MARKER_REACH = 30.0


def _marker(t: str) -> bool:
    return t in MARKERS or "\ue000" <= t <= "\uf8ff"


def snap_markers(chars: list, tol: float = 3.0) -> int:
    """Move each lone list marker onto the line of the text it marks, in place; the count moved."""
    import bisect
    ink = sorted((c for c in chars if c["text"].strip()), key=lambda c: c["top"])
    tops = [c["top"] for c in ink]
    moved = 0
    for c in ink:
        if len(c["text"]) != 1 or not _marker(c["text"]):
            continue
        h = c["bottom"] - c["top"]
        near = ink[bisect.bisect_left(tops, c["top"] - h):bisect.bisect_right(tops, c["top"] + h)]
        over = [d for d in near if d is not c and d["top"] < c["bottom"] and c["top"] < d["bottom"]]
        if any(d["x0"] - c["x1"] < 2 and c["x0"] - d["x1"] < 2 and abs(d["top"] - c["top"]) <= 0.5 * h for d in over):
            continue                                    # touching other ink: a letter of a word, not a marker
        right = [d for d in over if 0 <= d["x0"] - c["x1"] <= MARKER_REACH]
        if not right:
            continue
        d = min(right, key=lambda d: (round(abs(d["top"] - c["top"]), 1), d["x0"]))   # its own line, not the next
        delta = d["top"] - c["top"]
        if abs(delta) <= tol or abs(delta) > 0.5 * h:
            continue
        if any(abs(e["top"] - c["top"]) <= tol and c["x1"] <= e["x0"] < d["x0"] for e in over):
            continue                                    # text on its own line beside it: it is in place
        c["top"] += delta; c["bottom"] += delta; c["doctop"] += delta
        c["y0"] -= delta; c["y1"] -= delta
        moved += 1
    return moved


def read_pdf(path, columns: bool = False, report: dict | None = None) -> tuple:
    """(lines, pages, pages without text). Each table found on a page becomes one Line holding its rows, at its
    place; the words inside it are not also read as text. `report`, when given, gets the pages whose columns
    were read as one text (owner, 2026-12-17): "columns_read" (read again, one column at a time), "left_out"
    (one gutter does not part them: left out) and "tables_across" (a term | definition table, right read across)."""
    import pdfplumber
    lines, empty, forms, images = [], [], [], []
    mixed = {"columns_read": [], "left_out": [], "tables_across": [], "markers_moved": []}
    if report is not None:
        report.update(mixed)
        mixed = report
    with pdfplumber.open(str(path)) as pdf:
        n = len(pdf.pages)
        for i, p in enumerate(pdf.pages, 1):
            if snap_markers(p.chars):
                mixed["markers_moved"].append(i)
            try:
                tables = [t for t in p.find_tables() if len(t.rows) >= 2 and len(t.rows[0].cells) >= 2]
            except Exception:
                tables = []
            boxes = [t.bbox for t in tables]
            g = gutter(p.chars, float(p.width)) if columns else None
            # Journal type is set tight: at pdfplumber's default spacing its words run together
            # ("every15to30min"), and a drug or a number inside them is not read. 1 point apart is a space.
            tol = {"x_tolerance": 1.0} if columns else {}
            if g is None:
                got = p.extract_text_lines(return_chars=True, **tol)
            else:                                   # one column, then the other: the right column sorts after
                got = p.crop((0, 0, g, p.height)).extract_text_lines(return_chars=True, **tol)
                for ln in p.crop((g, 0, p.width, p.height)).extract_text_lines(return_chars=True, **tol):
                    got.append({**ln, "top": ln["top"] + float(p.height), "bottom": ln["bottom"] + float(p.height)})
            if blank_form(" ".join(ln["text"] for ln in got[:6])):
                forms.append(i)
                continue
            if sum(len(ln["text"].split()) for ln in got) <= 5 and not tables:
                if i in READ_IMAGE.get(pathlib.Path(path).name, {}):
                    lines += image_lines(read_image(path, i), i, float(p.height))
                    images.append(i)
                    continue
                empty.append(i)                     # an image page: no text layer, not read
                continue
            place = None
            x = mixed_gutter(got, boxes)
            if x is not None and g is not None and not (0.35 * float(p.width) <= x <= 0.65 * float(p.width)
                                                        and misplaced(got, x, g, boxes)):
                x = None                            # a table inside one column of a page split right
            if x is not None:
                if g is None and table_across(got, x, boxes):   # read across, and right so
                    mixed["tables_across"].append(i)
                elif table_crosses(got, x, boxes):
                    mixed["left_out"].append(i)      # one gutter does not part it: its passages are left out
                    continue
                else:
                    got, _, place = read_columns(p, x, tol, boxes)
                    mixed["columns_read"].append(i)
            page_lines = []
            for j, ln in enumerate(got):
                mid = (ln["top"] + ln["bottom"]) / 2
                xm = (ln["x0"] + ln["x1"]) / 2
                title = j < 3 and max(c["size"] for c in ln["chars"]) >= 18     # a page title inside a layout box
                if not title and any(b[1] <= mid <= b[3] and b[0] <= xm <= b[2] for b in boxes):
                    continue
                ch = ln["chars"]
                font = collections.Counter(c["fontname"].split("+", 1)[-1] for c in ch).most_common(1)[0][0] \
                    if columns else ""
                page_lines.append(Line(i, ln["text"], round(max(c["size"] for c in ch), 1),
                                       sum(bold_font(c["fontname"], columns) for c in ch) > len(ch) / 2, ln["top"],
                                       font=font))
            kept = {key(ln.text) for ln in page_lines}
            for t in tables:
                rows = t.extract()
                if rows and sum(1 for r in rows for c in r if (c or "").strip()) >= 4:
                    b = t.bbox                  # a page title inside the box comes first (owner, 2026-12-15)
                    inside = [ln.top for ln in page_lines if ln.size >= TITLE_SIZE and b[1] <= ln.top <= b[3]]
                    whole = (b[3] - b[1]) >= 0.6 * float(p.height) and (b[2] - b[0]) >= 0.6 * float(p.width)
                    if place is not None:       # a page read by column: the table at its place in that order
                        b = (b[0], place(b[1], b[0] >= x), b[2], b[3])
                    got = table_lines(rows, i, b[1], whole_page=whole)
                    if got and got[0].table is None and inside:     # read as layout: after the page's title
                        got = table_lines(rows, i, max(inside) + 1, whole_page=whole)
                    if got and got[0].table is None and got[0].size >= TITLE_SIZE and key(got[0].text) in kept:
                        got = got[1:]           # the title is already read as the page's own line
                    page_lines += got
            lines += sorted(page_lines, key=lambda x: x.top)
    return lines, n, empty, forms, images


# ── the build ──────────────────────────────────────────────────────────────────────────────────────────────────

def ingest(row: dict, pdf_path, pack: str) -> tuple:
    """One guideline: (passages, report lines)."""
    mixed = {}
    lines, n, empty, forms, images = read_pdf(pdf_path, columns=pack in TWO_COLUMN_PACKS, report=mixed)
    lines, running = strip_running(lines)
    if pack in TWO_COLUMN_PACKS:
        lines = journal_headings(lines)
    kept, dropped = sections(lines)
    out = []
    for s in kept:
        for kind, text, a, b in passages(s):
            if len(text) < 40 and kind == "text":
                continue
            text, grades = grade_tags(text)             # finding 63: a grade is a tag, not a sentence
            sc, why = scope_of(row.get("cpg_id", ""), s.path, text)
            out.append(Passage(pack, row["title"], row.get("cpg_id", ""), row.get("listed_date", ""), row["file"],
                               s.path, a, b, kind, text, sc, why, grades))
    rep = {"pages": n, "no_text": empty, "blank_forms": forms, "read_from_image": images, "running": running[:6], "dropped": dropped,
           "sections": len(kept), "passages": len(out), "tables": sum(p.kind == "table" for p in out),
           "cut_by_page": any(d[0].startswith("(no headings") for d in dropped),
           "mixed_columns_read": mixed["columns_read"], "mixed_left_out": mixed["left_out"],
           "mixed_tables_across": mixed["tables_across"], "markers_moved": mixed["markers_moved"]}
    return out, rep


def build(pack: str, build_id: str | None = None, only: list | None = None) -> pathlib.Path:
    """A new build of the pack, in its own folder. An existing folder is refused, never written over."""
    root = vp.home()
    for old in vp.v51_paths():
        if root.resolve() == old or old in root.resolve().parents:
            raise RuntimeError(f"the library home {root} is inside the v5.1 index {old}: refused")
    man = json.loads((root / "downloads.json").read_text())["rows"]
    rows = [r for r in man if r["pack"] == pack and not r["out"] and r.get("sha256")]
    if only:
        rows = [r for r in rows if r["file"] in only]
    build_id = build_id or datetime.datetime.now().strftime("%Y%m%d-%H%M")
    out_dir = root / pack / "builds" / build_id
    if out_dir.exists():
        raise FileExistsError(f"{out_dir} exists: a build never writes over another")
    out_dir.mkdir(parents=True)
    all_p, report = [], {}
    for r in rows:
        try:
            ps, rep = ingest(r, root / pack / "pdf" / r["file"], pack)
        except Exception as e:
            ps, rep = [], {"error": f"{type(e).__name__}: {e}"}
        all_p += ps
        report[r["title"]] = rep
    with (out_dir / "passages.jsonl").open("w") as f:
        for p in all_p:
            f.write(json.dumps({"id": p.id, **dataclasses.asdict(p)}) + "\n")
    import v6_drug_discovery
    # Drug discovery (owner, 2026-12-16): written beside the build; a word beside a dose that is unknown fails the
    # build here, before it has an index, so it is never served (v6_packs.latest_build).
    v6_drug_discovery.check([dataclasses.asdict(p) for p in all_p], out_dir, f"{pack} {build_id}")
    import v6_signed_check
    # Signed quotes (owner, 2026-12-18): each signed quote of this pack is found in the passages, or is a flowchart
    # quote the owner confirmed by eye; otherwise the build fails here, before it has an index.
    v6_signed_check.check([dataclasses.asdict(p) for p in all_p], pack, out_dir,
                          files=[r["file"] for r in rows] if only else None)
    label = {**vp.LABELS[pack], "version": build_id, "built": datetime.date.today().isoformat(),
             "source_list": vp.JTS_CPG_PAGE if pack == "jts" else "", "signed_by": vp.SIGNER,
             "signed": []}
    (out_dir / "pack.json").write_text(json.dumps(label, indent=1))
    (out_dir / "guidelines.json").write_text(json.dumps(
        [{k: r.get(k) for k in ("title", "cpg_id", "listed_date", "file", "url", "pdf_url", "sha256", "bytes")}
         | {"pages": report[r["title"]].get("pages"), "passages": report[r["title"]].get("passages")}
         for r in rows], indent=1))
    index(all_p, out_dir / "index")
    write_report(out_dir, all_p, report)
    return out_dir


def index(ps: list, path: pathlib.Path) -> int:
    """The passages in scope, into a new Chroma index in the build's own folder (the embedder v5.1 uses)."""
    import chromadb
    from embeddings import CpuDefaultEmbeddingFunction
    if path.exists():
        raise FileExistsError(path)
    col = chromadb.PersistentClient(path=str(path)).create_collection(
        "jts_protocols", metadata={"description": "EdgeCDSS pack", "hnsw:space": "l2"},
        embedding_function=CpuDefaultEmbeddingFunction())
    keep = [p for p in ps if p.scope == "in"]
    seen = set()
    for i in range(0, len(keep), 128):
        b = [p for p in keep[i: i + 128] if not (p.id in seen or seen.add(p.id))]
        if not b:
            continue
        col.add(ids=[p.id for p in b], documents=[f"{p.section}\n{p.text}" for p in b],
                metadatas=[index_metadata(p) for p in b])
    return col.count()


def index_metadata(p: Passage) -> dict:
    """A passage's metadata in the index; its evidence grades as JSON (finding 63), when it has any."""
    m = {"source": p.guideline, "page": p.page_start, "page_end": p.page_end, "file": p.file, "date": p.version,
         "cpg_id": p.cpg_id, "pack": p.pack, "section": p.section[:200], "kind": p.kind}
    if p.grades:
        m["grades"] = json.dumps(p.grades)
    return m


def write_report(out_dir: pathlib.Path, ps: list, report: dict) -> None:
    by = collections.Counter(p.scope for p in ps)
    L = [f"# Build report: {out_dir.parent.parent.name} {out_dir.name}", "",
         f"Guidelines {len(report)}; passages {len(ps)} (in scope {by['in']}); tables {sum(p.kind == 'table' for p in ps)}.",
         f"Scope: {dict(by)}", "", "## Per guideline", "",
         "| Guideline | Pages | Sections | Passages | Tables | No text layer | Cut by page | Error |", "|---|---|---|---|---|---|---|---|"]
    for t, r in sorted(report.items()):
        L.append(f"| {t} | {r.get('pages', '')} | {r.get('sections', '')} | {r.get('passages', '')} | "
                 f"{r.get('tables', '')} | {r.get('no_text', '') or ''} | {'yes' if r.get('cut_by_page') else ''} | "
                 f"{r.get('error', '')} |")
    L += ["", "## Dropped at load", ""]
    for t, r in sorted(report.items()):
        for what, pages, why in r.get("dropped", []):
            if why:
                L.append(f"- {t}: {what} (pp. {pages[0] if pages else ''}-{pages[-1] if pages else ''}): {why}")
    L += ["", "## Pages left out", ""]
    for t, r in sorted(report.items()):
        if r.get("blank_forms"):
            L.append(f"- {t}: blank forms, pp. {r['blank_forms']}")
        if r.get("read_from_image"):
            L.append(f"- {t}: read from the page image (checked by eye), pp. {r['read_from_image']}")
        if r.get("no_text"):
            L.append(f"- {t}: no text layer (images, not read), pp. {r['no_text']}")
        if r.get("mixed_left_out"):
            L.append(f"- {t}: columns read as one text, and one gutter does not part them (left out), "
                     f"pp. {r['mixed_left_out']}")
    L += ["", "## Mixed columns (owner, 2026-12-17)", ""]
    for t, r in sorted(report.items()):
        if r.get("mixed_columns_read"):
            L.append(f"- {t}: read again one column at a time, pp. {r['mixed_columns_read']}")
        if r.get("mixed_tables_across"):
            L.append(f"- {t}: a term and its definition, kept read across, pp. {r['mixed_tables_across']}")
    L += ["", "## List markers moved onto their line (owner, 2026-12-18)", ""]
    for t, r in sorted(report.items()):
        if r.get("markers_moved"):
            L.append(f"- {t}: pp. {r['markers_moved']}")
    for sc in ("out:expectant", "out:higher_role", "out:veterinary", "held:icu_order_set"):
        L += ["", f"## {sc}", ""]
        seen = set()
        for p in ps:
            if p.scope == sc and (p.guideline, p.section) not in seen:
                seen.add((p.guideline, p.section))
                L.append(f"- {p.guideline} | {p.section} | p.{p.page_start}")
    (out_dir / "build_report.md").write_text("\n".join(L) + "\n")


__all__ = ["Line", "Passage", "strip_running", "headings_from_toc", "sections", "passages", "table_text",
           "scope_of", "read_pdf", "ingest", "build", "index"]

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

import v6_packs as vp

LIMIT = 1100          # characters a passage may hold before it is cut at a line boundary (v5.1 cut at ~900)


@dataclasses.dataclass
class Line:
    page: int
    text: str
    size: float = 11.0
    bold: bool = False
    top: float = 0.0
    table: list | None = None        # a table: rows of cells, set on the one Line that stands for it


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

    def match(t):
        """(TOC heading, top level, exact) or None."""
        k = key(CONT.sub("", t))
        if k in toc:
            return (*toc[k], True)
        if len(k) >= 20:
            for tk, v in toc.items():
                if tk.startswith(k[:20]):
                    return (*v, False)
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
        m = match(ln.text) if heading_like(ln, body) and toc_entries else None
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


def passages(sec: Section) -> list:
    """[(kind, text, page_start, page_end)]: text cut at line boundaries under LIMIT, each table on its own."""
    out, buf = [], []

    def flush():
        if buf:
            t = re.sub(r"(\w)-\n(\w)", r"\1\2", "\n".join(x.text for x in buf)).strip()
            if t:
                out.append(("text", t, buf[0].page, buf[-1].page))
            buf.clear()
    for ln in sec.lines:
        if ln.table is not None:
            flush()
            if contents_table(ln.table):
                continue
            for piece in table_text(ln.table):
                out.append(("table", piece, ln.page, ln.page))
            continue
        if buf and len("\n".join(x.text for x in buf)) + len(ln.text) > LIMIT:
            cut = max((i for i, x in enumerate(buf) if x.text.rstrip().endswith((".", ":"))), default=len(buf) - 1)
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

def read_pdf(path) -> tuple:
    """(lines, pages, pages without text). Each table found on a page becomes one Line holding its rows, at its
    place; the words inside it are not also read as text."""
    import pdfplumber
    lines, empty, forms = [], [], []
    with pdfplumber.open(str(path)) as pdf:
        n = len(pdf.pages)
        for i, p in enumerate(pdf.pages, 1):
            try:
                tables = [t for t in p.find_tables() if len(t.rows) >= 2 and len(t.rows[0].cells) >= 2]
            except Exception:
                tables = []
            boxes = [t.bbox for t in tables]
            got = p.extract_text_lines(return_chars=True)
            if blank_form(" ".join(ln["text"] for ln in got[:6])):
                forms.append(i)
                continue
            if sum(len(ln["text"].split()) for ln in got) <= 5 and not tables:
                empty.append(i)                     # an image page: no text layer to read (no OCR)
                continue
            page_lines = []
            for j, ln in enumerate(got):
                mid = (ln["top"] + ln["bottom"]) / 2
                xm = (ln["x0"] + ln["x1"]) / 2
                title = j < 3 and max(c["size"] for c in ln["chars"]) >= 18     # a page title inside a layout box
                if not title and any(b[1] <= mid <= b[3] and b[0] <= xm <= b[2] for b in boxes):
                    continue
                ch = ln["chars"]
                page_lines.append(Line(i, ln["text"], round(max(c["size"] for c in ch), 1),
                                       sum("Bold" in c["fontname"] for c in ch) > len(ch) / 2, ln["top"]))
            for t in tables:
                rows = t.extract()
                if rows and sum(1 for r in rows for c in r if (c or "").strip()) >= 4:
                    page_lines.append(Line(i, "[table]", top=t.bbox[1], table=rows))
            lines += sorted(page_lines, key=lambda x: x.top)
    return lines, n, empty, forms


# ── the build ──────────────────────────────────────────────────────────────────────────────────────────────────

def ingest(row: dict, pdf_path, pack: str) -> tuple:
    """One guideline: (passages, report lines)."""
    lines, n, empty, forms = read_pdf(pdf_path)
    lines, running = strip_running(lines)
    kept, dropped = sections(lines)
    out = []
    for s in kept:
        for kind, text, a, b in passages(s):
            if len(text) < 40 and kind == "text":
                continue
            sc, why = scope_of(row.get("cpg_id", ""), s.path, text)
            out.append(Passage(pack, row["title"], row.get("cpg_id", ""), row.get("listed_date", ""), row["file"],
                               s.path, a, b, kind, text, sc, why))
    rep = {"pages": n, "no_text": empty, "blank_forms": forms, "running": running[:6], "dropped": dropped,
           "sections": len(kept), "passages": len(out), "tables": sum(p.kind == "table" for p in out),
           "cut_by_page": any(d[0].startswith("(no headings") for d in dropped)}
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
                metadatas=[{"source": p.guideline, "page": p.page_start, "page_end": p.page_end, "file": p.file,
                            "date": p.version, "cpg_id": p.cpg_id, "pack": p.pack, "section": p.section[:200],
                            "kind": p.kind} for p in b])
    return col.count()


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
        if r.get("no_text"):
            L.append(f"- {t}: no text layer (images, not read), pp. {r['no_text']}")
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

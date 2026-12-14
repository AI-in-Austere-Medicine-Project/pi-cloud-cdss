"""Packs: one source's guidelines kept together (V6_PLAN.md section 17, owner 2026-12-14).

A pack lives outside the repository, under the library home (`~/edgecdss-library/<pack>/`):

    pdf/<file>                 the originals as downloaded (sha256 in guidelines.json)
    builds/<build>/pack.json   the label
    builds/<build>/guidelines.json
    builds/<build>/passages.jsonl
    builds/<build>/index/      the Chroma index of the passages in scope for the model lane
    builds/<build>/build_report.md

Only the JTS manifest (guidelines.json and pack.json, no guideline text) is kept in the repository, under
`packs/jts/`. WMS text never enters the repository (section 17.1).

The library in use is one setting, EDGECDSS_LIBRARY: "v51" (the default: today's index, untouched) or "packs".
"""
from __future__ import annotations

import dataclasses
import html as _html
import os
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[1]
SIGNER = "Andrew Azelton"                    # the owner, 2026-12-14

LABELS = {
    "jts": {"pack": "jts", "name": "Joint Trauma System Clinical Practice Guidelines", "label": "Protocol",
            "shown_as": "Protocol", "public": True},
    "smog": {"pack": "smog", "name": "U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines (SMOG)",
             "label": "Protocol", "shown_as": "Protocol", "public": False},   # until its release statement is ruled on
    "wms": {"pack": "wms", "name": "Wilderness Medical Society Clinical Practice Guidelines", "label": "Reference",
            "shown_as": "Reference, not protocol", "public": False},         # home beta only (owner, 2026-12-14)
}
LIBRARIES = ("v51", "packs")


def home() -> pathlib.Path:
    return pathlib.Path(os.environ.get("EDGECDSS_LIBRARY_HOME", pathlib.Path.home() / "edgecdss-library"))


def library() -> str:
    """The library in use: "v51" (default) or "packs". Anything else is refused, not guessed."""
    v = os.environ.get("EDGECDSS_LIBRARY", "v51").strip().lower()
    if v not in LIBRARIES:
        raise ValueError(f"EDGECDSS_LIBRARY must be one of {LIBRARIES}, not {v!r}")
    return v


def v51_paths() -> list:
    """The v5.1 index folders this machine uses: never written by a pack build."""
    out = [pathlib.Path.home() / "edgecdss-v6-beta" / "chromadb", REPO / "server" / "cache" / "chromadb"]
    for v in ("CHROMADB_PATH", "V6_CHROMADB"):
        if os.environ.get(v):
            out.append(pathlib.Path(os.environ[v]))
    return [p.resolve() for p in out]


def served_packs(public: bool) -> list:
    """The packs served (EDGECDSS_PACKS, comma separated). A pack not cleared for the public portal is refused there."""
    names = [p.strip().lower() for p in os.environ.get("EDGECDSS_PACKS", "jts").split(",") if p.strip()]
    for p in names:
        if p not in LABELS:
            raise ValueError(f"unknown pack {p!r}")
        if public and not LABELS[p]["public"]:
            raise ValueError(f"the {p} pack is not cleared for the public portal")
    return names


# ── The JTS download list: the CPG page's links, chosen by rule ────────────────────────────────────────────────

JTS_SITE = "https://jts.health.mil"
JTS_CPG_PAGE = JTS_SITE + "/index.cfm/CPGs/cpgs"

# Not a clinical guideline, or not human care: out (owner, 2026-12-14). Each rule carries its reason.
OUT = [
    (r"/forms/", "a form"),
    (r"(^|/)K9_|_MWD_|MWD_CPG|Military_Working_Dog", "military working dog (veterinary)"),
    (r"Infographic|_infographic", "an infographic of a guideline already in the pack"),
    (r"CPG_Index", "the index (used as the list, not loaded)"),
    (r"\.zip$", "a zip of the same files"),
    (r"Author_Guidance", "how to write a CPG"),
    (r"Development_Process", "how CPGs are made"),
    (r"(^|/)frame_", "resilience training series"),
    (r"(^|/)iCOVER_", "peer support training series"),
    (r"Bioethics", "an ethics primer, not a clinical guideline"),
    (r"ADVISOR", "a flyer"),
    (r"Documentation_", "record keeping, not clinical care"),
]
OWN_PACK = [(r"Standard_Medical_Operating_Guidelines|SMOG", "smog")]

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"


@dataclasses.dataclass
class Listed:
    title: str
    url: str
    listed_date: str = ""
    pack: str = "jts"
    out: str = ""                # the reason it is out; "" when it is in
    resolve: bool = False        # the link is a page holding the PDF's link, not the PDF
    file_name: str = ""

    @property
    def file(self) -> str:
        if self.file_name:
            return self.file_name
        return re.sub(r"[^A-Za-z0-9._()\-]+", "_", self.url.rsplit("/", 1)[-1])

    @property
    def cpg_id(self) -> str:
        m = re.search(r"ID[_\s]?(\d+)", self.url.rsplit("/", 1)[-1])
        return f"ID{m.group(1)}" if m else ""


def clean_title(t: str) -> str:
    """"(Acute) Coronary Syndrome" -> "Acute Coronary Syndrome": the page's bracketed sort words kept as words."""
    t = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()
    return re.sub(r"\s+", " ", t.replace("(", "").replace(")", "")).strip()


def listed(page_html: str) -> list:
    """Every guideline link on the JTS CPG page, once, with the date written after it."""
    out, seen = [], set()
    for li in re.findall(r"<li[^>]*>(.*?)</li>", page_html, re.S | re.I):
        m = re.search(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*)', li, re.S | re.I)
        if not m:
            continue
        href, text, after = m.groups()
        if not re.search(r"\.pdf$|allogy|hprc-online|health\.mil/Reference-Center", href, re.I):
            continue
        url = href if href.startswith("http") else JTS_SITE + href
        if url in seen:
            continue
        seen.add(url)
        d = re.search(rf"(\d{{1,2}}\s+(?:{MONTHS})[a-z]*\.?\s+\d{{4}}|(?:{MONTHS})[a-z]*\s+\d{{4}}|\d{{4}})",
                      re.sub(r"<[^>]+>", " ", after))
        row = Listed(clean_title(text), url, d.group(1) if d else "")
        name = url.rsplit("/", 1)[-1]
        for pat, why in OUT:
            if re.search(pat, url if pat == r"/forms/" else name, re.I):
                row.out = why
                break
        if re.search(r"^K9\b|\bcanine\b|working dog", row.title, re.I):
            row.out = "military working dog (veterinary)"
        for pat, pack in OWN_PACK:
            if re.search(pat, name, re.I):
                row.pack = pack
        if row.out:
            pass
        elif "allogy.com/web/" in url:
            row.file_name = "Tactical_Combat_Casualty_Care_Guidelines.pdf" if "Tactical Combat" in row.title else ""
            row.resolve = True                  # a web book: its "Download Guidelines" PDF is found at download time
        elif not row.out and not name.lower().endswith(".pdf"):
            row.out = "not a PDF on the linked page (reported, not guessed)"
        out.append(row)
    return out


def book_pdf(page_html: str) -> str:
    """The "Download Guidelines" PDF on an Allogy web book page ("" when there is none)."""
    m = re.search(r'href="(https://learning-media\.allogy\.com[^"]*/api/v1/pdf/[^"]+/contents)"', page_html)
    return m.group(1) if m else ""

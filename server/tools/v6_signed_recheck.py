"""Re-check every signed quote against the new versions of its guideline (V6_PLAN.md section 17.6, owner 2026-12-14).

For each signed line with a quote (the v6 cards, the junctional and needle-decompression cards) and each step of
Pocket's signed procedures, the quote is found in the version it was signed against (today's library) and in the
new version (the packs). Each comes out as: unchanged; same words, page changed; words changed (with the nearest
page and the words that differ); or not found. No signed content is changed: this only reads and reports.

    python3 server/tools/v6_signed_recheck.py [--old DIR] [--out FILE]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

# A citation's guideline -> (file in today's library, file in the new pack). The keys are matched in order.
SOURCES = [
    (r"\bSMOG\b", "SMOG_CY24_REVISION_FINAL.pdf",
     "smog/US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf"),
    (r"Tactical Combat Casualty Care \(TCCC\) Guidelines", "Tactical_Combat_Casualty_Care_Guidelines.pdf",
     "jts/Tactical_Combat_Casualty_Care_Guidelines.pdf"),
    (r"ID39|Airway Management in Trauma", "Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf",
     "jts/Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf"),
    (r"Prolonged Casualty Care Guidelines|ID91", "Prolonged_Casualty_Care_Guidelines_21_Dec_2021_ID91.pdf",
     "jts/Prolonged_Casualty_Care_Guidelines_21_Dec_2021_ID91v1.1.pdf"),
    (r"Damage Control Resuscitation PFC|Prolonged Field Care \(01 Oct|ID73", "Damage_Control_Resuscitation_PFC_01_Oct_2018_ID73.pdf",
     "jts/Damage_Control_Resuscitation_PFC_01_Oct_2018_ID73.pdf"),
    (r"Damage Control Resuscitation|ID18", "Damage_Control_Resuscitation_12_Jul_2019_ID18.pdf",
     "jts/Damage_Control_Resuscitation_12_Jul_2019_ID18.pdf"),
    (r"Part ?1|Part I\b", "Chemical_Biological,_Radiological_Nuclear_Injury_Part1_Initial_Response_01_May_2018_ID69_v1.1.pdf",
     "jts/CBRN_Injury_Part1_Initial_Response_08_Apr_2026_ID69_v1.2.pdf"),
    (r"Wound Management PFC|ID62", "Wound_Management_PFC_24_Jul_2017_ID62.pdf", "jts/Wound_Management_PFC_24_Jul_2017_ID62.pdf"),
    (r"Crush Syndrome|ID58", "Crush_Syndrome_PFC_28_Dec_2016_ID58.pdf", "jts/Crush_Syndrome_PFC_28_Dec_2016_ID58.pdf"),
    (r"Negative Pressure|NPWT|ID49", "NPWT_CCATT_26_Feb_2025.pdf", "jts/NPWT_CCATT_26_Feb_2025.pdf"),
    (r"Mechanical Ventilation Basics|ID92", "Mechnical_Ventilation_Basics_09_Apr_2025_ID92.pdf",
     "jts/Mechnical_Ventilation_Basics_09_Apr_2025_ID92_v1.1.pdf"),
    (r"CBRN Injury Response Part 2", "Chemical_Biological_Radiological_Nuclear_Injury_Response_Part_2_Medical_Management_25_Mar_2022_ID69.pdf",
     "jts/CBRN_Injury_Response_Part_2_Medical_Management_25_Mar_2022_ID69.pdf"),
    (r"Drowning Management|ID64", "Drowning_Management_17_Mar_2025_ID64.pdf", "jts/Drowning_Management_17_Mar_2025_ID64_v1.1.pdf"),
    (r"Thoracic Injury|ID74", "Wartime_Thoracic_Injury_26_Dec_2018_ID74.pdf", "jts/Wartime_Thoracic_Injury_26_Dec_2018_ID74.pdf"),
]


@dataclasses.dataclass
class Quote:
    where: str          # card file and line
    line: str           # the signed line's text
    cited: str          # the citation as signed
    page: object        # the page as signed
    quote: str


def plain(t: str) -> str:
    """Ligatures (ﬁ, ﬂ) and other compatibility forms read as their letters."""
    import unicodedata
    return unicodedata.normalize("NFKC", t)


SIGNS = "<>≤≥±%"
TOKEN = r"[a-z0-9]+|[" + SIGNS + "]"


def squash(t: str) -> str:
    """Letters, digits and comparison signs, lower case: spacing, line breaks, bullets, quote marks and dashes do
    not count; "> 90" becoming "≥ 90" does (2026-12-15)."""
    # SMOG's sub-bullet is the letter "o" standing alone (owner, 2026-12-18): a bullet mark, passed over like "•".
    t = re.sub(r"(?<!\S)o(?=\s)", " ", plain(t))
    return re.sub(r"[^a-z0-9" + SIGNS + "]", "", t.lower())


def fragments(q: str) -> list:
    """A quote with "..." in it is found piece by piece."""
    return [squash(p) for p in re.split(r"\.\.\.|…", q.strip().strip('"“”')) if len(squash(p)) >= 8]


def find(q: str, pages: list):
    """The pages (1-based) that hold every piece of the quote, a piece allowed to run on to the next page."""
    fr = fragments(q)
    if not fr:
        return []
    sq = [squash(p) for p in pages]
    out = []
    for i in range(len(sq)):
        two = sq[i] + (sq[i + 1] if i + 1 < len(sq) else "")
        if all(f in two for f in fr) and any(f[:24] in sq[i] for f in fr):
            out.append(i + 1)
    return out


def nearest(q: str, pages: list) -> tuple:
    """(page, share of the quote's words found there, the quote's words not on that page)."""
    words = [w for w in re.findall(TOKEN, plain(q).lower()) if len(w) > 2 or w in SIGNS]
    if not words:
        return None, 0.0, []
    best = (None, 0.0, words)
    for i, p in enumerate(pages, 1):
        have = set(re.findall(TOKEN, plain(p).lower()))
        missing = [w for w in words if w not in have]
        share = 1 - len(missing) / len(words)
        if share > best[1]:
            best = (i, share, missing)
    return best


def verdict(q: Quote, old_pages: list, new_pages: list) -> dict:
    was = find(q.quote, old_pages) if old_pages else []
    now = find(q.quote, new_pages)
    row = {"where": q.where, "cited": q.cited, "signed_page": q.page, "quote": q.quote,
           "old_pages": was, "new_pages": now}
    if now:
        same_page = (was and now[0] == was[0]) or (not was and str(now[0]) == str(q.page))
        row["result"] = "unchanged" if same_page else "same words, page changed"
    else:
        p, share, missing = nearest(q.quote, new_pages)
        res = ("same words, set in another order (a flowchart or columns): check by eye" if share == 1.0 else
               "words changed" if share >= 0.6 else "not found")
        row.update(result=res, nearest_page=p,
                   share=round(share, 2), missing=missing[:12])
    return row


# ── collecting the signed quotes ───────────────────────────────────────────────────────────────────────────────

def card_quotes() -> list:
    out = []
    files = sorted((HERE / "v6_cards").glob("*.json")) + [HERE / "junctional_card.json", HERE / "needle_decompression_card.json"]
    for f in files:
        card = json.loads(f.read_text())

        def walk(x, path):
            if isinstance(x, dict):
                if "sources" in x and isinstance(x["sources"], list):
                    for s in x["sources"]:
                        if isinstance(s, dict) and s.get("quote"):
                            out.append(Quote(f"{f.name}{path}", x.get("text", ""), s.get("source") or s.get("citation", ""),
                                             s.get("page"), s["quote"]))
                for k, v in x.items():
                    if k != "sources":
                        walk(v, f"{path}/{k}")
            elif isinstance(x, list):
                for i, v in enumerate(x):
                    walk(v, f"{path}[{i}]")
        walk(card, "")
    return out


def procedure_quotes() -> list:
    import v6_router as vr
    pinned = vr._pinned()
    if not pinned:
        return []
    out = []
    for name, p in pinned[2].items():
        for sid, st in p.steps.items():
            out.append(Quote(f"Pocket procedure {name} step {sid}", st.text, p.source, p.page, st.text))
    return out


def pages_of(path: pathlib.Path) -> list:
    t = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path), "-"], capture_output=True, text=True).stdout
    return t.split("\f")


def source_files(cited: str, old_dir: pathlib.Path, new_dir: pathlib.Path):
    for pat, old, new in SOURCES:
        if re.search(pat, cited, re.I):
            return old_dir / old, new_dir / new
    return None, None


def main(argv=None) -> None:
    import v6_packs as vp
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--old", default=str(pathlib.Path.home() / "cdss/protocols/jts"), help="today's library PDFs")
    ap.add_argument("--out", default=str(vp.home() / "recheck.json"))
    a = ap.parse_args(argv)
    old_dir, new_dir = pathlib.Path(a.old), vp.home()
    cache, rows = {}, []
    for q in card_quotes() + procedure_quotes():
        old, new = source_files(q.cited, old_dir, new_dir)
        if new is None:
            rows.append({"where": q.where, "cited": q.cited, "quote": q.quote, "result": "source not mapped"})
            continue
        new = new.parent.parent / new.parent.name / "pdf" / new.name
        for f in (old, new):
            if f not in cache:
                cache[f] = pages_of(f) if f.exists() else []
        rows.append(verdict(q, cache[old], cache[new]) | {"old_file": old.name, "new_file": new.name})
    pathlib.Path(a.out).write_text(json.dumps(rows, indent=1))
    from collections import Counter
    print(dict(Counter(r["result"] for r in rows)), "->", a.out)


if __name__ == "__main__":
    main()

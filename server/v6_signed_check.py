"""The signed-quote check, a step of every pack build (owner, 2026-12-18).

Every signed quote (the v6 cards, the junctional and needle-decompression cards, and each step of Pocket's signed
procedures) whose guideline is in the pack being built is looked for in the build's passages, word for word
(spacing, line breaks, bullets, quote marks and dashes aside; v6_signed_recheck.find). A quote not found fails the
build before it has an index, so it is never served (v6_packs.latest_build), unless it is on the owner's list of
flowchart quotes confirmed by eye (v6_signed_flowchart_confirmed.json), for those exact words and that file.
A quote whose citation names no known guideline fails every build; so does a Pocket checkout that cannot be read.
Nothing signed is changed: this only reads and reports.
"""
from __future__ import annotations

import collections
import importlib.util
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
CONFIRMED = HERE / "v6_signed_flowchart_confirmed.json"

_spec = importlib.util.spec_from_file_location("v6_signed_recheck", HERE / "tools" / "v6_signed_recheck.py")
rc = sys.modules.get("v6_signed_recheck") or importlib.util.module_from_spec(_spec)
if "v6_signed_recheck" not in sys.modules:
    sys.modules["v6_signed_recheck"] = rc
    _spec.loader.exec_module(rc)


class SignedQuoteMissing(RuntimeError):
    pass


def confirmed() -> list:
    """The owner's list: flowchart quotes confirmed by eye, each {where, quote, file, page, confirmed_by, on}."""
    return json.loads(CONFIRMED.read_text())["confirmed"]


def source_of(cited: str):
    """(pack, file) of the guideline a citation names, or None."""
    for pat, _old, new in rc.SOURCES:
        if re.search(pat, cited, re.I):
            p = pathlib.PurePosixPath(new)
            return p.parent.name, p.name
    return None


def check(passages, pack: str, out_dir: pathlib.Path | None = None, files=None, quotes=None,
          confirmed=None) -> dict:
    """Each signed quote of this pack against the passages: rows and the missing ones, written beside the build
    when out_dir is given. SignedQuoteMissing when any is not found and not confirmed."""
    if quotes is None:
        procs = rc.procedure_quotes()
        if not procs:
            raise SignedQuoteMissing("the signed Pocket procedures cannot be read (no Pocket checkout): "
                                     "their quotes cannot be checked")
        quotes = rc.card_quotes() + procs
    ok = {(c["where"], c["quote"], c["file"]) for c in (confirmed if confirmed is not None else globals()["confirmed"]())}
    pages = collections.defaultdict(lambda: collections.defaultdict(list))
    for p in passages:
        for pg in range(p["page_start"], max(p["page_start"], p.get("page_end") or 0) + 1):
            pages[p["file"]][pg].append(p["text"])     # a passage running onto the next page is on both

    def text_of(f):
        d = pages.get(f)
        return ["\n".join(d.get(i, [])) for i in range(1, max(d) + 1)] if d else []

    rows, missing = [], []
    for q in quotes:
        src = source_of(q.cited)
        if src is None:
            missing.append({"where": q.where, "cited": q.cited, "quote": q.quote, "why": "citation names no known guideline"})
            continue
        qpack, f = src
        if qpack != pack or (files is not None and f not in files):
            continue
        found = rc.find(q.quote, text_of(f))
        row = {"where": q.where, "file": f, "signed_page": q.page, "quote": q.quote, "pages": found,
               "confirmed": not found and (q.where, q.quote, f) in ok}
        rows.append(row)
        if not found and not row["confirmed"]:
            missing.append({"where": q.where, "cited": q.cited, "quote": q.quote, "why": "not found in the passages"})
    out = {"pack": pack, "rows": rows, "missing": missing}
    if out_dir is not None:
        (out_dir / "signed_quotes.json").write_text(json.dumps(out, indent=1))
        (out_dir / "signed_quotes.md").write_text(report(out))
    if missing:
        raise SignedQuoteMissing(f"{len(missing)} signed quote(s) not found: " +
                                 "; ".join(f"{m['where']}: {m['quote'][:60]}" for m in missing))
    return out


def report(out: dict) -> str:
    rows = out["rows"]
    found = [r for r in rows if r["pages"]]
    moved = [r for r in found if str(r["signed_page"]) not in map(str, r["pages"])]
    L = [f"# Signed quotes: {out['pack']}", "",
         f"Checked {len(rows)}: found {len(found)}, confirmed flowchart quotes {sum(r['confirmed'] for r in rows)}, "
         f"missing {len(out['missing'])}. Found, but not on the signed page: {len(moved)}.", ""]
    for m in out["missing"]:
        L.append(f"- MISSING {m['where']} ({m['why']}): {m['quote']}")
    for r in moved:
        L.append(f"- Page: {r['where']} signed p.{r['signed_page']}, found p.{', '.join(map(str, r['pages']))}")
    return "\n".join(L) + "\n"

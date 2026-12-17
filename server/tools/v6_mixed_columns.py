"""Mixed columns (owner, 2026-12-17): per pack, the pages whose two columns were read into one text, as the ingest
reads them; which are read again one column at a time, which are left out (one gutter does not part them), and
which are a table of a term and its definition, right read across.

    python tools/v6_mixed_columns.py [jts smog wms] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import v6_pack_ingest as ing   # noqa: E402
import v6_packs as vp          # noqa: E402


def survey(pack: str) -> list:
    root = vp.home()
    rows = [r for r in json.loads((root / "downloads.json").read_text())["rows"]
            if r["pack"] == pack and not r["out"] and r.get("sha256")]
    out = []
    for r in rows:
        rep: dict = {}
        ing.read_pdf(root / pack / "pdf" / r["file"], columns=pack in ing.TWO_COLUMN_PACKS, report=rep)
        if any(rep.values()):
            out.append({"title": r["title"], "file": r["file"], **rep})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("packs", nargs="*", default=["jts", "smog", "wms"])
    ap.add_argument("--json")
    a = ap.parse_args()
    got = {p: survey(p) for p in a.packs}
    for p, rows in got.items():
        n = {k: sum(len(r[k]) for r in rows) for k in ("columns_read", "left_out", "tables_across")}
        print(f"{p}: {n['columns_read'] + n['left_out']} pages mixed in {len(rows)} guidelines: "
              f"{n['columns_read']} read again by column, {n['left_out']} left out; "
              f"{n['tables_across']} term tables kept read across")
        for r in rows:
            if r["left_out"]:
                print(f"  left out: {r['title']} pp. {r['left_out']}")
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps(got, indent=1))


if __name__ == "__main__":
    main()

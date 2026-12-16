"""Build a pack beside the current library, never over it (V6_PLAN.md section 17).

    python3 server/tools/v6_pack_build.py list      [--page cpgs.html]   the JTS list, chosen by rule
    python3 server/tools/v6_pack_build.py download  [--page cpgs.html]   fetch each PDF once, recording its sha256
    python3 server/tools/v6_pack_build.py build     --pack jts           read, cut, tag, index, report: a new build
    python3 server/tools/v6_pack_build.py drugs     --pack jts           drug discovery on the latest build, again

Everything is written under the library home (EDGECDSS_LIBRARY_HOME, default ~/edgecdss-library). The v5.1
index is never opened. Run it with `nice`; it does not touch the running service.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import v6_packs as vp  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (EdgeCDSS library build)"}


def fetch(url: str, timeout: float = 120, tries: int = 4) -> bytes:
    """The bytes at url. Spaces in a path are quoted; a reset or a timeout is tried again, slower each time."""
    url = urllib.parse.quote(url, safe=":/?&=%#+,;@()")
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if n == tries - 1:
                raise
            time.sleep(5 * (n + 1))


def page(path: str | None) -> str:
    return pathlib.Path(path).read_text(errors="ignore") if path else fetch(vp.JTS_CPG_PAGE).decode("utf-8", "ignore")


def download(rows: list, root: pathlib.Path, pause: float = 0.5) -> list:
    """Each guideline in, fetched once. Returns the manifest rows; a failure is a row with its error, not a guess."""
    out = []
    for r in rows:
        if r.out:
            out.append({**vp.dataclasses.asdict(r), "file": r.file, "cpg_id": r.cpg_id})
            continue
        d = root / r.pack / "pdf"
        d.mkdir(parents=True, exist_ok=True)
        row = {**vp.dataclasses.asdict(r), "file": r.file, "cpg_id": r.cpg_id}
        try:
            url = r.url
            if r.resolve:
                url = vp.book_pdf(fetch(r.url).decode("utf-8", "ignore"))
                if not url:
                    raise RuntimeError("no download link on the book page")
                row["pdf_url"] = url
            f = d / r.file
            if not f.exists():
                data = fetch(url)
                if not data.startswith(b"%PDF"):
                    raise RuntimeError("not a PDF")
                f.write_bytes(data)
                time.sleep(pause)
            data = f.read_bytes()
            row.update(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
                       fetched=datetime.date.fromtimestamp(f.stat().st_mtime).isoformat())
        except Exception as e:                                   # reported, never guessed (section 17.3)
            row["error"] = f"{type(e).__name__}: {e}"
        out.append(row)
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("step", choices=["list", "download", "build", "drugs"])
    ap.add_argument("--page", help="a saved copy of the JTS CPG page")
    ap.add_argument("--pack", default="jts")
    a = ap.parse_args(argv)
    if a.step in ("list", "download"):
        rows = vp.listed(page(a.page))
        if a.step == "list":
            for r in rows:
                print(f"{r.pack}\t{'OUT: ' + r.out if r.out else 'in'}\t{r.title}\t{r.listed_date}\t{r.file}")
            return
        man = download(rows, vp.home())
        p = vp.home() / "downloads.json"
        p.write_text(json.dumps({"listed_from": vp.JTS_CPG_PAGE, "on": datetime.date.today().isoformat(),
                                 "rows": man}, indent=1))
        got = sum(1 for m in man if m.get("sha256"))
        bad = [m for m in man if m.get("error")]
        print(f"in {sum(1 for m in man if not m['out'])}; downloaded {got}; failed {len(bad)}; manifest {p}")
        for m in bad:
            print("  FAILED", m["title"], "|", m["error"])
        return
    if a.step == "drugs":                       # drug discovery (owner, 2026-12-16), on the passages of the latest build
        import v6_drug_discovery as dd
        b = vp.latest_build(a.pack)
        if b is None:
            sys.exit(f"no build of {a.pack}")
        ps = [json.loads(x) for x in (b.parent / "passages.jsonl").open()]
        found = dd.discover(ps)
        print(dd.report(found, f"{a.pack} {b.parent.name}"))
        sys.exit(1 if found["unknown_beside_dose"] else 0)
    import v6_pack_ingest as ing                                  # the build step (section 17.4, steps 3-9)
    try:
        out = ing.build(a.pack)
    except Exception as e:
        sys.exit(f"build failed: {e}")
    print(out)


if __name__ == "__main__":
    main()

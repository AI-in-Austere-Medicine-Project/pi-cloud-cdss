"""The signed cards cite the versions the packs serve (owner, 2026-12-15): every SMOG citation is SMOG FY26 at its
FY26 page, its quote word for word there; the limb tourniquet line cites the TCCC Guidelines directly. Citations
only: no card line changes (the cards' word-for-word tests)."""
import json
import pathlib
import re
import subprocess
import unicodedata

import pytest

import v6_packs as vp

HERE = pathlib.Path(__file__).resolve().parents[1]
CARDS = sorted((HERE / "v6_cards").glob("*.json")) + [HERE / "needle_decompression_card.json"]
SMOG = vp.home() / "smog/pdf/US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf"
TCCC = vp.home() / "jts/pdf/Tactical_Combat_Casualty_Care_Guidelines.pdf"
FY26 = "U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines (SMOG) FY26, 26 Nov 2025"


def sources():
    for f in CARDS:
        card = json.loads(f.read_text())
        for sec in ("do_this", "watch", "give", "dont"):
            for i, line in enumerate(card.get(sec) or []):
                for s in line.get("sources") or []:
                    yield f.name, sec, i, line, s


def cited(s):
    return s.get("source") or s.get("citation") or ""


def squash(t):
    """Letters (case kept), digits and the comparison signs; spacing, line breaks and bullets do not count."""
    return re.sub(r"[^A-Za-z0-9<>≤≥%]", "", unicodedata.normalize("NFKC", t).replace("“", "").replace("”", ""))


def page(pdf, n):
    """The page as read whole, and each half of it: a two-column page reads one column at a time."""
    info = subprocess.run(["pdfinfo", "-f", str(n), "-l", str(n), str(pdf)], capture_output=True, text=True).stdout
    w, h = map(float, re.search(r"Page\s+%d size:\s+([\d.]+) x ([\d.]+)" % n, info).groups())
    out = []
    for crop in ([], ["-x", "0", "-y", "0", "-W", str(int(w / 2)), "-H", str(int(h))],
                 ["-x", str(int(w / 2)), "-y", "0", "-W", str(int(w / 2) + 1), "-H", str(int(h))]):
        out.append(squash(subprocess.run(["pdftotext", "-r", "72", *crop, "-f", str(n), "-l", str(n), str(pdf), "-"],
                                         capture_output=True, text=True, check=True).stdout))
    return "\n".join(out)


def test_no_card_cites_smog_cy24():
    for f in CARDS:
        assert "CY24" not in json.dumps(json.loads(f.read_text())["do_this"] + json.loads(f.read_text()).get("watch", []))


def test_every_smog_citation_is_fy26_and_names_its_page():
    smog = [(f, sec, i, s) for f, sec, i, _, s in sources() if "SMOG" in cited(s)]
    assert len(smog) == 67         # the traumatic arrest card: 14 (p.31), the choking card: 3 (p.13); 14, the adult arrest card: 13 (p.54), not breathing with a pulse: 5, the child arrest card: 18 (p.64, p.72)
    assert all(cited(s).startswith(FY26) and isinstance(s["page"], int) for *_, s in smog)


@pytest.mark.skipif(not SMOG.exists(), reason="the SMOG FY26 PDF is not on this machine")
def test_every_smog_quote_is_on_its_fy26_page_word_for_word():
    by_eye = {(c["where"], c["quote"]) for c in json.loads((HERE / "v6_signed_flowchart_confirmed.json").read_text())["confirmed"]
              if c["file"] == SMOG.name}
    for f, sec, i, _, s in sources():
        if "SMOG" not in cited(s):
            continue
        if (f"{f}/{sec}[{i}]", s["quote"]) in by_eye:
            continue                # an image page with no text layer: the owner's by-eye list (v6_signed_check)
        text = page(SMOG, s["page"])
        for frag in re.split(r"\s+[•o]\s+", s["quote"].strip().strip('"*')):
            assert squash(frag) in text, (f, sec, i, frag)


@pytest.mark.skipif(not TCCC.exists(), reason="the TCCC Guidelines PDF is not on this machine")
def test_the_limb_tourniquet_line_cites_the_tccc_guidelines_word_for_word():
    card = json.loads((HERE / "v6_cards/limb_bleeding.json").read_text())
    s = card["do_this"][0]["sources"][0]
    assert s["source"] == "Tactical Combat Casualty Care (TCCC) Guidelines, 01 May 2026" and s["page"] == 1
    assert squash(s["quote"].strip('"')) in page(TCCC, 1)

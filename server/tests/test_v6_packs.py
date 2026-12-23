"""Packs (V6_PLAN.md section 17): the format, the setting, the JTS download list (owner, 2026-12-14)."""
import pathlib

import pytest

import v6_packs as vp

PAGE = """
<li><a href="/assets/docs/cpgs/Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf" target="_blank">Airway Management in Trauma</a>, 28 Jan 2026</li>
<li><a href="/assets/docs/cpgs/Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf">Airway Management in Trauma</a>, 28 Jan 2026</li>
<li><a href="/assets/docs/cpgs/Acute_Coronary_Syndrome_14_May_2021_ID86.pdf">(Acute) Coronary Syndrome</a>, 14 May 2021</li>
<li><a href="/assets/docs/cpgs/K9_CPR_CPG_c5_14_Aug_2025_v1.1.pdf">Cardiopulmonary Resuscitation (CPR)</a>, 14 Aug 2025</li>
<li><a href="/assets/docs/cpgs/MWD_CPG_12_Dec_2018_ID16_v1.9.pdf">Military Working Dogs Clinical Management</a>, 12 Dec 2018</li>
<li><a href="/assets/docs/forms/DD_Form_1380_TCCC_Card.pdf">TCCC Casualty Card (DD1380)</a></li>
<li><a href="/assets/docs/cpgs/JTS_CPG_Author_Guidance_28_Aug_2024.pdf">JTS CPG Author Guidance</a>, 28 Aug 2024</li>
<li><a href="/assets/docs/cpgs/iCOVER_Practical_Activity_Cards_6FEB2026.pdf">iCOVER Practical Activity Cards</a></li>
<li><a href="/assets/docs/cpgs/Military_Medicine_Bioethics_CPP_19_OCT_2026.pdf">Military Medicine Bioethics Clinical Practice Primer</a>, 19 Oct 2026</li>
<li><a href="/assets/docs/cpgs/Eye_Trauma_Initial_Care_Infographic_21_Apr_2026.pdf">Eye Trauma Initial Care CPG Infographic</a></li>
<li><a href="/assets/docs/cpgs/US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf">U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines (SMOG)</a>, 26 Nov 2025.</li>
<li><a href="https://books.allogy.com/web/tenant/8/books/b729b76a/" target="_blank">Tactical Combat Casualty Care Guidelines</a>, 1 May 2026</li>
<li><a href="https://www.hprc-online.org/resources-partners/whec/clinical-care/clinical-practice">(Management of) Exertional Rhabdomyolysis in Warfighters</a>, 2020</li>
<li><a href="/assets/docs/cpgs/Documentation_Prolonged_Field_Care_13_Nov_2018_ID72_v1.1.pdf">Documentation in Prolonged Field Care</a>, 13 Nov 2018</li>
<li><a href="https://books.allogy.com/web/tenant/8/books/b6090112/" target="_blank">K9 Tactical Combat Casualty Care Guidelines</a>, 2023</li>
<li><a href="/index.cfm/CPGs">CPGs</a></li>
"""


def rows():
    return {r.title: r for r in vp.listed(PAGE)}


def test_each_link_is_listed_once_with_its_date_and_id():
    r = rows()
    assert list(r).count("Airway Management in Trauma") == 1 and len(vp.listed(PAGE)) == 14
    a = r["Airway Management in Trauma"]
    assert (a.listed_date, a.cpg_id, a.pack, a.out) == ("28 Jan 2026", "ID39", "jts", "")
    assert a.url == "https://jts.health.mil/assets/docs/cpgs/Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf"


def test_each_guideline_keeps_its_own_title():
    assert "Acute Coronary Syndrome" in rows()


@pytest.mark.parametrize("title,why", [
    ("Cardiopulmonary Resuscitation CPR", "military working dog"),
    ("Military Working Dogs Clinical Management", "military working dog"),
    ("K9 Tactical Combat Casualty Care Guidelines", "military working dog"),
    ("TCCC Casualty Card DD1380", "a form"),
    ("JTS CPG Author Guidance", "how to write"),
    ("iCOVER Practical Activity Cards", "training series"),
    ("Military Medicine Bioethics Clinical Practice Primer", "not a clinical guideline"),
    ("Eye Trauma Initial Care CPG Infographic", "infographic"),
    ("Documentation in Prolonged Field Care", "record keeping"),
    ("Management of Exertional Rhabdomyolysis in Warfighters", "not a PDF"),
])
def test_not_a_clinical_guideline_or_not_human_care_is_out_with_its_reason(title, why):
    assert why in rows()[title].out


def test_smog_is_its_own_pack():
    s = rows()["U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines SMOG"]
    assert (s.pack, s.out, s.listed_date) == ("smog", "", "26 Nov 2025")


def test_the_tccc_guidelines_are_in_and_found_through_their_book_page():
    t = rows()["Tactical Combat Casualty Care Guidelines"]
    assert (t.pack, t.out, t.resolve, t.listed_date) == ("jts", "", True, "1 May 2026")
    assert vp.book_pdf('<a href="https://learning-media.allogy.com:443/api/v1/pdf/9962/contents">Download</a>') \
        == "https://learning-media.allogy.com:443/api/v1/pdf/9962/contents"


# ── the setting, and where packs are served ──

def test_the_old_library_is_the_default_and_one_setting_switches(monkeypatch):
    monkeypatch.delenv("EDGECDSS_LIBRARY", raising=False)
    assert vp.library() == "v51"
    monkeypatch.setenv("EDGECDSS_LIBRARY", "packs")
    assert vp.library() == "packs"
    monkeypatch.setenv("EDGECDSS_LIBRARY", "new")
    with pytest.raises(ValueError):
        vp.library()


def test_wms_is_never_served_on_the_public_portal(monkeypatch):
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,wms,smog")
    assert vp.served_packs(public=False) == ["jts", "wms", "smog"]
    with pytest.raises(ValueError):
        vp.served_packs(public=True)
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog")
    assert vp.served_packs(public=True) == ["jts", "smog"]            # SMOG approved for use (owner, 2026-12-14)


def test_the_wms_label_says_reference_not_protocol_and_the_signer_is_the_owner():
    assert vp.LABELS["wms"]["shown_as"] == "Reference, not protocol"
    assert vp.LABELS["jts"]["label"] == vp.LABELS["smog"]["label"] == "Protocol"
    assert vp.SIGNER == "Andrew Azelton"


def test_no_wms_text_in_the_repository():
    """Section 17.1: a WMS PDF, passage file or index never enters the repository."""
    bad = [p for p in vp.REPO.rglob("*") if ".git" not in p.parts and "wms" in [x.lower() for x in p.parts]
           and p.is_file() and p.name not in ("pack.json", "titles.json")]
    assert not bad, bad
    local = vp.home() / "wms"
    lines = []
    for f in local.glob("builds/*/passages.jsonl"):
        import json
        lines += [json.loads(x)["text"][:120] for x in f.read_text().splitlines()[:2000] if x.strip()]
    if lines:
        tracked = [p for p in vp.REPO.rglob("*") if p.is_file() and ".git" not in p.parts
                   and p.suffix in (".py", ".json", ".md", ".jsonl", ".txt", ".html")]
        for p in tracked:
            t = p.read_text(errors="ignore")
            assert not any(len(x) > 60 and x in t for x in lines), p


# ── searching the packs together (owner, 2026-12-14: SMOG approved; JTS and SMOG measured together) ──

def _index(path, docs):
    import chromadb
    from embeddings import CpuDefaultEmbeddingFunction
    col = chromadb.PersistentClient(path=str(path)).create_collection(
        "jts_protocols", metadata={"hnsw:space": "l2"}, embedding_function=CpuDefaultEmbeddingFunction())
    col.add(ids=[f"{path.name}{i}" for i in range(len(docs))], documents=[d for d, _ in docs],
            metadatas=[{"source": s, "page": 1, "file": s + ".pdf"} for _, s in docs])


def _minilm_is_here():
    """The embedding model Chroma would otherwise download. This test uses the real one."""
    from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2 as m
    return (m.DOWNLOAD_PATH / m.EXTRACTED_FOLDER_NAME / "model.onnx").is_file()


def test_the_packs_are_searched_together_best_first(tmp_path, monkeypatch):
    import sys
    if not _minilm_is_here():
        pytest.skip("the MiniLM embedding model is not on this machine")
    if not getattr(sys.modules.get("embeddings"), "__file__", None):   # another test's stand-in, not the module
        monkeypatch.delitem(sys.modules, "embeddings", raising=False)
    _index(tmp_path / "jts", [("Apply a limb tourniquet high and tight for life-threatening bleeding.", "JTS"),
                              ("Whole blood is the preferred resuscitation fluid.", "JTS")])
    _index(tmp_path / "smog", [("Seizure: give oxygen and protect the airway.", "SMOG"),
                               ("Tourniquet conversion after two hours if the casualty is stable.", "SMOG")])
    c = vp.PackClient([tmp_path / "jts", tmp_path / "smog"])
    r = c.query("tourniquet for bleeding", n_results=3)
    d = r["distances"][0]
    assert d == sorted(d) and len(d) == 3
    assert {m["source"] for m in r["metadatas"][0]} == {"JTS", "SMOG"}
    assert c.collection.count() == 4 and len(c.collection.get(include=["documents"])["documents"]) == 4


def test_packs_setting_names_the_latest_builds_of_the_protocol_packs(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(tmp_path))
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog,wms")
    for p, b in (("jts", "20261214-1120"), ("jts", "20261214-1300"), ("smog", "20261214-1300"), ("wms", "x")):
        (tmp_path / p / "builds" / b / "index").mkdir(parents=True)
    got = vp.pack_indexes(public=False)
    assert got == [tmp_path / "jts/builds/20261214-1300/index", tmp_path / "smog/builds/20261214-1300/index"]


def test_the_library_index_follows_the_setting_and_v51_is_the_default(tmp_path, monkeypatch):
    monkeypatch.delenv("EDGECDSS_LIBRARY", raising=False)
    assert vp.library_index(tmp_path / "v51") == tmp_path / "v51"
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(tmp_path))
    monkeypatch.setenv("EDGECDSS_LIBRARY", "packs")
    monkeypatch.setenv("EDGECDSS_PACKS", "jts")
    (tmp_path / "jts/builds/b/index").mkdir(parents=True)
    assert vp.library_index(tmp_path / "v51") == [tmp_path / "jts/builds/b/index"]


def test_the_reference_pack_is_searched_apart_and_never_on_the_public_portal(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(tmp_path))
    monkeypatch.setenv("EDGECDSS_LIBRARY", "packs")
    for p in ("jts", "wms"):
        (tmp_path / p / "builds" / "20261215-1000" / "index").mkdir(parents=True)
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,wms")
    assert [b.parts[-4] for b in vp.pack_indexes(public=False)] == ["jts"]
    assert [b.parts[-4] for b in vp.reference_indexes(public=False)] == ["wms"]
    with pytest.raises(ValueError):
        vp.reference_indexes(public=True)
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,smog")
    assert vp.reference_indexes(public=False) == []
    monkeypatch.setenv("EDGECDSS_LIBRARY", "v51")
    monkeypatch.setenv("EDGECDSS_PACKS", "jts,wms")
    assert vp.reference_indexes(public=False) == []          # v5.1 has no reference pack

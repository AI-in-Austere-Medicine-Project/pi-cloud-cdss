"""The pack ingest (V6_PLAN.md section 17.4, steps 4 to 7): front and back matter dropped, cut at headings, tables
kept as tables, scope tagged at load. The pure steps run on Lines; the pinned pages run on the downloaded PDFs
when they are on this machine."""
import json
import pathlib

import pytest

import v6_pack_ingest as ing
import v6_packs as vp

L = ing.Line


def doc():
    """A small guideline: a cover, contents, body sections, a references section and the off-label appendix."""
    return [
        L(1, "JOINT TRAUMA SYSTEM CLINICAL PRACTICE GUIDELINE", 16, True),
        L(1, "CONTRIBUTORS", 14),
        L(1, "CDR A Person, MC, USN", 12),
        L(1, "TABLE OF CONTENTS", 14),
        L(1, "BACKGROUND ........................................ 3", 10),
        L(1, "PAIN MANAGEMENT ................................... 4", 10),
        L(1, "Ketamine ............................................ 4", 10),
        L(1, "REFERENCES ........................................ 6", 10),
        L(1, "APPENDIX A: INFORMATION REGARDING OFF-LABEL USES IN CPGS ......... 8", 10),
        L(2, "Guideline Only/Not a Substitute for Clinical Judgment 2", 10, True),
        L(3, "B A C K G R O U N D", 12, True),
        L(3, "Pain after injury is common and is treated early in the field by the medic on scene.", 11),
        L(3, "Guideline Only/Not a Substitute for Clinical Judgment 3", 10, True),
        L(4, "PAIN MANAGEMENT", 12, True),
        L(4, "Ketamine", 12, True),
        L(4, "Ketamine is given for moderate to severe pain when the casualty is in shock or at risk of it.", 11),
        L(4, "[table]", table=[["Drug", "Route"], ["Ketamine", "IV"], ["Fentanyl", "OTFC"]]),
        L(4, "Guideline Only/Not a Substitute for Clinical Judgment 4", 10, True),
        L(5, "PERFORMANCE IMPROVEMENT (PI) MONITORING", 12, True),
        L(5, "Population of interest: all patients given analgesia in theater for any reason at all.", 11),
        L(5, "Guideline Only/Not a Substitute for Clinical Judgment 5", 10, True),
        L(6, "REFERENCES", 12, True),
        L(6, "1. Author A. A study of pain. J Trauma. 2020;1:1-2. And more words to fill the line here.", 11),
        L(6, "Guideline Only/Not a Substitute for Clinical Judgment 6", 10, True),
        L(8, "APPENDIX A: INFORMATION REGARDING OFF-LABEL USES IN CPGS", 12, True),
        L(8, "PURPOSE", 12, True),
        L(8, "The purpose of this Appendix is to ensure an understanding of DoD policy and practice.", 11),
        L(8, "Guideline Only/Not a Substitute for Clinical Judgment 8", 10, True),
    ]


def cut():
    lines, running = ing.strip_running(doc())
    kept, dropped = ing.sections(lines)
    return lines, running, kept, dropped


def test_running_headers_and_footers_are_dropped():
    lines, running, _, _ = cut()
    assert running == ["guideline only/not a substitute for clinical judgment #"]
    assert not any("Guideline Only" in ln.text for ln in lines)


def test_front_matter_and_the_contents_are_dropped():
    _, _, kept, dropped = cut()
    text = " ".join(ln.text for s in kept for ln in s.lines)
    assert "CDR A Person" not in text and "....." not in text
    assert ("front matter", [1], "before the first section") in dropped


def test_letter_spaced_and_nested_headings_give_the_section_path():
    _, _, kept, _ = cut()
    assert [s.path for s in kept] == ["BACKGROUND", "PAIN MANAGEMENT > Ketamine"]


@pytest.mark.parametrize("what,why", [("PERFORMANCE IMPROVEMENT (PI) MONITORING", "performance improvement"),
                                      ("REFERENCES", "references"),
                                      ("APPENDIX A: INFORMATION REGARDING OFF-LABEL USES IN CPGS", "off-label"),
                                      ("APPENDIX A: INFORMATION REGARDING OFF-LABEL USES IN CPGS > PURPOSE",
                                       "off-label")])
def test_back_matter_is_dropped_with_its_reason(what, why):
    _, _, kept, dropped = cut()
    assert any(d[0] == what and why in d[2] for d in dropped), dropped
    assert "DoD policy" not in " ".join(ln.text for s in kept for ln in s.lines)


def test_a_table_is_kept_as_rows_and_never_split_from_its_header():
    _, _, kept, _ = cut()
    ps = ing.passages(kept[1])
    assert ("table", "| Drug | Route |\n| Ketamine | IV |\n| Fentanyl | OTFC |", 4, 4) in ps
    long = [["Drug", "Dose note"]] + [[f"drug{i}", "x" * 80] for i in range(40)]
    pieces = ing.table_text(long)
    assert len(pieces) > 1 and all(p.startswith("| Drug | Dose note |") for p in pieces)
    assert all(len(p) <= ing.LIMIT + 120 for p in pieces)


def test_text_is_cut_under_the_limit_at_a_sentence_end():
    sec = ing.Section("S", [L(1, f"Sentence number {i} says something about care in the field.") for i in range(60)])
    ps = ing.passages(sec)
    assert len(ps) > 1 and all(len(t) <= ing.LIMIT + 80 for _, t, _, _ in ps)
    assert all(t.rstrip().endswith(".") for _, t, _, _ in ps)


def test_no_headings_means_one_passage_set_per_page_and_it_is_reported():
    kept, dropped = ing.sections([L(1, "plain text line one with no heading at all in it."),
                                  L(2, "plain text line two with no heading at all in it.")])
    assert [s.path for s in kept] == ["page 1", "page 2"] and dropped[0][0].startswith("(no headings")


# ── scope at load (section 17.7) ──

@pytest.mark.parametrize("cpg,section,text,scope", [
    ("ID73", "TRIAGE", "Casualties triaged as expectant should receive comfort care and palliation.", "out:expectant"),
    ("ID91", "Appendix I: Palliative Care ToolKit", "Pain is treated.", "out:expectant"),
    ("ID12", "APPENDIX C: BURN ICU ADMISSION ORDERS", "Admit to ICU.", "held:icu_order_set"),
    ("ID20", "INDICATIONS", "Thoracotomy is indicated when...", "out:higher_role"),
    ("ID22", "OPERATIVE MANAGEMENT > Laparotomy", "Perform a midline laparotomy.", "out:higher_role"),
    ("ID18", "BLOOD PRODUCTS FOR DCR > Whole Blood", "Low titer O whole blood is preferred.", "in"),
    ("ID39", "Airway", "Expectant management of the airway is not advised.", "in"),
])
def test_scope_is_tagged_at_load(cpg, section, text, scope):
    assert ing.scope_of(cpg, section, text)[0] == scope


# ── pinned pages of the downloaded guidelines (run where the PDFs are) ──

PDF = vp.home() / "jts" / "pdf"


def guideline(file):
    p = PDF / file
    if not p.exists():
        pytest.skip(f"{file} is not downloaded on this machine")
    man = {r["file"]: r for r in json.loads((vp.home() / "downloads.json").read_text())["rows"]}
    return ing.ingest(man[file], p, "jts")


def test_airway_appendix_i_is_one_section_with_its_tables_and_the_back_matter_is_gone():
    ps, rep = guideline("Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf")
    ai = [p for p in ps if p.section == "APPENDIX I: AIRWAY MANAGEMENT SUMMARY"]
    assert ai and {p.page_start for p in ai} == {28} and all(p.kind == "table" for p in ai)
    assert all(p.text.startswith("| ") for p in ai)
    sections = {p.section for p in ps}
    assert not any(w in s.upper() for s in sections for w in ("REFERENCES", "OFF-LABEL", "PERFORMANCE IMPROVEMENT",
                                                              "TELEMEDICINE", "CLASS VIII", "CONTRIBUTORS"))
    assert not any("Previous contributors" in p.text or "........" in p.text for p in ps)
    assert {1, 2, 3} <= set(next(d[1] for d in rep["dropped"] if d[0] == "front matter"))


def test_dcr_letter_spaced_headings_and_its_references_dropped():
    ps, rep = guideline("Damage_Control_Resuscitation_12_Jul_2019_ID18.pdf")
    assert "BLOOD PRODUCTS FOR DCR > Whole Blood" in {p.section for p in ps}
    assert any(d[0] == "REFERENCES" for d in rep["dropped"])
    assert not any("PROPPR" in p.text and "et al" in p.text and p.section == "REFERENCES" for p in ps)


def test_tccc_without_contents_is_cut_at_its_numbered_steps():
    ps, _ = guideline("Tactical_Combat_Casualty_Care_Guidelines.pdf")
    s = {p.section for p in ps}
    assert "Basic Management Plan for Tactical Field Care > 3. Massive Hemorrhage" in s
    assert any(x.endswith("4. Airway Management") for x in s)


def test_surgical_guidelines_for_a_higher_role_are_out_of_the_model_lane():
    ps, _ = guideline("REBOA_for_Hemorrhagic_Shock_4.3.2026_ID38_v1.4.pdf")
    assert ps and all(p.scope == "out:higher_role" for p in ps)


def test_a_new_build_never_writes_over_another(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(tmp_path))
    (tmp_path / "downloads.json").write_text(json.dumps({"rows": []}))
    (tmp_path / "jts" / "builds" / "b1").mkdir(parents=True)
    with pytest.raises(FileExistsError):
        ing.build("jts", "b1")


def test_a_build_never_runs_inside_the_v51_index(tmp_path, monkeypatch):
    v51 = tmp_path / "chromadb"
    v51.mkdir()
    monkeypatch.setenv("CHROMADB_PATH", str(v51))
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(v51 / "lib"))
    with pytest.raises(RuntimeError):
        ing.build("jts", "b1")


# ── owner's rulings, 2026-12-14: order sets by heading only; SMOG's blank form pages out; dog pages out ──

@pytest.mark.parametrize("cpg,section,text,scope", [
    ("ID09", "Vaccination Documentation", "Document on the physician's orders and in the record.", "in"),
    ("ID59", "FROSTBITE FIELD CARE PRINCIPLES > Frostbite Field Hospital Care Principles",
     "Admission orders should include rewarming.", "in"),
    ("ID29", "SEDATION HOLIDAY > Contraindications To The Daily Sedation Holiday:", "ICU orders vary.", "in"),
    ("ID12", "APPENDIX A: PHYSICIAN’S ORDER SET", "Admit to burn ICU.", "held:icu_order_set"),
    ("", "MWD HEAT INJURY", "Cool the dog.", "out:veterinary"),
    ("", "K9 TACTICAL COMBAT CASUALTY CARE CARD", "x", "out:veterinary"),
])
def test_order_sets_by_heading_only_and_dog_pages_out(cpg, section, text, scope):
    assert ing.scope_of(cpg, section, text)[0] == scope


@pytest.mark.parametrize("page,blank", [
    ("MEDICAL DIRECTOR / UNIT COMMANDER REVIEW AND APPROVAL PAGE The Standard Medical Operating Guidelines", True),
    ("EXAMPLE Standing Order Sheet for Critical Care Patient Transfers PATIENT IDENTIFICATION", True),
    ("MEDEVAC REQUEST CARD Line 1", True),
    ("PATIENT REFUSAL Clinical Indication: If a patient refuses treatment", False),
    ("SEIZURE History Signs and Symptoms", False),
])
def test_blank_form_pages_are_left_out(page, blank):
    assert ing.blank_form(page) is blank


def test_smog_fy26_pack_leaves_out_forms_and_tags_dog_pages():
    p = vp.home() / "smog" / "pdf" / "US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf"
    if not p.exists():
        pytest.skip("SMOG FY26 is not downloaded on this machine")
    man = {r["file"]: r for r in json.loads((vp.home() / "downloads.json").read_text())["rows"]}
    ps, rep = ing.ingest(man[p.name], p, "smog")
    pages = {q.page_start for q in ps}
    assert not pages & {3, 225, 226, 227, 228, 229, 230, 231, 232}
    assert set(rep["blank_forms"]) >= {3, 225, 226}
    assert all(q.scope == "out:veterinary" for q in ps if 81 <= q.page_start <= 88)
    assert any(q.page_start == 48 and q.scope == "in" for q in ps)          # SEIZURE


def test_a_contents_table_and_the_editors_note_are_front_matter():
    toc = [["TOPIC", "PAGE"]] + [[f"PROTOCOL {i}", str(10 + i)] for i in range(8)]
    assert ing.contents_table(toc) and not ing.contents_table([["Drug", "Dose"], ["Ketamine", "per Pocket"]] * 3)
    assert ing.passages(ing.Section("S", [L(4, "[table]", table=toc)])) == []
    assert ing.drop_reason("Editors’ Note") == "front matter"

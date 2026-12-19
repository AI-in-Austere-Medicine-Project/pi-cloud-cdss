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


# ── pass 2 (owner, 2026-12-15): the named causes only ─────────────────────────────────────────────────────────

N = None


def test_a_layout_table_is_read_as_text_under_its_own_title():
    """A SMOG drug page is one box holding the page: its title row is the page's heading, its one-cell rows are
    text, and only rows with two or more cells stay a table. Merged-cell spans (None) are dropped; an empty cell
    ("") is kept, so no value moves into another column."""
    rows = [["MIDAZOLAM (Trade Name: Versed)", N, N, N],
            ["", "Class / Mechanism of Action", N, ""],
            ["", "• Benzodiazepine", N, ""],
            [N, "Short-acting benzodiazepine.", N, N],
            ["ADULT Seizure IM 10 mg", N, "", "PEDIATRIC Seizure IM 0.2 mg/kg"],
            ["ADULT Sedation IV", N, "", "PEDIATRIC Sedation IV"]]
    got = ing.table_lines(rows, page=137, top=50.0)
    assert got[0].text == "MIDAZOLAM (Trade Name: Versed)" and got[0].bold and got[0].size >= 18
    assert [g.text for g in got[1:4]] == ["Class / Mechanism of Action", "• Benzodiazepine", "Short-acting benzodiazepine."]
    assert got[4].table == [["ADULT Seizure IM 10 mg", "", "PEDIATRIC Seizure IM 0.2 mg/kg"],
                            ["ADULT Sedation IV", "", "PEDIATRIC Sedation IV"]]
    assert [g.top for g in got] == sorted(g.top for g in got)


def test_a_grid_table_keeps_its_columns_and_drops_only_empty_ones():
    rows = [["Drug", N, "Adult", "Child"], ["Ketamine", N, "", "1 mg/kg"], ["Fentanyl", N, "50 mcg", ""]]
    got = ing.table_lines(rows, page=4, top=10.0)
    assert len(got) == 1 and got[0].table == [["Drug", "Adult", "Child"], ["Ketamine", "", "1 mg/kg"],
                                              ["Fentanyl", "50 mcg", ""]]
    assert ing.table_text(got[0].table) == ["| Drug | Adult | Child |\n| Ketamine |  | 1 mg/kg |\n| Fentanyl | 50 mcg |  |"]


def test_the_layout_title_names_the_section_not_the_page_before():
    lines = [L(1, "CONTENTS", 14, True)] + [L(1, f"{h} ........................ {p}", 10) for h, p in
             (("METOPROLOL", 136), ("MIDAZOLAM", 137), ("MORPHINE", 138), ("NALOXONE", 139))] + \
        [L(136, "METOPROLOL (Trade Name: Lopressor)", 18, True), L(136, "Beta blocker for rate control in stable patients.", 11)] + \
        ing.table_lines([["MIDAZOLAM (Trade Name: Versed)", N], ["Benzodiazepine used for seizure and sedation.", N]], 137, 50.0)
    kept, _ = ing.sections(lines)
    mid = [s for s in kept if any("Benzodiazepine" in ln.text for ln in s.lines)]
    assert mid and "MIDAZOLAM" in mid[0].path.upper() and "METOPROLOL" not in mid[0].path.upper()


def test_minimum_better_best_are_cut_apart_and_the_goal_stays_with_minimum():
    sec = ing.Section("MANAGEMENT > Blood Glucose Control", [
        L(11, "Goal: Avoid both hypoglycemia and hyperglycemia."),
        L(11, " Minimum: Monitor for clinical signs and symptoms of hypoglycemia. If patient is hungry and able"),
        L(11, "to safely swallow, allow the patient to eat to avoid hypoglycemia. " + "Avoid sugar. " * 12),
        L(11, " Best: Check blood glucose level every 6 hours. If glucose level is <100mg/dL, give 20g of oral glucose."),
        L(11, "Hypoglycemia is more harmful to the brain than hyperglycemia.")])
    got = [t for _, t, _, _ in ing.passages(sec)]
    assert len(got) == 2 and got[0].startswith("Goal:") and "Minimum:" in got[0]
    assert got[1].startswith("Best:") and "harmful" in got[1]          # the bullet glyph is not kept (ruling 1c)


def test_a_short_tier_is_not_cut_off_on_its_own():
    sec = ing.Section("Antifungal", [L(9, "Do NOT administer without telemedicine."),
                                      L(9, " Minimum: Fluconazole PO or IV daily."),
                                      L(9, " Better/Best: this CPG does not go beyond the minimum.")])
    assert len(ing.passages(sec)) == 1


def test_image_page_text_is_read_in_its_boxes_and_known_misreads_are_fixed():
    """Read with macOS's own text recognition (owner, 2026-12-15: the image-only SMOG page). Two boxes side by
    side are read one after the other, not line by line across both."""
    rows = [{"text": "ADULT BRADYARRHYTHMIA", "x0": 0.11, "x1": 0.5, "top": 0.05, "bottom": 0.07},
            {"text": "• Administer atropine*", "x0": 0.26, "x1": 0.45, "top": 0.519, "bottom": 0.53},
            {"text": "• Monitor patient (e.g., cardiac", "x0": 0.54, "x1": 0.75, "top": 0.52, "bottom": 0.53},
            {"text": "• If atropine is ineffective:", "x0": 0.26, "x1": 0.45, "top": 0.536, "bottom": 0.547},
            {"text": "monitoring, noninvasive blood", "x0": 0.55, "x1": 0.75, "top": 0.53, "bottom": 0.542},
            {"text": "• Administer supplemental oxygen (target SpO, of 94%", "x0": 0.35, "x1": 0.7, "top": 0.6, "bottom": 0.61},
            {"text": "- Initiate ß-adrenergic agonist", "x0": 0.27, "x1": 0.45, "top": 0.7, "bottom": 0.71},
            {"text": "pacing or B-adrenergic agonist therapy for second-degree AV block type Il.", "x0": 0.11, "x1": 0.9,
             "top": 0.87, "bottom": 0.88},
            {"text": "Copyright©2021 The American National Red Cross", "x0": 0.11, "x1": 0.4, "top": 0.92, "bottom": 0.93},
            {"text": "53", "x0": 0.49, "x1": 0.51, "top": 0.95, "bottom": 0.96}]
    got = [ln.text for ln in ing.image_lines(rows, page=53, height=792)]
    assert got[:5] == ["ADULT BRADYARRHYTHMIA", "• Administer atropine*", "• If atropine is ineffective:",
                       "• Monitor patient (e.g., cardiac", "monitoring, noninvasive blood"]
    assert "• Administer supplemental oxygen (target SpO2 of 94%" in got
    assert "- Initiate β-adrenergic agonist" in got
    assert "pacing or β-adrenergic agonist therapy for second-degree AV block type II." in got
    assert not any("Copyright" in t or t == "53" for t in got)


SMOG = vp.home() / "smog" / "pdf" / "US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf"


@pytest.mark.skipif(not SMOG.exists(), reason="the SMOG FY26 PDF is not on this machine")
def test_smog_bradyarrhythmia_page_is_read_and_its_numbers_are_as_printed():
    """Checked by eye against the page image (2026-12-15): every number on p.53 as printed."""
    row = {"title": "SMOG", "cpg_id": "", "listed_date": "26 Nov 2025", "file": SMOG.name}
    ps, _ = ing.ingest(row, SMOG, "smog")
    p53 = " ".join(p.text for p in ps if p.page_start == 53)
    for printed in ("HR <50", "SpO2 of 94%", "to 99%", "1 mg IV bolus every 3 to 5 min, up to a max dose of 3 mg",
                    "5 to 20 mcg/kg/min titrated to effect", "2 to 10 mcg/min titrated to effect", "type II"):
        assert printed in p53, printed
    assert all("BRADYARRHYTHMIA" in p.section.upper() for p in ps if p.page_start == 53)
    mid = [p for p in ps if p.page_start == 137]
    assert mid and all("MIDAZOLAM" in p.section.upper() for p in mid)
    assert all("DILTIAZEM" in p.section.upper() for p in ps if p.page_start == 106)


def test_a_flowchart_box_stays_a_table_so_its_branches_are_not_reordered():
    """A YES/NO flowchart read as lines puts a branch's label before the other branch's steps (the failed-airway
    box on ID39 p.28): it stays a table, as does a box whose first row is not a page title in capitals."""
    flow = [["Unable to Intubate: Can You Mask Ventilate?", N], ["YES", N], ["Surgical airway", N],
            ["NO", N], ["Emergency pathway. Seconds matter.", N]]
    assert len(ing.table_lines(flow, 28, 1.0)) == 1 and ing.table_lines(flow, 28, 1.0)[0].table
    box = [["Trauma Airway Management", N], ["All trauma airways are high-risk.", N], ["Anticipate a difficult airway.", N]]
    assert ing.table_lines(box, 28, 1.0)[0].table


def test_a_branch_label_on_an_image_page_goes_with_the_box_beneath_it():
    """p.53: "NO" sits a little higher than "YES"; each label is read with its own box, never before the other's."""
    rows = [{"text": "Signs of hemodynamic", "x0": 0.44, "x1": 0.56, "top": 0.455, "bottom": 0.465},
            {"text": "compromise?", "x0": 0.46, "x1": 0.54, "top": 0.466, "bottom": 0.476},
            {"text": "NO", "x0": 0.61, "x1": 0.63, "top": 0.485, "bottom": 0.493},
            {"text": "YES", "x0": 0.36, "x1": 0.39, "top": 0.487, "bottom": 0.495},
            {"text": "• Administer atropine*", "x0": 0.26, "x1": 0.47, "top": 0.519, "bottom": 0.53},
            {"text": "• Monitor patient (e.g., cardiac", "x0": 0.54, "x1": 0.77, "top": 0.52, "bottom": 0.53}]
    got = [ln.text for ln in ing.image_lines(rows, page=53, height=792)]
    assert got == ["Signs of hemodynamic", "compromise?", "YES: • Administer atropine*", "NO: • Monitor patient (e.g., cardiac"]


def test_a_box_holding_the_whole_page_is_read_as_layout_and_its_empty_runs_collapse():
    rows = [["VENTILATOR MANAGEMENT", N, N, N, N, N],
            ["14 (CMV+, AC, or SIMV)", N, "RATE", N, N, "14 (P-AC or PCV)"],
            ["", "6 cc/kg", "", "TIDAL VOLUME", "", "See NOTE 3"]]
    assert ing.table_lines(rows, 15, 1.0)[0].table is not None           # a box on part of the page: a grid
    got = ing.table_lines(rows, 15, 1.0, whole_page=True)
    assert got[0].text == "VENTILATOR MANAGEMENT"
    assert got[1].table == [["14 (CMV+, AC, or SIMV)", "RATE", "14 (P-AC or PCV)"],
                            ["", "6 cc/kg", "", "TIDAL VOLUME", "", "See NOTE 3"]]


# ── two-column pages (the WMS journal articles, owner 2026-12-15) ─────────────
def _chars(spans, top=100):
    """Fake characters: one per 5 points across each (x0, x1) span, on lines 12 points apart."""
    out = []
    for row in range(40):
        for x0, x1 in spans:
            out += [{"x0": float(x), "x1": float(x + 4), "top": top + 12 * row} for x in range(int(x0), int(x1), 5)]
    return out


def test_a_two_column_page_is_split_at_its_gutter():
    g = ing.gutter(_chars([(50, 280), (305, 535)]), 585)
    assert g is not None and 280 < g < 305


def test_a_one_column_page_has_no_gutter():
    assert ing.gutter(_chars([(50, 535)]), 585) is None


def test_a_page_with_text_on_one_side_only_has_no_gutter():
    assert ing.gutter(_chars([(50, 280)]), 585) is None


WMS_PDF = pathlib.Path.home() / "edgecdss-library/wms/pdf"


@pytest.mark.skipif(not list(WMS_PDF.glob("brandehoff-*.pdf")), reason="the WMS pit viper PDF is not on this Mac")
def test_a_wms_page_reads_one_column_then_the_other():
    """Pit viper 2026, p.6: no line read crosses the gutter (the WMS text itself stays out of the repo)."""
    import pdfplumber
    f = next(WMS_PDF.glob("brandehoff-*.pdf"))
    lines = [ln for ln in ing.read_pdf(f, columns=True)[0] if ln.page == 6]
    with pdfplumber.open(str(f)) as pdf:
        p = pdf.pages[5]
        g = ing.gutter(p.chars, float(p.width))
        left = " ".join(x["text"] for x in p.crop((0, 0, g, p.height)).extract_text_lines(x_tolerance=1.0))
    assert g is not None
    read = " ".join(ln.text for ln in lines)
    assert left[:400] in read
    import re
    assert not [w for w in re.findall(r"[A-Za-z0-9]+", read) if len(w) >= 25]    # no words run together


# ── WMS headings (owner, 2026-12-16): the older journal layout sets its headings at body size ──

def test_a_journal_font_named_bold_is_bold():
    assert ing.bold_font("IEDFNL+AdvOTd40fda3b.B", journal=True)
    assert ing.bold_font("IEDGDO+AdvOTb9b7d332.BI", journal=True)
    assert ing.bold_font("ABCDEF+Helvetica-Bold", journal=True)
    assert not ing.bold_font("IEDFNE+AdvOT3c2d9f11", journal=True)
    assert not ing.bold_font("IEDFNL+AdvOTd40fda3b.B", journal=False)     # JTS and SMOG are read as before


def _journal_page():
    body = "Body text of the guideline that runs on for a while and says what to do in the field for the patient."
    return [L(2, "Introduction", 10, True, font="J.B"), L(2, body, 10, font="Body"), L(2, body, 10, font="Body"),
            L(3, "PREHOSPITAL ASSESSMENT AND", 10, font="Caps"), L(3, "TREATMENT", 10, font="Caps"),
            L(3, body, 10, font="Body"), L(3, body, 10, font="Body"),
            L(4, "SEVERE CASES", 10, font="Caps"), L(4, body, 10, font="Body"), L(4, body, 10, font="Body")]


def test_a_line_in_capitals_set_in_its_own_font_is_a_journal_heading():
    kept, _ = ing.sections(ing.journal_headings(_journal_page()))
    assert [s.path for s in kept] == ["Introduction", "PREHOSPITAL ASSESSMENT AND TREATMENT", "SEVERE CASES"]


def test_capitals_in_the_body_font_are_not_a_heading():
    lines = _journal_page()
    lines[7] = L(4, "SEVERE CASES", 10, font="Body")
    kept, _ = ing.sections(ing.journal_headings(lines))
    assert "SEVERE CASES" not in [s.path for s in kept]


# ── finding 59 (owner, 2026-12-16): words split at a line end, and footnote letters on drug names ──

@pytest.mark.parametrize("raw,mended", [
    ("tularensis - ciprofloxacina 400 mg IV", "tularensis - ciprofloxacin 400 mg IV"),
    ("serum - gentamicina 5 mg daily", "serum - gentamicin 5 mg daily"),
    ("Ketamine Midazolam Ertapenemb", "Ketamine Midazolam Ertapenem"),
    ("is not clear.\ncAcetazolamide can also be used", "is not clear.\nAcetazolamide can also be used"),
    ("( atropine, n aloxone, etc.)", "( atropine, naloxone, etc.)"),
    ("thyroxine and morphine", "thyroxine and morphine"),          # names that are known as written stay
    ("the data a b c are shown", "the data a b c are shown"),
])
def test_footnote_letters_and_split_letters_come_off_a_drug_name(raw, mended):
    assert ing.mend(raw) == mended


def _sec(*texts):
    return ing.Section("Treatment", [L(5, t, 11) for t in texts])


def test_a_word_split_at_a_line_end_is_rejoined_and_a_real_hyphen_is_kept():
    (kind, text, _, _), = ing.passages(_sec("Give doxy-", "cycline by mouth. A life-", "threatening bleed."))
    assert "doxycycline" in text and "life-threatening" in text


def test_a_passage_is_never_cut_inside_a_split_word():
    long = "body text that runs on and on for the medic to read in the field " * 8      # no sentence ends
    out = ing.passages(_sec(long, long[:-1] + " parti-", "cles in the water are removed first " + long))
    assert not [t for _, t, _, _ in out if t.rstrip().endswith("parti-")]
    assert any("particles" in t for _, t, _, _ in out)


# ── mixed columns (owner, 2026-12-17): a page whose two columns were read into one text is read one column at a
#    time; a page that cannot be fixed so is left out, and listed ──

def _line(segments, top):
    """A fake text line: characters 5 points apart across each (x0, x1) segment, as extract_text_lines gives."""
    chars = [{"x0": float(x), "x1": float(x + 4), "text": "a", "top": top, "bottom": top + 9}
             for x0, x1 in segments for x in range(int(x0), int(x1), 5)]
    return {"x0": chars[0]["x0"], "x1": chars[-1]["x1"], "top": top, "bottom": top + 9, "chars": chars,
            "text": " ".join("a" * ((x1 - x0) // 5) for x0, x1 in segments)}


def test_lines_that_jump_the_same_gap_are_two_columns_read_across():
    lines = [_line([(50, 280), (305, 535)], 100 + 12 * i) for i in range(6)]
    x = ing.mixed_gutter(lines)
    assert x is not None and 280 < x < 305


def test_one_column_text_and_a_few_gaps_are_not_mixed():
    assert ing.mixed_gutter([_line([(50, 535)], 100 + 12 * i) for i in range(10)]) is None
    few = [_line([(50, 280), (305, 535)], 100 + 12 * i) for i in range(3)]
    assert ing.mixed_gutter(few + [_line([(50, 535)], 200 + 12 * i) for i in range(10)]) is None


def test_gaps_in_different_places_are_not_one_gutter():
    lines = [_line([(50, 150 + 40 * i), (175 + 40 * i, 535)], 100 + 12 * i) for i in range(6)]
    assert ing.mixed_gutter(lines) is None


def _guideline_pdf(pack, prefix):
    root = vp.home() / pack / "pdf"
    found = sorted(root.glob(prefix + "*.pdf")) if root.exists() else []
    if not found:
        pytest.skip(f"{prefix} is not downloaded on this machine")
    return found[0]


def test_a_misplaced_gutter_no_longer_mixes_the_water_treatment_grades():
    """WMS water treatment 2024, p.7: the left column's line ends were read into the right column
    ("Strong recommendaes, or tion")."""
    f = _guideline_pdf("wms", "backer-et-al-2023")
    report = {}
    read = "\n".join(ln.text for ln in ing.read_pdf(f, columns=True, report=report)[0] if ln.page == 7)
    assert "recommendaes" not in read and "recommendas and" not in read
    assert "Strong recommenda" in read
    assert 7 in report["columns_read"]


def test_a_jts_equipment_list_in_two_columns_is_read_one_column_at_a_time():
    """En Route Care Patient Packaging, p.10: interventions for all patients beside those if indicated."""
    f = _guideline_pdf("jts", "En_Route_Care_Patient_Packaging")
    report = {}
    lines = [ln.text for ln in ing.read_pdf(f, report=report)[0] if ln.page == 10]
    assert "GCS, and pupil assessment." in lines and "I&O documentation." not in " ".join(lines[:6])
    assert 10 in report["columns_read"]


def test_a_list_in_two_columns_above_a_table_is_read_by_column_and_the_table_row_by_row():
    """En Route Care Patient Packaging, p.11: "10cc Syringe" and "Blood tubing" sit side by side, above a
    Good | Better | Best table whose rows cross the gutter."""
    f = _guideline_pdf("jts", "En_Route_Care_Patient_Packaging")
    report = {}
    lines = [ln.text for ln in ing.read_pdf(f, report=report)[0] if ln.page == 11]
    assert not [t for t in lines if "Syringe" in t and "Blood tubing" in t]
    assert any("Blood tubing" in t for t in lines)
    assert 11 in report["columns_read"]


def test_a_table_of_three_columns_cannot_be_fixed_and_is_left_out_and_listed():
    """WMS tick-borne illness, p.7: signs | tests | treatment, read across; one gutter does not part it."""
    f = _guideline_pdf("wms", "ho-et-al-2021")
    report = {}
    lines = ing.read_pdf(f, columns=True, report=report)[0]
    assert 7 in report["left_out"] and not [ln for ln in lines if ln.page == 7]


def test_a_term_and_its_definition_read_across_is_a_table_not_mixed_columns():
    """WMS hyponatremia 2019, p.3: the definitions table, term | definition, is right read across."""
    f = _guideline_pdf("wms", "bennett-et-al-2020")
    report = {}
    lines = [ln.text for ln in ing.read_pdf(f, columns=True, report=report)[0] if ln.page == 3]
    assert any(t.startswith("Dilutional hyponatremia A potentially") for t in lines)
    assert 3 in report["tables_across"] and 3 not in report["columns_read"]


def test_the_build_report_lists_the_pages_read_by_column_and_left_out():
    f = _guideline_pdf("wms", "ho-et-al-2021")
    man = {r["file"]: r for r in json.loads((vp.home() / "downloads.json").read_text())["rows"]}
    _, rep = ing.ingest(man[f.name], f, "wms")
    assert 7 in rep["mixed_left_out"]


def test_a_numbered_list_with_a_hanging_indent_is_not_two_columns():
    lines = [_line([(60, 72), (90, 535)], 100 + 12 * i) for i in range(6)]
    for ln, mark in zip(lines, ["i.", "ii.", "iii.", "iv.", "v.", "vi."]):
        ln["chars"] = [{**c, "text": "a"} for c in ln["chars"]]
        k = sum(1 for c in ln["chars"] if c["x0"] < 75)
        ln["chars"][:k] = [{**ln["chars"][n], "text": mark[n] if n < len(mark) else "x"} for n in range(k)]
        ln["chars"] = [c for c in ln["chars"] if c["x0"] >= 75 or c["text"] != "x"]
    assert ing.mixed_gutter(lines) is None


def test_a_running_header_stays_whole_on_a_page_read_by_column():
    """Vascular Injury, p.5: "Vascular Injury    CPG ID: 46" is read whole, as on every other page."""
    f = _guideline_pdf("jts", "Vascular_Injury")
    report = {}
    lines = [ln.text for ln in ing.read_pdf(f, report=report)[0] if ln.page == 5]
    assert 5 in report["columns_read"] and "CPG ID: 46" not in lines


# ── a list marker set lower than its line (owner, 2026-12-18) ─────────────────────────────────────────────────────

def ch(text, x0, top, size=12.0, font="ArialMT"):
    return {"text": text, "x0": x0, "x1": x0 + 0.55 * size, "top": top, "bottom": top + size, "doctop": top,
            "y0": 800 - top - size, "y1": 800 - top, "size": size, "fontname": font, "upright": True}


def word(text, x0, top, **k):
    return [ch(t, x0 + 6.6 * i, top, **k) for i, t in enumerate(text)]


def test_a_lone_marker_set_lower_than_its_line_is_moved_onto_it():
    """SMOG p.48: the sub-bullet "o" (Courier New) sits 4.26 points below "Administer" (Arial), more than the
    3 points that make one line, so it was read as a line of its own after its text."""
    o = ch("o", 74.4, 258.36, font="CourierNewPSMT")
    chars = [o] + word("Administer", 92.4, 254.1)
    assert ing.snap_markers(chars) == 1
    assert (o["top"], o["bottom"], o["doctop"]) == (254.1, 266.1, 254.1) and o["y1"] == 800 - 254.1


def test_a_letter_inside_a_word_a_marker_on_its_line_or_a_marker_with_nothing_beside_it_stays():
    inword = word("Midazolam", 92.4, 254.1) + [ch("o", 92.4 + 6.6 * 9, 258.36)]       # touching the word
    near = [ch("o", 74.4, 255.5)] + word("Administer", 92.4, 254.1)                     # 1.4 points: one line
    alone = [ch("o", 74.4, 258.36)] + word("Administer", 300.0, 254.1)                 # nothing within reach
    for chars in (inword, near, alone):
        before = [dict(c) for c in chars]
        assert ing.snap_markers(chars) == 0 and chars == before


SIGNED = pathlib.Path(__file__).resolve().parents[1] / "v6_cards"


@pytest.mark.skipif(not SMOG.exists(), reason="the SMOG FY26 PDF is not on this machine")
def test_smog_seizure_and_limb_bleeding_signed_quotes_are_found_in_the_passages():
    """Seizure do_this[1] (p.48) and limb bleeding do_this[6] (p.27): the owner will not confirm these by eye; the
    build must find them word for word."""
    import v6_signed_check as sc
    row = {"title": "SMOG", "cpg_id": "", "listed_date": "26 Nov 2025", "file": SMOG.name}
    ps, rep = ing.ingest(row, SMOG, "smog")
    want = [q for q in sc.rc.card_quotes() if q.where in ("active_seizure.json/do_this[1]", "limb_bleeding.json/do_this[6]")
            and sc.source_of(q.cited)[0] == "smog"]
    assert len(want) == 2
    got = sc.check([{"file": SMOG.name, "page_start": p.page_start, "text": p.text} for p in ps], "smog",
                   quotes=want, confirmed=[])
    assert [r["pages"] for r in got["rows"]] == [[48], [27]]
    assert 48 in rep["markers_moved"] and 27 in rep["markers_moved"]


def test_a_marker_goes_to_its_own_line_not_the_line_below_that_starts_further_left():
    """SMOG p.29: "o" at 534.23 marks "Continue..." (530.31); "Target..." (543.11) starts 0.1 point further left."""
    o = ch("o", 82.0, 534.23, size=11.0, font="CourierNewPSMT")
    chars = [o] + word("Continue", 99.6, 530.31, size=11.0) + word("Target", 99.5, 543.11, size=11.0)
    assert ing.snap_markers(chars) == 1 and o["top"] == 530.31


def test_a_heading_on_the_next_line_under_a_marker_does_not_hold_it():
    """SMOG p.24: "High Voltage" (bold, 389.22) begins under the "o" (379.14) that marks "Adjust..." (375.22)."""
    o = ch("o", 74.4, 379.14, size=11.04, font="CourierNewPSMT")
    chars = [o] + word("Adjust", 91.9, 375.22, size=11.0) + word("High", 75.3, 389.22, size=11.0)
    assert ing.snap_markers(chars) == 1 and o["top"] == 375.22


# ── ruling 1c (owner, 2026-12-18): footnote letters, run-in headings and bullets cleaned at ingest ──

@pytest.mark.parametrize("lines, clean", [
    (["Collapsea", "Vomiting", "Seizuresa", "Comaa"], ["Collapse", "Vomiting", "Seizures", "Coma"]),
    (["urine output is variable.a,b It should not be relied on."], ["urine output is variable. It should not be relied on."]),
    (["Prevent Rewarming if Refreezing Is Possible", "If evacuation involves subfreezing exposure, do not rewarm."],
     ["Prevent Rewarming if Refreezing Is Possible.", "If evacuation involves subfreezing exposure, do not rewarm."]),
    ([" Perform a breathing assessment", " Check the airway"],
     ["Perform a breathing assessment.", "Check the airway"]),
    (["• Keep the casualty warm", "and dry at all times."], ["Keep the casualty warm", "and dry at all times."]),
    (["Give plasma and data are limited."], ["Give plasma and data are limited."]),          # real words stay
    (["Streptococcus pneumoniae and Salmonella enterica"], ["Streptococcus pneumoniae and Salmonella enterica"]),
    (["The Wilderness Medical Society Practice Guidelines for", "Treatment of Heat Illness, which were published in"],
     ["The Wilderness Medical Society Practice Guidelines for", "Treatment of Heat Illness, which were published in"]),
    (["Factor Impact", "Altitude Low"], ["Factor Impact", "Altitude Low"]),                  # a table header
    (["Chlorhexadine (Chlora-prep)."], ["Chlorhexadine (Chlora-prep)."]),
    (["Pathogen reductiona reductionb"], ["Pathogen reduction reduction"]),
    (["Tactical Combat Casualty Care", "guidelines recommend a tourniquet."],
     ["Tactical Combat Casualty Care", "guidelines recommend a tourniquet."]),            # a name that wraps
])
def test_lines_are_cleaned_at_ingest(lines, clean):
    assert ing.clean_lines(lines) == clean


def test_a_passage_is_cleaned_when_it_is_cut():
    sec = ing.Section("FROSTBITE FIELD CARE PRINCIPLES", [L(15, "Prevent Rewarming if Refreezing Is Possible"),
                                                         L(15, "If evacuation involves subfreezing exposure, do not "
                                                               "attempt to rewarm.")])
    assert ing.passages(sec)[0][1] == ("Prevent Rewarming if Refreezing Is Possible.\nIf evacuation involves "
                                       "subfreezing exposure, do not attempt to rewarm.")

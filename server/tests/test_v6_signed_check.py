"""Every pack build checks the signed quotes (owner, 2026-12-18): a signed quote not found in the build's passages
fails the build, unless it is on the owner's list of flowchart quotes confirmed by eye."""
import json
import pathlib

import pytest

import v6_signed_check as sc

PDF = "Wartime_Thoracic_Injury_26_Dec_2018_ID74.pdf"
CITED = "JTS CPG ID74, Wartime Thoracic Injury (26 Dec 2018)"


def quote(text, where="needle_decompression_card.json/do_this[0]", cited=CITED, page=2):
    return sc.rc.Quote(where, "line", cited, page, text)


def passage(text, page=2, file=PDF):
    return {"file": file, "page_start": page, "text": text}


PS = [passage("cover", 1), passage("Needle decompression should be performed with a large bore\n(14 gauge or larger) needle.")]


def test_a_signed_quote_found_in_the_passages_passes_with_its_page():
    got = sc.check(PS, "jts", quotes=[quote("• Needle decompression should be performed with a large bore (14 gauge")],
                   confirmed=[])
    assert got["missing"] == [] and got["rows"][0]["pages"] == [2]


def test_a_signed_quote_not_found_fails_the_build():
    with pytest.raises(sc.SignedQuoteMissing) as e:
        sc.check(PS, "jts", quotes=[quote("Apply a pelvic binder at the greater trochanters")], confirmed=[])
    assert "pelvic binder" in str(e.value)


def test_a_flowchart_quote_the_owner_confirmed_passes_but_only_with_the_same_words():
    q = quote("YES → Surgical airway (Cricothyroidotomy or tracheostomy).", where="Pocket procedure failed airway step FA3")
    ok = [{"where": q.where, "quote": q.quote, "file": PDF, "confirmed_by": "owner", "on": "2026-12-18"}]
    got = sc.check(PS, "jts", quotes=[q], confirmed=ok)
    assert got["missing"] == [] and got["rows"][0]["confirmed"]
    changed = quote("YES → Surgical airway (Cricothyroidotomy).", where=q.where)
    with pytest.raises(sc.SignedQuoteMissing):
        sc.check(PS, "jts", quotes=[changed], confirmed=ok)


def test_a_quote_whose_guideline_is_gone_from_the_build_fails():
    with pytest.raises(sc.SignedQuoteMissing):
        sc.check([], "jts", quotes=[quote("Needle decompression should be performed with a large bore")], confirmed=[])


def test_a_partial_build_checks_only_the_quotes_of_its_files():
    q = quote("Needle decompression should be performed with a large bore")
    assert sc.check([], "jts", quotes=[q], confirmed=[], files=["Other.pdf"])["rows"] == []


def test_quotes_of_another_pack_are_not_checked_here():
    q = quote("Seizure: administer midazolam", cited="U.S. Army Aeromedical Evacuation SMOG FY26")
    assert sc.check([], "jts", quotes=[q], confirmed=[])["rows"] == []


def test_a_quote_whose_citation_names_no_known_guideline_fails_every_build():
    with pytest.raises(sc.SignedQuoteMissing):
        sc.check(PS, "wms", quotes=[quote("anything at all here", cited="A guideline nobody mapped")], confirmed=[])


def test_no_pocket_procedures_means_the_signed_steps_cannot_be_checked_and_the_build_fails(monkeypatch):
    monkeypatch.setattr(sc.rc, "procedure_quotes", lambda: [])
    with pytest.raises(sc.SignedQuoteMissing) as e:
        sc.check(PS, "jts", confirmed=[])
    assert "Pocket" in str(e.value)


def test_the_result_is_written_beside_the_build(tmp_path):
    sc.check(PS, "jts", tmp_path, quotes=[quote("Needle decompression should be performed")], confirmed=[])
    assert json.loads((tmp_path / "signed_quotes.json").read_text())["rows"][0]["pages"] == [2]
    assert "Signed quotes" in (tmp_path / "signed_quotes.md").read_text()


def test_the_confirmed_list_is_the_owners_and_names_each_quote_whole():
    for c in sc.confirmed():
        assert {"where", "quote", "file", "confirmed_by", "on"} <= set(c) and c["confirmed_by"] == "owner"


def test_a_build_with_a_missing_signed_quote_is_never_indexed(tmp_path, monkeypatch):
    import v6_pack_ingest as ing
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(tmp_path))
    (tmp_path / "downloads.json").write_text(json.dumps({"rows": []}))
    monkeypatch.setattr(sc.rc, "card_quotes", lambda: [quote("Needle decompression should be performed")])
    monkeypatch.setattr(sc.rc, "procedure_quotes", lambda: [quote("x" * 20, where="Pocket procedure p step 1")])
    with pytest.raises(sc.SignedQuoteMissing):
        ing.build("jts", "b1")
    out = tmp_path / "jts" / "builds" / "b1"
    assert (out / "signed_quotes.json").exists() and not (out / "index").exists() and not (out / "pack.json").exists()


def test_the_confirmed_list_says_it_is_for_flowchart_quotes_only():
    about = json.loads(sc.CONFIRMED.read_text())["about"]
    assert about.startswith("Flowchart quotes only") and "the ingest is fixed" in about
def test_the_o_sub_bullet_is_a_bullet_mark_like_any_other():
    """SMOG's sub-bullet is the letter "o" (owner, 2026-12-18): the check passes over it as over "•"."""
    ps = [passage("Active Seizure\nAdminister Midazolam 5 mg IV"), passage("TQ as soon as possible if:\nNo presence of shock", 3)]
    got = sc.check(ps, "jts", quotes=[quote('"Active Seizure o Administer Midazolam"'),
                                      quote("if: o No presence of shock", page=3)], confirmed=[])
    assert [r["pages"] for r in got["rows"]] == [[2], [3]]
    assert sc.rc.squash("Seizure o Administer") == "seizureadminister"
    assert sc.rc.squash("Hello oral o2 to") == "hellooralo2to"            # o in a word, or not alone, stays


def test_a_passage_running_onto_the_next_page_is_found_on_the_signed_page():
    ps = [{"file": PDF, "page_start": 4, "page_end": 5, "text": "intro\nPressure dressings and junctional tourniquets"}]
    got = sc.check(ps, "jts", quotes=[quote("Pressure dressings and junctional tourniquets", page=5)], confirmed=[])
    assert 5 in got["rows"][0]["pages"]
    assert "not on the signed page: 0" in sc.report(got)


def test_the_owner_confirmed_seven_id39_flowchart_quotes_by_eye():
    """Owner, 2026-12-18: RSI steps 1, 2, 6 and 6b and failed airway FA3, FA4 and FA4C, by eye on ID39 p.28."""
    id39 = [c for c in sc.confirmed() if c["file"].endswith("_ID39.pdf")]
    got = sorted(c["where"] for c in id39)
    assert got == sorted(["Pocket procedure rsi step 1", "Pocket procedure rsi step 2", "Pocket procedure rsi step 6",
                          "Pocket procedure rsi step 6b", "Pocket procedure failed airway step FA3",
                          "Pocket procedure failed airway step FA4", "Pocket procedure failed airway step FA4C"])
    assert {(c["file"], c["page"], c["on"]) for c in id39} == {
        ("Airway_Management_in_Trauma_28_Jan_2026_ID39.pdf", 28, "2026-12-18")}


def test_the_owner_confirmed_the_adult_cardiac_arrest_quotes_by_eye_on_smog_p54():
    """Owner, 2026-12-21: SMOG FY26 p.54 is an image page; its 13 card quotes are confirmed by eye, with p.62's one
    quote and p.64's (the child card)."""
    smog = [c for c in sc.confirmed() if not c["file"].endswith("_ID39.pdf") and c["page"] not in (62, 64)]
    assert len(smog) == 13 and all(c["where"].startswith("adult_cardiac_arrest.json/") for c in smog)
    assert {(c["file"], c["page"], c["confirmed_by"], c["on"]) for c in smog} == {
        ("US_Army_Aeromedical_Evacuation_Standard_Medical_Operating_Guidelines_26NOV2025.pdf", 54, "owner", "2026-12-21")}


def test_smog_p62_is_on_the_by_eye_list_for_the_one_quote_the_card_cites():
    """SMOG FY26 p.62 is an image page too. The owner's merge of the card's PR confirms its one quote (2026-12-23)."""
    got = [c for c in sc.confirmed() if c["page"] == 62]
    assert [c["where"] for c in got] == ["not_breathing_with_pulse.json/do_this[7]"] and "HR \u2264 60 bpm" in got[0]["quote"]
    assert "the owner's merge" in got[0]["how"]

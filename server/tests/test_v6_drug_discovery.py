"""Drug discovery, a step of every pack build (owner, 2026-12-16): each drug-like word not in the vocabulary is
listed, the real drugs are added by name only, and a build fails when a word beside a dose unit is unknown."""
import json

import pytest

import v6_bench_check as bc
import v6_pack_ingest as ing

import v6_drug_discovery as dd  # noqa: E402


def P(text, scope="in"):
    return ing.Passage("wms", "A Guideline", "", "2024", "g.pdf", "Treatment", 3, 3, "text", text, scope)


# ── the vocabulary: names found by discovery, and names as a guideline writes them ──

@pytest.mark.parametrize("sentence,drug", [
    ("Start gabapentin for nerve pain.", "gabapentin"),
    ("Kcentra reverses warfarin.", "Kcentra"),
    ("Give FabAV for a pit viper bite.", "FabAV"),
])
def test_a_drug_found_by_discovery_is_a_drug(sentence, drug):
    assert drug in bc.drugs_named(sentence)


@pytest.mark.parametrize("sentence,drug", [
    ("Start norepinepherine for shock.", "norepinephrine"),     # misspelt in a JTS guideline
    ("Ancef IV before surgery.", "cefazolin"),                   # a brand
    ("The usual starting dose of voriconazoIe is weight based.", "voriconazole"),   # a misread letter
    ("Use EAIs for anaphylaxis.", "epinephrine"),
])
def test_a_name_as_the_guideline_writes_it_is_read_as_the_drug(sentence, drug):
    assert drug in [n.lower() for n in bc.drugs_named(sentence)]


# ── discovery ──

def test_an_unknown_word_beside_a_dose_fails_the_build():
    with pytest.raises(dd.DrugsUnknown) as e:
        dd.check([P("Give zorbitrex 40 mg by mouth twice a day.")])
    assert "zorbitrex" in e.value.words


def test_a_known_drug_beside_a_dose_passes():
    found = dd.check([P("Give acetazolamide 125 mg by mouth twice a day.")])
    assert found["unknown_beside_dose"] == {}


def test_a_reviewed_word_beside_a_dose_passes():
    some = next(iter(dd.reviewed()))
    dd.check([P(f"The {some} 40 mg dose is given.")])


def test_a_passage_that_is_not_served_is_not_read():
    dd.check([P("Give zorbitrex 40 mg by mouth twice a day.", scope="out:higher_role")])


def test_a_drug_like_word_is_listed_even_with_no_dose():
    found = dd.discover([P("Zorbimycin was studied in one trial.")])
    assert "zorbimycin" in found["drug_like"]


def test_a_known_drug_with_a_footnote_letter_glued_to_it_is_listed_apart():
    found = dd.discover([P("Ciprofloxacina is an alternative for tularemia in adults.")])
    assert found["glued_letter"]["ciprofloxacina"]["first"]["drug"].lower() == "ciprofloxacin"
    assert "horses" not in dd.discover([P("Horses were the source of the serum.")])["glued_letter"]


# ── a step of every build ──

def _home(tmp_path, monkeypatch, text):
    monkeypatch.setenv("EDGECDSS_LIBRARY_HOME", str(tmp_path))
    (tmp_path / "downloads.json").write_text(json.dumps({"rows": [
        {"pack": "wms", "out": False, "sha256": "x", "file": "g.pdf", "title": "A Guideline"}]}))
    monkeypatch.setattr(ing, "ingest", lambda row, path, pack: ([P(text)], {"pages": 1, "passages": 1}))
    monkeypatch.setattr(ing, "index", lambda ps, path: path.mkdir() or len(ps))


def test_a_build_with_an_unknown_word_beside_a_dose_fails_and_is_never_served(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch, "Give zorbitrex 40 mg by mouth twice a day.")
    with pytest.raises(dd.DrugsUnknown):
        ing.build("wms", "b1")
    out = tmp_path / "wms" / "builds" / "b1"
    assert not (out / "index").exists()                      # latest_build serves a build with an index only
    assert "zorbitrex" in (out / "drug_discovery.md").read_text()


def test_a_build_writes_its_drug_discovery_beside_its_report(tmp_path, monkeypatch):
    _home(tmp_path, monkeypatch, "Give acetazolamide 125 mg by mouth twice a day.")
    out = ing.build("wms", "b1")
    assert (out / "index").exists()
    assert json.loads((out / "drug_discovery.json").read_text())["unknown_beside_dose"] == {}

"""Drug name pairings approved by the owner (2026-12-21; review of 2026-12-18).

- The 119 pairings already in the vocabulary stand, except: "levo" is rejected and pairs with nothing; Zosyn is
  piperacillin + tazobactam and Bactrim is trimethoprim + sulfamethoxazole.
- glucose, magnesium, bicarbonate and HCO3 stay paired, but beside "level", "serum", "blood", "monitor" or "check"
  the word is a lab value, not a drug.
- The 28 new pairings are approved. OTFC stays apart from fentanyl. The combination brands (Percocet, Coartem,
  Malarone, ATNAA) get no dose tap.
- The 15 unpaired names stay unpaired.
"""
from __future__ import annotations

import json
import pathlib

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr

HERE = pathlib.Path(__file__).resolve().parents[1]
API = vr.pinned_api()
pytestmark = [pytest.mark.skipif(API is None, reason="no pinned Pocket checkout"),
              pytest.mark.skipif(not bc.available(), reason="the number check does not import")]

BEFORE, AFTER = "Assess the patient fully before treatment. ", " Reassess the patient after each step of care."


def ln():
    return lane.Lane(search=lambda q: [], model=None, api=API)


def screen(sentence, question="what do I do"):
    return ln().build_screen([lane.Chunk("Guideline", 3, BEFORE + sentence + AFTER)], question)


def rows(s):
    return {d.name.lower(): d for d in s.drugs}


def shown(s):
    return " ".join(f.text for f in s.findings)


def pairs():
    return json.loads((HERE / "v6_drug_pairings.json").read_text())


def test_the_approved_file_is_in_the_owners_name():
    p = pairs()
    assert p["approved_by"] == "Andrew Azelton (owner)" and p["approved_on"] == "2026-12-21"
    assert len(p["new_approved"]) == 28 and set(p["new_approved"]) - set(p["pairs"]) == {"OTFC"}
    assert p["rejected"] == ["levo"] and len(p["unpaired"]) == 15
    assert p["combination_no_tap"] == ["Percocet", "Coartem", "Malarone", "ATNAA"]


# ── levo: rejected ──
def test_levo_pairs_with_nothing_on_the_drug_list():
    assert ln()._pocket("levo") is None and ln().canon("levo") == "levo"
    assert "norepinephrine" not in rows(screen("Start levo for shock and titrate to the pressure goal."))


def test_a_medic_s_levo_is_not_sent_to_pocket_as_norepinephrine():
    assert vr.carried(API, API.names_a_drug("levo dose for septic shock")) == []


# ── the combinations ──
@pytest.mark.parametrize("brand,stub", [
    ("Zosyn", "Piperacillin + tazobactam: not in Pocket, dose not shown."),
    ("Bactrim", "Trimethoprim + sulfamethoxazole: not in Pocket, dose not shown."),
    ("Percocet", "Oxycodone + acetaminophen: not in Pocket, dose not shown."),
])
def test_a_combination_is_named_whole(brand, stub):
    s = screen(f"Give {brand} 1 tab PO every 8 hours for the infection or pain.")
    assert stub in shown(s), shown(s)


@pytest.mark.parametrize("sentence,parts", [
    ("Give Percocet 1 tab PO every 6 hours for pain.", {"acetaminophen", "oxycodone"}),
    ("Use the ATNAA autoinjector for nerve agent poisoning now.", {"atropine", "pralidoxime"}),
    ("Give Coartem 4 tabs PO for malaria.", {"artemether", "lumefantrine"}),
    ("Give Malarone 4 tabs PO daily for malaria.", {"atovaquone", "proguanil"}),
])
def test_a_combination_brand_gets_no_dose_tap(sentence, parts):
    lane_ = ln()
    s = lane_.build_screen([lane.Chunk("Guideline", 3, BEFORE + sentence + AFTER)], "what do I do")
    assert not parts & set(rows(s)), [d.line() for d in s.drugs]
    brand = sentence.split()[1] if not sentence.startswith("Use") else "ATNAA"
    assert lane_._pocket(brand) is None


def test_atnaa_is_named_as_its_two_parts():
    assert ln().canon("ATNAA") == "atropine + pralidoxime"


# ── the new pairings ──
@pytest.mark.parametrize("name,drug", [
    ("Ativan", "lorazepam"), ("Keppra", "levetiracetam"), ("tPA", "alteplase"), ("Penthrox", "methoxyflurane"),
    ("Sulfamylon", "mafenide"), ("Kcentra", "prothrombin complex concentrate (4-factor)"), ("Intralipid", "lipid emulsion"),
    ("Thyroxin", "levothyroxine"), ("cefalexin", "cephalexin"), ("RADIOGARDASE", "prussian blue"),
    ("Anavip", "crotalidae immune f(ab')2"), ("FabAV", "crotalidae polyvalent immune fab"),
])
def test_a_new_pairing_reads_the_name_as_its_drug(name, drug):
    assert ln().canon(name) == drug


def test_a_brand_s_stub_names_the_drug():
    s = screen("Give Ativan 2 mg IV for the seizure now.")
    assert "Lorazepam: not in Pocket, dose not shown." in shown(s), shown(s)


@pytest.mark.parametrize("name", ["D12.5", "D20W"])
def test_a_dextrose_concentration_is_dextrose_in_pocket(name):
    assert ln()._pocket(name) == "dextrose"


def test_otfc_stays_apart_from_fentanyl():
    lane_ = ln()
    assert lane_._pocket("OTFC") is None and lane_.canon("OTFC") != "fentanyl"
    assert "fentanyl" not in rows(screen("Give OTFC 800 mcg for pain if there is no IV access."))


# ── the lab-value rule ──
@pytest.mark.parametrize("sentence", [
    "Monitor magnesium and potassium levels every day.",
    "Check serum bicarbonate and replace losses as the gas shows.",
    "Check the blood glucose level and treat hypoglycemia.",
    "Trend the HCO3 level on each gas.",
])
def test_beside_a_lab_word_the_name_is_a_lab_value_not_a_drug(sentence):
    s = screen(sentence)
    assert sentence in shown(s), shown(s)                        # the sentence is shown, not removed as a dose
    assert not {"magnesium sulfate", "dextrose", "sodium bicarbonate"} & set(rows(s)), [d.line() for d in s.drugs]
    assert "not in Pocket, dose not shown" not in shown(s)


@pytest.mark.parametrize("sentence,stub", [
    ("Give magnesium 2 g IV over 15 minutes for torsades.", "Magnesium sulfate: ask for the dose."),
])
def test_given_as_a_drug_it_is_still_the_drug(sentence, stub):
    assert stub in shown(screen(sentence))


def test_glucose_to_give_is_still_dextrose():
    assert "dextrose" in rows(screen("Give glucose orally if the patient can swallow safely."))


# ── the unpaired names ──
@pytest.mark.parametrize("name", ["LMWH", "Tdap", "Bexsero", "PCECV", "Isovue", "Omnipaque", "esketamine", "cyanocobalamin",
                                  "clavulanate", "Tazobactam", "sulbactam", "Avibactam", "Vaborbactam", "Cilastatin",
                                  "ritonavir"])
def test_an_unpaired_name_stays_unpaired(name):
    lane_ = ln()
    assert lane_._pocket(name) is None and lane_.canon(name) == name.lower()

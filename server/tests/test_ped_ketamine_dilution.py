"""
EdgeCDSS — the paediatric ketamine push dilution is a prepared syringe.

OWNER RULING 2026-09-18 (#65). No guideline in the corpus states a ketamine
push dilution, so it is an owner declaration: 5 mg/mL, 1 mL of the 50 mg/mL
vial in 9 mL of normal saline, on the paediatric analgesia entry only. It
reaches the medic two ways once the vial is confirmed — CAUTIONS (recipe and
mL/kg, the push-dose epinephrine shape) and drawable()'s refusal; before that,
no mL at all (owner, 2026-10-24) — and is NOT a presentation in drug_concentrations.json, so the single-vial
brief line stays on and the volume audit never accepts 5 mg/mL as stocked.

The suite runs against the pinned test kit in conftest.py, where ketamine has
exactly one signed presentation, 50 mg/mL.

    cd server && ./run_unit_tests.sh
"""
import copy
import json
import os

import pytest

os.environ.setdefault("OPENAI_API_KEY", "test-offline")

import brief  # noqa: E402
import drug_concentrations as dcn  # noqa: E402
import drug_contracts as dc  # noqa: E402
import openai_client as oc  # noqa: E402

ANALGESIA = "moderate to severe pain / analgesia"


def _ctx(weight, ped=True):
    return oc.PatientContext(confirmed_weight_kg=weight, weight_source="stated",
                             route_preference="IV", is_pediatric=ped,
                             age_years=6.0 if ped else None)


def _section(card, name):
    return card.split(f"**{name}**")[1].split("**", 1)[0]


def _peds_entry():
    return next(e for e in dc.servable_entries()["ketamine"]
                if e["indication"] == ANALGESIA and e["route"] == "IV"
                and e["population"] == "peds")


# ── what the medic reads ─────────────────────────────────────────────────────

# Owner, 2026-10-24 (live log): no mL anywhere before the vial is confirmed.
# The dilution's recipe and mL/kg are mL lines, so they wait for the vial too;
# the brief no longer quotes "Dilute first — …: 1 mL — confirm vial".

def _confirmed(weight):
    ctx = _ctx(weight)
    ctx.confirmed_concentrations = {"ketamine": 50.0}
    return ctx


def test_25kg_unconfirmed_the_card_and_brief_give_mg_and_no_ml():
    card = oc.build_ketamine_analgesia_response(_ctx(25.0))
    assert "ketamine IV: 5 mg. NO VOLUME" in card
    cautions = _section(card, "CAUTIONS")
    assert "9 mL" not in cautions and "0.04 mL/kg" not in cautions
    assert oc.VOLUMES_AFTER_VIAL_LINE in cautions
    b = brief.build_brief(card, oc.MEDICATION_TERMS, weight_kg=25.0)["brief"]
    assert " mL" not in b.replace("mg/mL", ""), b


def test_25kg_confirmed_the_cautions_carry_the_dilution():
    card = oc.build_ketamine_analgesia_response(_confirmed(25.0))
    cautions = _section(card, "CAUTIONS")
    assert "5 mg/mL" in cautions and "1 mL of ketamine 50 mg/mL in 9 mL" in cautions
    assert "0.04 mL/kg" in cautions, "the mL/kg equivalence is missing"
    assert "OWNER-DECLARED dilution" in cautions
    assert oc.VOLUMES_AFTER_VIAL_LINE not in cautions
    # #195 ruling 2 (owner, 2026-10-28): a confirmed vial the dilution is made
    # from is diluted too, under 0.5 mL (K3).
    assert ("Draw 1 mL of 5mg/mL ketamine dilution IV (5 mg). Dilute first: 1 mL of "
            "50mg/mL ketamine in 9 mL normal saline.") in card, card


@pytest.mark.parametrize("weight", [10.0, 25.0, 50.0])
def test_unconfirmed_the_brief_never_states_a_volume(weight):
    card = oc.build_ketamine_analgesia_response(_ctx(weight))
    b = brief.build_brief(card, oc.MEDICATION_TERMS, weight_kg=weight)["brief"]
    assert "Dilute first" not in b and "At 50 mg/mL" not in b and "Diluted to" not in b
    assert "No volume — confirm concentration to compute volume." in b


def test_below_the_vial_floor_the_refusal_names_the_dilution():
    """10 kg: 2 mg is 0.04 mL of the vial, under the 0.05 mL floor."""
    card = oc.build_ketamine_analgesia_response(_confirmed(10.0))
    give = _section(card, "GIVE")
    assert "NO VOLUME" in give and "Draw" not in give
    assert "dilute first: 5 mg/mL (1 mL of 50 mg/mL + 9 mL normal saline)" in give
    assert "a dilution the kit has not declared" not in give


def test_an_adult_is_told_to_dilute_only_once_the_vial_is_confirmed():
    """Was "an adult is never told to dilute" (owner, 2026-09-18). #195 ruling 1
    (owner, 2026-10-28) declared the adult IV analgesia dilution; like the
    paediatric one, its recipe and volumes wait for the vial."""
    card = oc.build_ketamine_analgesia_response(_ctx(80.0, ped=False))
    assert "Dilute first" not in card and "5 mg/mL" not in card and "5mg/mL" not in card
    assert oc.VOLUMES_AFTER_VIAL_LINE in card
    b = brief.build_brief(card, oc.MEDICATION_TERMS, weight_kg=80.0)["brief"]
    assert "Dilute" not in b and "Diluted" not in b
    confirmed = _ctx(80.0, ped=False)
    confirmed.confirmed_concentrations = {"ketamine": 50.0}
    card = oc.build_ketamine_analgesia_response(confirmed)
    assert ("Draw 4 mL of 5mg/mL ketamine dilution IV (20 mg). Dilute first: 1 mL of "
            "50mg/mL ketamine in 9 mL normal saline.") in card, card


def test_an_entry_without_a_dilution_keeps_the_old_refusal():
    assert "a dilution the kit has not declared" in dcn.drawable(0.01)[1]


# ── the fence ────────────────────────────────────────────────────────────────

def test_the_volume_audit_does_not_accept_the_dilution_as_a_stocked_strength():
    text = "- Draw 1 mL of 5mg/mL ketamine IV (5mg). Indication: analgesia."
    out, issues = oc.audit_volume_lines(text)
    assert issues and "not a declared concentration" in issues[0]
    assert "1 mL of 5mg/mL" not in out


def test_no_declared_dilution_is_a_presentation_in_any_concentration_file():
    """The example file always, and the deployment file when this machine has
    one (it is gitignored, so a clean checkout does not). A prepared syringe
    listed as a presentation would switch off the single-vial brief line and
    let the audit accept it as stocked."""
    dilutions = {(n, e["push_dilution"]["concentration_mg_ml"])
                 for n, es in dc.servable_entries().items() for e in es
                 if e.get("push_dilution")}
    assert dilutions, "no entry declares a push dilution — this test guards nothing"
    here = os.path.dirname(dc.__file__)
    files = ["drug_concentrations.example.json"]
    if os.path.exists(os.path.join(here, "drug_concentrations.json")):
        files.append("drug_concentrations.json")
    for fname in files:
        with open(os.path.join(here, fname)) as f:
            entries = json.load(f)["entries"]
        for entry in entries:
            for p in entry.get("presentations", []):
                assert (entry["generic_name"], p.get("concentration_mg_ml")) not in dilutions, \
                    f"{fname}: the {entry['generic_name']} push dilution is declared as a presentation"


def test_a_recipe_is_quoted_only_against_the_vial_it_was_written_for():
    dil = dc.push_dilution(_peds_entry())
    assert dcn._dilution_for(dil, 50.0) is dil
    assert dcn._dilution_for(dil, 10.0) is None, \
        "1 mL of a 10 mg/mL vial in 9 mL is 1 mg/mL, not 5"
    assert "dilute first" not in dcn.volume_refusal(
        "ketamine", 0.1, {"ketamine": 50.0}, dilution={**dil, "from_concentration_mg_ml": 10.0})


def _drug_with(dilution):
    drug = copy.deepcopy(dc.DRUGS["ketamine"])
    entry = copy.deepcopy(_peds_entry())
    entry["push_dilution"] = dilution
    return drug, entry


def test_a_dilution_that_does_not_add_up_is_refused():
    drug, entry = _drug_with({**_peds_entry()["push_dilution"], "diluent_ml": 4.0})
    ok, why = dc.entry_is_servable(entry, drug)
    assert not ok and "does not add up" in why


def test_a_dilution_at_a_stocked_strength_is_refused():
    """WHO lists ketamine at 10 mg/mL: a 10 mg/mL syringe reads as a vial."""
    drug, entry = _drug_with({**_peds_entry()["push_dilution"],
                              "concentration_mg_ml": 10.0, "diluent_ml": 4.0})
    ok, why = dc.entry_is_servable(entry, drug)
    assert not ok and "stocked strength" in why


def test_an_unsigned_dilution_is_refused():
    drug, entry = _drug_with({**_peds_entry()["push_dilution"], "declared_by": "script"})
    ok, why = dc.entry_is_servable(entry, drug)
    assert not ok and "authorised signer" in why


@pytest.mark.parametrize("name,entry", [
    (n, e) for n, es in dc.servable_entries().items() for e in es
    if e.get("push_dilution")])
def test_every_declared_dilution_is_stated_in_the_serve_cautions(name, entry):
    """The record and the words the medic reads must say the same thing."""
    dil = entry["push_dilution"]
    served = " ".join(dc.serve_cautions(entry))
    assert f"{dil['concentration_mg_ml']:g} mg/mL" in served
    per_kg = entry["dose_range"]["min"] / dil["concentration_mg_ml"]
    assert f"{per_kg:g} mL/kg" in served, f"{name}: no mL/kg equivalence"

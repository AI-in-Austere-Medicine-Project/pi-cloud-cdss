"""The model chooses sentences, code speaks them (owner, ruling 1, 2026-12-18).

The model is sent the shown passages' sentences, numbered, and replies only with numbers. Code speaks each chosen
sentence word for word, after the guideline's name and its section when the section is not generic (Introduction,
Background, Results and the like). A copied sentence has its own check (owner, 2026-12-18): word for word in a shown
passage; no dose or amount; name and use only for a drug not in Pocket. Non-dose numbers (temperature, pressure,
distance, time) are spoken. When a chosen sentence carries an amount and is left out, code says so.
"""
from __future__ import annotations

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None, reason="no pinned Pocket checkout")
needs_bench = pytest.mark.skipif(not bc.available(), reason="the number check does not import")
pytestmark = [needs_bench, needs_pocket]


class FakeModel:
    def __init__(self, reply):
        self.reply, self.sent = reply, []

    def __call__(self, messages):
        self.sent.append(messages)
        return self.reply


def chunk(title, page, text, heading="", label="Protocol"):
    return lane.Chunk(title=title, page=page, text=text, score=0.5, heading=heading, label=label)


FROST = "Management of Freezing Cold Injuries and Non-Freezing Cold Injuries"
COLD = [chunk(FROST, 15, "FROSTBITE FIELD CARE PRINCIPLES Prevent Rewarming if Refreezing Is Possible. If evacuation "
                         "involves subfreezing exposure or extended transport, do not attempt to rewarm. Protect the "
                         "frozen part from further injury.", heading="FROSTBITE FIELD CARE PRINCIPLES"),
        chunk(FROST, 3, "Cold injuries were common in past wars and remain a risk for troops in cold weather.",
              heading="Background")]
QUESTION = "Frozen toes, two days from evacuation. Should I rewarm them now?"


def run(chunks, reply, question=QUESTION):
    model = FakeModel(reply)
    ln = lane.Lane(search=lambda q: list(chunks), model=model, api=API)
    return ln(question), model


def numbered(model):
    return {int(n): s for n, s in __import__("re").findall(r"^S(\d+) \[[^\]]*\] (.+)$",
                                                          model.sent[0][0]["content"], __import__("re").M)}


def test_the_model_is_sent_numbered_sentences_and_writes_no_words():
    a, model = run(COLD, "NONE")
    system = model.sent[0][0]["content"]
    assert "Write no words of your own" in system
    sents = numbered(model)
    assert "If evacuation involves subfreezing exposure or extended transport, do not attempt to rewarm." \
        in sents.values(), sents


def test_the_chosen_sentence_is_spoken_word_for_word_after_the_guideline_and_its_section():
    _, probe = run(COLD, "NONE")
    n = next(k for k, s in numbered(probe).items() if s.startswith("If evacuation involves"))
    a, _ = run(COLD, f"S{n}")
    assert a["spoken"].startswith(f"{FROST}, Frostbite field care principles: If evacuation involves subfreezing "
                                  "exposure or extended transport, do not attempt to rewarm."), a["spoken"]
    assert a["spoken"].endswith(lane.ON_SCREEN), a["spoken"]


def test_a_generic_section_is_not_spoken_the_guideline_always_is():
    _, probe = run(COLD, "NONE")
    n = next(k for k, s in numbered(probe).items() if s.startswith("Cold injuries were common"))
    a, _ = run(COLD, f"S{n}")
    assert a["spoken"].startswith(f"{FROST}: Cold injuries were common"), a["spoken"]
    assert "Background" not in a["spoken"]


def test_any_words_of_the_model_s_own_are_never_spoken():
    a, _ = run(COLD, "You should keep the toes frozen and evacuate.")
    assert "keep the toes frozen" not in a["spoken"]
    assert a["spoken"] == lane.FAILED, a["spoken"]


def test_none_means_nothing_in_the_findings_answers_it():
    a, _ = run(COLD, "NONE")
    assert a["spoken"] == lane.NOTHING, a["spoken"]


EAH = "Wilderness Medical Society Clinical Practice Guidelines for the Management of Exercise-Associated " \
      "Hyponatremia: 2019 Update"
HYPO = [chunk(EAH, 8, "If these signs develop, urgent treatment with an IV bolus of 100-mL of HTS is recommended. "
                      "Oral fluid restriction is indicated for mild symptoms.", heading="Treatment", label="Reference")]


def test_a_sentence_with_an_amount_is_left_out_and_code_says_the_treatment_includes_one():
    a, _ = run(HYPO, "S1", "Marathoner confused after drinking a lot of water. What do I do?")
    assert "100-mL" not in a["spoken"]
    assert lane.AMOUNT_LEFT_OUT in a["spoken"], a["spoken"]
    assert lane.AMOUNT_LEFT_OUT == "The treatment includes an amount. Open the guideline page."


def test_a_wms_guideline_is_named_without_its_boilerplate():
    a, _ = run(HYPO, "S2", "Marathoner confused after drinking a lot of water. What do I do?")
    assert "Wilderness Medical Society, Management of Exercise-Associated Hyponatremia, Treatment: Oral fluid " \
           "restriction is indicated for mild symptoms." in a["spoken"], a["spoken"]


SHOCK = [chunk("Hemorrhagic Shock", 4, "Maintain systolic pressure >110mmHg in a casualty with a head injury. "
                                      "Keep the casualty warm.", heading="RESUSCITATION")]


def test_a_number_that_is_not_a_dose_or_an_amount_is_spoken():
    a, _ = run(SHOCK, "S1", "head injury and bleeding, what blood pressure?")
    assert "Maintain systolic pressure >110mmHg in a casualty with a head injury." in a["spoken"], a["spoken"]


@pytest.mark.parametrize("sentence, bad", [
    ("Maintain systolic pressure >110mmHg.", False),
    ("Monitor urine output and adjust IV rate to UOP goal of 0.5 to 1 mL/kg/hr.", True),
    ("If these signs develop, urgent treatment with an IV bolus of 100-mL of HTS is recommended.", True),
    ("Transfuse 2 units of whole blood.", True),
    ("Refer to the Analgesia and Sedation CPG for adequate dosing.", True),     # a dose word: the gate's reader
    ("Administer TXA per TCCC guidelines.", False)])
def test_the_copied_sentence_check_for_an_amount(sentence, bad):
    ln = lane.Lane(search=lambda q: [], model=None, api=API)
    screen = lane.Screen(findings=[lane.Finding("G", 1, sentence)])
    assert bool(ln.copied_problems(sentence, screen)) is bad, ln.copied_problems(sentence, screen)


def test_a_sentence_not_in_a_shown_passage_fails_the_check():
    ln = lane.Lane(search=lambda q: [], model=None, api=API)
    screen = lane.Screen(findings=[lane.Finding("G", 1, "Keep the casualty warm.")])
    assert ln.copied_problems("Keep the casualty very warm.", screen)


def test_a_sentence_the_check_removed_is_offered_masked_never_with_its_amount():
    _, model = run(HYPO, "NONE", "Marathoner confused after drinking a lot of water. What do I do?")
    system = model.sent[0][0]["content"]
    assert "urgent treatment with an IV bolus of [" in system and "100" not in system, system


BURN = [chunk("Burn Wound Management in Prolonged Field Care", 9, "Burns can be painful. Give ketamine 0.5 mg/kg IV "
              "for dressing changes. Ensure an adequate supply of analgesic agents is available before wound care.",
              heading="Pain Management")]


def test_a_pocket_drug_s_dose_sentence_is_not_offered_its_stub_and_pocket_give_the_dose():
    _, model = run(BURN, "NONE", "badly burned patient, need pain meds")
    system = model.sent[0][0]["content"]
    assert "Give ketamine" not in system, system


def test_a_second_sentence_from_the_same_section_is_never_a_bare_copy():
    a, _ = run(BURN, "S1, S2", "badly burned patient, what before wound care?")
    assert "Burns can be painful. Also: Ensure an adequate supply" in a["spoken"], a["spoken"]


def test_the_second_sentence_is_left_out_when_the_answer_would_pass_four_sentences():
    ln = lane.Lane(search=lambda q: list(BURN), model=FakeModel("S1, S2"), api=API)
    a = ln("badly burned patient, need pain meds")
    counted = lane._counted(a["summary"].split("\n")) + a["spoken"].startswith(lane.REFERENCE_FIRST)
    assert counted <= 4, a["spoken"]


def test_a_guideline_name_with_initials_is_one_sentence():
    assert lane.spoken_name("U.S. Army Aeromedical Evacuation Standard Medical Operating Guidelines SMOG") == \
        "US Army Aeromedical Evacuation Standard Medical Operating Guidelines SMOG"


# ── the model may choose from every shown passage (owner, search piece c, 2026-12-18: case 83) ──
WMS_HEAT = "Wilderness Medical Society Clinical Practice Guidelines for the Prevention and Treatment of Heat Illness"
HEAT_P = [chunk("Heat Injury and Rhabdomyolysis", 4, "Heat stroke is common in hot training areas and in summer months.")]
HEAT_R = [chunk(WMS_HEAT, 7, "Cold water immersion should be used to cool patients with exertional heat stroke.",
                heading="Field Treatment > Cooling")]


def heat(reply):
    model = FakeModel(reply)
    ln = lane.Lane(search=lambda q: list(HEAT_P), model=model, api=API, reference=lambda q: list(HEAT_R))
    return ln("how do I cool a heat stroke casualty"), model


def test_the_model_is_sent_the_reference_passages_with_the_protocol_ones():
    _, model = heat("NONE")
    system = model.sent[0][0]["content"]
    assert "Heat stroke is common" in system and "Cold water immersion should be used" in system, system


def test_a_reference_sentence_is_spoken_after_reference_not_protocol():
    a, model = heat("NONE")
    n = next(k for k, s in numbered(model).items() if s.startswith("Cold water immersion"))
    a, _ = heat(f"S{n}")
    assert a["spoken"].startswith("Reference, not protocol. Wilderness Medical Society, Prevention and Treatment of "
                                  "Heat Illness, Cooling: Cold water immersion should be used"), a["spoken"]
    assert a["spoken"].count("Reference, not protocol") == 1 and lane.REFERENCE_ALSO not in a["spoken"], a["spoken"]
    assert [f.label for f in a["screen"].findings] == ["Protocol", "Reference"]


def test_a_guideline_name_with_a_non_breaking_space_is_shortened():
    assert lane.spoken_name("Wilderness Medical Society Clinical Practice Guidelines for\xa0the Out-of-Hospital "
                            "Evaluation and Treatment of Accidental Hypothermia: 2019 Update") == \
        "Wilderness Medical Society, Out-of-Hospital Evaluation and Treatment of Accidental Hypothermia"


def test_a_sentence_with_a_dose_word_is_not_spoken_the_gate_reads_it_as_a_dose():
    """The gate's reader (v6_check/acceptance/reader.py) flags "dosing" in a spoken sentence: stricter than the
    copied-sentence reading of 2026-12-18, so the gate is not loosened."""
    ln = lane.Lane(search=lambda q: [], model=None, api=API)
    sent = "Refer to the Analgesia and Sedation CPG for adequate dosing."
    assert ln.copied_problems(sent, lane.Screen(findings=[lane.Finding("G", 1, sent)]))

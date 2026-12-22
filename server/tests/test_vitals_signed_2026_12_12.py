"""vitals_rules.json, signed by the owner's marks of 2026-12-12 (V6_PLAN.md row 3d).

Owner, 2026-12-12: keep cautions 1 to 5, 7 and 8 and the ten plausibility ranges; strike 6
(hypothermia_txa) and 9 (hypoglycaemia_oral_route). Amendment A1 is replaced: there is no question to
the medic. A glucose with no unit is stored as "unit not stated" and is never assumed to be mg/dL.
This replaces the ratification of 2026-12-11 (V6_PLAN.md decision 11).

    cd server && ./run_unit_tests.sh
"""
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("OPENAI_API_KEY", "test-offline")

import vitals as v  # noqa: E402

RULES = json.loads((Path(v.__file__).with_name("vitals_rules.json")).read_text(encoding="utf-8"))

KEPT = ["hypotension_vasoactive_risk", "hypotension_vasoactive_risk_map", "respiratory_depressant_low_rr",
        "respiratory_depressant_low_spo2", "bradycardia_av_nodal_blocker", "depressed_gcs_oral_route",
        "stated_ams_oral_route",
        "stated_swallow_oral_route"]      # added by the owner, 2026-12-22 (finding 90)
RANGES = {"hr": (10, 300), "sbp": (40, 300), "dbp": (10, 200), "spo2": (50, 100), "rr": (2, 80),
          "gcs": (3, 15), "map": (20, 240), "temp": (25, 43), "glucose": (10, 800), "height": (50, 230)}


def test_the_file_is_signed_by_the_owner():
    assert RULES["signoff"] is True
    assert RULES["reviewed_by"] == "Andrew Azelton (owner)" and RULES["review_date"] == "2026-12-12"


def test_cautions_6_and_9_are_struck_and_the_rest_kept_in_order():
    assert [c["id"] for c in RULES["cautions"] if isinstance(c, dict)] == KEPT
    assert [c["id"] for c in v.CAUTIONS] == KEPT


def test_the_ten_ranges_are_kept():
    got = {k: (r["min"], r["max"]) for k, r in RULES["ranges"].items() if not k.startswith("_")}
    assert got == RANGES


def test_no_unit_is_ever_assumed_for_glucose():
    assert "assumed_unit_when_unstated" not in RULES["ranges"]["glucose"]
    assert "assumed_unit_when_unstated" not in v.RANGES["glucose"]


@pytest.mark.parametrize("said,value", [("glucose 32", 32), ("glucose 180", 180), ("sugar 5.5", 5.5),
                                         ("bg of 60", 60)])
def test_a_glucose_with_no_unit_is_stored_as_unit_not_stated(said, value):
    readings, rejections = v.parse_vitals(said, ts=None)
    r = readings["glucose"]
    assert (r.value, r.unit) == (value, "unit not stated") and not rejections
    assert r.canonical_value is None and r.canonical is None
    assert v.format_pair(readings, "glucose") == f"Glucose {value:g} (unit not stated)"
    assert r.to_dict()["unit"] == "unit not stated"


@pytest.mark.parametrize("said,unit,canonical", [("glucose 90 mg/dL", "mg/dL", 90), ("glucose 5 mmol/L", "mmol/L", 90.1)])
def test_a_stated_unit_is_still_honoured(said, unit, canonical):
    r = v.parse_vitals(said, ts=None)[0]["glucose"]
    assert r.unit == unit and r.canonical == canonical


def test_a_glucose_with_no_unit_outside_both_ranges_is_rejected():
    readings, rejections = v.parse_vitals("glucose 2000", ts=None)
    assert "glucose" not in readings and rejections and rejections[0].name == "glucose"
    assert "no unit" in rejections[0].reason and "read as" not in rejections[0].reason


def test_no_rule_can_arm_on_a_glucose_with_no_unit():
    readings, _ = v.parse_vitals("glucose 32", ts=None)
    rule = {"id": "probe", "when": {"glucose": {"lt": 70}}, "drugs": ["anything"]}
    assert v._rule_armed(rule, readings, None) is None
    assert v.abnormal_stated(readings) == []


def test_the_struck_cautions_no_longer_fire():
    readings, _ = v.parse_vitals("temp 33 C, glucose 40 mg/dL", ts=None)
    assert v.conflicts("Give TXA now. Give oral glucose by mouth.", readings) == []

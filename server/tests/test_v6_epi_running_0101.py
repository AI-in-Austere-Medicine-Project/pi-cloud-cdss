"""With the anaphylaxis card open, only a plain request skips "IM or infusion?" (2027-01-01). "Epi drip running" read back a new
infusion: a drug reported as running or given is asked about, as before."""
from __future__ import annotations

import pytest

import v6_router as vr
from test_v6_listening_0101 import last, needs_pocket

OPEN = "anaphylaxis, 50 year old, 80 kg"


@needs_pocket
@pytest.mark.parametrize("said", ["epi drip running", "we started an epi drip", "epi drip is going", "epi drip hung", "he's on an epi drip", "epi infusion started",
                                  "started the epi drip", "epi drip wide open", "IM epi on board", "medic did IM epi", "epi IM times two",
                                  "epi drip ran out", "stop the epi drip", "hold the epi drip", "epi drip since ten minutes ago"])
def test_a_report_is_not_read_back(said):
    a = last(OPEN, said)["spoken"]
    assert "Confirm?" not in a, a


@needs_pocket
@pytest.mark.parametrize("said", ["Epi IM", "epinephrine IM", "IM epi", "epi I.M.", "IM epinephrine please", "epinephrine infusion", "epi drip",
                                  "start an epi drip", "give IM epi now", "draw up IM epi", "epi drip, 80 kg", "okay, epi drip"])
def test_a_request_goes_to_its_read_back(said):
    a = last(OPEN, said)["spoken"]
    assert a != vr.ASK_EPI and "Confirm?" in a, a

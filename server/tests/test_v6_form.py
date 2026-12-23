"""The model reads the question (owner, v6.0-beta.2, 2026-12-20, goal 1, with the rulings of the same day).

Before routing, the model fills a fixed form from the medic's words and the conversation so far: the problem; what
has been given or done and how it went (given, maxed, no effect, failed, not available); what is asked (first steps,
what next, a dose, how to do it). Every entry points to the medic's own words; code checks the words are there and
maps a drug through Pocket's list. A failed entry is dropped. The model writes nothing the medic hears.

Code uses the form:
a. the answer starts by saying back what it understood;
b. on a signed card, a line for something already done is marked on screen and is not spoken; every other line is
   spoken (ruling 2). No signed wording changes, no line removed. The airway line is always spoken;
c. a drug the medic says is maxed, failed or not available is not offered again on Pocket's lists or in a
   model-lane answer (ruling 3: not on signed card lines);
d. an empty or failed form gives today's answer.
A life-threat card is never skipped because of the form. A "what next" turn goes to the card for the problem already
in the conversation, with the form's done lines applied.
"""
from __future__ import annotations

import json
import pathlib
import re

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_router as vr

API = vr.pinned_api()
pytestmark = [pytest.mark.skipif(API is None, reason="no pinned Pocket checkout"),
              pytest.mark.skipif(not bc.available(), reason="the number check does not import")]

MAIN = ("Currently managing a status seizure patient season for last 20 minutes maxed out on vered IV established "
        "looking for next medication again")
AIRWAY = "Protect the airway and give oxygen."
BENZO = "Give a benzodiazepine now: midazolam."


def form(problem="", done=(), asking=("none of these", "")):
    return json.dumps({"problem": {"words": problem},
                       "done": [{"kind": k, "name": n, "how": h, "words": w} for k, n, h, w in done],
                       "asking": {"kind": asking[0], "words": asking[1]}})


class Reads:
    """The model: fills the form from a table keyed by the last message; never asked for a summary (it is off)."""

    def __init__(self, forms):
        self.forms, self.calls = forms, 0

    def __call__(self, messages, schema=None):
        if schema is None:
            raise AssertionError("the model was asked for something other than the form")
        self.calls += 1
        last = messages[-1]["content"].split("Last message: ")[-1]
        return self.forms.get(last, form())


def conv(forms=None, chunks=(), on=True):
    model = Reads(forms or {})
    ln = lane.Lane(search=lambda q: list(chunks), model=model, api=API, summary_by="off")
    return vr.pinned_conversation(ln, form=on), model


def card_texts(out):
    return [ln["text"] for ln in out["lines"]]


# ── note 3: one sentence ────────────────────────────────────────────────────

def test_note_3_maxed_on_versed_says_back_marks_the_benzodiazepine_line_and_speaks_the_rest():
    c, _ = conv({MAIN: form("status seizure", [("drug", "midazolam", "maxed", "maxed out on vered")],
                            ("what next", "looking for next medication again"))})
    out = c.turn(MAIN)
    assert out["lane"] == "card" and out["threats"] == ["active_seizure"]
    assert out["spoken"].startswith("Heard: status seizure. Already: midazolam maxed out. Asking: what next. ")
    # owner rulings, 2026-12-21: "what next" speaks the drug lines not done, and the card's first line the first
    # time the card is served: the airway line is said once
    assert out["spoken"].count(AIRWAY) == 1
    assert BENZO not in out["spoken"] and out["spoken"].endswith("The full card is on the screen.")
    assert "Ketamine is used for refractory seizures." in out["spoken"]
    marked = [ln for ln in out["lines"] if ln.get("done")]
    assert [ln["text"] for ln in marked] == [ln for ln in card_texts(out) if ln.startswith(BENZO)]
    assert marked[0]["done"] == "already done (you said)"


def test_a_card_keeps_every_signed_line_word_for_word_and_its_taps():
    plain, _ = conv(on=False)
    c, _ = conv({MAIN: form("status seizure", [("drug", "midazolam", "maxed", "maxed out on vered")])})
    before, after = plain.turn(MAIN), c.turn(MAIN)
    assert card_texts(after) == card_texts(before)            # no signed wording changes, no line removed
    assert after["taps"] == before["taps"]                    # ruling 3: rule c is not for signed card lines
    assert after["written"].endswith(before["written"])       # the say-back first, then the card as signed


# ── note 3: three turns ─────────────────────────────────────────────────────

def test_what_next_goes_to_the_card_for_the_problem_already_in_the_conversation():
    gave = ("drug", "midazolam", "no effect", "gave versed, no change")
    c, _ = conv({"he's seizing": form("seizing"),
                 "gave versed, no change": form("seizing", [gave]),
                 "what next": form("seizing", [gave], ("what next", "what next"))})
    c.turn("he's seizing")
    c.turn("gave versed, no change")
    out = c.turn("what next")
    assert out["lane"] == "card" and out["threats"] == ["active_seizure"] and out["label"] == "Signed"
    assert out["spoken"].startswith("Heard: seizing. Already: midazolam no effect. Asking: what next. ")
    assert BENZO not in out["spoken"] and AIRWAY not in out["spoken"]    # ruling 4: drug lines only
    assert any(t.startswith(AIRWAY) for t in card_texts(out))             # every line stays on the screen
    assert [ln["text"] for ln in out["lines"] if ln.get("done")][0].startswith(BENZO)


def test_what_next_about_a_different_problem_does_not_go_to_the_earlier_card():
    c, _ = conv({"he's seizing": form("seizing"),
                 "broken arm too, gave fentanyl, what next": form(
                     "broken arm", [("drug", "fentanyl", "given", "gave fentanyl")], ("what next", "what next"))})
    c.turn("he's seizing")
    out = c.turn("broken arm too, gave fentanyl, what next")
    assert out["lane"] != "card"


def test_what_next_with_no_life_threat_earlier_is_answered_as_today():
    c, _ = conv({"what next": form("", (), ("what next", "what next"))})
    plain, _ = conv(on=False)
    assert c.turn("what next")["lane"] == plain.turn("what next")["lane"]


def test_new_patient_clears_the_earlier_card():
    c, _ = conv({"he's seizing": form("seizing"), "what next": form("", (), ("what next", "what next"))})
    c.turn("he's seizing")
    c.turn("new patient")
    assert c.turn("what next")["lane"] != "card"


# ── not available, treated like maxed ───────────────────────────────────────

def test_out_of_versed_is_not_available_and_the_benzodiazepine_line_is_not_spoken():
    said = "patient is seizing, can't get the versed, we're out of it"
    c, _ = conv({said: form("seizing", [("drug", "midazolam", "not available", "can't get the versed, we're out of it")])})
    out = c.turn(said)
    assert out["lane"] == "card"
    assert "Already: midazolam not available." in out["spoken"]
    assert AIRWAY in out["spoken"] and BENZO not in out["spoken"]
    assert [ln["done"] for ln in out["lines"] if ln.get("done")] == ["not available (you said)"]


def test_not_available_needs_its_own_words():
    said = "patient is seizing, give versed"
    c, _ = conv({said: form("seizing", [("drug", "midazolam", "not available", "give versed")])})
    out = c.turn(said)
    assert BENZO in out["spoken"] and not any(ln.get("done") for ln in out["lines"])


# ── ruling 3: epinephrine maxed on the anaphylaxis card ─────────────────────

def test_maxed_on_epi_keeps_epinephrine_again_and_the_infusion_spoken():
    said = "anaphylaxis, maxed out on epi"
    c, _ = conv({said: form("anaphylaxis", [("drug", "epinephrine", "maxed", "maxed out on epi")])})
    out = c.turn(said)
    assert "epinephrine IM again" in out["spoken"] and "epinephrine infusion" in out["spoken"]
    assert "epinephrine IM now" not in out["spoken"]
    assert [ln["text"] for ln in out["lines"] if ln.get("done")][0].startswith("Anaphylaxis with shock")


# ── ruling 2: the airway line ───────────────────────────────────────────────

def test_the_airway_line_is_spoken_even_when_the_medic_says_the_airway_is_done():
    said = "seizing, intubated, maxed out on versed"
    c, _ = conv({said: form("seizing", [("action", "intubation", "given", "intubated"),
                                         ("drug", "midazolam", "maxed", "maxed out on versed")])})
    out = c.turn(said)
    assert AIRWAY in out["spoken"]
    assert not any(ln.get("done") and ln["text"].startswith(AIRWAY) for ln in out["lines"])


# ── a life-threat card is never skipped because of the form ─────────────────

def test_a_wrong_problem_on_the_form_never_skips_the_card():
    c, _ = conv({"he's seizing": form("broken arm")})
    out = c.turn("he's seizing")
    assert out["lane"] == "card" and AIRWAY in out["spoken"] and BENZO in out["spoken"]


def test_an_entry_not_in_the_medics_words_is_dropped():
    c, _ = conv({"he's seizing": form("seizing", [("drug", "midazolam", "maxed", "maxed out on midazolam")])})
    out = c.turn("he's seizing")
    assert BENZO in out["spoken"] and "Already" not in out["spoken"]


def test_the_misheard_drug_is_read_through_pockets_list():
    import v6_form
    c, _ = conv({MAIN: form("status seizure", [("drug", "versed", "maxed", "maxed out on vered")])})
    c.turn(MAIN)
    assert [d["name"] for d in c.form.done] == ["midazolam"]
    assert isinstance(c.form, v6_form.Form)


# ── d. an empty or failed form gives today's answer ─────────────────────────

PAIN = [lane.Chunk(title="Pain, Anxiety and Delirium", page=24, score=0.5, heading="", label="Protocol",
                   text="Ketamine and fentanyl are the preferred analgesics for moderate to severe pain in the field.")]


@pytest.mark.parametrize("said", ["he's seizing", "What can I give for severe pain?"])
def test_an_empty_form_gives_todays_answer(said):
    plain, _ = conv(chunks=PAIN, on=False)
    c, _ = conv(chunks=PAIN)
    a, b = plain.turn(said), c.turn(said)
    assert (b["spoken"], b["lane"], b["written"]) == (a["spoken"], a["lane"], a["written"])


def test_a_form_the_model_cannot_fill_gives_todays_answer():
    class Broken(Reads):
        def __call__(self, messages, schema=None):
            if schema is not None:
                return "not json"
            raise AssertionError
    plain, _ = conv(on=False)
    ln = lane.Lane(search=lambda q: [], model=Broken({}), api=API, summary_by="off")
    c = vr.pinned_conversation(ln, form=True)
    assert c.turn("he's seizing")["spoken"] == plain.turn("he's seizing")["spoken"]


# ── c. the model lane: a drug maxed, failed or not available is not offered again ──

VF = [lane.Chunk(title="Cardiac Arrest", page=3, score=0.5, heading="", label="Protocol",
                 text="For refractory ventricular fibrillation, amiodarone or lidocaine may be considered. "
                      "Epinephrine is given every 3 to 5 minutes during the arrest.")]


def test_the_owners_v_fib_note_goes_to_the_arrest_card_with_the_maxed_lines_marked():
    """Owner, 2026-12-21: the note goes to the adult cardiac arrest card; amiodarone and lidocaine are marked done."""
    said = ("Currently managing a cardiac arrest patient he’s in persistent B fib we maxed out on amiodarone and "
            "lidocaine. Is there any other medication we can try giving and what other treatments do we have available?")
    words = "we maxed out on amiodarone and lidocaine"
    c, _ = conv({said: form("cardiac arrest", [("drug", "amiodarone", "maxed", words), ("drug", "lidocaine", "maxed", words)],
                            ("what next", "Is there any other medication"))}, chunks=VF)
    out = c.turn(said)
    assert out["lane"] == "card" and out["card_ids"] == ["adult_cardiac_arrest"]
    marked = {ln["tap"]["drug"] for ln in out["lines"] if ln.get("done") and ln.get("tap")}
    assert marked == {"amiodarone", "lidocaine"}
    assert "magnesium sulfate" in out["spoken"]


def test_a_maxed_drug_is_not_offered_again_in_a_model_lane_answer():
    said = ("Currently managing a patient in persistent wide complex tachycardia with a pulse, we maxed out on "
            "amiodarone and lidocaine. Is there any other medication we can try giving and what other treatments do we "
            "have available?")
    words = "we maxed out on amiodarone and lidocaine"
    plain, _ = conv(chunks=VF, on=False)
    c, _ = conv({said: form("cardiac arrest", [("drug", "amiodarone", "maxed", words), ("drug", "lidocaine", "maxed", words)],
                            ("what next", "Is there any other medication"))}, chunks=VF)
    before, after = plain.turn(said), c.turn(said)
    assert before["lane"] == after["lane"] == "model"
    assert re.search(r"amiodarone|lidocaine", before["spoken"], re.I)       # today it offers them
    tail = after["spoken"].split("Asking: what next.", 1)[1]
    assert not re.search(r"amiodarone|lidocaine", tail, re.I)
    rows = {d.name.lower(): d.line() for d in after["screen"].drugs}
    assert rows["amiodarone"] == "Amiodarone: you said maxed out."
    assert "amiodarone" not in c.listed and "lidocaine" not in c.listed


# ── reading the form: when, and with what ───────────────────────────────────

def test_the_form_is_not_read_for_new_patient_alone_or_with_the_setting_off():
    c, model = conv()
    c.turn("new patient")
    assert model.calls == 0
    off, model = conv(on=False)
    off.turn("he's seizing")
    assert model.calls == 0


def test_the_form_reads_the_conversation_since_the_patient_began():
    c, model = conv()
    seen = []
    inner = model.__call__
    model.__class__ = type("Seen", (Reads,), {"__call__": lambda self, m, schema=None: (seen.append(m[-1]["content"]),
                                                                                       inner(m, schema))[1]})
    c.turn("he's seizing")
    c.turn("gave versed")
    assert "he's seizing" in seen[-1] and seen[-1].endswith("Last message: gave versed")
    c.turn("new patient")
    c.turn("what next")
    assert "he's seizing" not in seen[-1]


def test_the_setting_is_on_for_the_beta_and_the_gate(monkeypatch):
    import v6_form
    monkeypatch.delenv("EDGECDSS_FORM", raising=False)
    assert v6_form.beta_form() == "on"
    monkeypatch.setenv("EDGECDSS_FORM", "off")
    assert v6_form.beta_form() == "off"
    monkeypatch.setenv("EDGECDSS_FORM", "maybe")
    with pytest.raises(ValueError):
        v6_form.beta_form()


def test_the_beta_and_the_gate_build_their_conversation_with_the_setting():
    tools = pathlib.Path(lane.__file__).parent / "tools"
    for name in ("v6_beta.py", "v6_gate.py"):
        assert 'form=v6_form.beta_form() == "on"' in (tools / name).read_text(), name


def test_the_beta_page_shows_a_done_line_marked():
    import sys
    sys.path.insert(0, str(pathlib.Path(lane.__file__).parent / "tools"))
    import v6_beta
    assert 'if(ln.done)p.append(" ",el("span","mark",ln.done))' in v6_beta.PAGE


def test_the_prompt_asks_for_what_the_medic_does_not_have():
    import v6_form
    assert '"not available" (the medic does not have it or has run out)' in v6_form.PROMPT
    assert "supplies are not entries" not in v6_form.PROMPT       # it told the model to leave "we're out of it" out

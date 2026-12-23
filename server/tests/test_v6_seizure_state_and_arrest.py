"""Findings 93 and 94, and the gaps in finding 90 (owner, 2026-12-22; V6_CHECK_RULES.md section 0).

A seizure that is over never gets the active seizure card; one happening now gets it at once; one in the past and not
said to be over is asked about. "Traumatic arrest", "he coded" and "coding" are arrests. No index and no model here."""
from __future__ import annotations

import pytest

import v6_bench_check as bc
import v6_lane as lane
import v6_oral
import v6_router as vr
import v6_rule0 as r0

API = vr.pinned_api()
needs_pocket = pytest.mark.skipif(API is None or not bc.available(), reason="no pinned Pocket checkout or number check")
ASK = "Is the patient seizing now? Say yes or no."
GIVE = "Give a benzodiazepine now"
FOUND = lane.Chunk(title="Seizure Aftercare", page=3, text="Place the patient on their side and watch the airway.", score=0.5)


class NoModel:
    def __call__(self, *a, **k):
        raise AssertionError("no model here")


def talk(*turns):
    conv = vr.pinned_conversation(lane.Lane(search=lambda q: [FOUND], model=NoModel(), api=API, summary_by="off"))
    return [conv.turn(t) for t in turns], conv


def last(*turns):
    return talk(*turns)[0][-1]


def seizure_card(a):
    return "active_seizure" in (a.get("card_ids") or []) or GIVE in f"{a['spoken']} {a['written']}"


def passages(a):
    return a["lane"] == "model" and a["screen"] is not None and "Place the patient on their side" in a["screen"].text() \
        and not seizure_card(a)


OVER = ["seizure stopped", "seizure stopped, he's postictal", "seizure stopped, he's postictal, what next",
        "the seizure is over", "his seizure ended", "he is postictal", "post-ictal after a seizure", "no longer seizing",
        "seizure lasted 2 minutes and stopped", "he stopped seizing", "he had a seizure, it's stopped now",
        "had a seizure but it stopped on its own", "seizure has stopped, what do I do", "not seizing anymore",
        "he was seizing, now postictal", "the convulsions have stopped", "the siezure stopped 5 minutes ago",
        "seizing for 3 minutes then stopped", "seizure's over, BP 120/80", "midazolam stopped the seizure",
        "seizure stopped, what if he seizes again", "seizure stopped, how do I prevent another seizure",
        "seizure stopped after midazolam, 80 kg", "his seizures have finally stopped", "seizure is over now and he's confused",
        "started seizing at noon, stopped at 12:05"]
NOW = ["he's seizing", "seizure", "patient having a seizure", "still seizing", "seizing again", "seizure won't stop",
       "status epilepticus", "stopped, now seizing again", "the seizure stopped, now he's seizing again",
       "seizure stopped then started again", "he was postictal, now seizing again", "history of seizures, seizing now",
       "he's seizing and stopped breathing", "seizing, bleeding has stopped", "how do I stop the seizure",
       "seizure hasn't stopped", "the seizure has not stopped", "seizure is not over", "seizing for over 5 minutes",
       "seizure over 5 minutes", "started seizing 10 minutes ago", "seizure started 10 minutes ago", "seizing all over",
       "seizing over and over", "had a seizure an hour ago, now seizing", "he had a seizure and is still seizing",
       "how do I get this seizure stopped", "what's the dose to stop a seizure in a 20 kg kid", "4yo 16kg with a seizure",
       "options for seizure", "midazolam for seizure", "pt siezing for 4 min now, adult, no iv yet", "status seizure",
       "has been seizing for 10 minutes", "he's seizing again, the first one stopped", "seizing, we stopped CPR an hour ago",
       "gave versed and he didn't stop seizing", "he hasn't stopped seizing", "seizure stopped, now having another seizure",
       "postictal between seizures, seizing again", "he keeps seizing", "is the seizure over? he's still jerking",
       "seizing, has not stopped", "stopped the truck, he's seizing", "the bleeding stopped but he's seizing",
       "he can't stop seizing"]
PAST = ["he had a seizure", "seizure 10 minutes ago", "he seized", "had a seizure 10 minutes ago", "he was seizing",
        "he seized twice this morning", "he's had two seizures", "found after a seizure", "seizure yesterday",
        "seizure lasted 2 minutes", "had a seizure, what do I do", "witness says he was having a seizure",
        "seizure about an hour ago"]
NONE = ["history of seizures, needs pain control", "no seizures", "levetiracetam for seizure prophylaxis",
        "does tramadol lower the seizure threshold", "bleeding stopped"]


@pytest.mark.parametrize("state, said", [(s, t) for s, L in (("over", OVER), ("now", NOW), ("past", PAST), (None, NONE)) for t in L])
def test_what_the_words_say_of_the_seizure(state, said):
    assert r0.seizure_state(said) == state, said
    assert ("active_seizure" in r0.life_threats(said)) is (state == "now"), said


@needs_pocket
@pytest.mark.parametrize("said", OVER)
def test_over_goes_to_the_passages_and_never_the_card(said):
    a = last(said)
    assert passages(a) and ASK not in a["spoken"], (a["lane"], a["spoken"])


@needs_pocket
@pytest.mark.parametrize("said", NOW)
def test_now_gets_the_card_at_once_and_no_question(said):
    a = last(said)
    assert "active_seizure" in a["card_ids"] and ASK not in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", PAST)
def test_past_is_asked_then_yes_is_the_card_and_no_the_passages(said):
    out, _ = talk(said, "yes")
    assert out[0]["spoken"] == out[0]["written"] == ASK and not out[0]["card_ids"]
    assert out[1]["card_ids"] == ["active_seizure"] and out[1]["label"] == "Signed"
    out, _ = talk(said, "no")
    assert passages(out[1])


@needs_pocket
def test_what_next_never_brings_the_card_back_once_it_is_over():
    import v6_form
    for end in ("it stopped", "he stopped seizing", "he's postictal", "the seizure is over"):
        _, conv = talk("he's seizing", end)
        assert conv.threat is None, end
        conv.form = v6_form.Form(asking="what next") if hasattr(v6_form, "Form") else conv.form
        assert conv._what_next() is None
    _, conv = talk("unconscious, bleeding out from the leg, he's seizing", "seizure stopped")
    assert conv.threat[0].cards == ("limb_bleeding",)       # the other card is still there for "what next"
    _, conv = talk("he had a seizure", "no")
    assert conv.threat is None


@needs_pocket
def test_a_new_turn_drops_the_question_and_is_read_for_itself():
    out, _ = talk("he had a seizure", "he's seizing again")
    assert out[1]["card_ids"] == ["active_seizure"]
    out, _ = talk("he had a seizure", "no, it stopped", "yes")
    assert not any(seizure_card(a) for a in out)


@needs_pocket
def test_another_life_threat_is_never_delayed_by_the_question():
    a = last("he had a seizure, now bleeding out from the leg")
    assert a["card_ids"] == ["limb_bleeding"] and a["spoken"].endswith(ASK) and a["written"].endswith(ASK)
    out, _ = talk("he had a seizure, now bleeding out from the leg", "yes")
    assert out[1]["card_ids"] == ["active_seizure"]
    a = last("he had a seizure, no pulse")                  # an arrest is not asked about a seizure
    assert a["card_ids"] == ["adult_cardiac_arrest"] and ASK not in a["spoken"]
    a = last("he had a seizure, failed intubation")         # Pocket's own yes or no is open
    assert a["lane"] == "pocket" and ASK not in a["spoken"]


@needs_pocket
def test_the_weight_said_with_the_question_is_kept_and_no_dose_is_left_waiting():
    _, conv = talk("he had a seizure, adult 80 kg", "yes")
    assert conv.record.weight_kg == 80
    out, _ = talk("ketamine for pain, 80 kg adult IV", "he had a seizure", "yes")
    assert out[2]["card_ids"] == ["active_seizure"] and out[2]["pocket"] is None


@needs_pocket
def test_the_by_mouth_caution_is_under_the_question_and_said_with_the_passages():
    a = last("he had a seizure, he's confused")
    assert a["spoken"] == ASK and a["caution"]["place"] == "under"
    a = last("seizure stopped, he's postictal")
    assert a["spoken"].startswith("The patient is described as having altered mental status.") and passages(a)


# ── arrests ──────────────────────────────────────────────────────────────────

@needs_pocket
@pytest.mark.parametrize("said", ["traumatic arrest", "he is in traumatic arrest, GSW chest", "traumatic arrest, unresponsive",
                                  "trauma arrest", "blast, he coded", "he's coding, fell off a roof"])
def test_a_traumatic_arrest_takes_the_path_of_blast_no_pulse(said):
    assert r0.arrest_now(said) and r0.trauma_now(said)
    a, b = last(said), last("blast, no pulse")
    assert (a["rule"], a["lane"]) == (b["rule"], b["lane"]) and "adult_cardiac_arrest" not in (a["card_ids"] or [])
    assert "raumatic" in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("said", ["he coded", "he's coding", "patient just coded", "coding now", "she coded twice"])
def test_coded_and_coding_are_an_arrest(said):
    assert last(said)["card_ids"] == ["adult_cardiac_arrest"]


@pytest.mark.parametrize("said", [
    "history of traumatic arrest", "not in arrest", "he is not in traumatic arrest", "he isn't in arrest", "he isn't coding",
    "he never coded", "he hasn't coded", "history of coding last year", "not coding", "color coded tape", "color-coded tag",
    "the message is coded", "coded radio traffic"])
def test_these_are_not_an_arrest(said):
    assert not r0.arrest_now(said), said


def test_a_denied_word_does_not_hide_an_arrest_said_beside_it():
    assert r0.arrest_now("he isn't coding on the monitor, no pulse")


# ── nothing by mouth: the gaps ───────────────────────────────────────────────

@pytest.mark.parametrize("said", ["he's sleepy", "sleepy after a fall", "he is hard to wake", "hard to wake up", "hard to arouse",
                                  "she's really hard to arouse", "out cold", "he was knocked out", "got knocked out by the blast",
                                  "awake but sleepy", "the midazolam made him sleepy"])
def test_these_words_turn_nothing_by_mouth_on(said):
    s = v6_oral.State()
    s.note(said)
    assert (s.caution() or "").startswith("The patient is described as having altered mental status."), said


@pytest.mark.parametrize("said", ["I'm sleepy", "we're all sleepy", "I am a bit sleepy", "I feel sleepy", "the medic is sleepy",
                                  "not sleepy", "no longer sleepy", "he isn't hard to wake", "knocked out two teeth",
                                  "knocked out his front tooth", "will ketamine make him sleepy", "pulled him out cold and wet",
                                  "the blast knocked out the power", "knocked out earlier, he's awake and alert now"])
def test_these_do_not(said):
    s = v6_oral.State()
    s.note(said)
    assert s.caution() is None, said


@needs_pocket
@pytest.mark.parametrize("asked", ["can I give him sugar", "give him honey", "can he have candy", "give him some Gatorade",
                                   "can he have a sports drink", "give ORS", "can I give him ice chips", "ice chips?",
                                   "should I give a sugar packet", "can I rub honey on his gums", "let him suck on ice chips",
                                   "can I put sugar under his tongue", "he wants a Gatorade", "is honey ok"])
@pytest.mark.parametrize("first, held", [("he's confused", "confused"), ("GCS 7", "GCS 7"), ("he's sleepy", "sleepy")])
def test_sugar_honey_candy_and_the_rest_are_held(first, held, asked):
    assert last(first, asked)["written"] == f"Held: {held} stated.", asked


@needs_pocket
@pytest.mark.parametrize("said", [
    "blood sugar", "blood sugar?", "sugar is low", "sugar is low, what do I give", "should I check his blood sugar",
    "can I get a sugar on him", "he has a low sugar, what do I do", "give dextrose, sugar is 40", "what do I give for low sugar",
    "how much sugar do I give", "take a blood sugar", "his sugar came back at 32", "need a blood sugar",
    "can I put honey on the burn", "honey dressing for the wound", "put ice packs on his groin", "we have 2 ORs open",
    "he ate candy an hour ago", "what about his sugar"])
@pytest.mark.parametrize("first", ["he's confused", "GCS 7"])
def test_these_are_not_an_ask(first, said):
    assert "Held" not in last(first, said)["spoken"], said


def test_the_signed_words_have_the_new_ones():
    import vitals
    for c in (c for c in vitals.CAUTIONS if c.get("group") == v6_oral.GROUP):
        assert c["drugs"][-7:] == ["sugar", "honey", "candy", "Gatorade", "sports drink", "ORS", "ice chips"]

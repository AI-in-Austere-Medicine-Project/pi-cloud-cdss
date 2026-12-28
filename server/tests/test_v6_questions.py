"""The signed list of clarifying questions (owner, 2026-12-26): server/v6_questions.json. One file holds each question's words, buttons and what
each answer opens; one piece of code asks them. Bleeding is the first. The owner's merge is the signature."""
from __future__ import annotations

import json
import pathlib

import pytest

import v6_questions as vq
import v6_record as rec
import v6_router as vr
import v6_rule0 as r0
from test_v6_not_breathing import ARREST, ASK, needs_pocket
from test_v6_pulse_questions import chat

LIMB, JUNC, SHOCK, TRAUMA = "limb_bleeding", "junctional_hemorrhage", "hemorrhagic_shock", "traumatic_arrest"
BOTH = [LIMB, JUNC]
WHERE = "Hold pressure. Where is the bleeding?"
HEAVY = "Is it heavy, or won't it stop?"
HEAD = "Hold pressure, with care over a skull fracture. Do not press on an eye. No signed card for that yet. Treat by protocol."
EYE = "Do not press on the eye. Cover it with a rigid shield. No signed card for that yet. Treat by protocol."
FILE = pathlib.Path(vq.__file__).with_name("v6_questions.json")


def last(*turns):
    return chat(*turns)[0][-1]


def cards(a):
    return list(a.get("card_ids") or [])


def is_where(a):
    return a["spoken"] == WHERE and cards(a) == BOTH and [b["label"] for b in a["ask"]["buttons"]] == [
        "Arm or leg", "Groin, armpit or neck", "Chest, belly or back", "Head or face", "Not sure"]


def is_heavy(a):
    return a["spoken"] == a["written"] == HEAVY and not cards(a) and [b["label"] for b in a["ask"]["buttons"]] == ["Yes", "No", "Not sure"]


# ── the list ──

def test_the_file_is_the_whole_list():
    d = json.loads(FILE.read_text(encoding="utf-8"))
    assert d["signoff"] is True and d["reviewed_by"] and d["review_date"]
    assert d["asked_again"] == 1 and d["at_most"] == 2
    for q in d["questions"]:
        assert q["id"] and q["when"] and q["words"].endswith("?") and q["answers"]
        assert any(a["button"] == "Not sure" for a in q["answers"]), q["id"]
        for a in q["answers"]:
            assert len(a["opens"]) >= 1 and set(a["opens"]) <= {"cards", "say", "ask", "search"}, a
            for c in a["opens"].get("cards", []):
                assert r0.load_card(c)["signoff"] is True, c
            assert a["opens"].get("ask") in {None, *(x["id"] for x in d["questions"])}


def test_the_owners_words():
    q = {x["id"]: x for x in json.loads(FILE.read_text(encoding="utf-8"))["questions"]}
    where, heavy = q["bleeding_place"], q["bleeding_heavy"]
    assert where["words"] == WHERE and heavy["words"] == HEAVY
    assert {a["button"]: a["opens"] for a in where["answers"]} == {
        "Arm or leg": {"cards": [LIMB]}, "Groin, armpit or neck": {"cards": [JUNC]}, "Chest, belly or back": {"cards": [SHOCK]},
        "Head or face": {"say": HEAD}, "Not sure": {"cards": BOTH}}
    assert {a["button"]: a["opens"] for a in heavy["answers"]} == {
        "Yes": {"ask": "bleeding_place"}, "No": {"search": True}, "Not sure": {"ask": "bleeding_place"}}


@needs_pocket
def test_an_unsigned_list_asks_nothing(monkeypatch):
    monkeypatch.setitem(vq.LIST, "signoff", False)
    a = last("bleeding bad")
    assert cards(a) == BOTH and a["spoken"].startswith("Limb bleeding") and not a.get("ask")
    assert not last("he's bleeding").get("ask")


# ── heavy, no place said ──

@needs_pocket
@pytest.mark.parametrize("said", ["bleeding bad", "bad bleed", "lots of blood", "can't stop the bleeding", "bleeding everywhere", "severe bleeding", "bleeding out", "he's hemorrhaging", "hit his head, bleeding bad", "bleeding bad, face is pale"])
def test_heavy_asks_where_with_both_cards_on_the_screen(said):
    a = last(said)
    assert is_where(a), (said, a["spoken"])
    assert a["written"].startswith(WHERE) and "tourniquet" in a["written"] and a["lines"] and a["label"] == "Signed"


@needs_pocket
@pytest.mark.parametrize("reply, want", [
    ("Arm or leg", [LIMB]), ("his leg", [LIMB]), ("left arm", [LIMB]), ("from the thigh", [LIMB]), ("it's coming from his leg", [LIMB]), ("bleeding from his leg", [LIMB]), ("his leg, tourniquet is on", [LIMB]), ("back of the leg", [LIMB]),
    ("Groin, armpit or neck", [JUNC]), ("the groin", [JUNC]), ("his neck", [JUNC]), ("not the leg, the groin", [JUNC]),
    ("Chest, belly or back", [SHOCK]), ("his chest", [SHOCK]), ("belly", [SHOCK]), ("his back", [SHOCK]), ("back", [SHOCK]), ("lower back", [SHOCK]),
    ("leg and groin", BOTH), ("his leg and his chest", [LIMB, SHOCK]), ("shoulder", BOTH),
    ("Not sure", BOTH), ("I don't know", BOTH), ("can't tell", BOTH), ("I can't see", BOTH), ("everywhere", BOTH)])
def test_each_answer(reply, want):
    a = last("bleeding bad", reply)
    assert cards(a) == want and not a.get("ask") and a["spoken"] != WHERE, (reply, a["spoken"][:90])
    assert a["spoken"].startswith({LIMB: "Limb bleeding", JUNC: "Junctional bleeding", SHOCK: "Control the bleeding now"}[want[0]])
    assert cards(last("bleeding bad", reply, "what next")) == want


@needs_pocket
@pytest.mark.parametrize("reply", ["Head or face", "his scalp", "head", "his face", "forehead", "back of his head"])
def test_head_or_face_has_no_card(reply):
    out, conv = chat("bleeding bad", reply)
    a = out[-1]
    assert a["spoken"] == HEAD and a["written"].startswith(HEAD) and not cards(a) and not a.get("ask"), reply
    assert not cards(conv.turn("what next"))                    # the tourniquet card does not come back


# ── a reply not understood ──

@needs_pocket
@pytest.mark.parametrize("junk", ["yes", "he's cold", "80 kg", "hurry up", "bleeding bad"])
def test_asked_once_more_then_not_sure(junk):
    out, _ = chat("bleeding bad", junk, junk)
    assert is_where(out[1]), out[1]["spoken"]
    assert cards(out[2]) == BOTH and out[2]["spoken"].startswith("Limb bleeding") and not out[2].get("ask")


@needs_pocket
def test_what_it_says_is_kept_and_it_is_not_asked_again_after_not_sure():
    out, conv = chat("bleeding bad", "80 kg", "his leg")
    assert conv.record.weight_kg == 80 and cards(out[-1]) == [LIMB]
    a = last("bleeding bad", "not sure", "can't stop the bleeding")
    assert cards(a) == BOTH and not a.get("ask")
    assert cards(last("bleeding bad", "not sure", "his leg")) == [LIMB]


# ── "he's bleeding" ──

@needs_pocket
@pytest.mark.parametrize("said", ["he's bleeding", "bleeding", "Bleeding.", "she's bleeding, what do I do", "the patient is bleeding", "80 kg, he's bleeding", "he's still bleeding", "he started bleeding", "got a guy bleeding"])
def test_bleeding_alone_asks_how_heavy(said):
    assert is_heavy(last(said)), said


@needs_pocket
@pytest.mark.parametrize("reply", ["yes", "Yes", "not sure", "heavy", "it won't stop", "a lot", "yes, a lot", "I don't know", "bleeding bad"])
def test_yes_or_not_sure_asks_where(reply):
    out, conv = chat("he's bleeding", reply)
    assert is_where(out[-1]), (reply, out[-1]["spoken"])
    assert cards(conv.turn("his leg")) == [LIMB]


@needs_pocket
@pytest.mark.parametrize("reply", ["no", "No", "not heavy", "just a little", "no, it's slow", "it stopped"])
def test_no_goes_to_the_search(reply):
    a = last("he's bleeding", reply)
    assert a["lane"] == "model" and not cards(a) and not a.get("ask"), (reply, a["spoken"])


@needs_pocket
def test_a_place_given_to_how_heavy_is_not_asked_for():
    assert cards(last("he's bleeding", "yes, his leg")) == [LIMB]
    assert cards(last("he's bleeding", "his groin")) == [JUNC]
    assert last("he's bleeding", "yes, from his scalp")["spoken"] == HEAD


@needs_pocket
def test_two_questions_at_most_each_asked_again_once():
    out, _ = chat("he's bleeding", "he's cold", "he's cold")
    assert is_heavy(out[0]) and is_heavy(out[1]) and cards(out[2]) == BOTH and not out[2].get("ask") and out[2]["spoken"].startswith("Limb bleeding")
    out, _ = chat("he's bleeding", "yes", "he's cold", "he's cold")
    assert is_where(out[1]) and is_where(out[2]) and cards(out[3]) == BOTH and not out[3].get("ask")


# ── never ask what was already said ──

@needs_pocket
@pytest.mark.parametrize("turns, want", [
    (("bleeding bad from his leg",), [LIMB]), (("bleeding bad from the groin",), [JUNC]), (("bleeding bad from the belly",), [SHOCK]), (("bleeding bad from his back",), [SHOCK]), (("shot in the back, bleeding bad",), [SHOCK]),
    (("leg and groin bleeding bad",), BOTH), (("bleeding bad from the chest and leg",), [LIMB, SHOCK]), (("bleeding from his leg, chest pain",), [LIMB]), (("GSW chest, bleeding from the leg",), None),
    (("bleeding bad from his shoulder",), BOTH), (("gunshot to the leg", "bleeding bad"), [LIMB]), (("gunshot to the leg", "he's bleeding"), [LIMB]), (("bleeding bad from his chest", "can't stop the bleeding"), [SHOCK]),
    (("bleeding bad", "his leg", "can't stop the bleeding"), [LIMB])])
def test_a_place_already_said_is_not_asked(turns, want):
    a = last(*turns)
    assert not a.get("ask") and WHERE not in a["spoken"], turns
    assert LIMB in cards(a) if want is None else cards(a) == want, (turns, cards(a))


@needs_pocket
@pytest.mark.parametrize("turns", [("scalp lac, bleeding bad",), ("bleeding bad from his scalp",), ("bleeding from the head",), ("head wound, bleeding bad",), ("cut on his face and bleeding bad",), ("shot in the head, bleeding bad",),
                                   ("bleeding bad from his mouth",), ("cut on his ear, bleeding bad",), ("his face is bleeding",), ("his head is bleeding, what do I do",), ("scalp lac", "bleeding bad"), ("scalp lac", "he's bleeding"), ("scalp lac, bleeding bad", "can't stop the bleeding")])
def test_a_scalp_is_never_the_tourniquet_card(turns):
    a = last(*turns)
    assert a["spoken"] == HEAD and not cards(a) and "ourniquet" not in a["written"], (turns, a["spoken"][:80])


@needs_pocket
def test_the_head_and_another_place():
    for said in ("head and leg bleeding bad", "bleeding bad from his scalp and his arm"):
        a = last(said)
        assert cards(a) == [LIMB] and a["spoken"].endswith(f"Head or face: {HEAD}") and f"Head or face: {HEAD}" in a["written"], said
    assert HEAD not in last("hit his head, leg is bleeding bad")["spoken"]


# ── what still works while a question is open ──

@needs_pocket
@pytest.mark.parametrize("start", [("bleeding bad",), ("he's bleeding",), ("he's bleeding", "yes")])
def test_everything_else_still_works(start):
    out, conv = chat("80 kg", *start)
    assert conv.turn("TXA dose")["lane"] == "pocket"
    out, conv = chat("80 kg", *start, "new patient")
    assert out[-1]["spoken"] == rec.CLEARED and conv.record.is_empty() and not conv.turn("his leg").get("card_ids")
    assert cards(last(*start, "new patient, no pulse")) == [ARREST]
    assert "active_seizure" in cards(last(*start, "he's seizing"))
    assert "anaphylaxis" in cards(last(*start, "he's in anaphylaxis"))
    assert last(*start, "not breathing")["spoken"].endswith(ASK)
    a = last("80 kg", *start, "he has a headache")
    assert not a.get("ask") and a["lane"] == "model"
    a = last("80 kg", *start, "got another guy here")
    assert a["spoken"] == rec.ASK_NEW
    a = last("80 kg", *start, "got another guy here", "no")
    assert a["spoken"].endswith("?") and a.get("ask")           # the question is still the patient's
    assert last("80 kg", *start, "same patient").get("ask")


@needs_pocket
@pytest.mark.parametrize("said", ["no pulse", "can't feel a pulse", "he's in cardiac arrest"])
def test_no_pulse_always_wins(said):
    for start in (("bleeding bad",), ("he's bleeding", "yes")):
        a = last(*start, said)
        assert a["spoken"] == vr.ASK_TRAUMA and not a.get("ask"), (start, said)
        assert cards(last(*start, said, "yes")) == [TRAUMA]
    assert cards(last("he's bleeding", said)) == [ARREST] or last("he's bleeding", said)["spoken"] == vr.ASK_TRAUMA
    a = last(f"bleeding bad, {said}")
    assert TRAUMA in cards(a) and not a.get("ask") and WHERE not in a["spoken"]


@needs_pocket
def test_a_button_on_the_card_and_what_next():
    out, conv = chat("bleeding bad")
    a = conv.tap("tranexamic acid", "hemorrhagic shock")
    assert a["lane"] == "pocket" and not a.get("ask")
    assert not conv.turn("80 kg").get("ask")                    # Pocket's weight, not a reply to "where"
    a = last("bleeding bad", "what next")
    assert cards(a) == BOTH and not a.get("ask") and a["spoken"].startswith("Limb bleeding") and "Junctional bleeding" in a["spoken"]
    a = last("bleeding bad", "bleeding stopped")
    assert not a.get("ask") and not a["spoken"].startswith("Limb bleeding")


# ── not asked, as now ──

@needs_pocket
@pytest.mark.parametrize("said", [
    "nosebleed", "nosebleed won't stop", "gums bleeding a lot", "vaginal bleeding", "heavy vaginal bleeding", "she's pregnant and bleeding", "gi bleed", "rectal bleeding", "postpartum hemorrhage", "not bleeding", "no bleeding", "bleeding stopped",
    "bleeding controlled", "he was bleeding", "bleeding a little", "minor bleeding", "internal bleeding", "is he bleeding", "history of bleeding", "bleeding disorder", "how do I stop bleeding", "TXA for bleeding", "bad headache", "leg pain", "bad brain bleed"])
def test_these_ask_nothing(said):
    a = last("80 kg", said)
    assert not a.get("ask") and WHERE not in a["spoken"] and HEAVY not in a["spoken"], said


@needs_pocket
def test_pregnant_and_bleeding_bad_asks_where():
    assert is_where(last("she's pregnant", "bleeding bad"))     # finding 160
    for turns in (("she's pregnant", "she's bleeding"), ("she's pregnant", "vaginal bleeding"), ("she's pregnant", "heavy vaginal bleeding")):
        a = last(*turns)
        assert not a.get("ask") and not cards(a), (turns, a["spoken"][:80])


@needs_pocket
def test_an_open_pocket_question_is_pockets():
    out, conv = chat("80 kg", "TXA dose")
    if conv.pocket_open:
        assert not conv.turn("bleeding").get("ask")


@needs_pocket
def test_another_threat_in_the_turn_is_served_as_now():
    a = last("bleeding bad and he's seizing")
    assert set(BOTH) < set(cards(a)) and not a.get("ask") and a["spoken"].startswith("Limb bleeding")
    assert cards(last("bleeding bad, BP 80/40")) == [SHOCK]


def test_the_page_shows_the_buttons():
    import v6_beta
    j = v6_beta.answer_json({"spoken": WHERE, "ask": {"id": "bleeding_place", "buttons": [{"label": "Not sure", "say": "Not sure"}]}}, "q", "1")
    assert j["ask"]["buttons"][0]["say"] == "Not sure"
    assert "a.ask" in v6_beta.PAGE


# ── found by trying more words (2026-12-27) ──

@needs_pocket
@pytest.mark.parametrize("reply", ["no, it won't stop", "no it won't stop", "no, can't stop it", "it hasn't stopped", "it's not stopping", "it's spurting", "pumping out", "it's squirting", "pouring", "can't get it to stop"])
def test_no_it_wont_stop_is_heavy(reply):
    assert is_where(last("he's bleeding", reply)), reply


@needs_pocket
@pytest.mark.parametrize("reply", ["his nose", "nosebleed", "no, it's his nose", "it's vaginal", "his gums", "rectal"])
def test_a_nose_is_the_search_at_once(reply):
    for start in ("he's bleeding", "bleeding bad"):
        a = last(start, reply)
        assert a["lane"] == "model" and not cards(a) and not a.get("ask"), (start, reply, a["spoken"])


@needs_pocket
@pytest.mark.parametrize("reply", ["she's pregnant", "she's 30 weeks pregnant", "he's unresponsive", "he passed out"])
def test_passed_out_or_pregnant_does_not_drop_the_question(reply):
    out, conv = chat("bleeding bad", reply)
    assert is_where(out[-1]), out[-1]["spoken"]
    assert cards(conv.turn("his leg")) == [LIMB]
    out, conv = chat("he's bleeding", reply)
    assert is_heavy(out[-1]) and is_where(conv.turn("yes"))


@needs_pocket
def test_no_question_while_an_arrest_is_open():
    a = last("no pulse", "bleeding bad")
    assert cards(a) == BOTH and a["spoken"].startswith("Limb bleeding") and not a.get("ask")
    assert not last("no pulse", "he's bleeding").get("ask")
    assert is_where(last("no pulse", "pulse is back", "bleeding bad"))


@needs_pocket
def test_an_eye_is_never_pressed_on():
    assert cards(last("bleeding bad from his eye and his leg")) == [LIMB]
    assert last("bleeding bad from his eyebrow")["spoken"] == HEAD


@needs_pocket
def test_not_heard_is_asked_again():
    assert is_where(last("bleeding bad", "what?")) and is_heavy(last("he's bleeding", "what")) and is_where(last("bleeding bad", "say again"))
    assert is_heavy(last("he's bleeding", "what next")) and is_heavy(last("he's bleeding", "what do I do"))


@needs_pocket
@pytest.mark.parametrize("said", ["scalp lac, bleeding a little", "scalp laceration, bleeding controlled", "lidocaine for scalp bleeding", "head bleed", "bleeding stopped, his head hurts"])
def test_a_head_that_is_not_bleeding_now_is_as_before(said):
    assert last("80 kg", said)["spoken"] != HEAD, said


@needs_pocket
def test_still_bleeding_with_a_card_open_is_not_a_new_question():
    for turns, want in ((("bleeding bad", "still bleeding, what next"), BOTH), (("hemorrhagic shock", "still bleeding, what next"), [SHOCK]), (("80 kg, gunshot to the chest, no pulse", "still bleeding, what next"), [TRAUMA]),
                        (("bleeding bad", "not sure", "he's bleeding"), BOTH), (("bleeding bad from his chest", "he's bleeding"), [SHOCK])):
        a = last(*turns)
        assert cards(a) == want and not a.get("ask"), (turns, a["spoken"][:80])
    assert not last("hemorrhagic shock", "he's bleeding").get("ask")


# ── any body part in the reply is the answer (owner, 2026-12-27) ──

WHERE_SAID = [
    ("I think it's his leg", [LIMB]), ("looks like his neck", [JUNC]), ("somewhere on his back", [SHOCK]), ("took one to the thigh", [LIMB]),
    ("yeah it's the left arm, pretty sure", [LIMB]), ("His leg is fine, it's his neck", [JUNC]), ("not his arm, his belly", [SHOCK]),
    ("his throat", [JUNC]), ("the collarbone", [JUNC]), ("his ribs", [SHOCK]), ("his side", [SHOCK]), ("left flank", [SHOCK]),
    ("under his arm", [JUNC]), ("below the knee", [LIMB]), ("just above the elbow", [LIMB]), ("his calf", [LIMB]), ("the crotch", [JUNC]),
    ("I put a tourniquet on", [LIMB]), ("got a TQ on it", [LIMB]), ("side of his neck", [JUNC])]


@needs_pocket
@pytest.mark.parametrize("reply, want", WHERE_SAID)
def test_a_body_part_anywhere_in_the_reply(reply, want):
    a = last("bleeding bad", reply)
    assert cards(a) == want and not a.get("ask"), (reply, a["spoken"][:100])


@needs_pocket
@pytest.mark.parametrize("reply", ["top of his head", "I think it's his scalp", "looks like his face"])
def test_the_head_anywhere_in_the_reply(reply):
    assert last("bleeding bad", reply)["spoken"] == HEAD, reply


@needs_pocket
@pytest.mark.parametrize("reply", ["hand me the bandage", "hang on one second", "we're heading back", "he's cold", "no tourniquet yet"])
def test_words_that_are_no_place(reply):
    assert is_where(last("bleeding bad", reply)), reply


# ── a changed answer counts ──

@needs_pocket
@pytest.mark.parametrize("turns, want", [
    (("bleeding bad", "his leg", "no, his groin"), [JUNC]), (("bleeding bad", "his leg", "actually it's his neck"), [JUNC]),
    (("bleeding bad", "his groin", "and his leg too"), BOTH), (("bleeding bad", "Arm or leg", "Chest, belly or back"), [SHOCK]),
    (("bleeding bad", "Head or face", "Arm or leg"), [LIMB]), (("bleeding bad", "his leg", "80 kg", "no, his chest"), [SHOCK])])
def test_a_changed_answer_counts(turns, want):
    a = last(*turns)
    assert cards(a) == want, (turns, cards(a), a["spoken"][:100])
    assert cards(last(*turns, "what next")) == want


# ── asks where ──

@needs_pocket
def test_over_here_and_after_no():
    assert is_where(last("bleeding bad over here"))
    for said in ("now it won't stop", "it's getting worse, pouring now", "now it's bad"):
        assert is_where(last("he's bleeding", "no", said)), said
    assert not last("he's bleeding", "no", "it stopped").get("ask")


# ── shock after it, as in one message ──

@needs_pocket
@pytest.mark.parametrize("said", ["BP 80/40", "he's going into shock"])
def test_low_pressure_after_bleeding_is_the_shock_card(said):
    for start in (("bleeding bad",), ("he's bleeding", "yes"), ("he's bleeding",)):
        a = last(*start, said)
        assert cards(a) == cards(last(f"bleeding bad, {said}")) == [SHOCK] and not a.get("ask"), (start, said, cards(a))
    assert cards(last("bleeding bad", "his leg", said)) == [LIMB, SHOCK]


# ── the head, an eye, inside an ear ──

def test_the_new_words_and_their_sources():
    q = {x["id"]: x for x in json.loads(FILE.read_text(encoding="utf-8"))["questions"]}["bleeding_place"]
    head = next(a for a in q["answers"] if a["id"] == "head")
    eye = next(a for a in q["said_only"] if a["id"] == "eye")
    assert head["opens"]["say"] == HEAD and eye["opens"]["say"] == EYE
    assert "ID63" in head["sources"][0]["citation"] and head["sources"][0]["page"] == 5
    assert "ID03" in eye["sources"][0]["citation"] and eye["sources"][0]["page"] == 5


@needs_pocket
def test_the_source_is_on_the_screen_and_not_spoken():
    for turns, cid in ((("bleeding bad", "his scalp"), "ID63"), (("bleeding bad", "his eye"), "ID03")):
        a = last(*turns)
        assert cid in a["written"] and cid not in a["spoken"], turns


@needs_pocket
@pytest.mark.parametrize("turns", [("bleeding from his eye",), ("bleeding bad from his eye",), ("shot in the eye, bleeding bad",), ("he's bleeding", "his eye"),
                                   ("bleeding bad", "his eye"), ("bleeding bad", "eyelid"), ("bleeding bad from his eye and his face",)])
def test_an_eye_gets_the_shield_line(turns):
    a = last(*turns)
    assert a["spoken"] == EYE and not cards(a) and not a.get("ask"), (turns, a["spoken"][:90])


@needs_pocket
def test_an_eye_and_a_leg():
    a = last("bleeding bad from his eye and his leg")
    assert cards(a) == [LIMB] and a["spoken"].endswith(EYE) and HEAD not in a["spoken"]


@needs_pocket
@pytest.mark.parametrize("turns", [("bleeding from his ear",), ("bleeding bad from his ear",), ("blood coming out of his ear, a lot",), ("bleeding bad", "his ear"),
                                   ("bleeding bad", "inside his ear"), ("he's bleeding", "from his left ear")])
def test_inside_an_ear_is_the_search(turns):
    a = last(*turns)
    assert a["lane"] == "model" and not cards(a) and "Hold pressure" not in a["spoken"] and not a.get("ask"), (turns, a["spoken"][:90])


# ── words that name a body part and are about something else (found by probing, 2026-12-27) ──
@pytest.mark.parametrize("said", ["his chest is not rising", "his chest isn't moving", "he can't breathe, his chest", "his lips are blue",
                                  "his face is turning blue"])
def test_breathing_and_colour_are_no_place(said):
    for turns in (("bleeding bad", said), ("bleeding bad", "his leg", f"wait, {said}")):
        a = last(*turns)
        assert not cards(a) and "Hold pressure" not in a["spoken"], turns


@pytest.mark.parametrize("said", ["I put the tourniquet in the bag", "where's my tourniquet"])
def test_a_tourniquet_not_put_on_is_no_answer(said):
    assert LIMB not in (cards(last("bleeding bad", said)) or []) or len(cards(last("bleeding bad", said))) > 1


@pytest.mark.parametrize("said", ["and check his head", "and put a chest seal on his chest"])
def test_an_order_does_not_change_the_answer(said):
    assert "Head or face" not in last("bleeding bad", "his leg", said)["spoken"]


def test_after_no_a_breathing_complaint_is_not_the_bleeding():
    assert not is_where(last("he's bleeding", "no", "it's getting worse, his breathing"))

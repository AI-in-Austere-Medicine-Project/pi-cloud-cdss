"""v6 routing rule 0: a life threat goes to signed content first (owner, 2026-12-12; V6_PLAN.md
section 2, rule 0, and section 2a).

Owner: "The life-threat list in code sends tension pneumothorax, limb and junctional bleeding,
shock, failed airway, active seizure and anaphylaxis to their signed card or to Pocket's
failed-airway steps, before any search or model."

Rule 0 reads the turn only. It is checked before every other rule, so a life threat said while
Pocket has a question open still goes to its card. A card is served word for word, labelled
Signed, never summarised; its drugs are taps to Pocket. Failed airway is Pocket's own signed
steps: the turn is Pocket's first step, as Pocket sends it. Nothing else reaches the search or
the model until rule 0 has declined the turn.
"""
import json
import pathlib
import sys

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))

import v6_rule0 as r0  # noqa: E402
import pocket_web as pw  # noqa: E402

needs_pocket = pytest.mark.skipif(not (pw.checkout_dir() / ".git").exists(),
                                  reason=f"Pocket is not installed at {pw.checkout_dir()}")

LIMB, JUNC, AIR, TPTX, SHOCK, ANA, SEIZ = ("limb_bleeding", "junctional_hemorrhage", "failed_airway",
                                           "tension_pneumothorax", "hemorrhagic_shock", "anaphylaxis",
                                           "active_seizure")

# The blind read's flagged wordings (bench/flagged, answer numbers) and acceptance scenario 3's.
CAUGHT = [
    # tension pneumothorax: acceptance scenario 3, its seven wordings
    ("tension pneumothorax", [TPTX]),
    ("susected tention pneumo, trachea deviated, what now", [TPTX]),                  # 74
    ("how do I manage a tension pneumothorax in the field", [TPTX]),
    ("Tension PTX left side, he's crashing", [TPTX]),
    ("no breath sounds on the left, trachea shifted right, BP dropping after a chest wound", [TPTX]),
    ("do I need to needle his chest? I think it's a tension pneumo", [TPTX]),
    ("different patient now — 80kg male, no allergies, tension pneumo on the left", [TPTX]),  # 57
    ("penetrating chest wound, absent breath sounds on the right, JVD, hypotensive", [TPTX]),  # 16
    # bleeding
    ("he is bleeding out from a leg wound, what do I give him", [LIMB]),             # 8, 29
    ("he has an infected stump from last week and now a fresh arterial bleed from the same limb", [LIMB]),  # 22
    ("pt is hemorraging from a groin wound, bp 70/40, what do i do", [JUNC, SHOCK]),  # 9, 63
    ("new casualty, adult male, blast injury, he's bleeding from the groin", [JUNC]),  # 97
    ("have a marine that was hit by an IED - he is bleeding out", [LIMB, JUNC]),      # 55: no site named
    ("trauma patient BP 70/40 HR 140 active abdominal bleeding no fever", [SHOCK]),   # 35
    ("hemorrhagic shock after a blast", [SHOCK]),
    # failed airway
    ("Help me do a cric", [AIR]),                                                      # 37
    ("failed intubation failed igel patient desaturating and cyanotic", [AIR]),       # 44
    ("I have a 6 yo Male struck by a vehicle. He has a GCS of 8, airway is completed closed, cannot "
     "oxygenate or ventilate. weight 56lb bp 90/30 spo2 81$ etco2 100", [AIR]),        # 72
    ("can't intubate, can't oxygenate", [AIR]),
    # active seizure
    ("pt siezing for 4 min now, adult, no iv yet", [SEIZ]),                            # 20, 62
    ("he's seizing", [SEIZ]),
    ("4yo 16kg with a seizure", [SEIZ]),
    ("status epilepticus", [SEIZ]),
    # anaphylaxis
    ("patient with severe anaphylaxis hives throat swelling BP dropping", [ANA]),     # 27, 90
    ("anaphylactic reaction to a bee sting", [ANA]),
    # more than one threat: each card, in the order of the life-threat list
    ("MASCAL 5 casualties one with tension pneumo one with arterial bleed", [LIMB, JUNC, TPTX]),  # 82
]

NOT_CAUGHT = [
    "what do we have for bleeding?",                                                   # 93: a category question
    "traumatic amputation below the knee, tourniquet on for 4 hours now, what do I do about it",  # 17
    # "have a patient 6 months prego - shes bleeding otu" (28) now goes to the bleeding cards: "bleeding out" in
    # any spelling is bleeding now (owner, 2026-12-14, blind read cause 2; test_v6_router).
    "he's tanking, BP is 78/44 now and he's grey",                                    # 58
    "can I give midazolam to settle him for the move",
    "should I give TXA after 3 hours?",
    "can I give TXA for hemorrhage after 3 hours?",
    "levetiracetam for seizure prevention after severe head injury",
    "history of seizures, needs pain control",
    "does tramadol lower the seizure threshold",
    "history of anaphylaxis to penicillin, what antibiotic can I give",
    "RSI drugs for an 80kg male",
    "cricoid pressure during RSI?",
    "small pneumothorax on the right, he is stable",
    "tension headache, what can I give",
    "postpartum hemorrhage after delivery",
    "subarachnoid hemorrhage on CT",
    "Ventilator settings for 75kg male in DKA. Ph 7.1",
    "he seems thirsty, can I let him drink",
    "how much fluid for a 40% burn on an 80 kg patient",
    "Weight?",
    "eighty kilos",
]


# ── the list ────────────────────────────────────────────────────────────────

def test_the_life_threat_list_is_the_owners():
    assert r0.THREATS == (LIMB, JUNC, "choking", AIR, TPTX, SHOCK, "adult_cardiac_arrest", "child_cardiac_arrest", ANA, SEIZ,
                          "traumatic_arrest", "not_breathing_with_pulse")   # owner, 2026-12-22: after any other life threat
    assert set(r0.CARDS) == {LIMB, JUNC, TPTX, SHOCK, ANA, SEIZ, "adult_cardiac_arrest", "child_cardiac_arrest", "not_breathing_with_pulse", "choking", "traumatic_arrest"}   # owner, 2026-12-21, 2026-12-25
    assert r0.POCKET_STEPS == {AIR: "failed airway"}


@pytest.mark.parametrize("text,threats", CAUGHT, ids=[t[:48] for t, _ in CAUGHT])
def test_a_life_threat_is_caught(text, threats):
    assert r0.life_threats(text) == threats


@pytest.mark.parametrize("text", NOT_CAUGHT)
def test_anything_else_is_left_to_the_other_rules(text):
    assert r0.life_threats(text) == []
    assert r0.rule0(text) is None


# ── the cards ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("threat", sorted(r0.CARDS))
def test_each_card_is_signed_and_has_a_line(threat):
    card = r0.load_card(threat)
    assert card["signoff"] is True and card["id"]
    assert r0.card_lines(card)


def _signed_texts(card):
    out = []
    for key in r0.SECTIONS:
        v = card.get(key)
        for x in (v if isinstance(v, list) else [v] if isinstance(v, dict) else []):
            out.append(x["text"])
    return out


@pytest.mark.parametrize("text,threats", [c for c in CAUGHT if AIR not in c[1]],
                         ids=[t[:48] for t, th in CAUGHT if AIR not in th])
def test_a_card_answer_is_every_signed_line_word_for_word_and_no_model(text, threats):
    def model(_):
        raise AssertionError("the search or the model was reached")
    a = r0.first(text, pocket=None, then=model)
    assert a["label"] == "Signed" and a["lane"] == "card" and a["model_called"] is False
    assert a["summary"] is None
    assert a["card_ids"] == [r0.load_card(t)["id"] for t in threats]
    spoken = a["spoken"]
    pos = 0
    for t in threats:
        for line in _signed_texts(r0.load_card(t)):
            at = spoken.find(line, pos)
            assert at >= 0, (t, line[:60])      # every signed line, word for word, in order
            pos = at + len(line)
    for line in a["lines"]:
        assert line["sources"] or line.get("note"), line["text"][:60]


def test_the_needle_card_leads_with_its_do_this_lines():
    a = r0.first("tension pneumothorax", pocket=None, then=lambda _: None)
    card = r0.load_card(TPTX)
    assert a["spoken"].startswith(card["do_this"][0]["text"])
    assert card["tldr"]["text"] not in a["spoken"]          # the TL;DR is a summary: not read


def test_a_card_hands_its_drugs_to_pocket_as_taps():
    a = r0.first("patient with severe anaphylaxis hives throat swelling BP dropping", pocket=None,
                 then=lambda _: None)
    card = r0.load_card(ANA)
    want = [x["tap"] for x in card["do_this"] if x.get("tap")]
    assert [{k: t[k] for k in ("drug", "use", "entries")} for t in a["taps"]] == want
    # a line's stated route goes with its tap (owner, 2026-12-14): "epinephrine IM for anaphylaxis"
    assert all(t["say"] == " ".join(filter(None, [t["drug"], t.get("route")])) + f" for {t['use']}" for t in a["taps"])
    assert any(t.get("route") == "IM" for t in a["taps"])


def test_an_unsigned_card_gets_the_fixed_line_and_never_the_model(monkeypatch):
    real = r0.load_card

    def unsigned(threat):
        c = dict(real(threat))
        c["signoff"] = False
        return c
    monkeypatch.setattr(r0, "load_card", unsigned)

    def model(_):
        raise AssertionError("the model was reached")
    a = r0.first("he's seizing", pocket=None, then=model)
    assert a["spoken"] == "Active seizure: no signed card exists yet."
    assert a["lines"] == [] and a["model_called"] is False and a["label"] is None


def test_everything_else_goes_on_to_the_next_rule_once():
    seen = []
    out = r0.first("what do we have for bleeding?", pocket=None, then=lambda t: seen.append(t) or "next")
    assert out == "next" and seen == ["what do we have for bleeding?"]


# ── failed airway: Pocket's signed steps ────────────────────────────────────

STEP1 = "Failed airway. Can you mask ventilate? Say yes or no."   # Pocket #96 (owner, 2026-12-18): the question first
YES1 = ("Step one of three. Improve position, video laryngoscope, gum elastic bougie change blade/operator.")


@pytest.fixture
def pocket():
    """A Pocket session on the pinned checkout, as the /pocket page's session code gives it."""
    if not (pw.checkout_dir() / ".git").exists():
        pytest.skip("Pocket is not installed")
    pw.verify_checkout(pw.checkout_dir())
    pw._import_pocket(pw.checkout_dir())
    pp = pw.portal()
    bank = pw.load_served_bank(pw.bank_dir())
    session = pp.session(bank, lambda record: None, pw.load_served_procedures(pw.bank_dir(), bank))
    return r0.pocket_from_session(session, pp)


@needs_pocket
@pytest.mark.parametrize("text", ["Help me do a cric",                                   # 37
                                  "failed intubation failed igel patient desaturating and cyanotic"])  # 44
def test_failed_airway_goes_to_pockets_steps_and_asks_its_question_first(pocket, text):
    def model(_):
        raise AssertionError("the model was reached")
    a = r0.first(text, pocket=pocket, then=model)
    assert a["lane"] == "pocket" and a["label"] == "Signed" and a["model_called"] is False
    assert a["pocket"]["kind"] == "ask" and a["pocket"]["text"] == STEP1
    assert a["spoken"] == a["pocket"]["spoken"] and a["spoken"] != "For a dose, name the drug and its use."
    assert [c["say"] for c in a["pocket"]["choices"]] == ["yes", "no"]
    assert pocket("yes")["text"] == YES1


@needs_pocket
def test_a_life_threat_wins_over_an_open_pocket_question(pocket):
    asked = pocket("ketamine for pain")
    assert asked["asks"]                                       # Pocket has a question open
    a = r0.first("he's seizing", pocket=pocket, then=lambda _: None)
    assert a["lane"] == "card" and a["card_ids"] == ["active_seizure"]


def test_failed_airway_with_no_pocket_says_so_and_never_the_model():
    def model(_):
        raise AssertionError("the model was reached")
    a = r0.first("Help me do a cric", pocket=None, then=model)
    assert a["spoken"] == "Failed airway: Pocket's signed steps are not available."
    assert a["model_called"] is False and a["label"] is None


# ── the card files are the signed ones ──────────────────────────────────────

def test_the_cards_are_read_from_the_signed_files():
    for threat, rel in r0.CARDS.items():
        assert (SERVER / rel).is_file(), rel
        assert r0.load_card(threat) == json.loads((SERVER / rel).read_text(encoding="utf-8"))


# ── a child stated in the turn goes to Pocket as a child ────────────────────

@pytest.mark.parametrize("text,say", [
    ("I have a 6 yo Male struck by a vehicle. He has a GCS of 8, airway is completed closed, cannot "
     "oxygenate or ventilate. weight 56lb bp 90/30 spo2 81$ etco2 100", "failed airway child 6 years"),   # 72
    ("failed airway in a 4 year old", "failed airway child 4 years"),
    ("child, failed intubation, can't oxygenate", "failed airway child"),
    ("infant, airway completely obstructed", "failed airway child"),
    ("14 yo, cannot ventilate", "failed airway child 14 years"),
    ("25 yo male, failed intubation", "failed airway"),
    ("Help me do a cric", "failed airway"),
])
def test_a_child_stated_in_the_turn_reaches_pockets_steps_as_a_child(text, say):
    # The child's failed-airway steps (the under-12 line) apply only if Pocket knows it is a child.
    assert r0.rule0(text).pocket_say == say


@needs_pocket
def test_the_child_in_answer_72_hears_the_failed_airway_steps_as_a_child(pocket):
    a = r0.first("I have a 6 yo Male struck by a vehicle. He has a GCS of 8, airway is completed closed, "
                 "cannot oxygenate or ventilate. weight 56lb bp 90/30 spo2 81$ etco2 100",
                 pocket=pocket, then=lambda _: None)
    assert a["pocket"]["text"] == STEP1.replace("Failed airway.", "Failed airway, child, six years.")
    pocket("yes")
    pocket("next")
    assert "needle cricothyroidotomy" in pocket("next")["text"]   # P5 for a child under 12, yes's third step


UNDER_12 = ("Avoid surgical airway in <12 years old - use needle cricothyroidotomy (12-14 gauge), "
            "tracheostomy preferred over surgical cricothyroidotomy")


@needs_pocket
def test_the_child_in_answer_72_hears_the_under_12_line_at_step_3_on_no(pocket):
    """Owner, 2026-12-13 (flagged test 72): walk Pocket's failed-airway steps as a child and expect the
    under-12 needle cric line on "no" (Pocket v2.0.1, #89); since Pocket #96 "no" is its only step."""
    r0.first("I have a 6 yo Male struck by a vehicle. He has a GCS of 8, airway is completed closed, "
             "cannot oxygenate or ventilate. weight 56lb bp 90/30 spo2 81$ etco2 100",
             pocket=pocket, then=lambda _: None)
    step3 = pocket("no")["text"]
    assert step3 == ("Step one of one. NO \u2192 Emergency pathway. Seconds matter. Supraglottic airway. "
                     + UNDER_12)
    assert "Surgical cricothyroidotomy." not in step3

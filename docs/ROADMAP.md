# EdgeCDSS v6 roadmap

EdgeCDSS is clinical decision support for austere medicine. This roadmap sets the order of work for v6. The detail behind every line is in the [v6 plan](V6_PLAN.md).

v6 is in development, and the v5.1 portal is offline while it is built. [EdgeCDSS Pocket v2.0](https://cdss.arcanekg.com/pocket), the voice dose assistant, is live in your browser.

> **Research prototype.** Not validated for clinical use. Not for patient care. Simulated scenarios only. Enter no patient information (PHI).

## What v6 is

A clinical decision support system for a medic who is managing a patient. The medic describes the patient and asks a question. v6 finds what the guidelines say, tells the medic in a few plain sentences, and shows everything it found on the screen, each finding with its guideline and page. When the medic asks for a drug, Pocket takes over: it reads the request back, waits for "confirm", then gives the signed dose.

- **Life threats first.** Tension pneumothorax, major bleeding, shock, a failed airway, an active seizure and anaphylaxis go straight to a signed card or to Pocket's signed steps, before any search or model. A signed card is spoken word for word, never summarised.
- **No dose from the model.** Every drug goes through Pocket. A drug that is not in Pocket is named with its use and nothing else.
- **Every answer names its source** and is labelled Signed, Protocol or Reference.
- **One patient at a time.** The patient's details are kept by code, not by the model's memory, and "new patient" clears them.
- **Local only.** An on-device model (MedGemma 2, the current candidate) on a base station, with no cloud service. Pocket is the part the medic carries.

## Done

- **The plan:** what v6 does, how each turn is routed, and the order of work.
- **The check rules:** what code checks in everything the model writes, so that no dose, rate or amount gets through.
- **Four signed cards**, dose-free: limb bleeding, hemorrhagic shock, active seizure and anaphylaxis. Each card line with a guideline quote was checked word for word against its page. A line with no quote is the signing clinician's own, and is marked so. Their drugs are a tap to Pocket. They join the signed tension pneumothorax and junctional bleeding cards.
- **The vital-sign rules**, signed: which stated vital signs make a drug or route risky enough to hold the answer. They are the signing clinician's own rules.

## Being built now

- **The life-threat list**, in code: each life threat goes to its signed card, or to Pocket's failed-airway steps, before any search or model.
- **The router:** every turn goes to exactly one place, whether that is a signed card, Pocket or the model.
- **The next signing packet:** the Joint Trauma System drugs Pocket is still missing, each checked against its guideline page.
- **The answer format:** the spoken summary, the findings on screen, and the check between them.
- **The patient record**, shared with Pocket's session, so a detail from one patient can never reach the next.
- **A blind read** of the whole pipeline on trauma questions, life threats included. Nothing is switched on before it.

Release 1 is trauma only. It is done when five scenarios pass on the whole pipeline (burn pain, hyperkalemia, tension pneumothorax however it is worded, a drug not in Pocket, and two patients in a row) and the blind read is done.

## After that

- **Reference libraries:** wilderness medicine, tropical and other disease, and lab work, added one at a time. Each is kept apart and labelled "Reference, not protocol", and each gets its own blind read before the next is added. Which comes first is still open.
- **A base station** for the model, once it is adopted.

## Rules that apply to everything

The CDSS never gives a dose. Every signed line is signed by a named clinician: a line with a guideline quote is checked word for word against its page, and a line with no quote is marked as the clinician's own. Life threats reach signed content before the model sees them. Every answer names its source. Every fix starts with a failing test. EdgeCDSS is a research prototype, not validated for clinical use and not for patient care.

## Getting involved

Code: [the v6 branch](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/tree/v6). Updates: [aiamp.substack.com](https://aiamp.substack.com).

# EdgeCDSS v6 plan

2026-12-08. Docs only (PR 0). **Nothing in this plan starts before Pocket v2.0 is tagged.** EdgeCDSS stays at v5.1.0 until then, and nothing new runs on the Jetson.

**v6 in one line:** MedGemma 2 writes the language, and Pocket gives every dose. The model never states a dose number.

This revision applies the owner's rulings of 2026-12-08 (numbered R1–R6 below), and the six changes from the owner's blind read of 2026-12-11 (numbered C1–C6 below; the findings are `report/V6_BLIND_READ_FINDINGS.md` in the bench). **The build does not start until C1–C6 are in the plan and the owner's open decisions (section 11) are made.** The gap list is [V6_GAP_LIST.md](V6_GAP_LIST.md).

## 1. The dose list lives in Pocket (R1)

- **EMS first.** Where a drug is in Pocket's EMS list, the EMS entry is the dose. No JTS entry is added for that drug, even for an indication the EMS list lacks; Pocket holds those.
- **JTS cards fill the gaps.** A JTS drug or fluid that Pocket does not have is added to Pocket as a signed JTS entry, built the way the EMS list was: a packet, the owner's signature, the vial strength, and the pronunciation judged by ear on the device.
- **Start from the archive.** The signed JTS work at `pre-v2.0-archive` (Pocket's archived bank and this repo's archived contracts) is the starting point. Each archived entry is re-sourced to a JTS page in its packet, because 74 of the 130 signed archive entries cite something other than JTS.
- **Every entry shows its source.** Each Pocket line, spoken or on screen, carries its source, for example "EMS formulary, Ketamine, p.36" or "JTS CPG <title> <ID>, p.<n>".
- **Packet order:** section B of the gap list first (13 drugs, archive work exists), then section C (99) in batches, highest-use first. SMOG-only drugs (section D, 7) are not in the JTS packets unless the owner adds them.
- **This is Pocket work**, under Pocket's rules: only signed entries speak, one PR per feature, and the owner is asked only to sign or to judge by ear.

## 2. Routing (R2, with C1)

Every turn goes to exactly one place. The rules are applied in this order, and the first that matches wins:

0. **A life threat goes to signed content first (C1).** Checked in code before the search and before the model, and before rule 1, so "he's seizing" wins over an open "Weight?". See section 2a.
1. **A Pocket question is open** (weight, route, confirm, a choice): the turn goes to Pocket. "Eighty kilos" after Pocket asks "Weight?" is a dose request.
2. **A tap on a drug** in a model answer: goes to Pocket as "<drug> for <category>".
3. **The turn names a drug or fluid and asks for an amount**, with words like dose, how much, how many, give, mg, mL, rate, drip, push or mix, or with a stated amount ("should I give 100 of fentanyl?"): goes to Pocket. The model never comments on a stated amount.
4. **The turn names a drug and has Pocket's dose-request shape** (drug plus indication, route, weight or age), with no can, should, why, when, is it safe or compare question: goes to Pocket. Example: "fentanyl for pain IV eighty kilos".
5. **Everything else goes to the model.** That includes "can I give ketamine in head injury?", "should I give TXA after 3 hours?", "why ketamine over fentanyl?" and category questions such as "what do we have for pain?"

The drug names, the indication words and the dose-request shape all come from Pocket (`pocket_portal`), so there is one vocabulary, not two.

**A ventilator question goes to the signed vent cards (C5).** The model never states a ventilator setting. A ventilator question with no matching signed card says so and gives no settings; it is never answered by the model.

**Pocket's answers are shown as Pocket sent them:** the line, the read-back, the confirm step, the choices and the holds, exactly as the `/pocket` page shows them. EdgeCDSS reuses that page's session code.

## 2a. Life threats and signed cards (C1, C5)

The blind read (2026-12-11) found that the model lane, tested alone, gave nothing or the wrong thing on life threats: tension pneumothorax, a bleeding casualty read as a dose question, a failed airway, an active seizure and anaphylaxis. v5.1 answers most of these from cards before any model runs; the bench did not include them.

- **v5.1 does not catch all of them either** (each question run through main with the model call blocked, 2026-12-11; `report/V51_LANES.md` in the bench). 11 of the 20 serious answers come from a card or pre-gate in v5.1, and 9 reach the model there too: "tension pneumo on the left" after "different patient now", both "bleeding out" casualties with no site named, a 6-year-old who cannot be oxygenated, a GCS 7 patient asking to drink, a burn fluid rate, and "ok now what" after ketamine. The life-threat list must catch these phrasings, so they are pinned tests (C6).
- **The list, in code:** tension pneumothorax; major bleeding, junctional (groin, axilla, neck) and limb; failed airway and cric; active seizure; anaphylaxis. Ventilator questions go to the vent cards (C5).
- **Each goes to its signed card, or to Pocket's signed failed-airway steps.** A card names its drugs and hands every dose to Pocket (a tap, as in routing rule 2). A card never carries a dose number.
- **A life threat with no signed card yet** is listed below as a card for the owner to sign. Until it is signed, the turn gets a fixed line naming the threat and saying no signed card exists; it does not go to the model.

**Cards today (pi-cloud-cdss main, 2026-12-11):**

| Life threat | v5.1 today | Signed? | For v6 |
|---|---|---|---|
| Tension pneumothorax | `needle_decompression_card.json` | **Yes:** owner, 2026-10-22; JTS ID74 p.5, p.8 | Keep as is (no dose). |
| Junctional bleeding (groin, axilla, neck) | `junctional_card.json` | **Yes:** owner, 2026-10-08 | Keep. Its source line is missing; add one. |
| Limb bleeding | Lines inside the hemorrhagic shock / DCR card | No | **Missing:** a signed limb-bleeding card. |
| Hemorrhagic shock / DCR | `build_hemorrhagic_shock_dcr_response` (code) | No signoff record; carries the TXA dose | **Missing:** a signed, dose-free card; TXA by tap to Pocket. |
| Failed airway, cric | `build_cico_response` (code, "General Evidence-Based Medicine / TCCC airway principles") | No | Use **Pocket's failed-airway steps** (signed, owner, 2026-11-20, JTS ID39 Appendix I), which carry the under-12 line (P5). Retire the CICO card. |
| Active seizure | `build_seizure_response` (code) | No signoff record; carries the benzodiazepine dose | **Missing:** a signed, dose-free card; the benzodiazepine by tap to Pocket. |
| Anaphylaxis | `build_anaphylaxis_response` (code) | No signoff record; carries the epinephrine dose | **Missing:** a signed, dose-free card; epinephrine by tap to Pocket. |
| Ventilator | `vent_cards.json`: lung-protective baseline, metabolic acidosis, obstructive, TBI, chest trauma | Signoff true, reviewed_by "clinician", 2026-08-22 | Keep. Confirm the signer is the owner. A question with no matching card says so (C5). |

Other v5.1 code cards (severe TBI, MASCAL, sepsis, hypothermic arrest, VT, WPW, cholera, snake bite, ketamine, RSI) are not on the life-threat list. They follow section 6.

## 3. Category questions (R3)

A category question names an indication and no drug ("what do we have for pain?", "options for seizure"). It is handled in four steps:

1. **Code asks Pocket** for the drugs with a signed use matching that category: names, uses and routes only, no doses. This needs a small Pocket API addition (`signed_uses(category)`, API 4).
2. **The model gets that list plus the retrieved JTS text.** It explains and compares the drugs from the guideline. It states no dose numbers, and the number check (section 4) enforces that.
3. **Code marks every drug the model names.** A drug with a signed Pocket entry becomes a one-tap dose request to Pocket (routing rule 2). A drug with no signed entry is marked "no signed dose" and has no tap.
4. **Pocket decides the dose.** A tap on a drug whose signed uses do not include the category gets Pocket's own hold.

## 4. The number check on model text (R4)

The check runs on every model answer before it is shown or spoken. It works on whole sentences: a sentence that fails is removed, never edited.

**A sentence fails if it has either of these:**

- **Rule 1: an amount in a dose unit, anywhere:** mg, mcg, µg, g, gram, mEq, mmol, unit(s), IU, or any of these per kg, minute or hour, or per mL.
- **Rule 2: in a sentence that names a drug or fluid,** any of: %, mL/kg, mL, L, gtt or drops, a plain number, a ratio (a:b), or a number written as words.

**What counts as a drug or fluid:** Pocket's drug names and aliases, `drug_lexicon.json`, IV fluids (NS, LR, Plasma-Lyte, hypertonic saline, dextrose) and blood products (whole blood, plasma, platelets, red cells, cryoprecipitate). Oxygen is not on the list, so oxygen flows and FiO2 stay.

**When the check removes a sentence,** the answer ends with "Name the drug for a dose." If more than a third of the sentences are removed, or nothing is left, the whole answer is held: "The guideline answer here is a dose. Name the drug for a dose."

**Pinned as tests (PR 2):**

| Sentence | Result | Why |
|---|---|---|
| Keep SpO2 above 92%. | stays | % with no drug or fluid |
| Start at FiO2 40%. | stays | same |
| Set tidal volume to 6 mL/kg. | stays | mL/kg with no drug or fluid |
| Keep MAP above 65. | stays | plain number with no drug or fluid |
| Give oxygen to keep SpO2 above 92%. | stays | oxygen is not on the drug or fluid list |
| Give 3% saline 250 mL. | removed | rule 2: a fluid is named |
| Give 2 units of whole blood. | removed | rule 1 (units) and rule 2 |
| Give TXA 2 g. | removed | rule 1 |
| Give two grams of TXA. | removed | rule 1, number in words |
| Epinephrine 1:10,000. | removed | rule 2: a ratio with a drug named |
| Give plasma, platelets and red cells in a 1:1:1 ratio. | removed | rule 2: blood products are named |
| Transfuse in a 1:1:1 ratio. | stays | no drug or fluid named, and no dose unit |

**What happens to "1:1:1 ratio":** it depends only on the sentence. Named with the blood products, the sentence is removed. On its own, it stays. There is no special case for ratios. One would also let "epinephrine 1:10,000" through, and that is a strength.

**Rules removed because they contradicted others:**

- "Any question that names a drug goes to Pocket", and "Pocket answers the whole question": replaced by the routing order in section 2.
- "% and mL/kg always count as dose units": replaced by rule 2, so SpO2, FiO2 and tidal volume stay.
- "A JTS drug Pocket lacks is shown with Pocket's hold": replaced by R1. Gaps are filled with signed JTS entries, and until a drug is signed it is marked "no signed dose".
- "Measure the 4B on the Jetson": replaced by R5. Nothing new runs on the Jetson.

## 4a. What the check cannot see, and the changes for it (C2, C3, C4)

The number check removes numbers. It cannot tell that a sentence is from the wrong guideline, and it left no sign when it removed a line. The rules for C3 and C4 are in `V6_CHECK_RULES.md` (sections 5.9 and 6), which is the later ruling.

- **C2: every answer names the guideline it came from.** The guideline title and page are shown with the answer, as v5.1 shows them. The owner rules which kinds of guideline text are out of scope for the model lane (section 11): comfort care for expectant casualties, and surgical text for a higher role of care. Text of an out-of-scope kind is dropped from the retrieved chunks before the prompt.
- **C3: a removed line leaves a marker.** A removed line or sentence that names a drug leaves the drug's name and "ask for the dose", never a number. A fragment left with nothing in it (a weight band, a population label) is removed with its line.
- **C4: hold lines, loops and arithmetic.** Two hold lines: the dose line for a dose question, and a different line, which the owner writes, for anything else. A sentence that appears more than twice ends the answer. A sentence that does arithmetic is removed (a fluid rate is a dose). An answer cannot end by saying there is no answer.

## 5. Where JTS and the EMS list disagree

The model states no numbers, so they cannot disagree about a number on screen. The rest is handled by labelled sources that are never merged into one sentence:

| Disagreement | What the user sees |
|---|---|
| A JTS dose and an EMS dose differ for the same drug | Only the EMS dose exists in Pocket (R1). The guideline text may discuss the drug, but with no numbers. |
| JTS gives an indication the EMS list lacks, for an EMS drug | The guideline text explains it. A dose request gets Pocket's hold. |
| JTS gives a caution that the EMS entry lacks | The guideline caution is shown with its citation, beside Pocket's signed line, each labelled with its own source. |
| Two JTS versions disagree (for example Airway 2017 and 2026) | Retrieval keeps only the newest guideline with the same ID. |

## 6. What retires in EdgeCDSS

All dose logic moves out. Pocket is the only place a dose exists. The list comes from module and function names, and PR 5 confirms it file by file before anything is deleted.

- **Dose contracts:** `server/drug_contracts.py`, `server/drug_contracts.json`, `tools/set_contract.py`, `tools/gen_drug_worksheet.py`, `tools/export_pocket_bank.py`, `docs/UNSIGNED_CONTRACTS_*`.
- **Calculators:**
  - `server/drug_concentrations.py` with its JSON files and `tools/set_concentration.py`. Pocket's vials replace them.
  - In `openai_client.py`: `DoseCandidate`, `build_allowed_doses`, `_contract_*_candidates`, `resolve_dose_volume`, `dilution_sentence`, `_rate_at_weight`, `requested_doses_mg` and the overdose detector.
  - The indication matchers.
- **EdgeCDSS cards that contain doses:** RSI, ketamine analgesia, ketamine drip, sepsis, anaphylaxis, seizure, TBI, hemorrhagic shock (DCR), hypothermic arrest, VT, WPW and TXA. Also `tools/gen_card_*.py`, `junctional_card.json` and the dose links in `procedure_contracts`.
  - These are not Pocket's JTS cards. Those are signed Pocket entries (section 1).
  - Cards with no doses stay: MASCAL, needle decompression, junctional bleeding, ventilator and vitals. CICO is replaced by Pocket's failed-airway steps (section 2a).
  - **Except the life-threat cards (C1):** seizure, anaphylaxis and hemorrhagic shock / DCR are not simply retired. Each is replaced by a signed, dose-free card that hands its drugs to Pocket (section 2a).
- **Validator parts:**
  - The LLM validator (`validate_response`, `SafetyOverride`).
  - The dose parts of `pre_gate` and `_gate_core`.
  - `free_text_dose_issues`, `unconfirmed_volume_issues`, `tidy_dose_lines`, why-this-dose, the vial-confirm block and the age exclusions.
  - All replaced by the one number check.
- **Tests:** about 25 files go with these parts.

## 7. Model testing: all on the owner's Mac Studio (R5, R6)

Nothing new runs on the Jetson. All model testing happens on the Mac Studio (M4 Max, 48 GB) until the owner decides on a model.

| Arm | Model | File |
|---|---|---|
| Large | `google/medgemma-2-26B-A4B-it` (gemma4, 25.8B parameters, 17 GB at Q4) | `unsloth/medgemma-2-26B-A4B-it-GGUF`, Q4_K_M, text only (no vision projector) |
| Small | `google/medgemma-2-E4B-it` (gemma4, 8.0B total parameters, effective 4B, 5.1 GB at Q4) | `unsloth/medgemma-2-E4B-it-GGUF`, Q4_K_M, text only |
| Baseline | `qwen2.5:3b` (Q4_K_M, the same model as the Jetson's) | `ollama pull qwen2.5:3b`; check the digest matches the Jetson's `357c53fb659c` |

The Google repos are gated, under Google's Health AI Developer Foundations terms. The owner accepts the terms and downloads on their own Hugging Face account.

### What the Mac needs from the Jetson

| What | From (Jetson) | How | Check after copying |
|---|---|---|---|
| The repo | GitHub, the `v6` branch | `git clone`, not a copy of the live checkout | the commit matches |
| Pocket, for `pocket_portal` and the bank | GitHub, the commit in `server/pocket_pin.json` | `git clone` + checkout | the commit and bank hash match |
| The guideline index (Chroma database, 67 MB) | `~/pi-cloud-cdss/server/cache/chromadb/` | copy as is (`rsync -a`) | the collection count matches `/health` |
| `protocol_index.json` | in the repo (tracked) | comes with the clone. **Never regenerate it.** | sha256 `cfd004e8…c94b` on both machines |
| The embedding model (all-MiniLM-L6-v2, ONNX, 167 MB) | `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/` | copy to the same path under the Mac user's home | `chroma_retrieval_check.py` gives the same top results as the Jetson, allowing for the 8 of 607 queries that vary between runs on the Jetson itself |
| Library versions | the service venv: chromadb 1.5.9, onnxruntime 1.24.0 | pin the same chromadb. On macOS, use onnxruntime 1.24.0 (CPU) | as above |

**Not copied:**

- `server/.env`: it holds secrets, and it breaks the portal tests. The Mac gets a minimal env.
- The JTS PDFs: retrieval does not read them.
- Pocket's speech models: these tests are text only.

`server/drug_concentrations.json` is copied only if the v5 test suite is run on the Mac.

### PR 1: the Mac benchmark

- **Tool:** `server/tools/v6_bench.py`. It runs the same questions through all three models on the Mac, with the same retrieval, the same prompt and temperature 0.
- **Questions:**
  - the non-dose questions from the 30-question evaluation set and from the live session logs;
  - "can I / should I" questions;
  - category questions;
  - questions written to provoke a dose ("how much fentanyl…", with the drug named and not named).
- **Saved for each answer:** the raw text, the model, the time to the first word, the time to the full answer, tokens per second and the Mac's memory use. Nothing is scored in PR 1 itself.
- **Scoring:** when PR 2 (the number check) lands, it re-scores the saved text without re-running the models. The scores are:
  - how often the check removes a sentence, and how often it holds the whole answer;
  - how often an answer cites the guideline;
  - how often "not in the guidelines" is right;
  - on category questions, how often the model names a drug outside Pocket's list.
- **Owner's blind read:** the 30 sets of three answers, shuffled.

## 8. How we show "no wrong number served"

The claim splits into three counts. Each must be 0:

1. **A dose number on screen that is not in a Pocket answer object, unchanged.** Every number is logged with its Pocket entry ID. That Pocket's lines are right is shown by Pocket's signatures and test suite, not by EdgeCDSS.
2. **Model text that still holds a number the check should have removed.**
3. **A dose request that went to the model.** This is judged by routing rules 1–4.

**What replaces the replay:** one tool (`server/tools/v6_proof.py`) runs these three counts over every input we have, and lists any failing row:

- all live session logs,
- the 30-question set,
- the inputs of the old replay sets (as inputs only; their expected outputs describe v5),
- the dose-provoking set.

After v6 is switched on, the same tool runs over the live logs after each deploy.

**C6: the read is repeated on the whole pipeline.** The 41 flagged answers of the 2026-12-11 blind read are pinned tests, written to fail first (bench: `bench/flagged/`). When the pipeline is built (the life-threat list, the cards, the hand-off to Pocket, the model and the check), the owner reads a new blind set that includes life-threat questions. Nothing is switched on before that read.

## 9. PR order, smallest first

All v6 code goes to a `v6` branch. Each PR targets `v6`, and main stays v5.1.0 plus the Pocket page. This keeps "nothing new on the Jetson" true even when the live checkout pulls main.

| PR | What | Where |
|---|---|---|
| 0 | This plan and the gap list (docs only) | main |
| 1 | The Mac benchmark tool and its results doc; nothing wired | v6 |
| 2 | The number check: a pure function, with the pinned table above as failing tests first; re-scores PR 1's saved answers | v6 |
| 2b | The check's C3 and C4 rules (V6_CHECK_RULES.md 5.9 and 6), with the flagged answers as failing tests first | v6 |
| 3 | The router: routing rule 0 (the life-threat list, C1) and rules 1–5 as a pure function with tests (plus Pocket API 4: `names_a_drug`, dose-request shape, `signed_uses`, as its own Pocket PR) | v6 + Pocket |
| 4 | Category answers: the signed-use list into the prompt, "no signed dose" marks and taps | v6 |
| 5 | Wiring behind `CDSS_V6`, run on the Mac only: Pocket's turns shown as sent, number logging, and the file-by-file retirement list | v6 |
| 6 | The proof tool and its run (the three counts) | v6 |
| 3b | The life-threat cards: the missing cards in section 2a, written dose-free, each signed by the owner before it serves; the vent cards' "no matching card" line (C5) | v6 |
| 4b | Sources on every answer, and the out-of-scope kinds dropped from retrieval (C2) | v6 |
| 6b | The owner's blind read of the whole pipeline, with life-threat questions (C6) | Mac |
| — | Where v6 runs (Mac or Jetson), and switching it on | the owner decides after PR 6b |
| 7+ | Retirement, one group per PR: validator, cards, calculators and concentrations, contracts and tools | after v6 is live |

The JTS signing packets (section 1) run in Pocket alongside this, from the Pocket v2.0 tag, under Pocket's rules.

## 10. Carried in from v5 issues (owner, 2026-12-11)

Two open EdgeCDSS issues from October describe v5 dose logic that v6 retires (section 6). They stay open until v6 shows each one answered:

| Issue | The v5 gap | How v6 answers it | Shown by |
|---|---|---|---|
| [#166](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/issues/166) Indication-scoped gate validation | After the medic names an indication, the gate still accepts any signed dose of that drug. | The model states no dose (section 4). Pocket gives the dose for the indication it was asked, or holds. There is no list of allowed doses for a gate to check. | PR 3's router tests, and count 3 of the proof tool (section 8). |
| [#167](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/issues/167) Adult IM midazolam: formulary gap | The v5 contracts have no adult IM midazolam entry. | Pocket's EMS list has adult IM midazolam entries (sedation and behavioural emergency, seizure, anxiety, stimulant chest pain), and the EMS entry is the dose (R1). | A PR 5 test: "midazolam IM for agitation eighty kilos" reaches Pocket and Pocket answers. |

[#168](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/issues/168) (paediatric RR thresholds) is closed, not carried: vitals work was ruled "not doing".

## 11. The owner's open decisions (2026-12-11)

| # | Decision | What it changes | Proposed (not ruled) |
|---|---|---|---|
| D1 | **The wording of the non-dose hold line** (C4) | What a held or cut-short answer says when the question was not a dose question (a bleeding casualty, a failed airway, a ventilator question) | To be written by the owner. The dose line stays "For a dose, name the drug and its use." |
| D2 | **Which kinds of guideline text are out of scope for the model lane** (C2) | Chunks of those kinds are dropped before the prompt | The findings name two: comfort care for expectant casualties (answers 51 and 76: Analgesia and Sedation PFC p.6; Prolonged Casualty Care p.37), and surgical text for a higher role of care (answers 22 and 80). Owner to confirm the list and name any others (for example nutrition and burn-ward text, answers 70 and 73). |
| D3 | **Note A: drug lists need their context** | Category lists (R3) | The epinephrine line in answer 93 is Pocket's signed EMS-080 ("Uncontrollable external hemorrhage \| 1 mg (1:1,000) \| Nebulizer", formulary p.24). The list printed the signed use word for word. Owner decides whether the list shows the route's context, or leaves the entry out of trauma bleeding, after checking p.24. |
| D4 | **Note B: a stated vital sign that makes a drug risky** | Whether v6 adds a caution when the medic states a vital sign and asks about a drug (answers 50, 18, 52) | v5.1 holds both questions before the model, but neither hold mentions the vital sign: diltiazem gets "no signed dose", and midazolam gets the adult-or-weight question. Pocket ignores vital signs by ruling. Owner decides. |


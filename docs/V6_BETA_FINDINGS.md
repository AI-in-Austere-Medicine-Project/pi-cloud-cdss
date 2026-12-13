# v6 beta findings

The findings rule (owner, 2026-12-13, V6_PLAN.md section 16): fixed at once only when it could give a wrong
dose or a dangerous instruction. Everything else is listed here and the build keeps going. The beta portal's
note box adds the owner's notes here too (build step 4).

| # | Date | Found in | Finding | Why it is not fixed now |
|---|---|---|---|---|
| 1 | 2026-12-13 | Step 1, routing | A polite request with "can" ("can you give me the fentanyl for his pain, IV, eighty kilos") goes to the model, not Pocket: rule 4 excludes any turn with "can", as the plan says. | No dose is given wrongly: the model states no dose (the number check), and the medic can say the drug again. |
| 2 | 2026-12-13 | Step 1, routing | A fluid with an amount ("how much normal saline for this burn") goes to Pocket (rule 3), which has no fluids and says "Not recognised." | No dose is given. A clearer line for fluids is a wording choice. |
| 3 | 2026-12-13 | Step 1, routing | A drug said alone that the last answer did not list ("ketamine") goes to the model (rule 5), as the plan says, not to Pocket. | No dose is given. |

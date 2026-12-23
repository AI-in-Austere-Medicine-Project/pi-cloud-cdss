# Signing packet: vital-sign rules (`vitals_rules.json`)

**Status: signed 2026-12-12 by the owner's marks** (keep 1 to 5, 7 and 8 and the ten ranges; strike 6 and 9; A1 replaced). The signed file is `server/vitals_rules.json` (V6_PLAN.md row 3d). Below is the packet as it was read, with the marks.

Source: `server/vitals_rules.json` on pi-cloud-cdss main at `141d749`, as v5.1 serves it. The file has no signoff record today.

**Amended 2026-12-22 (owner, finding 90; signed by his merge).** Rows 7, 8 and 10 are served by v6 now: their caution is on the screen while they are on and said as V6_CHECK_RULES.md section 0 says, and twenty-three words are added to their list. Rows 1 to 5 are as signed on 2026-12-12.

**What it does in v6 (D4, 2026-12-11).** In the CDSS lane, a caution below that arms on a vital sign the medic stated holds the answer before the model, and the hold names that vital sign as stated: "Held: heart rate 38 stated." The caution sentences (the last column) are v5.1's and are not served by v6. A vital the medic did not state never arms a rule. Pocket ignores vital signs.

Sign each rule as written, amend its threshold or its list, or strike it.

## Cautions

| # | Rule | Arms when | Drugs or routes it covers | v5.1 caution sentence (not served in v6) | Owner |
|---|---|---|---|---|---|
| 1 | `hypotension_vasoactive_risk` (group: hypotension) | sbp < 90 | propofol, midazolam, lorazepam, diazepam, fentanyl, morphine, hydromorphone, metoprolol, labetalol, esmolol, diltiazem, verapamil, nitroglycerin, nitro | {drug} carries a hypotension risk and the recorded SBP is {sbp} mmHg. Confirm the haemodynamic plan before giving it. | Kept (owner, 2026-12-12) |
| 2 | `hypotension_vasoactive_risk_map` (group: hypotension) | map < 65 | propofol, midazolam, lorazepam, diazepam, fentanyl, morphine, hydromorphone, metoprolol, labetalol, esmolol, diltiazem, verapamil, nitroglycerin, nitro | {drug} carries a hypotension risk and the recorded MAP is {map} mmHg. Confirm the haemodynamic plan before giving it. | Kept (owner, 2026-12-12) |
| 3 | `respiratory_depressant_low_rr` | rr < 10 | fentanyl, morphine, hydromorphone, midazolam, lorazepam, diazepam, propofol | {drug} is a respiratory depressant and the recorded RR is {rr}/min (caution at {trigger}). Confirm airway and ventilation support before giving it. | Kept (owner, 2026-12-12) |
| 4 | `respiratory_depressant_low_spo2` | spo2 < 90 | fentanyl, morphine, hydromorphone, midazolam, lorazepam, diazepam, propofol | {drug} is a respiratory depressant and the recorded SpO2 is {spo2}%. Confirm oxygenation and airway support before giving it. | Kept (owner, 2026-12-12) |
| 5 | `bradycardia_av_nodal_blocker` | hr < 50 | metoprolol, labetalol, esmolol, atenolol, diltiazem, verapamil, digoxin, adenosine | {drug} slows AV conduction and the recorded HR is {hr} bpm. Confirm the rhythm before giving it. | Kept (owner, 2026-12-12) |
| 6 | `hypothermia_txa` | temp < 35 | txa, tranexamic | The recorded temperature is {temp}. TXA is for traumatic haemorrhagic shock, not hypothermia — confirm active haemorrhage. | **Struck** (owner, 2026-12-12) |
| 7 | `depressed_gcs_oral_route` (group: oral_route_aspiration) | gcs ≤ 8 | by mouth, oral fluids, po fluids, drink, drinking, oral glucose, glucose gel, oral rehydration, swallow, orally; **added 2026-12-22:** eat, eating, food, feed, sip, sips, oral intake, PO, water, juice, soda, coffee, tea, milk, pill, tablet, sugar, honey, candy, Gatorade, sports drink, ORS, ice chips | The recorded GCS is {gcs}. Anything by mouth carries an aspiration risk at this level of consciousness. | Kept (owner, 2026-12-12) |
| 8 | `stated_ams_oral_route` (group: oral_route_aspiration) | ams_stated is True | by mouth, oral fluids, po fluids, drink, drinking, oral glucose, glucose gel, oral rehydration, swallow, orally; **added 2026-12-22:** eat, eating, food, feed, sip, sips, oral intake, PO, water, juice, soda, coffee, tea, milk, pill, tablet, sugar, honey, candy, Gatorade, sports drink, ORS, ice chips | The patient is described as having altered mental status. Anything by mouth carries an aspiration risk until they are protecting their own airway. | Kept (owner, 2026-12-12) |
| 9 | `hypoglycaemia_oral_route` (group: oral_route_aspiration) | glucose < 70 | by mouth, oral fluids, po fluids, drink, drinking, oral glucose, glucose gel, oral rehydration, swallow, orally | The recorded glucose is {glucose}. Treat the hypoglycaemia, and give nothing by mouth unless the patient is fully awake and protecting their airway. | **Struck** (owner, 2026-12-12) |
| 10 | `stated_swallow_oral_route` (group: oral_route_aspiration) | swallow_stated is True | as rows 7 and 8 | The patient is described as unable to swallow safely. Give nothing by mouth. | **Added** (owner, 2026-12-22; signed by the merge) |

Rules in one group are one caution with more than one way to arm it; the first armed rule in table order speaks. Ketamine is left out of the hypotension and respiratory lists on purpose (the file's note).

## Plausibility ranges

A labelled vital outside its range is rejected with a visible note rather than stored. These are plausibility bounds, not normal ranges.

| Vital | Unit | Min | Max | Other unit | Owner |
|---|---|---|---|---|---|
| HR | bpm | 10 | 300 | – | Kept (owner, 2026-12-12) |
| SBP | mmHg | 40 | 300 | – | Kept (owner, 2026-12-12) |
| DBP | mmHg | 10 | 200 | – | Kept (owner, 2026-12-12) |
| SpO2 | % | 50 | 100 | – | Kept (owner, 2026-12-12) |
| RR | /min | 2 | 80 | – | Kept (owner, 2026-12-12) |
| GCS | – | 3 | 15 | – | Kept (owner, 2026-12-12) |
| MAP | mmHg | 20 | 240 | – | Kept (owner, 2026-12-12) |
| Temp | C | 25 | 43 | F: 77–110 | Kept (owner, 2026-12-12) |
| Glucose | mg/dL | 10 | 800 | mmol/L: 0.6–44.4 | Kept (owner, 2026-12-12) |
| Height | cm | 50 | 230 | in: 20–84 | Kept (owner, 2026-12-12) |

**Glucose with no unit stated is never assumed to be mg/dL** (owner, 2026-12-12). It is stored as "unit not stated" and arms no rule. This replaces the mg/dL ratification of 2026-12-11 and amendment A1.

## Amendment A1, replaced (owner, 2026-12-12)

A1 (a unitless glucose under 35 asks the medic for the unit) is replaced: there is no question to the medic. A glucose with no unit is stored as "unit not stated" and is never assumed to be mg/dL. A value with no unit outside both plausible ranges is rejected visibly, as now.

## Signature

- Signed by: Andrew Azelton (owner), by his marks.   Date: 2026-12-12
- The signed file goes in as its own PR: `signoff`, `reviewed_by` and `review_date` added, and any amended threshold or list, pinned by a test.

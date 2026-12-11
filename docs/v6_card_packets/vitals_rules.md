# Signing packet: vital-sign rules (`vitals_rules.json`)

**Status: not signed.** Owner ruling, 2026-12-11: the file gets signed. It does not block the v6 plan.

Source: `server/vitals_rules.json` on pi-cloud-cdss main at `141d749`, as v5.1 serves it. The file has no signoff record today.

**What it does in v6 (D4, 2026-12-11).** In the CDSS lane, a caution below that arms on a vital sign the medic stated holds the answer before the model, and the hold names that vital sign as stated: "Held: heart rate 38 stated." The caution sentences (the last column) are v5.1's and are not served by v6. A vital the medic did not state never arms a rule. Pocket ignores vital signs.

Sign each rule as written, amend its threshold or its list, or strike it.

## Cautions

| # | Rule | Arms when | Drugs or routes it covers | v5.1 caution sentence (not served in v6) | Owner |
|---|---|---|---|---|---|
| 1 | `hypotension_vasoactive_risk` (group: hypotension) | sbp < 90 | propofol, midazolam, lorazepam, diazepam, fentanyl, morphine, hydromorphone, metoprolol, labetalol, esmolol, diltiazem, verapamil, nitroglycerin, nitro | {drug} carries a hypotension risk and the recorded SBP is {sbp} mmHg. Confirm the haemodynamic plan before giving it. | [ ] sign [ ] amend [ ] strike |
| 2 | `hypotension_vasoactive_risk_map` (group: hypotension) | map < 65 | propofol, midazolam, lorazepam, diazepam, fentanyl, morphine, hydromorphone, metoprolol, labetalol, esmolol, diltiazem, verapamil, nitroglycerin, nitro | {drug} carries a hypotension risk and the recorded MAP is {map} mmHg. Confirm the haemodynamic plan before giving it. | [ ] sign [ ] amend [ ] strike |
| 3 | `respiratory_depressant_low_rr` | rr < 10 | fentanyl, morphine, hydromorphone, midazolam, lorazepam, diazepam, propofol | {drug} is a respiratory depressant and the recorded RR is {rr}/min (caution at {trigger}). Confirm airway and ventilation support before giving it. | [ ] sign [ ] amend [ ] strike |
| 4 | `respiratory_depressant_low_spo2` | spo2 < 90 | fentanyl, morphine, hydromorphone, midazolam, lorazepam, diazepam, propofol | {drug} is a respiratory depressant and the recorded SpO2 is {spo2}%. Confirm oxygenation and airway support before giving it. | [ ] sign [ ] amend [ ] strike |
| 5 | `bradycardia_av_nodal_blocker` | hr < 50 | metoprolol, labetalol, esmolol, atenolol, diltiazem, verapamil, digoxin, adenosine | {drug} slows AV conduction and the recorded HR is {hr} bpm. Confirm the rhythm before giving it. | [ ] sign [ ] amend [ ] strike |
| 6 | `hypothermia_txa` | temp < 35 | txa, tranexamic | The recorded temperature is {temp}. TXA is for traumatic haemorrhagic shock, not hypothermia — confirm active haemorrhage. | [ ] sign [ ] amend [ ] strike |
| 7 | `depressed_gcs_oral_route` (group: oral_route_aspiration) | gcs ≤ 8 | by mouth, oral fluids, po fluids, drink, drinking, oral glucose, glucose gel, oral rehydration, swallow, orally | The recorded GCS is {gcs}. Anything by mouth carries an aspiration risk at this level of consciousness. | [ ] sign [ ] amend [ ] strike |
| 8 | `stated_ams_oral_route` (group: oral_route_aspiration) | ams_stated is True | by mouth, oral fluids, po fluids, drink, drinking, oral glucose, glucose gel, oral rehydration, swallow, orally | The patient is described as having altered mental status. Anything by mouth carries an aspiration risk until they are protecting their own airway. | [ ] sign [ ] amend [ ] strike |
| 9 | `hypoglycaemia_oral_route` (group: oral_route_aspiration) | glucose < 70 | by mouth, oral fluids, po fluids, drink, drinking, oral glucose, glucose gel, oral rehydration, swallow, orally | The recorded glucose is {glucose}. Treat the hypoglycaemia, and give nothing by mouth unless the patient is fully awake and protecting their airway. | [ ] sign [ ] amend [ ] strike |

Rules in one group are one caution with more than one way to arm it; the first armed rule in table order speaks. Ketamine is left out of the hypotension and respiratory lists on purpose (the file's note).

## Plausibility ranges

A labelled vital outside its range is rejected with a visible note rather than stored. These are plausibility bounds, not normal ranges.

| Vital | Unit | Min | Max | Other unit | Owner |
|---|---|---|---|---|---|
| HR | bpm | 10 | 300 | – | [ ] sign [ ] amend |
| SBP | mmHg | 40 | 300 | – | [ ] sign [ ] amend |
| DBP | mmHg | 10 | 200 | – | [ ] sign [ ] amend |
| SpO2 | % | 50 | 100 | – | [ ] sign [ ] amend |
| RR | /min | 2 | 80 | – | [ ] sign [ ] amend |
| GCS | – | 3 | 15 | – | [ ] sign [ ] amend |
| MAP | mmHg | 20 | 240 | – | [ ] sign [ ] amend |
| Temp | C | 25 | 43 | F: 77–110 | [ ] sign [ ] amend |
| Glucose | mg/dL | 10 | 800 | mmol/L: 0.6–44.4 | [ ] sign [ ] amend |
| Height | cm | 50 | 230 | in: 20–84 | [ ] sign [ ] amend |

**Glucose with no unit stated is read as mg/dL.** Ratified as mg/dL by the owner, 2026-12-11, with the guard in amendment A1 below.

## Amendments for the owner's signature

Not yet in the file. Each goes into `vitals_rules.json` only in its own PR (V6_PLAN.md row 3d), with a test.

**A1. A unitless glucose under 35 asks for the unit (owner, 2026-12-11).** A glucose stated with no unit and a value under 35 is not read as mg/dL and not acted on: no rule arms on it, and the medic is asked for the unit. Below 35 the two units mean opposite emergencies (32 is a critical low in mg/dL and a high in mmol/L). A value of 35 or more with no unit is read as mg/dL, as now. A stated unit is always honoured.

- Proposed ask, for the owner's wording: "Glucose 32: mg/dL or mmol/L?"
- Proposed file change: `"unitless_ask_below": 35` in the glucose range, read by `vitals.py`.
- Owner: [ ] sign as written  [ ] amend  [ ] strike


## Signature

- Signed by: ________   Date: ________
- The signed file goes in as its own PR: `signoff`, `reviewed_by` and `review_date` added, and any amended threshold or list, pinned by a test.

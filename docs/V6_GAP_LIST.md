# EdgeCDSS v6: JTS dose gap list

2026-12-08. Part of [V6_PLAN.md](V6_PLAN.md), PR 0. This is the input to the JTS signing packets. Nothing here is a dose, and nothing here is signed.

**Question (owner ruling 1, 2026-12-08):** for every drug or fluid the JTS guidelines dose: does Pocket have it, and does the archive (`pre-v2.0-archive`) already hold a signed entry and a vial strength?

## Counts

| | Drugs or fluids |
|---|---|
| A. Already in Pocket's EMS list (the EMS entry stays the dose) | 29 |
| B. Gap: the archive holds a signed entry | 13 |
| C. Gap: nothing signed in the archive | 99 |
| D. Gap: dosed only in SMOG, not in a JTS CPG | 7 |
| E. Next to an amount, but not a human dose to sign | 37 |

Three EMS drugs have no JTS dose: buprenorphine, droperidol and ipratropium. Ipratropium is named once with no amount.

## How the list was made

- **Guidelines:** the 90 PDFs in `server/data/jts_protocols` on the Jetson (untracked), turned into text with `pdftotext -layout`. Every file gave text, so none are scans. SMOG CY24 is in that folder too; it is marked separately because it is not a JTS CPG.
- **A dose:** an amount (mg, mcg, g, mEq, mmol, units, mL, mL/kg, L, %) with a drug or fluid name within 40 characters before it or 25 after. The names came from `drug_lexicon.json`, both Pocket banks, a fluid and blood-product list, and the names the first pass found next to amounts without a match (acetazolamide, filgrastim and others).
- **Six names were added by hand** because their dose sits farther from the name: ketorolac (SMOG), tenecteplase, glycopyrrolate, potassium iodide, dimercaprol and daptomycin.
- **Sorting into E was a judgment, row by row**, and the reason is given in the table. Dog-only means every amount is in a military working dog (MWD) guideline.
- **Limits:**
  - A drug whose amount sits more than 40 characters from its name, in a layout this did not catch, can be missing.
  - "Dosed in" counts guidelines where a name and an amount sit together. It is not a check that the guideline tells you to give that amount.
  - The packet step checks each entry against its page.
- **Pocket now:** `bank/ems/bank.json` on Pocket main. "speaks (n)" is the number of entries that speak; "signed, silent" means signed but not spoken.
- **Archive, Pocket bank:** `bank/retired/pfc/bank.json` at Pocket's `pre-v2.0-archive` (108 entries, 25 drugs).
- **Archive, EdgeCDSS contracts:** `server/drug_contracts.json` at this repo's `pre-v2.0-archive`. It holds more signed entries than the Pocket bank (for example lidocaine, ondansetron and aspirin), because the Pocket bank was exported on 2026-11-04.
- **Archive, vial strength:** `bank/retired/pfc/kit.json` (6 vials). Four more strengths appear only on the v5.1.0 bag list (`server/drug_concentrations.json`, not tracked, no signer recorded). They are shown as "v5.1.0 bag list".

## Archive caveat

Of the 130 signed entries in the archived contracts, only 56 cite a JTS guideline. 20 cite SMOG, and 54 cite something else: owner declarations, migrated calculator values or WHO. A signed archive entry is a head start, not a JTS card. Each one is re-sourced to a JTS page in its packet, or left out.

## Owner's rule for overlaps

Where a drug is in the EMS list, the EMS entry stays the dose, and no JTS entry is added for that drug (section A). This includes indications the EMS list does not cover. For example, ketamine for repeated post-intubation sedation was signed from JTS in the archive. In v6 Pocket holds it, because ketamine is an EMS drug.

## A. Already in Pocket's EMS list: the EMS entry stays the dose (29)

No JTS entry is added for these drugs. The archive columns show the signed JTS work that stays retired.

| Drug or fluid | Pocket now (EMS) | Dosed in (human guidelines) | Archive: Pocket bank | Archive: EdgeCDSS contracts | Archive: vial strength |
|---|---|---|---|---|---|
| acetaminophen | speaks (4) | Analgesia and Sedation Management during Prolonged Field Care, Management of COVID-19 in Austere Operational Environments, Prolonged Casualty Care Guidelines, SMOG, Traumatic Brain Injury PFC | yes (4) | yes (6) | no |
| adenosine | speaks (2) | SMOG | no | no | no |
| albuterol | speaks (3) | Burn Care CPG, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Crush Syndrome PFC, SMOG | no | no | no |
| amiodarone | speaks (5) | SMOG | no | no | no |
| aspirin | speaks (1) | Acute Coronary Syndrome, SMOG | no | yes (1) | no |
| atropine | speaks (5) | Airway Management in Trauma, Airway Management of Traumatic Injuries, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, SMOG | yes (6) | yes (9) | no |
| calcium chloride | speaks (8) | Burn Care CPG, Crush Syndrome PFC, Inhalation Injury Toxic and Industrial Chemical Exposure, SMOG | yes (1) | yes (1) | no |
| dexamethasone | speaks (12) | Altitude Emergencies Prehospital Environment, Aural Blast Injury Acoustic Trauma and Hearing Loss, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Ocular Injuries Vision-Threatening Conditions PFC, SMOG | no | no | no |
| dextrose | speaks (5) | Burn Care CPG, Burn Management PFC, Catastrophic Non-Survivable Brain Injury, Crush Syndrome PFC, Drowning Management, Frozen Deglycerolized Red-Blood Cells +8 more | yes (5) | yes (6) | no |
| diltiazem | speaks (2) | SMOG | no | no | no |
| diphenhydramine | speaks (11) | Analgesia and Sedation Management during Prolonged Field Care, Behavioral Health, Damage Control Resuscitation PFC, Global Spider and Scorpion Envenomation Management, Prehospital Blood Transfusion, SMOG | no | no | no |
| epinephrine | speaks (14) | Burn Care CPG, Eye Trauma Initial Care, Management of COVID-19 in Austere Operational Environments, Nutrition Using Enteral and Parenteral Methods, Ocular Injuries Vision-Threatening Conditions PFC, Prehospital Blood Transfusion +4 more | yes (13) | yes (17) | no (v5.1.0 bag list: 1 mg / 1 mL) |
| fentanyl | speaks (19) | Airway Management in Trauma, Analgesia and Sedation Management during Prolonged Field Care, Burn Care CPG, Pain Anxiety Delirium, SMOG, Traumatic Brain Injury PFC | yes (3) | yes (3) | no |
| glucagon | speaks (4) | SMOG | no | no | no |
| hydroxocobalamin | speaks (2) | Burn Care CPG, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management | no | no | no |
| ibuprofen | speaks (2) | Frostbite and Immersion Foot Care, Ocular Evaluation Disposition After Laser Exposure, SMOG | no | no | no |
| ketamine | speaks (11) | Airway Management in Prolonged Field Care, Airway Management in Trauma, Airway Management of Traumatic Injuries, Analgesia and Sedation Management during Prolonged Field Care, Anesthesia for Trauma Patients, Pain Anxiety Delirium +3 more | yes (20) | yes (21) | 500 mg / 10 mL vial |
| lidocaine | speaks (5) | Airway Management in Trauma, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Mechnical Ventilation Basics, Ocular Injuries Vision-Threatening Conditions PFC, Prehospital Blood Transfusion, SMOG +2 more | no | yes (3) | no |
| magnesium sulfate | speaks (9) | Management of COVID-19 in Austere Operational Environments, Nutrition Using Enteral and Parenteral Methods, SMOG | no | no | no |
| midazolam | speaks (17) | Airway Management in Prolonged Field Care, Analgesia and Sedation Management during Prolonged Field Care, Behavioral Health, Burn Care CPG, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, SMOG +2 more | yes (10) | yes (10) | no (v5.1.0 bag list: 5 mg / 1 mL or 5 mg / 5 mL) |
| naloxone | speaks (7) | Analgesia and Sedation Management during Prolonged Field Care, Behavioral Health, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Chemical Biological, Radiological Nuclear Injury Part1 Initial Response, Pain Anxiety Delirium, Prolonged Casualty Care Guidelines +1 more | yes (4) | yes (4) | 0.4 mg / 1 mL ampoule |
| nitroglycerin | signed, silent | Acute Coronary Syndrome | no | no | no |
| norepinephrine | speaks (2) | Acute Coronary Syndrome, Burn Care CPG, Nutrition Using Enteral and Parenteral Methods, SMOG, Sepsis Management PFC | yes (4) | yes (6) | no |
| olanzapine | signed, silent | Behavioral Health | no | no | no |
| ondansetron | speaks (5) | Analgesia and Sedation Management during Prolonged Field Care, Burn Care CPG, CBRN 3, Eye Trauma Initial Care, Ocular Injuries Vision-Threatening Conditions PFC, SMOG +1 more | no | yes (2) | no |
| pralidoxime | speaks (3) | Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, SMOG | no | no | no |
| rocuronium | speaks (2) | Airway Management in Trauma, Airway Management of Traumatic Injuries, Anesthesia for Trauma Patients | yes (2) | yes (2) | 100 mg / 10 mL vial |
| sodium bicarbonate | signed, silent | Burn Care CPG, CBRN 3, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Hyperkalemia and Dialysis in Deployed Setting, Inhalation Injury Toxic and Industrial Chemical Exposure, SMOG +1 more | no | no | no |
| tranexamic acid | speaks (6) | Acute Coronary Syndrome, Anesthesia for Trauma Patients, Damage Control Resuscitation, Damage Control Resuscitation PFC, JTS CPG Author Guidance, Prolonged Casualty Care Guidelines +3 more | yes (2) | yes (5) | 1000 mg / 10 mL ampoule |

## B. Gap, and the archive already holds a signed entry (13)

These are the first packet. Each archived entry is re-checked against a JTS page before signing (see "Archive caveat").

| Drug or fluid | Dosed in (human guidelines) | Archive: Pocket bank | Archive: EdgeCDSS contracts | Archive: vial strength |
|---|---|---|---|---|
| artesunate | Sepsis Management PFC | yes (1) | yes (1) | no |
| calcium gluconate | Burn Care CPG, Crush Syndrome PFC, Damage Control Resuscitation PFC, Inhalation Injury Toxic and Industrial Chemical Exposure, SMOG | yes (3) | yes (3) | no (v5.1.0 bag list: 1000 mg / 10 mL) |
| cefazolin | Cervical Thoracolumbar Spine Injury, Infection Prevention in Combat-related Injuries, SMOG, Traumatic Brain Injury PFC, Wound Management PFC | yes (8) | yes (8) | no |
| ceftriaxone | Infection Prevention in Combat-related Injuries, Management of COVID-19 in Austere Operational Environments, Prolonged Casualty Care Guidelines, SMOG, Sepsis Management PFC, Traumatic Brain Injury PFC | yes (4) | yes (4) | no |
| ertapenem | Crush Syndrome PFC, Infection Prevention in Combat-related Injuries, Management of COVID-19 in Austere Operational Environments, Ocular Injuries Vision-Threatening Conditions PFC, Prolonged Casualty Care Guidelines, SMOG +3 more | yes (1) | yes (1) | no |
| hypertonic saline | Hyperkalemia and Dialysis in Deployed Setting, Management of COVID-19 in Austere Operational Environments, Ocular Injuries Vision-Threatening Conditions PFC, Prehospital Blood Transfusion, Prolonged Casualty Care Guidelines, SMOG +3 more | yes (1) | yes (1) | no |
| levetiracetam | Prolonged Casualty Care Guidelines, SMOG, TBI Neurosurgery Deployed Environment, Traumatic Brain Injury PFC | yes (3) | yes (3) | no |
| lorazepam | Behavioral Health, Burn Care CPG, Pain Anxiety Delirium, SMOG, TBI Neurosurgery Deployed Environment, Traumatic Brain Injury PFC | yes (2) | yes (2) | 4 mg / 2 mL ampoule |
| morphine | Analgesia and Sedation Management during Prolonged Field Care, Burn Care CPG, Pain Anxiety Delirium, SMOG | yes (4) | yes (4) | no (v5.1.0 bag list: 10, 2 or 1 mg / 1 mL) |
| moxifloxacin | Crush Syndrome PFC, Eye Trauma Initial Care, Infection Prevention in Combat-related Injuries, Ocular Injuries Vision-Threatening Conditions PFC, Prolonged Casualty Care Guidelines, SMOG +2 more | yes (1) | yes (1) | no |
| phytonadione (vitamin K) | Nutrition Using Enteral and Parenteral Methods, Stroke Cerebrovascular Emergencies Deployed Setting | yes (1) | yes (1) | no |
| propofol | Anesthesia for Trauma Patients, Nutrition Using Enteral and Parenteral Methods, Pain Anxiety Delirium, SMOG | yes (2) | yes (2) | no |
| succinylcholine | Airway Management in Trauma, Airway Management of Traumatic Injuries, SMOG | yes (3) | yes (3) | 100 mg / 2 mL ampoule |

## C. Gap, nothing signed in the archive (99)

| Drug or fluid | Dosed in (human guidelines) | Archive: Pocket bank | Archive: EdgeCDSS contracts | Archive: vial strength |
|---|---|---|---|---|
| acetazolamide | Altitude Emergencies Prehospital Environment, Eye Trauma Initial Care, Ocular Injuries Vision-Threatening Conditions PFC, SMOG | no | no | no |
| acetylcysteine | Management of COVID-19 in Austere Operational Environments | no | no | no |
| acyclovir | Ocular Injuries Vision-Threatening Conditions PFC | no | no | no |
| albumin | Acute Respiratory Failure, Burn Care CPG, Nutrition Using Enteral and Parenteral Methods, TBI Neurosurgery Deployed Environment | no | no | no |
| alteplase | Acute Coronary Syndrome, SMOG, Stroke Cerebrovascular Emergencies Deployed Setting | no | no | no |
| amikacin | Hyperkalemia and Dialysis in Deployed Setting | no | no | no |
| amoxicillin | Eye Trauma Initial Care, Ocular Injuries Vision-Threatening Conditions PFC, Wound Management PFC | no | no | no |
| ampicillin | Management of COVID-19 in Austere Operational Environments | no | no | no |
| antivenom | Global Spider and Scorpion Envenomation Management | no | no | no |
| atorvastatin | Acute Coronary Syndrome | no | no | no |
| azithromycin | Management of COVID-19 in Austere Operational Environments | no | no | no |
| bisacodyl | Nutrition Using Enteral and Parenteral Methods | no | no | no |
| budesonide | Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management | no | no | no |
| bupivacaine | Airway Management in Prolonged Field Care, Airway Management in Trauma, Amputation Evaluation and Treatment, Vascular Injury | no | no | no |
| calcium | Anesthesia for Trauma Patients, Burn Care CPG, CBRN 3, Damage Control Resuscitation, Damage Control Resuscitation PFC, Hyperkalemia and Dialysis in Deployed Setting +3 more | no | no | no |
| cefepime | Hyperkalemia and Dialysis in Deployed Setting | no | no | no |
| cefotetan | Infection Prevention in Combat-related Injuries | no | no | no |
| ciprofloxacin | Cervical Thoracolumbar Spine Injury, Infection Prevention in Combat-related Injuries | no | no | no |
| clindamycin | Crush Syndrome PFC, Infection Prevention in Combat-related Injuries, Ocular Injuries Vision-Threatening Conditions PFC, TBI Neurosurgery Deployed Environment, Wound Management PFC | no | no | no |
| clonidine | Behavioral Health, Pain Anxiety Delirium | no | no | no |
| clopidogrel | Acute Coronary Syndrome | no | no | no |
| codeine | Nutrition Using Enteral and Parenteral Methods, Prolonged Casualty Care Guidelines | no | no | no |
| cryoprecipitate | Damage Control Resuscitation, Stroke Cerebrovascular Emergencies Deployed Setting | no | no | no |
| daptomycin | Hyperkalemia and Dialysis | no | no | no |
| desmopressin | TBI Neurosurgery Deployed Environment | no | no | no |
| dexmedetomidine | Pain Anxiety Delirium | no | no | no |
| diazepam | Behavioral Health, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Ocular Injuries Vision-Threatening Conditions PFC, SMOG, Traumatic Brain Injury PFC | no | no | no |
| dimercaprol | CBRN | no | no | no |
| dopamine | Acute Coronary Syndrome, Nutrition Using Enteral and Parenteral Methods, SMOG | no | no | no |
| doxycycline | CBRN Part 4 General Approach to Biological Casualties, Management of COVID-19 in Austere Operational Environments, Ocular Injuries Vision-Threatening Conditions PFC, Wound Management PFC | no | no | no |
| enoxaparin | Burn Care CPG, Management of COVID-19 in Austere Operational Environments, Prevention of Venous Thromboembolism, Stroke Cerebrovascular Emergencies Deployed Setting, TBI Neurosurgery Deployed Environment | no | no | no |
| erythromycin | Nutrition Using Enteral and Parenteral Methods, SMOG | no | no | no |
| etomidate | Airway Management in Trauma, Airway Management of Traumatic Injuries, SMOG | no | no | no |
| famotidine | Management of COVID-19 in Austere Operational Environments | no | no | no |
| filgrastim | CBRN 3 | no | no | no |
| fluconazole | Prolonged Casualty Care Guidelines, Sepsis Management PFC | no | no | no |
| flumazenil | Analgesia and Sedation Management during Prolonged Field Care | no | no | no |
| fluticasone | Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Inhalation Injury Toxic and Industrial Chemical Exposure | no | no | no |
| fosphenytoin | TBI Neurosurgery Deployed Environment | no | no | no |
| glycopyrrolate | Analgesia and Sedation PFC | no | no | no |
| haloperidol | Behavioral Health, Pain Anxiety Delirium | no | no | no |
| heparin | Acute Coronary Syndrome, Burn Care CPG, Hyperkalemia and Dialysis in Deployed Setting, Management of COVID-19 in Austere Operational Environments, Prevention of Venous Thromboembolism, Stroke Cerebrovascular Emergencies Deployed Setting +2 more | no | no | no |
| hextend | Burn Care CPG, SMOG | no | no | no |
| hydrocodone | Prolonged Casualty Care Guidelines | no | no | no |
| hydrocortisone | Anesthesia for Trauma Patients, Burn Care CPG, Sepsis Management PFC | no | no | no |
| hydromorphone | Analgesia and Sedation Management during Prolonged Field Care, SMOG, Traumatic Brain Injury PFC | no | no | no |
| imipenem | Hyperkalemia and Dialysis in Deployed Setting | no | no | no |
| insulin | Catastrophic Non-Survivable Brain Injury, Crush Syndrome PFC, Hyperkalemia and Dialysis in Deployed Setting, SMOG | no | no | no |
| lactated ringers | Burn Care CPG, Hyperkalemia and Dialysis in Deployed Setting, Management of COVID-19 in Austere Operational Environments, Prehospital Blood Transfusion, Prolonged Casualty Care Guidelines, SMOG | no | no | no |
| levofloxacin | Hyperkalemia and Dialysis in Deployed Setting, Infection Prevention in Combat-related Injuries, Management of COVID-19 in Austere Operational Environments, Ocular Injuries Vision-Threatening Conditions PFC, SMOG, Sepsis Management PFC +2 more | no | no | no |
| losartan | Acute Coronary Syndrome | no | no | no |
| mannitol | Ocular Injuries Vision-Threatening Conditions PFC, Prehospital Blood Transfusion, SMOG, TBI Neurosurgery Deployed Environment, Traumatic Brain Injury PFC | no | no | no |
| meloxicam | Prolonged Casualty Care Guidelines | no | no | no |
| meropenem | Hyperkalemia and Dialysis in Deployed Setting | no | no | no |
| methylprednisolone | Acute Respiratory Failure, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Global Spider and Scorpion Envenomation Management, Ocular Injuries Vision-Threatening Conditions PFC, Prehospital Blood Transfusion, SMOG | no | no | no |
| metoclopramide | Nutrition Using Enteral and Parenteral Methods | no | no | no |
| metoprolol | Acute Coronary Syndrome | no | no | no |
| metronidazole | Cervical Thoracolumbar Spine Injury, Infection Prevention in Combat-related Injuries, Prolonged Casualty Care Guidelines, SMOG, Sepsis Management PFC, TBI Neurosurgery Deployed Environment +1 more | no | no | no |
| nicardipine | Stroke Cerebrovascular Emergencies Deployed Setting | no | no | no |
| nifedipine | Altitude Emergencies Prehospital Environment, SMOG | no | no | no |
| normal saline | Analgesia and Sedation Management during Prolonged Field Care, Burn Care CPG, CBRN 3, Catastrophic Non-Survivable Brain Injury, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Damage Control Resuscitation +16 more | no | no | no |
| omeprazole | Management of COVID-19 in Austere Operational Environments | no | no | no |
| oral rehydration salts | Burn Care CPG, Burn Management PFC, Sepsis Management PFC | no | no | no |
| oxycodone | Prolonged Casualty Care Guidelines | no | no | no |
| pegfilgrastim | CBRN 3, Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management | no | no | no |
| phenobarbital | Traumatic Brain Injury PFC | no | no | no |
| phenylephrine | Nutrition Using Enteral and Parenteral Methods, SMOG | no | no | no |
| phenytoin | SMOG, TBI Neurosurgery Deployed Environment, Traumatic Brain Injury PFC | no | no | no |
| piperacillin | Eye Trauma Initial Care, Hyperkalemia and Dialysis in Deployed Setting | no | no | no |
| plasma | Burn Care CPG, Damage Control Resuscitation PFC, SMOG, TBI Neurosurgery Deployed Environment, Use of TBI WB Biomarkers after Potentially Concussive Event | no | no | no |
| plasma-lyte | Burn Management PFC, SMOG, Sepsis Management PFC | no | no | no |
| platelets | Damage Control Resuscitation, Damage Control Resuscitation PFC, High Bilateral Amputations Dismounted Complex Blast Injury, Interfacility Transport of Patients between Theater Medical Treatment Facilities, SMOG, Stroke Cerebrovascular Emergencies Deployed Setting +1 more | no | no | no |
| potassium chloride | Nutrition Using Enteral and Parenteral Methods | no | no | no |
| potassium iodide | CBRN 3 | no | no | no |
| prednisone | Aural Blast Injury Acoustic Trauma and Hearing Loss, Ocular Evaluation Disposition After Laser Exposure | no | no | no |
| protamine | Stroke Cerebrovascular Emergencies Deployed Setting | no | no | no |
| prothrombin complex concentrate | Stroke Cerebrovascular Emergencies Deployed Setting | no | no | no |
| prussian blue | CBRN 3 | no | no | no |
| pseudoephedrine | Ocular Injuries Vision-Threatening Conditions PFC | no | no | no |
| quetiapine | Behavioral Health, Pain Anxiety Delirium | no | no | no |
| rabies immune globulin | Wound Management PFC | no | no | no |
| red blood cells | Austere Resuscitative Surgical Care, Damage Control Resuscitation, Damage Control Resuscitation PFC, En Route Care Patient Packaging, Frozen Deglycerolized Red-Blood Cells, High Bilateral Amputations Dismounted Complex Blast Injury +3 more | no | no | no |
| romiplostim | CBRN 3 | no | no | no |
| ropivacaine | Analgesia and Sedation Management during Prolonged Field Care, Pain Anxiety Delirium | no | no | no |
| rosuvastatin | Acute Coronary Syndrome | no | no | no |
| sargramostim | CBRN 3 | no | no | no |
| sildenafil | Altitude Emergencies Prehospital Environment | no | no | no |
| sodium nitrite | Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Inhalation Injury Toxic and Industrial Chemical Exposure | no | no | no |
| sodium thiosulfate | Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management, Inhalation Injury Toxic and Industrial Chemical Exposure | no | no | no |
| tadalafil | Altitude Emergencies Prehospital Environment | no | no | no |
| tenecteplase | Acute Coronary Syndrome | no | no | no |
| thiamine | Nutrition Using Enteral and Parenteral Methods | no | no | no |
| ticagrelor | Acute Coronary Syndrome | no | no | no |
| tramadol | Prolonged Casualty Care Guidelines | no | no | no |
| vancomycin | Eye Trauma Initial Care, Hyperkalemia and Dialysis in Deployed Setting, Infection Prevention in Combat-related Injuries, Prolonged Casualty Care Guidelines, SMOG, Sepsis Management PFC +1 more | no | no | no |
| vasopressin | Anesthesia for Trauma Patients, Burn Care CPG, Management of COVID-19 in Austere Operational Environments, Prolonged Casualty Care Guidelines, SMOG | no | no | no |
| vecuronium | Airway Management in Trauma, Management of COVID-19 in Austere Operational Environments, SMOG | no | no | no |
| whole blood | Damage Control Resuscitation, Damage Control Resuscitation PFC, Frozen Deglycerolized Red-Blood Cells, High Bilateral Amputations Dismounted Complex Blast Injury, Hypothermia Prevention Treatment, Prehospital Blood Transfusion +2 more | no | no | no |
| zinc sulfate | Nutrition Using Enteral and Parenteral Methods | no | no | no |

## D. Gap, dosed only in SMOG, not in a JTS CPG (7)

| Drug or fluid | Dosed in (human guidelines) | Archive: Pocket bank | Archive: EdgeCDSS contracts | Archive: vial strength |
|---|---|---|---|---|
| dobutamine | SMOG | no | no | no |
| furosemide | SMOG | no | no | no |
| ketorolac | SMOG | no | no | no |
| labetalol | SMOG | no | no | no |
| procainamide | SMOG | no | no | no |
| promethazine | SMOG | no | no | no |
| racemic epinephrine | SMOG | no | no | no |

## E. Found next to an amount, but not a human dose to sign (37)

Listed so nothing is dropped silently.

| Drug or fluid | Why not a dose to sign | Dosed in (human guidelines) | Dog (MWD) guidelines |
|---|---|---|---|
| amphetamine | product strengths in a medication list, not a dose | Behavioral Health | — |
| atomoxetine | product strengths in a medication list, not a dose | Behavioral Health | — |
| atovaquone | adherence figure, not a dose | CBRN Part 4 General Approach to Biological Casualties | — |
| bupropion | product strengths in a medication list, not a dose | Behavioral Health | — |
| buspirone | product strengths in a medication list, not a dose | Behavioral Health | MWD CPG |
| butorphanol | dog (MWD) doses only |  | Transfusion in Military Working Dog |
| caffeine | content of supplements, not a dose | Behavioral Health | — |
| carbamazepine | product strengths in a medication list, not a dose | Behavioral Health | — |
| cefotaxime | dog (MWD) doses only |  | MWD CPG |
| cephalexin | dog (MWD) doses only |  | MWD CPG |
| citalopram | product strengths in a medication list, not a dose | Behavioral Health | — |
| colloid | fluid class; see albumin, Hextend, plasma | Burn Care CPG, Burn Management PFC | — |
| crystalloid | fluid class; see LR, NS, Plasma-Lyte | Acute Extremity Compartment Syndrome and Role of Fasciotomy (CS) in Extremity War Wounds, Burn Care CPG, Crush Syndrome PFC, Damage Control Resuscitation, Management of COVID-19 in Austere Operational Environments, Prehospital Blood Transfusion +3 more | Heat Injury MWD CPG c9, MWD CPG, Transfusion in Military Working Dog |
| escitalopram | product strengths in a medication list, not a dose | Behavioral Health | — |
| fluoxetine | product strengths in a medication list, not a dose | Behavioral Health | — |
| freeze-dried plasma | dog (MWD) doses only |  | Heat Injury MWD CPG c9 |
| gabapentin | product strengths in a medication list, not a dose | Behavioral Health | — |
| hydroxyzine | product strengths in a medication list, not a dose | Behavioral Health | — |
| mefloquine | adherence figure, not a dose | CBRN Part 4 General Approach to Biological Casualties | — |
| methylene blue | dog (MWD) doses only |  | MWD CPG |
| mirtazapine | product strengths in a medication list, not a dose | Behavioral Health | — |
| modafinil | product strengths in a medication list, not a dose | Behavioral Health | — |
| nortriptyline | product strengths in a medication list, not a dose | Behavioral Health | — |
| oxygen | a gas given by flow or FiO2; Pocket speaks no flows, and the number check does not count oxygen as a drug | Acute Coronary Syndrome, Acute Respiratory Failure, Airway Management in Trauma, Airway Management of Traumatic Injuries, Altitude Emergencies Prehospital Environment, Burn Care CPG +16 more | Heat Injury MWD CPG c9, MWD CPG, Transfusion in Military Working Dog |
| pantoprazole | dog (MWD) doses only |  | Arachnid Snake Envenomation MWD CPG c11, Heat Injury MWD CPG c9 |
| paroxetine | product strengths in a medication list, not a dose | Behavioral Health | — |
| potassium | lab value (K+ level), not a dose | Crush Syndrome PFC, Hyperkalemia and Dialysis in Deployed Setting, Nutrition Using Enteral and Parenteral Methods, SMOG | Heat Injury MWD CPG c9, MWD CPG, Normal Clinical Parameters MWD c2 |
| prazosin | product strengths in a medication list, not a dose | Behavioral Health | — |
| propranolol | product strengths in a medication list, not a dose | Behavioral Health | — |
| pyridostigmine | tablet strength only (30 mg tablet) | Chemical Biological Radiological Nuclear Injury Response Part 2 Medical Management | — |
| sertraline | product strengths in a medication list, not a dose | Behavioral Health | — |
| tetracaine | 0.5% strength only, topical | Eye Trauma Initial Care, Ocular Injuries Vision-Threatening Conditions PFC, Wound Management PFC | — |
| topiramate | product strengths in a medication list, not a dose | Behavioral Health | — |
| trazodone | product strengths in a medication list, not a dose | Behavioral Health | — |
| valproate | product strengths in a medication list, not a dose | Behavioral Health | — |
| venlafaxine | product strengths in a medication list, not a dose | Behavioral Health | — |
| verapamil | named beside another drug's dose; no own dose | SMOG | — |

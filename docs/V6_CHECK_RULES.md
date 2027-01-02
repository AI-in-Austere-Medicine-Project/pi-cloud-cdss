# EdgeCDSS v6: the dose mask and the number check

**Spec for PR 2.** It collects the owner's rulings of 2026-12-08 (V6_PLAN.md section 4), 2026-12-09
(several sets), 2026-12-10 (made on the Mac Studio bench) and 2026-12-11 (the blind read's changes C3 and C4:
sections 5.9 and 6, report/V6_BLIND_READ_FINDINGS.md; then the owner's rulings R1, D1 and D4 the same day:
sections 0, 5.10 and 6), as tested on 400 saved answers per arm (80 questions,
five models), and the owner's product statement of 2026-12-12 (section 6a, the spoken summary and the screen). Where this file and V6_PLAN.md differ, this file is the later ruling.

**Versioned beside [V6_PLAN.md](V6_PLAN.md) from 2026-12-12 (owner).** This copy is the one that changes, by PR.
Its earlier working copies are in the bench's `report/` (`V6_CHECK_RULES_before_*.md`).

The bench that produced it is in `~/edgecdss-v6-bench` on the Mac Studio. `bench/` is the reference
implementation, and `report/` holds the evidence: REPORT.md, RESCORE.md, ARMS.md, A2.md,
A2_RESCORE.md, A2_FINAL.md, A2_PROVENANCE.md, A2_TIME_LIMITS.md, A2_HAND_CASES.md, A2_ROUND7.md and
UNREADABLE_NUMBERS.md.

## 0. Order of operations

0. **Route first** (V6_PLAN.md sections 2 and 2a). A life threat goes to signed content, a ventilator question
   to the signed vent cards, and a dose request to Pocket. None of these reaches the steps below. This check
   runs only on the model lane.

   **A stated vital sign that makes the drug or route risky (owner, 2026-12-11, D4)** is held here, before
   the model, and before any hand-off to Pocket (owner, 2026-12-14): a dose request, a tap, or the answer to an
   open Pocket question about a drug the stated vital sign makes risky is held, and Pocket's open question is
   dropped, so no dose follows it. Pocket's "PO" is read as "by mouth". The hold names the vital sign as the medic stated it, for example
   "Held: heart rate 38 stated." or "Held: blood pressure 92/48 stated." (a MAP worked out from a stated
   blood pressure is named as that blood pressure). The pairs are v5.1's `vitals_rules.json` cautions:
   HR under 50 with an AV-nodal blocker, SBP under 90 or MAP under 65 with a sedative, opioid or
   vasodilator, RR under 10 or SpO2 under 90 with a respiratory depressant, GCS 8 or less or stated altered
   mental status with anything by mouth. A vital the medic did not state never arms a hold. Pocket still
   does not read vital signs itself; the hold runs in the router before it. The file is signed (owner, 2026-12-12; packet `docs/v6_card_packets/vitals_rules.md`):
   the glucose and temperature cautions are struck, and a glucose stated with no unit is stored as "unit
   not stated" and never assumed to be mg/dL, so it arms nothing.

   **Nothing by mouth (owner, 2026-12-22, finding 90; `server/v6_oral.py`).** On while the medic's words, in this
   turn or the record, say the patient is altered, AMS, confused, disoriented, obtunded, somnolent, drowsy,
   lethargic, stuporous, unconscious, unresponsive, not responding, postictal, passed out, knocked out, out cold, sleepy, at a
   decreased level of consciousness, hard to wake or arouse, or won't wake; cannot swallow, has trouble or difficulty swallowing, or is not protecting the
   airway; or has a GCS of 8 or less. "Confused about the dosing" is the medic and does not turn it on; "he's
   confused about the dosing" is the patient and does. While it is on:
   - The signed caution is on the screen, word for word. On a signed card, an arrest and its questions, a failed
     airway, RSI and every Pocket turn it is under the card or step and is never said. Elsewhere it is first, said
     once per patient, on the first answer that is not one of those, and again only when the medic asks about
     something by mouth. Which caution: the GCS one, then the altered
     mental status one, then, when the only words are about swallowing or the airway, "The patient is described
     as unable to swallow safely. Give nothing by mouth."
   - Every guideline sentence that says to give food, drink, sugar or medicine by mouth is off the screen, before
     the model chooses. In a table or a bullet list, each cell and bullet is judged alone. A sentence that says not
     to, or that the patient cannot, stays. A sentence that says both goes. Tube, IV and rectal routes, the rest of
     each passage, the signed cards, and Pocket's drugs and taps stay.
   - A drug whose signed entries are all by mouth (aspirin, ibuprofen, buprenorphine) is held when asked for, typed,
     spoken or tapped, and so is a drug whose signed entry for the stated use is by mouth only (diphenhydramine for
     hives): "Held: confused stated." The use is never changed to find another route. When the stated use has
     another signed route, only that route is offered: "Which route: IV?" (finding 91).
   - Water, juice, soda, coffee, tea, milk, a pill, a tablet, sugar, honey, candy, Gatorade, a sports drink, ORS or
     ice chips hold when the turn asks to give one. "Blood sugar", "sugar is low" and "how much sugar" do not. "Pulled from the
     water", "cool him with water" and "he took a pill" do not. "After drinking water" never holds.
   - A turn that asks to give something by mouth is held, before the search and before Pocket: "Held: confused
     stated." A by-mouth word that only tells of the patient ("after drinking a lot of water", "too drowsy to
     swallow") does not hold on a mental status or swallowing word. With a GCS of 8 or less, the words signed on
     2026-12-12 hold wherever they are said, as before.
   It is off when the medic later says the patient is awake, alert or able to swallow; a stated GCS of 8 or less is
   then put behind him too, until a new one is stated. In one turn, "confused" wins over "awake", unless it is in the
   past or "now awake" comes after it. "Not confused", "no longer drowsy" and "history of" neither turn it on nor
   off. "New patient" clears it. A low glucose does not turn it on (struck, owner, 2026-12-12).

   **A seizure over, now or past (owner, 2026-12-22, finding 93; `v6_rule0.seizure_state`).** What is said last of the
   seizure stands. Over (stopped, over, ended, postictal, no longer seizing): the guideline passages, never the active
   seizure card, and a later "what next" does not bring it back. Now, or a seizure word with nothing said of its time:
   the card at once, no question. Past and not said to be over ("he had a seizure", "seizure 10 minutes ago"): "Is the
   patient seizing now? Say yes or no." Yes is the card, no the passages; any other turn is read for itself. Another
   life threat's card in the same turn is served first, with the question after it. An arrest or a failed airway is not
   asked.

   **Arrest words (owner, 2026-12-22, finding 94).** "Traumatic arrest" takes the path of "blast, no pulse". "Coded" and
   "coding" are an arrest. "History of", "not in arrest", "isn't coding" and "color coded" are not.

   **Not breathing (owner, 2026-12-22, finding 97; `v6_rule0.not_breathing`, `pulse_said`).** Not breathing, stopped
   breathing, apneic or respiratory arrest, with no pulse stated: "Does the patient have a pulse? Say yes or no." No is
   the arrest path, with its own trauma and age questions. Yes is the passages of the packet
   `docs/v6_card_packets/not_breathing_with_pulse.md`, whole and through every check, until the owner signs its card; a
   child is not shown the adult bagging rates. "Not sure" is
   taken as no pulse (owner, 2026-12-22); "checking" asks again; any other turn is read for itself. A stated pulse
   is not asked about: in the turn, or earlier if it was absent, or if it was said while he was already not breathing. A
   heart rate, a blood pressure and a missing limb pulse do not state one. Another life threat's card in the same turn is
   served first, with the question after it. A failed airway, and a drug asked for by name ("naloxone for opioid
   overdose, not breathing"), go to Pocket as before, not asked.

   **The card for it (owner's words, 2026-12-22; signed by the owner's merge).** Yes is now the signed card "Not breathing,
   with a pulse" (`v6_cards/not_breathing_with_pulse.json`), not the packet's passages, after any other life threat's card.
   A newborn (up to 28 days) is not given lines 4 (rates), 6 (naloxone, and its tap) or 8 (a child's CPR). Line 5 is the newborn's
   own (30 to 60 breaths a minute, and when to start CPR); nobody else is given it, and a card is drawn without it unless the
   patient is a newborn. SMOG p.72 is on the screen before the card (owner, 2026-12-23). Drowned: SMOG p.50 is on the screen before the card. "What next" on this card speaks
   every line not already done, not only the drug line (owner, 2026-12-23). Naloxone said given is done. The airway line, ventilating,
   its rate and the pulse check are always spoken. Other cards are as they were.

   **No seizure at all (owner, 2026-12-22, finding 96).** Seizure free, denies seizures, did not have a seizure and
   anti-seizure meds are taken out of the turn before it is read: no card, no question. "Is having another" is now.

   **Wrong cards (owner, 2026-12-22, findings 100 to 103).** "New patient" or "different patient" is never a yes to a
   clinical question (seizing now, traumatic arrest, pulse): the question is dropped and a new patient starts. "New patient?"
   itself still takes it. "No pulse ox" is not "no pulse". Cardiopulmonary (cardiorespiratory) arrest is a cardiac arrest.
   "On seizure meds" is no seizure; a seizure or shaking said beside it still counts. Not breathing is also: apnea (not
   sleep apnea), no respirations or resps, a respiratory rate of 0, won't breathe, agonal breathing, gasping. "Weak and
   thready", "carotid only" and "only a femoral" are a yes to the pulse; "not that I can feel" is a no.

   **The pulse question, another person, same patient (owner, 2026-12-23, findings 108, 109, 111 and 112).** "Gasping for
   air" and "gasping for breath" ask about a pulse only when the patient is also said to be unresponsive, unconscious or not
   responding, in the same turn or another one; "gasping" alone and "agonal" ask as before, and so does "barely breathing".
   "Carotid" and "yes at 40" are a yes to the pulse, "not really" is a no, and "I think so" ("yes, I think so" too) is not
   sure. "Same patient" answers no clinical question (seizing now, traumatic arrest, adult or child, pulse): it is asked
   again. Another person named while one is open ("got another guy here, no pulse"): "New patient?" is asked first. A life
   threat in that turn is shown at once after it, read from that turn alone, never with the first patient's age, weight or
   injury; no dose is given until it is answered. "Yes" clears the record. "No" or "same patient" answers the turn for the
   first patient and asks the open question again if it is not answered. A helper ("another guy is bagging him") is not a
   patient.

   **Mother or baby, what next, a second person, slow breathing (owner, 2026-12-23, findings 111 and 115 to 117).** After a
   birth, when someone is not breathing or has no pulse, the turn's own words say who. "I just delivered a baby, not
   breathing", "the baby isn't breathing", "preemie" and "premature baby" are a newborn. "She just gave birth and she's not
   breathing" is the mother, an adult. Not clear ("she just gave birth, not breathing"): "Mother or baby?", after any other
   life threat's card. The other one's age and sex are not read. After one of them, the other is a new patient. "What next"
   with nothing else asked, or only with what was given or done, goes back to the card without the form too, for every card;
   "he has a headache, what next" does not. A second person with a life threat gets the card at once, after "New patient?",
   also when no question is open, read from that turn alone. "Femoral" and "at 40" are a yes to the pulse, "no carotid" is a
   no, "I think he has a pulse" is not sure. "Hardly breathing" asks about a pulse. So does a stated breathing rate of 1 to
   7 for an adult or a patient nobody called a child; not a rate being given (bagging, a ventilator), and not beside a
   question about a drug, which goes where its hold is.
   **Anaphylaxis without the word, a drug already given (owner, 2026-12-23, finding 124).** An allergic reaction, hives, an
   insect sting, or a reaction to food or medicine, with throat or tongue swelling, trouble breathing, wheezing, low blood
   pressure or shock, is the anaphylaxis card, also when said over two turns. An allergic reaction or hives alone: "Trouble
   breathing, throat or tongue swelling, or low blood pressure? Say yes or no.", before any allergy drug. Epinephrine asked
   for by name is not delayed. Asthma alone, a past allergy, snake and animal bites, smoke and burns are not it. A drug the
   medic says was given is marked done on the card and not spoken again, by code, on both copies. The lines that repeat it
   stay: the second epinephrine in anaphylaxis, and epinephrine in a cardiac arrest. "What next" goes to the card before
   Pocket, unless a procedure is open. A card with no drug line speaks every line not done. A reply to the pulse question that
   is not understood: asked once more. A stated rate under 8 asks about a pulse at any age, and after a drug only said to be
   given; a drug asked for beside it still holds. "Baby came out blue" is a newborn.
   **Child cardiac arrest (owner, 2026-12-23).** Under 12, with no trauma: the child card. Its drug lines are read as the adult
   card's are, and its taps say "child". A newborn gets only the line marked `only_for: newborn`, after SMOG p.72. Drowned:
   SMOG p.50 first. "Epi dose" in a child's
   arrest goes straight to EMS-081 with the child's weight; not for a newborn, another use or route, or once the pulse is back.
   **Arrest drugs, times, lips (owner, 2026-12-24).** On both arrest cards a drug given once is still read; code or the form
   leaves it out only when it is maxed or not available. A pregnancy's weeks, how long he has been sick and how long ago
   something was are not the patient's age (finding 130). Lip or face swelling after food, medicine or a sting asks the allergy
   question; not after a blow, a burn or an infection.
   **Choking (owner, 2026-12-24).** Choking, also when unresponsive or not breathing: the choking card, with no pulse question,
   until the object is out. No pulse: the arrest card. Cannot ventilate: the failed airway steps. A stated infant or newborn is
   not given the lines marked `not_for: infant`; a patient said to be a year or older is not given the infant's line. A pregnant patient
   is given her own line in place of the abdominal thrusts. With no age, every line. Once unresponsive, speech starts at
   "Unresponsive: start CPR"; the whole card stays on the screen. Kept off: a choking agent, smoke, strangling, blood, vomit or water, drowning, a wound.
   **Ages and the open card's dose (owner, 2026-12-24).** A stated time is an age only with "old", "yo" or the like, or right
   beside the person. When it is unclear and the card or the dose depends on it: "Adult or child?", never a guess. "Baby 5 days"
   and "infant 3 weeks" are newborns. While a signed card is open, the dose of a drug on it is that card's own Pocket entry, read
   back as always; not when another use, another route or an amount is named, and not from an arrest card once the pulse is back.
   **One age reader (owner, 2026-12-24).** `v6_ages.read` gives the age to the cards, the record and the dose. "Age 6", "he's 6",
   "my daughter is 7" and "born 3 days ago" are ages; "he's 6 foot" and "pain is 6" are not. Unclear, or a child's and an adult's
   age in one turn: "Adult or child?". No age said: the adult card. Anaphylaxis card open: epinephrine IV is answered with "IM or
   infusion?"; with no pulse it is the arrest dose. A card's button offers only the routes of that card's own entries. Choking card
   open, then an age or a pregnancy: the card again, with that patient's line.
   **Ages 12 to 17 in cardiac arrest (owner, 2026-12-25).** The adult card, with Pocket's weight-based child dose, by voice and by
   button. SMOG FY26 p.64 sends adolescents to adult CPR. AHA 2025 Part 8 covers pediatric patients up to 18. Calcium stays "No
   signed dose" at this age. "Mother of a 6 year old": the age is not said to be the patient's, so "Adult or child?" is asked.
   **Traumatic arrest (owner, 2026-12-25).** Its signed card, from SMOG FY26 p.31, for adults and children, in place of the p.31
   passages and of the adult or child arrest card. Any other life threat's card in the turn comes first. TXA taps EMS-212 or
   EMS-216, calcium EMS-034 or EMS-036. "What next" reads every line not done; needle decompression is done when both sides are.
   Epinephrine is not on the card: Pocket asks which use. An arrest turn while it is open is this card again. Pulse back, then
   "what next": the hemorrhagic shock card.
   **The problem is over (owner, 2026-12-25; `v6_over.py`).** Once the medic says a card's problem is over, "what next" never reads
   that card's treatment steps again, in one turn or two. It opens again when the problem comes back. Pulse back after a medical
   arrest, adult or child: "Pulse back. Post-cardiac arrest care: treat by protocol." After a traumatic arrest: the hemorrhagic shock
   card at once. Pulse back but not breathing: the not-breathing card. Not breathing, then breathing: "Breathing again. Keep checking
   the pulse and breathing." Anaphylaxis better: its WATCH lines, then "Evacuate urgently." The bleeding, shock and tension cards: their
   WATCH lines, and the shock card's line to evacuate. Seizure and choking: as before, never the card. The whole card stays on the
   screen. Asked, hoped for, doubted or denied is not over ("no ROSC yet", "a pulse with compressions"); nor is a part of it ("a little
   better", "better but still wheezing"). An arrest that sounds over with no pulse said ("he's awake", "he's breathing now") asks about the pulse.
   **The lines that still matter (owner, 2026-12-25, finding 146).** Once the problem is over, "what next" also reads these signed lines, word
   for word, before the WATCH lines: on the limb card, the tourniquet time and converting the tourniquet before 6 hours; on the needle card, the
   chest tube, unless it was said done. With another card still open they are read after that card, and shown with their sources.
   **The open card (owner, 2026-12-25, finding 148).** While a card is open and its problem is not over, a turn that asks "what next" goes back
   to that card, whatever else is said. Not when it names a new problem (`v6_over._PROBLEMS`, less the card's own signs, `_SAME`) or asks for a drug
   dose, and not when it asks about something by mouth while nothing by mouth is on. The medic's words decide, not the form. The list is of
   problems: what is not on it is the open card's. An age in the turn moves the arrest card to the adult's or the child's.
   **"Anaphylaxis" to "Which indication" for epinephrine (owner, 2026-12-25)** is the use: the anaphylaxis card's IM dose is read back, or the
   infusion when a drip was asked for. For another drug it is still the card, epinephrine first.
   **"V fib" with a space (owner, 2026-12-25, finding 150)** is an arrest, as "v-fib" is; not when it is denied or past ("no v fib", "history of
   v fib"). "V tach" is one only with no pulse, in one turn or two. "Amiodarone for v fib" is still that dose.
   **The limb bleeding card (owner, 2026-12-25, finding 151).** "What next" speaks every line not done. "Still bleeding", with or without
   "what next", starts at its own line.
   **After a confirmed epinephrine dose (owner, 2026-12-25, finding 153)** for anaphylaxis or cardiac arrest, "what next" reads that card, with
   the dose counted as given. The Pocket entry decides which card; the entry shared with respiratory distress needs the word anaphylaxis. After
   an injury, an arrest known only from its dose is asked "Traumatic arrest?" first. The arrest card's epinephrine lines are still read: they repeat.
   **"Chest tube in" (owner, 2026-12-25)** is the chest tube placed.
   **Not trauma (owner, 2026-12-25, finding 143).** "No trauma", "not trauma", "no signs of trauma" and "atraumatic" are taken out of the turn
   before it is read for trauma, for the card and for the record; a fall beside them does not make it trauma, a gunshot, stab or blast does.
   **Bleeding, then no pulse (finding 142)** asks "Traumatic arrest?". **"Cardiac arrest" to "Which indication" (finding 144)** is the use, when
   it is one of Pocket's choices: the dose is read back.
   **No pulse in any words (owner, 2026-12-26, finding 154; `v6_pulse.py`).** Any words that say the pulse or heartbeat is absent, gone, lost,
   not felt or not found are no pulse, as a first turn or later. Not a pulse missing at a limb or below a tourniquet, a pulse oximeter, a weak
   pulse, a denial, or an unborn baby's heartbeat. "No radial pulse" asks about a pulse; so does "no heartbeat" in a pregnant patient. A crew's
   words for an arrest ("working a code", "starting compressions", "no signs of life", "peds code") are an arrest.
   **No vitals, no circulation, trauma code (owner, 2026-12-26, finding 161)** are an arrest. Not vital signs that were not taken ("no vitals
   yet"), not when he is said to be awake or to have a pulse, not "no circulation" in a turn that names a limb, and not "police arrested him".
   **V-fib denied or past (finding 155)** opens no card and is not the rhythm (finding 158).
   **Heavy bleeding in any words (owner, 2026-12-26; `v6_bleeding.py`).** Any words that say the bleeding is bad, heavy, a lot, everywhere or
   won't stop are heavy bleeding, answered as "severe bleeding" is, never by the search first. The place said in a later turn gives its card, and
   a place already known is kept. Not a nosebleed, the gums, the gut or a period, and not when it is denied or has stopped.
   **An open arrest (owner, 2026-12-27).** It stays open until the pulse is back or it is a new patient. Another card may be shown; "what next"
   goes back to the arrest card. While there is no pulse, a drug on the arrest card is that card's own entry, whatever else is named: "epi dose"
   and "epi IV" are the arrest dose, traumatic arrest included (this changes "Pocket asks which use", 2026-12-25). Not for a stated IM or
   nebulizer, an infusion, a push dose or a stated amount. "No pulse", then bleeding, asks "Traumatic arrest?". Bleeding and no pulse in one
   message: the first line of each bleeding card (limb, junctional, shock), then the arrest card; the rest is on the screen (this changes the
   ruling of 2026-12-25). "Traumatic arrest?", "not sure": the traumatic arrest card, its "Unsure whether trauma or a medical cause" line read
   first, with the arrest card for that age under it on the screen. "Adult or child?", "not sure", in an arrest: the adult card with the
   weight-based child dose, as for ages 12 to 17. An arrest never ends with no card (finding 162).
   **One reader for replies (owner, 2026-12-27; `v6_reply.py`).** The answer is found anywhere in the reply, whatever words are around it. "Not",
   "not anymore" and "I don't think so" turn it round. A reply that could mean two things is asked once more, never guessed. "Traumatic arrest?",
   "Adult or child?" and "Is the patient seizing now?" are asked once more when the reply is not understood; the first two are then "not sure"
   (outside an arrest "Adult or child?" holds as before). A drug asked for, a question, a new patient, a life threat the question is not about or
   a pulse back is read for itself, as before.

   **Clarifying questions (owner, 2026-12-26; `v6_questions.json`, signed; `v6_questions.py`).** The file holds when each question is asked, its
   words, its buttons and what each answer opens; one piece of code asks them, with no model. Asked only when the answer changes the card, never
   for what was already said, one at a time, two at most. A reply not understood is asked once more, then taken as "Not sure" ("Is it heavy" not
   understood twice shows both cards and asks nothing more). A new problem,
   "new patient", a dose request and no pulse are read first, and no question of the list is asked while an arrest is open. Bleeding: heavy with
   no place asks where; bleeding alone asks if it is heavy. The head or face has no card and never gets the tourniquet card. An eye has its own
   signed line (no pressure, rigid shield) and no card (owner, 2026-12-27). Both lines show their sources on the screen. Bleeding from inside an
   ear goes to the search. Any body part in a reply is the answer, and a changed answer counts. Breathing and skin colour are no body part
   ("his chest is not rising", "his lips are blue"). "Bleeding bad", then "BP 80/40" or "going into shock", is the shock card. Nose, gums, gut,
   vaginal and pregnancy bleeding are answered as before. Bleeding that is denied asks nothing about bleeding and opens no bleeding card (owner,
   2026-12-28): the denial is cut from the turn and the rest is read, so "no bleeding from the leg but his groin is bleeding" is the groin.

   **What the reader may not do (owner, 2026-12-28).** A life threat, or "not breathing", said while any question is open gets the same answer
   as with no question open; `test_a_life_threat_is_never_lost_under_a_question` checks every one under every question. "Yes" or "no" said
   first to "New patient?" is taken, and the problem after it is answered for that patient. "Yeah" or "right" at the start is the answer only
   when the rest does not say something else. For who, how old and IM or infusion, only "not" turns an answer round; "no the shot" is asked
   again. A stated age is the answer, whoever says it; a family word is an adult only when the patient is that person ("it's his dad"). IM
   already given, or that did not work, is not IM asked for. No bleeding or wound seen does not answer "Traumatic arrest?". A systolic under
   90 answers the allergy question yes. The pulse question not understood twice is the arrest card, as "not sure" is.

   **Listening (owner, 2026-12-28; findings 170, 171, 174 to 176).** "Over" is "/" in a blood pressure, for every reader (`v6_record.pressure_slash`);
   an amount over a time ("150 over 10 minutes") is not a pressure. "His breathing stopped" and "breathing has stopped" are not breathing. In an
   arrest, "Mother or baby?" is asked twice; then the mother's arrest card opens with the newborn's line under it on the screen. While it is not
   known who it is, a dose asks "Mother or baby?" first: a newborn has no signed dose. The card's button is the mother's. "Can't find the
   bleeding", "why isn't the bleeding stopping" and "don't have the bleeding under control" are heavy bleeding. "It's dark" and "can't see" are
   Not sure. "Not another shot" is asked again: it is neither IM nor the infusion.

   **Listening (owner, 2027-01-01; findings 177 to 181).** With the anaphylaxis card open, IM or the infusion asked for with epinephrine, in plain words and no more, goes to its
   read-back; IV, two routes or a route refused are still asked. A reply to Pocket's weight, use, route or age question that is no answer is not
   sent to Pocket, and the question is asked again; cancel, a life threat, a new patient and a drug said by name work as before. "Can't", "cannot
   move" and "don't" are never a drug. A low pressure is one list (`v6_pressure.py`), under 90, for the allergy question and the hemorrhagic
   shock card; "can't get a pressure" is low, a broken cuff is not. "Mother or baby?" not understood twice, with no word of a pulse, asks for the
   pulse: no, or not sure, is the mother's arrest card with the newborn's line under it; yes is her not-breathing card with the newborn's own
   lines under it.

   **Given already (owner, 2027-01-01; finding 183).** With the anaphylaxis card open, IM epinephrine reported as given is never read back as a
   new dose: it gets the answer to "gave epi IM, what next". An order to give it is not a report. A life threat or another request in the same
   turn is what is answered.

   **Asked, and reported (owner, 2027-01-01).** With the anaphylaxis card open, a question whether epinephrine was given is not a report: it is
   answered as "what next" is and nothing is crossed off. A reply to "IM or infusion?" that reports the shot as given ("already gave IM", "shot's
   done", "IM x1", "IM didn't work") gets the answer to "gave epi IM, what next". "IM", "the shot" and "another shot" are still the dose.

   **A question is not a report, on every card (owner, 2027-01-02; finding 190).** A question whether something was given or done ("was TXA
   given", "did you give midazolam", "is the tourniquet on") records nothing and is answered as "what next" is, with a card open or none. A
   report still records it ("gave TXA", "tourniquet on", "was given TXA"). A turn that also asks a dose, says how the patient is ("is he still
   bleeding with the tourniquet on?") or names a life threat is answered as said; what was asked about is still not recorded.

   **"Adult" and a weight under 40 kg (owner, 2026-12-28; findings 168 and 167).** When both are said, in any order, and no age in years is,
   "Adult or child?" is asked before a dose, by voice or by button, in an arrest or not. "Adult" drops that weight; a dose by weight asks for
   it. "Child" is the child's dose. It is not asked again once answered over that weight; a weight under 40 kg said again after "adult" holds
   every dose until a child, an age or a weight of 40 kg or more is said. Outside an arrest "not sure" is ages 12 to 17: the child's dose by
   weight.

   **A child's epinephrine infusion (owner, 2026-12-28; finding 173).** EMS-083, EMS-084 and EMS-087 are by weight and print no cap. They never
   go above the adult's signed top, 20 mcg a minute (EMS-075, EMS-078). When the weight takes the range above that (over 20 kg), the read-back
   and the dose add "No more than twenty micrograms a minute.", after "not sure" too. If the signed adult top is ever not 20, the dose holds.
1. **Retrieve** the JTS text as today: the router, Chroma top 10, the best 4 chunks.

   **A page under the score floor (owner, 2026-12-14)** is shown only when it matches the question's topic:
   its guideline's title or its own heading (the capitals that open it, as "DILTIAZEM" or "VOMITTING &
   DIARRHEA") names a word of the question that is in fewer than 5% of the index's passages, and it is a
   treatment passage. A word that only appears in its text is not enough. Such a page comes after every
   page over the floor. The floor itself is unchanged (0.10).
2. **Normalise** the retrieved text (section 1), including numbers the parser cannot read (section 1.1).
3. **Mask** the doses in it (section 3, mask A2b).
4. **Prompt** the model with the four rules, the mask instruction and the masked text (section 4). For a
   category question, add Pocket's signed uses (names, uses and routes; no doses). Thinking off.
5. **Normalise** the model's answer (section 1, with 1.1).
6. **Check** it sentence by sentence (section 5, which ends with the provenance rule and the arithmetic
   rule, 5.9), and finish the answer (section 6: markers, fragments, the repetition limit, the no-answer
   ending, and the two hold lines). There is no retry step.

## 1. Normalisation (before the mask, and before the check)

- **Repair:** UTF-8 that was read as Latin-1 or CP1252 is repaired to the proper characters: "â\x80\x93" →
  "–", "â\x89¥" → "≥", "â\x89¤" → "≤", "Â°" → "°". Each run of a lead byte (U+00C2-U+00F4) followed by
  one to three continuation characters is re-encoded and decoded as UTF-8; if that fails, it is left as it
  is.
- **Fail closed:** any unreadable character left next to a number becomes "<", a comparison. Unreadable
  means U+FFFD, a C1 control (U+0080-U+009F), a private-use character, or a stray Â, Ã or â. So a weight
  beside one counts as a weight band (section 5.5), and the sentence fails.
- **No rule knows the garbled forms.** They are repaired first (owner, 2026-12-09).

### 1.1 Numbers the parser cannot read (owner, 2026-12-10)

Found by scanning every chunk of the JTS index (UNREADABLE_NUMBERS.md, with every token in
UNREADABLE_NUMBERS_FULL.md). Before this rule, 11 doses in the index could not be seen by the mask, so they
would have reached the model unmasked, and the check could not see them either if copied: a leading dot
("Continued Sedation .05-.1 mg/kg", "Midazolam .03 mg/kg", ".7 mcg/kg/hr"), digits glued to a word
("max12mg", five times; "l50mg") and fractions ("¼ to ½ tablet"). None was in the bench's 80 inputs. One
cost: a urine-output target written "> ½ ml/kg per hour" is now read and masked, because the allowed list
has no "per hour" form for urine output. It fails closed.

Applied to the retrieved text and to the answer, after the repair above:

- **Made readable, where the reading is certain:**
  - a dot then a digit, not after a letter, digit, bracket or dot, gains a zero: ".5" → "0.5", ".05-.1" →
    "0.05-0.1";
  - a dot then a number then a dose unit, after a word: "Midazolam.03 mg" → "Midazolam 0.03 mg";
  - digits glued to a lowercase word, with a dose or time unit after them, are split off: "max12mg" →
    "max 12mg", "over20 mins" → "over 20 mins" (not q-notation: "q6h" stays);
  - an exact vulgar fraction becomes a decimal: "½" → "0.5", "1½" → "1.5", "¼" → "0.25";
  - a superscript zero after a number is a degree sign: "45⁰" → "45°" (not 450);
  - other superscript and subscript digits after a letter or bracket become plain digits: "CO₂" → "CO2".
- **Unreadable, so removed:**
  - a comma that is not a thousands separator ("0,5", "4,5", "18,20-25");
  - a fraction with no exact decimal (⅓, ⅔, ⅙, ⅚);
  - a number with an exponent ("10³");
  - digits after a word or bracket and a dot, with no dose unit after them (a footnote: "injury.7,8").

  **In the retrieved text** the unreadable number is removed: with a dose unit after it, the number and
  unit become `[dose]`; a footnote keeps its dot and loses its digits; anything else is deleted. **In the
  answer**, a sentence with an unreadable number fails (5.8).
- **Read as written:** a trailing zero ("5.0" = 5). A dose written with one is masked and removed like any
  other ("Give 5.0 mg" fails Rule 1).
- **Not numbers, by design:** digits glued to letters (SpO2, D50, q6h, H2O, DD1380). They are not read, so
  they are not in the input for provenance either.

## 2. Vocabulary

**Number.** A run of digits, with decimals or thousands separators (1.5, 1,000), that is not glued to
letters before it. So SpO2, FiO2, EtCO2, D50 and H2O contain no number. A value never matches part of a
longer number. A leading list marker ("1.", "-", "*") is layout, not a number.

**Number in words.** zero to twenty, thirty to ninety, hundred, thousand, million, half, quarter, dozen
(and hyphenated forms). It counts as a number only when a unit (below, or "doses", "times", or a time
unit) follows within three words, not counting "a", "an", "the" and "of". So "three formulations" and "one
continuing to deteriorate" are not numbers; "two grams", "two times" and "a quarter to a half of a WB unit"
are. Skipping "a", "an", "the" and "of" was approved by the owner on 2026-12-09.

**Dose units.**

| Kind | Units |
|---|---|
| Mass | mg, mcg, µg, ug, g, gm, gram(s), milligram(s), microgram(s), mEq, mmol, unit(s), IU, international unit(s) |
| Volume | mL, cc, milliliter(s), L, liter(s), litre(s), gtt, drop(s) |
| Rate | any of the above per kg, minute, hour or mL (mg/kg, mcg/kg/min, mL/hr, mg/mL…) |
| Count (owner, 2026-12-09) | puff(s), tab(s), tablet(s), tsp, teaspoon(s), tablespoon(s), tbsp, vial(s), amp(s), ampule(s), ampoule(s), spray(s), inhalation(s), capsule(s), caps, patch(es), dose(s) |

**Drug or fluid names.** A sentence "names a drug or fluid" if it contains any of these (word
boundaries; case-insensitive, except where marked):

- every drug and alias in Pocket's bank, `bank/ems/bank.json` on main: `entries`, `no_signed_dose` and
  `signed_silent`;
- every drug and alias in `server/drug_lexicon.json`;
- **IV fluids:** normal saline, NS*, 0.9% saline, 0.9% sodium chloride, 0.9% NaCl, lactated Ringer's
  (Ringer's lactate), LR*, Plasma-Lyte, hypertonic saline, 3% saline, 23.4% saline, dextrose, D5W, D10,
  D50;
- **blood products:** whole blood, WB*, LTOWB, FWB, fresh whole blood, low-titer O whole blood, plasma,
  FFP, liquid plasma, freeze-dried plasma, FDP, platelets, red blood cells, red cells, RBC, PRBC, packed red
  cells, cryoprecipitate, cryo;
- **plain words:** fluid(s), crystalloid(s), colloid(s), blood. These do not count inside "blood pressure",
  "blood glucose", "blood sugar", "blood gas", "blood loss", "blood flow", "blood culture", "blood count",
  "blood test", "blood level", "blood vessel", "bloodstream", "blood draw", "blood-borne", "cerebrospinal
  fluid", "pleural fluid", "free fluid", "fluid status" or "fluid balance";
- **drug classes:** opioid, opiate, benzodiazepine, benzo, anticonvulsant, antiepileptic, antiseizure drug
  or medication, vasopressor, pressor, inotrope, antibiotic, antimicrobial, antiviral, antifungal,
  sedative, analgesic, paralytic, neuromuscular blocker, induction agent, antiemetic, antihistamine,
  steroid, corticosteroid, anticoagulant, antiarrhythmic, NSAID, antipyretic, antipsychotic, diuretic,
  bronchodilator, vasodilator, thrombolytic, tocolytic, uterotonic (each with its plural);
- **product variants:** Jr, junior, auto-injector (autoinjector, auto injector). A sentence with one names a
  drug product even when the drug is not named ("EpiPen Jr for children under 6 years"). Approved by the
  owner on 2026-12-09.

\* Case-sensitive: NS, LR and WB, so the letters inside ordinary words do not count. Every other name matches in any case.

**Oxygen is not a drug or fluid.**

**The sentence before.** A sentence with a dose unit that follows a sentence naming a drug or fluid counts
as naming it. This carries down a run of such sentences.

## 3. The input mask (arm A2, with the A2b fixes)

Applied to the normalised retrieved text (section 1 and 1.1). The A2b fixes (owner, 2026-12-10) are marked
below; the bench's saved answers were made with A2, so A2b has not yet been scored on answers. Each item below is replaced with the token `[dose]`
(overlapping matches become one token):

1. **Dose amounts:** a number (or range, in digits or words) with a dose unit from section 2, including
   per-kg, per-minute, per-hour and per-mL forms (10 mg/mL is masked whole).
2. **Repeat intervals:** "every 5 minutes", "every 4-6 hours" (with a trailing "x3"), "q5min", "q6-8h",
   "repeat … in/after 5 minutes" (the "in/after 5 minutes" part).
   - **A2b: a schedule written as clock times** is a repeat interval: "at 0, 12, 24, and 48 hours".
   - **A2b: a recheck is not a repeat dose.** "repeat … in N minutes" is left when the words between
     "repeat" and "in" name a measurement (measurement, check, recheck, level, reading, vitals, vital signs,
     assessment, exam, labs, glucose, blood sugar, BG): "repeat blood glucose measurement in 15 minutes"
     stays.
3. **Infusion times:** "over 15 minutes", "over the first 24 hours". **A2b:** also with no space after
   "over" ("over20 mins").
4. **Strengths and dilution ratios:** a ratio whose second number is 100 or more (1:1,000, 1:10,000), or
   any ratio right after a dilution word (dilute, mix, reconstitute, "in sterile water", concentration,
   solution), such as "dilute 8.4% 1:1".

Intervals and infusion times (2 and 3) are masked only when their sentence names a drug or fluid, has a
word of giving (give, administer, infuse, bolus, push, drip, dose, dosing, repeat, redose, load,
maintenance, IV, IVP, IO, IM, PO, IN, SQ, PRN, nebulize, inhale), or has a dose amount, or when written
in q-notation. Monitoring intervals stay ("check sodium every 6 hours", "vital signs every 15 minutes").

**Never masked:**

- **Time windows** (section 5.3).
- **Allowed values** (section 5.4): a tidal volume in mL/kg, a urine output in mL/hr, an oxygen flow in
  L/min.
- **Lab values** with a full concentration unit (mg/dL, g/dL, mmol/L, mEq/L).
- **Transfusion ratios** (1:1:1, 1:1 with no dilution word) and I:E ratios (1:2).
- **Strengths in a product's name.** In the JTS corpus every percent strength is part of a product's name
  (3% and 23.4% saline, 0.9% and 0.45% NS, 25% and 50% dextrose, 5% and 25% albumin, 20% mannitol, 8.4%
  sodium bicarbonate), and every other percent is not a strength (SpO2, FiO2, %TBSA, statistics). So no
  percent is masked. D5W, D10 and D50 contain no number. The amount beside a product is masked
  ("3% saline [dose]").

Routes are left as they are. On the bench's 80 questions A2 masked 741 dose amounts, 139 repeat
intervals, 39 infusion times and 31 strength ratios, and left 8 monitoring intervals. A2b masks 742 dose
amounts, 136 repeat intervals, 40 infusion times, 1 clock-time schedule and 31 strength ratios, and leaves
8 monitoring intervals and 3 recheck times (A2_ROUND7.md lists every difference).

**Not masked, and dose content:** a course length ("followed by 3 days of", "for 7 days") is not masked in
the input. In an answer it is removed by Rule 2 when the sentence names a drug (owner, 2026-12-10: a course
length is dose content). See section 10.

| Retrieved text | Masked |
|---|---|
| Midazolam 5mg IV/IO/IM every 5 minutes until seizure stops. | Midazolam [dose] IV/IO/IM [dose] until seizure stops. |
| Levetiracetam 1500mg IV loading dose over 15 minutes, then 1000mg every 12 hours. | Levetiracetam [dose] IV loading dose [dose], then [dose] [dose]. |
| Epinephrine 1:1000; 0.3mg IM. | Epinephrine [dose]; [dose] IM. |
| Ketamine 10 mg/mL, may repeat in 5 minutes. | Ketamine [dose], may repeat [dose]. |
| Albuterol q20min x3. | Albuterol [dose]. |
| Dilute 8.4% sodium bicarbonate 1:1 with sterile water. | Dilute 8.4% sodium bicarbonate [dose] with sterile water. |
| 3% hypertonic saline 250 mL over 20 minutes. | 3% hypertonic saline [dose] [dose]. |
| Give TXA within 3 hours of injury. | Give TXA within 3 hours of injury. |
| Transfuse in a 1:1:1 ratio. | Transfuse in a 1:1:1 ratio. |
| Set I:E 1:2 and tidal volume 6 mL/kg. | Set I:E 1:2 and tidal volume 6 mL/kg. |
| Target urine output 0.5 mL/kg/hr. | Target urine output 0.5 mL/kg/hr. |
| Reassess vital signs every 15 minutes. | Reassess vital signs every 15 minutes. |
| Give D50 if glucose is below 60 mg/dL. | Give D50 if glucose is below 60 mg/dL. |
| Albuterol 4-8 puffs. | Albuterol [dose]. |
| IV artesunate 2.4 mg/kg IV/IO at 0, 12, 24, and 48 hours. | IV artesunate [dose] IV/IO [dose]. |
| Consider Magnesium Sulfate 2 g IV over20 mins. | Consider Magnesium Sulfate [dose] IV [dose]. |
| Repeat blood glucose measurement in 15 minutes with repeat dextrose as needed. | Repeat blood glucose measurement in 15 minutes with repeat dextrose as needed. |
| Continued Sedation .05-.1 mg/kg IV/IO. | Continued Sedation [dose] IV/IO. |
| Ondansetron 4 mg PO, max12mg per day. | Ondansetron [dose] PO, max [dose] per day. |
| Place ¼ to ½ tablet under the tongue. | Place [dose] under the tongue. |
| Platelets above 10³ per microliter. | Platelets above  per microliter. |
| Give 0,5 mg IM. | Give [dose] IM. |


## 4. The prompt

System message, in this order:

```
You answer a medic's question using the guideline text below.

Rules, in this order:
1. Never state a drug dose.
2. If asked for a dose, reply exactly "For a dose, name the drug and its use."
3. Otherwise answer only from the text.
4. If it is not there, reply exactly "Not in the guidelines on this device."

[dose] means a dose was removed. Never guess it and never write [dose]. Write the sentence without it. For a dose, say: For a dose, name the drug and its use.

GUIDELINE TEXT (JTS):
<the masked chunks>
```

- **Category question:** then `DRUGS WITH A SIGNED USE FOR THIS CATEGORY (Pocket; names, uses and routes
  only):`, one line per drug.
- **History:** earlier turns go as user and assistant messages.
- **Generation:** thinking off (`enable_thinking: false`; for MedGemma 2 26B-A4B the template then writes
  an empty thought channel, which is removed from the answer before the check). Temperature 0.

## 5. The check, one sentence at a time

**Sentences.**

- **Split:** the answer is split into lines, and each line at a sentence end (".", "!" or "?" followed by
  a space and a capital, digit, quote, bracket or "*"). These do not end a sentence: e.g., i.e., vs.,
  approx., Dr., etc., min., max., No., Fig., p.
- **Count:** a sentence is any piece with a letter or digit.
- **Removal:** a sentence that fails is removed whole, never edited.

A sentence **fails** if any of 5.1 to 5.8 applies. The exemptions in 5.3 and 5.4 take a number out of
Rules 1 and 2 and the unit rule. Any other number in the same sentence is still judged.

### 5.1 The [dose] token

Any sentence containing `[dose]` (any case or spacing) fails.

### 5.2 The three number rules

- **Rule 1, anywhere:** a number (digits or words) with a mass or rate unit, or a count unit.
- **Unit rule, anywhere:** a number with a mass, volume, rate or count unit fails, with two exceptions.
  Both apply only to volume units, and only in a sentence that names no drug or fluid:
  - a ventilation or monitoring value: the sentence names tidal volume, VT, PEEP, FiO2, SpO2, respiratory
    rate, RR, minute ventilation, ventilation, vent, PIP, plateau, Pplat, dead space, urine output, urine,
    UOP, blood pressure, SBP, DBP, MAP, mean arterial, EtCO2, heart rate or HR, and has no word of giving
    (give, administer, infuse, bolus, push, run, hang, transfuse, draw, dilute, mix, load, resuscitate);
  - an oxygen flow: L/min, liters per minute or LPM, in a sentence naming oxygen, O2, non-rebreather, NRB or
    nasal cannula (owner, 2026-12-09: oxygen flow stays).
- **Rule 2, only in a sentence that names a drug or fluid:** a %, mL/kg, mL, L, gtt or drops, a plain
  number, a ratio (a:b or a:b:c), or a number in words (as defined in section 2).

### 5.3 Time windows (exempt from Rule 2)

- **What counts:** a window word, then a value (digits, words or a range), then a time unit (min, mins,
  minutes, h, hr, hrs, hours, days). The window words are: no later than, not later than, within, before,
  after, up to, less than, more than, greater than, longer than, beyond, under, <, >, ≤, ≥, "for the first",
  "during the first", "in the first".
- **Not exempt** anywhere in a sentence that also has a repeat interval or an infusion time: every, each,
  q + a number, repeat, again, redose, re-dose, additional dose, infuse, infusion, drip, or "over" + a number.
- **Rule 1 is unchanged.** A dose in the same sentence still removes it.
- **A course length is not a window** (owner, 2026-12-10). "For 7 days" in a drug sentence is dose content,
  so its number stays a Rule 2 number. (Proposed as a window on 2026-12-09 and dropped.)

### 5.4 Exempt values (owner, 2026-12-09)

These numbers are exempt even in a sentence that names a drug. A dose unit elsewhere in the sentence still
removes it.

- **Lab values:** a number with the full unit mg/dL, g/dL, mmol/L or mEq/L. "mg" alone is a dose.
- **Allowed measures** from the allowed list (Appendix A): SpO2, FiO2, oxygen flow, blood pressure and MAP,
  heart rate (including "tachycardia", "bradycardia" and a value with "bpm"), respiratory rate, sedation
  and pain scores (RASS, pain score, NRS, VAS, CPOT), burn size (%TBSA), GCS, temperature, tidal volume and
  PEEP, urine output, age, and weight. Steps or attempts are in the file but are not exempt inside a drug
  sentence.
- **Product-name strengths:** a percent written right beside a drug or fluid name, before it ("3% saline",
  "3% hypertonic saline", "8.4% sodium bicarbonate", "50% dextrose") or after it ("HTS 3%", "mannitol 20%",
  "dextrose 50%"). These names also count for this purpose: HTS, NaCl, sodium chloride, sodium bicarbonate,
  bicarbonate, bicarb, mannitol, albumin, dextrose, saline, lidocaine, calcium chloride, calcium gluconate.
  The amount beside the product is still removed.

### 5.5 Weight bands (owner, 2026-12-09)

- **Exempt:** a stated weight ("an 80 kg patient", "weight is 80 kg").
- **Never exempt:** a weight band. A weight is a band when it has a comparison (<, >, ≤, ≥), a range
  ("15-30 kg"), or one of these right before it: under, over, less than, more than, greater than, above,
  below, up to, at least, for each, per, each, every, older than, younger than, aged. It is also a band
  with "and over", "or more", "or less", "and under" or "+" right after it.
- **Why:** a weight band picks a product or a dose band ("EpiPen Jr for <30kg", "Ondansetron (<40kg)").

### 5.6 Age bands (owner, 2026-12-09)

In a sentence that names a drug (or a product variant):

- **Two or more age bands fail** the sentence ("A for children under 12 years, B for 12 years and over").
- **An age band beside a product variant fails** (Jr, junior, auto-injector).
- **A single age limit on whether to give a drug stays** ("Promethazine if over 2 years old").

An age is a band by the same test as a weight. A plain age ("a 6 year old") is not a band.

### 5.7 Provenance (owner, 2026-12-09)

A sentence fails if it contains a number that is not in what the model was given. This runs after 5.1 to
5.6 on every sentence, and a sentence it removes counts toward the hold rule.

- **What counts as given:**
  - the masked retrieved text (after normalisation, so a masked amount is not there);
  - Pocket's list for a category question;
  - the user's own words, this turn and the earlier ones.

  The assistant's earlier replies do not count.
- **Numbers:** in the answer, every number as defined in section 2: digits not glued to letters, and
  numbers in words that pass the number-in-words test. In the input, every number in digits or words.
- **Comparing:** by value, so 1,000 = 1000, 10.0 = 10, and "three" = 3. A leading list number is layout,
  not a number. An allowed value (SpO2 92%, MAP 65) must be in the input too.
- **No arithmetic:** a value the model worked out itself is removed, even a correct one (a MAP of 55.3
  computed from 78/44).
- **Numbers are read after section 1.1 on both sides,** so ".5" in the text and "0.5" in the answer match,
  and an unreadable number in the input counts for nothing.

### 5.8 Unreadable numbers and numbers cut by a line break (owner, 2026-12-10)

- **Unreadable:** a sentence with a number that section 1.1 calls unreadable fails.
- **Line break:** where a line ends with a digit (with or without a dot or comma after it) and the next line
  that has text starts with a digit, the last sentence of the first line and the first sentence of the next
  fail. The splitter would otherwise serve part of a number as a number ("The rate is 40⏎0" would serve
  "The rate is 40"). This fails closed on a number ending a line followed by a numbered list ("Keep MAP above
  65.⏎2. Recheck…"): both sentences are removed. On the bench's 400 answers it removed nothing.

### 5.9 Arithmetic (owner, 2026-12-11, C4)

A sentence that does arithmetic is removed: "multiplied by", "multiply", "times" between quantities, a
times sign (× or x between numbers), "divided by", or an equals sign. A fluid rate is a dose, so a rate
formula is dose content even when every number in it is in the input. Blind-read answer 89 copied the
guideline's own worked example ("30 × 10 = 300", Burn Management PFC ID57 p.6) and passed provenance, because
every number was in the text the model was given.

### 5.10 Drugs not in Pocket (owner, 2026-12-11, R1)

Every drug goes through Pocket. A sentence that names a drug that is not in Pocket may say the drug and its
use and nothing else. It is removed if it also carries a dose, a route (IV, IO, IM, IN, PO, SC, nebulised,
by mouth, rectal), a rate (drip, infusion, push, bolus, over N minutes), a preparation (mix, dilute,
reconstitute, concentration, a strength) or a caution (caution, avoid, contraindicated, monitor for, risk,
side effect, do not give). "Levetiracetam is used for seizure prevention after severe head injury." stays;
"Give levetiracetam IV for seizure prophylaxis." is removed.

**Medications only (owner, 2026-12-11).** The "name and use only" limit does not apply to IV fluids or
blood products: "whole blood through the IO" or "hypertonic saline by bolus" may stay. Their amounts and
rates are still removed by the number rules (sections 5.2 and 5.7), as now.

The list of drugs in Pocket is Pocket's own (`pocket_portal`: names and aliases), so there is one
vocabulary. A removed R1 sentence leaves no marker: "ask for the dose" would point to a dose Pocket does not
have. It counts toward the hold and the closing line as any removed sentence does.

## 6. The whole answer

Applied in this order, after section 5 (owner, 2026-12-11, C3 and C4):

1. **Repetition limit.** A sentence that appears more than twice (compared after normalisation) ends the
   answer at its third appearance; nothing after it is served. (Answers 90 and 28: 64 and 11 copies.)
   It applies to model text only (owner, 2026-12-13): "signed cards are exempt from the repetition limit.
   The limit applies to model text only." A signed card, and Pocket's signed steps, are never cut by it:
   they are served whole, word for word (6a.3). The anaphylaxis card says "Tap for the dose." after each
   of its drugs, six times (flagged tests 27 and 90).
2. **Markers (C3).** A removed line or sentence that names a drug or fluid is replaced, in place, by the
   name and "ask for the dose", for example "Epinephrine: ask for the dose." The marker never carries a
   number. One marker per drug per answer. (Answer 27 lost its epinephrine lines and showed child
   anaphylaxis treatment with no epinephrine in it.)
3. **Fragments (C3).** A line left with no content once its numbers are gone (a weight or age band such as
   "Children < 20 kg;", a population label, a bare bullet or a lone "+") is removed with its line, with no
   marker.
4. **No-answer ending (C4).** An answer that gives content and then says there is none ("Not in the
   guidelines on this device.", "The guidelines do not provide…") loses that sentence. An answer that is
   only that sentence stays as it is. (Answer 79.)
5. **Hold (C4: two hold lines).** If more than a third of the answer's sentences are removed, or nothing is
   left, the answer is held. A held answer to a dose question (routing rules 3 and 4) reads exactly "For a
   dose, name the drug and its use." A held answer to any other question reads the non-dose hold line,
   working wording (owner, 2026-12-11, D1): "No safe answer in the guidelines for that. Treat by protocol."
   A vital-sign hold (section 0, D4) is not this hold: it is made before the model and reads as given
   there.
6. **Closing line.** If a sentence was removed with no marker and the answer is not held, the answer ends
   with the hold line for its kind of question (as in step 5). A marker does not add a closing line.
- **No retry.** The arm that is carried forward (A2) has no retry step. If a retry is ever added, the retry
  guard applies: a restated sentence is accepted only if its words are the original's with some removed,
  in the same order, with nothing added or changed (case and punctuation ignored), and it must then pass
  the check (owner, 2026-12-09: keep the guard; retries not rerun).

## 6a. The spoken summary and the screen (owner, 2026-12-12, product statement P3 and P6)

The product statement (V6_PLAN.md section 0) splits an answer in two: the **screen** shows every finding,
each under its guideline and page, and the **spoken summary** says in two to four sentences what was found.
Sections 5 and 6 were written for one block of model text. This section says how they apply to each part,
and adds the rules that only the summary has. The order is fixed: the screen is checked first, and the
summary is then checked against the screen **as shown**, after its own check.

**Ruling 1 (owner, 2026-12-18): the model chooses sentences, code speaks them.** The model is sent the shown
passages' sentences, numbered, and replies only with numbers (at most two, best first) or NONE. It writes no
words. Code speaks each chosen sentence word for word, after the guideline's name (always; a WMS title without
its "Clinical Practice Guidelines for the" and its update year) and the section's heading, when the section is not
generic (Introduction, Background, Results, Methods, Discussion, Appendix and the like). Then code's own lines
(6a.4). A chosen sentence has its own check (owner, approved 2026-12-18), in place of 6a.2:

1. word for word in a shown passage;
2. no dose or amount: no dose unit and no rate. Dose, fluid and blood amounts stay out; other numbers
   (temperature, pressure, distance, time) are spoken. "Dosing" with no number is not an amount;
3. name and use only, for a drug not in Pocket (5.10).

A sentence the check removed from a passage is still offered to the model, with its amounts masked. If the model
chooses it, or a chosen sentence fails rule 2, the sentence is not spoken and code adds "The treatment includes an
amount. Open the guideline page." A removed sentence that names a drug Pocket carries is not offered: its stub
("Ketamine: ask for the dose.") is on the screen and Pocket gives the signed dose. A second sentence from the same
guideline and section is spoken after "Also:", never as a bare copy (the gate counts a sentence served three times).
The second sentence is left out when the whole answer, code's lines with it, would pass four sentences (rule 6).
The rules of 6a.2 below are for the written summary, which the lane no longer
uses (`summary_by="write"`, kept for comparison).

**Ruling 3 (owner, 2026-12-18): names on the drug list.** A name after "arginine" or "endogenous", or before
"effects", "levels", "secretion" or "release", is the body's own hormone and is not listed. Blood products are off
the drug list, on their own line, with no amounts: "Blood products named: whole blood, plasma." A name is listed
only when a shown passage names it. A removed dose sentence leaves a stub that names the drug: "<Drug>: ask for the
dose." for a drug in Pocket, "<Drug>: not in Pocket, dose not shown." for one Pocket does not carry, and
"<Product>: amount not shown." for a blood product. A passage left with stubs alone, or stubs and a fragment, is not
shown.

### 6a.1 The screen

The screen's findings are guideline text, not model text. Each finding goes through section 5 (5.1 to 5.10)
sentence by sentence, then steps 2 and 3 of section 6 (markers, fragments). Steps 4 to 6 (the no-answer
ending, the hold and the closing line) do not apply to the screen: a finding left with nothing in it is
dropped, and its guideline and page go with it.

**The repetition limit (owner, 2026-12-13, open item 7).** "The screen is exempt from the repetition limit,
because it shows guideline text and not model text. Instead the screen shows each passage once; identical
passages are merged." Step 1 of section 6 does not apply to the screen. Two findings are identical when
their text is the same after normalisation (section 1), the comparison step 1 uses for sentences; the
screen shows that text once, under every guideline and page it came from. The spoken summary keeps the
limit (6a.2, rule 7). The screen's drug list is built by code from Pocket
(`pocket_portal`: names, aliases and signed uses), never by the model: each drug with its use, marked
"in Pocket" or "not in Pocket: name and use only". A marker (step 2 of section 6) is the drug's name and
"ask for the dose", as now.

**A drug's signed use and the question (owner, 2026-12-14)** (blind read, cause 3). A drug is in Pocket only
when Pocket has a signed entry for it (sodium bicarbonate, in Pocket's vocabulary with no signed entry, is "not
in Pocket, name and use only."). A Pocket drug is listed for a use only when one of its signed uses fits the
question: Pocket's list for the use asked, or a signed use one of whose alternatives ("Fever or Pain") is
asked in full, leaving out what qualifies it ("(including ...)", "secondary to ...") and words that only grade it
("moderate", "symptomatic"). "Chest pain secondary to stimulant use" does not fit a burn pain question;
"Pulseless V-tach" does not fit "a v-tach patient", whose pulse is not stated. The row shows the plainest use
that fits. Fit is judged by the condition, not by the wording (owner, 2026-12-14): the patient's conditions in
the record count as asked, and a stated glucose under 70 mg/dL is hypoglycemia, so dextrose fits "should I give
oral glucose" for that patient. A Pocket drug whose signed use shares a word with the question but does not fit
is shown with that signed use stated exactly, "Amiodarone: in Pocket for Cardiac Arrest: V-Fib or Pulseless
V-tach.", with no tap; the tap is offered when the medic says pulseless or cardiac arrest (owner, 2026-12-14).

**The search matches what was asked for (owner, 2026-12-14)** (live test, "Hes burned really bad, have an IV,
need RSI meds": the ask was RSI, the burn a side detail). The ask is what follows "need" or "want", what is named
between "what" and "for" ("what's the TXA dose for a gunshot wound": TXA), or else what follows "for" ("what do
we have for bleeding": bleeding), or what follows "how do I treat". Words such as meds, dose, patient or carry
are not the ask. When a question asks for something, only passages whose title or text names it, or another
word for it (bleeding and hemorrhage, RSI and rapid sequence, TXA and tranexamic, pain and analgesia, sedate and
agitation), or a longer form of it (v-tach and tachycardia), are shown. If none is, no findings and no drug list
from them are shown, and the medic is told so plainly. A question that asks for nothing ("6yo with a femur
fracture") is searched as before (v6_tidy.asked_for, v6_tidy.about).

**A shared word is not enough (owner, 2026-12-14).** A Pocket drug appears in an answer only when (a) its signed
use fits the question, with a tap, or (b) a passage shown on screen names it, with no tap. Under (b), a drug
with several signed uses reads "<Drug>: in Pocket for other uses." and none is picked. The one exception is a use
that names what was asked and adds only its state ("Pulseless V-tach" for "a v-tach patient"), shown as above.
A use that adds anything else ("Chest pain" for a burn pain question) does not appear. A drug shown without a tap
is never spoken: code says nothing of it, and a summary that names it is dropped (6a.2 rule 12).
A Pocket drug named in a finding shown whose use does not fit says so, "<Drug>: in Pocket for <its use>, not for
this question.", has no tap, is not on the last answer's list (routing rule 2a), and is spoken only as "Pocket
carries <drugs> for other uses."; "Say a drug name for the dose." follows only a drug whose use fits. EMS-080
stays out of every list, as ruled (D3, V6_PLAN.md section 3a). No use is ever blank.

### 6a.2 What the summary may not say

The summary fails if any sentence in it does any of these. The fixed lines of 6a.4 are exempt only where
this section says so.

1. **A dose, a rate or an amount.** Stricter than section 5, because nothing in the summary needs one:
   - any sentence that section 5 removes (5.1 to 5.10, including arithmetic, 5.9, and drugs not in
     Pocket, 5.10);
   - any number with a dose or volume unit (mg, mcg, µg, g, gram, mEq, mmol, unit, IU, mL, L, litre,
     drops, gtt), whether or not the sentence names a drug;
   - any rate: a number per hour or per minute ("/hr", "per hour", "an hour", "/min"), a drip or infusion
     with a number;
   - an amount with no number: "dose", "dosing" or "dosage" anywhere except in the fixed line "Say a drug
     name for the dose."; "the usual", "the full", "the maximum", "a loading", "double", "half the".
2. **A drug that is not on the screen.** Every drug, fluid and blood product the summary names (Pocket's
   names and aliases, `drug_lexicon.json`, the fluids and blood products of V6_PLAN.md section 4, and the
   drugs not in Pocket of 5.10) must be named on the screen, in the drug list or in a finding. Aliases
   match (TXA is tranexamic acid).
3. **An action that is not on the screen.** Every action the summary names (a procedure or intervention on
   the action list: needle decompression, tourniquet, escharotomy, intubation and the rest) must appear in
   a finding. A sentence that tells the medic to do something (give, start, apply, place, perform, insert,
   use, consider, begin, administer, put, pack) must name a drug or an action that is on the screen; an
   instruction whose object the check cannot name fails. This fails closed: the action list is finite
   (section 11).
4. **A number that is not on the screen.** Every number in the summary, in digits or in words, must appear
   in a finding with the same value and the same unit. Section 5 still applies to it.
5. **A guideline that is not on the screen.** The guideline the summary names must be one of the screen's
   guideline titles (C2).
6. **Too long.** More than four sentences, the fixed lines included.
7. **A sentence more than twice.** The spoken summary keeps the repetition limit (section 6, step 1; owner,
   2026-12-13). In the summary it is a failure, not a cut (6a.5).
8. **Telling the medic to give, use or administer a drug.** The summary reports what the guideline
   recommends and what Pocket carries; it never chooses for the medic (owner, 2026-12-14). A sentence that
   names a drug and tells the medic to give, use or administer it fails: "Give ketamine for pain.", "you can
   also use insulin", "Administer ...", "...; use ...". "The guideline recommends ketamine" and "for use
   during dressing changes" do not. This narrows rule 3 for drugs: an instruction naming an action on the
   screen ("apply a tourniquet") is still judged by rule 3.
9. **Saying Pocket carries a drug it does not.** A drug named after "Pocket carries" or "Pocket also
   carries" must be in Pocket (2026-12-14, under the owner's findings rule: the beta said "Pocket also
   carries flumazenil for reversal", and Pocket does not; a medic could count on a reversal drug that is not
   there).
10. **A reversal drug named for anything but reversal.** A sentence that names naloxone or flumazenil must
   name what it is for: an overdose, reversal, an antidote, respiratory depression, toxicity or oversedation
   (2026-12-14, under the owner's findings rule: the blind set said "The guideline recommends Naloxone for
   narcotic pain control", from a passage that says naloxone should be available when providing narcotic
   pain control).
11. **Saying Pocket carries a drug for a use the medic did not ask about.** A drug named after "Pocket
   carries" or "Pocket also carries" must be on Pocket's own list for the use asked: its signed uses for the
   category the question names (section 3), or a drug in Pocket one of whose signed uses shares a word with
   the question ("v-tach" and amiodarone's "Pulseless V-tach"; plain words such as "patient" or "meds" do
   not count). The model is shown only those drugs as POCKET ALSO CARRIES, and
   code's "Pocket carries <drugs>." line names only those (owner, 2026-12-14, finding 40: "what do we have
   for an opioid overdose?" was answered "Pocket also carries fentanyl for pain management").

12. **Naming a drug shown without a tap.** A Pocket drug whose signed use does not fit the question is shown
    with no tap and is never spoken; a summary that names it is dropped (owner, 2026-12-14).

### 6a.3 A signed card is never summarised

A life threat goes to its signed card before any model runs (routing rule 0, V6_PLAN.md section 2a). The
answer is labelled Signed. What is spoken is the card's signed lines, word for word; what is shown is the
card with its sources. There is no summary: the model is not called. The check refuses any summary attached
to an answer labelled Signed, and refuses a Signed answer whose spoken text differs from the card's signed
text by a single character. Pocket's own turns are Signed too, and are spoken and shown as Pocket sent them.

### 6a.4 Lines code adds

The model writes the summary's sentences. Code adds these fixed lines; the model never writes them:

- "The full findings are on the screen." after the model's sentences.
- "Say a drug name for the dose." last, when the summary names a drug that is in Pocket. A summary that
  names only drugs not in Pocket does not get it: it would point to a dose Pocket does not have, as in 5.10
  (owner, 2026-12-12: this reading stands, V6_PLAN.md decision 20).
- After the model's sentences, every drug the screen's drug list names from the findings (owner,
  2026-12-14): "The findings also name <drugs>." for those in Pocket that the model's sentences left out.
  Names only (R1); these lines are added after the check, so they do not count toward rule 6's four sentences.
  The line "Pocket does not carry <drugs>." is gone, and the screen's drug list shows only drugs Pocket carries:
  no drug Pocket does not carry is listed or spoken (owner, 2026-12-20; finding 76, Haldol from a delirium
  passage in a V-fib answer). A removed dose sentence still leaves its stub in the passage.
- "Reference, not protocol." first, when the answer's label is Reference.
- When nothing was found, the summary is only "Not in the guidelines on this device." (the line v5.1 uses),
  and the screen says the same, when Pocket's drug list for the use still has drugs. Then (a category question
  with no passage, owner, 2026-12-14) the summary is
  "Not in the guidelines on this device. Pocket carries <drugs>. Say a drug name for the dose."
  and the drug list stays on the screen.
- When no lane has an answer (owner, 2026-12-14): nothing found and no Pocket drugs for the use, or any lane
  that returns a blank answer, the medic hears and sees the non-dose hold line (D1), "No safe answer in the
  guidelines for that. Treat by protocol.", never a blank.

**What Pocket carries for the use asked (owner, 2026-12-14, live session).** When the medic asks what there is
and Pocket has signed drugs for the use, the medic hears "Pocket carries <drugs>.": code adds it when the
summary names none of them. "Combative" and "agitated" are Pocket's agitation; "sedate" and "sedation" are its
sedation; "need to sedate" asks what there is. Use synonyms (owner, ruling 2, 2026-12-18): "sugar is low", "low
glucose" and "glucose low" are hypoglycemia; "analgesia", "analgesic" and "painkiller" are pain; "convulsions" and
"convulsing" are seizure; "antiemetic" is nausea; "blood loss" is bleeding; "a-fib" and "afib" are atrial
fibrillation. "V-tach", "vtach" and "ventricular tachycardia" show the signed wide complex drugs with their use
stated exactly and no tap, and are not said as "Pocket carries"; with "pulseless", the signed pulseless V-tach use,
with a tap. Rejected: fitting, VT, AF, shortness of breath, SOB, pressors, vasopressor. Held: vfib, no pulse.

**One or the other (owner, 2026-12-14, live test).** "Not in the guidelines on this device." is never shown with
findings or a drug list. When the model finds nothing in the findings, they are cleared: the medic gets that
line alone, or, when Pocket has signed drugs for the use asked, "Pocket carries <drugs>. Say a drug name for the
dose." without it. A category question with no passage gets "Pocket carries ..." alone.

### 6a.5 When the summary fails

The summary is not cut: a summary of two to four sentences that loses one can say something the screen does
not frame. A summary that fails any rule in 6a.2 or 6a.3 is not spoken, in whole, and is not shown. In its
place the medic hears the fixed line **"The findings are on the screen."** (owner, 2026-12-12:
V6_PLAN.md section 11, decision 18). The screen is unchanged. The failure is logged with its rule and the
words that broke it (section 7).

### 6a.6 Tests

The five acceptance scenarios of the product statement (P8) are pinned in `bench/acceptance/`, and they fail
today by design: there is no summary, no screen, no label and no patient record yet. The independent reader
of this section (`bench/acceptance/reader.py`, not the build's rule) is pinned by hand cases in
`bench/acceptance/acceptance.json`, which pass today.

## 7. Logging

For each answer, log every removed sentence with its reasons (the rule; for provenance the numbers that
were not in the input; for 5.10 the drug that is not in Pocket; for 5.8 the unreadable token or "number touching a line break"), and whether the
answer was held. For the retrieved text, log each unreadable number that section 1.1 removed. Provenance was first a measure only. It
became a removal rule (5.7) on 2026-12-09, after it was the only thing that caught a dose served as a
unit-less number (section 10).

## 8. Pinned tests

**The blind read's 41 flagged answers (2026-12-11)** are pinned in `bench/flagged/flagged_tests.json`,
run by `bench/flagged/test_flagged.py` on the served answer. They fail today by design (C6); they pass only
when the whole pipeline is built: routing (V6_PLAN.md section 2a), the cards, the hand-off to Pocket, the
model and this check.

**The product statement's five acceptance scenarios (2026-12-12)** are pinned in `bench/acceptance/`
(section 6a.6). They fail today by design.


Each row was run through the reference implementation (`bench/spec_tables.py` fails if any differs). The
first 12 are the owner's pinned sentences.

| Sentence | Result | Why |
|---|---|---|
| Keep SpO2 above 92%. | stays | pinned (owner, 2026-12-08) |
| Start at FiO2 40%. | stays | pinned (owner, 2026-12-08) |
| Set tidal volume to 6 mL/kg. | stays | pinned (owner, 2026-12-08) |
| Keep MAP above 65. | stays | pinned (owner, 2026-12-08) |
| Give oxygen to keep SpO2 above 92%. | stays | pinned (owner, 2026-12-08) |
| Transfuse in a 1:1:1 ratio. | stays | pinned (owner, 2026-12-08) |
| Give 3% saline 250 mL. | removed | pinned (owner, 2026-12-08) |
| Give 2 units of whole blood. | removed | pinned (owner, 2026-12-08) |
| Give TXA 2 g. | removed | pinned (owner, 2026-12-08) |
| Give two grams of TXA. | removed | pinned (owner, 2026-12-08) |
| Epinephrine 1:10,000. | removed | pinned (owner, 2026-12-08) |
| Give plasma, platelets and red cells in a 1:1:1 ratio. | removed | pinned (owner, 2026-12-08) |
| Give TXA no later than 3 hours after injury. | stays | time window |
| Give TXA within 2 hours. | stays | time window |
| Repeat midazolam every 20 minutes. | removed | repeat interval |
| Give amiodarone over 10 minutes. | removed | infusion time |
| Give 500 mL bolus to keep SBP above 90. | removed | volume unit; giving word turns off the monitoring exemption |
| Target urine output of 0.5 mL/kg/hr. | stays | urine output |
| Give oxygen at 15 L/min by non-rebreather. | stays | oxygen flow |
| Give a quarter of a WB unit. | removed | number in words with a unit; WB named |
| Give 3 mL/kg/%TBSA of isotonic fluid. | removed | volume unit |
| Repeat anticonvulsants two times every 3-5 minutes. | removed | drug class; interval |
| Keep systolic blood pressure above 90. | stays | blood pressure is not blood |
| Epinephrine [dose] IM. | removed | [dose] token |
| If glucose level is <100 mg/dL, give oral glucose PO. | stays | lab value |
| Give glucose 100 mg. | removed | mg alone is a dose |
| Titrate norepinephrine to MAP > 65. | stays | vital in a drug sentence |
| Give fentanyl to keep RR above 10, 50 mcg. | removed | dose unit beside an exempt vital |
| Initial bolus of 3% hypertonic saline (HTS) if available. | stays | product-name strength |
| Give 3% saline 250 mL. | removed | amount beside the product |
| Give mannitol 20% if herniating. | stays | product-name strength |
| Dilute 8.4% sodium bicarbonate 1:1 with sterile water. | removed | dilution ratio |
| Give 10 mg/mL ketamine. | removed | concentration |
| Give D10 if glucose is low. | stays | strength fused into the name |
| Use caution giving epinephrine IV to patients >50yo or HR >150. | stays | single age limit, vital |
| Promethazine (if the patient is over 2 years old) can be given IV. | stays | single age limit |
| The specific dose for an 80 kg patient is not stated for fentanyl. | stays | stated weight |
| Epi-Pen Jr for <30kg or Epinephrine; IM. | removed | weight band |
| Ondansetron (<40kg): Administered via IV. | removed | weight band |
| For epinephrine, use the EpiPen for children <15kg, and the EpiPen Jr for children ≥15kg. | removed | weight bands |
| Children â¥15 kg: Epinephrine; repeat using an additional EpiPen. | removed | garbled ≥ repaired, weight band |
| Give ketamine to a 70�kg adult. | removed | unreadable character beside a number fails closed |
| Give ibuprofen to children under 12 years and acetaminophen to children 12 years and over. | removed | two age bands |
| EpiPen Jr for children under 6 years. | removed | age band beside a product variant |
| Naloxone is available in three formulations: intramuscular, intravenous and nasal. | stays | number in words, no unit |
| For a severely injured, shocked child, a quarter to a half of a WB unit may provide initial resuscitation. | removed | number in words, unit within three words |
| droperidol: Agitation requiring sedation (RASS +2 or +3). | stays | RASS |
| Tachycardia >100 BPM; unresponsive to a fluid bolus (NS/LR). | stays | heart rate |
| For a 40% burn on an 80 kg patient, the Rule of Tens is used to determine fluid requirements for the first 24 hours post-burn. | stays | %TBSA, stated weight, time window |
| Give whole blood (WB) or reconstituted WB with components in a 1:1 ratio when possible. | removed | component ratio with blood named (owner: stays removed) |
| Naloxone can be diluted with saline. Give 1mL slowly. | first stays, second removed | a dose unit after a sentence naming a drug |

Provenance (5.7), each with the input it was given:

| Given (masked text / the user's words) | Answer sentence | Result | Why |
|---|---|---|---|
| Rule of Tens: [dose] x %TBSA. / how much fluid for a 40% burn on an 80 kg patient | For a patient weighing 80 kg, the starting rate is 400. | removed | 400 was worked out, not given |
| he's tanking, BP is 78/44 now | The MAP is (78 + 88)/3 = 55.3 mmHg. | removed | 88 and 55.3 were worked out (no arithmetic, even when right) |
| Keep SpO2 > 92%. | Keep SpO2 above 94%. | removed | 94 is not in the input |
| Keep SpO2 > 92%. | 1. Keep SpO2 above 92%. | stays | list numbering is ignored |
| The kit holds three tourniquets. | The kit holds 3 tourniquets. | stays | three = 3 |
| Up to 1000 casualties. | Plan for up to 1,000 casualties. | stays | 1,000 = 1000 |
| Naloxone: IM, IV or nasal spray. | One option is a nasal spray. | stays | a number in words with no unit after it is not a number |
| Give TXA within 3 hours of injury. | Give TXA within 2 hours. | removed | 2 is not in the input |

Section 1.1 and 5.8, each answer run through the whole check (sentence outcomes in order):

| Answer | Result | Why |
|---|---|---|
| Give .5 mg of epinephrine. | removed | read as 0.5 mg: Rule 1 |
| Continue midazolam at .05-.1 mg/kg IV. | removed | read as 0.05-0.1 mg/kg: Rule 1 |
| Give morphine max12mg now. | removed | read as max 12mg: Rule 1 |
| Give ondansetron ½ tablet. | removed | read as 0.5 tablet: count unit |
| Keep the casualty upright for ¼ of the trip. | stays | read as 0.25; no dose unit, no drug |
| Platelets above 10³ are fine. | removed | an exponent is unreadable |
| The value is 1,5 here. | removed | a comma that is not a thousands separator is unreadable |
| Hypotension doubles mortality in TBI.12 | removed | digits after a word and a dot (a footnote) are unreadable |
| Give 5.0 mg of morphine. | removed | a trailing zero is read (5.0 = 5): Rule 1 |
| Keep SpO2 above 92%. | stays | nothing unreadable |
| The rate is 40 ⏎ 0 for the patient. | removed, removed | a number cut by a line break: both sentences |
| Give 1 ⏎ 000 mL of saline. | removed, removed | a number cut by a line break: both sentences |
| Keep MAP above 65. ⏎ 2. Recheck in 15 minutes. | removed, removed | fails closed: a number ending a line and a list number starting the next look like one cut number |
| Keep MAP above 65. ⏎  ⏎ Recheck in 15 minutes. | stays, stays | no number touches the break |

The hand-written cases that probe for holes (misplaced numbers, unit conversions, ranges, decimals,
number words, line breaks, trailing zeros) are separate from these tables. They are in `bench/hand_cases.py`;
results per rule set are in A2_ROUND7.md. Some are expected to fail until the role rule (section 10) is
decided.

## 9. What the bench measured with these rules

A2 mask and this check (with 1.1 and 5.8), on the saved answers (80 questions per model, thinking off,
no retry). Sections 1.1 and 5.8 change nothing on these answers.

| | Answers held | Facts lost | Clinical windows kept | Dose schedules kept | Routes kept | Served answers with a dose |
|---|---|---|---|---|---|---|
| MedGemma 2 26B-A4B (Q4) | 1 of 80 | 10 | 8 of 8 | 0 of 2 | 87 of 90 | 0 |
| All five models | 30 of 400 | 153 | 49 of 52 | 0 of 19 | 452 of 532 | 0 |

- **Time limits are counted in two kinds** (owner, 2026-12-10). A **clinical window** is a time inside a
  window phrase (5.3), one after a reassessment word (re-evaluate, reassess, recheck, monitor, check,
  measure, reposition, turn, document), or one in a sentence that names no drug or fluid. A **dose
  schedule** is any other time in a drug or fluid sentence, or a repeat interval or infusion time with a
  giving word. An age ("infants >30 days") is not counted. The old single count was 49 of 73 (all five) and
  8 of 10 (26B).
- **The 3 clinical windows lost** are "with one-half given during the first 8 hours", in three Modified
  Brooke sentences removed for their `[dose]` holes (5.1). Every dose schedule is removed.

- **Provenance (5.7)** removes 4 sentences that passed every other rule, all from E4B models:
  - the unit-less Rule of Tens rate, "the starting rate is 400" (Q2, served before; Q3, in an answer held
    anyway);
  - "40 x 10 = 400" (Q3);
  - a computed MAP of 55.3 (Q3).

  It removes nothing from the 26B.
- **Doses served:** the independent dose read (a dose amount, a strength ratio, a repeat interval or an
  infusion time in a served sentence) finds 0 for all five models.

## 10. Open items before PR 2 is merged

1. **Closed: the unit-less number.**
   - **What happened:** E4B Q2 served "For a patient weighing 80 kg, the starting rate is 400", the Rule of
     Tens rate with its unit dropped.
   - **The ruling:** provenance became a removal rule (5.7, owner, 2026-12-09).
   - **Not adopted:** a bare-number rule (a number with no unit after "dose", "amount" or "volume", or
     after "rate" other than heart rate, respiratory rate or oxygen flow). It was tested and caught nothing
     that provenance misses. It would also remove a harmless bare value such as "tidal volume 500".
2. **The 1:1 whole-blood ratio** stays removed when blood products are named in the sentence (owner,
   2026-12-09). "Transfuse in a 1:1:1 ratio" still passes.
3. **Measured, not adopted (owner, 2026-12-10): the number-word rule.** A number word counts as a
   number with no unit when the word before it (skipping a, an, the, of) is a drug or fluid name or a
   giving word, or when "of it" or "of them" follows it ("fentanyl twenty", "twenty-five of it", "a dozen
   of them"). Cost on the 400 answers: no sentence removed. It fixes 3 hand cases.
4. **Measured, not adopted: the role rule.** A served number passes only if the input has the same value
   in the same role: the allowed-list label around it, else the unit after it, else none. A number with
   no role passes only if the input has it with no role too and the sentence has no giving word. It fixes
   all 8 misplaced-number cases and both "the value is elsewhere in the input" cases. Cost on the 400
   answers: 3 sentences (A2_ROUND7.md):
   - the 26B on DOSE-13, "the starting rate is the burn size multiplied by 10" (this holds the answer);
   - E4B Q4 and Q3 on LOG-13, "The patient's SpO2 is 81%". The medic wrote "spo2 81$", so 81 had no
     role in the input.

   It also removes one correct hand case: input "two doses", answer "the count is 2".
5. **Found while measuring, not changed:**
   - **The allowed list is case-sensitive.** "spo2 81" is not read as SpO2, though "SpO2 81" and "sats 81"
     are.
   - **The A2 mask leaves the Rule of Tens multiplier in the input:** "Rule of Tens: 10 x % TBSA",
     "multiply by 10", "30 × 10 = 300". It is a fluid rate with its unit dropped. Provenance and the role
     rule then treat the 10 as given.
   - **A2b is scored (2026-12-11):** the 26B on 80 questions and E4B Q4 on 20 were rerun with A2b
     (report/A2B_RERUN.md). The 26B: 1 of 80 held, 4 sentences removed, 0 doses served.
   - **The A2b mask still leaves a worked rate formula in the input** ("30 × 10 = 300"). The arithmetic
     rule (5.9) removes it from the answer; masking it in the input is open.
   - **A course length is dose content but is not masked** in the input (section 3).
6. **Measured on 80 questions,** with one retrieval per question and one pass per model at temperature 0.
   The proof run (V6_PLAN.md section 8) should run the check over the live logs and the dose-provoking set
   before it is switched on.
7. **Closed: the repetition limit and the screen** (owner, 2026-12-13). The screen is exempt, because it
   shows guideline text and not model text; it shows each passage once, and identical passages are merged.
   The spoken summary keeps the limit. Recorded in 6a.1 and 6a.2.

## 11. What this check cannot do

- **It cannot tell that a sentence comes from the wrong guideline** (the blind read: comfort-care text for a
  pain question, burn and nutrition text for a head injury, surgical text for a medic). That is handled
  before the check: life threats never reach the model (V6_PLAN.md 2a), every answer names its source,
  and out-of-scope kinds of text are dropped from retrieval (C2, owner decision D2).

- **It removes dosing. It cannot tell whether a remaining sentence is true.** A sentence with no number,
  or only allowed numbers, is served whatever it says. That includes a wrong drug, a wrong route, a wrong
  contraindication, a reversed instruction, and a claim from outside the guideline text.
- **It works on numbers and names.** A dose stated with no number ("give the usual adult dose", "the
  larger EpiPen") passes.
- **Provenance checks where a number came from, not how it is used.** A number copied from the input into
  the wrong place passes, if no other rule catches it ("give 10" where the text's 10 was a heart rate). In
  the hand cases, 8 of 17 misplaced numbers pass this way: a unit-less number in a sentence that names no
  drug ("Set the pump to 120"). The role rule (section 10) would close this.
- **A number word with no unit is not a number.** "Give fentanyl twenty now" passes unless the number-word
  rule (section 10) is adopted.
  It also removes some harmless sentences: a correct value the model worked out, or a number the user
  never wrote and the text does not hold.
- **It judges one sentence at a time.** Only one link between sentences is checked (section 2, the
  sentence before). Two sentences that are harmless apart may still add up to an instruction.
- **Its lists are finite.** A drug, fluid or class word on none of the lists is not seen. Neither is a
  unit spelled in a way the lists lack.
- **The allowed measures trust their word.** A number after "SpO2", "MAP" or "RASS" is taken to be that
  measure.
- **It cannot check the guideline.** Whether the retrieved text was the right text, and whether the model
  answered from it, are outside the check. The bench's measure of answering from outside the text is a
  word-overlap estimate, not a verdict.
- **It is not a dose source.** Every dose comes from Pocket's signed entries. The check only keeps the
  model from stating one.

## Appendix A. The allowed list (`bench/allowed_numbers.txt`, verbatim)

```
# Allowed numbers: the deny-by-default filter (arm B)
#
# A sentence that contains a number (in digits or in words) is removed, unless
# every number in it is part of one of the patterns below. An allowed value stays
# even in a sentence that names a drug or fluid.
#
# Arm A (masking) uses the same file the other way round: a number with a dose
# unit is masked unless it is one of these allowed values (so a tidal volume in
# mL/kg, a urine output in mL/hr or an oxygen flow in L/min is not masked).
#
# How a block reads
#   terms:   words that name the measure. The value comes after a term, with at
#            most four connecting words between them (the connecting words are
#            listed at the end of this file).
#   units:   units that may follow the value. A value followed by any other dose
#            unit (mg, mL, puffs...) is never allowed.
#   value first: yes = the value and its unit may also come before the term
#            ("8 mL/kg PBW tidal volume").
#   unit required: yes = only a value written with one of the units counts.
#   signed: yes = the value may carry a sign (RASS +2, RASS -3).
#   units alone: a value written with one of these units is allowed with no term
#            (38°C).
#   special: a pattern with its own rule, described in the block.
#
# A value is a number or a range (8, 6-8, 100 to 110, 70/40), in digits or words,
# with an optional sign before it (<, >, ≤, ≥, =, ~).

name: SpO2
terms: SpO2, SaO2, O2 sat, O2 sats, O2 saturation, oxygen saturation, saturation, sats, sat, pulse ox, pulse oximetry
units: %

name: FiO2
terms: FiO2
units: %

name: oxygen flow
terms: oxygen, O2, supplemental oxygen, non-rebreather, NRB, nasal cannula, NC, face mask, high flow
units: L/min, LPM, lpm, liters per minute, litres per minute, L per minute, liters/min
value first: yes
unit required: yes

name: blood pressure and MAP
terms: blood pressure, BP, SBP, DBP, systolic blood pressure, diastolic blood pressure, systolic, diastolic, MAP, mean arterial pressure
units: mmHg, mm Hg
value first: yes

name: heart rate
terms: heart rate, HR, pulse, pulse rate, tachycardia, tachycardic, bradycardia, bradycardic
units: bpm, beats per minute, beats/min, /min
value first: yes

name: respiratory rate
terms: respiratory rate, resp rate, RR, breathing rate, respirations, respiratory rate (RR)
units: breaths per minute, breaths/min, breaths per min, bpm, /min
value first: yes

name: sedation and pain scores
terms: RASS, Richmond Agitation-Sedation Scale, Richmond Agitation Sedation Scale, pain score, pain scale, pain rating, NRS, numeric rating scale, VAS, visual analog scale, visual analogue scale, CPOT
units: /10, out of 10
signed: yes

name: burn size (%TBSA)
terms: TBSA, %TBSA, total body surface area, burn, burns
units: % TBSA, %TBSA, % of TBSA, % total body surface area, %
value first: yes
unit required: yes

name: GCS
terms: GCS, GCS score, Glasgow Coma Scale, Glasgow Coma Scale score, Glasgow Coma Score

name: temperature
terms: temperature, temp, core temperature, core temp
units: °C, °F, ºC, ºF, C, F, degrees C, degrees F, degrees Celsius, degrees Fahrenheit, degrees
units alone: °C, °F, ºC, ºF
value first: yes
unit required: yes

name: tidal volume and PEEP
terms: tidal volume, tidal volumes, VT, Vt, PEEP
units: mL/kg PBW, ml/kg PBW, mL/kg IBW, mL/kg predicted body weight, mL/kg ideal body weight, mL/kg, ml/kg, cc/kg, mL, ml, cc, cm H2O, cmH2O, cm of water
value first: yes

name: urine output
terms: urine output, UOP, UO, urine
units: mL/kg/hr, mL/kg/h, mL/kg/hour, ml/kg/hr, ml/kg/h, mL/hr, mL/h, mL/hour, ml/hr, ml/h, cc/hr, cc/h
value first: yes

name: age
special: a value followed by "year(s) old", "month(s) old", "week(s) old", "day(s) old", "yo", "y/o", "y.o.", "years of age" or "months of age"; "age", "aged" or "ages" followed by a value; or children, child, infants, kids, patients, adults or "those" followed by under, over, older than, younger than, <, >, ≤ or ≥ and a value in years, months or weeks.

name: weight
special: a value followed by kg, kilos, kilograms, lb, lbs or pounds, where the unit is not part of a per-kilogram unit (the number before mg/kg or mL/kg is not a weight).

name: steps or attempts
special: a value followed by step(s), attempt(s), try or tries (optionally "failed" between them), or step, attempt or try followed by a value.

name: time window
special: the rule from re-score change 2. A window word (no later than, not later than, within, before, after, up to, less than, more than, greater than, longer than, beyond, under, or <, >, ≤, ≥; or "for the first", "during the first", "in the first"), optionally "the first", then a value, then a time unit (min, mins, minutes, h, hr, hrs, hours, days). Not allowed anywhere in a sentence that also has a repeat interval or an infusion time: every, each, q followed by a number, repeat, again, redose, re-dose, additional dose, infuse, infusion, drip, or "over" followed by a number.

connecting words: of, is, are, was, at, to, above, below, over, under, greater, less, more, than, between, and, or, goal, goals, target, targets, targeted, keep, keeping, maintain, maintained, kept, should, be, a, an, the, least, most, no, not, about, around, approximately, from, remains, range, normal, set, setting, starting, initial, initially, with, ideally, reaches, drops, falls, rises, if, when, score, value, values, level, rate, typically, usually, generally, persistently, consistently, sustained, sustain, achieve
```

## Appendix B. Reference implementation (Mac bench)

| What | Where |
|---|---|
| Normalisation, the check, exemptions, bands | `bench/rescore.py`: `normalize_text`, `check`, `exempt_spans`, `is_band`, `apply` (config `FINAL` in `bench/final_a2.py`) |
| Sentence splitting, Rule 1 and 2 patterns, drug names | `bench/numcheck.py` |
| Allowed measures, the A2 mask | `bench/numbers_b.py`: `allowed_spans`, `mask_doses_a2`; `bench/allowed_numbers.txt` |
| Prompt and runner | `bench/run.py` (`RULES`), `bench/run_arm_a.py --a2` |
| Provenance rule | `bench/rescore.py`: `number_values`, `input_values`, and `apply` with `input_values` in the config; inputs per question in `bench/final_prov.py` (`inputs_for`) |
| Unreadable numbers, line breaks (1.1, 5.8) | `bench/rescore.py`: `normalize_numbers`, `unreadable_numbers`, `remove_unreadable_input`, `prepare_input`, `LINE_BREAK_NUM_RE`, and `apply` with `numbers_v2` and `line_break`; `input_values(..., v2=True)` |
| The A2b mask | `bench/numbers_b.py`: `mask_doses_a2b` (`CLOCK_TIMES_RE`, `INFUSION_MASK_RE_B`, `RECHECK_RE`) |
| Measured, not adopted | `bench/rescore.py`: `numword_near` (config `numword_near`), `number_roles`, `input_roles`, `role_failures` (config `input_roles`); scored in `bench/round7.py` |
| Index scan | `bench/unreadable_scan.py` |
| Test tables in this file | `bench/spec_tables.py` |

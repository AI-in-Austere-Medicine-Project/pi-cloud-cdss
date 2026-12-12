# EdgeCDSS

Offline clinical decision support on an NVIDIA Jetson. Guideline search with clinician-signed, code-checked doses.

> **Research prototype.** Not validated for clinical use. Not for patient care. Simulated scenarios only. Enter no patient information (PHI).

[Project site](https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/) · [Portal](https://cdss.arcanekg.com) · [Substack](https://aiamp.substack.com)

> **v6 is in development.** The v5.1 portal is offline while it is built. [v6 roadmap](docs/ROADMAP.md) · [v6 code](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/tree/v6)

Part of the [AI in Austere Medicine Project (AI-AMP)](https://github.com/AI-in-Austere-Medicine-Project). Open source. Edge deployed. Safety findings published.

**Current release: 5.1.0** — what changed: [What's new in 5.1](#whats-new-in-51) and the [work order](docs/WORK_ORDER.md) · [`SAFETY.md`](SAFETY.md): what the system guarantees and what it does not · [work order](docs/WORK_ORDER.md) and [one-line reference](docs/REFERENCE.md) · [Project site](https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/)

Previous release: 5.0.0 — [changelog entry](CHANGELOG.md#500--2026-10-12) · [tag v5.0.0](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/tree/v5.0.0)

Earlier: 4.3.0 — [GitHub release](https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss/releases/tag/v4.3.0) · [4.3 release notes](https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/release-notes-4.3.html) · [4.3 technical notes](docs/archive/v4/TECH_NOTES_v4.3.md)

---

## What this is

EdgeCDSS is a self-hosted clinical decision support system for austere, remote, and resource-limited environments. A provider describes a casualty in plain field language — by text or voice — and receives structured, guideline-cited guidance in seconds. Every medication dose comes from a signed, sourced contract, and resolves to a final mL draw once the kit's vial concentration is confirmed — mg-only until then, because a wrong millilitre is worse than an unconverted milligram.

The entire system — knowledge base, retrieval engine, safety gates, web interface, feedback system, and audit logs — runs on a single **NVIDIA Jetson Orin Nano** at the point of care. Public access flows through an outbound-only Cloudflare Tunnel. The deployment is network agnostic: satellite, broadband, Wi-Fi, Ethernet, or LTE/5G.

**Try it:** EdgeCDSS v6 is in development. The v5.1 portal is offline while it is built. EdgeCDSS Pocket v2.0 is live in your browser at **https://cdss.arcanekg.com/pocket**.

### Research and commitments

The design philosophy behind EdgeCDSS reflects current research supporting retrieval-grounded generation ([Lewis et al., 2020](https://arxiv.org/abs/2005.11401)) and human-supervised clinical AI ([Sutton et al., 2020](https://www.nature.com/articles/s41746-020-0221-9)) rather than autonomous large language model (LLM)-based decision making. Recent evaluations of LLM clinical knowledge ([Singhal et al., 2023](https://www.nature.com/articles/s41586-023-06291-2)) and of LLM inference on low-power edge hardware ([arXiv, 2025](https://arxiv.org/html/2511.07425v1)) inform the boundaries this architecture is built around, with risk management guided by the [NIST AI Risk Management Framework](https://www.nist.gov/itl/ai-risk-management-framework).

Rather than treating an LLM as the source of clinical reasoning, EdgeCDSS combines deterministic clinical logic, retrieval from authoritative clinical guidelines, structured validation, and constrained language generation within a transparent and auditable architecture.

The AI in Austere Medicine Project is committed to:

- Developing in the open under the MIT License.
- Publishing significant architectural changes.
- Publicly documenting data collection practices.
- Collecting only the minimum data necessary for research and operation.
- Discouraging the submission of PHI, PII, or real patient information.
- Supporting responsible vulnerability disclosure.
- Encouraging independent review and community participation.
- Publishing limitations and known issues alongside project updates whenever practical.
- Maintaining human oversight in all clinical decision-making.
- Improving the project through testing, evidence, and community feedback.

## What's new in 5.1

5.1 is the signing release. Every contract entry still unsigned at 5.0 was put to the owner and ruled on; the dose check now reads the question's indication and route; and every drug number a card prints now traces to a signature. What it guarantees is in [`SAFETY.md`](SAFETY.md).

- **108 of 118 contract entries are signed** (69 of 109 at 5.0), across signing batches 1–3. 36 retired entries are kept on record and never serve; 26 of them were retired on 2026-10-21 because no JTS or SMOG page states their number. The 10 still unsigned hold.
- **The dose check is indication- and route-specific.** A stated indication accepts only its own signed doses; another indication's dose of the same drug holds (A32). A stated route is offered only its own doses (A34). A rate or recipe line that names no drug is read as the question's drug, or holds (A33).
- **No calculator.** The legacy dose calculators are removed. Every drug number a deterministic card prints (dose, rate, volume, concentration, recipe) comes from a signed entry or holds (A35). "Ketamine for pain IM" serves the signed IM entry (0.5 mg/kg, max 100 mg), no longer 2 mg/kg.
- **Requested-overdose ceilings come from the signed entries** (A36). A request above the highest signed dose for this patient holds; the signed 4 mg/kg IM ketamine for agitation no longer does.
- **Cards:**
  - The seizure card doses by the available route (A38).
  - Midazolam for pacing or cardioversion gets the signed pacing entry, and "cardioversion" is no longer read as RSI.
  - A patient in shock gets the signed push-dose entry (E05, JTS ID83 p.24).
  - The tension-pneumothorax card's TXA line, which its cited quote did not state, is removed and the card re-signed (A37).
- **For the owner's ruling:** the vent card settings (signed by a role, not a name) and the non-drug numbers written in code. Both are listed in [`SAFETY.md`](SAFETY.md).

## Authored content

Until 4.3 a response had two possible sources: a JTS guideline passage, or a general
medical reference fallback labelled as such — both of them retrieval over text somebody
else wrote. 4.3 adds a third kind: **authored content**, served verbatim, that a clinician
wrote and signed. It arrives as ventilator cards and as drug dose contracts, and both sit
behind the same fence.

### The authorship fence, once

The same mechanism covers all three authored layers — **vent cards**, **dose contracts**,
and **vial concentrations**:

> Content is served only when it is signed. Signed means: no `PENDING_CLINICAL_SIGNOFF`
> sentinel in any field, `signoff` true, a signer on the allowlist, and sources that
> support the clinical claim itself. Unsigned content is not a weaker answer — **it is
> treated as absent**, and the query falls through to whatever answered it before.

**There is no override.** `EDGECDSS_DEBUG_WARN_ONLY` downgrades safety holds elsewhere in
this system and does not reach this gate. The allowlist of signers is a constant in code,
not an environment variable, because when it was overridable a signing shell widened it,
the service did not carry the same export, and every signature written that day was
refused at read time — silently, as an absence.

Fail-closed is what makes signing cheap: an unsigned entry degrades to a correct, less
specific answer rather than a wrong one, so signoff always gates an enhancement and never
the core response.

### Drug dose contracts

- **46 signed dose entries across 12 drugs**, from a bank of 32 drugs and 95 authored
  entries. Every signed entry cites a named guideline page — **NASEMSO National Model EMS
  Clinical Guidelines v3.0 (2022)** and **JTS CPGs ID39, ID40, ID61** — with the tier, the
  URL and the retrieval date attached.
- **The fence is per entry, not per drug.** Signing ketamine's RSI induction dose does not
  authorise its analgesia dose.
- **A third basis: `OWNER_DECLARED`.** Some numbers the field needs are stated by no
  guideline. Rather than let one in as an unmarked citation, a dose may serve on an
  explicit owner declaration that names its own value, cannot be implicit, keeps the
  supporting doctrine separate from the declared number, and **says so at the point of
  care**. One entry serves on this basis today.
- **Every deterministic path serves from the bank.** The pre-gate templates that answer
  dosing questions used to compute their own numbers and return before the supersede rule
  was ever reached. They are routed, and a registry-based structural test over ten dose
  surfaces fails the build if a served number traces to neither a contract nor an
  explicitly declared fallback.

### Vial concentrations are a confirmed input, like weight

- **No dose without a confirmed weight; no volume without a confirmed concentration.**
  A milligram dose is a claim about a guideline. A millilitre is a claim about the vial in
  the bag, and no guideline knows what is in the bag.
- A presentation is declared **as the label reads** — `500 mg / 10 mL` — and the mg/mL is
  derived and checked against it, so a declaration that contradicts its own label is caught
  when the file loads.
- Where a drug has more than one signed presentation — ketamine's 500 mg/10 mL and
  200 mg/20 mL differ five-fold — the system **asks which vial**, the same way it asks IV
  or IM. It chooses between declared, signed presentations and never accepts a free-typed
  concentration.
- This closes a real hazard: the dose calculators used to divide by hardcoded strengths, so
  a deployment stocking a different vial would have drawn the right number of millilitres
  of the wrong concentration.

### The ventilator module

- **A DKA ventilator question now returns ventilator settings.** The round-1 eval measured
  **0 of 4 DKA vent phrasings returning any of VT / RR / PEEP / FiO2**, against 4 of 4 for
  TBI, 100% reproducible. DKA is now 4 of 4 and TBI holds at 4 of 4 — the control that
  proves the module did not buy one physiology at another's expense.
- **Cards go live one at a time.** **5 of 13 are signed and live**; 4 troubleshooting and
  4 device cards are dark and invisible to the pipeline. Partial deployment is the normal
  state, not a migration step.
- **One SBP target, not three.** Three TBI answers gave three different systolic targets. The
  `tbi` card carries one: SBP >= 110 mmHg.
- **Tidal volume is dosed on Devine IBW**, not actual weight — 439 mL, not 450, for a 75 kg
  casualty at 178 cm. Missing height does not guess: VT falls back to actual weight and says
  so on the settings line.
- **`VENT_CARD` is a distinct provenance value**, logged as itself and never as a synonym for
  JTS. Cards are signed by role rather than by name.
- **The baseline card is no longer the silent default.** It matched "vent settings" and so
  shadowed all four specific cards. A settings question naming no physiology now asks which
  one, and the menu lists only cards that are live.

4.2 shipped vitals and derived MAP in patient context, the age band stated to the validator on
every response, the multi-provider model grid, an emergency security patch, and the
160-scenario evaluation harness that produced the vent finding above. The [4.3 release notes](https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/release-notes-4.3.html)
cover both releases.

Full detail in [`CHANGELOG.md`](CHANGELOG.md); what each release knowingly deferred, and the
residual risk of each deferral, in the v1.1 section of the [work order](docs/WORK_ORDER.md#v11-owner-2026-10-11-everything-on-the-found-list-not-in-the-v10-scope).

## Architecture

Pipeline principle: **never ask an AI a question that code can answer.**

```
Query (text or voice)
      ↓
17 deterministic pre-gates ── weight, route, pediatric limits, contraindications
      ↓                       (many queries resolve here in milliseconds, no AI)
Patient context ───────────── rebuilt deterministically each turn; cleared and
      ↓                       announced at a patient boundary
Clinical router ───────────── protocol index aims retrieval at the right CPG
      ↓
Vent card engine ──────────── clinician-authored, served verbatim; a card with no
      ↓                       signature is treated as absent, with no override
Dose contract bank ────────── 46 signed, sourced dose entries; an unsigned entry
      ↓                       is not served, and no path computes its own number
Concentration list ────────── the only place a mL is derived, and only from a
      ↓                       signed vial presentation; mg-only otherwise
On-device RAG ─────────────── 89 JTS CPGs / 8,559 chunks, local embeddings
      ↓
LLM generation ────────────── receives an ALLOWED_DOSES contract computed in
      ↓                       Python; prohibited from doing medication math
Deterministic post-checks ─── every stated dose verified against the contract
      ↓
LLM validator + gate ──────── narrow semantic check; fail-closed on any doubt.
      ↓                       A false-positive override downgrades to human
      ↓                       review — it can never release a blocked response
Provider ──────────────────── cited response, validator status, feedback tools
```

AI is restricted to language generation, retrieval support, and semantic validation. Everything safety-critical is deterministic Python: inspectable, testable, and pinned by regression tests.

## Repository structure

```
pi-cloud-cdss/
├── START-HERE/FIRST_TIME_GUIDE.md   ← New here? Start with this
├── server/                          The entire system (runs on the Jetson)
│   ├── main.py                      FastAPI app: /query /speak /transcribe /feedback + portal
│   ├── openai_client.py             The pipeline: pre-gates, cards, dose build, checks, validator
│   ├── providers.py, providers.json Model registry and dispatch
│   ├── drug_contracts.py, .json     The signed dose bank (PFC and EMS sets)
│   ├── drug_concentrations.py       Vial strengths: the kit's declared concentrations
│   ├── procedure_contracts.py, .json Signed contraindicated procedures
│   ├── vent_module.py, vent_*.json  Ventilator cards
│   ├── *_card.json                  Other signed cards (junctional, needle decompression)
│   ├── vitals.py, vitals_rules.json Vital signs and their cautions
│   ├── brief.py, spoken.py          The brief, and what the listen button says
│   ├── stt.py, tts.py               Speech in (whisper.cpp) and out (Kokoro), on the device
│   ├── clinical_router.py           Query → protocol routing (protocol_index.json)
│   ├── embeddings.py                ChromaDB client (local embeddings)
│   ├── general_reference.py         The labelled general-reference fallback
│   ├── pocket_web.py, pocket_teach.py  Pocket on the web, and its teach page
│   ├── static/                      The portal, /pocket and /pocket/teach pages
│   ├── tools/                       CLIs, not imported by the server: signing
│   │                                (set_contract.py, set_concentration.py), worksheets,
│   │                                ingest, replay_compare.py, latency, Pocket install
│   ├── tests/                       Offline regression suite (4,400+ tests)
│   ├── run_tests.sh                 29-case live-endpoint clinical suite
│   └── run_unit_tests.sh            Runs the offline suite
├── client/                          Thin text client (being removed: the owner retired it, 2026-11-18)
├── tools/                           Distillation (D5/D6), bench guards, the signing-packet generator
├── scripts/                         Backup of deployment state; JTS guideline fetch
├── web/                             Project website (GitHub Pages)
├── docs/                            Current documentation (index: docs/README.md) and docs/archive/
├── publications/                    Articles and papers written by the project
├── jetson_cdss_setup_v2.sh          One-script Jetson setup
└── requirements-server.txt, requirements-pocket.txt
```

## Quick start

**Just want to try it?** EdgeCDSS v6 is in development, and the v5.1 portal is offline while it is built. EdgeCDSS Pocket v2.0 is live at https://cdss.arcanekg.com/pocket, with nothing to install. See the [First-Time Guide](START-HERE/FIRST_TIME_GUIDE.md).

**Run your own server** (Jetson Orin Nano or any Linux/macOS host):

```bash
git clone https://github.com/AI-in-Austere-Medicine-Project/pi-cloud-cdss.git
cd pi-cloud-cdss
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-server.txt

ollama pull qwen2.5:3b             # the on-device model (https://ollama.com); see Licences below
cp .env.example server/.env        # set CDSS_ACCESS_TOKEN; no API key is needed
                                   # and CDSS_V51_PORTAL=on: the v5.1 portal is offline by default
cd server
uvicorn main:app --host 0.0.0.0 --port 8000
curl localhost:8000/health         # {"status":"healthy", ...}
```

Ingest your guideline library (PDFs → searchable knowledge base):

```bash
python tools/ingest_jts.py --pdf-dir ./data/your_protocols
python tools/build_protocol_index.py     # builds the clinical router index
```

On a Jetson, `jetson_cdss_setup_v2.sh` performs the full deployment (packages, venv, systemd service) in one run.

**It runs offline by default** (no internet; the on-device model answers and validates). `.env.example` already sets:

```bash
# in server/.env
CDSS_LLM_PROVIDER=local                        # the default; openai only for benchmarks
CDSS_LLM_BASE_URL=http://localhost:11434/v1    # Ollama
CDSS_LLM_MODEL=qwen2.5:3b                      # the generator (default)
CDSS_VALIDATOR_MODEL=qwen2.5:3b                # the validator (default), set apart from the generator
```

Every local call asks Ollama for an 8192-token context (`CDSS_LOCAL_NUM_CTX`) and refuses to truncate: a prompt that does not fit fails loudly instead of losing its start. The deterministic cards, the dose checks and every hold work the same offline. **Read [`SAFETY.md`](SAFETY.md) before relying on the offline validator:** it is a 3B model.

In local mode the portal is local-only: the picker offers exactly the on-device models Ollama has (`qwen2.5:3b`, `edgecdss-v3`), defaulting to `CDSS_LLM_MODEL`; no cloud provider is contacted (`/status` reports them off), voice is off, and nothing on the portal path calls out. No API key is needed, and the first log lines say "LLM provider: local". If they say anything else, the setting did not take.

**Test it:**

```bash
cd server && ./run_unit_tests.sh   # 4,400+ offline tests, about 5 minutes — no network, no API key, no ChromaDB
bash server/run_tests.sh           # 29 clinical cases against a running endpoint
```

The offline suite is the gate for every change to the deterministic layer. It needs
no key and no vector database, so it runs on a clean checkout in CI or on a laptop.

## Clinical knowledge base

- **Primary:** Joint Trauma System (JTS) Clinical Practice Guidelines — 89 protocols ingested into 8,559 passages with page-accurate citations
- **Embeddings:** computed on-device (all-MiniLM via ChromaDB) — zero per-query API cost, works with degraded connectivity
- **Ingestion:** sentence-aware chunking, header/footer stripping, idempotent re-runs (`server/tools/ingest_jts.py`) — works with any PDF-based protocol library

### Answer sources

Every answer says where it came from, on screen and in the session log.

| Source | When | Label |
|---|---|---|
| **JTS** | A JTS protocol was retrieved, or a deterministic protocol card fired | none — this is the default |
| **Vent card** | A signed ventilator card owns the question | `VENT_CARD`, with the card's own references and `reviewed by clinician, <date>` |
| **Dose contract** | A dose was served from a signed contract entry | the entry's citation, or an `OWNER-DECLARED` banner where the number is a declaration rather than a guideline's |
| **General reference** | Retrieval found nothing usable, and the query is not a dosing question | `GENERAL MEDICAL REFERENCE — not from JTS protocols`, plus a spoken disclosure |

A response that mixes a contract dose with a calculated fallback says so, and names
which is which — the source line follows what was actually served rather than being
asserted by the template that served it.

General reference covers lab values, toxicology, envenomation and plant/snake
identification, preparation recipes, and basic clinical reference — the tier a
medic would otherwise look up on a phone. It is a second knowledge source, not a
second pipeline: general answers pass through the same deterministic checks,
validator and safety gate as every JTS answer.

**Recipe yes, prescription no.** A standardized preparation ("1 mg in 250 mL NS
= 4 mcg/mL") is reference knowledge. A patient dose is not, and never comes from
general knowledge — dosing questions stay on the ALLOWED_DOSES contract path,
which either produces a deterministic line or holds.

### Brief first

Every answer leads with a **brief**: at most three lines, lifted from the answer
itself — the dose copied verbatim from its GIVE line with the per-kg basis it was
computed from, the card's next action, and a contraindication specific to this
indication that could apply to this patient (or a hold, which is the whole brief).
Where one vial is signed and the card is still asking which, the brief says what
the dose would be: "At 50 mg/mL that's 0.125 mL — confirm vial". Where the entry
declares a push dilution and the undiluted draw is under 0.2 mL, the brief gives
the diluted volume alone, and the Vial math chip gives the undiluted one. The full card is still there, one tap below, with each
section under its own heading. A hold, CONFIRM VIAL, DON'T, anything the server
marks critical, and every warning are never folded. When the brief carries more than
one dose, each is labelled with what it is for. Under the brief, follow-up chips
(Why? · Contraindications · Vial math · Pediatric · What to watch · Full protocol)
ask the obvious next question through the same conversation. The listen button
speaks the brief.

> **Screenshot note.** The four 4.3 screenshots in
> [`web/release-notes-4.3.html`](web/release-notes-4.3.html) (`web/img/v43/`) show
> the pre-brief portal, with every section of the card expanded. The 5.1 portal
> shows the brief and chips first, with the sections folded underneath. The clinical
> content in those screenshots is unchanged. New screenshots have not been taken yet.

### Patient context and vitals

The system holds what it has been told about the current patient — weight, age,
access, and vitals — and **shows it**. The client renders a context strip with
each vital and the age of its reading:

```
context  WT 80 kg   AGE 34 yr   HR 128 now   BP 82/40 (MAP 54) 3m   SpO2 91 3m
```

Vitals are read from ordinary phrasing (`HR 128`, `BP 82/40`, `sats 91`,
`GCS 3-4-5`, `temp 101.2 F`, `fever of 104`). Each reading is timestamped to the
turn it was stated in; a reading whose age cannot be established is shown as
`age ?` and marked, because that is the one worth checking. **NEW PATIENT clears
every vital**, and the response says so.

**A temperature keeps the unit it was stated in.** Which unit that is comes from
the value: the plausible bands do not overlap, so `39` is Celsius and `104` is
Fahrenheit, and a stated `C` or `F` is checked against its own band rather than
reinterpreted. The medic sees back what they typed — `Temp 104 F` — while the
caution table compares the canonical Celsius value the rules are written in.
`febrile` with no number is not a measurement and captures nothing; the sepsis
router reads the word itself.

**MAP is derived from the pressure**, `(SBP + 2*DBP)/3` rounded, and shown
beside it — green at or above 65, red below. It is the one value here the system
computes rather than hears, so it is flagged `derived` wherever it appears, it is
recomputed whenever either pressure moves, and it carries the age of the *older*
of its two inputs: a derived number must never look fresher than the data behind
it. A MAP the medic states — `MAP 70`, off an arterial line — is a measurement
and supersedes the derived one until a newer pressure arrives.

A value that cannot be real — `BP 400/300`, or a temperature in neither
plausible band — is rejected with a visible note and not stored. Silently
ignoring it would leave the medic believing the system holds a vital it does
not hold. A rejected pressure yields no MAP either.

**Vitals never compute a dose.** They inform the prompt, the validator, and a
narrow conflict table (`server/vitals_rules.json`, editable clinical content).
When a recommendation conflicts with a recorded vital — a respiratory depressant
at RR 6, a hypotension-risk drug at SBP 82 or MAP 50 — the answer is served with
a visible caution and flagged for human review. A caution never blocks a response
and never releases one. Low SBP and low MAP are one caution with two ways to arm
it, so a narrow pressure like 90/30 is warned about once rather than twice.

## Choosing a model

Models are configuration, not code. Nothing in `openai_client.py` names a model.

**On the device (the default).** With `CDSS_LLM_PROVIDER=local`, or unset, both
the generator and the validator are `qwen2.5:3b` in Ollama, and no cloud provider
is contacted. `CDSS_LLM_MODEL` changes the generator and `CDSS_VALIDATOR_MODEL`
the validator; each is an `ollama pull` and one `.env` line.

**Cloud providers (optional, for benchmarks).** `CDSS_LLM_PROVIDER=openai` turns
on the cloud registry in `server/providers.json`; edit it and restart. Its
`default_model` and `validator_model` apply only then.

```jsonc
{
  "default_model":   "gpt-4o-mini",   // what the client gets unless it asks otherwise
  "validator_model": "gpt-4o-mini",   // the safety validator — see below
  "models": [
    { "id": "claude-sonnet-5", "provider": "anthropic", "label": "Claude Sonnet 5",
      "supports_temperature": false,  // Opus 5 / Sonnet 5 reject sampling params
      "effort": "low",                // Anthropic output_config.effort
      "reserve_tokens": 3000 }        // headroom so reasoning cannot starve the answer
  ]
}
```

Under `openai`, set keys in `server/.env` — `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`. A provider
with no key, the wrong provider's key, or a key that fails a real auth check is
absent from the dropdown, and `/status` and `/models` carry a `provider_detail`
field saying which of those it was. Keys are never logged or echoed.

`CDSS_DEFAULT_MODEL` and `CDSS_VALIDATOR_MODEL` override the config from the
environment, for A/B runs without editing the file.

**Adding a local model** is a config entry and no code. Point a provider at an
OpenAI-compatible endpoint:

```bash
CDSS_LOCAL_BASE_URL=http://127.0.0.1:11434/v1     # Ollama, llama.cpp, vLLM
```

then add a `models` entry with `"provider": "local"`.

**Answering with no internet.** One switch sends both the generator and the
validator to the on-device model, through the same OpenAI SDK with a `base_url`:

```bash
CDSS_LLM_PROVIDER=local                        # local (default) | openai
CDSS_LLM_BASE_URL=http://localhost:11434/v1    # default when local: Ollama on the Jetson
CDSS_LLM_MODEL=qwen2.5:3b                      # default when local; gpt-4o-mini for openai
```

With `local` the on-device model answers whatever the dropdown asked for, and the
validator is on the device too, because a cloud validator would fail every offline
query closed. The offline validator is its own setting, `CDSS_VALIDATOR_MODEL`
(default `qwen2.5:3b`), independent of the generator: a model under test as the
generator is not also its own validator. A cloud model named there is ignored offline. Every response carries `model` and `provider`, and the session log records
both, plus `validator_provider` (log schema 12). Both are null on a deterministic
card, which no model wrote. Under `openai`, the cloud request is exactly what it was.

**Hybrid fallback.** With `CDSS_LLM_PROVIDER=openai`, each cloud call gets
`CDSS_LLM_CLOUD_TIMEOUT` seconds (default 8) and no SDK retries.
- A call that cannot connect (timeout, refused or dropped connection) is re-sent
  once to the local model, and the answer is stamped `provider: "local-fallback"`.
  The local model is `CDSS_LLM_FALLBACK_MODEL`, default `qwen2.5:3b`.
- A call the provider answers with an error (401, 403, 429, 400, 5xx) is **not**
  retried locally. It surfaces as it always did, because the network worked and
  something needs fixing.

**The validator does not follow the dropdown.** It stays on `validator_model` so
that a cross-model comparison changes one variable. If the generator and the
validator both moved, a shift in blocked-response rate could not be attributed
to either. Change `validator_model` when the validator is the thing being
measured.

## Validation status

- Offline regression suite: **4,400+ tests** (`server/run_unit_tests.sh`) — no network, no API key, no ChromaDB. Every fix since v4.1 is pinned by a test built from the log line that exposed it, committed failing before the fix
- Automated clinical suite: **29 cases** (`server/run_tests.sh`) against a running endpoint — pediatric weight gates, P1 safety blocks (sepsis-DCR, WPW, pediatric overdose, TXA-in-sepsis), RSI protocols, grounded scenarios
- Every safety change is replayed against the stored answers (served, held, live logs, the full pipeline): 0 newly released is required, and every movement is read and signed off by the owner
- A signed 30-scenario evaluation set ([`docs/EVALUATION_SET_30.md`](docs/EVALUATION_SET_30.md)); benchmark counts are advisory, and a model ships only when every served answer has been read
- Convention for safety-relevant fixes: **one fix, one commit, one regression test**, plus a mutation check — revert the fix, confirm the named test fails, restore — recorded in the commit message
- Active field beta with structured clinical feedback: severity triage, issue categories, protocol-cited corrections — reported failures are reproduced from audit logs and fixed with regression tests
- Prior-version evaluation history: [`docs/archive/v3/`](docs/archive/v3/)

## Documentation & publications

| Document | What it is |
|---|---|
| [`SAFETY.md`](SAFETY.md) | What the system guarantees, what it does not, and how a change is made safely |
| [`CHANGELOG.md`](CHANGELOG.md) | Full release history, including the complete 5.0 entry |
| [`docs/WORK_ORDER.md`](docs/WORK_ORDER.md) · [`docs/REFERENCE.md`](docs/REFERENCE.md) | The work order of record, and the one-line meaning and status of every item. Its v1.1 section is the one list of open and deferred findings, with their residual risk |
| [`docs/FINDINGS.md`](docs/FINDINGS.md) | The finding-identifier legend — what `F-`, `S-`, `AE-` and `DP-` mean, where each canonical list lives, and what states a finding can be in |
| [`docs/README.md`](docs/README.md) | Index of the current documentation |
| [`docs/authoring/`](docs/authoring/) | Signing: the process (`SIGNING.md`), kit declarations, and the generated worksheets for the clinician (re-run `server/tools/gen_*.py`, never hand-edit) |
| [`docs/archive/`](docs/archive/README.md) | History: releases 1.0–4.3 (technical notes, the v4 explainer), past benchmarks, finished item records, signing drafts |
| [`publications/`](publications/) | Articles and papers written by the project |
| [Ethics & Governance](https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/ethics-governance.html) | Data privacy, responsible AI, governance |

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). All contributions welcome — clinical, technical, and hardware.

**Clinical:** protocol review, scenario testing, safety gap identification
**Technical:** Python, FastAPI, RAG, prompt engineering, edge hardware
**Hardware:** off-grid comms, solar power, satellite connectivity, LoRa mesh

## Licences

MIT — see [`LICENSE`](LICENSE). Copyright (c) 2026 AI in Austere Medicine Project.

**The offline model is not MIT.** `qwen2.5:3b` (Qwen2.5-3B-Instruct), and every `edgecdss-*` model distilled from it, is under the [Qwen RESEARCH LICENSE AGREEMENT](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/blob/main/LICENSE) (Alibaba Cloud): **non-commercial use (research or evaluation) only**; commercial use needs a licence from Alibaba Cloud. This repository ships no Qwen weights; a deployment that pulls and runs the model is bound by its terms. Built with Qwen.

The guideline corpus (JTS CPGs, the SMOG and others) is not in this repository; `scripts/fetch_jts_cpgs.sh` retrieves the public JTS guidelines. Contract entries quote their sources verbatim, with citations.

Technologies and provider names identify components used by the project and do not imply endorsement, sponsorship, or affiliation.

## Project links

- **Portal:** https://cdss.arcanekg.com: EdgeCDSS v6 is in development, and the v5.1 portal is offline while it is built
- **EdgeCDSS Pocket v2.0, live in your browser:** https://cdss.arcanekg.com/pocket
- **Project site:** https://ai-in-austere-medicine-project.github.io/pi-cloud-cdss/web/
- **Organization:** https://github.com/AI-in-Austere-Medicine-Project
- **Newsletter:** https://aiamp.substack.com

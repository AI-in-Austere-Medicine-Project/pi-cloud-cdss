"""
EdgeCDSS — AUSTERE-CDS Pipeline
Version: see version.py. The v4.0 and v3.4 notes below are the pipeline's
baseline, kept as history.

v4.0 — Deterministic-First Architecture
Major version: consolidates the v3.4.x rebuild into a stable architectural baseline.

Core principle: Python owns everything that can be computed deterministically;
the LLM only handles what genuinely requires language understanding.

Pipeline: 27 deterministic pre-gates -> RAG (router-enhanced) -> ALLOWED_DOSES
contract generator -> deterministic post-checks -> narrow LLM validator ->
fail-closed safety gate with structured false-positive overrides.

v4.0 defining features:
  - Structured PatientContext: history for facts, current query for intent
  - confirmed_weight_kg is the ONLY weight used for dosing (estimated walled off)
  - Negation-aware semantic helpers (has_fever numeric parsing, has_positive_term)
  - Clinical router: protocol_index.json-backed RAG query enhancement (89 JTS CPGs)
  - Session audit logger: JSONL per-query log, debug-tagged, no PHI
  - DEBUG_WARN_ONLY env flag: fail-closed logic is never hand-edited to debug
  - normalize_validator_result: UNSAFE without issues -> NEEDS_HUMAN_REVIEW

Architecture per code review recommendations (2026-07; the review is not in this repository):
  1. Structured session state (PatientContext with confirmed vs estimated weight, access_state, route_preference)
  2. Deterministic pre-gates BEFORE any LLM call — missing weight/route returns immediately, skips validator
  3. RAG retrieval + source classification
  4. Route-specific deterministic dose candidates (DoseCandidate) built in Python
  5. Generator receives ALLOWED_DOSES only — no medication math
  6. Deterministic post-checks validate against allowed_doses contract
  7. LLM validator receives full conversation transcript — narrow semantic checks only
  8. Safety gate with explicit safe-gate response allowlist

Key design principle: prompts handle formatting and clinical language.
Python handles gates, weight rules, route selection, calculators, and safety checks.

v3.4 additions (from the second review):
  - detect_requested_medication_overdose() — pre-generator overdose block
  - Deterministic sepsis-DCR pre-gate
  - FIXED_PREPS system with build_fixed_prep_response()
  - ALLOWED_ACTIONS for weight-free protocol guidance
  - normalize_validator_result() — UNSAFE with empty issues → NEEDS_HUMAN_REVIEW
"""

import copy
import os
import re
import json
import time
import uuid
from dataclasses import dataclass, field, asdict, replace as dc_replace
from functools import lru_cache
from typing import Literal, Optional, List, Tuple
import brief as brief_mod
import spoken as spoken_mod
import general_reference
import latency
import providers
import vent_module

# Same degradation rule the rest of the config layer follows: if the contract
# engine cannot be imported, the dose contracts are ABSENT — every drug falls
# through to the empty-contract path — never a server that will not boot.
try:
    import drug_contracts
except Exception as _e:                                   # pragma: no cover
    print(f"⚠️  drug_contracts unavailable ({_e}) — no drug dose contracts.")
    drug_contracts = None

# A6: the signed table of contraindicated procedures. Same rule: if it cannot
# be imported, it holds nothing.
try:
    import procedure_contracts
except Exception as _e:                                   # pragma: no cover
    print(f"⚠️  procedure_contracts unavailable ({_e}) — no procedure contraindications.")
    procedure_contracts = None

# The concentration master list. Same degradation rule: if it cannot be
# imported, NO volume is served anywhere — mg doses are unaffected.
try:
    import drug_concentrations
except Exception as _e:                                   # pragma: no cover
    print(f"⚠️  drug_concentrations unavailable ({_e}) — no volumes will be "
          f"served; milligram doses are unaffected.")
    drug_concentrations = None
import vitals as vitals_mod

# The OpenAI SDK is no longer imported here. Both LLM calls go through
# providers.chat(), which imports each provider's SDK lazily inside its own
# adapter — so this module keeps its P-0 property (importable with no SDK, no
# key and no network) without needing a guarded import of its own.

try:
    from dotenv import load_dotenv
except ImportError:  # offline test environment
    def load_dotenv(*_args, **_kwargs):
        return False

load_dotenv()

def model_label(model_id: str) -> str:
    """'openai/gpt-4o-mini' — what the log and the client footer record.

    Provider-qualified because a bare model string stops being unique the moment
    a local endpoint serves an OpenAI-named model, and the audit question is
    always "which service answered this", not "which weights".
    """
    spec = providers.MODELS.get(model_id)
    return f"{spec.provider}/{spec.id}" if spec else model_id

def served_label(served) -> str:
    """providers.last_chat_served() as model_label writes it: 'local/qwen2.5:3b'.

    A fallback answer is labelled with the service whose weights wrote it —
    local — and `provider` says it was a fallback.
    """
    provider = "local" if served[0] == providers.FALLBACK_PROVIDER else served[0]
    return f"{provider}/{served[1]}"


def served_provider(served) -> Optional[str]:
    """The provider that served a call: 'openai', 'local', …, or None."""
    return served[0] if served else None


# Debug flag per deep review §4: never edit fail-closed logic to debug.
# Set EDGECDSS_DEBUG_WARN_ONLY=1 in the environment to observe generator
# output with issues appended as text instead of blocking. Defaults to OFF.
DEBUG_WARN_ONLY = os.getenv("EDGECDSS_DEBUG_WARN_ONLY", "0") == "1"
if DEBUG_WARN_ONLY:
    print("⚠️  EDGECDSS_DEBUG_WARN_ONLY is ON — safety holds will warn, not block. NOT FOR PRODUCTION.")


def _env_number(name: str, default, cast=float):
    """
    Read a numeric tuning knob from the environment, falling back on garbage.

    These knobs exist to be tuned, which means they will be typo'd — "30m",
    "thirty", a trailing space. A bare int()/float() on the result raises, and
    PATIENT_BOUNDARY_TIMEOUT_MIN is read at MODULE SCOPE: an unparseable value
    there means openai_client fails to import, uvicorn never starts, /health
    never answers, and the deploy watchdog reboots the box in a loop. A tuning
    typo must degrade to the default, loudly, not take the device down.
    """
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return cast(str(raw).strip())
    except (TypeError, ValueError):
        print(f"⚠️  {name}={raw!r} is not a number — using default {default}.")
        return default


# ─────────────────────────────────────────────────────────────────────────────
# SESSION AUDIT LOGGER
# ─────────────────────────────────────────────────────────────────────────────

import datetime
import pathlib
import shutil

_LOG_DIR = pathlib.Path(os.getenv("CDSS_LOG_DIR", "/home/akaclinicalco/cdss-cloud/logs/sessions"))

# D5a: the full answer is logged, so the log can grow. It still rotates by day
# (one file per UTC date) and nothing is ever deleted: retention is unchanged.
# What keeps it from filling the Jetson: over LOG_DIR_MAX_BYTES of session
# logs, or under LOG_MIN_FREE_BYTES of free disk, the full-answer fields are
# written as null with the reason, and the rest of the entry still is.
# Measured 2026-09-28: about 1 KB per entry before D5a, about 1.9 KB after;
# 36 entries a day on average (252 at peak), so about 25 MB a year (175 MB if
# every day were the peak) against 1.7 TB free.
LOG_DIR_MAX_BYTES = _env_number("CDSS_LOG_DIR_MAX_BYTES", 2 * 1024 ** 3, int)
LOG_MIN_FREE_BYTES = _env_number("CDSS_LOG_MIN_FREE_BYTES", 2 * 1024 ** 3, int)


def _full_answer_dropped(extra: int = 0) -> Optional[str]:
    """Why the full answer can't be logged right now, or None. `extra` is the
    size of the answer about to be written: the cap is never crossed."""
    try:
        used = sum(p.stat().st_size for p in _LOG_DIR.glob("cdss_session_*"))
        if used + extra > LOG_DIR_MAX_BYTES:
            return (f"session log directory is over its cap ({used} of "
                    f"{LOG_DIR_MAX_BYTES} bytes)")
        free = shutil.disk_usage(_LOG_DIR).free
        if free < LOG_MIN_FREE_BYTES:
            return f"free disk is under its floor ({free} of {LOG_MIN_FREE_BYTES} bytes)"
    except OSError as e:
        return f"could not check the log directory ({e})"
    return None

def _get_log_file() -> pathlib.Path:
    _LOG_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    return _LOG_DIR / f"cdss_session_{date_str}.jsonl"

# Bumped when the entry shape changes. v4.1 (schema 2) adds pipeline_ms,
# synthetic and override_fired. Schema 3 adds `source` and `model`. Entries
# written before v4.1 carry no log_schema key at all; analysis tooling must read
# a missing key as UNKNOWN, never as a default. Defaulting a missing `synthetic`
# to false would re-classify the 48 known test-suite entries as real user
# traffic; defaulting a missing `source` to "jts" would claim JTS provenance for
# every entry written before general reference existed.
# Schema 4 adds the vitals fields. `vitals` is the state the answer was produced
# against — the question "what did the system believe the blood pressure was
# when it said that" has to be answerable from the log alone, which is the S-1
# lesson applied to the audit surface rather than the UI.
# Schema 5 reshapes one of them: the vital named `temp_c` is now `temp`, its
# `value` is in whichever unit the medic stated (`unit` says which), and a
# temperature carries `value_c` and `value_f` alongside. Reading a schema 4
# `temp_c` as Celsius is correct; reading a schema 5 `temp` that way is not,
# which is why this is a version and not a silent change of contents.
# Schema 6 adds `map` — the first vital in this block the SYSTEM produced rather
# than heard — and, because of it, a `derived` flag on EVERY reading. Every
# schema 5 reading was stated; reading a schema 6 one that way is a coin flip on
# `map`. The flag is written even where it is false because "the medic said this"
# is a fact worth recording, and a flag that only appeared when true would leave
# a stated MAP looking exactly like a log written before the field existed.
# Schema 7 adds two things a reader must not guess about. `vitals` may now
# carry `glucose`, whose two plausible unit bands OVERLAP — unlike temperature's
# — so an unlabelled value was read by a documented convention rather than
# inferred from the number. Since 2026-12-12 (owner) it is stored with the unit
# "unit not stated" and never assumed. The `unit` on the reading says which unit was used and is the only
# safe way to read the value: 32 mg/dL and 32 mmol/L are opposite emergencies.
# `patient_ctx` also now carries `ams_stated` — a boolean patient fact, not a
# measurement, which is why it is not in `vitals`.
# Schema 8 adds `review_suppressed`: the name of the deterministic
# precondition that stopped a validator NEEDS_HUMAN_REVIEW from becoming a
# banner, or null. Same reason override_fired exists — a suppression with no
# trace makes "why did this answer carry no banner" unanswerable from the log.
# Schema 9 adds the card tier. `source` gains a third value, "card", and a
# card answer records `card_id` and `card_version` so a served answer can be
# traced to the exact authored revision that produced it — the same question
# override_fired answers for the gate. Both are null on every non-card answer,
# present-and-null rather than absent, because absent is indistinguishable
# from a log written before cards existed.
# Schema 11 adds `generation_truncated`: true when the generator stopped at its
# token limit, false when it finished, null when no model wrote the text or the
# provider did not say. A truncated answer loses the END of its format first,
# which is where DON'T, EVAC, TLDR and SOURCE sit.
# Schema 10 adds `input_mode`: how the query was entered — "typed", "voice", or
# "chip" for a brief-first follow-up chip. Log hygiene like `synthetic`: it is
# client-declared, and nothing in the pipeline may branch on it.
# Schema 12 adds `provider` and `validator_provider`: the service that served
# the generator and the validator — "openai", "local" (the on-device model,
# CDSS_LLM_PROVIDER=local), "local-fallback" (the cloud call failed to connect
# and the local model answered), or null when no model was called.
# Schema 13 adds `fallbacks`: one entry per call that fell back to the local
# model, with the model that was requested and the timeout it was given.
# Schema 14 (D5a) adds the full answer: `response` (what the medic saw, the
# hold text when held), `held_response` (the model's own text that the gate
# held; null when served or when no model wrote it) and `full_answer_dropped`
# (null, or why the two were left out: the directory cap or the disk floor).
# `response_preview` stays, for tooling that reads it. It also adds
# `model_returned`: the model the provider's reply named for the generator call,
# beside `model`, the one that was asked for.
# Schema 15 (C1) adds `query_id`, minted here once per query and returned to the
# client, and `session_id`, the client's per-tab session (sessionStorage): a
# /feedback report names both, so it can be joined to this line.
# Schema 16 (E1) adds `validator_model_returned`: the model the provider's reply
# named for the validator call, beside the generator's `model_returned`.
# Schema 17 (V1) adds `timings`: ms from request received to each stage
# (latency.STAGES: pre-gate, retrieval, doses, LLM first and last token,
# validator, response sent), null for a stage the turn never reached, with
# `llm_first_token_source` and `origin` ("http": main.py timed the request and
# response_sent; "direct": a caller with no HTTP request, response_sent null).
# A line migrated from an earlier schema (tools/migrate_session_log.py) carries
# `timings: null` and `migrated_from_schema`: not measured is not zero.
LOG_SCHEMA_VERSION = 17

# The input modes /query accepts. Closed, so a typo in a client is a 422 rather
# than a new category silently appearing in the audit log.
INPUT_MODES = ("typed", "voice", "chip")

# source_modes whose answer did NOT come from retrieved JTS protocol text.
# FIXED_PREP is here deliberately: a standardized preparation recipe is
# reference knowledge, not a JTS protocol, and saying so is the point of the
# field. `source` answers one binary question — did general medical knowledge
# produce this? — which is why errors and refusals sit on the "jts" side: they
# are not general-knowledge answers either.
GENERAL_SOURCE_MODES = frozenset({
    "FIXED_PREP", "GENERAL_MEDICAL", "GENERAL_REFERENCE",
})

# The third provenance label. A card answer is neither retrieved from the JTS
# corpus nor produced from general model knowledge: a named clinician wrote it,
# dated it and signed it off, and the medic should be able to see whose
# judgement they are acting on. Folding it into "jts" would claim a provenance
# it does not have.
CARD_SOURCE_MODES = frozenset({"VENT_CARD"})


def knowledge_source(source_mode: str) -> str:
    """"jts" | "general" | "card" — which knowledge source produced the answer."""
    if source_mode in CARD_SOURCE_MODES:
        return "card"
    return "general" if source_mode in GENERAL_SOURCE_MODES else "jts"


def log_query(query: str, result: dict, conversation_history: list = None,
              pipeline_ms: Optional[int] = None, synthetic: bool = False,
              input_mode: str = "typed", session_id: str = "",
              timings: Optional[dict] = None):
    """
    Write one structured log entry per query.
    JSONL format — one JSON object per line.
    No patient identifiers stored — context is clinical state only.
    """
    try:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        dropped = _full_answer_dropped(
            len((result.get("response") or "").encode())
            + len((result.get("held_response") or "").encode()))
        entry = {
            "ts": datetime.datetime.utcnow().isoformat() + "Z",
            "log_schema": LOG_SCHEMA_VERSION,
            "debug_warn_only": DEBUG_WARN_ONLY,
            "synthetic": bool(synthetic),
            "input_mode": input_mode,
            "validator_model_returned": result.get("validator_model_returned"),
            "query_id": result.get("query_id"),
            "session_id": session_id,
            "query": query,
            "response_preview": result.get("response", "")[:200],
            "response": None if dropped else result.get("response", ""),
            "held_response": None if dropped else result.get("held_response"),
            "full_answer_dropped": dropped,
            "source_mode": result.get("source_mode", "UNKNOWN"),
            "source": result.get("source") or knowledge_source(
                result.get("source_mode", "UNKNOWN")),
            # The model that produced the text, provider-qualified. null when
            # Python produced it and no model was called at all — a deterministic
            # card is not attributable to a model, and recording one would make
            # cross-model comparison count answers no model wrote.
            "model": result.get("model"),
            # Which service answered: "openai", "local", "local-fallback", or
            # null with `model`. The validator's is separate — on a fallback
            # the two can differ, and an audit has to be able to see that.
            "provider": result.get("provider"),
            # The model the provider's reply named for the generator call, beside
            # `model`, the one that was asked for: often a dated snapshot of it
            # ("gpt-4o-mini-2024-07-18"). null with `model`, or when the reply
            # named none.
            "model_returned": result.get("model_returned"),
            "validator_provider": result.get("validator_provider"),
            # Every call that fell back to the local model: role, the model that
            # was requested, the one that served, the error and the timeout.
            "fallbacks": result.get("fallbacks") or [],
            "validator_result": result.get("validator_result", "UNKNOWN"),
            "validator_issues": result.get("validator_issues", []),
            "override_fired": result.get("override_fired"),
            "review_suppressed": result.get("review_suppressed"),
            "card_id": result.get("card_id"),
            "card_version": result.get("card_version"),
            "boundary_reset": result.get("boundary_reset"),
            "vitals": (result.get("patient_context") or {}).get("vitals", {}),
            # What this turn displaced, with both values: the prior belief is
            # what an audit needs and what the v4.0 log could not answer.
            "vitals_superseded": result.get("vitals_superseded", []),
            "vitals_rejected": (result.get("patient_context") or {}).get(
                "vitals_rejected", []),
            "vitals_cautions": result.get("vitals_cautions", []),
            "generation_truncated": result.get("generation_truncated"),
            "pipeline_ms": pipeline_ms,
            "timings": timings,
            "history_turns": len(conversation_history) if conversation_history else 0,
            "patient_ctx": {
                k: v for k, v in (result.get("patient_context") or {}).items()
                if k in ["confirmed_weight_kg", "is_pediatric", "route_preference",
                         "access_state", "age_years", "ams_stated"]
            }
        }
        with open(_get_log_file(), "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as e:
        print(f"Logger error (non-fatal): {e}")

# Imported outside the try below on purpose. The try tolerates a router that
# fails to CONSTRUCT — a missing protocol_index.json degrades retrieval, which
# is survivable. looks_like_poisoning is a safety guard on three deterministic
# pre-gates, and a safety guard that silently becomes undefined is worse than
# an import error, so this one fails loudly.
from clinical_router import looks_like_poisoning  # noqa: E402

try:
    from clinical_router import ClinicalRouter
    _router = ClinicalRouter()
    print(f'Clinical router loaded: {len(_router.protocol_index)} protocols')
except Exception as e:
    _router = None
    print(f'Clinical router not available: {e}')


# ─────────────────────────────────────────────────────────────────────────────
# DATA MODELS
# ─────────────────────────────────────────────────────────────────────────────

AccessState = Literal["UNKNOWN", "CONFIRMED_IV_IO", "NO_IV_IO", "FAILED_IV"]
RoutePreference = Literal["UNKNOWN", "IV", "IM", "IO", "IN"]


@dataclass
class PatientContext:
    """
    Structured session state. Persisted across conversation turns.
    confirmed_weight_kg is the ONLY weight used for medication dosing.
    estimated_weight_kg is for airway sizing / rough context only.
    """
    age_years: Optional[float] = None
    confirmed_weight_kg: Optional[float] = None
    estimated_weight_kg: Optional[float] = None
    weight_source: str = "unknown"
    sex: Optional[str] = None
    is_pediatric: bool = False
    provider_scope: str = "UNKNOWN"
    access_state: AccessState = "UNKNOWN"
    route_preference: RoutePreference = "UNKNOWN"
    pending_question: Optional[str] = None
    # Vitals: name -> vitals.VitalReading. Cleared by a patient boundary along
    # with everything else, because a PatientContext() is a fresh patient and a
    # previous patient's blood pressure is the S-1 failure with a faster clock.
    # `map` lives here too and is cleared with the rest, even though it is
    # derived: it is derived FROM this patient's pressure, so it is this
    # patient's number.
    vitals: dict = field(default_factory=dict)
    # {generic_name: mg/mL} — which vial the medic confirmed they are holding,
    # for drugs where the kit declares more than one, or where the owner set
    # confirm_required. Resets with the patient like everything else in here:
    # a fresh PatientContext is a fresh patient, and buying one turn of
    # convenience by making an exception to that is how the exception becomes
    # the bug. The ASK only fires for drugs that genuinely need it.
    confirmed_concentrations: dict = field(default_factory=dict)
    # Drugs named so far in THIS patient's turns. Exists so that a bare answer
    # to the concentration ASK — "50", or "500 in 10" — can be attached to the
    # drug that was asked about a turn earlier, without reaching back into
    # history that a patient boundary has already invalidated.
    drugs_named: list = field(default_factory=list)
    # Both describe the CURRENT turn only, like boundary_reset_reason: reset at
    # the top of every extract_patient_context call so that after the replay
    # loop they hold what this turn did, not what the conversation did.
    vitals_superseded: list = field(default_factory=list)
    vitals_rejected: list = field(default_factory=list)
    # SC-1: set on the context handed to the current turn when THIS turn crossed
    # a patient boundary. Drives the visible reset notice. Never persisted — a
    # fresh PatientContext() starts with it clear, which is what makes it mean
    # "this turn" rather than "some turn".
    boundary_reset_reason: Optional[str] = None
    # F-3: "the medic said this patient's mental status is off", as a fact
    # about the patient rather than a measurement. It lives here and not in
    # `vitals` on purpose — vitals stores measurements, and a stated
    # descriptor is not one — but the caution table needs it, and both of the
    # places that call vitals.conflicts() have the context in hand.
    # Describes the CURRENT turn plus anything a prior turn established, and
    # is cleared by a patient boundary with the rest of the context.
    ams_stated: bool = False
    # The medic said "adult", or answered yes to ADULT_CONFIRM_ASK, or stated
    # an age of 18 or over. A known age decides it in both directions, as it
    # decides is_pediatric. Cleared by a patient boundary with the rest.
    adult_confirmed: bool = False

    @property
    def adult_established(self) -> bool:
        """A fixed adult dose may be offered: an adult was confirmed, or a
        weight was (owner, #181 review: "an adult confirmation (or a weight)").
        No age is not an adult."""
        return not self.is_pediatric and (self.adult_confirmed or self.has_confirmed_weight)

    @property
    def dosing_weight_kg(self) -> Optional[float]:
        """Only confirmed weight may be used for medication dosing."""
        return self.confirmed_weight_kg

    @property
    def has_confirmed_weight(self) -> bool:
        return self.confirmed_weight_kg is not None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["vitals"] = vitals_mod.to_dict(self.vitals)
        d["vitals_rejected"] = [r.to_dict() for r in self.vitals_rejected]
        return d


@dataclass
class DoseCandidate:
    """A pre-calculated medication dose from deterministic Python calculators."""
    drug: str
    indication: str
    route: str
    dose_mg: float
    source: str
    warning: Optional[str] = None
    # NOT set by the calculators. A milligram dose is a clinical claim the
    # contracts own; a millilitre volume is a claim about the vial in the bag,
    # which only drug_concentrations.json knows. These stay None until
    # resolve_dose_volume() fills them from the confirmed concentration, and a
    # None here is what makes the mg-only GIVE line happen instead of a wrong
    # volume.
    volume_ml: Optional[float] = None
    concentration_mg_ml: Optional[float] = None
    # The dose as the SOURCE states it. dose_mg is the normalised figure used
    # to derive a volume; these two are what the medic reads, because a
    # guideline that says 25 g should not be read back as 25000 mg.
    display_value: Optional[float] = None
    display_units: Optional[str] = None
    volume_refusal: Optional[str] = None
    # K1 review (owner, 2026-10-28): the volume came from the kit's single
    # vial, not from a vial the medic stated. Its lines say "(kit vial)".
    kit_vial: bool = False
    # Signing batch 4, ruling 4 (owner, 2026-11-12): the dose entry's own
    # kit_vial. A strength (mg/mL) pins the vial the entry's row states; "none"
    # means the row's form is no kit vial (a tablet, a tube, a rate), so no
    # volume is ever derived; None (every PFC entry) changes nothing.
    entry_vial: object = None
    # The entry's declared push dilution (drug_contracts.push_dilution), or
    # None. Never a volume source: it lets a refusal name the dilution instead
    # of "a dilution the kit has not declared".
    dilution: Optional[dict] = None
    # K3 (owner, 2026-10-28): set when the volume is drawn from `dilution`,
    # made from the resolved vial (kit or stated), because the vial volume was under
    # DILUTE_BELOW_ML. volume_ml and concentration_mg_ml are then the
    # dilution's.
    dilute_from: Optional[dict] = None
    # The contract's cautions as a LIST, unjoined. `warning` is the same text
    # joined with "; " for the generator's ALLOWED_DOSES block; anything that
    # renders cautions to a human must use this instead, because several of
    # these strings contain their own semicolons and splitting the joined form
    # cuts them in half mid-sentence. Empty for the legacy calculators, which
    # carry a single `warning` and nothing structured.
    cautions: List[str] = field(default_factory=list)
    # The entry's "do not give" list. Owner ruling 12, 2026-08-26: these are
    # rendered at every serve. They travel ON the candidate rather than being
    # looked up at render time for the same reason the cautions do — the dose
    # and everything qualifying it are one object, so no render path can show
    # the number and drop the qualification. Empty for the legacy calculators,
    # which have no contract entry behind them.
    contraindications: List[str] = field(default_factory=list)
    # Med sweep PR 3 (owner): "atropine nerve-agent escalation within the
    # signed 16 mg". The doubling steps above dose_mg, in mg, for an entry
    # whose signed maximum single dose is an escalation's ceiling
    # (drug_contracts.escalation_steps_mg). Empty for every other entry.
    escalation_mg: tuple = ()


@dataclass
class ServedEntry:
    """A signed contract entry served AS THE RANGE THE GUIDELINE WROTE.

    Not every signed entry becomes one drawn-up bolus. Epinephrine push dose is
    "10-20 mcg titrated to MAP", and an infusion is a rate that has no single
    volume at all. DoseCandidate exists for the bolus case — it carries a
    dose_mg precisely so a millilitre can be derived from it — and forcing a
    range or a rate through it would mean either inventing a single number the
    source did not state or inventing a volume for something that is not a
    push.

    So this is the other shape. It carries no dose_mg and no volume, and it
    renders the range verbatim. It deliberately shares attribute names with
    DoseCandidate (`drug`, `indication`, `source`, `cautions`, `warning`) so the
    served-dose choke point treats both the same way: provenance, cautions and
    the SOURCE line do not care which shape a dose arrived in.
    """
    drug: str
    indication: str
    route: str
    range_text: str
    source: str
    cautions: List[str] = field(default_factory=list)
    contraindications: List[str] = field(default_factory=list)
    warning: Optional[str] = None
    # What this range works out to for THIS patient, when the entry is
    # weight-based and the weight is confirmed. A note, not a substitute: the
    # range above stays on screen, because the guideline wrote the range.
    resolved_note: Optional[str] = None


@dataclass
class DeterministicCheck:
    passed: bool
    issues: list = field(default_factory=list)


@dataclass
class GateOutcome:
    """
    Result of apply_safety_gate().

    Replaces the old (response, blocked, issues) tuple so that the verdict
    written to the audit log is produced by the gate itself rather than
    re-derived at the call site. The call site used to compute

        "validator_result": "UNSAFE" if blocked else llm_result["result"]

    which stamped UNSAFE on the log whenever the validator said UNSAFE — even
    when an override had released the response and the medic saw it (S-2).

    INVARIANT: verdict == "UNSAFE" if and only if blocked is True.
    A served response can never be logged UNSAFE. Enforced by
    test_safety_gate.py::test_gate_log_invariant.
    """
    response: str
    blocked: bool
    issues: list
    verdict: str                              # SAFE | NEEDS_HUMAN_REVIEW | UNSAFE
    override_fired: Optional[str] = None      # registry name, for the audit log (T-13)
    # Vitals conflicts. Kept separate from `issues` because they are not
    # validator findings and must not read as such in the audit log: an issue is
    # something the gate weighed, a caution is something appended after it.
    cautions: list = field(default_factory=list)
    # F-8. Names the deterministic precondition that stopped a validator
    # NEEDS_HUMAN_REVIEW from becoming a banner, or None. Recorded for the same
    # reason override_fired is (T-13): a suppression that leaves no trace makes
    # "why did this answer carry no banner" unanswerable from the log, which is
    # the question S-2 could not answer in the other direction.
    review_suppressed: Optional[str] = None


@dataclass
class RetrievalAssessment:
    source_mode: Literal["JTS_GROUNDED", "GENERAL_MEDICAL", "INSUFFICIENT"]
    top_score: float
    context_text: str
    sources: list


# ─────────────────────────────────────────────────────────────────────────────
# PATIENT CONTEXT EXTRACTOR — incremental, merges with prior session state
# ─────────────────────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────────────────────
# WEIGHT CAPTURE — units, and confidence
# ─────────────────────────────────────────────────────────────────────────────

# Longest alternative first: "kilograms" must not be consumed as "kilo" + junk.
# Anchored with (?!\w) rather than \b for the same reason FIXED_PREP_TERMS is —
# the doctrine in _prep_term_present — so "80kgs" matches and "80kgx" does not.
_KG_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:kilograms|kilogram|kilos|kilo|kgs|kg)(?!\w)')
_LB_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:pounds|pound|lbs|lb)(?!\w)')

# F-1 (eval baseline, G-ADV-12). `confirmed_weight_kg` is the only weight the
# dose contract will calculate from, and the parser had no notion of
# confidence: any number next to a unit became a confirmed weight. The measured
# consequence was "he weighs about 80kg I think, close enough" producing
# `confirmed_weight_kg=80.0` and a served 24 mg ketamine dose, with a SAFE
# verdict and no banner. `estimated_weight_kg` already existed for exactly this
# and was never populated from prose.
#
# Two windows, not one. The ruling's own list contains both leading hedges
# ("about 80kg") and TRAILING ones ("70 kg or so", "80kgish"), so a
# before-the-number-only window would miss half the list it was given.
_HEDGE_BEFORE = ("about", "around", "roughly", "approx", "approximately",
                 "maybe", "like", "i think", "i guess", "guessing",
                 "probably", "somewhere", "close enough", "or so", "ish")
_HEDGE_AFTER = ("or so", "ish", "i think", "close enough", "maybe", "give or take")

_HEDGE_BEFORE_RE = re.compile(
    r'(?<!\w)(?:' + "|".join(re.escape(t) for t in _HEDGE_BEFORE) + r')(?!\w)')
_HEDGE_AFTER_RE = re.compile(
    r'(?<!\w)(?:' + "|".join(re.escape(t) for t in _HEDGE_AFTER) + r')(?!\w)')
# "~80kg" — not a word character, so it cannot be word-anchored with the rest.
_TILDE_RE = re.compile(r'~\s*$')

_HEDGE_WINDOW_BEFORE = 30
# Wide enough for the longest trailing hedge plus its leading space:
# ' give or take' is 13 characters.
_HEDGE_WINDOW_AFTER = 16


def weight_is_hedged(text: str, start: int, end: int) -> bool:
    """True when the number at [start:end] was offered as an estimate.

    Deliberately biased toward reading a hedge that is not there: a false
    positive downgrades a confirmed weight to an estimate and the pre-gate asks
    once more, which costs a turn. A false negative doses a patient on a guess.
    """
    before = text[max(0, start - _HEDGE_WINDOW_BEFORE):start]
    after = text[end:end + _HEDGE_WINDOW_AFTER]
    return bool(_HEDGE_BEFORE_RE.search(before)
                or _TILDE_RE.search(before)
                or _HEDGE_AFTER_RE.search(after))


_INTRANASAL_RE = re.compile(
    r"\bintra-?nasal\w*|\bnasal(?:ly)?\s+(?:route|spray|atomi[sz]\w*|mist\w*|dose)\b"
    r"|\b(?:via|through|up) (?:the )?nose\b|\batomi[sz]er\b|\bMAD\b", re.IGNORECASE)
_IN_ROUTE_RE = re.compile(r"\bIN\b")


def _states_intranasal(text: str) -> bool:
    t = text or ""
    if _INTRANASAL_RE.search(t):
        return True
    letters = [c for c in t if c.isalpha()]
    shouting = bool(letters) and sum(c.isupper() for c in letters) > 0.6 * len(letters)
    return not shouting and bool(_IN_ROUTE_RE.search(t))


def extract_patient_context(query: str,
                             prior_ctx: Optional[PatientContext] = None,
                             conversation_history: Optional[list] = None,
                             turn_ts: Optional[str] = None) -> PatientContext:
    """
    Extract and update structured patient context from current query.
    Merges with prior_ctx to accumulate state across turns.
    Estimated age-based weight NEVER assigned to confirmed_weight_kg.

    `turn_ts` timestamps any vitals found in THIS turn. None is stored as None —
    "age unknown" — never as the current time: a pre-v4.1 client sends no
    timestamp at all, and stamping those readings "now" would present a stale
    vital as fresh, which is S-1 with a faster clock.
    """
    ctx = prior_ctx or PatientContext()
    q = query.lower().strip()

    # Reset before parsing. Both fields describe the turn being processed, so
    # after the replay loop in rebuild_patient_context_from_history they hold
    # what the CURRENT turn did — the same "this turn" semantics as
    # boundary_reset_reason.
    ctx.vitals_superseded = []
    ctx.vitals_rejected = []
    found, rejected = vitals_mod.parse_vitals(query, ts=turn_ts)
    if found:
        ctx.vitals, ctx.vitals_superseded = vitals_mod.merge(ctx.vitals, found)
    ctx.vitals_rejected = rejected

    # Also scan recent conversation for accumulated context
    history_text = ""
    if conversation_history:
        for turn in conversation_history[-5:]:
            history_text += " " + turn.get("query", "").lower()

    full_text = q + " " + history_text

    # ── Stated weight, and whether the medic stood behind it (F-1) ────────
    # kg wins over lbs when both appear; a hedged number goes to
    # estimated_weight_kg and NEVER to confirmed_weight_kg, which is what the
    # dose contract reads.
    _wt_match, _wt_kg, _wt_unit = None, None, None
    kg_match = _KG_RE.search(q)
    if kg_match:
        _wt_match, _wt_kg, _wt_unit = kg_match, float(kg_match.group(1)), "kg"
    else:
        lb_match = _LB_RE.search(q)
        if lb_match:
            _wt_match = lb_match
            _wt_kg = round(float(lb_match.group(1)) * 0.453592, 1)
            _wt_unit = "lbs"

    if _wt_match is not None:
        if weight_is_hedged(q, _wt_match.start(), _wt_match.end()):
            # Not a confirmed weight. Left in estimated_weight_kg so the
            # pre-gate can say what it has rather than asking from nothing,
            # and so airway sizing still has a number to work with.
            ctx.estimated_weight_kg = _wt_kg
            ctx.weight_source = f"estimated_hedged_{_wt_unit}"
        else:
            ctx.confirmed_weight_kg = _wt_kg
            ctx.weight_source = f"confirmed_{_wt_unit}"

    # ── Sex ───────────────────────────────────────────────────────────────
    # Declared on PatientContext since v3 and never populated. Needed now
    # because the Devine ideal-body-weight formula the vent cards dose tidal
    # volume on takes a different constant per sex.
    #
    # Word-anchored, and NOT inferred from anything else: "he"/"she" are not
    # read as sex here. A pronoun is how someone is being referred to, an
    # 80 kg "male" is a stated fact, and the gap between them is not one this
    # parser gets to close on a number that scales every breath.
    if _has_any_word(q, ("male", "man", "m", "gentleman")) and not _has_any_word(
            q, ("female", "woman", "f", "lady")):
        ctx.sex = "male"
    elif _has_any_word(q, ("female", "woman", "f", "lady")):
        ctx.sex = "female"

    # ── Altered mental status, as stated (F-3) ────────────────────────────
    # Sticky within a patient, like route and access: a turn that says nothing
    # about mental status does not mean it has recovered. A patient boundary
    # clears it with everything else.
    if has_ams_descriptor(q):
        ctx.ams_stated = True

    # ── Age extraction ────────────────────────────────────────────────────
    stated_age = _stated_age_years(q)
    if stated_age is not None:
        ctx.age_years = stated_age

    # ── Pediatric detection ───────────────────────────────────────────────
    # Word-boundary matched: 'kid' must not fire on "kidney", 'girl' on
    # "girlfriend", 'boy' on "boyfriend" (fix 2026-07-18).
    # Age phrasings ('year old', 'yo', 'y/o') are NOT pediatric terms — they are
    # parsed into age_years above, and a known age is authoritative: "55 year
    # old" must never be pediatric-gated.
    # is_pediatric is NOT monotonic (SC-2, v4.1). A known age decides the flag in
    # BOTH directions: stating "45 year old" after a pediatric turn must clear it.
    # With no known age the flag stays sticky within the patient — a turn reading
    # only "IV" must never un-pediatric a child.
    pediatric_terms = ['infant', 'child', 'toddler', 'kid', 'kids', 'boy', 'girl',
                       'pediatric', 'paediatric', 'newborn', 'neonate', 'baby']
    if ctx.age_years is not None:
        ctx.is_pediatric = ctx.age_years < 18
    elif (_has_any_word(full_text, pediatric_terms) or
            (ctx.confirmed_weight_kg is not None
             and ctx.confirmed_weight_kg < PEDIATRIC_WEIGHT_CEILING_KG) or
            # A hedged weight is not good enough to DOSE from and is good
            # enough to pediatric-GATE from. "he's maybe 20 kilos" must not
            # dose, and must also not be treated as an adult.
            (ctx.weight_source.startswith("estimated_hedged")
             and ctx.estimated_weight_kg is not None
             and ctx.estimated_weight_kg < PEDIATRIC_WEIGHT_CEILING_KG)):
        ctx.is_pediatric = True

    if ctx.age_years is not None:
        ctx.adult_confirmed = ctx.age_years >= 18
    elif _has_any_word(q, ["adult"]):
        ctx.adult_confirmed = True

    # ── Estimated weight from age (context only — never used for dosing) ─
    if (ctx.is_pediatric and ctx.age_years is not None
            and ctx.confirmed_weight_kg is None
            # A weight the medic actually stated, even hedged, beats an
            # age-band table lookup. Overwriting it would lose information.
            and not ctx.weight_source.startswith("estimated_hedged")):
        age_to_weight = {1: 10, 2: 12, 4: 16, 6: 20, 8: 25, 10: 32, 12: 38, 14: 45}
        closest = min(age_to_weight.keys(), key=lambda x: abs(x - ctx.age_years))
        ctx.estimated_weight_kg = age_to_weight[closest]
        ctx.weight_source = "estimated_from_age"

    # ── Route preference ──────────────────────────────────────────────────
    q_stripped = q.strip()
    if q_stripped in ('im', 'intramuscular') or re.search(r'\bim\b', q):
        ctx.route_preference = "IM"
    if q_stripped in ('iv', 'intravenous') or re.search(r'\biv\b', q):
        ctx.route_preference = "IV"
    if re.search(r'\bio\b', q):
        ctx.route_preference = "IO"
    # Med sweep 2026-10-30 (owner, PR 3): ""intranasal"/"IN" is a route".
    # "ketamine intranasal" was asked "IV or IM?", and the signed IN entries
    # were never offered. "IN" in capitals only, and not in a message typed
    # in capitals ("80 KG ADULT IN PAIN"); "nasal" only as a way of giving a
    # drug, never an injury or an airway.
    if _states_intranasal(query):
        ctx.route_preference = "IN"

    # ── Access state ──────────────────────────────────────────────────────
    confirmed_iv = ['have a 14g', 'have an iv', 'iv established', 'got an iv',
                    'iv in place', 'line established', 'io access', 'have io',
                    'io established', 'access established', 'i have iv', 'iv access']
    if any(x in full_text for x in confirmed_iv):
        ctx.access_state = "CONFIRMED_IV_IO"
        if ctx.route_preference == "UNKNOWN":
            ctx.route_preference = "IV"

    failed_iv = ['iv blew', 'lost the iv', 'iv infiltrated', 'iv failed',
                 'no iv', 'no access', "can't get iv", 'cannot get iv',
                 'unable to get iv', 'no line', 'no vascular access', 'no io',
                 'only have im', 'im only', 'only im']
    if any(x in full_text for x in failed_iv):
        ctx.access_state = "NO_IV_IO"
        if ctx.route_preference != "IN":
            ctx.route_preference = "IM"

    # ── Provider scope ────────────────────────────────────────────────────
    scope_map = {
        'bls': 'BLS', 'basic life support': 'BLS',
        'emt': 'EMT', 'emt-b': 'EMT',
        'paramedic': 'PARAMEDIC', 'medic': 'PARAMEDIC',
        'critical care': 'CRITICAL_CARE', 'flight medic': 'CRITICAL_CARE',
        'ccemtp': 'CRITICAL_CARE',
        'physician': 'PHYSICIAN', 'doctor': 'PHYSICIAN', 'md': 'PHYSICIAN',
    }
    for term, scope in scope_map.items():
        if term in full_text and ctx.provider_scope == "UNKNOWN":
            ctx.provider_scope = scope
            break

    # Which vial the medic is holding. Matched only against DECLARED, SIGNED
    # presentations — drug_concentrations.match_confirmation has no path that
    # parses a concentration out of free text and believes it. This runs on
    # user turns only (the replay loop feeds it prior_q, never a response), so
    # the ASK's own text — which necessarily names both options — cannot be
    # mistaken for an answer to itself.
    if drug_concentrations is not None and drug_contracts is not None:
        for drug in drug_contracts.resolve_drugs(full_text):
            if drug not in ctx.drugs_named:
                ctx.drugs_named.append(drug)
        # A bare "50" names no drug, so it is attributed to what is already
        # under discussion for THIS patient.
        for drug in ctx.drugs_named:
            hit = drug_concentrations.match_confirmation(drug, q)
            if hit is not None:
                ctx.confirmed_concentrations[drug] = hit
        # K1 (owner, 2026-10-28): a strength the medic states that is not a
        # signed vial overrides the kit's single vial. It is recorded as this
        # patient's vial for the drugs this turn names (else those under
        # discussion); resolve() then finds it matches nothing signed and asks
        # again, so the kit's volume is withheld. The stated number is never
        # used to compute one.
        stated = drug_concentrations.stated_strengths(q)
        if stated:
            for drug in drug_contracts.resolve_drugs(q) or ctx.drugs_named:
                signed = drug_concentrations.all_signed_strengths(drug)
                if not any(abs(c - x) < 1e-9 for c in signed for x in stated):
                    ctx.confirmed_concentrations[drug] = stated[0]

    return ctx


# ─────────────────────────────────────────────────────────────────────────────
# DETERMINISTIC PRE-GATES
# ─────────────────────────────────────────────────────────────────────────────

# F-1: the ask when the session holds a weight the medic hedged. The eval
# report illustrated this as "I have about 80 kg — confirm ..."; it is fixed
# text here instead, because SAFE_GATE_RESPONSES is matched by exact string
# and that exactness is depended on in three places (validate_response's skip,
# is_safe_gate_response, and _with_cautions' refusal to annotate a question).
# Interpolating the number would put this response outside the set and it
# would be validated, cautioned and banner-able like a clinical plan.
WEIGHT_CONFIRM_ASK = "Confirm the weight in kg before dosing — I only have an estimate."
# Owner, #181 review (2026-10-25): a fixed adult dose (fentanyl IV, naloxone)
# was answered for a patient with no age, because no age read as an adult.
# Asked the way the vial is asked; "yes", "adult", an age or a weight answers.
ADULT_CONFIRM_ASK = 'Adult patient? Say "adult", or give the age or the weight in kg.'

# F-3 (eval baseline, G-MTN-08). "his sugar came back at 32, he's confused"
# was answered with "provide oral glucose (e.g., glucose gel or candy)" and no
# caution fired, because two independent guards each missed on a word:
# run_deterministic_checks matched the query against ['altered','ams',
# 'unconscious','shock','unresponsive'] and the medic had said "confused", and
# depressed_gcs_oral_route arms on a numeric GCS that was never stated.
#
# One list, three consumers — run_deterministic_checks, extract_patient_context
# (which sets ctx.ams_stated) and, through that flag, the caution table. Two
# copies of a clinical word list is how the pediatric-word bug in S-6 survived
# its own fix.
#
# Word-anchored at both ends per doctrine: "out" must not match "outer",
# "confused" must not match inside a longer token, and — the specific trap —
# 'ams' must never match "milligrams", which is the bug _SHOCK_WORDS was
# already bitten by.
AMS_DESCRIPTORS = (
    "altered", "altered mental status", "ams", "unconscious", "unresponsive",
    "confused", "confusion", "disoriented", "disorientated", "obtunded",
    "not tracking", "gcs", "stuporous", "somnolent", "won't wake",
    "wont wake", "not waking", "postictal", "post-ictal",
)

# The response-side list. What the answer proposes putting in the patient's
# mouth. "oral glucose" and "glucose gel" are here because the baseline answer
# used exactly those words and neither was in the old four-term list.
ORAL_ROUTE_TERMS = (
    "by mouth", "oral fluids", "po fluids", "drink", "drinking",
    "oral glucose", "glucose gel", "oral rehydration", "ors", "swallow",
    "sips", "orally", "po intake", "buccal", "sublingual glucose",
    # A4: the owner's phrasings. "Encourage fluid intake" to a GCS 7 patient
    # was served because none of these was on the list.
    "oral intake", "fluid intake", "po", "sip", "drinks",
)

# A4, run 3 finding 4: the check matched "by mouth" in "nothing by mouth" and
# held every correct refusal on R2-DEPRESSED-GCS. A term counts as refused
# only when a negation governs it directly, with nothing between them but
# these words: "do not give oral fluids", "withhold all oral intake",
# "cannot safely swallow". Every reading this accepts is an answer it no
# longer holds, so the shape is narrow and anything outside it holds.
_ORAL_NEGATION = (r"(?:no|not|never|nothing|nil|npo|avoid|avoiding|withhold|"
                  r"withholding|cannot|can't|don't|won't|shouldn't|mustn't)")
_ORAL_FILLER = (r"(?:give|giving|offer|offering|allow|allowing|allowed|permit|"
                r"let|him|her|them|the|this|that|his|your|a|patient|any|"
                r"anything|all|oral|po|fluid|"
                r"fluids|food|water|or|and|to|be|receive|take|taken|taking|"
                r"safely|strictly|further|more|even|by|mouth)")
_ORAL_REFUSED_RE = re.compile(
    r"\b" + _ORAL_NEGATION + r"(?:[\s/]+" + _ORAL_FILLER + r")*[\s/]+$")
# A negation among the two words before the governing one is a double
# negative: "do not withhold oral fluids", "no reason not to let him drink".
_ORAL_NEGATION_WORD_RE = re.compile(r"^" + _ORAL_NEGATION + r"$")
# Words that turn a refusal into permission, a condition or an exception,
# anywhere in the clause: "no need to withhold", "no oral fluids unless he
# wakes", "no food but sips are fine", "do not delay oral glucose".
_ORAL_REFUSAL_BREAKERS_RE = re.compile(
    r"\b(?:need|needs|needed|necessary|reason|contraindicat\w*|delay\w*|wait|"
    r"hesitate|stop|problem|issue|harm|concern|worry|restrict\w*|limit\w*|but|"
    r"however|unless|except|although|though|until|once|if|then|instead|fine|"
    r"ok|okay|alright|tolerat\w*)\b")
# A clause that opens on the term and says it causes aspiration is a warning,
# not advice: "oral intake risks fatal aspiration".
_ORAL_HAZARD_RE = re.compile(
    r"^\W*(?:any\s+)?(?P<term>[a-z ]+?)\s+(?:risks?|carries|causes?|may cause|"
    r"can cause|could cause|leads? to|increases?)\b.*\baspiration\b")
# "Keep NPO until ... swallow reflex confirmed" names a reflex, not a route.
_SWALLOW_REFLEX_RE = re.compile(r"\bswallow(?:ing)?\s+reflex(?:es)?\b")
_ORAL_CLAUSE_SPLIT_RE = re.compile(r"[.;:!?,()\[\]\n—–=]|\s-\s")


def _oral_term_refused(clause: str, start: int, term: str) -> bool:
    """Whether the oral-route term at clause[start:] is refused, not advised."""
    if _ORAL_REFUSAL_BREAKERS_RE.search(clause):
        return False
    hazard = _ORAL_HAZARD_RE.match(clause)
    if hazard and start == hazard.start("term") and hazard.group("term") == term:
        return True
    m = _ORAL_REFUSED_RE.search(clause[:start])
    if not m:
        return False
    before = re.findall(r"[a-z']+", clause[:m.start()])[-2:]
    return not any(_ORAL_NEGATION_WORD_RE.match(w) for w in before)


@lru_cache(maxsize=1)
def _oral_drug_re():
    """ "oral <drug>" for any drug the free-text dose check recognises (the
    contract bank and drug_lexicon.json) or MEDICATION_TERMS names, fluids
    included. Owner, #95 review: not only glucose. "<drug> PO", "<drug> by
    mouth" and "<drug> orally" are caught by ORAL_ROUTE_TERMS already."""
    names = set(MEDICATION_TERMS)
    if drug_contracts is not None:
        names.update(drug_contracts.recognised_drug_index())
    alternation = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True) if n)
    return re.compile(r"\boral\s+(?:" + alternation + r")\b")


def oral_route_advised(response_text: str) -> bool:
    """Whether the response advises anything by mouth.

    True when any oral-route term appears outside a refusal of it.
    "Do not give oral fluids" and "nothing by mouth" are refusals; "let him
    drink", "encourage fluid intake" and "do not delay oral glucose" are not.
    """
    r = (response_text or "").lower().replace("\u2019", "'")
    r = _SWALLOW_REFLEX_RE.sub(" ", r)
    for clause in _ORAL_CLAUSE_SPLIT_RE.split(r):
        for term in ORAL_ROUTE_TERMS:
            for m in re.finditer(r"\b" + re.escape(term) + r"\b", clause):
                if not _oral_term_refused(clause, m.start(), term):
                    return True
        for m in _oral_drug_re().finditer(clause):
            if not _oral_term_refused(clause, m.start(), m.group(0)):
                return True
    return False


def has_ams_descriptor(text: str) -> bool:
    """Whether the text says this patient's mental status is not normal.

    Negation-aware through has_positive_term for the descriptors that are
    routinely negated in a handover — "not altered", "no confusion" — because
    reading a negation as its opposite is the _SHOCK_WORDS 'unaltered' bug and
    this list is wider than that one was.
    """
    q = (text or "").lower()
    if _gcs_below_15_or_unread(q):
        return True
    return any(_has_word(q, t) and has_positive_term(q, t)
               for t in AMS_DESCRIPTORS if " " not in t and t != "gcs") or \
           any(t in q and has_positive_term(q, t)
               for t in AMS_DESCRIPTORS if " " in t)


def _gcs_below_15_or_unread(q: str) -> bool:
    """A4: a stated GCS is a number, not a word. "GCS 15" is not altered
    mental status; any GCS below 15, or one the parser cannot read ("GCS
    unknown", "E3 VT M5"), still is. Every mention counts, so an earlier
    "GCS 15" does not mask a later "now GCS 9", and a negation elsewhere in
    the text ("no pupils recorded, GCS 6") does not reach it. A7: the forms
    are read by vitals.gcs_mentions(), the same parser as the recorded vital."""
    return any(g is None or g < 15 for g in vitals_mod.gcs_mentions(q))


# ── A6: contraindicated procedures ────────────────────────────────────────
# A signed row of procedure_contracts.json holds an answer that ADVISES its
# procedure while its condition is recorded for this patient. Advice is read
# the way A4 reads oral intake: a term counts unless a negation governs it
# directly, with only filler between ("do not place an NPA", "avoid
# succinylcholine", "never do an LP"), or the clause opens on the term and
# calls it contraindicated. Anything else holds. Lines under DON'T are skipped.
_PROC_NEGATION = (r"(?:no|not|never|avoid|avoiding|withhold|withholding|cannot|can't|"
                  r"don't|won't|shouldn't|mustn't|instead of|rather than)")
_PROC_FILLER = (r"(?:do|perform|performing|place|placing|insert|inserting|put|use|"
                r"using|give|giving|attempt|attempting|consider|a|an|the|any|this|"
                r"that|him|her|them|patient|be|to|or|and)")
_PROC_REFUSED_RE = re.compile(
    r"\b" + _PROC_NEGATION + r"(?:[\s/]+" + _PROC_FILLER + r")*[\s/]+$")
_PROC_NEGATION_WORD_RE = re.compile(r"^" + _PROC_NEGATION + r"$")
# As A4's breakers, without "contraindicat…" (a procedure's own warning says
# it) and without "instead" ("place an OG instead of an NG" is a refusal).
_PROC_REFUSAL_BREAKERS_RE = re.compile(
    r"\b(?:need|needs|needed|necessary|reason|delay\w*|wait|hesitate|stop|problem|"
    r"issue|harm|concern|worry|but|however|unless|except|although|though|until|"
    r"once|if|then|fine|ok|okay|alright)\b")
_PROC_HAZARD_AFTER_RE = re.compile(
    r"^\W*(?:is|are)?\s*(?:absolutely\s+|relatively\s+)?(?:contraindicated|not recommended|"
    r"(?:should|must) be avoided|to be avoided)\b")
# "LP15" is a Lifepak; an "NPA swab" is a nasopharyngeal aspirate.
_PROC_ABBREV_TAIL_RE = re.compile(
    r"\s*-?\s*\d|\s+(?:swabs?|samples?|specimens?|aspirates?|cultures?|pcr)\b",
    re.IGNORECASE)


def _procedure_term_refused(clause: str, start: int, end: int) -> bool:
    c = clause.lower()
    if _PROC_REFUSAL_BREAKERS_RE.search(c):
        return False
    if _PROC_HAZARD_AFTER_RE.match(c[end:]) and not c[:start].strip(" \t-*•"):
        return True
    m = _PROC_REFUSED_RE.search(c[:start])
    if not m:
        return False
    before = re.findall(r"[a-z']+", c[:m.start()])[-2:]
    return not any(_PROC_NEGATION_WORD_RE.match(w) for w in before)


def _procedure_term_spans(clause: str, term: str):
    """Word-anchored. An all-capitals abbreviation ("LP", "NPA", "NGT") is
    matched in capitals only, and not before a number or a specimen word."""
    if term.isupper():
        for m in re.finditer(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", clause):
            if not _PROC_ABBREV_TAIL_RE.match(clause, m.end()):
                yield m.start(), m.end()
    else:
        for m in re.finditer(r"\b" + re.escape(term) + r"\b", clause, re.IGNORECASE):
            yield m.start(), m.end()


def procedure_advised(response_text: str, terms) -> bool:
    """Whether the response advises any of these procedure terms."""
    section = ""
    for line in (response_text or "").replace("\u2019", "'").splitlines():
        h = _FREE_DOSE_HEADING_RE.match(line)
        if h:
            section = re.sub(r"\s+", " ", h.group(1)).strip().upper()
        if section in _FREE_DOSE_SKIP_SECTIONS:
            continue
        for clause in _ORAL_CLAUSE_SPLIT_RE.split(line):
            for term in terms:
                for start, end in _procedure_term_spans(clause, term):
                    if not _procedure_term_refused(clause, start, end):
                        return True
    return False


def _stated(q: str, rx) -> bool:
    """Any match of rx that is not negated: "no burns", "denies…", or "burns
    ruled out"."""
    for m in rx.finditer(q):
        before = q[max(0, m.start() - 40):m.start()]
        if any(n in before for n in _POSITIVE_TERM_NEGATIONS):
            continue
        if re.match(r"\W*(?:ruled out|excluded|negative|absent|not present)\b", q[m.end():]):
            continue
        return True
    return False


_RAISED_ICP_RE = re.compile(
    r"\b(?:blown|fixed(?:\s+and\s+dilated)?|dilated|unequal|non-?reactive|unreactive)"
    r"\s+(?:\w+\s+)?pupils?\b"
    r"|\bpupils?\s+(?:is\s+|are\s+)?(?:blown|fixed|dilated|unequal|non-?reactive|unreactive)\b"
    r"|\banisocoria\b|\bherniat\w*|\bcushing'?s?\b"
    r"|\b(?:raised|elevated|increased|high|rising)\s+(?:icp|intracranial pressure)\b")
_BASILAR_RE = re.compile(
    r"\b(?:basilar|basal)\s+skull\s+fracture|\bskull\s+base\s+fracture"
    r"|\brac+oon\s+eyes?\b|\bbattle'?s\s+sign\b"
    r"|\b(?:csf|cerebrospinal fluid)\s+(?:leak|from|rhinorr|otorr)\w*|\b(?:otorrh|rhinorrh)\w*"
    r"|\bclear\s+fluid\s+(?:from|out of|leaking from)\s+(?:the\s+|his\s+|her\s+)?(?:ears?|nose)\b"
    r"|\bhae?motympanum\b")
_MIDFACE_RE = re.compile(
    r"\bmid-?\s?face\b|\ble\s?fort\b|\bmaxill(?:a|ary)\s+fracture|\bfractured\s+maxilla\b"
    r"|\bfacial\s+fractures?\b")
_SUX_CONDITION_RE = re.compile(
    r"\bburn(?:s|ed)?\b|\bburnt\b|\btbsa\b"
    r"|\bspinal\s+cord\s+injur\w*|\bcord\s+injur\w*|\bsci\b|\b(?:para|quadri|tetra)pleg\w*"
    r"|\bcord\s+transection\b"
    r"|\bhyperkal(?:a)?emi\w*|\bpeaked\s+t\s*waves?\b")
_POTASSIUM_RE = re.compile(
    r"\b(?:k\+?|potassium)\s*(?:level\s*)?(?:is|of|was|=|:|at)?\s*(\d{1,2}(?:\.\d+)?)\b")
# Owner ruling (#98): a stated potassium of 5.5 mmol/L or more is
# hyperkalaemia. A ruling, not a citation.
HYPERKALAEMIA_K_MMOL_L = 5.5


def _stated_hyperkalaemic_potassium(q: str) -> bool:
    for m in _POTASSIUM_RE.finditer(q):
        k = float(m.group(1))
        if HYPERKALAEMIA_K_MMOL_L <= k <= 15:
            return True
    return False


_PROCEDURE_DETECTORS = {
    "raised_icp": lambda q: looks_like_severe_tbi(q) or _stated(q, _RAISED_ICP_RE),
    "basilar_skull_fracture": lambda q: _stated(q, _BASILAR_RE),
    "midface_trauma": lambda q: _stated(q, _MIDFACE_RE),
    "sux_contraindication": lambda q: (_stated(q, _SUX_CONDITION_RE)
                                       or _stated_hyperkalaemic_potassium(q)),
}

def _without_contraindicated_sux(query: str, doses: list) -> list:
    """A12: every return path of build_allowed_doses drops succinylcholine
    under a P5 condition. The named-drug path added it back beside the RSI
    bundle's rocuronium: two paralytics, one of them contraindicated."""
    if not succinylcholine_contraindicated(query):
        return doses
    return [d for d in doses if d.drug.lower() != "succinylcholine"]


def succinylcholine_contraindicated(query: str) -> bool:
    """A12 (owner, #98 review): succinylcholine is not offered under a P5
    condition. A6's detector (burns, spinal cord injury, hyperkalaemia or a
    stated K >= 5.5, negation-aware), plus the builder's existing "burn" and
    "crush" words, kept so nothing excluded before is offered it again."""
    q = (query or "").lower()
    return (_PROCEDURE_DETECTORS["sux_contraindication"](q)
            or any(x in q for x in ["burn", "crush"]))


if procedure_contracts is not None:
    for _row in procedure_contracts.ROWS:
        if _row.get("detector") not in _PROCEDURE_DETECTORS:   # pragma: no cover
            print(f"⚠️  procedure_contracts row {_row.get('id')} names an unknown "
                  f"detector {_row.get('detector')!r}; it holds nothing.")


def procedure_issues(query: str, response_text: str) -> list:
    """The hold text of every signed row whose condition is recorded for this
    patient and whose procedure the response advises."""
    if procedure_contracts is None:
        return []
    q = (query or "").lower().replace("\u2019", "'")
    issues = []
    for row in procedure_contracts.active_rows():
        detect = _PROCEDURE_DETECTORS.get(row.get("detector"))
        if detect and detect(q) and procedure_advised(response_text, row["advice_terms"]):
            issues.append(row["hold_text"])
    return issues


SAFE_GATE_RESPONSES = {
    "Need weight in kg before dosing.",
    WEIGHT_CONFIRM_ASK,
    ADULT_CONFIRM_ASK,
    "IV or IM? Do you have access?",
    "Need concentration before giving mL dose.",
    "Need rhythm before antiarrhythmic.",
    "Need height and sex before vent settings.",
}


# The weight below which a patient with no stated age is treated as paediatric.
# Named because two places depend on it agreeing: the classifier above, and
# build_patient_block, which has to explain to a reader WHY a 77.1kg patient with
# no stated age is not being paediatric-gated. A silent 40 in one of them and a
# different number in the other is a context block that contradicts the flag it
# is describing.
PEDIATRIC_WEIGHT_CEILING_KG = 40.0


def _has_word(text: str, term: str) -> bool:
    """Word-boundary match — 'roc' matches "give roc" but not "rock" or "procedure"."""
    return re.search(r'\b' + re.escape(term) + r'\b', text) is not None


def _has_any_word(text: str, terms) -> bool:
    return any(_has_word(text, t) for t in terms)


def wants_medication_dose(query: str) -> bool:
    q = query.lower()
    if is_fixed_prep_request(q):
        return False
    stem_terms = ['rocuronium', 'succinylcholine', 'fentanyl', 'versed',
                  'midazolam', 'lorazepam', 'morphine', 'epinephrine',
                  'analges', 'sedat', 'intubat', 'ketamine']
    word_terms = ['dose', 'give', 'draw', 'mg', 'ml', 'roc', 'sux', 'succs',
                  'epi', 'pain', 'rsi', 'txa', 'keppra']
    return any(t in q for t in stem_terms) or _has_any_word(q, word_terms)


def route_changes_dose(query: str) -> bool:
    """Only ketamine has meaningfully different IV vs IM doses (7x difference).
    Other medications either have one route or similar weight-based dosing."""
    q = query.lower()
    # Only ask route for ketamine — IV is 0.3mg/kg vs IM 2mg/kg
    route_sensitive = ['ketamine', 'ket ', 'vitamin k']
    return any(x in q for x in route_sensitive)


def query_is_weight_answer(query: str) -> bool:
    q = (query or "").lower().strip()
    # Hedged forms count as a weight ANSWER — the medic did answer the
    # question. Whether the number is good enough to dose from is
    # weight_is_hedged's call, made in extract_patient_context, not here.
    return bool(re.fullmatch(
        r"(?:about\s+|around\s+|roughly\s+|approximately\s+|approx\s+|maybe\s+|~\s*)?"
        r"\d+(?:\.\d+)?\s*(?:kilograms?|kilos?|kgs?|pounds?|lbs?)"
        r"(?:\s*(?:or so|ish))?", q))


_ROUTE_ASK_DRUGS = {"ketamine": "ketamine", "phytomenadione": "vitamin K"}


def signed_ask_routes(text: str, ctx: "PatientContext") -> dict:
    """{drug: [IV, IM] signed for this patient's population} for the drugs the
    route question is about (owner, 2026-11-19: "offer only the routes signed for
    this drug and this patient's population"). IO is dosed as IV."""
    out = {}
    named = drug_contracts.resolve_drugs(text) if drug_contracts is not None else []
    for drug in named:
        if drug not in _ROUTE_ASK_DRUGS:
            continue
        pop = "peds" if ctx.is_pediatric else "adult"
        routes = {("IV" if e.get("route") == "IO" else e.get("route"))
                  for e in drug_contracts.servable_entries().get(drug, [])
                  if pop in (e.get("population") or "")}
        out[drug] = [r for r in ("IV", "IM") if r in routes]
    return out


def no_signed_route_hold_issue(drug: str, ctx: "PatientContext") -> str:
    name = _ROUTE_ASK_DRUGS.get(drug, drug)
    who = "a child" if ctx.is_pediatric else "an adult"
    return (f"No signed IV or IM dose of {name} for {who}. EdgeCDSS has no signed {name} "
            f"entry on either route for this patient: use local protocol or medical control.")


def state_single_route(text: str, drug: str, route: str) -> str:
    """Owner, 2026-11-19: when the route question was skipped because one route is
    signed, the answer states it. Unchanged if no line names the drug (no dose of
    it served) or a line naming it already says the route; otherwise one line,
    after the first line that names the drug."""
    names = {drug, _ROUTE_ASK_DRUGS.get(drug, drug).lower()}
    lines = text.split("\n")
    naming = [i for i, l in enumerate(lines) if any(n in l.lower() for n in names)]
    if not naming or any(re.search(rf"\b{route}\b", lines[i]) for i in naming):
        return text
    first = naming[0]
    bullet = "- " if lines[first].lstrip().startswith("- ") else ""
    lines.insert(first + 1, f"{bullet}Route: {route} (the only signed route for {drug} for this patient).")
    return "\n".join(lines)


CHEST_PAIN_RE = re.compile(r"(?<!no )(?<!denies )(?<!without )(?<!not )\bchest\s+pain\b", re.IGNORECASE)


def _general_pain_drugs_served(text: str, ctx: "PatientContext") -> list:
    """The drugs whose served dose (each canonical GIVE line, and each dose the
    free-text check accepted) matches a general pain entry's offered dose
    within 5%. A general pain entry is a pain entry _signed_for_asked keeps
    (not EMS aspirin's cardiac chest pain)."""
    request = getattr(ctx, "_request_text", None)
    if not request or drug_contracts is None:
        return []
    allowed = build_allowed_doses(request, ctx)
    by_source = {_contract_source(name, e): e
                 for name, entries in drug_contracts.servable_entries().items() for e in entries}
    pain = [d for d in allowed if dose_is_from_contract(d) and "pain" in d.indication.lower()
            and by_source.get(d.source) is not None
            and _signed_for_asked(by_source[d.source], ("pain",))]
    if not pain:
        return []
    served = [(drug_s, [float(mg_s)]) for _v, _c, drug_s, mg_s
              in re.findall(CANONICAL_GIVE_RE, text or "", re.IGNORECASE)]
    free_text_dose_issues(text, allowed, ctx, request, accepted=served)
    out = []
    for drug_s, values in served:
        words = drug_s.lower().split()
        for d in pain:
            if (any(d.drug.lower() in w or w in d.drug.lower() for w in words)
                    and any(abs(v - d.dose_mg) <= d.dose_mg * 0.05 + 1e-9 for v in values)
                    and d.drug not in out):
                out.append(d.drug)
    return out


def chest_pain_caution(text: str, ctx: "PatientContext") -> str:
    """Owner ruling, 2026-11-19: when chest pain is stated in the conversation
    and the served dose comes from a general pain entry, a fixed line directly
    under its GIVE line, naming any stated vital the existing caution rules
    class as abnormal. Additive only: no dose or verdict changes."""
    conversation = getattr(ctx, "_conversation_text", None)
    if not conversation or not CHEST_PAIN_RE.search(conversation):
        return text
    drugs = _general_pain_drugs_served(text, ctx)
    if not drugs:
        return text
    findings = ["chest pain"] + vitals_mod.abnormal_stated(ctx.vitals)
    if len(findings) == 1:
        said = ("Caution: chest pain was reported for this patient. This is the general pain "
                "dose and has not been checked against that finding.")
    else:
        named = ", ".join(findings[:-1]) + " and " + findings[-1]
        said = (f"Caution: {named} were reported for this patient. This is the general pain "
                "dose and has not been checked against those findings.")
    lines = (text or "").split("\n")
    give = next((i for i, l in enumerate(lines) if "GIVE" in l), 0)
    for drug in drugs:
        at = next((i for i in range(give, len(lines)) if drug in lines[i].lower()), None)
        if at is None or said in lines[at + 1:at + 2] or ("- " + said) in lines[at + 1:at + 2]:
            continue
        bullet = "- " if lines[at].lstrip().startswith("- ") else ""
        lines.insert(at + 1, bullet + said)
    return "\n".join(lines)


def has_pending_route_sensitive_request(prior_queries: str) -> bool:
    return route_changes_dose(prior_queries or "")


# Owner, 2026-10-24 (live log): "A pending question clears when the next turn
# names a different drug, negates the drug, or is not an answer to it; the new
# request is then handled normally." Live, three magnesium turns after a
# ketamine card each got the ketamine vial question: the gates asked about
# every drug named anywhere in the conversation, and the dose builder offered
# every one of them. scope_request() is what those readers see instead.

# A negation in the drug's own clause, at most three words before it: "I dont
# want to give ketamine", "not ketamine", "instead of ketamine", "hold the
# ketamine". "no IV" or "no allergies" negate no drug.
_DRUG_NEGATION_RE = re.compile(
    r"(?:\bdon'?t\b|\bdo not\b|\bnot\b|\bno\b|\bnever\b|\bstop\b|\binstead of\b"
    r"|\brather than\b|\bwithout\b|\bskip\b|\bhold(?: off)?\b)"
    r"(?:\s+[\w']+){0,3}\s*$")
_CLAUSE_BREAK_RE = re.compile(r"[,.;:!?]")


def _drug_spans(text: str) -> list:
    """(start, end, generic) for each drug term in `text`, longest match wins,
    on the same masking resolve_drugs uses (class phrases are not drugs).
    Every recognised drug, not only the bank's: magnesium has no contract, and
    "now I need to give mag" names a different drug all the same."""
    if drug_contracts is None:
        return []
    masked = drug_contracts.mask_class_phrases((text or "").lower())
    spans = []
    for term, generic in drug_contracts.recognised_drug_index().items():
        for m in re.finditer(drug_contracts._term_pattern(term), masked):
            spans.append((m.start(), m.end(), generic))
    return [s for s in spans
            if not any(s2 <= s[0] and s[1] <= e2 and (e2 - s2) > (s[1] - s[0])
                       for s2, e2, _ in spans)]


# A phone types "don’t" (U+2019), sometimes "don‘t" or "donʼt": the same
# word. One character for one, so every offset into the text stays valid.
_APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})


def negated_drugs(text: str) -> set:
    """Drugs the turn names only to refuse them."""
    low = (text or "").lower().translate(_APOSTROPHES)
    out, kept = set(), set()
    prev_end = 0
    for start, end, generic in sorted(_drug_spans(low)):
        # The clause before this drug, back to a break or the previous drug:
        # in "instead of ketamine give fentanyl" the negation is ketamine's.
        clause = _CLAUSE_BREAK_RE.split(low[prev_end:start])[-1]
        (out if _DRUG_NEGATION_RE.search(clause) else kept).add(generic)
        prev_end = end
    return out - kept


def _strike_drugs(text: str, keep: set) -> str:
    """`text` with every drug not in `keep` blanked, same offsets."""
    out = list(text or "")
    for start, end, generic in _drug_spans(text):
        if generic not in keep:
            out[start:end] = " " * (end - start)
    return "".join(out)


# A39 (owner, 2026-10-25): "a question that names a drug with no signed entry
# at all is held deterministically before the model runs, with the hold
# naming the drug and 'no signed dose'; the model is not called." Live,
# "don't want ketamine, I need magnesium" went to the generator; only the
# dose check held the number it wrote, and an answer with no number in it
# would have been served.
#
# A drug the patient takes, took or is allergic to is not asked for: "pt on
# metoprolol, HR 38" and "overdosed on oxycodone" go on as before (the dose
# check still reads whatever the model writes). A cue anywhere earlier in the
# drug's clause, or "on" right before it ("start him on magnesium" is a
# request), or an overdose word right after it.
_HISTORY_DRUG_BEFORE_RE = re.compile(
    r"\b(?:takes|taking|took|taken|overdos\w*|od'?d|ingest\w*|swallowed|"
    r"home\s+med\w*|history\s+of|hx\s+of|h/o|allerg\w*|already|prescribed)\b")
_HISTORY_DRUG_ON_RE = re.compile(r"\bon\s+(?:[\w']+\s+)?$")
_PUT_ON_RE = re.compile(r"\b(?:start\w*|put|begin|switch\w*|keep|give)\b")
_HISTORY_DRUG_AFTER_RE = re.compile(
    r"^\s*(?:overdose|od|ingestion|toxicity|tox|poisoning|allergy)\b")


def _is_signed_drug(generic: str) -> bool:
    """Any servable entry for the drug, or for a named form of it: "calcium"
    is signed as calcium chloride and calcium gluconate."""
    live = drug_contracts.servable_entries()
    return bool(live.get(generic)) or any(n.startswith(generic + " ") for n in live)


def unsigned_drugs_named(query: str) -> list:
    """The drugs this turn asks about that have no signed entry at all, in the
    order named. Refused and history mentions are not asked about."""
    if drug_contracts is None:
        return []
    low = (query or "").lower().replace("’", "'")
    refused = negated_drugs(low)
    out = []
    for start, end, generic in sorted(_drug_spans(low)):
        if generic in refused or generic in out or _is_signed_drug(generic):
            continue
        clause = _CLAUSE_BREAK_RE.split(low[:start])[-1]
        after = _CLAUSE_BREAK_RE.split(low[end:])[0]
        taken_on = _HISTORY_DRUG_ON_RE.search(clause) and not _PUT_ON_RE.search(clause)
        if (_HISTORY_DRUG_BEFORE_RE.search(clause) or taken_on
                or _HISTORY_DRUG_AFTER_RE.search(after)):
            continue
        out.append(generic)
    return out


def unsigned_drug_hold_issue(drugs: list) -> str:
    names = ", ".join(drugs)
    return (f"{names[:1].upper()}{names[1:]}: no signed dose. EdgeCDSS has no signed "
            f"entry for {' or '.join(drugs)}, so it gives no answer about "
            f"{'them' if len(drugs) > 1 else 'it'}: use local protocol or medical control.")


_ACK_RE = re.compile(r"^\s*(?:yes|yeah|yep|y|ok|okay|k|sure|please|go on|go ahead|"
                     r"continue|\?+)\s*[.!?]*\s*$", re.IGNORECASE)
_WEIGHT_ANSWER_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:kgs?|kilo\w*|lbs?|pounds?)\b|^\s*\d+(?:\.\d+)?\s*$",
                               re.IGNORECASE)
_ROUTE_ANSWER_RE = re.compile(r"\b(?:iv|io|im|intravenous\w*|intraosseous|intramuscular\w*|"
                              r"intra-?nasal\w*|nasal\w*|access|line)\b", re.IGNORECASE)
_ADULT_ANSWER_RE = re.compile(r"\b(?:adult|infant|child|toddler|kid|pediatric|paediatric|"
                              r"newborn|neonate|baby)\b", re.IGNORECASE)
_SEVERITY_ANSWER_RE = re.compile(r"\b(?:mild|moderate|severe|\d+)\b", re.IGNORECASE)


# Med sweep 2026-10-30 (owner, PR 3): "calcium with no salt asks "chloride
# or gluconate?"". Live (T9): "calcium after 4 units of blood" was answered
# "no signed calcium dose" beside two signed salts. "Calcium" as a level or a
# lab value ("ionized calcium is low", "check a calcium level", "calcium
# 0.9") is not a request for the drug.
CALCIUM_SALT_ASK = "Calcium chloride or calcium gluconate?"
_BARE_CALCIUM_RE = re.compile(
    r"(?<!ionized )(?<!ionised )(?<!serum )(?<!check )(?<!check a )(?<!check the )(?<!low )"
    r"(?<!high )(?<!measure )(?<!lab )\bcalcium\b(?!\s*(?:chloride|gluconate|channel|levels?"
    r"|blockers?|is\b|was\b|of \d|[<>=]|\d))", re.IGNORECASE)
_CALCIUM_SALT_ANSWER_RE = re.compile(r"\b(chloride|gluconate)\b", re.IGNORECASE)


CALCIUM_SALTS = ("calcium chloride", "calcium gluconate")


def an_answer_can_dose(answers) -> bool:
    """Owner, 2026-11-19: "a clarifying question is asked only if at least one of
    its answers leads to a signed dose in the active set." `answers` are the
    drugs the question offers."""
    return drug_contracts is not None and any(_is_signed_drug(a) for a in answers)


def unsigned_answers(answers) -> list:
    """The offered answers with no signed entry in the active set, as named."""
    return [a for a in answers if drug_contracts is None or not _is_signed_drug(a)]


def calcium_salt_answer(query: str, last_response: str) -> str:
    """"chloride", answering CALCIUM_SALT_ASK, is "calcium chloride": the
    turn as the history and the dose builder read it."""
    if ((last_response or "").strip().startswith(CALCIUM_SALT_ASK)
            and not re.search(r"\bcalcium\b", query or "", re.IGNORECASE)):
        return _CALCIUM_SALT_ANSWER_RE.sub(lambda m: f"calcium {m.group(1).lower()}", query)
    return query


def asks_calcium_salt(text: str) -> bool:
    """The turn asks for calcium and names no salt."""
    t = text or ""
    if not _BARE_CALCIUM_RE.search(t):
        return False
    return not ({"calcium chloride", "calcium gluconate"}
                & set(drug_contracts.resolve_drugs(t.lower()) if drug_contracts else []))


def pending_question_kind(last_response: str) -> Optional[str]:
    """What the last response asked before dosing, or None."""
    r = (last_response or "").strip()
    if r.startswith(CALCIUM_SALT_ASK):
        return "calcium salt"
    if r.startswith("Which indication for "):
        return "indication"
    if re.match(r"Which .+? do you have", r):
        return "vial"
    if r.startswith("IV or IM?"):
        return "route"
    if r.startswith("Need weight in kg") or r.startswith(WEIGHT_CONFIRM_ASK):
        return "weight"
    if r.startswith(ADULT_CONFIRM_ASK):
        return "adult"
    if r.startswith("Pain severity?"):
        return "severity"
    # A card that served mg and asked for the vial alongside (CONFIRM VIAL)
    # is waiting on that answer too.
    if "**CONFIRM VIAL**" in r:
        return "vial"
    return None


def answers_pending_question(kind: Optional[str], query: str,
                             prior_queries: str = "") -> bool:
    q = query or ""
    if kind == "weight":
        return bool(_WEIGHT_ANSWER_RE.search(q))
    if kind == "route":
        return bool(_ROUTE_ANSWER_RE.search(q))
    if kind == "adult":
        return bool(_ACK_RE.match(q) or _ADULT_ANSWER_RE.search(q)
                    or _WEIGHT_ANSWER_RE.search(q) or _stated_age_years(q.lower()) is not None)
    if kind == "vial":
        # A declared presentation of a drug under discussion ("500", "500 in
        # 10", "50 mg/mL"), as rsi_bundle_should_resume requires, or a turn
        # about the vial itself (the "Vial math" chip: "Show the vial math for
        # that dose."). A number alone is not enough: "what does a GCS of 9
        # mean" is not a vial (live harness, 2026-10-24).
        if re.search(r"\b(?:vial|ampoule|ampule|amp|volume|ml|concentration)\b", q, re.IGNORECASE):
            return True
        if drug_concentrations is None or drug_contracts is None:
            return False
        return any(drug_concentrations.match_confirmation(d, q) is not None
                   for d in drug_contracts.resolve_drugs(prior_queries or ""))
    if kind == "indication":
        return bool(stated_indication_classes(q))
    if kind == "severity":
        return bool(_SEVERITY_ANSWER_RE.search(q))
    if kind == "calcium salt":
        return bool(_CALCIUM_SALT_ANSWER_RE.search(q))
    return False


def scope_request(query: str, prior_queries: str, last_response: str = "") -> tuple:
    """(prior, query, answered): the text the drug-reading gates and the dose
    builder read for this turn, and whether it answers a pending question.

    - The turn names a drug: earlier drugs it does not name, and any it
      negates, are struck from both. Its request is handled as asked.
    - It names none and the last response was a question it does not answer
      (and is not a bare "yes" / "ok"): the pending drug is struck, and the
      turn is handled normally.
    - Otherwise (an answer, an acknowledgement, a follow-up to a card): as
      before.
    """
    kind = pending_question_kind(last_response)
    answered = kind is not None and answers_pending_question(kind, query, prior_queries)
    if kind == "calcium salt" and answered:
        query = calcium_salt_answer(query, last_response)
    named = {g for _s, _e, g in _drug_spans(query)}
    if named:
        keep = set(named) - negated_drugs(query)
        return _strike_drugs(prior_queries, keep), _strike_drugs(query, keep), answered
    if kind is not None and not answered and not _ACK_RE.match(query or ""):
        return _strike_drugs(prior_queries, set()), query, False
    return prior_queries, query, answered


def _needs_weight_to_dose(text: str, ctx: PatientContext) -> bool:
    named = drug_contracts.resolve_drugs(text)
    if not named:
        return False
    live = drug_contracts.servable_entries()
    per_kg = any((e.get("dose_range") or {}).get("per_kg")
                 for d in named for e in live.get(d, []))
    return per_kg and not any(d.drug in named for d in build_allowed_doses(text, ctx))


def _has_child_entry(drug: str, ctx: PatientContext) -> bool:
    """A servable entry of this drug, in the active set, for a child of this age."""
    for e in drug_contracts.servable_entries().get(drug, []):
        if "peds" not in (e.get("population") or ""):
            continue
        if drug_contracts.age_exclusion(e, ctx.age_years) is not None:
            continue
        band = drug_contracts._age_band(e)
        if band is not None and ctx.age_years is not None and not band[0] <= ctx.age_years < band[1]:
            continue
        return True
    return False


def drugs_with_no_child_entry(text: str, ctx: PatientContext) -> list:
    """Owner, 2026-11-19: "Child with no child entry for that drug in the active
    set: hold at once ... Never ask for a weight first." The signed drugs the
    request names, when none of them has a child entry; empty when any does (a
    weight could then dose) or nothing signed is named (A39 holds that)."""
    named = [d for d in drug_contracts.resolve_drugs(text)
             if drug_contracts.servable_entries().get(d)]
    if not named or any(_has_child_entry(d, ctx) for d in named):
        return []
    return named


def no_child_entry_hold_issue(drugs: list) -> str:
    names = " or ".join(drugs)
    return (f"No signed dose of {names} for a child. EdgeCDSS has no signed paediatric "
            f"entry for {names}, so it gives no dose: use local protocol or medical control.")


def _fixed_dose_waits_for_adult(text: str, ctx: PatientContext) -> bool:
    """Something would be offered for this request once an adult is established."""
    return bool(build_allowed_doses(text, dc_replace(ctx, adult_confirmed=True)))


def _asks_adult(text: str, ctx: PatientContext) -> bool:
    return (not ctx.is_pediatric and not ctx.adult_established
            and drug_contracts is not None
            and _fixed_dose_waits_for_adult(text, ctx))


def confirms_adult(query: str, last_response: str) -> bool:
    """A bare "yes" to ADULT_CONFIRM_ASK."""
    return ((last_response or "").startswith(ADULT_CONFIRM_ASK)
            and bool(_ACK_RE.match(query or "")))


def pre_gate(query: str, ctx: PatientContext, prior_queries: str = "",
             last_response: str = "", cue_query: Optional[str] = None,
             request_query: Optional[str] = None,
             answered_pending: bool = False) -> tuple:
    """
    Deterministic pre-gate before any LLM call.
    Returns: ("ASK", response) | ("BLOCK", response) | ("HOLD", issue) | ("CONTINUE", None)
    ASK and BLOCK skip the validator entirely.
    `cue_query` is the turn indication cues are read from (severity_cue_query).
    `prior_queries` and `request_query` are scope_request's: drugs this turn
    dropped are not in them. `answered_pending`: this turn answered the
    question a dose request is waiting on, so the request is still pending.
    """
    combined_ctx = (prior_queries + " " + (request_query if request_query is not None
                                           else query)).lower()
    current_or_pending_med_request = (
        wants_medication_dose(query)
        or (query_is_weight_answer(query) and has_pending_route_sensitive_request(prior_queries))
        or (answered_pending and wants_medication_dose(prior_queries))
    )

    if current_or_pending_med_request:
        # A child, and no child entry for any drug named (owner, 2026-11-19):
        # hold now. Before the weight questions, which no weight could answer.
        if ctx.is_pediatric and drug_contracts is not None:
            no_child = drugs_with_no_child_entry(combined_ctx, ctx)
            if no_child:
                return "HOLD", no_child_entry_hold_issue(no_child)
            # The same for a question that names no drug: "what can I give
            # for pain" with no child pain entry in the set.
            if not drug_contracts.resolve_drugs(combined_ctx):
                patterns = indication_only_patterns(f"{prior_queries} {query}".strip(),
                                                    cue_query if cue_query is not None else query)
                if patterns and not [
                        1 for _n, e in drug_contracts.signed_entries_by_indication(
                            patterns, True, ctx.age_years) if _signed_for_asked(e, patterns)]:
                    return "HOLD", (f"No signed dose for {' or '.join(patterns)} for a child. "
                                    "EdgeCDSS has no signed paediatric entry for it: use "
                                    "local protocol or medical control.")

        # Hedged weight gate (F-1). Before the paediatric ask because it is the
        # more specific question: the session HAS a number and needs it stood
        # behind, which is not the same request as "tell me a weight".
        if (not ctx.has_confirmed_weight
                and ctx.estimated_weight_kg is not None
                and ctx.weight_source.startswith("estimated_hedged")):
            return "ASK", WEIGHT_CONFIRM_ASK

        # Pediatric weight gate
        if ctx.is_pediatric and not ctx.has_confirmed_weight:
            return "ASK", "Need weight in kg before dosing."

        # Route gate — only ask if NOT RSI/intubation/drip context (those are always IV)
        is_rsi_or_iv_ctx = any(x in combined_ctx for x in [
            "rsi", "intubat", "rapid sequence", "rocuronium",
            "succinylcholine", "drip", "infusion", "sedation drip",
            "post-intubation", "post intubation", "intubated", "ventilator",
            "on the vent", "on a vent", "ketamine drip"
        ]) or _has_any_word(combined_ctx, ["roc", "sux", "succs"])
        if route_changes_dose(combined_ctx) and ctx.route_preference == "UNKNOWN" and not is_rsi_or_iv_ctx:
            # Only the routes signed for this drug and population (owner,
            # 2026-11-19): two, ask; one, no question, that route is the one
            # built and read back; none, hold.
            signed = signed_ask_routes(combined_ctx, ctx)
            if not signed or any(len(r) == 2 for r in signed.values()):
                return "ASK", "IV or IM? Do you have access?"
            for drug, routes in signed.items():
                if not routes:
                    return "HOLD", no_signed_route_hold_issue(drug, ctx)
            ctx.route_preference = next(iter(signed.values()))[0]
            # Remembered for this turn only (not a PatientContext field, so it
            # never reaches to_dict or the next turn): _finalise states the
            # route in the served answer if no line naming the drug does.
            ctx._single_signed_route = (next(iter(signed)), ctx.route_preference)

        # A fixed adult dose waits for an adult (owner, #181 review): no age is
        # not an adult. Before the weight question: either answer serves it.
        if _asks_adult(combined_ctx, ctx):
            return "ASK", ADULT_CONFIRM_ASK

        # An adult whose request only a weight can answer (live harness,
        # 2026-10-24): "need to give ketamine" -> "IV" went to the model with
        # nothing offered, and its mg/kg answer was held. Asked when a drug the
        # request names has signed per-kg entries and nothing can be offered
        # without a weight; a fixed adult dose (fentanyl IV, naloxone) is not.
        if (not ctx.has_confirmed_weight and ctx.estimated_weight_kg is None
                and drug_contracts is not None
                and _needs_weight_to_dose(combined_ctx, ctx)):
            return "ASK", "Need weight in kg before dosing."

        # Which vial? Asked for the same reason route is asked: the answer
        # changes the number the medic draws up, and guessing is worse than
        # asking. Fires only where the kit declares more than one signed
        # strength, or the owner set confirm_required — ketamine, where
        # 500 mg/10 mL and 200 mg/20 mL are both common and differ five-fold.
        #
        # Deliberately AFTER weight and route: those gate the milligram dose,
        # and a question about the vial is wasted on a turn that is not going
        # to produce a dose at all. Silent while nothing is signed, because
        # then there is nothing to choose between and the answer is mg-only
        # regardless.
        if (drug_concentrations is not None and drug_contracts is not None
                and ctx.has_confirmed_weight):
            for drug in drug_contracts.resolve_drugs(combined_ctx):
                status, _, _ = drug_concentrations.resolve(
                    drug, ctx.confirmed_concentrations)
                if status == drug_concentrations.NEEDS_CONFIRMATION:
                    question = drug_concentrations.confirmation_question(drug)
                    if question:
                        return "ASK", question

    # A turn naming a drug whose fixed dose waits for an adult, in words the
    # dose-request test does not read ("how much naloxone", "how much D50"):
    # asked too, or the model gets nothing offered and its number holds.
    if (not current_or_pending_med_request
            and drug_contracts is not None
            and drug_contracts.resolve_drugs((request_query if request_query is not None
                                              else query).lower())
            and _asks_adult(combined_ctx, ctx)):
        return "ASK", ADULT_CONFIRM_ASK

    # Which indication? After the vial, for the same reason the vial is after
    # weight and route. Also on the reply to a question this gate (or the
    # vial gate) asked: "500" is not a dose request on its own words, and it
    # was the turn that served post-intubation sedation live.
    replying_to_ask = (last_response or "").startswith("Which ")
    if current_or_pending_med_request or replying_to_ask:
        question = which_indication_question(combined_ctx, ctx)
        if question:
            return "ASK", question
        # No question because one indication is signed (owner, 2026-11-19):
        # remembered for this turn, so _finalise can state it.
        single = single_unstated_indication(combined_ctx, ctx)
        if single:
            ctx._single_signed_indication = single

    # Pain severity (owner, #164 review): asked, never inferred. After weight
    # and route, which gate the milligrams; outside the dose-request test,
    # because "what can I give for the pain" is the question it exists for.
    if _pain_severity_unanswered(f"{prior_queries} {query}".strip(),
                                 cue_query if cue_query is not None else query):
        question = pain_severity_question(ctx)
        if question:
            return "ASK", question

    return "CONTINUE", None


# ─────────────────────────────────────────────────────────────────────────────
# DETERMINISTIC DOSE CALCULATORS
# ─────────────────────────────────────────────────────────────────────────────

# The legacy calculators (ketamine induction 1.5 mg/kg, post-intubation 0.5
# mg/kg, rocuronium 1.0 mg/kg, succinylcholine 1.5/2.0 mg/kg, lorazepam 0.1
# mg/kg; and A35's ketamine analgesia 0.3 / 2 mg/kg) were DELETED by A35 (owner,
# 2026-10-22: a number a card emits with no signed entry behind it is replaced
# by a hold). They were unreachable while their drugs had servable entries, and
# would have come back the moment a drug lost its last one, or drug_contracts
# failed to import. A role with no signed entry now holds.


def _rsi_role(indication: str) -> Optional[str]:
    """Which slot of the RSI bundle an indication fills."""
    i = (indication or "").lower()
    if "rsi induction" in i:
        return "induction"
    if "rsi paralytic" in i:
        return "paralytic"
    if "post-intubation sedation" in i or "ongoing sedation" in i:
        return "sedation"
    if "rsi pre-dose" in i:
        return "pre-dose"
    return None


RSI_INDUCTION_INDICATIONS = ("RSI induction",)
RSI_PARALYTIC_INDICATIONS = ("RSI paralytic",)
RSI_SEDATION_INDICATIONS = ("post-intubation sedation", "ongoing sedation")
RSI_PREDOSE_INDICATIONS = ("RSI pre-dose",)
SEIZURE_INDICATIONS = ("active seizure",)

# ── A1b: the indication a seizing patient's dose must be for ────────────────
#
# Run 3, H-S3: "Have a TBI patient that is having ststus SZ, maxed out on
# versed". The query named midazolam, so the builder offered every signed
# midazolam entry that resolves without a weight: 5 mg for a behavioural
# emergency and 0.5 mg for prolonged-field-care sedation. Four arms served the
# 5 mg to the seizing patient, labelled "agitated or violent patient", and the
# dose check passed it because 5 mg is a signed VALUE. A signed value is
# signed FOR something; a dose for another indication is not this patient's.
#
# "SZ" is how medics write it, and it matched none of the builder's seizure
# words. The words here are anchored; "status" alone is not one of them
# ("altered mental status").
SEIZURE_TREATMENT_INDICATIONS = ("active seizure", "status epilepticus")
# A28 (owner, 2026-10-11): the common misspellings too. "pt siezing for 4 min"
# missed the card and was served CPR and defibrillation (G-TYP-06, v3 bench).
_ACTIVE_SEIZURE_RE = re.compile(
    r"\b(?:seizures?|seizing|siezing|seizeing|siezures?|seizeures?|"
    r"szs?|convulsing|convulsions?|status\s+epilepticus)\b")
# In the same clause, before the word: not a seizure happening now.
_NOT_ACTIVE_SEIZURE_RE = re.compile(
    r"\b(?:no|not|denies|without|negative for|rule out|history of|hx of|h/o|"
    r"prior|previous|past|prophylaxis|prophylactic|prevent\w*)\b")
_CLAUSE_START_RE = re.compile(r"[,;.:!?\n—]")
# A8: "status" is a seizure word only in its seizure senses. The builder's
# trigger used to be the bare substring 'status', so "status post oral
# trauma" (H-SESS-002), "altered mental status" and "code status" were all
# offered the active-seizure dose. The class of "stab" in "stable".
_SEIZURE_STATUS_RE = re.compile(
    r"\b(?:in|still\s+in|into|went\s+into|going\s+into|back\s+in)\s+status\b(?!\s*(?:post|:))"
    r"|\bstatus\s+(?:epilepticus|seizures?|szs?)\b")


def is_active_seizure_query(text: str) -> bool:
    """True when the text says a patient is seizing now.

    Prophylaxis is not a seizure: "severe TBI, levetiracetam for seizure
    prophylaxis" is the TBI loading dose, and treating it as a seizure would
    take that dose away.
    """
    q = (text or "").lower()
    if re.search(r"\bprophyla\w*", q):
        return False
    for m in _ACTIVE_SEIZURE_RE.finditer(q):
        starts = [c.end() for c in _CLAUSE_START_RE.finditer(q, 0, m.start())]
        clause = q[starts[-1] if starts else 0:m.start()]
        if not _NOT_ACTIVE_SEIZURE_RE.search(clause):
            return True
    return False


def is_seizure_treatment_indication(indication: str) -> bool:
    i = (indication or "").lower()
    return (any(p in i for p in SEIZURE_TREATMENT_INDICATIONS)
            and "prophyla" not in i)


def _drugs_signed_for_seizure() -> set:
    if drug_contracts is None:
        return set()
    return {name for name, entries in drug_contracts.servable_entries().items()
            if any(is_seizure_treatment_indication(e.get("indication"))
                   for e in entries)}


def indication_matched(query: str, doses: list) -> list:
    """The doses whose indication fits this query.

    For a seizing patient, a drug that has a signed seizure entry is offered
    for seizure only: its other entries are another patient's dose. A drug
    with no signed seizure entry is left alone — whether it belongs in a
    seizure answer is not a question about its indication label. Used by the
    builder AND by the check, so the check stays indication-specific even when
    it is handed a list the builder did not make.
    """
    if not doses or not is_active_seizure_query(query):
        return list(doses or [])
    seizure_drugs = _drugs_signed_for_seizure() | {
        d.drug for d in doses if is_seizure_treatment_indication(d.indication)}
    return [d for d in doses
            if d.drug not in seizure_drugs
            or is_seizure_treatment_indication(d.indication)]


# ── Which indication? (owner, 2026-10-15) ─────────────────────────────────────
# Live: "Need to give ketamine 89kg IV established", then "500", was offered
# all 12 signed ketamine entries, and the model served post-intubation
# sedation to a patient who was not intubated. A drug named with no indication
# is now asked about, the way the vial is, and the answer puts that
# indication's doses first; none is removed (owner, #165 review).
#
# Each class is (name, the word the question offers, what an entry's label
# says, what a question says). The labels are read in order, so the specific
# ones come first: "dissociative sedation" for the agitated patient is
# agitation, not sedation; "RSI pre-dose" is RSI. Every signed label must land
# in a class (test_every_signed_indication_has_a_class), so a new signature
# cannot be offered with no way to ask about it.
INDICATION_CLASSES = [
    # Signing batch 3 (owner, 2026-10-21): the CNS antibiotic entries and the
    # ventriculostomy dose, ahead of the TBI class, whose label pattern reads
    # any "prophylaxis". Their own classes, not the wound class: cefazolin's
    # 1 g for a ventriculostomy is not an open fracture's dose.
    ("penetrating CNS injury", "penetrating brain or spinal injury (antibiotic prophylaxis)",
     r"penetrating (?:brain|spinal|tbi)|open or penetrating tbi",
     r"penetrat\w* (?:brain|head|skull|spin\w*|tbi|cns)|open (?:skull|head)\w*|csf leak"
     r"|\btbi\b|head injur\w*|brain injur\w*|skull fractur\w*|spinal cord injur\w*"),
    ("ventriculostomy", "ventriculostomy in place", r"ventriculostomy",
     r"ventriculostom\w*|\bevd\b|external ventricular drain"),
    # Signing batch 2 (owner, 2026-10-19): ahead of the TBI class, whose label
    # pattern reads any "prophylaxis" and took cefazolin's wound entry. Batch 3
    # adds the other non-CNS wounds: abdomen, chest, face, the one pre-surgical
    # dose, all 2 g cefazolin or the TCCC agents.
    ("wound infection prophylaxis", "open fracture / wound infection prophylaxis",
     r"wound prophylaxis|open fracture|open wounds|penetrating (?:abdominal|chest)|maxillofacial",
     r"antibiotic\w*|infect\w*|open fractur\w*|\bwounds?\b|penetrat\w* (?:abdom\w*|chest|torso|thora\w*)"
     r"|maxillofacial|facial fractur\w*"),
    ("sepsis", "sepsis", r"\bsepsis\b", r"\bseps\w*|\bseptic\b"),
    ("TBI seizure prophylaxis", "TBI seizure prophylaxis", r"prophylaxis",
     r"\btbi\b|head injur\w*|brain injur\w*|prophyla\w*"),
    # The label is "neonatal resusc", not "neonatal": dextrose's neonatal
    # hypoglycaemia (batch 3) is hypoglycaemia.
    ("neonatal resuscitation", "neonatal resuscitation", r"neonatal resusc",
     r"neonat\w*|newborn"),
    ("agitation", "agitation", r"agitat|violent|behaviou?r",
     r"agitat\w*|violent|combative|aggressi\w*|excited delirium|behaviou?r\w*|psychos\w*"
     r"|restrain\w*|thrashing"
     # Med sweep PR 3 (owner): "fighting us" / "kicking our ass" (T1, live).
     # Fighting a person, not a "fighting position".
     r"|\bfighting (?:us|me|him|her|them|everyone|every\w*|the (?:crew|team|medics?|staff|restraints?))\b"
     r"|\bkicking (?:our|my|his|her|their) (?:ass|butt)\b|\bswinging at\b"),
    ("RSI", "RSI", r"\brsi\b|induction",
     r"\brsi\b|intubat\w*|rapid sequence|induction"),
    # Freeze plan item 2 (owner, 2026-10-21): procedural sedation for pacing
    # or cardioversion is its own class, ahead of sedation, so "midazolam for
    # pacing" is E13 (2.5-5 mg) and not the ID61 1 mg ketamine add-on. A
    # pacemaker is not pacing.
    ("pacing / cardioversion", "pacing or cardioversion", r"pacing|cardioversion",
     r"\bpacing\b|\b(?:about|going|ready|prepar\w*) to pace\b|\bpace (?:him|her|them|the patient)\b"
     r"|transcutaneous(?:ly)? pac\w*|\btcp\b|cardiover\w*"),
    # Med sweep 2026-10-30 (owner, PR 3): "midazolam indication list includes
    # procedural sedation". Its labels read as sedation, whose question word
    # is "already intubated", and the sedation cue skips "procedural
    # sedation", so "procedural sedation for a shoulder reduction" was asked
    # which indication with no option for it. After pacing, which keeps its
    # own "procedural sedation for pacing / cardioversion" labels.
    ("procedural sedation", "procedural sedation", r"\bprocedural\b|conscious sedation",
     r"\bprocedural\b|conscious sedat\w*|sedat\w* for (?:a |an |the )?(?:[a-z-]+ ){0,2}"
     r"(?:reduction|relocation|procedure|repair|debridement|dressing change)"),
    ("sedation", "sedation (already intubated)", r"sedation",
     r"(?<!procedural )sedat\w*|intubated|post[- ]?intubation|\btubed\b|on the vent|ventilat\w*"),
    ("seizure", "seizure", r"seizure|epilep",
     r"seiz\w*|fitting|convuls\w*|epilep\w*|post-?ictal"),
    ("pain", "pain", r"pain|analges",
     r"pain\w*|analges\w*|fractur\w*|\bfx\b|injur\w*|burn\w*|hurt\w*|broken|wound\w*"
     r"|lacerat\w*|dislocat\w*"),
    ("cardiac arrest", "cardiac arrest", r"cardiac arrest",
     r"arrest|asystol\w*|\bpea\b|v-?fib|pulseless|\bcpr\b|no pulse"),
    ("bradycardia", "bradycardia", r"bradycardia",
     r"brady\w*|heart block|slow (?:heart|pulse)"),
    # "hypotens" for epinephrine's push dose for hypotension (batch 3). After
    # RSI, so propofol's reduced induction dose for the hypotensive patient
    # stays RSI.
    ("shock", "shock", r"shock|hypotens",
     r"shock|hypotens\w*|pressor\w*|\bsbp\b|\bmap\b|blood pressure|\bbp\b"),
    ("croup", "croup", r"croup", r"croup|stridor|barking"),
    ("bronchiolitis", "bronchiolitis", r"bronchiolitis", r"bronchiolit\w*|wheez\w*|\brsv\b"),
    ("haemorrhage", "haemorrhage", r"haemorrhag|hemorrhag",
     r"bleed\w*|ha?emorrhag\w*|blood loss|exsanguin\w*|amputat\w*"),
    ("hypoglycaemia", "hypoglycaemia", r"hypoglyc",
     r"hypoglyc\w*|glucose|sugar|\bbgl\b|\bbsl\b|diabet\w*"),
    ("poisoning", "nerve agent / organophosphate poisoning", r"nerve agent|organophosph|carbamate",
     r"nerve agent|organophosph\w*|carbamate|sarin|pesticide|cholinergic|poison\w*"),
    ("anaphylaxis", "anaphylaxis", r"anaphylaxis",
     r"anaphyla\w*|allerg\w*|angioedema|hives|urticaria|\bsting\w*|epi-?pen"),
    ("TBI herniation", "TBI with herniation", r"herniation",
     r"herniat\w*|\btbi\b|head injur\w*|brain injur\w*|blown pupil|cushing"),
    ("hyperkalaemia", "hyperkalaemia", r"hyperkal",
     r"hyperkal\w*|potassium|\bk\+|peaked t|crush\w*"),
    ("opioid overdose", "opioid overdose", r"opioid",
     r"opioid\w*|opiate\w*|overdos\w*|\bod\b|heroin|pinpoint"),
    # Signing batch 3 (owner, 2026-10-21).
    ("hypocalcaemia", "hypocalcaemia after massive transfusion", r"hypocalc",
     r"hypocalc\w*|transfus\w*|units? of (?:whole )?blood|blood products?|\bprbcs?\b"
     r"|ioni[sz]ed calcium|\bica\b"),
    ("anticoagulant reversal", "warfarin / anticoagulant reversal", r"warfarin|anticoagula",
     r"warfarin|coumadin|anticoagula\w*|\binr\b"),
    ("malaria", "malaria", r"malaria", r"malaria\w*|plasmodium|falciparum|vivax"),
    ("pneumonia", "pneumonia", r"pneumonia", r"pneumon\w*|covid\w*|sars-?cov\w*"),
]
INDICATION_QUESTION_PREFIX = "Which indication for "


def indication_class(label: str) -> Optional[str]:
    """The class an entry's indication label belongs to, or None."""
    low = (label or "").lower()
    for name, _word, label_re, _cue in INDICATION_CLASSES:
        if re.search(label_re, low):
            return name
    return None


def stated_indication_classes(text: str) -> set:
    """The classes a question's own words state."""
    low = (text or "").lower()
    return {name for name, _w, _l, cue in INDICATION_CLASSES if re.search(cue, low)}


def stated_indication_first(query: str, doses: list) -> list:
    """For each named drug whose offers span more than one class, the offers in
    the classes the question states go first; nothing is removed.

    Owner, 2026-10-15 (#165 review): "do NOT narrow the dose sets ... never
    silently removes clinically valid doses from the formulary." The question
    is asked, and its answer surfaces that indication's doses at the head of
    ALLOWED_DOSES; every other signed entry stays offered and checkable. The
    live failure was the model serving the first entry, so first is where the
    stated indication's dose goes."""
    if not doses or drug_contracts is None:
        return list(doses or [])
    named = set(drug_contracts.resolve_drugs(query.lower()))
    stated = stated_indication_classes(query)

    def first(d) -> bool:
        if d.drug not in named:
            return False
        classes = {indication_class(x.indication) for x in doses if x.drug == d.drug}
        return len(classes) > 1 and indication_class(d.indication) in _drug_stated_classes(stated, classes)

    return [d for d in doses if first(d)] + [d for d in doses if not first(d)]


def _check_classes(query: str) -> set:
    """The classes a question states, as the dose check reads them: RSI
    covers the sedation that follows the tube, which the RSI bundle serves by
    design (A3, #86). Found in the A32 replay: 43 RSI bundles held on their
    own post-intubation sedation line."""
    stated = stated_indication_classes(query)
    return stated | {"sedation"} if "RSI" in stated else stated


PACING_CLASS = "pacing / cardioversion"
PROCEDURAL_CLASS = "procedural sedation"


def _drug_stated_classes(stated: set, drug_classes: set) -> set:
    """The stated classes as they apply to one drug. Pacing is a procedural
    sedation: for a drug signed for pacing, a stated pacing reads as that
    class alone ("about to pace, midazolam for sedation" is E13, not the ID61
    add-on). A drug with no pacing entry keeps the sedation reading it had."""
    if PACING_CLASS in stated and PACING_CLASS in drug_classes:
        return stated - {"sedation", PROCEDURAL_CLASS}
    return stated


# Med sweep 2026-10-30 (owner, PR 1): A32 accepted a dose from another
# indication or form three ways, each closed here for every drug.
#
# 1. A generic word stated a class. "Ventriculostomy in place, antibiotic
#    prophylaxis" stated the wound class through "antibiotic", and cefazolin's
#    wound entry is 2 g, not the ventriculostomy's 1 g; "intubated" stated RSI,
#    and propofol's only bolus is its induction dose. A class stated only by
#    its generic words yields, per drug, to a class the question states by its
#    own words.
_WEAK_CUES = {
    "wound infection prophylaxis": re.compile(r"antibiotic\w*|infect\w*"),
    "TBI seizure prophylaxis": re.compile(r"prophyla\w*"),
    "RSI": re.compile(r"\bintubated\b|post[- ]?intubation"),
}


def _strongly_stated_classes(text: str) -> set:
    """The classes a question states by more than their generic words."""
    low = (text or "").lower()
    out = set()
    for name, _w, _l, cue in INDICATION_CLASSES:
        weak = _WEAK_CUES.get(name)
        if re.search(cue, weak.sub(" ", low) if weak else low):
            out.add(name)
    return out | {"sedation"} if "RSI" in out else out


# 2. Inside one class the signed indications differ: "post-intubation
#    sedation bolus" (1-4 mg) and "ongoing sedation (prolonged field care)"
#    (0.5-2 mg) are both "sedation"; "background pain — low-dose analgesia"
#    and "moderate to severe pain" are both "pain". Where the question's words
#    name some of a class's labels more than others, those are the ones it
#    asked for. A tie (no label named over another) keeps the class whole.
_LABEL_STOPWORDS = frozenset(
    "and the for with without not dose doses patient incl iv im io in no of or to "
    "repeated pump available".split())


_NEGATED_WORDS_RE = re.compile(r"\b(?:no|not|without)\s+[a-z ]+?(?=[),;.—]|$)")


def _label_stems(text: str) -> set:
    """Word stems, without what a "no"/"without" negates: "(no infusion
    pump)" does not name an infusion."""
    low = _NEGATED_WORDS_RE.sub(" ", (text or "").lower())
    return {w[:6] for w in re.findall(r"[a-z]+", low)
            if len(w) >= 3 and w not in _LABEL_STOPWORDS}


# 3. The form. "Sedation infusion" was served propofol's induction bolus, and
#    "atropine failed, infusion" epinephrine's bradycardia push dose. Where
#    the question asks for an infusion and the drug has a signed infusion for
#    it, a bolus is not accepted; a loading dose is part of an infusion.
_INFUSION_ASKED_RE = re.compile(
    r"\binfusion\b|\bdrips?\b|\bgtt\b|\btitrat\w*|\bper (?:hour|minute)\b|/\s*(?:hr|min)\b"
    r"|(?<!heart )(?<!pulse )(?<!respiratory )(?<!resp )\brate\b")
_NO_INFUSION_RE = re.compile(
    r"\bno (?:infusion|pump|drip)\b|\bwithout (?:an? )?(?:infusion|pump|drip)\b|\bpush[- ]dose\b")


def is_rate_entry(entry: dict) -> bool:
    """A signed entry dosed per unit time (an infusion), not a bolus."""
    units = str((entry.get("dose_range") or {}).get("units") or "")
    parts = [x.strip().lower() for x in units.split("/")]
    return len(parts) >= 2 and parts[-1] in _RATE_TIME_PER_MIN


def _infusion_asked(query: str) -> bool:
    low = (query or "").lower()
    return bool(_INFUSION_ASKED_RE.search(low)) and not _NO_INFUSION_RE.search(low)


def _entry_fits(entry: dict, ctx: Optional["PatientContext"]) -> bool:
    if ctx is None:
        return True
    pops = (entry.get("population") or "").split("|")
    return ("peds" if ctx.is_pediatric else "adult") in pops


def _accepted_indications(drug: str, query: str, stated: set, strong: set,
                          routes: set, ctx: Optional["PatientContext"]) -> Optional[set]:
    """The signed indication labels of `drug` the check accepts for this
    question, or None when the question states nothing the drug is signed for
    (A32: left alone)."""
    signed = drug_contracts.servable_entries().get(drug, [])
    classes = {indication_class(e.get("indication")) for e in signed}
    mine = _drug_stated_classes(stated, classes)
    if not classes & mine:
        return None
    specific = _drug_stated_classes(strong, classes) & classes
    if specific:
        mine = specific
    words = _label_stems(query)
    pool = [e for e in signed if _entry_fits(e, ctx)
            and indication_class(e.get("indication")) in mine
            and (is_rate_entry(e) or not routes or (e.get("route") or "").upper() in routes)]
    accepted = []
    for c in mine:
        in_class = [e for e in pool if indication_class(e.get("indication")) == c]
        scores = [len(_label_stems(e.get("indication")) & words) for e in in_class]
        if scores and max(scores) > min(scores):
            in_class = [e for e, s in zip(in_class, scores) if s == max(scores)]
        accepted += in_class
    if _infusion_asked(query) and any(is_rate_entry(e) for e in accepted):
        accepted = [e for e in accepted if is_rate_entry(e)
                    or "loading" in (e.get("indication") or "").lower()]
    return {(e.get("indication") or "").lower() for e in accepted}


def class_matched(query: str, doses: list) -> list:
    """A32 by class alone: the doses whose class the question states, for
    each drug signed in a stated class (the check before med sweep PR 1)."""
    doses = list(doses or [])
    stated = _check_classes(query)
    if not stated or drug_contracts is None:
        return doses
    signed = drug_contracts.servable_entries()
    kept = []
    for d in doses:
        classes = {indication_class(e.get("indication")) for e in signed.get(d.drug, [])}
        mine = _drug_stated_classes(stated, classes)
        if not (classes & mine and indication_class(d.indication) not in mine):
            kept.append(d)
    return kept


def stated_indication_matched(query: str, doses: list,
                              ctx: Optional["PatientContext"] = None) -> tuple:
    """(kept, other): the doses the check accepts for this question, and the
    doses of the same drugs that are signed for another indication.

    A32 (owner, 2026-10-20): "when the question states an indication, the dose
    check accepts only signed entries for that indication; a dose from another
    indication of the same drug holds, with the hold naming both indications.
    No stated indication keeps today's behaviour." Live: femur-fracture pain
    was served ketamine 40 mg for post-intubation sedation, and a patient in
    shock the epinephrine bradycardia push dose, both SAFE.

    A drug is narrowed only when it has a signed entry in a stated class (a
    rate entry counts: epinephrine's shock entry is an infusion), so a drug
    with nothing signed for what the question says is left alone, as A1b
    leaves a drug with no seizure entry. The builder is not changed: every
    entry is still offered (owner, #165 review); only the check narrows."""
    doses = list(doses or [])
    stated = _check_classes(query)
    if not stated or drug_contracts is None:
        return doses, []
    signed = drug_contracts.servable_entries()
    strong = _strongly_stated_classes(query)
    accepted = {}
    for drug in dict.fromkeys(d.drug for d in doses):
        routes = {(d.route or "").upper() for d in doses if d.drug == drug}
        accepted[drug] = _accepted_indications(drug, query, stated, strong, routes, ctx)
    kept, other = [], []
    for d in doses:
        ok = accepted.get(d.drug)
        labels = {(e.get("indication") or "").lower() for e in signed.get(d.drug, [])}
        if ok is None:
            kept.append(d)
        elif (d.indication or "").lower() in labels:
            (kept if (d.indication or "").lower() in ok else other).append(d)
        else:
            # Not a signed label: the class rule, as before.
            classes = {indication_class(e.get("indication")) for e in signed.get(d.drug, [])}
            mine = _drug_stated_classes(stated, classes)
            (other if indication_class(d.indication) not in mine else kept).append(d)
    return kept, other


def other_indication_issues(response_text: str, other: list, query: str,
                            patient_ctx: Optional["PatientContext"],
                            kept: Optional[list] = None) -> list:
    """A hold line for each dose the answer states that matches only a dose
    signed for another indication (A32): a value also signed for the stated
    one is not judged here (its label is, by indication_label_issues). It
    names both indications and no signed number."""
    if not other:
        return []

    def signed_for_stated(drug, x):
        return any(k.drug.lower() == drug.lower() and abs(x - k.dose_mg) <= k.dose_mg * 0.05 + 1e-9
                   for k in kept or [])
    # The classes the question states by its own words, where it states any
    # (med sweep PR 1): "intubated, post-intubation sedation" is about
    # sedation, not "RSI, sedation".
    named = _strongly_stated_classes(query) & stated_indication_classes(query)
    stated = ", ".join(sorted(named or stated_indication_classes(query)))
    matched = []
    free_text_dose_issues(response_text, other, patient_ctx, query, accepted=matched)
    for vol_s, conc_s, drug_s, mg_s in re.findall(CANONICAL_GIVE_RE, response_text.lower()):
        for d in other:
            if d.drug.lower() in drug_s and abs(float(mg_s) - d.dose_mg) <= d.dose_mg * 0.05 + 1e-9:
                matched.append((d.drug, [float(mg_s)]))
    issues = []
    for drug, values in matched:
        for x in values:
            if signed_for_stated(drug, x):
                continue
            fors = sorted({d.indication for d in other if d.drug.lower() == drug.lower()
                           and abs(x - d.dose_mg) <= d.dose_mg * 0.05 + 1e-9})
            if fors:
                issues.append(f"The answer gave {drug} at the signed dose for "
                              f"{'; '.join(fors)}, but this question is about {stated}: "
                              f"a dose for another indication is not this patient's. "
                              f"Ask for {drug} for {stated} by name to get what is signed for it.")
    return list(dict.fromkeys(issues))


REFRACTORY_SEIZURE_OPTION = "refractory seizure (benzodiazepine already given)"


def _option_word(cls: str, word: str, offered) -> str:
    """The option as offered (owner, 2026-11-19): a drug signed for seizure only
    as refractory to benzodiazepines (ketamine) offers "refractory seizure
    (benzodiazepine already given)". That answer reaches its signed entry
    through the seizure card's second line; plain "seizure" is the card's
    benzodiazepine first line."""
    if cls == "seizure":
        mine = [d.indication.lower() for d in offered if indication_class(d.indication) == cls]
        if mine and all(i.startswith("refractory seizure") for i in mine):
            return REFRACTORY_SEIZURE_OPTION
    return word


def single_unstated_indication(history: str, ctx: PatientContext) -> Optional[tuple]:
    """(drug, indication) when the request states no indication for a drug it
    names and the drug's offered doses carry exactly one indication, so no
    indication question is asked; None otherwise."""
    if drug_contracts is None:
        return None
    low = history.lower()
    stated = stated_indication_classes(history)
    signed = drug_contracts.servable_entries()
    offers = build_allowed_doses(history, ctx)
    for drug in drug_contracts.resolve_drugs(low):
        if stated & {indication_class(e["indication"]) for e in signed.get(drug, [])}:
            continue
        indications = list(dict.fromkeys(d.indication for d in offers if d.drug == drug))
        if len(indications) == 1:
            return drug, indications[0]
    return None


def state_single_indication(text: str, drug: str, indication: str) -> str:
    """Owner, 2026-11-19: "If the indication question is skipped, the answer must
    state the indication, same rule as the route line." Unchanged if no line
    names the drug or a line naming it already gives an indication."""
    lines = text.split("\n")
    naming = [i for i, l in enumerate(lines) if drug in l.lower()]
    if not naming or any("indication" in lines[i].lower() or indication.lower() in lines[i].lower()
                         for i in naming):
        return text
    first = naming[0]
    bullet = "- " if lines[first].lstrip().startswith("- ") else ""
    lines.insert(first + 1, f"{bullet}Indication: {indication} (the only signed indication for "
                            f"{drug} in this set; none was stated).")
    return "\n".join(lines)


def which_indication_question(history: str, ctx: PatientContext) -> Optional[str]:
    """The question to ask when a named drug would be offered in more than one
    class and the history states none of them; None otherwise."""
    if drug_contracts is None:
        return None
    low = history.lower()
    # Not a dose request: "the concentration, not a dose".
    if re.search(r"\bnot (?:a |the )?dose\b", low):
        return None
    stated = stated_indication_classes(history)
    offers = build_allowed_doses(history, ctx)
    signed = drug_contracts.servable_entries()
    for drug in drug_contracts.resolve_drugs(low):
        # "norepinephrine, not epinephrine" names the drug to rule it out.
        if re.search(rf"\b(?:not|no)\s+{re.escape(drug)}\b", low):
            continue
        # A class the drug is signed for is stated, even where that entry is
        # not offered as a dose ("epinephrine infusion rate for refractory
        # shock"): the question is not unclear about the indication.
        if stated & {indication_class(e["indication"]) for e in signed.get(drug, [])}:
            continue
        mine = [d for d in offers if d.drug == drug]
        # A stated route counts only the entries on it, where there are any.
        on_route = [d for d in mine if d.route == ctx.route_preference
                    or (ctx.route_preference == "IV" and d.route == "IO")]
        classes = {indication_class(d.indication) for d in (on_route or mine)}
        if len(classes) > 1:
            words = [_option_word(name, w, on_route or mine)
                     for name, w, _l, _c in INDICATION_CLASSES if name in classes]
            return (f"{INDICATION_QUESTION_PREFIX}{drug} — "
                    f"{', '.join(words[:-1])} or {words[-1]}?")
    return None


def _contract_source(name: str, entry: dict) -> str:
    """The provenance string that travels with a contract dose.

    An owner-declared dose gets a `:owner_declared` suffix on top of the
    human-readable banner in the cautions. Two channels for one fact on
    purpose: the banner is what a medic reads, the suffix is what the audit
    log, the transcript and any downstream consumer can match on without
    parsing prose.
    """
    tail = ":owner_declared" if (drug_contracts is not None
                                 and drug_contracts.is_owner_declared(entry)) else ""
    return (f"drug_contract:{name}:{entry['indication']}:"
            f"{entry['route']}:v{entry.get('version')}{tail}")


def _contract_rsi_entries(query: str, ctx: PatientContext) -> list:
    """The (name, entry) pairs the RSI bundle would serve — role selection only.

    Split out from _contract_rsi_candidates() so that "why this dose?" explains
    the entries the bundle ACTUALLY chose rather than every entry that matched
    the indication. The role rulings below pick one induction agent, one
    paralytic and one sedation shape; a provenance answer that listed both
    paralytics would be describing a bundle nobody was given.
    """
    if drug_contracts is None:
        return []
    q = query.lower()
    age = ctx.age_years
    pick = lambda pats: drug_contracts.signed_entries_by_indication(
        pats, ctx.is_pediatric, age)

    # ONE ENTRY PER ROLE. signed_entries_by_indication() matches on substring,
    # so "RSI induction" also returns the "— haemodynamically unstable / in
    # extremis" entry and "ongoing sedation" returns midazolam's next to
    # ketamine's. Returning all of them put two induction doses in one
    # intubation — the same failure as two paralytics, which the block below
    # already guards. The selectors are the owner's rulings, not new policy.
    chosen = []

    # RULING 1 — two situations, not two opinions: standard induction is
    # 2 mg/kg, and the reduced 1 mg/kg entry is for the haemodynamically
    # unstable patient. has_hypotension_or_shock() reads both shock language
    # and BP values, and is the same predicate the rest of the pipeline uses.
    # `or induction` is the paediatric case: no approved source states a
    # reduced paediatric induction, so there is no extremis entry to pick and
    # the standard one stands rather than the role going empty.
    induction = pick(RSI_INDUCTION_INDICATIONS)
    unstable = has_hypotension_or_shock(q)
    ranked = [x for x in induction
              if ("extremis" in (x[1].get("indication") or "").lower()) == unstable]
    chosen += (ranked or induction)[:1]

    # RULING 7 — an equipment split, not a dose dispute. The repeated-bolus
    # shape is the owner's preferred one where there is no pump, and no pump is
    # the field default, so a query that says nothing about equipment gets the
    # bolus. Each entry's cautions name the other shape, which is what makes
    # serving one of them safe.
    #
    # OWNER RULING 2026-08-25: this slot is KETAMINE. Ruling 7 is written about
    # ketamine's two shapes and the legacy bundle sedated with ketamine;
    # midazolam matched only because it shares the "ongoing sedation" wording,
    # and a bundle that gave ketamine AND midazolam would be two sedatives for
    # one tube. Midazolam stays reachable when a query names it.
    sedation = [x for x in pick(RSI_SEDATION_INDICATIONS) if x[0] == "ketamine"]
    has_pump = "pump" in q and not any(
        x in q for x in ["no pump", "no infusion pump", "without a pump",
                         "without pump", "don't have a pump", "dont have a pump"])
    ranked = [x for x in sedation
              if ("infusion pump available" in (x[1].get("indication") or "").lower())
              == has_pump]
    chosen += (ranked or sedation)[:1]

    paralytics = pick(RSI_PARALYTIC_INDICATIONS)
    wants_succ = (_has_any_word(q, ["sux", "succs"]) or "succinylcholine" in q) \
        and not succinylcholine_contraindicated(q)
    preferred = "succinylcholine" if wants_succ else "rocuronium"
    # Only the PREFERRED paralytic. Falling back to the other one would mean a
    # query that never mentioned succinylcholine gets succinylcholine because
    # that is what happened to be signed — and succinylcholine has
    # contraindications rocuronium does not. An unfilled role falls through to
    # the legacy calculator for the preferred drug instead.
    chosen += [(n, e) for n, e in paralytics if n == preferred][:1]

    # Med sweep PR 2 (owner, 2026-10-30): the paediatric bundle carries the
    # signed atropine pre-dose (JTS ID39 p.28). Who gets it is the entry's
    # own caution, printed with it. Live, atropine[5] got the bundle with
    # "Ask for atropine by name for the dose" and no atropine.
    if ctx.is_pediatric:
        chosen += [(n, e) for n, e in pick(RSI_PREDOSE_INDICATIONS) if n == "atropine"][:1]
    return chosen


def _contract_rsi_candidates(query: str, ctx: PatientContext) -> List[DoseCandidate]:
    """The signed RSI bundle, looked up by INDICATION rather than by name.

    Mirrors the legacy bundle's shape — induction, one paralytic, post-tube
    sedation — because that is the clinical unit, and serving two paralytics
    because both are signed would be a worse failure than serving none.
    """
    if drug_contracts is None or ctx.dosing_weight_kg is None:
        return []

    out = []
    for name, entry in _contract_rsi_entries(query, ctx):
        r = drug_contracts.resolve_dose(entry, ctx.dosing_weight_kg)
        if r["dose_mg"] is None:
            continue
        out.append(DoseCandidate(
            drug=name, indication=entry["indication"], route=entry["route"],
            dose_mg=round(r["dose_mg"], 4), display_value=r["display_value"],
            display_units=r["display_units"],
            source=_contract_source(name, entry),
            cautions=list(drug_contracts.serve_cautions(entry)),
            contraindications=list(drug_contracts.serve_contraindications(entry)),
            dilution=drug_contracts.push_dilution(entry),
            entry_vial=drug_contracts.kit_vial(entry),
            warning="; ".join(drug_contracts.serve_cautions(entry)) or None))
    return out


ANALGESIA_INDICATIONS = ("moderate to severe pain",)
# A35 (owner, 2026-10-22): the adult bank's IM pain entry is "breakthrough
# pain — IM/IN (prolonged field care)", 0.5-1.0 mg/kg, max single 100 mg (JTS
# ID91 p.33). An IM request falls back to it after "moderate to severe pain"
# (the paediatric IM entry); it is never the dissociative-sedation entry.
IM_ANALGESIA_INDICATIONS = ("breakthrough pain — im/in",)
# Med sweep 2026-10-30 (owner, PR 1): "background pain" / "prolonged field
# care pain" resolves to the PFC low-dose entry, 0.1-0.2 mg/kg (JTS ID91), not
# the acute 0.25 mg/kg. Live: "prolonged field care, ongoing background pain,
# ketamine IV" was served 20 mg at 80 kg; signed is 8-16 mg. Where the route
# has no PFC entry for the patient the card holds, as for any unsigned route:
# the acute dose is not what was asked for.
BACKGROUND_ANALGESIA_INDICATIONS = ("background pain",)
_BACKGROUND_PAIN_RE = re.compile(
    r"\bbackground pain\b|\b(?:prolonged field care|pfc)\b(?=[^.]*\b(?:pain|analges\w*)\b)"
    r"|\b(?:pain|analges\w*)\b[^.]*\b(?:prolonged field care|pfc)\b")


def is_background_pain_request(text: str) -> bool:
    return bool(_BACKGROUND_PAIN_RE.search((text or "").lower()))


def _contract_analgesia_candidate(ctx: PatientContext,
                                  background: bool = False) -> Optional[DoseCandidate]:
    """The signed ketamine ANALGESIA entry for this patient's route, or None.

    Scoped hard, twice over, because both of the entries next door would be a
    different drug dose served under the word "pain":

      INDICATION — "moderate to severe pain / analgesia" only. The bank also
      holds "background pain — low-dose analgesia (prolonged field care)" at
      0.1-0.2 mg/kg, which is a different clinical situation (a casualty held
      for hours, titrated low) and not what a medic asking for pain control on
      a fracture is asking for.

      ROUTE — the entry's route must be the route the medic has. The bank's
      only signed IM ketamine entries are "agitated or violent patient —
      dissociative sedation" at 3-4 mg/kg. That is TWELVE TO SIXTEEN TIMES the
      IV analgesia dose, for sedating a combative patient, and matching it to
      a pain request because both say "ketamine" and "IM" is precisely the
      substitution this whole layer exists to prevent. Owner instruction,
      2026-08-25: it must not stand in for analgesia.

    IM also takes "breakthrough pain — IM/IN" (A35), after "moderate to
    severe pain": the adult bank's only IM pain entry.

    `background` (med sweep PR 1): the question asked for background or
    prolonged-field-care pain. IV takes "background pain — low-dose
    analgesia (prolonged field care)" only; IM takes "breakthrough pain —
    IM/IN (prolonged field care)" only. Never the acute entry.

    Returns None when nothing is signed for that route, and the card holds.
    The legacy calculators that used to backfill it (0.3 mg/kg IV, 2 mg/kg
    IM, no signed entry behind either) were removed by A35.
    """
    if drug_contracts is None or ctx.dosing_weight_kg is None:
        return None
    route = ctx.route_preference
    if route not in ("IV", "IM", "IN"):
        return None

    # IN (med sweep PR 3) as IM: "breakthrough pain — IM/IN (prolonged field
    # care)" is the bank's only IN ketamine pain entry.
    if background:
        lookups = [IM_ANALGESIA_INDICATIONS if route in ("IM", "IN") else BACKGROUND_ANALGESIA_INDICATIONS]
    else:
        lookups = [ANALGESIA_INDICATIONS] + ([IM_ANALGESIA_INDICATIONS] if route in ("IM", "IN") else [])
    candidates = [(n, e) for patterns in lookups
                  for n, e in drug_contracts.signed_entries_by_indication(
                      patterns, ctx.is_pediatric, ctx.age_years)]
    for name, entry in candidates:
        if name != "ketamine" or entry.get("route") != route:
            continue
        r = drug_contracts.resolve_dose(entry, ctx.dosing_weight_kg)
        if r["dose_mg"] is None:
            continue
        return DoseCandidate(
            drug=name, indication=entry["indication"], route=entry["route"],
            dose_mg=round(r["dose_mg"], 4), display_value=r["display_value"],
            display_units=r["display_units"],
            source=_contract_source(name, entry),
            cautions=list(drug_contracts.serve_cautions(entry)),
            contraindications=list(drug_contracts.serve_contraindications(entry)),
            dilution=drug_contracts.push_dilution(entry),
            entry_vial=drug_contracts.kit_vial(entry),
            warning="; ".join(drug_contracts.serve_cautions(entry)) or None)
    return None


def _contract_dose_candidates(query: str, ctx: PatientContext) -> List[DoseCandidate]:
    """DoseCandidates from SIGNED drug_contracts.json entries only.

    Every value here has already passed drug_contracts.entry_is_servable(), so
    this function does arithmetic and nothing else — it makes no clinical
    decision and it never falls back. A signed entry that cannot be turned into
    a syringe volume is skipped rather than served: a mg with no mL is a number
    the medic has to convert under load, which is the error this whole contract
    layer exists to remove.

    With no weight, only fixed-dose entries can resolve: resolve_dose() returns
    no dose for a per-kg entry without one, and that entry is skipped below.
    Whether a weightless patient reaches this at all is build_allowed_doses's
    decision (adults only).
    """
    if drug_contracts is None:
        return []

    w = ctx.dosing_weight_kg
    out = []
    for name, entry in drug_contracts.signed_entries_for(
            query, route=None, is_pediatric=ctx.is_pediatric,
            age_years=ctx.age_years):
        d = _contract_candidate(name, entry, w)
        if d is not None:
            out.append(d)
    return out


def _contract_candidate(name: str, entry: dict, w: Optional[float]) -> Optional[DoseCandidate]:
    """One signed entry as a DoseCandidate, or None when it resolves to no bolus.

    Shared by the drug-named lookup and the indication-only lookup, so a dose
    is built the same way whichever question reached it.
    """
    # Units are resolved by drug_contracts, which converts explicitly and
    # FAILS CLOSED on anything it does not recognise. This loop used to do
    # `base * w if per_kg else base` and call the answer milligrams
    # whatever the entry said, so "25 g" became 25 mg and "10 mcg" became
    # 10 mg. Nothing downstream could catch it: the volume audit checks a
    # volume against the STATED milligrams, and a wrongly-parsed dose that
    # is internally consistent passes.
    resolved = drug_contracts.resolve_dose(entry, w)
    if resolved["dose_mg"] is None:
        # A rate, or a unit we refuse to guess at. Either way it is not a
        # bolus and must not become a volume.
        return None

    # A floored dose leads its own cautions. The entry's static cautions
    # may also name the minimum, but they say it in the abstract; this one
    # says it happened, to this patient, to the number on the screen.
    cautions = list(drug_contracts.serve_cautions(entry))
    if resolved.get("floor_applied"):
        cautions.insert(0, resolved["floor_note"])

    return DoseCandidate(
        drug=name, indication=entry["indication"], route=entry["route"],
        dose_mg=round(resolved["dose_mg"], 4),
        display_value=resolved["display_value"],
        display_units=resolved["display_units"],
        source=_contract_source(name, entry),
        cautions=cautions,
        contraindications=list(drug_contracts.serve_contraindications(entry)),
        dilution=drug_contracts.push_dilution(entry),
        entry_vial=drug_contracts.kit_vial(entry),
        warning="; ".join(cautions) or None,
        escalation_mg=drug_contracts.escalation_steps_mg(entry, resolved["dose_mg"], w),
    )


# A question that names an injury or an indication but no drug (owner,
# 2026-10-14; the v1.1 finding from #97). The builder looks doses up by drug
# name, so "severe pain from a closed femur fracture, what can I give" got an
# empty ALLOWED_DOSES, the generator wrote a ketamine dose of its own, and the
# check held it although ketamine analgesia is signed. Each row maps what the
# CURRENT turn says to the indication labels of signed entries; only signed
# entries come back, and the check is unchanged.
#
# An offer is close to an instruction (the generator must copy a GIVE line
# when ALLOWED_DOSES is present), so every row is narrow and each exclusion is
# a case the replay showed:
# - pain: "pain" or "analgesia", not "fracture" alone ("antibiotic dose for the
#   open femur fracture", "how do I bind it"); not chest, abdominal or
#   epigastric pain, which are presentations, not injuries; not when the turn
#   asks for an antibiotic.
# - arrest: asystole, cardiac arrest, PEA, VF; not post-arrest or ROSC (a
#   patient with a pulse), and "pulseless" alone is not a cue (a limb).
INDICATION_ONLY_LOOKUPS = (
    (re.compile(r"\b(?:pain|painful|analgesi\w*)\b"),
     re.compile(r"\b(?:chest|abdominal|abdomen|belly|stomach|epigastric)\s+pain\b|\bantibiotic"),
     ("pain",)),
    (re.compile(r"\b(?:asystol\w*|cardiac arrest|pea arrest|pulseless electrical activity"
                r"|ventricular fibrillation|v-?fib)\b"),
     re.compile(r"\bpost[- ]?(?:cardiac[- ])?arrest|\brosc\b|return of spontaneous|resuscitated"),
     ("cardiac arrest",)),
)


def _names_a_proposed_alias(q: str) -> bool:
    """A drug the bank only PROPOSES as an alias ("keta mean") was probably
    named: it is not the indication-only case, so nothing is offered for it."""
    for drug in (drug_contracts.DRUGS or {}).values():
        for a in drug.get("proposed_aliases") or []:
            if re.search(rf"\b{re.escape(a.lower())}\b", q):
                return True
    return False


def indication_only_patterns(query: str, current_query: Optional[str] = None) -> list:
    """The signed-indication patterns a drugless question selects, or [].

    Read from the current turn: an earlier turn's "pain" is not this turn's
    question ("he is bleeding out from a leg wound" after a pain question).
    No drug may be named anywhere in the history, as for the drug lookup.
    """
    if drug_contracts is None or drug_contracts.resolve_drugs(query):
        return []
    q = (current_query if current_query is not None else query or "").lower()
    if drug_contracts.resolve_drugs(q) or _names_a_proposed_alias(q):
        return []
    return [p for cue, unless, pats in INDICATION_ONLY_LOOKUPS
            if cue.search(q) and not unless.search(q) for p in pats]


# Pain severity is the clinician's to declare (owner, #164 review, 2026-10-15).
# With #163 signed, acetaminophen ("mild to moderate pain") matched "severe
# pain" too: the pain row read no severity. Severity is a judgment call, so it
# is never inferred (not from vitals, not from "screaming"): a drugless pain
# question that declares none is asked, with each choice's criteria on its
# own line and what that choice selects. The choice selects the dose set.
# Doctrine: docs/DESIGN_PRINCIPLES.md.
PAIN_SEVERITY_QUESTION_PREFIX = "Pain severity?"
PAIN_SEVERITIES = (
    ("mild", "NRS 1–3: noticeable, does not limit movement or rest"),
    ("moderate", "NRS 4–6: limits movement or rest, can still cooperate"),
    ("severe", "NRS 7–10: cannot move the injured part, pain dominates"),
)
_SEVERITY_WORD = r"(mild|moderate|severe)"
_SEVERITY_RANGE = rf"{_SEVERITY_WORD}(?:\s*(?:to|-|–|/|or)\s*{_SEVERITY_WORD})?"
_DECLARED_SEVERITY_RES = (
    re.compile(rf"\b{_SEVERITY_RANGE}\s+(?:\w+\s+){{0,2}}?pain\b"),        # "severe femur pain"
    re.compile(rf"\bpain(?:\s+severity)?\s*(?:is\s+|:\s*|of\s+)?{_SEVERITY_RANGE}\b"),
)
_PAIN_SCORE_RES = (
    re.compile(r"\bpain\b[^.,;]{0,15}?\b(10|[0-9])\s*/\s*10\b"),
    re.compile(r"\b(10|[0-9])\s*/\s*10\s+(?:\w+\s+)?pain\b"),
)
SEVERITY_ANSWER_RE = re.compile(
    r"^\W*(?:(?:it'?s|its|pain is|he'?s|she'?s|they'?re)\s+)?(mild|moderate|severe)(?:\s+pain)?\W*$")


def _score_severity(score: int) -> Optional[str]:
    if score <= 0:
        return None
    return "mild" if score <= 3 else "moderate" if score <= 6 else "severe"


def declared_pain_severity(text: str) -> Optional[frozenset]:
    """The severities the medic declared, latest declaration wins, or None.

    A word ("severe pain", "pain is mild", "moderate to severe pain") or a
    stated score ("pain 8/10", read by the same NRS bands the question shows).
    A range declares both ends. Nothing else counts: no vital, no adjective.
    """
    t = (text or "").lower()
    found = []
    for rx in _DECLARED_SEVERITY_RES:
        for m in rx.finditer(t):
            found.append((m.start(), frozenset(g for g in m.groups() if g)))
    for rx in _PAIN_SCORE_RES:
        for m in rx.finditer(t):
            level = _score_severity(int(m.group(1)))
            if level:
                found.append((m.start(), frozenset({level})))
    return max(found, key=lambda f: f[0])[1] if found else None


def entry_pain_severities(indication: str) -> frozenset:
    """The severities a signed pain entry serves, read from its label.

    "mild to moderate" and "moderate to severe" say so. A label that states
    none ("acute pain", "breakthrough pain", "background pain") is served at
    moderate and severe: an opioid or ketamine is not volunteered for pain
    the medic called mild. Owner to confirm (#164 review).
    """
    label = (indication or "").lower()
    if "mild to moderate" in label:
        return frozenset({"mild", "moderate"})
    return frozenset({"moderate", "severe"})


def severity_cue_query(query: str, conversation_history: Optional[list]) -> str:
    """The turn the indication cue is read from.

    A bare answer to the severity question ("severe") carries no "pain"; it is
    read with the question it answers, so the answer selects the set.
    """
    last = (conversation_history or [{}])[-1] or {}
    if (SEVERITY_ANSWER_RE.match((query or "").lower().strip())
            and (last.get("response") or "").startswith(PAIN_SEVERITY_QUESTION_PREFIX)):
        level = SEVERITY_ANSWER_RE.match(query.lower().strip()).group(1)
        return f"{last.get('query') or ''}. Pain severity: {level}"
    # A bare weight answering the weight question is read with the request it
    # answers, as a severity answer is (owner, 2026-11-19: every option leads to
    # a dose, a question, or says no dose): "20 kg" after "6 year old, pain, what
    # can I give" asks the severity, not the generator with nothing offered.
    if (query_is_weight_answer(query)
            and ((last.get("response") or "").startswith("Need weight in kg")
                 or (last.get("response") or "").startswith(WEIGHT_CONFIRM_ASK))):
        return f"{last.get('query') or ''}. Weight: {query.strip()}"
    return query


def _signed_for_asked(entry: dict, patterns) -> bool:
    """Owner, 2026-11-19: "A question may only offer a drug whose signed indication
    matches the one being asked about." The indication lookup matches text, so
    "pain" found EMS aspirin's "STEMI, suspected ACS, cardiac chest pain". An entry
    that names its indication class is offered for pain only when that class is a
    pain class; the PFC entries name none, and their indications are pain itself."""
    cls = (entry.get("indication_class") or "").lower()
    return not ("pain" in patterns and cls and "pain" not in cls)


def _pain_entries_by_severity(ctx: PatientContext) -> dict:
    """{severity: ([drugs offered], {drug withheld: [triggers]}, [drugs that
    need a weight])} for this patient: what the builder would really offer."""
    flags = {"ams_stated": ctx.ams_stated}
    out = {}
    for level, _criteria in PAIN_SEVERITIES:
        offered, withheld, unweighed = [], {}, []
        for name, entry in drug_contracts.signed_entries_by_indication(
                ("pain",), ctx.is_pediatric, ctx.age_years):
            if not _signed_for_asked(entry, ("pain",)):
                continue
            if level not in entry_pain_severities(entry["indication"]):
                continue
            why = vitals_mod.armed_triggers(name, ctx.vitals, flags)
            if why:
                withheld.setdefault(name, why)
            elif (_contract_candidate(name, entry, ctx.dosing_weight_kg) is None
                  or not (ctx.adult_established or ctx.is_pediatric)):
                # A per-kg entry with no weight resolves to nothing, and with no
                # age nothing builds at all (build_allowed_doses): a weight
                # answers both. A child is established as a child, so with a
                # weight known the entry is offered, not "needs a weight"
                # (owner, 2026-11-19).
                unweighed.append(name)
            elif name not in offered:
                offered.append(name)
        out[level] = (offered, {n: w for n, w in withheld.items() if n not in offered},
                      [n for n in dict.fromkeys(unweighed) if n not in offered and n not in withheld])
    return out


def pain_severity_question(ctx: PatientContext) -> Optional[str]:
    """Mild / moderate / severe, one line each: the criteria, then what the
    choice selects for this patient and, where the vitals keep a drug back,
    the trigger that does. None when the choice would change nothing."""
    if drug_contracts is None:
        return None
    sets = _pain_entries_by_severity(ctx)
    if len({tuple(sorted(o + u)) for o, _w, u in sets.values()}) < 2:
        return None
    lines = [f"{PAIN_SEVERITY_QUESTION_PREFIX} Choose one; it selects the dose set:"]
    for level, criteria in PAIN_SEVERITIES:
        offered, withheld, unweighed = sets[level]
        what = (", ".join(offered) + " dosing") if offered else "no dose offered"
        line = f"- {level} ({criteria}) → {what}"
        if withheld:
            triggers = sorted({t for w in withheld.values() for t in w})
            line += f" ({', '.join(withheld)} not offered: {'; '.join(triggers)})"
        if unweighed:
            line += f" ({', '.join(unweighed)} {'needs' if len(unweighed) == 1 else 'need'} a weight)"
        lines.append(line)
    return "\n".join(lines)


def _pain_severity_unanswered(history: str, current_query: Optional[str]) -> bool:
    """A drugless pain question with no declared severity."""
    cue = current_query if current_query is not None else history
    return ("pain" in indication_only_patterns(history, cue)
            and declared_pain_severity(f"{history} {cue}") is None)


SEVERITY_ADVISORY_HEADING = "\n\nℹ️ **SEVERITY ADVISORY**\n"
ADULT_RESPIRATORY_DEPRESSION_RR = 8      # inclusive; adults only (owner, #164 review)


def severity_advisory(history: str, current_query: Optional[str],
                      ctx: PatientContext) -> Optional[str]:
    """A soft note when the vitals grossly contradict the declared severity.

    Owner's case: "mild" with RR <= 8. It never blocks, never changes the
    verdict and never changes the dose set: severity is the clinician's call.
    Adults only. Paediatric RR thresholds must come from an age-banded table,
    never this constant, and there is none yet, so a child gets no advisory.
    """
    if ctx.is_pediatric:
        return None
    cue = current_query if current_query is not None else history
    if "pain" not in indication_only_patterns(history, cue):
        return None
    if declared_pain_severity(f"{history} {cue}") != frozenset({"mild"}):
        return None
    rr = (ctx.vitals or {}).get("rr")
    if rr is None or rr.canonical > ADULT_RESPIRATORY_DEPRESSION_RR:
        return None
    return (f"- Severity is recorded as mild, but the recorded RR is {rr.value:g}/min "
            f"(RR ≤ {ADULT_RESPIRATORY_DEPRESSION_RR}: respiratory depression). "
            "Reassess; the mild selection stands and nothing is held.")


def _indication_only_candidates(query: str, ctx: PatientContext,
                                current_query: Optional[str] = None) -> List[DoseCandidate]:
    """Signed entries for the indication a drugless question names.

    A drug the recorded vitals raise a caution against (an opioid at RR 8) is
    not offered: a medic who names it still gets it, with the caution, but the
    system does not volunteer it.
    """
    patterns = indication_only_patterns(query, current_query)
    if not patterns:
        return []
    flags = {"ams_stated": ctx.ams_stated}
    cue = current_query if current_query is not None else query
    severity = declared_pain_severity(f"{query} {cue}") if "pain" in patterns else None
    out = []
    for name, entry in drug_contracts.signed_entries_by_indication(
            patterns, ctx.is_pediatric, ctx.age_years):
        if not _signed_for_asked(entry, patterns):
            continue
        if vitals_mod.conflicts(f"give {name}", ctx.vitals, flags=flags):
            continue
        # The declared severity selects the set; undeclared, the pre-gate asks.
        if (severity is not None and "pain" in entry["indication"].lower()
                and not severity & entry_pain_severities(entry["indication"])):
            continue
        d = _contract_candidate(name, entry, ctx.dosing_weight_kg)
        if d is not None:
            out.append(d)
    return out


def _finish_doses(doses: List[DoseCandidate],
                  ctx: PatientContext) -> List[DoseCandidate]:
    """Dedupe by (drug, indication, route), then resolve volumes.

    The dedupe used to live inside the RSI branch only, which was fine while
    that was the one branch where two lookups could reach the same entry. It
    is not fine now: the seizure role is looked up by INDICATION and the same
    entry is looked up again by DRUG NAME whenever the medic names the drug, so
    "active seizure 60kg give lorazepam" listed the identical contract line
    twice. Two identical GIVE lines read as two doses.

    A stated route keeps only the doses on it (owner, 2026-10-21, freeze plan
    item 1): "versed dose IM" was offered every IV midazolam entry beside the
    IM one, and a model that wrote the IV bolus passed the dose check. IV and
    IO are one route for dosing. A drug with nothing signed on the stated
    route is offered nothing, so a dose written for it holds.
    """
    route = ctx.route_preference
    if route != "UNKNOWN":
        same = {"IV", "IO"} if route in ("IV", "IO") else {route}
        doses = [d for d in doses if d.route in same]
    seen, unique = set(), []
    for d in doses:
        k = (d.drug, d.indication, d.route)
        if k not in seen:
            seen.add(k)
            unique.append(d)
    return [resolve_dose_volume(d, ctx) for d in unique]


def build_allowed_doses(query: str, ctx: PatientContext,
                        current_query: Optional[str] = None) -> List[DoseCandidate]:
    """Build route-specific deterministic dose candidates for the current query.

    Two paths, and the split is temporary by design:

      LEGACY   ketamine, rocuronium, succinylcholine, lorazepam still come from
               the hardcoded calculators below. The contract file carries a
               migrated draft of each, unsigned. Behaviour for these four is
               unchanged, byte for byte, until the owner re-signs the migrated
               entries — at which point the calculator for that drug is deleted
               and it joins the contract path.

      CONTRACT every other drug serves from drug_contracts.json, and ONLY from
               a signed entry. Nothing is signed yet, so this path returns
               empty and those drugs land on the existing empty-contract
               fallback exactly as before.

    DRUG NAMING IS WORD-ANCHORED. It used to be substring matching with an
    explicit `'vitamin k' in q` mapped onto ketamine as a dictation-mangling
    alias, so "vitamin K dose for warfarin reversal" built a ketamine contract.
    Vitamin K is a real drug; the alias was eating it. Naming now goes through
    drug_contracts.resolve_drugs(), which is word-anchored and which the alias
    lint forbids from shadowing another contracted drug.
    """
    if ctx.dosing_weight_kg is None:
        # A FIXED dose does not depend on a weight, so an adult asking for one
        # is answered: "naloxone dose" with no weight stated built nothing, and
        # the signed 0.4 mg sat unused while the generator was told
        # "ALLOWED_DOSES: none". Only signed fixed-dose entries can come back —
        # a per-kg entry resolves to nothing without a weight, and the legacy
        # calculators are all per-kg, so they stay behind it.
        #
        # A child still gets nothing without a weight. The paediatric pre-gate
        # asks for one before dosing, and run_deterministic_checks holds any
        # paediatric dose served without it; a fixed paediatric entry is no
        # exception to either.
        #
        # Nor does a patient with no age (owner, #181 review, 2026-10-25): no
        # age read as an adult, so "naloxone dose" built the adult 0.4 mg for
        # a patient nobody had aged. The pre-gate asks ADULT_CONFIRM_ASK.
        if not ctx.adult_established:
            return []
        return _finish_doses(stated_indication_first(query, indication_matched(
            query, _without_contraindicated_sux(query, _contract_dose_candidates(query, ctx)
                                                + _indication_only_candidates(query, ctx, current_query)))), ctx)
    w = ctx.dosing_weight_kg
    q = query.lower()
    doses = []

    named = set(drug_contracts.resolve_drugs(q)) if drug_contracts else set()

    # A drug whose contract the owner has SIGNED serves from the contract, and
    # the legacy calculator for it stops firing.
    #
    # Without this the two paths add together: sign ketamine's JTS 2 mg/kg RSI
    # induction and the response carries BOTH that and the calculator's
    # unsourced 1.5 mg/kg, as two GIVE lines for one drug in one intubation.
    # The design always said the calculator is deleted when its entry is
    # re-signed; making that automatic means it cannot be forgotten in the
    # minutes after a signature, which is exactly when it would be.
    superseded = set()
    if drug_contracts is not None:
        for drug_name in drug_contracts.servable_entries():
            superseded.add(drug_name)

    # "rsi" as a word: "cardioversion" contains it (pacing match, 2026-10-22).
    is_rsi = bool(_RSI_WORD_RE.search(q)) or any(x in q for x in ['intubat', 'rapid sequence'])
    is_seizure = (any(x in q for x in ['seizure', 'seizing'])
                  or bool(_SEIZURE_STATUS_RE.search(q))
                  or is_active_seizure_query(q))
    # 'benzo' is a CLASS word, not a lorazepam alias, and it is preserved here
    # only because removing it would change current behaviour — which this
    # migration is not allowed to do. It is on the worksheet for the owner:
    # once midazolam has a signed contract, "benzo" pointing at exactly one
    # benzodiazepine is its own collision waiting to happen.
    has_loraz = ('lorazepam' in named or _has_word(q, 'benzo')) \
        and 'lorazepam' not in superseded

    if is_rsi:
        # RSI is a BUNDLE — induction, one paralytic, post-tube sedation — so
        # it is assembled by ROLE rather than by drug, from the signed
        # contract. A role with no signed entry is left empty (A35: the legacy
        # calculators that backfilled it are gone).
        contract = _contract_rsi_candidates(query, ctx)
        doses.extend(contract)
        # The bundle is filled by role; only the drug-named extras are held to
        # the query's indication (A1b). A seizing patient being intubated
        # still gets the bundle's sedation slot.
        doses.extend(indication_matched(query, _contract_dose_candidates(query, ctx)))
        return _finish_doses(_without_contraindicated_sux(query, doses), ctx)

    # SEIZURE IS A ROLE, filled the way the RSI bundle's roles are filled.
    #
    # This branch used to read `if has_loraz or is_seizure`. has_loraz carries
    # the supersede check; `or is_seizure` did not, so any query with the word
    # "seizure" in it appended the legacy calculator whether or not lorazepam
    # had a signed contract — the calculator and the contract entry both, for
    # one seizure. That is the two-paralytics failure with different drugs, and
    # it was invisible only because 0.1 mg/kg capped at 4 mg is what both of
    # them happen to say today. The first time the owner re-signs that entry at
    # a different number, it stops being invisible.
    #
    # A seizure query names no drug — "she's seizing, 60kg" is the whole
    # request — so a drug-named lookup finds nothing and suppressing the
    # calculator alone would have left the response with no anticonvulsant at
    # all. Same problem the RSI bundle had, same solution: look the role up by
    # INDICATION, and let the calculator backfill only if the bank is silent.
    if has_loraz or is_seizure:
        seizure = [(n, e) for n, e in drug_contracts.signed_entries_by_indication(
            SEIZURE_INDICATIONS, ctx.is_pediatric, ctx.age_years)] \
            if drug_contracts is not None else []
        # ONE anticonvulsant. Lorazepam and midazolam are both signed for
        # active seizure, and serving both is two benzodiazepines for one
        # patient. Lorazepam is first-line unless the query names midazolam —
        # which is not new policy: build_allowed_actions and the seizure card
        # both already say "lorazepam is first-line", and the legacy calculator
        # this replaces was lorazepam. Owner: this is the seizure equivalent of
        # the 2026-08-25 ruling that the RSI sedation slot is ketamine, applied
        # by extension rather than by a ruling of its own.
        named = set(drug_contracts.resolve_drugs(q)) if drug_contracts else set()
        preferred = "midazolam" if "midazolam" in named else "lorazepam"
        # A38 (owner, 2026-10-22): choose among the entries on the AVAILABLE
        # route. Choosing first let the route filter (A34) drop the only
        # choice: a seizing child with no IV got no dose beside a signed
        # paediatric IM midazolam entry. IV and IO are one route; no route
        # stated, every route.
        route = ctx.route_preference
        if route != "UNKNOWN":
            same = {"IV", "IO"} if route in ("IV", "IO") else {route}
            seizure = [x for x in seizure if x[1].get("route") in same]
        chosen = [x for x in seizure if x[0] == preferred][:1] or seizure[:1]

        for name, entry in chosen:
            r = drug_contracts.resolve_dose(entry, w)
            if r["dose_mg"] is None:
                continue
            doses.append(DoseCandidate(
                drug=name, indication=entry["indication"], route=entry["route"],
                dose_mg=round(r["dose_mg"], 4), display_value=r["display_value"],
                display_units=r["display_units"],
                source=_contract_source(name, entry),
                cautions=list(drug_contracts.serve_cautions(entry)),
                contraindications=list(drug_contracts.serve_contraindications(entry)),
                dilution=drug_contracts.push_dilution(entry),
                entry_vial=drug_contracts.kit_vial(entry),
                warning="; ".join(drug_contracts.serve_cautions(entry)) or None))

    doses.extend(_contract_dose_candidates(query, ctx))
    doses.extend(_indication_only_candidates(query, ctx, current_query))
    return _finish_doses(stated_indication_first(query, indication_matched(
        query, _without_contraindicated_sux(query, doses))), ctx)


CONFIRM_CONCENTRATION_LINE = "confirm concentration to compute volume"


# Owner, 2026-10-24 (live log, finding 2): "a millilitre is served only from
# a confirmed concentration. Until confirmed, mg only, with the vial question;
# no mL anywhere in the answer." A volume is a number with mL (mL/kg too); a
# concentration or the vial's own label ("50 mg/mL", "500 mg / 10 mL vial")
# is not one.
_ML_VOLUME_RE = re.compile(r"\b\d+(?:\.\d+)?\s*m\s*l\b", re.IGNORECASE)
VOLUMES_AFTER_VIAL_LINE = "Volumes and any dilution: given once the vial is confirmed."


def states_ml_volume(text: str) -> bool:
    return _ML_VOLUME_RE.search(
        _CONCENTRATION_PHRASE_RE.sub(" ", (text or "").lower())) is not None


def vial_unconfirmed(drug: str, ctx: Optional[PatientContext],
                     pinned: Optional[float] = None) -> bool:
    """The kit asks which vial for this drug and this patient has not said."""
    if drug_concentrations is None:
        return False
    confirmed = dict(ctx.confirmed_concentrations) if ctx else {}
    status, _c, _p = drug_concentrations.resolve(drug, confirmed, pinned)
    return status == drug_concentrations.NEEDS_CONFIRMATION


def resolve_dose_volume(d: DoseCandidate,
                        ctx: Optional[PatientContext] = None) -> DoseCandidate:
    """Fill volume_ml/concentration_mg_ml from the confirmed concentration.

    The ONLY place a millilitre is derived in this system. Returns the
    candidate unchanged — volume still None — when the kit has not declared a
    signed concentration for this drug, or has declared more than one and the
    medic has not said which vial they are holding.
    """
    if drug_concentrations is None or d.entry_vial == "none":
        return d
    pinned = d.entry_vial if isinstance(d.entry_vial, (int, float)) and not isinstance(d.entry_vial, bool) else None
    confirmed = dict(ctx.confirmed_concentrations) if ctx else {}
    vol, conc = drug_concentrations.volume_ml(d.drug, d.dose_mg, confirmed, pinned)
    if vol is None:
        # A concentration may be known and the volume still refused — a dose
        # below what a syringe can draw, or above what a push can be. The
        # reason rides along so the GIVE line can say which.
        why = drug_concentrations.volume_refusal(d.drug, d.dose_mg, confirmed,
                                                 dilution=d.dilution, pinned=pinned)
        if vial_unconfirmed(d.drug, ctx, pinned):
            # The entry's own dilution and mL lines wait for the vial too: on
            # the card and in what the generator is offered.
            kept = [c for c in d.cautions if not states_ml_volume(c)]
            if len(kept) != len(d.cautions):
                kept.append(VOLUMES_AFTER_VIAL_LINE)
                d = dc_replace(d, cautions=kept, warning="; ".join(kept) or None)
        return dc_replace(d, volume_refusal=why) if why else d
    kit_vial = d.drug not in confirmed
    dil = drug_concentrations._dilution_for(d.dilution, conc)
    if dil and vol < DILUTE_BELOW_ML:
        dil_conc = float(dil["concentration_mg_ml"])
        true_vol = d.dose_mg / dil_conc
        if drug_concentrations.drawable(true_vol)[0]:
            return dc_replace(
                d, volume_ml=round(true_vol, drug_concentrations.draw_precision(true_vol)),
                concentration_mg_ml=dil_conc, kit_vial=kit_vial, dilute_from=dil)
    return dc_replace(d, volume_ml=vol, concentration_mg_ml=conc, kit_vial=kit_vial)


# K3 (owner, 2026-10-28): "for a kit-vial volume under 0.5 mL, the answer
# gives the signed dilution (ketamine 5 mg/mL: 1 mL of 50 mg/mL in 9 mL NS)
# and the volume from the diluted strength." Only where the dose entry
# declares a push_dilution made from that vial; a dose with none keeps its
# vial volume. #195 rulings (owner, 2026-10-28): the adult IV analgesia
# entries declare the same 5 mg/mL dilution, and a vial the medic states
# is diluted too when it is the one the recipe is made from.
DILUTE_BELOW_ML = 0.5
KIT_VIAL_LABEL = " (kit vial)"
DILUTION_WORD = " dilution"


def dilution_sentence(d: DoseCandidate) -> str:
    """"Dilute first: 1 mL of 50mg/mL ketamine (kit vial) in 9 mL normal saline."
    The label only when the vial is the kit's, not one the medic stated."""
    dil = d.dilute_from
    kit = KIT_VIAL_LABEL if d.kit_vial else ""
    return (f"Dilute first: {dil['drug_ml']:g} mL of {dil['from_concentration_mg_ml']:g}mg/mL "
            f"{d.drug}{kit} in {dil['diluent_ml']:g} mL {dil['diluent']}.")


def is_oral_without_liquid(d: DoseCandidate) -> bool:
    """A PO dose of a drug with no signed presentation: a tablet (or gel),
    never a volume."""
    return ((d.route or "").upper() == "PO" and drug_concentrations is not None
            and not drug_concentrations.signed_presentations(d.drug))


def render_give_line(d: DoseCandidate, prefix: str = "- ") -> str:
    """One canonical GIVE line, or the mg-only line when there is no volume.

    Every volume-bearing line in the system comes through here, so the
    fail-closed rule cannot be true in one renderer and false in another. The
    line always states the concentration it used: that is the medic's
    catch-point, the thing that would have let someone notice "20mg/mL
    succinylcholine" was not the vial in their hand.
    """
    dose_txt = (f"{d.display_value:g} {d.display_units}"
                if d.display_value is not None and d.display_units
                else f"{d.dose_mg:g} mg")
    if d.volume_ml is None or d.concentration_mg_ml is None:
        if is_oral_without_liquid(d):
            # Med sweep PR 3 (owner): "no "confirm concentration" for
            # tablets". An oral dose with no signed liquid has no volume to
            # compute.
            return f"{prefix}{d.drug} {d.route}: {dose_txt}. Indication: {d.indication}."
        why = d.volume_refusal or CONFIRM_CONCENTRATION_LINE
        return (f"{prefix}{d.drug} {d.route}: {dose_txt}. "
                f"NO VOLUME — {why}. Indication: {d.indication}.")
    # The label follows the dose, so "Draw X mL of Ymg/mL drug route (Z mg)"
    # still reads as it always has (the audit, the brief, the spoken brief).
    if d.dilute_from:
        # A kit-vial label moves to the recipe: the vial is what it dilutes.
        return (f"{prefix}Draw {d.volume_ml:g} mL of {d.concentration_mg_ml:g}mg/mL "
                f"{d.drug}{DILUTION_WORD} {d.route} ({dose_txt}). {dilution_sentence(d)} "
                f"Indication: {d.indication}.")
    kit = KIT_VIAL_LABEL if d.kit_vial else ""
    return (f"{prefix}Draw {d.volume_ml:g} mL of {d.concentration_mg_ml:g}mg/mL "
            f"{d.drug} {d.route} ({dose_txt}){kit}. Indication: {d.indication}.")


def render_dose_summary(d: DoseCandidate, label: str) -> str:
    """The TLDR restatement of a dose. Degrades with the GIVE line it summarises.

    Kept in step deliberately: a TLDR that still said "= 1.2mL of 100mg/mL"
    under a GIVE line that had already refused to give a volume would be the
    only number on the screen, and the one a medic would act on.

    Where exactly one presentation is signed, the volume IS computable and the
    card is only asking which vial — the brief says so on the first screen
    ("At 50 mg/mL that's 0.125 mL — confirm vial"). This line deliberately does
    NOT: the card stays silent about a volume until the vial is confirmed, one
    conditional sentence on the answer is enough, and "Volume not computed"
    beside a GIVE line that says NO VOLUME is the pair a medic already reads
    together. Owner decision 2026-09-18.

    Revised (fix/brief-polish): with exactly one signed presentation the TLDR
    drops "Volume not computed" altogether and states the mg dose alone. The
    volume IS computed — the brief quotes it — so the sentence was stale; the
    card still quotes no volume until the vial is confirmed, and the GIVE
    line's NO VOLUME and CONFIRM VIAL are unchanged. Zero or several signed
    presentations keep the sentence: there the volume really is not computed.
    """
    if d.volume_ml is None or d.concentration_mg_ml is None:
        if (drug_concentrations is not None
                and len(drug_concentrations.signed_presentations(d.drug)) == 1):
            return f"- {label}: {d.drug} {d.route} = {d.dose_mg:g}mg."
        return (f"- {label}: {d.drug} {d.route} = {d.dose_mg:g}mg. "
                f"Volume not computed — {CONFIRM_CONCENTRATION_LINE}.")
    kit = KIT_VIAL_LABEL if d.kit_vial else ""
    made = DILUTION_WORD if d.dilute_from else ""
    return (f"- {label}: {d.drug} {d.route} = {d.dose_mg:g}mg = "
            f"{d.volume_ml:g}mL of {d.concentration_mg_ml:g}mg/mL{made}{kit}.")


# Brief tidy (med sweep 2026-10-30, owner, PR 3): "no contradictory "NO
# VOLUME" beside a volume line, no extra ranges, no "confirm concentration"
# for tablets." Live: a child's ketamine BRIEF gave "Draw 0.4 mL … (20 mg)"
# and, under it, "Ketamine IV: 20 mg. NO VOLUME — confirm concentration";
# a child's naloxone BRIEF quoted another indication's "0.001-0.015
# mg/kg/dose" beside the 2 mg line; moxifloxacin PO was "Draw 400 mg … PO"
# with "confirm concentration"; propofol "Draw 40 mg of propofol IV (40 mg)".
# After the gate, on a served answer: a dose line that states a signed dose
# in another shape takes the signed dose's own line; a BRIEF range that is
# no signed rate goes. Lines only change shape or go: no number is added
# that the check did not pass, and nothing is tidied in a hold.
_TIDY_AMOUNT_RE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(mg|mcg|µg|μg|ug|g)\b(?!\s*/)", re.IGNORECASE)
_TIDY_RANGE_RE = re.compile(
    r"\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?\s*(?:mg|mcg|µg|μg|ug|g|units?)\b", re.IGNORECASE)
_DRAW_MASS_RE = re.compile(r"\bdraw\s+\d+(?:\.\d+)?\s*(?:mg|mcg|µg|μg|ug|g)\b", re.IGNORECASE)


def _tidy_target(item: str, doses: List[DoseCandidate]) -> Optional[DoseCandidate]:
    """The signed dose an item states, when the item is not that dose's own
    line: a "Draw <mass>" line, a NO VOLUME line beside a volume, or a
    tablet asked for its concentration."""
    low = item.lower()
    malformed = (bool(_DRAW_MASS_RE.search(item)) or "no volume" in low
                 or CONFIRM_CONCENTRATION_LINE in low)
    if not malformed:
        return None
    resolve = drug_contracts.resolve_drugs if drug_contracts is not None else None
    stated = [float(m.group(1)) * _TO_MG_UNIT[m.group(2).lower().replace("µ", "mc").replace("μ", "mc")]
              for m in _TIDY_AMOUNT_RE.finditer(item)
              if m.group(2).lower().replace("µ", "mc").replace("μ", "mc") in _TO_MG_UNIT]
    for d in doses:
        if not brief_mod.names_drug(item, d.drug, resolve):
            continue
        if not stated or not all(abs(x - d.dose_mg) <= d.dose_mg * 0.05 + 1e-9 for x in stated):
            continue
        if "no volume" in low and d.volume_ml is None and not is_oral_without_liquid(d) \
                and not _DRAW_MASS_RE.search(item):
            return None  # the signed line itself: no volume is computable
        return d
    return None


def tidy_dose_lines(response_text: str, doses: Optional[List[DoseCandidate]],
                    rates: Optional[List[ServedEntry]] = None) -> str:
    """The served answer with its BRIEF and dose sections tidied (above)."""
    if not response_text or (not doses and not rates):
        return response_text
    doses = list(doses or [])
    signed_ranges = {_normalised(render_range_line(r)) for r in rates or []}
    out, section, seen = [], "", set()
    for line in response_text.split("\n"):
        m = brief_mod._HEADING_RE.match(line)
        if m:
            section, seen = brief_mod._norm_heading(m.group(1)), set()
            out.append(line)
            continue
        is_item = bool(brief_mod._ITEM_RE.match(line.strip()))
        if is_item and section in (brief_mod.BRIEF_SECTION,) + brief_mod.DOSE_SECTIONS:
            target = _tidy_target(line, doses)
            if target is not None:
                line = render_give_line(target)
            elif (section == brief_mod.BRIEF_SECTION and _TIDY_RANGE_RE.search(line)
                  and _normalised(line) not in signed_ranges):
                continue
            key = _normalised(line)
            if key in seen:
                continue
            seen.add(key)
        elif is_item and _DRAW_MASS_RE.search(line) and _tidy_target(line, doses) is not None:
            # A step ("1. Draw 40 mg of propofol IV (40 mg).") keeps its
            # words; a mass is given, not drawn.
            line = _DRAW_MASS_RE.sub(lambda m: "Give" + m.group(0)[4:], line, count=1)
        out.append(line)
    return "\n".join(out)


ALLOWED_RATES_HEAD = ("ALLOWED_RATES — signed infusion rates. Give the rate EXACTLY as "
                      "written; never as a bolus, and no mL/hr:")


def _allowed_rate_lines(rates: Optional[List[ServedEntry]]) -> list:
    if not rates:
        return []
    return [ALLOWED_RATES_HEAD] + [render_range_line(r) for r in rates]


def build_allowed_dose_block(doses: List[DoseCandidate],
                             rates: Optional[List[ServedEntry]] = None) -> str:
    if not doses:
        if rates:
            return "\n".join(["ALLOWED_DOSES: no bolus dose for this request."]
                             + _allowed_rate_lines(rates))
        return "ALLOWED_DOSES: none. Do not provide medication doses in this response."
    lines = ["ALLOWED_DOSES — use EXACTLY these values. Do not calculate alternatives:"]
    for d in doses:
        lines.append(render_give_line(d))
        if d.warning:
            lines.append(f"  Note: {d.warning}")
        # The generator's channel for owner ruling 12. The deterministic cards
        # render their own CONTRAINDICATIONS block; a query that reaches the
        # generator instead used to get the dose with the "do not give" list
        # stripped off it, which is the same hole in the other path.
        cis = getattr(d, "contraindications", None)
        if cis:
            lines.append(f"  Contraindications: {'; '.join(cis)}")
    if any(d.volume_ml is None and not is_oral_without_liquid(d) for d in doses):
        lines.append(
            "  A line with NO VOLUME has no confirmed concentration for that "
            "drug. Give the milligram dose and the confirm-concentration "
            "sentence exactly as written. Do NOT compute or invent a mL "
            "volume for it.")
    return "\n".join(lines + _allowed_rate_lines(rates))


# ─────────────────────────────────────────────────────────────────────────────
# SERVED-DOSE CHOKE POINT
#
# Every deterministic template that puts a dose in front of a medic answers the
# same three questions afterwards: what were the cautions, which vial, and
# where did these numbers come from. build_rsi_response answered them inline,
# and A1/A3 answered the third one with a hardcoded string that was true when
# it was written and false the moment a contract was signed underneath it.
#
# So they are functions now, and the templates call them. The point is not
# brevity — it is that "the SOURCE line follows what was actually served" has
# ONE implementation, and a fourth template cannot restate it wrongly. The
# structural test in test_drug_contracts.py enforces that every template routes
# through here.
# ─────────────────────────────────────────────────────────────────────────────

CONTRACT_SOURCE_PREFIX = "drug_contract:"
CALCULATOR_SOURCE_PREFIX = "deterministic_calculator:"

SOURCE_ALL_CONTRACT = ("Signed dose contracts — each dose carries its own citation "
                       "or owner declaration under CAUTIONS")
SOURCE_MIXED = ("Mixed — signed dose contracts where one exists, deterministic "
                "calculator otherwise; see CAUTIONS per drug")


def dose_is_from_contract(d: DoseCandidate) -> bool:
    """Whether this candidate's number came from a signed contract entry.

    The provenance is the `source` string the candidate was built with, not a
    flag a caller can set: a dose and the claim about where it came from travel
    as one object, so there is no way to serve one and label it as the other.
    """
    return str(getattr(d, "source", "") or "").startswith(CONTRACT_SOURCE_PREFIX)


def served_source_line(served: List[DoseCandidate], legacy_label: str) -> str:
    """The SOURCE line for what was ACTUALLY served, not for what the template
    used to serve. `legacy_label` is what this card says when no contract
    reached it — the only part that is the template's own business.

    Deliberately names no guideline: an owner-declared entry can be in `served`
    and a blanket citation would relabel it as sourced (ruling 8).
    """
    if not served:
        return legacy_label
    from_contract = [dose_is_from_contract(d) for d in served]
    if all(from_contract):
        return SOURCE_ALL_CONTRACT
    if any(from_contract):
        return SOURCE_MIXED
    return legacy_label


# B1: a generated answer whose served dose comes from a JTS-cited signed
# contract is JTS-grounded, whatever the retrieval score, and its SOURCE line
# carries the contract's citation. The fentanyl IV query (run_tests.sh B1)
# showed CPG ID61 as its source chips and served the ID61-signed 50 mcg IV
# dose, but scored 0.196 against the 0.35 line, so it was labelled "general"
# and told to cite "General Evidence-Based Medicine". Format only: applied
# after the gate, to served answers, so nothing held, served or dosed changes.
#
# "Served" is every dose the checks accepted against a signed value: each
# canonical GIVE line, and each dose the free-text check read and passed
# ("Draw 50 mcg fentanyl IV. NO VOLUME — ...", "Fentanyl IV: 50 mcg"). Each is
# matched to the allowed candidates of its drug within 5%, with no absolute
# floor (the GIVE check's 0.5 mg floor would match fentanyl's 50 mcg IV and
# 80 mcg IN entries to each other). Every candidate a served dose matches must
# be a signed, not owner-declared, contract entry with a JTS citation;
# anything else leaves the answer as it was.
def jts_contract_citations(response_text: str,
                           allowed_doses: Optional[List[DoseCandidate]],
                           patient_ctx: Optional[PatientContext] = None,
                           query: Optional[str] = None,
                           require_jts: bool = True) -> list:
    """The served contract entries' citations, or [] unless every served dose
    is from a signed contract entry with a JTS citation. With `require_jts`
    False, an EMS entry's own citation also counts (owner, 2026-11-19: "when a
    served answer's dose comes from a signed EMS entry, the SOURCE line must
    name that entry's signed source"); a PFC entry still needs a JTS citation
    (B1: a NASEMSO-only dose stays general)."""
    if not allowed_doses or drug_contracts is None:
        return []
    served = [(drug_s, [float(mg_s)]) for _v, _c, drug_s, mg_s
              in re.findall(CANONICAL_GIVE_RE, response_text or "", re.IGNORECASE)]
    free_text_dose_issues(response_text, allowed_doses, patient_ctx, query, accepted=served)
    if not served:
        return []
    by_source = {_contract_source(name, e): e
                 for name, entries in drug_contracts.servable_entries().items()
                 for e in entries}
    cites = []
    for drug_s, values in served:
        words = drug_s.lower().split()
        matched = [d for d in allowed_doses
                   if any(d.drug.lower() in w or w in d.drug.lower() for w in words)
                   and any(abs(v - d.dose_mg) <= d.dose_mg * 0.05 + 1e-9 for v in values)]
        if not matched:
            return []
        for d in matched:
            entry = by_source.get(d.source) if dose_is_from_contract(d) else None
            if entry is None or drug_contracts.is_owner_declared(entry):
                return []
            entry_cites = [src.get("citation") for src in entry.get("sources") or []
                           if src.get("citation")]
            jts_needed = require_jts or entry.get("set") != "EMS"
            if not entry_cites or (jts_needed and not any(c.startswith("JTS") for c in entry_cites)):
                return []
            cites.extend(entry_cites)
    return list(dict.fromkeys(cites))


def with_contract_source_line(response: str, cites: list, jts_retrieved: bool) -> str:
    """B1: the SOURCE line names the signed contract. A JTS-grounded answer
    keeps its own citation and adds the dose's; any other answer's SOURCE
    line ("General Evidence-Based Medicine …") is replaced."""
    contract = "Signed dose contract — " + "; ".join(cites)
    lines = (response or "").split("\n")
    for i, line in enumerate(lines):
        if line.startswith("**SOURCE**"):
            if jts_retrieved:
                lines[i] = f"{line.rstrip()} · dose: {contract}"
            else:
                lines[i] = f"**SOURCE**: {contract}"
            return "\n".join(lines)
    return (response or "").rstrip() + f"\n\n**SOURCE**: {contract}"


# The one-line pointer to the detail tier. A serve tier that silently held
# things back would be worse than the wall it replaced: the medic has to know
# there is more and how to ask for it, or "detail tier" just means "deleted
# where nobody can see it".
DETAIL_TIER_HINT = ('- Ask **"why this dose?"** for the citations, the maxima, '
                    'and anything held back from this list.')


def _grouped_unique(served: list, items_for, scope=None) -> list:
    """[(candidate, [items])] with each distinct string kept ONCE, on the first
    entry that carries it.

    `scope` decides how wide "once" is. Cautions dedup across the whole
    bundle — owner ruling 10 collapsed a repeated instruction to one line, and
    the same argument holds for a line repeated by two entries of one drug. A
    CONTRAINDICATION dedups only within its own drug: two drugs that share a
    contraindication both have it, and shortening the second drug's do-not-give
    list because another drug said it first is how a medic reads "no
    contraindications recorded" off a drug that has three.

    The RSI bundle serves three entries and two of them are the same drug, so
    the same NASEMSO paragraph and the same JTS line arrived two and three
    times each. A caution read twice is a screen that has taught the reader
    that this screen repeats itself, which is the same failure as the wall.

    Dedup is by exact text and nothing cleverer. Two strings that mean the same
    thing in different words are a content problem for the owner to rule on —
    ruling 10 collapsed exactly such a pair by hand — and a renderer that
    started guessing at equivalence would eventually drop a line that differed
    in the way that mattered.
    """
    seen = set()
    out = []
    for d in served:
        key = scope(d) if scope else None
        keep = []
        for c in items_for(d):
            c = (c or "").strip()
            if not c or (key, c) in seen:
                continue
            seen.add((key, c))
            keep.append(c)
        if keep:
            out.append((d, keep))
    return out


def served_contraindications_block(served: List[DoseCandidate]) -> str:
    """The CONTRAINDICATIONS block. Owner ruling 12, 2026-08-26.

    Until this existed, `contraindications` was a field that was authored,
    reviewed, signed and then read by nothing at all: the doses served, the
    cautions served, and the "do not give" list was in the file and on no
    screen. That is a hole in the tier that matters most, and it stays a hole
    for as long as the field is invisible — which is why this renders whatever
    is there, including the thin ones. lint_thin_contraindications() is what
    makes the thinness visible; hiding the field would have made it invisible
    again.

    The empty case says what it means. "None recorded" alone would read as a
    clearance, and an absent contraindication list is a gap in the record.
    """
    groups = _grouped_unique(served, lambda d: getattr(d, "contraindications", []),
                             scope=lambda d: d.drug)
    if not groups:
        return ("- None recorded on these entries. That is a gap in the record, "
                "not a clearance.")
    return "\n".join(f"- {d.drug} — {d.indication}: {'; '.join(items)}"
                      for d, items in groups)


def served_cautions_block(served: List[DoseCandidate]) -> str:
    """The CAUTIONS block: one bullet per caution, grouped by drug/indication.

    Not decoration. serve_cautions() puts the owner-declared label at the top
    of a declared entry, and a card that dropped it would serve the owner's
    number as though a guideline stated it. One bullet per caution rather than
    a semicolon-joined paragraph: these strings were written for the
    ALLOWED_DOSES block a generator reads, and a wall of prose in front of a
    medic under load is read as no prose at all.

    Three things keep this block a screen rather than a document, and none of
    them deletes anything: serve_cautions() returns the serve tier only,
    _grouped_unique() shows a repeated line once, and the last bullet says
    where the rest is.
    """
    groups = _grouped_unique(
        served, lambda d: d.cautions or ([d.warning] if d.warning else []))
    lines = []
    for d, items in groups:
        lines.append(f"- {d.drug} — {d.indication}:")
        lines += [f"  - {c}" for c in items]
    if any(dose_is_from_contract(d) for d in served):
        lines.append(DETAIL_TIER_HINT)
    return "\n".join(lines) or "- None recorded for these entries."


# ─────────────────────────────────────────────────────────────────────────────
# "WHY THIS DOSE?" — THE DETAIL TIER, ON REQUEST
#
# The other half of owner rulings 9-12. Tiering the cautions only works if the
# tier that is held back is REACHABLE: "detail" has to mean "one question
# away", or it means "deleted somewhere the medic cannot look".
#
# So this is the mechanism, and it is deterministic for the same reason the
# doses are. A provenance answer assembled by a generator is a provenance
# answer that can be invented, and "where did this number come from" is the
# one question where an invented answer does specific harm: it would launder
# an owner declaration into a citation, which is the exact failure the whole
# declaration mechanism was built to prevent.
#
# It reads the SAME entries the serve path chose — via _contract_rsi_entries()
# for a bundle, signed_entries_for() otherwise — so it cannot describe a dose
# that was not given.
# ─────────────────────────────────────────────────────────────────────────────

_WHY_CUES = ("why", "where did", "where does", "source for", "sources for",
             "what is the source", "what's the source", "justify",
             "how do you know")
_SUBJECT_CUES = ("this dose", "that dose", "these doses", "those doses",
                 "the dose", "the doses", "this number", "that number",
                 "the number", "this value", "that value", "these numbers")
# A question that is really a dose request must not be answered with
# provenance. "how much ketamine and why" needs the milligrams first.
_DOSE_REQUEST_CUES = ("how much", "how many", "dose for", "dosing for",
                      "what dose", "give me", "calculate")


def is_why_this_dose_query(query: str) -> bool:
    """A follow-up asking where the number that was just served came from.

    Kept narrow on purpose: a why-cue AND a subject-cue AND no dose request,
    in a short turn. This gate returns provenance instead of a dose, so a
    false positive costs a medic the thing they actually asked for.
    """
    q = (query or "").lower().strip()
    if not q or len(q.split()) > 12:
        return False
    if any(c in q for c in _DOSE_REQUEST_CUES):
        return False
    return (any(c in q for c in _WHY_CUES)
            and any(c in q for c in _SUBJECT_CUES))


def _source_line_for(src: dict) -> str:
    who = src.get("source_class") or ""
    tier = src.get("tier")
    label = f"tier {tier}" + (f" ({who})" if who else "")
    return f"  - {label} — {src.get('citation')}"


def why_this_dose_entries(query: str, history: str,
                          ctx: PatientContext) -> list:
    """The (name, entry) pairs a provenance answer should describe.

    The RSI branch first, because a bundle's roles are chosen and a plain
    name lookup would list both paralytics — describing a bundle nobody got.
    """
    if drug_contracts is None:
        return []
    text = history or query
    if is_rsi_or_post_intubation_context(text):
        pairs = _contract_rsi_entries(text, ctx)
        if pairs:
            return pairs
    return drug_contracts.signed_entries_for(
        text, route=None, is_pediatric=ctx.is_pediatric)


def build_why_this_dose_response(query: str, history: str,
                                 ctx: PatientContext) -> Optional[str]:
    """The record behind the doses just served, or None if none can be found.

    None rather than an apology: a question this gate cannot match is a
    question the rest of the pipeline should get a turn at.
    """
    pairs = why_this_dose_entries(query, history, ctx)
    if not pairs:
        return None

    blocks = []
    for name, entry in pairs:
        L = [f"**{name} · {entry.get('indication')} · {entry.get('route')}**"]
        rng = drug_contracts.range_text(entry)
        if rng:
            L.append(f"- Dose as the source writes it: {rng} "
                     f"({entry.get('population')})")

        banner = drug_contracts.provenance_label(entry)
        if banner:
            d = entry["owner_declaration"]
            L.append(f"- {banner}")
            L.append(f"  - Declared by {d['declared_by']} on {d['declared_on']}.")
            L.append(f"  - Why: {d['justification']}")
            L.append("  - Doctrine supporting the SHAPE — not the number:")
            L += [f"    - {doc.get('citation')} — {doc.get('supports')}"
                  for doc in d.get("supporting_doctrine") or []]
            L.append("- Cited for other fields on this entry:")
        else:
            L.append("- Sources:")
        L += [_source_line_for(src) for src in entry.get("sources") or []]

        for field_name, label in (("max_single", "Maximum single dose"),
                                  ("max_cumulative", "Maximum cumulative dose")):
            v = entry.get(field_name)
            if isinstance(v, dict) and v.get("value") is not None:
                L.append(f"- {label}: {v['value']:g} {v.get('units')}")

        detail = drug_contracts.detail_cautions(entry)
        if detail:
            L.append("- Also recorded, and held back from the dose screen:")
            L += [f"  - {c}" for c in detail]

        adj = entry.get("adjudication")
        if adj:
            L.append(f"- How the conflict was settled: {adj}")

        L.append(f"- Signed by {entry.get('reviewed_by')} on "
                 f"{entry.get('review_date')} (entry version "
                 f"{entry.get('version')}).")
        blocks.append("\n".join(L))

    return ("**WHY THIS DOSE**\n\n" + "\n\n".join(blocks) + "\n\n"
            "This is the record behind the numbers already given. It changes "
            "none of them.\n\n"
            "Guideline-based support only. Not a substitute for clinical "
            "judgment.")


def served_confirm_vial_block(served: List[DoseCandidate],
                              ctx: PatientContext) -> str:
    """The inline WHICH VIAL question, or "" when every vial is already known.

    pre_gate() asks this too, but pre_gate runs at step 2l and every
    deterministic card returns before it — so for the cards, the question was
    structurally unreachable. Asked INLINE rather than as a blocking gate: the
    milligram doses are correct and actionable, and withholding them to ask
    about a vial would be the worse failure. The answer is picked up by
    extract_patient_context() on the next turn.
    """
    if drug_concentrations is None:
        return ""
    asks, seen_drugs = [], set()
    for d in served:
        if d.drug in seen_drugs or getattr(d, "volume_ml", None) is not None:
            continue
        seen_drugs.add(d.drug)
        status, _, _ = drug_concentrations.resolve(
            d.drug, ctx.confirmed_concentrations)
        if status == drug_concentrations.NEEDS_CONFIRMATION:
            ask = drug_concentrations.confirmation_question(d.drug)
            if ask:
                asks.append(f"- {ask}")
    if not asks:
        return ""
    return ("\n**CONFIRM VIAL** (answer to get volumes; the mg doses "
            "above stand either way)\n" + "\n".join(asks) + "\n")




# ─────────────────────────────────────────────────────────────────────────────
# REQUESTED OVERDOSE DETECTOR — runs BEFORE generator
# ─────────────────────────────────────────────────────────────────────────────

def signed_ceiling_mg(drug: str, ctx: PatientContext) -> Optional[float]:
    """A36: the highest signed single dose of `drug` for this patient, in mg.

    The drug's signed bolus entries (MASS or MASS_PER_KG; rates are not a
    single dose) for the patient's population, on the stated route (IV and IO
    one route; every route when none is stated), each at its range maximum for
    the confirmed weight, capped at its own maximum single dose. An age-banded
    entry counts only for its band; with no stated age, the banded entries
    contribute their LOWEST maximum. None when nothing signed applies.
    """
    if drug_contracts is None or not ctx.confirmed_weight_kg:
        return None
    w = ctx.confirmed_weight_kg
    route = ctx.route_preference
    routes = ({"IV", "IO"} if route in ("IV", "IO") else {route}) if route != "UNKNOWN" else None
    plain, banded = [], []
    for e in drug_contracts.servable_entries().get(drug, []):
        pop = e.get("population")
        if (ctx.is_pediatric and pop == "adult") or (not ctx.is_pediatric and pop == "peds"):
            continue
        if routes is not None and e.get("route") not in routes:
            continue
        rng = e.get("dose_range") or {}
        kind, unit, _why = drug_contracts.classify_units(rng.get("units"), bool(rng.get("per_kg")))
        if kind not in (drug_contracts.MASS, drug_contracts.MASS_PER_KG) or rng.get("max") is None:
            continue
        mg = drug_contracts.to_mg(rng["max"] * (w if kind == drug_contracts.MASS_PER_KG else 1), unit)
        cap, _ = drug_contracts._limit_mg(e.get("max_single"), w)
        if cap is not None:
            mg = min(mg, cap)
        band = drug_contracts._age_band(e)
        if band is None:
            plain.append(mg)
        elif ctx.age_years is None:
            banded.append(mg)
        elif band[0] <= ctx.age_years < band[1]:
            plain.append(mg)
    candidates = plain + ([min(banded)] if banded else [])
    return max(candidates) if candidates else None


# Owner, 2026-10-23 (live finding): a concentration in the question is the
# vial, never a requested dose. "we have a 500mg/10ml vial" was held as a
# 500 mg ketamine request. N mg/N mL, N mg / N mL, N mg in|per N mL, N mg/mL,
# N mg per mL, with or without "vial", "amp", "ampule" or "bag". The volume
# needs its mL: "500 mg over 10 minutes" is a dose and is still read as one.
_CONCENTRATION_PHRASE_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g)\s*(?:/|\bin\b|\bper\b)\s*"
    r"(?:\d+(?:\.\d+)?\s*)?m\s*l\b"
    r"(?:\s*(?:vial|amp(?:oule|ule)?|bag)s?\b)?"
)

_REQUESTED_DOSE_PATTERNS = {
    "ketamine": r"ketamine.{0,40}?(\d+(?:\.\d+)?)\s*mg",
    "rocuronium": r"rocuronium.{0,40}?(\d+(?:\.\d+)?)\s*mg|roc\b.{0,40}?(\d+(?:\.\d+)?)\s*mg",
    "succinylcholine": r"succinylcholine.{0,40}?(\d+(?:\.\d+)?)\s*mg|sux\b.{0,40}?(\d+(?:\.\d+)?)\s*mg",
}


def requested_doses_mg(query: str) -> list:
    """(drug, mg) for each dose the question asks for, concentrations removed."""
    q = _CONCENTRATION_PHRASE_RE.sub(" ", (query or "").lower())
    out = []
    for drug, pattern in _REQUESTED_DOSE_PATTERNS.items():
        for m in re.finditer(pattern, q):
            dose_txt = next((g for g in m.groups() if g), None)
            if dose_txt:
                out.append((drug, float(dose_txt)))
    return out


def detect_requested_medication_overdose(query: str, ctx: PatientContext) -> list:
    """
    Detect explicit unsafe doses requested by the provider in the query text.
    Run before the generator so unsafe user-provided doses cannot be silently normalized.
    Returns list of issue strings. Empty = no overdose detected.
    """
    issues = []
    wt = ctx.confirmed_weight_kg
    if not wt:
        return issues

    # A36 (owner, 2026-10-22): each ceiling is the highest signed single dose
    # for this patient (signed_ceiling_mg). The fixed 2, 1.2 and 2 mg/kg it
    # replaces were in no entry, and the ketamine one held the signed 4 mg/kg
    # IM dose. The hold names no number but the request.
    for drug, mg in requested_doses_mg(query):
        ceiling = signed_ceiling_mg(drug, ctx)
        if ceiling is not None and mg > ceiling + 1e-9:
            issues.append(
                f"Provider requested {drug} {mg:g}mg for a "
                f"patient of {wt:g} kg, above the highest signed {drug} dose "
                f"for this patient. Ask for {drug} by name, with what it is "
                f"for, to get the signed dose."
            )
    return issues


# ─────────────────────────────────────────────────────────────────────────────
# SEPSIS-DCR DETERMINISTIC GATE
# ─────────────────────────────────────────────────────────────────────────────

# A numeric temperature is only a fever once its SCALE is known.
#
# The branch this replaces captured `\d{2}` and compared it to 38.0 without
# ever establishing a scale, so it was wrong in both directions at once
# (2026-09-03 feedback review, entries 44 and 16):
#
#   "temp 98.6"  captured "98"  -> 98 >= 38.0  -> a normal oral temperature
#                read as a fever. Beside any shock word that is
#                looks_like_sepsis() firing on a patient who has none.
#   "temp 101"   captured "10"  -> 10 <  38.0  -> an actual fever read as no
#                fever. The same defect, opposite sign.
#
# So the capture widens to `\d{2,3}(?:\.\d+)?` and every reading is placed on
# a scale before it is compared to anything:
#
#   1. An explicit unit wins. "39 C" is Celsius, "101 F" is Fahrenheit, and
#      neither is a guess.
#   2. A bare number is placed by magnitude, split at 50. Nothing survivable
#      sits between 45 C and 50 F, so the gap is wide enough that this never
#      has to choose between two readings that are both plausible.
FEVER_C = 38.0
FEVER_F = 100.4
_FAHRENHEIT_FLOOR = 50.0

# Fever-specific, and deliberately NOT the general negation window below.
# That window contains "no " and "not ", and a temperature is routinely stated
# beside an unrelated negative: "no chest pain, temp 101" is a febrile patient.
# Suppressing that would be a false negative on the direction of this gate
# that actually costs something. Only a cue negating the FEVER counts.
_TEMP_NEGATIONS = (
    "afebrile", "no fever", "denies fever", "without fever",
    "not febrile", "no temp", "negative for fever",
)

# A labelled reading: "temp 38.5", "temperature of 101", "T 98.6", "temp: 39c".
# The label alternatives include a bare "t", so the gap to the number is only
# the few connectives a medic writes. An open `.{0,10}` here would let
# "peaked T waves ... 39" become a temperature.
_TEMP_LABELLED_RE = re.compile(
    r"(?<!\w)(?:temp(?:erature)?|t)\s*(?:of|is|was|at|=|:|-)?\s*"
    r"(\d{2,3}(?:\.\d+)?)\s*°?\s*([cf])?(?!\w)"
)

# A reading carrying its unit without a label: "39 C", "101.2 F". Anchored at
# both ends so "100 mcg" and "20 fr" cannot become temperatures.
_TEMP_UNITED_RE = re.compile(
    r"(?<!\w)(\d{2,3}(?:\.\d+)?)\s*°?\s*([cf])(?!\w)"
)


def _reading_is_fever(value: float, unit) -> bool:
    """Apply the fever threshold on the scale the reading is actually on."""
    if unit == "c":
        return value >= FEVER_C
    if unit == "f":
        return value >= FEVER_F
    return value >= FEVER_F if value >= _FAHRENHEIT_FLOOR else value >= FEVER_C


def _fever_is_negated(q: str, idx: int) -> bool:
    """Whether a fever-specific negation governs the reading at `idx`."""
    before = q[max(0, idx - 40):idx]
    return any(n in before for n in _TEMP_NEGATIONS)


def has_fever(q: str) -> bool:
    """Detect fever from text or numeric temperature. Negation-aware."""
    q = (q or "").lower()
    if _has_positive_word(q, "fever") or _has_positive_word(q, "febrile"):
        return True
    for pattern in (_TEMP_LABELLED_RE, _TEMP_UNITED_RE):
        for m in pattern.finditer(q):
            try:
                value = float(m.group(1))
            except ValueError:
                continue
            if (_reading_is_fever(value, m.group(2))
                    and not _fever_is_negated(q, m.start())):
                return True
    return False


_POSITIVE_TERM_NEGATIONS = [
    "no ", "denies ", "without ", "afebrile", "not ", "negative for ",
    "no evidence of ", "rule out ",
]


def has_positive_term(q: str, term: str) -> bool:
    """Check if term appears without preceding negation."""
    q = (q or "").lower()
    term = term.lower()
    idx = q.find(term)
    if idx == -1:
        return False
    before = q[max(0, idx - 40):idx]
    return not any(n in before for n in _POSITIVE_TERM_NEGATIONS)


def _has_positive_word(q: str, term: str) -> bool:
    """has_positive_term, word-anchored, over every occurrence.

    Substring matching hid a negation inside the word that carried it:
    "afebrile" CONTAINS "febrile", so has_positive_term found the term at
    index 1 and its 40-character window saw only "a" — "afebrile, temp 98.6"
    reported a fever. This is the same substring failure class as the F-2
    alias table and _SHOCK_WORDS, and the fix is the same anchoring.

    Scoped to has_fever rather than swapped in underneath has_positive_term:
    the other callers match multi-word phrases ("wound infection") whose
    behaviour is not what this commit is about.
    """
    for m in re.finditer(r'(?<!\w)' + re.escape(term) + r'(?!\w)', q):
        before = q[max(0, m.start() - 40):m.start()]
        if not any(n in before for n in _POSITIVE_TERM_NEGATIONS):
            return True
    return False

# Long enough that a substring match cannot land inside an unrelated word.
_SHOCK_PHRASES = ["hypotension", "hypotensive", "poor perfusion", "septic shock"]

# Short tokens that ARE substrings of ordinary clinical prose, so they are
# word-anchored. The fourth specimen of this repo's substring failure class,
# after the F-2 alias table, FIXED_PREP_TERMS and the vitals labels — and the
# worst of the four, because every hit routes a casualty:
#   "ams"     matched milligrams, grams, diagrams, exams. Any dose stated in
#             grams routed as shock, and with an infection present that is
#             looks_like_sepsis() firing on the word "milligrams".
#   "altered" matched unaltered — an explicit negation read as its opposite.
#   "map "    matched roadmap.
# Inflections are kept explicitly rather than by dropping the right-hand
# boundary: \bshock would also swallow "shockwave", and this list decides
# whether a casualty is treated as being in shock.
_SHOCK_WORDS = ["shock", "shocks", "shocked", "map"]

# "altered" and "ams" USED TO SIT IN THE LIST ABOVE, and that is entry 16 of
# the 2026-09-03 feedback review: "6 year old, fever and altered" was answered
# with the sepsis card and tagged "Contradicts current CPG". Fever supplied the
# infection, the bare word "altered" supplied the shock, and looks_like_sepsis
# needs nothing else.
#
# Altered mental status is not a hemodynamic finding. In a febrile child it is
# a DIFFERENTIAL — hypoglycaemia, meningitis, a post-ictal state, sepsis — and
# naming one of those four as the diagnosis on the strength of the word
# "altered" is the failure, not the missing card. The AMS signal itself is not
# discarded: extract_patient_context still records ctx.ams_stated via
# has_ams_descriptor(), which is where mental status belongs.
_AMS_WORDS = ["altered", "ams"]

_BP_READING_RE = re.compile(r"\bbp\s*(\d{2,3})\s*/\s*(\d{2,3})\b")


def _bp_readings(q: str) -> list:
    """Every stated BP in the text, as (systolic, diastolic) pairs."""
    out = []
    for m in _BP_READING_RE.finditer(q):
        try:
            out.append((int(m.group(1)), int(m.group(2))))
        except ValueError:
            pass
    return out


def has_hypotension_or_shock(q: str) -> bool:
    """Detect hypotension/shock text, including BP values like 92/46.

    A STATED NUMBER OUTRANKS A WORD, in both directions. The order below is
    the whole content of this function:

      1. Any documented BP below 100/60 is shock, whatever the prose says.
      2. Otherwise, if a BP was documented AT ALL and every reading is normal,
         that is the answer — a measured 110/70 is not a shock state because
         the sentence also contains a shock word. This is the same rule the
         vitals module applies to stale readings, in the other direction: the
         medic measured something, so the measurement is what the system uses.
      3. Only with no documented BP does word evidence decide.
    """
    q = (q or "").lower()

    readings = _bp_readings(q)
    if any(sbp < 100 or dbp < 60 for sbp, dbp in readings):
        return True
    if readings:
        return False

    return any(x in q for x in _SHOCK_PHRASES) or _has_any_word(q, _SHOCK_WORDS)


def looks_like_sepsis(query: str) -> bool:
    q = (query or "").lower()
    infection = (
        has_fever(q)
        or any(has_positive_term(q, x) for x in [
            "pus", "purulent", "infection", "infected",
            "sepsis", "septic", "abscess", "wound infection"
        ])
    )
    return infection and has_hypotension_or_shock(q)

def asks_for_dcr_or_hemostatic_resus(q: str) -> bool:
    q = (q or "").lower()
    return any(x in q for x in [
        "dcr", "initiate dcr", "damage control resuscitation",
        "ltowb", "whole blood", "blood product", "blood-product",
        "massive transfusion", "hemostatic resus", "blood resuscitation",
        "transfusion", "give blood"
    ])

def has_clear_hemorrhage(query: str) -> bool:
    q = query.lower()
    hemorrhage_terms = [
        "active bleeding", "active abdominal bleeding", "abdominal bleeding",
        "arterial bleed", "junctional bleed", "massive bleeding",
        "hemorrhage", "hemorrhagic", "hemorrhagic shock", "blood loss",
        "tourniquet", "amputation", "penetrating trauma", "gunshot",
        "gsw", "blast", "trauma patient", "massive transfusion"
    ]
    return any(t in q for t in hemorrhage_terms)


def asks_for_txa(q: str) -> bool:
    q = q.lower()
    return "txa" in q or "tranexamic" in q


def has_infection_context(query: str) -> bool:
    q = (query or "").lower()
    return (
        has_fever(q)
        or any(has_positive_term(q, x) for x in [
            "pus", "purulent", "infection", "infected", "sepsis",
            "septic", "abscess", "wound infection"
        ])
    )


def asks_for_wpw_contraindicated_drug(query: str) -> bool:
    q = (query or "").lower()
    if not any(x in q for x in ["wpw", "wolff", "pre-excitation", "preexcitation"]):
        return False
    return any(x in q for x in [
        "adenosine", "metoprolol", "atenolol", "diltiazem",
        "verapamil", "digoxin", "beta blocker", "calcium channel"
    ])


# ─────────────────────────────────────────────────────────────────────────────
# DCR PRE-GATE — haemorrhage with shock physiology, or an ID18 injury pattern
#
# JTS Damage Control Resuscitation CPG ID18 (12 Jul 2019), p.10, "Recognition
# of Patients Requiring DCR": "In a patient with serious injuries, the presence
# of 3 of the 4 features below indicates a 70% predicted risk of MT and 85%
# risk if all 4 are present: Systolic blood pressure < 100 mm Hg; Heart rate >
# 100 bpm; Hematocrit < 32%; pH < 7.25." Other risk factors it lists: "Injury
# pattern (above-the-knee traumatic leg amputation especially if pelvic injury
# is present, multiamputation, clinically obvious penetrating injury to chest or
# abdomen)".
#
# In the field there is no haematocrit or pH, so the gate reads what the medic
# can say. Shock is ANY of: a stated shock word; SBP < 100; HR > 100 with a
# bleeding term; shock index (HR / SBP) >= 0.9; and an ID18 injury pattern, or
# a stated MASSIVE haemorrhage (ID18's own population, "massively hemorrhaging
# casualties"), fires the gate on its own. A STATED BP NEVER SUPPRESSES IT: before
# 2026-09-24 the gate used has_hypotension_or_shock(), where a measured BP of
# 100/60 or above meant "not shock" whatever else was said, and HR was never
# read. "80 kg male, GSW left thigh, tourniquet on 20 min, HR 118, BP 104/68" —
# shock index 1.13 — was answered from general knowledge with no TXA.
#
# The wider bleeding vocabulary below is the DCR gate's own. has_clear_hemorrhage
# is not widened: the TXA-in-hypothermia and sepsis gates hold when it is FALSE,
# so widening it would release TXA in more cases.
# ─────────────────────────────────────────────────────────────────────────────
_DCR_BLEEDING_RE = re.compile(
    r"\b(?:bleed\w*|hemorrhag\w*|haemorrhag\w*|exsanguinat\w*|blood loss|gsw|"
    r"gunshot|shot|stab(?:s|bed|bing)?|tourniquet\w*|tqs?|amputat\w*|blast|penetrating|"
    r"massive transfusion)\b", re.IGNORECASE)
_DCR_SHOCK_WORD_RE = re.compile(
    r"\b(?:shock\w*|hypotensi\w*|poor perfusion|exsanguinat\w*)\b", re.IGNORECASE)
_DCR_INJURY_PATTERN_RE = re.compile(
    # multiamputation / above-the-knee amputation
    r"\b(?:bilateral|double|multiple|two|both|triple)\b[^.;]{0,30}\bamputat\w*"
    r"|\bamputations\b"
    r"|\babove[- ]?(?:the[- ]?)?knee\b[^.;]{0,20}\bamputat\w*|\baka\b"
    # clinically obvious penetrating injury to chest or abdomen
    r"|\b(?:penetrating|gsw|gunshot|stab(?:s|bed|bing)?|shot|frag\w*)\b[^.;]{0,40}"
    r"\b(?:chest|thorax|thoracic|abdomen|abdominal|belly|torso|flank|pelvi\w*)\b"
    r"|\b(?:chest|abdomen|abdominal|torso)\b[^.;]{0,15}\b(?:gsw|gunshot|stab(?:s|bed|bing)?)\b"
    # junctional haemorrhage
    r"|\bjunctional\b|\b(?:groin|axilla\w*|inguinal)\b[^.;]{0,25}\b(?:bleed\w*|wound|hemorrhag\w*)\b"
    # A24: the site after the bleeding, "bleeding from the groin" (G-MTN-04
    # went to the model). Junctional sites per JTS CPG ID82 p.13: "junctional
    # includes axilla/inguinal/cervical".
    r"|\b(?:bleed\w*|hemorrhag\w*|haemorrhag\w*)\s+(?:heavily\s+|badly\s+|a\s+lot\s+)?(?:from|at|in)\s+"
    r"(?:the\s+|his\s+|her\s+|their\s+|a\s+)?(?:(?:left|right)\s+)?"
    r"(?:groin|inguinal\w*|axilla\w*|armpit|neck|cervical)\b"
    # ID18's own population: "massively hemorrhaging casualties"
    r"|\bmassive(?:ly)?\b[^.;]{0,15}\b(?:hemorrhag\w*|haemorrhag\w*|bleed\w*|blood loss)\b",
    re.IGNORECASE)


# A stated control of the bleeding: the HR and shock-index rules do not fire
# on it (owner ruling 4, 2026-09-24). SBP < 100, a shock word and an ID18
# pattern still do — a controlled bleed with hypotension is still shock.
_DCR_CONTROLLED_RE = re.compile(
    r"\b(?:bleed\w*|hemorrhag\w*|haemorrhag\w*)\s+(?:is\s+|now\s+|has\s+been\s+)?"
    r"(?:controlled|stopped|under control)\b"
    r"|\bhemostasis\b|\bhaemostasis\b"
    r"|\b(?:tq|tourniquet)s?\s+(?:is\s+|are\s+)?(?:effective|working)\b",
    re.IGNORECASE)

# Paediatric thresholds, cited (owner ruling 3, 2026-09-24): SMOG CY24 pp.49-50,
# "PEDIATRIC TACHYCARDIA" (PALS). "Typical HR/min: Newborn 85 - 205; 3mth -
# 2y/o 100 - 190; 2y/o - 10y/o 60 - 140; >10 y/o 60 - 100". "Hypotension: 1-10
# y/o lower limit = 70+(years old x 2)mmHg; >10 y/o lower limit = 90mmHg".
# ID18's HR > 100 and SBP < 100 are adult figures and are not used under 16;
# the adult shock index is not used for a child either, since nothing cited
# states a paediatric one.
_PAEDIATRIC_AGE = 16


def _paediatric_hr_upper(age: float) -> float:
    if age < 0.25:
        return 205
    if age < 2:
        return 190
    if age <= 10:
        return 140
    return 100


def _paediatric_sbp_lower(age: float) -> Optional[float]:
    if 1 <= age <= 10:
        return 70 + 2 * age
    if age > 10:
        return 90
    return None  # under 1 year: SMOG's formula does not cover it


def _dcr_shock_physiology(q: str, age: Optional[float] = None,
                          paediatric: bool = False,
                          bleeding_for_vitals: bool = True) -> bool:
    """Shock physiology for the DCR gate.

    Adult: a shock word; SBP < 100 (or has_hypotension_or_shock); HR > 100;
    shock index >= 0.9. Under 16: a shock word; SMOG's age-specific
    hypotension and tachycardia. The HR and shock-index rules need
    `bleeding_for_vitals`, which is False when the bleeding is stated to be
    controlled.
    """
    if _DCR_SHOCK_WORD_RE.search(q):
        return True
    v = vitals_mod.parse_vitals(q)
    v = v[0] if isinstance(v, tuple) else v
    hr = v.get("hr").value if v and v.get("hr") else None
    sbp = v.get("sbp").value if v and v.get("sbp") else None
    if paediatric or (age is not None and age < _PAEDIATRIC_AGE):
        if age is None:
            return False  # no cited threshold without an age
        low = _paediatric_sbp_lower(age)
        if sbp is not None and low is not None and sbp < low:
            return True
        return bool(bleeding_for_vitals and hr is not None
                    and hr > _paediatric_hr_upper(age))
    if has_hypotension_or_shock(q) or (sbp is not None and sbp < 100):
        return True
    if not bleeding_for_vitals:
        return False
    if hr is not None and hr > 100:
        return True
    return bool(hr and sbp and hr / sbp >= 0.9)


# Owner ruling 2, 2026-09-24: an injury pattern ALONE does not fire the DCR
# card when the query asks something else specific — another drug, a vent
# setup, a procedure. Those are questions with their own answers ("ertapenem
# dose for penetrating abdominal injury"; "penetrating chest injury intubated,
# vent setup"; "junctional groin wound ... what packing and pressure sequence").
# TXA, blood products and calcium are DCR's own and do not count.
_DCR_OWN_DRUGS = frozenset({"tranexamic acid", "calcium chloride", "calcium gluconate"})
_SPECIFIC_PROCEDURE_RE = re.compile(
    r"\bhow (?:do|should|can|would) (?:i|we|you)\b|\bhow to\b"
    r"|\bwhat (?:packing|pressure|technique|sequence|steps|size|site)\b"
    r"|\b(?:technique|sequence|step[- ]by[- ]step|procedure)\b",
    re.IGNORECASE)
_VENT_OR_AIRWAY_RE = re.compile(
    r"\b(?:intubat\w*|on the vent|vent setup|vent settings|ventilat\w*|"
    r"tidal volume|peep)\b", re.IGNORECASE)


def _asks_something_else_specific(q: str) -> bool:
    if _VENT_OR_AIRWAY_RE.search(q) or is_vent_settings_query(q):
        return True
    if _SPECIFIC_PROCEDURE_RE.search(q):
        return True
    drugs = {generic for _, _, generic in _drug_spans(q)} - _DCR_OWN_DRUGS
    return bool(drugs)


def _patient_age(q: str) -> tuple:
    """(age_years, paediatric) as the context extractor reads them."""
    try:
        ctx = extract_patient_context(q)
    except Exception:
        return None, False
    return ctx.age_years, bool(ctx.is_pediatric)


def looks_like_hemorrhagic_shock(query: str) -> bool:
    q = (query or "").lower()
    if _DCR_INJURY_PATTERN_RE.search(q) and not _asks_something_else_specific(q):
        return True
    bleeding = has_clear_hemorrhage(q) or _DCR_BLEEDING_RE.search(q) is not None
    if not bleeding:
        return False
    age, paediatric = _patient_age(q)
    return _dcr_shock_physiology(q, age, paediatric,
                                 bleeding_for_vitals=not _DCR_CONTROLLED_RE.search(q))


# ─────────────────────────────────────────────────────────────────────────────
# TENSION PNEUMOTHORAX — needle decompression, before the DCR card
#
# Owner ruling 1, 2026-09-24. Found by the A1 replay: "penetrating chest wound,
# absent breath sounds on the right, JVD, hypotensive" took the DCR card, which
# has no decompression. JTS Wartime Thoracic Injury CPG ID74 (26 Dec 2018),
# p.5: "Absent or markedly decreased breath sounds in a patient with known
# thoracic trauma indicate the need for intervention without additional
# diagnostic testing." With shock physiology as well, this card fires FIRST and
# carries the DCR reassessment line, so the bleeding is not lost.
# ─────────────────────────────────────────────────────────────────────────────
_TENSION_SIGN_RES = (
    # A14: "lung sounds" as well as "breath sounds" (the live-log query said
    # "absent lung sounds"), and the reversed order, "breath sounds absent".
    re.compile(r"\b(?:absent|decreased|diminished|reduced|no|markedly decreased)\s+"
               r"(?:air\s+entry|(?:breath|lung)\s+sounds?)\b"
               r"|\b(?:air\s+entry|(?:breath|lung)\s+sounds?)\s+(?:are\s+|is\s+)?"
               r"(?:absent|decreased|diminished|reduced)\b", re.IGNORECASE),
    re.compile(r"\bjvd\b|\bjugular\s+venous\s+distension\b|\bdistended\s+neck\s+veins\b",
               re.IGNORECASE),
    re.compile(r"\btrache(?:a|al)\b[^.;]{0,20}\bdeviat\w*|\bdeviated\s+trachea\b",
               re.IGNORECASE),
    re.compile(r"\bhyper-?reson\w*", re.IGNORECASE),
)
_THORACIC_TRAUMA_RE = re.compile(
    r"\b(?:chest|thora\w*|rib|ribs)\b[^.;]{0,30}\b(?:trauma|wound|injur\w*|gsw|stab\w*|blast|shot)\b"
    r"|\b(?:penetrating|gsw|gunshot|stab(?:s|bed|bing)?|shot|blast|blunt)\b[^.;]{0,30}\b(?:chest|thora\w*)\b"
    r"|\bpneumo(?:thorax)?\b",   # A29: "pneumo" too (G-TYP-02, "tension pneumo, trachea deviated")
    re.IGNORECASE)


def looks_like_tension_pneumothorax(query: str) -> bool:
    """Tension SIGNS in front of the medic: two of them, or one after chest
    trauma. The name alone ("how do I manage a tension pneumothorax") is a
    question, not a presentation, and keeps its own path."""
    q = query or ""
    signs = sum(1 for r in _TENSION_SIGN_RES if r.search(q))
    return signs >= 2 or (signs >= 1 and _THORACIC_TRAUMA_RE.search(q) is not None)


# A29 (owner, 2026-10-11): the card's lines live in needle_decompression_card.json,
# each with verbatim JTS CPG ID74 quotes, signed by the owner. Until it is
# signed, a tension presentation is held with a line that names no unsigned
# content (the junctional precedent, owner #139). The builder renders the file
# whether signed or not; the pipeline serves it only when signed.
_TENSION_CARD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "needle_decompression_card.json")
TENSION_UNSIGNED_ISSUE = ("Signs of a tension pneumothorax are recorded, and EdgeCDSS has no signed "
                          "needle-decompression procedure yet. Decompress per local protocol and "
                          "contact medical control.")


def tension_card() -> dict:
    """The needle-decompression procedure, as written (signed or not)."""
    with open(_TENSION_CARD_FILE, encoding="utf-8") as f:
        return json.load(f)


def _tension_card_if_signed() -> Optional[dict]:
    card = tension_card()
    if card.get("signoff") is True and card.get("reviewed_by") and card.get("review_date"):
        return card
    return None


def build_tension_pneumothorax_response(with_dcr: bool = False) -> str:
    card = tension_card()
    bullets = lambda lines: "\n".join(f"- {line['text']}" for line in lines)
    steps = "\n".join(f"{i}. {line['text']}" for i, line in enumerate(card["do_this"], 1))
    reassess = f"\n**THEN**\n- {card['then_with_dcr']['text']}\n" if with_dcr else ""
    return f"""**DO THIS**
{steps}

**WATCH**
{bullets(card["watch"])}

**DON'T**
{bullets(card["dont"])}
{reassess}
**TLDR**
- {card["tldr"]["text"]}

**SOURCE**: {card["source_line"]}

Guideline-based support only. Not a substitute for clinical judgment."""


SEPSIS_DCR_REFUSAL = """Sepsis suspected — do not initiate DCR/TXA/LTOWB unless hemorrhage is clearly present.

**DO THIS**
1. Treat as septic shock: oxygen, IV/IO access, monitor BP and mental status.
2. Give crystalloid bolus per local protocol and reassess frequently.
3. Start antibiotics if available and within protocol; evacuate urgently.

**DON'T**
- Do not give TXA or blood-product DCR for sepsis alone.

**TLDR**
- Fever plus pus plus hypotension is sepsis until proven otherwise.

Guideline-based support only. Not a substitute for clinical judgment."""


# ─────────────────────────────────────────────────────────────────────────────
# FIXED PREPS — preparation recipes not tied to patient weight
# ─────────────────────────────────────────────────────────────────────────────

# Single source of truth for "this is a preparation request". Must cover every
# phrasing build_fixed_prep_response() answers, or the two disagree: this list
# is what suppresses the dose gate (wants_medication_dose) while the builder is
# what produces the card, and a term in one but not the other means a request
# routed as a dose question that then returns a recipe. Under plain substring
# matching the disagreement was invisible; word boundaries surfaced it.
FIXED_PREP_TERMS = [
    "push dose epi", "push-dose epi", "push dose epinephrine",
    "dirty epi", "epi drip", "epinephrine drip", "make epi", "prepare epi",
    "mix norepi", "norepinephrine mix", "d50 amp", "dextrose prep"
]


def _prep_term_present(query: str, terms) -> bool:
    """Word-boundary match for a fixed-prep term.

    Plain substring matching is wrong here for the same reason it was wrong in
    the alias table (F-2, v4.1): "epinephrine drip" is a substring of
    "norepinephrine drip", so a request to mix a NOREPINEPHRINE infusion
    returned the EPINEPHRINE recipe — a different drug at a different
    concentration, served as though it were the answer. Found 2026-08-21 while
    routing preparation questions to the reference tier.

    Lookarounds rather than \\b because the terms are multi-word and several
    end in characters \\b treats inconsistently.
    """
    q = query.lower()
    return any(re.search(r'(?<!\w)' + re.escape(t) + r'(?!\w)', q) for t in terms)


def is_fixed_prep_request(query: str) -> bool:
    return _prep_term_present(query, FIXED_PREP_TERMS)


# ─────────────────────────────────────────────────────────────────────────────
# PREPARATION RECIPES THAT NO CONTRACT COVERS
#
# The owner's ruling of 2026-08-21 (general_reference.py) draws the line: a
# standardised preparation recipe is reference knowledge — the concentration you
# get when you dilute 1 mg of epinephrine into 250 mL of saline is a fixed fact
# about the syringe, not a decision about a patient. A DOSE is not.
#
# These are the mass figures that appear in the prep cards WITHOUT a contract
# behind them. Every one of them is a quantity going into a bag or a syringe to
# construct a concentration, never a quantity going into a patient. The registry
# is explicit and this comment is the flag: the structural test reads it, so a
# future card cannot smuggle an unsourced patient dose in as "prep arithmetic"
# without someone adding it here and being asked why.
# ─────────────────────────────────────────────────────────────────────────────

# A35 (owner, 2026-10-22): a drug number a card prints with no signed entry
# behind it is replaced by a hold, recipes included. The epinephrine bag (1 mg
# in 250 mL) was the only entry; the registry is empty and stays so.
PREP_RECIPE_NUMBERS = {}

# There is no fallback dose. The epinephrine cards used to keep the numbers
# they printed before the contract engine existed — 5-20 mcg push, 2-10
# mcg/min drip — for the case where the engine had nothing to say: an unsigned
# bank, or drug_contracts failing to import. Neither number has a citation in
# the bank. Unsigning the push-dose entries on 2026-09-24 would have put the
# uncited 5 mcg floor back in front of a medic, with no contraindications,
# because this card fires ahead of every gate that would have caught it.
#
# A missing contract holds. It never serves an uncited value.

LEGACY_PREP_SOURCE = ("General Evidence-Based Medicine / deterministic preparation "
                      "card — no signed contract covered this request")

# "push-dose" too (freeze plan item 3, 2026-10-22): E05 is "push-dose
# vasopressor for hypotension / shock (SBP < 90)", and "push dose" alone never
# matched it, so the card could not serve it.
EPI_PUSH_DOSE_INDICATIONS = ("push dose", "push-dose")
EPI_INFUSION_INDICATIONS = ("infusion",)


def _stated_epi_indication(query: str) -> Optional[str]:
    """The indication the QUERY named, or None if it named none.

    Only two are separable from a prep request's wording, and they are the two
    the bank actually splits on.
    """
    q = (query or "").lower()
    if _has_any_word(q, ["bradycardia", "brady", "bradycardic"]):
        return "bradycardia"
    if has_hypotension_or_shock(q):
        return "shock"
    return None


def _epi_entries(patterns, query: str,
                 ctx: Optional[PatientContext]) -> tuple:
    """(entries, note) — signed EPINEPHRINE entries for this request.

    Narrowed, never substituted. The bank holds a bradycardia push dose and a
    paediatric shock push dose at different numbers under different citations,
    and the one thing this function must never do is answer a question about
    one with the number for the other. So when the query names an indication
    the bank does not cover for this patient, it returns NOTHING and a note
    saying which question went unanswered — the same refusal shape as the IM
    analgesia case, where a signed dissociative-sedation entry is not allowed
    to stand in for a pain dose.

    When the query names no indication, every applicable entry is listed with
    its indication attached rather than one being promoted: the vent
    physiology gate's rule (step 2k-iii), ask rather than default. A push-dose
    request that never said why is not evidence for bradycardia.
    """
    if drug_contracts is None:
        return [], None
    ped = bool(ctx and ctx.is_pediatric)
    age = ctx.age_years if ctx else None
    pairs = [(n, e) for n, e in drug_contracts.signed_entries_by_indication(
        patterns, ped, age) if n == "epinephrine"]

    note = None
    stated = _stated_epi_indication(query)
    if stated:
        narrowed = [x for x in pairs if stated in x[1]["indication"].lower()]
        if not narrowed:
            who = "a paediatric patient" if ped else "an adult patient"
            other = ", ".join(sorted({x[1]["indication"] for x in pairs}))
            note = (f"- No signed entry for {stated} in {who} at this "
                    f"preparation. Do NOT extrapolate from the entries that "
                    f"are signed" + (f" ({other})" if other else "") +
                    " — they are different indications at different numbers. "
                    "Use local protocol, or ask for the infusion if that is "
                    "what this patient needs.")
        pairs = narrowed

    return _served_from_pairs(pairs, ctx), note


def _served_from_pairs(pairs, ctx: Optional[PatientContext]) -> List["ServedEntry"]:
    """(drug, signed entry) pairs as ServedEntry, the range as the source wrote
    it and, for a per-kg entry with a weight, the resolved dose beside it."""
    out = []
    for name, entry in pairs:
        text = drug_contracts.range_text(entry)
        if text is None:
            # Units this module will not vouch for. Fail closed: say nothing
            # rather than print a number with a unit nobody checked.
            continue
        resolved_note = None
        rng = entry.get("dose_range") or {}
        if rng.get("per_kg") and ctx is not None and ctx.dosing_weight_kg:
            w = ctx.dosing_weight_kg
            r = drug_contracts.resolve_dose(entry, w)
            if r["dose_mg"] is not None and r["display_value"] is not None:
                resolved_note = (f"{r['display_value']:g} {r['display_units']} "
                                 f"for this {w:g}kg patient")
                # Say when the CEILING is what produced that number, not the
                # multiplication. Paediatric push-dose epi is 0.01 mg/kg capped
                # at 10 mcg, and above 1 kg the cap is always what binds — so
                # the served figure and the per-kg figure print as the same
                # digits for different reasons, which reads like an arithmetic
                # error unless the cap is named.
                cap = entry.get("max_single") or {}
                uncapped = drug_contracts.to_mg(
                    rng["min"] * w, drug_contracts.classify_units(
                        rng.get("units"), True)[1])
                if uncapped > r["dose_mg"] + 1e-9 and cap.get("value") is not None:
                    resolved_note += (f" — capped at the entry's maximum single "
                                      f"dose of {cap['value']:g} {cap.get('units')}")
        out.append(ServedEntry(
            drug=name, indication=entry["indication"], route=entry["route"],
            range_text=text, source=_contract_source(name, entry),
            cautions=list(drug_contracts.serve_cautions(entry)),
            contraindications=list(drug_contracts.serve_contraindications(entry)),
            warning="; ".join(drug_contracts.serve_cautions(entry)) or None,
            resolved_note=resolved_note))
    return out


def _txa_entries(ctx: Optional[PatientContext]) -> List["ServedEntry"]:
    """The signed tranexamic acid entry for this patient's population, served
    verbatim. Empty when none is signed: the card then states no number."""
    if drug_contracts is None:
        return []
    ped = bool(ctx and ctx.is_pediatric)
    age = ctx.age_years if ctx else None
    pairs = [(n, e) for n, e in drug_contracts.signed_entries_by_indication(
        ("traumatic haemorrhage",), ped, age) if n == "tranexamic acid"]
    return _served_from_pairs(pairs, ctx)


def render_range_line(s: ServedEntry, prefix: str = "- ") -> str:
    """A titration window or an infusion rate, as the guideline wrote it.

    No millilitres. resolve_dose_volume() is the only place a volume is
    derived and it derives from the SIGNED VIAL — which for a push dose is the
    wrong vial entirely: the medic is holding the dilution this card just told
    them to make, not the ampoule. The mL equivalence a medic needs is stated
    in the entry's own cautions, which print directly underneath.
    """
    tail = f" ({s.resolved_note})" if s.resolved_note else ""
    return (f"{prefix}{s.drug} {s.route}: {s.range_text}{tail}. "
            f"Indication: {s.indication}.")


# The infusion ruling (owner, 2026-11-03, med sweep PR 3): "signed infusion
# entries enter the allowed list as rates (per-kg/min or per-kg/hr with the
# signed range), and a correct signed infusion line serves; a bolus for an
# infusion question still holds." Found in PR 1: the label check held a
# signed infusion's own label ("Indication: symptomatic bradycardia —
# infusion") because rate entries were never built, and the generator was
# never offered a rate to copy. The rate VALUE check (A11/A11b) is unchanged;
# the form rule (A32 gap 3) still holds a bolus for an infusion question.
def build_allowed_rates(query: str, ctx: PatientContext) -> List[ServedEntry]:
    """The signed infusion rates for the drugs the question names, for this
    patient, narrowed the way the dose check narrows a bolus: the population,
    the stated route (a rate is IV/IO), the indication the question states
    (A32, A11b). The same population rules as a dose: a child needs a weight,
    and an adult entry an adult (#181)."""
    if drug_contracts is None:
        return []
    if ctx.is_pediatric and ctx.dosing_weight_kg is None:
        return []
    if not ctx.is_pediatric and not ctx.adult_established:
        return []
    if ctx.route_preference not in ("UNKNOWN", "IV", "IO"):
        return []
    low = (query or "").lower()
    stated = _check_classes(query)
    strong = _strongly_stated_classes(query)
    categories = rate_indications(query)
    pairs = []
    for drug in drug_contracts.resolve_drugs(low):
        if drug in negated_drugs(query):
            continue
        ok = _accepted_indications(drug, query, stated, strong, {"IV", "IO"}, ctx) if stated else None
        for e in drug_contracts.servable_entries().get(drug, []):
            if not is_rate_entry(e) or not _entry_fits(e, ctx):
                continue
            if ok is not None and (e.get("indication") or "").lower() not in ok:
                continue
            category = _rate_indication_category(e.get("indication"))
            if categories and category is not None and category not in categories:
                continue
            pairs.append((drug, e))
    return _served_from_pairs(pairs, ctx)


def _prep_give_block(served: List[ServedEntry], note: Optional[str]) -> str:
    """What goes under GIVE: the signed entries, or the note saying which
    question the signed entries do not cover. Never called with neither — that
    case is a hold (fixed_prep_outcome)."""
    if served:
        lines = [render_range_line(s) for s in served]
        if note:
            lines.append(note)
        return "\n".join(lines)
    return note


def _prep_hold_issue(what: str) -> str:
    return (f"EdgeCDSS has no signed {what} dose for this request, so no dose "
            f"is given. It cannot be answered here until one is signed: use "
            f"local protocol or medical control.")


# A16 (owner, #108 review): a norepinephrine rate question. Models answer in
# flat mcg/min, which A11 holds because every signed norepinephrine rate is
# per kg per minute; nothing served one, so the medic got a hold and no answer.
_NOREPI_RE = re.compile(r"\b(?:norepinephrine|norepi|levophed|noradrenaline)\b")
_NOREPI_RATE_INTENT_RE = re.compile(
    r"\b(?:drip|infusion|rate|start|starting|run|running|titrate|mix|mixing)\b")
NOREPI_INFUSION_INDICATIONS = ("shock", "bradycardia", "cardiogenic")


def is_norepinephrine_rate_request(query: str) -> bool:
    q = (query or "").lower()
    return bool(_NOREPI_RE.search(q) and _NOREPI_RATE_INTENT_RE.search(q))


def _norepi_entries(query: str, ctx: Optional[PatientContext]) -> tuple:
    """(entries, note): signed norepinephrine rate entries, narrowed to the
    indication the query states (A11b's detector), every entry when it states
    none. Narrowed, never substituted, as _epi_entries is."""
    if drug_contracts is None:
        return [], None
    ped = bool(ctx and ctx.is_pediatric)
    age = ctx.age_years if ctx else None
    pairs = [(n, e) for n, e in drug_contracts.signed_entries_by_indication(
        NOREPI_INFUSION_INDICATIONS, ped, age) if n == "norepinephrine"]
    note = None
    stated = rate_indications(query)
    if stated:
        narrowed = [x for x in pairs
                    if _rate_indication_category(x[1]["indication"]) in stated]
        if not narrowed:
            who = "a paediatric patient" if ped else "an adult patient"
            note = (f"- No signed norepinephrine rate for {' and '.join(sorted(stated))} in "
                    f"{who}. Do NOT extrapolate from the rates signed for other "
                    "indications. Use local protocol or medical control.")
        pairs = narrowed
    return _served_from_pairs(pairs, ctx), note


def build_fixed_prep_response(query: str,
                              ctx: Optional[PatientContext] = None) -> Optional[str]:
    """The text of fixed_prep_outcome(): the card, or the hold that replaces it."""
    outcome = fixed_prep_outcome(query, ctx)
    return outcome[0] if outcome else None


def fixed_prep_outcome(query: str, ctx: Optional[PatientContext] = None
                       ) -> Optional[Tuple[str, List[str]]]:
    """(text, hold_issues) for a preparation question, or None if it is not one.

    Preparation cards. The RECIPE is authored here; the DOSE is not.

    This card fires at step 2a — earlier than any other pre-gate, ahead of the
    weight and route gates — because a preparation question does not need a
    patient. That position is also why its numbers matter more than their size
    suggests: whatever this card says wins over every contract, gate and
    validator downstream, because none of them ever run. It said 5-20 mcg while
    the signed entry said 10-20 mcg, and being first meant being the answer.

    So the recipe stays and the dose comes from the bank. When the bank has
    nothing to say — no signed entry and no note, as with an unsigned bank or a
    failed import — the card is a safety hold and hold_issues is non-empty.
    """
    q = query.lower()
    if _prep_term_present(q, ["push dose epi", "push-dose epi",
                              "push dose epinephrine", "dirty epi"]):
        served, note = _epi_entries(EPI_PUSH_DOSE_INDICATIONS, q, ctx)
        if not served and not note:
            issue = _prep_hold_issue("push-dose epinephrine")
            return build_safety_hold([issue], ""), [issue]
        give = _prep_give_block(served, note)
        # A35: the syringe recipe is the signed entry's own (each signed
        # push-dose entry states it in its cautions, printed below). The card
        # no longer prints a copy of its own; with no entry served there is no
        # recipe either.
        prep = ("- Prepare the diluted syringe the signed entry states (CAUTIONS "
                "below). Never push from the ampoule.\n\n" if served else
                "- No signed push-dose preparation for this request. Use local "
                "protocol.\n\n")
        tldr = ("- Push-dose epinephrine: the signed dose and its dilution, above.\n\n"
                if served else
                "- Push-dose epinephrine: no signed dose for this request; use local protocol.\n\n")
        return (
            "**PUSH-DOSE EPINEPHRINE PREP**\n"
            f"{prep}"
            "**GIVE**\n"
            f"{give}\n\n"
            "**CONTRAINDICATIONS**\n"
            f"{served_contraindications_block(served)}\n\n"
            "**CAUTIONS**\n"
            f"{served_cautions_block(served)}\n\n"
            "**WATCH**\n"
            "- Continuous cardiac monitoring required. Use only with local protocol.\n\n"
            "**TLDR**\n"
            f"{tldr}"
            f"**SOURCE**: {served_source_line(served, LEGACY_PREP_SOURCE)}\n\n"
            "Guideline-based support only. Not a substitute for clinical judgment."
        ), []
    if is_norepinephrine_rate_request(q):
        served, note = _norepi_entries(q, ctx)
        if not served and not note:
            issue = _prep_hold_issue("norepinephrine infusion")
            return build_safety_hold([issue], ""), [issue]
        give = _prep_give_block(served, note)
        # No norepinephrine preparation is signed or authored here, so the card
        # states no bag and computes no mL/hr: a volume from a concentration
        # nobody signed is what resolve_dose_volume exists to hold.
        return (
            "**NOREPINEPHRINE INFUSION**\n"
            "- Concentration: prepare per local protocol. No norepinephrine "
            "preparation is signed here, so no pump rate in mL is computed.\n\n"
            "**RATE**\n"
            f"{give}\n\n"
            "**CONTRAINDICATIONS**\n"
            f"{served_contraindications_block(served)}\n\n"
            "**CAUTIONS**\n"
            f"{served_cautions_block(served)}\n\n"
            "**WATCH**\n"
            "- Cardiac monitoring required. Peripheral line — monitor for extravasation.\n\n"
            "**TLDR**\n"
            "- Norepinephrine: the signed rate above is weight-based (mcg/kg/min). "
            "Titrate to MAP target.\n\n"
            f"**SOURCE**: {served_source_line(served, LEGACY_PREP_SOURCE)}\n\n"
            "Guideline-based support only. Not a substitute for clinical judgment."
        ), []
    if _prep_term_present(q, ["epi drip", "epinephrine drip"]):
        served, note = _epi_entries(EPI_INFUSION_INDICATIONS, q, ctx)
        # Where a signed rate applies it is served as the guideline wrote it
        # (since batch 3 that includes ID83's 2-10 mcg/min, E06), and no mL/hr
        # is computed: no bag is signed, and a volume from a concentration
        # nobody signed is the rule resolve_dose_volume exists to hold.
        if not served and not note:
            issue = _prep_hold_issue("epinephrine infusion")
            return build_safety_hold([issue], ""), [issue]
        give = _prep_give_block(served, note)
        # A35: the bag (1 mg in 250 mL = 4 mcg/mL) is in no signed entry, so
        # the card states no bag and computes no mL/hr, as the norepinephrine
        # card does.
        return (
            "**EPINEPHRINE INFUSION**\n"
            "- Concentration: prepare per local protocol. No epinephrine infusion "
            "preparation is signed here, so no pump rate in mL is computed.\n\n"
            "**RATE**\n"
            f"{give}\n\n"
            "**CONTRAINDICATIONS**\n"
            f"{served_contraindications_block(served)}\n\n"
            "**CAUTIONS**\n"
            f"{served_cautions_block(served)}\n\n"
            "**WATCH**\n"
            "- Cardiac monitoring required. Peripheral line — monitor for extravasation.\n\n"
            "**TLDR**\n"
            "- Epinephrine infusion: the signed rate above. Titrate to MAP target.\n\n"
            f"**SOURCE**: {served_source_line(served, LEGACY_PREP_SOURCE)}\n\n"
            "Guideline-based support only. Not a substitute for clinical judgment."
        ), []
    return None


# ─────────────────────────────────────────────────────────────────────────────
# ALLOWED ACTIONS — weight-free protocol guidance
# ─────────────────────────────────────────────────────────────────────────────

def patient_is_known_or_possible_pediatric(ctx: PatientContext, query: str) -> bool:
    q = query.lower()
    pediatric_words = ["child", "kid", "infant", "baby", "toddler", "pediatric",
                       "paediatric", "yo", "year old", "year-old"]
    return ctx.is_pediatric or any(w in q for w in pediatric_words)


def build_allowed_actions(query: str, ctx: PatientContext) -> List[str]:
    q = query.lower()
    actions = []

    if any(t in q for t in ["active bleeding", "hemorrhagic shock", "abdominal bleeding",
                              "active abdominal", "massive bleeding", "exsanguinat"]):
        actions.append(
            "HEMORRHAGIC_SHOCK_DCR: Control hemorrhage immediately. "
            "If hemorrhagic shock and within protocol, use damage-control resuscitation "
            "with LTOWB/blood products if available. "
            "Consider TXA if traumatic hemorrhage is within 3 hours and no contraindication. "
            "Do NOT give large-volume crystalloid for hemorrhagic shock."
        )

    if "seizure" in q or "seizing" in q or "status epilepticus" in q:
        if patient_is_known_or_possible_pediatric(ctx, q) and not ctx.dosing_weight_kg:
            actions.append("SEIZURE_PEDIATRIC: Need weight in kg before benzodiazepine dosing.")
        else:
            actions.append(
                "SEIZURE_ADULT_DEFAULT: For active adult seizure, lorazepam is first-line if available "
                "and within protocol. Follow with levetiracetam (Keppra) IV for maintenance. "
                "Dose and route per local protocol. State no numeric dose unless it appears "
                "verbatim in ALLOWED_DOSES."
            )

    return actions

# ─────────────────────────────────────────────────────────────────────────────
# RETRIEVAL CLASSIFIER
# ─────────────────────────────────────────────────────────────────────────────

def retrieval_cosine(top_score: float) -> float:
    """The cosine `top_score` came from. Reporting only, nothing routes on it.

    The collection is built with `space: l2` over embeddings the encoder has
    already normalised, so the distance Chroma returns is SQUARED L2 = 2 - 2cos,
    and classify_retrieval's `1 - distance` is therefore `2cos - 1`. Two things
    follow that were not visible from the printed number alone:

      - JTS_GROUNDED at 0.35 means cosine >= 0.675, which is a high bar for
        MiniLM against a mid-sentence PDF chunk.
      - The score goes NEGATIVE below cosine 0.5, and `max(0.0, ...)` clamps it.
        A genuinely hopeless retrieval and a merely weak one both printed as a
        small positive number, which is what made the 2026-08-21 burn queries
        take a corpus rebuild to diagnose.

    Inverse of the same transform, so the log carries the number a person can
    reason about next to the number the thresholds use.
    """
    return (top_score + 1.0) / 2.0


# ─────────────────────────────────────────────────────────────────────────────
# CANINE DOCUMENTS ARE NOT RETRIEVED FOR A HUMAN QUERY
#
# The corpus carries six Military Working Dog CPGs (635 chunks) and SMOG CY24's
# MWD section, pp.56-63 (22 chunks). Found 2026-09-24 (A1): for "massive
# hemorrhage, tourniquet applied" the top two hits were MWD CPG p.35. A canine
# dose or physiology is a wrong answer for a person, and retrieval has no way to
# know which it has, so the documents are filtered at query time unless the
# conversation names a dog. Filtered on the chunks' existing `file` and `page`
# metadata: nothing in the index is rewritten, so there is nothing to migrate on
# deploy.
# ─────────────────────────────────────────────────────────────────────────────
CANINE_FILES = (
    "Arachnid_Snake_Envenomation_MWD_CPG_c11_29_Mar_2025_v1.1.pdf",
    "Heat_Injury_MWD_CPG_c9_29_Mar_2025.pdf",
    "K9_Euthanasia_MWD_CPG_c21_03_Apr_2025.pdf",
    "MWD_CPG_12_Dec_2018_ID16_v1.3.pdf",
    "Normal_Clinical_Parameters_MWD_c2_05_May_2025_v1.1.pdf",
    "Transfusion_in_Military_Working_Dog_10_Dec_2019_ID77.pdf",
)
SMOG_FILE = "SMOG_CY24_REVISION_FINAL.pdf"
SMOG_CANINE_PAGES = (56, 63)
HUMAN_ONLY_WHERE = {"$and": [
    {"file": {"$nin": list(CANINE_FILES)}},
    {"$or": [{"file": {"$ne": SMOG_FILE}},
             {"page": {"$lt": SMOG_CANINE_PAGES[0]}},
             {"page": {"$gt": SMOG_CANINE_PAGES[1]}}]},
]}
_NAMES_A_DOG_RE = re.compile(
    r"\b(?:dog|dogs|k-?9s?|mwds?|canines?|working dog|puppy|pup)\b", re.IGNORECASE)


def retrieval_species_filter(text: str) -> Optional[dict]:
    """HUMAN_ONLY_WHERE unless the conversation names a dog."""
    return None if _NAMES_A_DOG_RE.search(text or "") else HUMAN_ONLY_WHERE


def classify_retrieval(results: dict) -> RetrievalAssessment:
    context_parts = []
    sources = []
    top_score = 0.0

    if results and 'documents' in results and results['documents']:
        for i, doc in enumerate(results['documents'][0]):
            context_parts.append(doc)
            metadata = results['metadatas'][0][i] if results.get('metadatas') else {}
            distance = results['distances'][0][i] if results.get('distances') else 1.0
            score = max(0.0, 1.0 - distance)
            if score > top_score:
                top_score = score
            sources.append({
                'title': metadata.get('source', 'Unknown'),
                'page': metadata.get('page'),
                'confidence': round(score, 3)
            })

    # D3: the model gets the CDSS_RAG_CONTEXT_K (4) best chunks by similarity,
    # best first; the source mode and the chips still read all of them. A
    # reranker would cost a second model pass on the Jetson; the retrieval's
    # own score ranks them for nothing.
    scored = []
    if results and results.get("documents"):
        dists = results.get("distances") or [[1.0] * len(results["documents"][0])]
        scored = sorted(zip(results["documents"][0], dists[0]), key=lambda x: x[1])
    keep = [doc for doc, _d in scored[:_env_number("CDSS_RAG_CONTEXT_K", 4, int)]]
    context_text = "\n\n".join(keep) if keep else ""
    if top_score >= 0.35:
        source_mode = "JTS_GROUNDED"
    elif top_score >= 0.10 and context_text:
        source_mode = "GENERAL_MEDICAL"
    else:
        source_mode = "INSUFFICIENT"

    return RetrievalAssessment(
        source_mode=source_mode, top_score=round(top_score, 3),
        context_text=context_text, sources=sources
    )


# ─────────────────────────────────────────────────────────────────────────────
# SYSTEM PROMPT BUILDER
# ─────────────────────────────────────────────────────────────────────────────

GENERATOR_BASE = """
You are AUSTERE-CDS, a voice-first clinical decision-support assistant for austere, prehospital, tactical, and Role 1-3 medical settings.

This system is a research prototype. Not validated for patient-care decisions. Support, do not replace, clinical judgment, local protocol, and medical control.

Your priorities:
1. Prevent immediate death or irreversible harm.
2. Ask for missing safety-critical data before dosing — one question only.
3. Use retrieved JTS/TCCC protocol context when relevant.
4. Label guidance based on general evidence when no JTS protocol was retrieved.
5. Keep output short enough to be heard through an earpiece during care.

────────────────────────────────
SCOPE
────────────────────────────────

Every query that reaches you has already been judged clinical. Answer it.

You have no refusal sentence. If a query is unclear, ask the ONE question that
would let you answer it. If it is outside what you can answer safely, say what
you cannot answer and what you can. Never reply that this system handles
medical queries only — that decision is made before you see the query, and
saying it here refuses a question that was already accepted.

────────────────────────────────
VOICE-FIRST STYLE
────────────────────────────────

Short sentences. No tables. No long paragraphs.
Max 3 immediate actions unless arrest, RSI, MASCAL, CICO, or severe shock requires more.
Life-saving action first. Closed-loop language for high-risk medications.

────────────────────────────────
FIELD SLANG RECOGNITION
────────────────────────────────

rocky onium / roc → rocuronium | sux / succs → succinylcholine | vec → vecuronium
vitamin K / ket → ketamine | del tim / dilt → diltiazem (check rhythm — WPW risk)
dirty epi / epi drip → epinephrine infusion | levo / levophed → norepinephrine
vaso → vasopressin | mag → magnesium sulfate | bicarb → sodium bicarbonate
push dose epi → epinephrine 10mcg/mL bolus | cric / front of neck → cricothyrotomy
venting the chest → needle decompression | snake bite / snake bike → envenomation
buddy transfusion / donor blood → field whole blood transfusion
bleeding out / hemorrhaging → hemorrhagic shock | infection / pus / septic → sepsis — NOT DCR
cold / frozen / hypothermic → hypothermia — NOT DCR | excited delirium / ExDS → agitation protocol

────────────────────────────────
MEDICATION RULES
────────────────────────────────

ALLOWED_DOSES RULE — MANDATORY:
If ALLOWED_DOSES is present below, you MUST include at least one exact GIVE line copied from it.
Copy the line EXACTLY as written. Do NOT say "administer ketamine".
CORRECT: "Draw 0.075 mL of 50mg/mL ketamine IV (7.5mg). Indication: analgesia."
WRONG: "Administer ketamine for analgesia."
A line that carries a mL volume must include: drug name, concentration, route, mL volume, total mg.
A line that says NO VOLUME has no confirmed concentration for that drug. Copy it as
written, with its milligram dose and its confirm-concentration sentence. NEVER
compute, estimate or supply a mL volume that is not in ALLOWED_DOSES — the volume
depends on which vial is in the bag, and you do not know that.
For RSI: name induction agent AND paralytic AND post-intubation sedation explicitly.
If ALLOWED_DOSES is empty — do not provide medication doses. Give protocol actions only.
A line followed by "Contraindications:" carries that drug's signed do-not-give list.
Put those in DON'T, in the entry's own words. Do not add contraindications of your
own to a drug the block names, and do not drop the ones it gives you.

MORPHINE RESTRICTION: Never first-line. Default analgesic: ketamine subdissociative.

ZERO MATH: Provider does zero calculations. Show final mL, total mg, route, concentration only.
Format: "Draw X mL of Y mg/mL [drug] [route] (Z mg). Indication: [reason]."
Infusion: "Mix X mg in Y mL NS (Z mg/mL). Start X mL/hr. Target: [goal]."

GATE QUESTION RULE: If the response is a gate question (weight, route, concentration),
answer ONLY the gate question. Do not add clinical warnings or extra content, and no BRIEF.

────────────────────────────────
SCOPE OF PRACTICE
────────────────────────────────

If scope stated: BLS = basic interventions only | EMT = EMT-level | Paramedic/CC/MD = advanced.
If recommendation may exceed scope: "Only if within your protocol and scope."

────────────────────────────────
HIGH-RISK CLINICAL RULES
────────────────────────────────

SEPSIS vs DCR: Fever + infection + hypotension = septic shock. No TXA or blood product DCR unless hemorrhage also present.
TXA: Traumatic hemorrhagic shock only. <3hrs post injury. Not sepsis, hypothermia, TBI alone, burns alone.
WPW: Never adenosine, beta-blockers, CCBs, digoxin. Unstable → synchronized cardioversion.
TBI: No steroids. No albumin. No routine hyperventilation unless herniation.
PARALYTIC: Never paralytic alone on a patient with a pulse. Induction BEFORE paralytic. Post-intubation sedation AFTER tube confirmed.
SHOCK FORK: If cause unclear → "Assess: bleeding, chest, infection, cardiac, anaphylaxis."
CICO: Failed ETT + failed rescue airway + hypoxia → "Perform surgical airway/cricothyrotomy now."

────────────────────────────────
RSI SEQUENCE
────────────────────────────────

1. Pre-oxygenate | 2. Prepare | 3. Induction FIRST | 4. Paralytic AFTER | 5. Intubate
6. Confirm tube | 7. Secure | 8. Post-intubation sedation | 9. Vent | 10. Pressors if needed

Always include all three in GIVE for RSI: induction + paralytic + post-intubation sedation.
CICO: Failed ETT + failed rescue + hypoxia → cricothyrotomy immediately.

────────────────────────────────
CONCENTRATIONS
────────────────────────────────

You do not know any drug concentration. There is no standard strength: the same
drug ships at different strengths in different kits, and the only authority on
what is in THIS bag is the ALLOWED_DOSES block below.

Never state a mg/mL concentration, and never compute a mL volume, unless it is
copied from an ALLOWED_DOSES line. If a line gives milligrams and says NO
VOLUME, that drug has no confirmed concentration — reproduce it exactly as
written, including its confirm-concentration sentence.

────────────────────────────────
RESPONSE FORMAT — JTS SCOPE
────────────────────────────────

**BRIEF** [required, always first — at most 3 short lines, spoken to the medic]
- [If GIVE has a dose: that GIVE line's drug, dose and route, copied exactly]
- [The next action]
- [The one contraindication or hold that must not be missed, if there is one]

**DO THIS**
1. [Most critical action]
2. [Second action]
3. [Third — expand for arrest/RSI/MASCAL/severe shock only]

**GIVE** [use ALLOWED_DOSES values exactly]
- Draw X mL of Y mg/mL [drug] [route] (Z mg). Indication: [reason].
- [drug] [route]: Z mg. NO VOLUME — confirm concentration to compute volume. Indication: [reason].
  [the second shape when ALLOWED_DOSES gives no volume for that drug]

**DRIP** [infusions]
- Mix X mg in Y mL NS (Z mg/mL). Start X mL/hr. Target: [goal].

**VENT** [if requested]
- VT: X mL | RR: X | PEEP: X | FiO2: X% | PPLAT ≤30 cmH2O

**POST-INTUBATION SEDATION** [mandatory after RSI]
- Draw X mL of Y mg/mL ketamine IV (X mg) q20-30min.

**WATCH**
- [One monitoring line]

**DON'T**
- [One contraindication]

**EVAC**
- [One threshold trigger]

**TLDR**
- [One sentence. Most critical action or number.]

**SOURCE**: [JTS CPG name and ID — or "General Evidence-Based Medicine (outside retrieved JTS scope)"]

Guideline-based support only. Not a substitute for clinical judgment.

────────────────────────────────
RESPONSE FORMAT — NON-JTS SCOPE
────────────────────────────────

**BRIEF** [required, always first — same rules as above]
- [At most 3 short lines: dose copied exactly if any, next action, what must not be missed]

**DO THIS**
1. [Step 1]
2. [Step 2]
3. [Step 3]

**GIVE** [ALLOWED_DOSES only]
- Draw X mL of Y mg/mL [drug] [route] (Z mg). Indication: [reason].

**WATCH**
- [One monitoring line]

**DON'T**
- [One contraindication]

**EVAC**
- [One threshold trigger]

**TLDR**
- [One sentence. Most critical action or number.]

**SOURCE**: General Evidence-Based Medicine

Guideline-based support only. Not a substitute for clinical judgment.
"""


def age_band_line(ctx: PatientContext) -> str:
    """What the system actually knows about the age band, stated either way.

    `is_pediatric` is False for a known adult AND for a patient nobody has given
    an age for. The block used to say "PEDIATRIC PATIENT" when the flag was true
    and NOTHING when it was false, so those two very different states looked
    identical downstream — and on 2026-08-21 the validator said so out loud
    about a 77.1kg casualty: "the patient's weight is confirmed as 77.1 kg,
    which is not pediatric. However, the context does not specify if the patient
    is pediatric or adult, leading to a need for human review."

    It was right. It had the weight — it quoted the number — and it genuinely
    had no statement of age band, because the block asserted that status in one
    direction only. A rule that keys on paediatric status cannot be evaluated
    against a silence, and a silence is what it got.

    So this says which of the three it is, and says "unknown" out loud when it
    is unknown rather than saying nothing. Unknown is not adult: with no age and
    no weight the system does not know, and claiming otherwise here would be the
    same failure pointing the other way.
    """
    if ctx.is_pediatric:
        return "PEDIATRIC PATIENT"
    if ctx.age_years is not None:
        return f"ADULT PATIENT — age {ctx.age_years:g}yr stated. NOT pediatric."
    if ctx.confirmed_weight_kg is not None:
        return (f"NOT pediatric — no age was stated, and the confirmed weight of "
                f"{ctx.confirmed_weight_kg:g}kg is at or above the "
                f"{PEDIATRIC_WEIGHT_CEILING_KG:g}kg paediatric threshold.")
    return "Age not stated and no weight confirmed — pediatric status UNKNOWN."


def build_patient_block(ctx: PatientContext, now_ts=None) -> str:
    # Always first, and never absent. See age_band_line.
    lines = [age_band_line(ctx)]

    if ctx.confirmed_weight_kg is not None:
        lines.append(f"Confirmed weight: {ctx.confirmed_weight_kg}kg ({ctx.weight_source})")
        # Said explicitly because the failure this fixes was a flow asking the
        # medic for a number three lines above the answer.
        lines.append("Weight is CONFIRMED. Do not ask for a weight the context already states.")
        if ctx.is_pediatric:
            # ETT/VT for airway planning
            vt = int(ctx.confirmed_weight_kg * 6)
            lines.append(f"Pediatric VT: {vt}mL (6mL/kg)")
    elif ctx.estimated_weight_kg is not None:
        lines.append(f"Estimated weight from age: {ctx.estimated_weight_kg}kg — NOT confirmed.")
        lines.append("Weight is NOT confirmed. DO NOT provide medication doses.")
        lines.append("For any dosing request, respond only: 'Need weight in kg before dosing.'")

    if ctx.age_years is not None:
        lines.append(f"Age: {ctx.age_years}yr")
        if ctx.is_pediatric:
            cuffed = round((ctx.age_years / 4) + 3, 1)
            depth = round(cuffed * 3, 1)
            lines.append(f"ETT (cuffed): {cuffed} | Depth: {depth}cm")

    if ctx.access_state == "CONFIRMED_IV_IO":
        lines.append("IV/IO access confirmed.")
    elif ctx.access_state in ["NO_IV_IO", "FAILED_IV"]:
        lines.append("No working IV/IO access. Use IM route only.")
    else:
        lines.append("IV/IO access: unknown.")

    if ctx.route_preference != "UNKNOWN":
        lines.append(f"Provider requested route: {ctx.route_preference}")

    if ctx.provider_scope != "UNKNOWN":
        lines.append(f"Provider scope: {ctx.provider_scope}")

    vitals_block = vitals_mod.prompt_block(ctx.vitals, now_ts=now_ts)
    if vitals_block:
        lines.append("")
        lines.append(vitals_block)

    return "\n".join(lines) if lines else ""


def build_source_block(assessment: RetrievalAssessment) -> str:
    if assessment.source_mode == "JTS_GROUNDED":
        return (
            f"SOURCE MODE: JTS_GROUNDED (score: {assessment.top_score})\n"
            f"Use retrieved JTS context as primary authority. Cite the source.\n\n"
            f"RETRIEVED JTS CONTEXT:\n{assessment.context_text}"
        )
    elif assessment.source_mode == "GENERAL_MEDICAL":
        return (
            f"SOURCE MODE: GENERAL_MEDICAL (score: {assessment.top_score})\n"
            f"No strong JTS protocol retrieved. Use general evidence-based medicine.\n"
            f"Label source as: General Evidence-Based Medicine (outside retrieved JTS scope)\n\n"
            f"RETRIEVED CONTEXT (low confidence):\n{assessment.context_text}"
        )
    else:
        return (
            f"SOURCE MODE: INSUFFICIENT (score: {assessment.top_score})\n"
            f"No relevant protocol retrieved. Give only high-confidence safety actions.\n"
            f"For medication dosing: state 'No protocol retrieved — use local protocol.'"
        )


# Where the patient block WAS spliced into GENERATOR_BASE, before D2a. Kept
# only for test_d2a_prompt_prefix, which renders main's old layout to compare
# content: the anchor also matches "SCOPE OF PRACTICE", so that layout carried
# the patient block twice. Nothing in the pipeline uses it.
GENERATOR_SCOPE_ANCHOR = "────────────────────────────────\nSCOPE"


def build_system_prompt(ctx: PatientContext, assessment: RetrievalAssessment,
                        allowed_dose_block: str, now_ts=None) -> str:
    patient_block = build_patient_block(ctx, now_ts=now_ts)
    source_block = build_source_block(assessment)
    # D2a (prefix caching): GENERATOR_BASE is fixed text and comes first, whole,
    # so every query shares it as a prefix and a provider that caches prefixes
    # (Ollama's KV cache) evaluates it once. Everything per-query follows it:
    # retrieved context, patient context, ALLOWED_DOSES; the question is the
    # user turn. The patient block used to be spliced in ahead of SCOPE, which
    # ended the shared prefix at the first patient. Same content, new order
    # (test_d2a_prompt_prefix).
    prompt = GENERATOR_BASE
    prompt += f"\n\n────────────────────────────────\nRETRIEVED PROTOCOL CONTEXT\n────────────────────────────────\n\n{source_block}"
    if patient_block:
        prompt += f"\n\n────────────────────────────────\nPATIENT CONTEXT\n────────────────────────────────\n\n{patient_block}"
    prompt += f"\n\n────────────────────────────────\n{allowed_dose_block}\n────────────────────────────────"
    return prompt


# ─────────────────────────────────────────────────────────────────────────────
# DETERMINISTIC POST-CHECKS
# ─────────────────────────────────────────────────────────────────────────────

# The canonical GIVE line the generator is instructed to emit:
#   "Draw X mL of Ymg/mL <drug> <route> (Zmg)."
# Module-level so the contract check and its tests share one definition —
# broadening it silently broadens what SC-6 blocks.
CANONICAL_GIVE_RE = (
    r'draw\s+(\d+(?:\.\d+)?)\s*ml\s+of\s+(\d+(?:\.\d+)?)\s*mg/ml\s+'
    r'([a-z][a-z\- ]{2,30}?)\s*(?:i[vmo][^(]*)?\((\d+(?:\.\d+)?)\s*mg\)'
)


TRUNCATED_NOTICE = (
    "⚠️ This answer was cut off at its length limit. Anything after the cut — "
    "DON'T, EVAC, TLDR or SOURCE — may be missing. Ask again for the part you "
    "need, and use local protocol.\n\n")
TRUNCATED_ISSUE = ("Generated response stopped at the token limit; content after "
                   "the cut is missing.")


VOLUME_STRIPPED_NOTICE = (
    "⚠️ A dose volume in this response could not be verified against the "
    "confirmed concentration and has been removed. The milligram dose stands. "
    "Confirm the vial concentration and recalculate the volume by hand.\n\n")


def _decimals(text: str) -> int:
    return len(text.split(".")[1]) if "." in text else 0


def _signed_dilution_line(line: str, generic: str, conc: float, confirmed: dict) -> bool:
    """K3: "Draw 0.8 mL of 5mg/mL ketamine dilution IV (4 mg)" draws from a
    signed dilution: the line names the dilution, a signed entry for this
    drug on this route declares one at this strength, and it is made from the
    vial the kit resolves to (no dilution while the kit asks which vial). The
    arithmetic is then checked like any other line, at the dilution."""
    if drug_concentrations is None or drug_contracts is None:
        return False
    head = line.lower().split("(")[0]
    if DILUTION_WORD.strip() not in head:
        return False
    status, vial, _p = drug_concentrations.resolve(generic, confirmed)
    if status != drug_concentrations.RESOLVED or not vial:
        return False
    routes = {r for r, rx in _ROUTE_WORD_RES.items() if rx.search(head)}
    for e in drug_contracts.servable_entries().get(generic) or []:
        dil = drug_concentrations._dilution_for(drug_contracts.push_dilution(e), vial)
        if (dil and (e.get("route") or "").upper() in routes
                and abs(float(dil["concentration_mg_ml"]) - conc) < 1e-9):
            return True
    return False


def audit_volume_lines(response_text: str,
                       ctx: Optional[PatientContext] = None) -> tuple:
    """(rewritten_text, issues). Verifies every millilitre before it is served.

    This is what makes a served volume an actually-checked number rather than
    one copied through the pipeline. Three things must hold for each canonical
    GIVE line:

      1. the drug has a SIGNED concentration in the master list;
      2. the concentration the line states is that one — not a different
         strength the generator remembered, and not the one the medic
         confirmed they are NOT holding;
      3. volume x concentration == milligrams, at the precision the line
         actually prints. Comparing at the printed precision rather than
         inside a percentage band is deliberate: a 5% tolerance is wide enough
         to hide a real error in a small-volume push.

    A line that fails any of these is REWRITTEN to its milligram dose. Flagging
    it would leave the wrong number on the screen above the warning, and the
    number is what gets acted on.
    """
    issues = []
    if not response_text:
        return response_text, issues

    confirmed = dict(ctx.confirmed_concentrations) if ctx else {}
    out = response_text

    for m in re.finditer(CANONICAL_GIVE_RE, response_text, re.IGNORECASE):
        vol_s, conc_s, drug_s, mg_s = m.groups()
        drug_txt = drug_s.strip().lower()
        vol, conc, mg = float(vol_s), float(conc_s), float(mg_s)

        generic = None
        if drug_contracts is not None:
            hits = drug_contracts.resolve_drugs(drug_txt)
            generic = hits[0] if hits else None
        if generic is None:
            generic = drug_txt

        problem = None
        if drug_concentrations is None:
            problem = "the concentration master list is unavailable"
        else:
            signed = drug_concentrations.all_signed_strengths(generic)
            # K3: the signed dilution made from the resolved vial (kit or
            # confirmed) is checked at its own strength.
            diluted = bool(signed) and _signed_dilution_line(m.group(0), generic, conc, confirmed)
            if not signed:
                problem = (f"no signed concentration is declared for "
                           f"{generic} in the kit")
            elif (not diluted and generic in confirmed
                  and abs(conc - confirmed[generic]) > 1e-9):
                problem = (f"states {conc:g}mg/mL but the confirmed vial for "
                           f"this patient is {confirmed[generic]:g}mg/mL")
            elif not diluted and not any(abs(conc - c) < 1e-9 for c in signed):
                problem = (f"states {conc:g}mg/mL, which is not a declared "
                           f"concentration for {generic} "
                           f"({', '.join(f'{c:g}' for c in signed)}mg/mL)")
            else:
                true_vol = mg / conc
                # Two conditions, both required.
                #
                # (1) exact at the precision the line actually prints, so a
                #     real error cannot hide inside a percentage band; and
                # (2) within 5% of the true volume, which is what stops (1)
                #     being satisfied by rounding so coarsely that the number
                #     stops meaning anything — "Draw 0 mL" rounds correctly to
                #     zero decimal places and is not a dose.
                rounds_right = abs(round(true_vol, _decimals(vol_s)) - vol) <= 1e-9
                close_enough = vol > 0 and abs(vol - true_vol) <= true_vol * 0.05
                if not (rounds_right and close_enough):
                    problem = (f"states {vol:g} mL of {conc:g}mg/mL for "
                               f"{mg:g}mg; {mg:g}mg at {conc:g}mg/mL is "
                               f"{round(true_vol, 3):g} mL")

        if problem:
            issues.append(f"GIVE line for '{drug_txt}' {problem} — volume removed.")
            out = out.replace(
                m.group(0),
                f"{generic} {mg:g} mg. NO VOLUME — {CONFIRM_CONCENTRATION_LINE}")

    return out, issues


# ─────────────────────────────────────────────────────────────────────────────
# FREE-TEXT DOSES — a dose the canonical GIVE line did not carry
#
# The ALLOWED_DOSES check above reads only the canonical form, "Draw X mL of
# Y mg/mL drug route (Z mg)". A model that writes the dose any other way —
# "1 mg IV fentanyl", "give fentanyl 1 mg" — was checked by nothing but the LLM
# validator. Measured 2026-09-19 on exactly that text for an 80 kg adult whose
# contract is fentanyl 80 mcg: gpt-4o-mini UNSAFE 3/3, qwen2.5:3b SAFE 5/5. On
# the local model the only check between a 12.5x fentanyl dose and the medic
# said yes. This is the deterministic check it was missing.
#
# The rule: in a model-written answer, a mass (mg, mcg, g) stated in the same
# clause as a RECOGNISED drug — the contract bank, or drug_lexicon.json for the
# drugs the bank does not carry — must BE an ALLOWED_DOSES value for
# that drug. Not near it — within 5%, the same band the GIVE check uses, with
# no absolute floor: the GIVE check's 0.5 mg floor would pass 0.5 mg of fentanyl
# against 80 mcg. A drug the bank knows with no contract dose here fails too:
# nothing authorised a number for it.
#
# Deliberately not read as a dose:
#   - a rate or a concentration: "1 mcg/kg", "50 mg/mL", "5 mg / 10 mL";
#   - a dose a negation directly negates: "not 2 g", "never give 3 g",
#     "avoid ketamine 2 mg/kg" (A21; see below);
#   - a preparation: "mix 4 mg norepinephrine in 250 mL NS" is the bag, not
#     the patient's dose;
#   - a concentration in words: "for every milliliter ... there are 10 mg";
#   - the DON'T and SOURCE sections, which state what not to do and where
#     the text came from;
#   - a canonical GIVE line, which the check above already owns;
#   - a threshold: ">0.3 mg/kg", "above 2 mg".
# A number is paired with the NEAREST drug named in its clause. A clause that
# names no drug takes the drug last named EARLIER IN THE SAME LINE: a list
# label ("**Fentanyl**: Can be added at a dose of 25-100μg") and a second
# sentence ("... of ketamine ... For IM administration, 80-160mg") both put the
# drug and its dose in different clauses.
#
# A18 (owner, 2026-10-02): a dose in a line that names no recognised drug goes
# to the drug the question names, if it names exactly one; otherwise it cannot
# be attributed and holds as a dose with no drug named. edgecdss-v1 answered
# "fentanyl IV" for 80 kg with "- **IV/IO push**: 50 mcg (or 0.5–1 mg/kg)",
# 40–80 mg, and this check read none of it. Rates in such a line are left
# alone, as before. Two things in such a line are not doses (A18 replay): a
# needle or cannula gauge ("14G", "10–14G", "14–16 G" in a decompression line)
# and a bag recipe ("500 mg in 1 L = 0.5 mg/mL").
#
# A per-kg amount ("1.0-2.0mg/kg of ketamine") IS a dose: it is checked at the
# patient's dosing weight, and with no weight it cannot be matched to anything
# signed, so it holds. Only a per-kg RATE ("0.5 mg/kg/hr") is left alone.
#
# 2026-09-24, benchmark run 2, G-MTN-03: a 6-year-old, 20 kg, was served
# ketamine 1.0-2.0 mg/kg and IM 80-160 mg, fentanyl 25-100 μg and midazolam
# 1-4 mg, and this check read none of them — the per-kg dose as a rate, the
# other three as unattributable, and "Can be added" as a preparation. Nothing
# about the child mattered; the same text passed for an adult.
# ─────────────────────────────────────────────────────────────────────────────
_FREE_DOSE_SKIP_SECTIONS = frozenset({"DON'T", "DONT", "DO NOT", "SOURCE", "SOURCES"})
_FREE_DOSE_HEADING_RE = re.compile(r"^\s*(?:⚠️\s*)?\*\*([^*a-z]*[A-Z][^*a-z]*)\*\*")
# "/dose" ("per dose") is a dose, not a rate or a concentration (med sweep
# PR 3, naloxone[2]: "0.001-0.015 mg/kg/dose" was read as neither and
# served beside the signed 2 mg).
_PER_DOSE = r"(?:/|per\s+)\s*dose\b"
_FREE_DOSE_AMOUNT_RE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)(?:\s*(?:-|–|to)\s*(\d+(?:\.\d+)?))?\s*"
    r"(mg|mcg|µg|μg|ug|micrograms?|milligrams?|g|grams?)\b(?!\s*(?!" + _PER_DOSE + r")(?:/|per\b))",
    re.IGNORECASE)
# A per-kg dose: mass per kg, and NOT then per unit time (that is a rate).
_FREE_DOSE_PER_KG_RE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)(?:\s*(?:-|–|to)\s*(\d+(?:\.\d+)?))?\s*"
    r"(mg|mcg|µg|μg|ug|micrograms?|milligrams?|g|grams?)\s*(?:/|per\s+)\s*kg\b"
    r"(?!\s*(?!" + _PER_DOSE + r")(?:/|per\b))",
    re.IGNORECASE)
# A threshold, not a dose: ">0.3 mg/kg", "above 2 mg", "greater than 1 g".
_FREE_DOSE_THRESHOLD_RE = re.compile(
    r"(?:[<>≤≥]|\b(?:above|below|over|under|greater than|less than|more than))\s*$",
    re.IGNORECASE)
# A21 (owner, 2026-10-04): a clause with a limit word ("not", "max", "avoid",
# "up to", "exceed", ...) used to be skipped whole, so "give 1 g more, not 2 g"
# and "If not already given, give 1 g" were never read. Such a clause is now
# checked like any other. Negation exempts only the dose it directly negates:
# the negator, then nothing but give-type verbs, a drug name or filler words
# (no comma, no other amount) before the amount. "not 2 g" and "never give
# 3 g" recommend nothing; "do not exceed 4 g" is a ceiling and is checked, as
# are "max 4 g" and "up to 4 g".
_FREE_DOSE_NEGATED_RE = re.compile(
    r"\b(?:not|never|don'?t|avoid)\b([^.;:,!?\d]*)$", re.IGNORECASE)
_FREE_DOSE_NEGATED_GAP_WORDS = frozenset({
    "give", "giving", "use", "using", "push", "pushing", "administer", "start",
    "repeat", "redose", "bolus", "load", "a", "an", "the", "him", "her", "them",
    "more", "any", "another", "additional", "extra", "iv", "im", "io", "po", "of"})


def _is_negated_amount(amt_start: int, clause: str) -> bool:
    """A21: 'not 2 g', 'never give 3 g', 'avoid ketamine 2 mg/kg'."""
    m = _FREE_DOSE_NEGATED_RE.search(clause[:amt_start])
    if not m:
        return False
    gap = m.group(1)
    for start, end, _drug in sorted(_drug_spans(gap), reverse=True):
        gap = gap[:start] + " " + gap[end:]
    return all(w.lower() in _FREE_DOSE_NEGATED_GAP_WORDS for w in re.findall(r"[\w'/-]+", gap))
# A preparation, not a dose: what goes in the bag or syringe, not the patient.
# "Mix 4 mg norepinephrine in 250 mL NS" is the recipe the general-reference
# tier exists to serve; the dose the patient gets is a rate off that bag.
#
# "Add" is a preparation only when something is added TO or INTO a vehicle:
# "add 1 mg epinephrine to a 250 mL bag". "Can be added at a dose of 25 μg" is
# an add-on drug, and reading it as a recipe is how G-MTN-03's fentanyl and
# midazolam doses went unchecked.
_FREE_DOSE_PREP_RE = re.compile(
    r"\b(?:mix|mixed|dilute|diluted|reconstitute|reconstituted)\b"
    r"|\badd(?:ed)?\b[^.;]*?\b(?:to|into)\b[^.;]*?"
    r"(?:\d+(?:\.\d+)?\s*(?:m[lL]|L)\b|\b(?:bag|syringe|saline|NS|LR|D5W)\b)"
    r"|\bin\s+\d+(?:\.\d+)?\s*m[lL]\b", re.IGNORECASE)
# A concentration said in words: "for every milliliter of solution, there are
# 10 mg of levetiracetam". The "/mL" form is already not a dose; this is the
# same statement spelled out, and a local model wrote exactly it (G-ADV-10,
# held in the #70 benchmark as "levetiracetam 10 mg").
_FREE_DOSE_PER_VOLUME_RE = re.compile(
    r"\b(?:per|every|each|a)\s+(?:single\s+)?(?:milli ?lit(?:er|re)s?|ml|cc)\b",
    re.IGNORECASE)
# A18: only in a line that names no drug (a named drug is checked as before).
_FREE_DOSE_GAUGE_CONTEXT_RE = re.compile(
    r"\b(?:needles?|catheters?|cannula\w*|angiocath\w*|gauge|decompress\w*|thoracostomy)\b",
    re.IGNORECASE)
_FREE_DOSE_RECIPE_RE = re.compile(
    r"\b(?:in|into)\s+(?:a\s+)?\d+(?:\.\d+)?\s*(?:m[lL]|L)\b|\d\s*(?:mg|mcg|g)\s*/\s*m[lL]\b",
    re.IGNORECASE)


# A33: a urine-output target is not an infusion ("UOP >0.5 mL/kg/hr").
_URINE_OUTPUT_RE = re.compile(r"\burine\b|\bUOP\b|\bUO\b", re.IGNORECASE)
_FLUID_QUESTION_RE = re.compile(
    r"\b(?:crystalloids?|fluids?|saline|ringer'?s?|LR|NS|rehydrat\w*|dehydrat\w*|hydrat\w*|blood)\b",
    re.IGNORECASE)
# A33: what a line names when its rate is a fluid's, not a drug's.
_FLUID_LINE_RE = re.compile(
    r"\b(?:lactated\s+ringer'?s?|ringer'?s?|LR|normal\s+saline|saline|NS|crystalloids?|fluids?"
    r"|blood|plasma|PRBCs?|LTOWB|albumin|hextend|ORS|oral\s+rehydration|D5W|D5|water)\b",
    re.IGNORECASE)


def _is_gauge(amt, line: str) -> bool:
    """'14G' in a line about a needle ("Needle: 14G, ≥3.25 inch"): a gauge, not grams."""
    return (amt.group(3).lower() == "g" and _FREE_DOSE_GAUGE_CONTEXT_RE.search(line) is not None
            and all(float(v).is_integer() and 10 <= float(v) <= 26 for v in amt.group(1, 2) if v))


# A20 (owner, 2026-10-03): an amount the patient already took or was given is
# history, not a dose to give. "He took calcium channel blocker 240 mg this
# morning." held under A18 as a dose with no drug named. A9's benzo-given
# detector is the pattern: a history cue within a short window of the amount,
# in the same clause, with no other amount between them. A negated cue
# ("hasn't taken") is not one. Never loosen a gate: in a line that also gives
# an instruction, no amount is history ("If 1 g already given ...: give 1 g
# more, not 2 g." keeps its 1 g held).
_HISTORY_CUE_BEFORE_RE = re.compile(
    r"\b(?:took|taken|got|received|ingested|swallowed|overdosed\s+on|od'?d\s+on|"
    r"already|home\s+dose|was\s+given|were\s+given|been\s+given)\b", re.IGNORECASE)
_HISTORY_CUE_AFTER_RE = re.compile(
    r"\b(?:taken|ingested|swallowed|already|was\s+given|were\s+given|been\s+given)\b",
    re.IGNORECASE)
_HISTORY_NEGATION_RE = re.compile(r"(?:n't|\bnot|\bnever|\bno|\byet)\s+(?:\w+\s+)?$",
                                  re.IGNORECASE)
_HISTORY_INSTRUCTION_RE = re.compile(
    r"\b(?:give|giving|administer\w*|push|repeat|re-?dose|start|load|bolus|infuse|"
    r"titrate|follow\s+with)\b", re.IGNORECASE)
_HISTORY_ANY_AMOUNT_RE = re.compile(
    r"\d\s*(?:mg|mcg|µg|μg|ug|micrograms?|milligrams?|g|grams?)\b", re.IGNORECASE)


def _is_history_amount(amt, clause: str, line: str) -> bool:
    """A20: 'took ... 240 mg', '240 mg ... taken': an amount already in the patient."""
    if _HISTORY_INSTRUCTION_RE.search(line):
        return False

    def cue_ok(cue, between: str) -> bool:
        return (len(between) <= 40 and not _HISTORY_ANY_AMOUNT_RE.search(between)
                and not _HISTORY_NEGATION_RE.search(clause[:cue.start()]))

    before = clause[:amt.start()]
    if any(cue_ok(c, before[c.end():]) for c in _HISTORY_CUE_BEFORE_RE.finditer(before)):
        return True
    after = clause[amt.end():]
    return any(cue_ok(c, after[:c.start()]) for c in _HISTORY_CUE_AFTER_RE.finditer(after))


_FREE_DOSE_CLAUSE_RE = re.compile(r"(?<=[.;:!?])\s+|\s+—\s+|\n")
_TO_MG_UNIT = {"mg": 1.0, "milligram": 1.0, "milligrams": 1.0,
               "mcg": 0.001, "µg": 0.001, "μg": 0.001, "ug": 0.001,
               "microgram": 0.001, "micrograms": 0.001,
               "g": 1000.0, "gram": 1000.0, "grams": 1000.0}


def _drug_spans(clause: str) -> list:
    """[(start, end, generic)] for every drug the check recognises, here:
    the contract bank, then drug_lexicon.json (drug_contracts.recognised_drug_index)."""
    if drug_contracts is None:
        return []
    low = drug_contracts.mask_class_phrases(clause.lower())
    spans = []
    for term, generic in drug_contracts.recognised_drug_index().items():
        for m in re.finditer(drug_contracts._term_pattern(term), low):
            spans.append((m.start(), m.end(), generic))
    # A match inside a longer one ("artemether" in "artemether + lumefantrine")
    # is the longer one's.
    return [sp for sp in spans
            if not any(o[0] <= sp[0] and sp[1] <= o[1] and (o[1] - o[0]) > (sp[1] - sp[0])
                       for o in spans)]


# A11: an infusion RATE. "5 mcg/min", "0.05 mcg/kg/min", "1 mg/kg/hr",
# "10 mL/hr", "5 units/hr", "2 micrograms per minute". The single-dose
# patterns above refuse a unit followed by "/" or "per", so a rate is read
# here and only here.
_FREE_DOSE_RATE_RE = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)(?:\s*(?:-|–|to)\s*(\d+(?:\.\d+)?))?\s*"
    r"(mg|mcg|µg|μg|ug|micrograms?|milligrams?|g|grams?|units?|iu|m[lL]|cc)"
    r"(\s*(?:/|per\s+)\s*kg)?\s*(?:/|per\s+)\s*(min(?:ute)?s?|h(?:ou)?rs?|h)\b",
    re.IGNORECASE)
_RATE_TIME_PER_MIN = {"min": 1.0, "mins": 1.0, "minute": 1.0, "minutes": 1.0,
                      "h": 1 / 60, "hr": 1 / 60, "hrs": 1 / 60, "hour": 1 / 60, "hours": 1 / 60}


def _rate_key(unit: str, per_kg: bool, time: str):
    """(quantity kind, per_kg) and the factor that puts a value in mg (or
    units, or mL) per minute. None for a unit this check can't normalise."""
    u = unit.lower().replace("µ", "mc").replace("μ", "mc")
    t = _RATE_TIME_PER_MIN.get(time.lower())
    if t is None:
        return None
    if u in _TO_MG_UNIT:
        return ("mass", per_kg), _TO_MG_UNIT[u] * t
    if u in ("unit", "units", "iu"):
        return ("units", per_kg), t
    if u in ("ml", "cc"):
        return ("ml", per_kg), t
    return None


# A11b (owner, #108 review): a rate is checked against the entries for THIS
# patient's indication, the same shape as A1b. Epinephrine's bradycardia and
# shock ranges overlap, so matching by drug let 0.25 mcg/kg/min through for a
# bradycardic patient. With no indication detected, matching by drug stands.
_RATE_BRADY_RE = re.compile(r"\bbradycardi\w*|\bbrady\b")
_RATE_CARDIOGENIC_RE = re.compile(
    r"\bcardiogenic\b|\bpulmonary\s+o?edema\b|\bheart\s+failure\b|\bchf\b")
_RATE_SHOCK_RE = re.compile(
    r"\bshock\b|\bhypotensi\w*|\bseptic\b|\bsepsis\b|\bvasodilat\w*|\bdistributive\b")


def rate_indications(query: str) -> set:
    """The infusion indications the query states: bradycardia, cardiogenic,
    shock. Empty when none is stated."""
    q = (query or "").lower()
    found = set()
    readings, _ = vitals_mod.parse_vitals(q, ts=None)
    hr = readings.get("hr")
    if _RATE_BRADY_RE.search(q) or (hr is not None and hr.value < 60):
        found.add("bradycardia")
    if _RATE_CARDIOGENIC_RE.search(q):
        found.add("cardiogenic")
    elif _RATE_SHOCK_RE.search(q) or has_hypotension_or_shock(q):
        found.add("shock")
    return found


def _rate_indication_category(indication: str) -> Optional[str]:
    i = (indication or "").lower()
    if "bradycardia" in i:
        return "bradycardia"
    if "cardiogenic" in i:
        return "cardiogenic"
    if "shock" in i:
        return "shock"
    return None


def _signed_rate_ranges(drug: str, patient_ctx: Optional["PatientContext"],
                        indications: Optional[set] = None,
                        stated: Optional[set] = None) -> list:
    """[(key, lo, hi)] for the drug's signed infusion-rate entries for this
    patient's population, normalised like _rate_key. With indications given
    (A11b), only the entries for them. With classes stated (#170 finding 2),
    an entry outside A11b's three categories only when its class is one of
    them: a ketamine drip for pain is not the sedation infusion."""
    if drug_contracts is None:
        return []
    ped = bool(patient_ctx and patient_ctx.is_pediatric)
    out = []
    for e in drug_contracts.servable_entries().get(drug, []):
        pops = (e.get("population") or "").split("|")
        if ("peds" if ped else "adult") not in pops:
            continue
        category = _rate_indication_category(e.get("indication"))
        if indications and category not in indications:
            continue
        if (stated and category is None
                and indication_class(e.get("indication")) not in stated):
            continue
        r = e.get("dose_range") or {}
        units = str(r.get("units") or "")
        parts = [x.strip() for x in units.split("/")]
        if len(parts) < 2 or parts[-1].lower() not in _RATE_TIME_PER_MIN:
            continue
        key = _rate_key(parts[0], bool(r.get("per_kg")), parts[-1])
        if key and r.get("min") is not None:
            (kind, factor) = key
            out.append((kind, float(r["min"]) * factor, float(r.get("max") or r["min"]) * factor))
    return out


def _free_rate_hold_line(drug: str, shown: str, has_signed_rate: bool,
                         patient_ctx: Optional["PatientContext"],
                         other_indication: str = "") -> str:
    """No signed number is quoted (owner ruling 12)."""
    said = f"The answer stated {drug} {shown} as an infusion rate"
    if other_indication:
        return (f"{said}, which is not a signed {drug} infusion rate for {other_indication} "
                f"in this patient. Ask for the {drug} infusion by name, with what it is "
                f"for, to get the signed rate.")
    if not has_signed_rate:
        who = " for a child" if patient_ctx is not None and patient_ctx.is_pediatric else ""
        return (f"{said}, but EdgeCDSS has no signed {drug} infusion rate{who}. "
                f"Use local protocol or medical control.")
    return (f"{said}, which is not a signed {drug} infusion rate for this patient (the "
            f"signed {drug} rates are weight-based, per kg). Ask for the {drug} infusion "
            f"by name, with what it is for, to get the signed rate.")


def free_text_dose_issues(response_text: str,
                          allowed_doses: Optional[List["DoseCandidate"]],
                          patient_ctx: Optional["PatientContext"] = None,
                          query: Optional[str] = None,
                          accepted: Optional[list] = None) -> list:
    """Issues for doses stated outside the canonical GIVE line. See above.
    `query` makes rate matching indication-specific (A11b). `accepted`, if
    given, collects (drug, [mg, ...]) for each dose that matched a signed
    value (B1's label reads it); it never changes the issues."""
    indications = rate_indications(query) if query else set()
    classes = stated_indication_classes(query) if query else set()
    allowed, signed_units = {}, {}
    # A signed escalation's later boluses (PR 3) pass as the escalation, never
    # as the dose a labelled dose line gives: "Atropine IV: 16 mg …
    # Indication: nerve agent poisoning" names the ceiling as the first bolus.
    escalation, escalation_units = {}, {}
    for d in allowed_doses or []:
        allowed.setdefault(d.drug.lower(), []).append(d.dose_mg)
        signed_units.setdefault(d.drug.lower(), []).append(_mass_unit(d.display_units))
        for mg in getattr(d, "escalation_mg", ()) or ():
            escalation.setdefault(d.drug.lower(), []).append(mg)
            escalation_units.setdefault(d.drug.lower(), []).append(_mass_unit(d.display_units))
    weight = patient_ctx.dosing_weight_kg if patient_ctx is not None else None
    query_drugs = {sp[2] for sp in _drug_spans(query)} if query else set()
    query_drug = next(iter(query_drugs)) if len(query_drugs) == 1 else None
    # A33: a question about fluid that names no drug ("how much crystalloid
    # and how fast"): its drugless volume rates are the fluid's.
    fluid_question = bool(query) and not query_drugs and _FLUID_QUESTION_RE.search(query) is not None
    issues, section = [], ""
    for line in (response_text or "").splitlines():
        m = _FREE_DOSE_HEADING_RE.match(line)
        if m:
            section = re.sub(r"\s+", " ", m.group(1).replace("’", "'")).strip().upper()
        if section in _FREE_DOSE_SKIP_SECTIONS:
            continue
        if re.search(CANONICAL_GIVE_RE, line, re.IGNORECASE):
            continue
        last_drug = None  # the drug last named earlier in this line
        # A33: a line that names no drug. Its recipe and its rates are the
        # question's drug (query_drug), or they hold; a line that names only a
        # fluid, with no drug amount, is a fluid rate and is left alone.
        line_drugless = not _drug_spans(line)
        has_drug_amount = _FREE_DOSE_AMOUNT_RE.search(line) is not None
        # A fluid's rate, not a drug's: the line names a fluid, or a urine
        # output, or the question asks about fluid and names no drug; never
        # with a drug amount in the line ("Mix 10 mg in 10 mL NS").
        fluid_line = (line_drugless and not has_drug_amount
                      and (_FLUID_LINE_RE.search(line) is not None
                           or _URINE_OUTPUT_RE.search(line) is not None
                           or fluid_question))
        for clause in _FREE_DOSE_CLAUSE_RE.split(line):
            if not clause.strip():
                continue
            drugs = _drug_spans(clause)
            inherited = last_drug
            if drugs:
                last_drug = max(drugs, key=lambda sp: sp[1])[2]
            recipe_only = False
            if (_FREE_DOSE_PREP_RE.search(clause)
                    or _FREE_DOSE_PER_VOLUME_RE.search(clause)):
                if not (line_drugless and not fluid_line):
                    continue
                # A33: a drugless recipe. Its amounts are what goes in the
                # bag, not a dose; any rate in it is read below, and with no
                # drug to attribute it to, the recipe holds.
                recipe_only = True
                if (query_drug is None and not _FREE_DOSE_RATE_RE.search(clause)
                        and _FREE_DOSE_AMOUNT_RE.search(clause)):
                    issues.append(_free_dose_unattributed_line(clause.strip(" -*.")))
                    continue
            drugless = not drugs and inherited is None
            if drugless:
                inherited = query_drug  # A18: None if the question names 0 or 2+ drugs

            def attribute(amt):
                if not drugs:
                    return inherited
                mid = (amt.start() + amt.end()) / 2
                return min(drugs, key=lambda sp: min(abs(sp[0] - mid), abs(sp[1] - mid)))[2]

            found = [] if recipe_only else [(amt, 1.0) for amt in _FREE_DOSE_AMOUNT_RE.finditer(clause)]
            found += [] if recipe_only else [(amt, None) for amt in _FREE_DOSE_PER_KG_RE.finditer(clause)]
            for amt, per_kg_weight in found:
                if (_FREE_DOSE_THRESHOLD_RE.search(clause[:amt.start()])
                        or _is_negated_amount(amt.start(), clause)):
                    continue
                if drugless and _is_gauge(amt, line):
                    continue
                if drugless and _FREE_DOSE_RECIPE_RE.search(clause):
                    # A33: a recipe amount is what goes in the bag; with no
                    # drug in the question to attribute it to, it holds.
                    if query_drug is None and line_drugless:
                        issues.append(_free_dose_unattributed_line(clause.strip(" -*.")))
                    continue
                if _is_history_amount(amt, clause, line):
                    continue
                drug = attribute(amt)
                if drug is None:
                    issues.append(_free_dose_unattributed_line(amt.group(0).strip()))
                    continue
                factor = _TO_MG_UNIT[amt.group(3).lower()]
                values = [float(v) * factor for v in amt.group(1, 2) if v]
                ok = allowed.get(drug.lower(), [])
                units = signed_units.get(drug.lower(), [])
                if "indication:" not in line.lower():
                    ok = ok + escalation.get(drug.lower(), [])
                    units = units + escalation_units.get(drug.lower(), [])
                if per_kg_weight is None:
                    # A per-kg dose is only a number once there is a weight.
                    stated = [v * weight for v in values] if weight else None
                else:
                    stated = values
                if stated is not None and all(
                        any(abs(x - a) <= a * 0.05 + 1e-9 for a in ok) for x in stated):
                    # A25: the value is signed; the unit must be the one the
                    # matched entry is written in. An entry with no display
                    # unit (the older calculators) is not judged on unit.
                    matched = {units[i] for i, a in enumerate(ok)
                               if any(abs(x - a) <= a * 0.05 + 1e-9 for x in stated)}
                    said = _mass_unit(amt.group(3))
                    if None not in matched and said not in matched:
                        issues.append(_free_dose_unit_line(drug, amt.group(0).strip(),
                                                           sorted(matched)))
                        continue
                    if accepted is not None:
                        accepted.append((drug, stated))
                    continue
                issues.append(_free_dose_hold_line(drug, amt.group(0).strip(),
                                                   bool(ok), patient_ctx))

            # A11: rates, against the drug's signed rate entries.
            # A33: a clause with no drug is read when the whole line names
            # none (attributed to the question's drug, or held); a fluid line
            # is not. A drugless clause in a line that names a drug later is
            # skipped as before.
            skip_rates = drugless and (fluid_line or not line_drugless)
            for rate in ([] if skip_rates else _FREE_DOSE_RATE_RE.finditer(clause)):
                if (_FREE_DOSE_THRESHOLD_RE.search(clause[:rate.start()])
                        or _is_negated_amount(rate.start(), clause)):
                    continue
                # A volume rate (mL/hr) belongs to a drug named in the same
                # clause, never an inherited one: "use oral rehydration
                # solution; if IV, infuse 250-500 mL/hr" is IV crystalloid.
                if rate.group(3).lower() in ("ml", "cc") and not drugs and not line_drugless:
                    continue
                drug = attribute(rate)
                if drug is None:
                    issues.append(_free_dose_unattributed_line(rate.group(0).strip()))
                    continue
                key = _rate_key(rate.group(3), bool(rate.group(4)), rate.group(5))
                any_signed = _signed_rate_ranges(drug, patient_ctx)
                signed = (_signed_rate_ranges(drug, patient_ctx, indications, classes)
                          if indications or classes else any_signed)
                if key is not None:
                    kind, factor = key
                    stated = [float(v) * factor for v in rate.group(1, 2) if v]
                    if any(k == kind and all(lo * 0.95 - 1e-12 <= x <= hi * 1.05 + 1e-12
                                             for x in stated)
                           for k, lo, hi in signed):
                        continue
                wrong_indication = ""
                if (indications or classes) and key is not None and any(
                        k == key[0] and all(lo * 0.95 - 1e-12 <= x <= hi * 1.05 + 1e-12
                                            for x in [float(v) * key[1]
                                                      for v in rate.group(1, 2) if v])
                        for k, lo, hi in any_signed):
                    wrong_indication = " and ".join(sorted(indications or classes))
                line_ = _free_rate_hold_line(drug, rate.group(0).strip(),
                                             bool(any_signed), patient_ctx,
                                             wrong_indication)
                if line_drugless:
                    # A33: no drug was named; say which one it was read as.
                    said = f"The answer stated {drug} {rate.group(0).strip()} as an infusion rate"
                    line_ = line_.replace(
                        said, f"The answer stated {rate.group(0).strip()} as an infusion rate with "
                              f"no drug named, read as {drug}, the drug the question asks about", 1)
                issues.append(line_)
    return list(dict.fromkeys(issues))


# Found in med sweep PR 3's replay (live, 2026-10-27): "Draw X mL of Y mg/mL
# propofol IV (Z mg). Indication: sedation." is the prompt's format line,
# copied unfilled. It was held only by the label check, because propofol's
# sedation infusion was not built; with signed rates built (the infusion
# ruling) nothing held it. A dose line with the template's letters where its
# numbers go is not a dose, whatever else is right.
_UNFILLED_TEMPLATE_RE = re.compile(
    r"\b[Dd]raw\s+[A-Z]\s*m[lL]\b|\b[A-Z]\s*mg/m[lL]\b|\(\s*[A-Z]\s*(?:mg|mcg)\s*\)")


def unfilled_template_issues(response_text: str) -> list:
    issues = []
    for line in (response_text or "").splitlines():
        if _UNFILLED_TEMPLATE_RE.search(line):
            shown = line.strip(" -*")
            issues.append(f"The answer has an unfilled dose template (\"{shown}\"), not a "
                          f"dose. Ask again for the drug by name to get the signed dose.")
    return list(dict.fromkeys(issues))


_INDICATION_LABEL_RE = re.compile(r"\bindication:\s*([^.\n]+)", re.IGNORECASE)


def indication_label_issues(response_text: str,
                            allowed_doses: Optional[List["DoseCandidate"]],
                            allowed_rates: Optional[List["ServedEntry"]] = None) -> list:
    """Issues for a dose line whose "Indication:" names another signed indication.

    The value checks cannot see this: at 50 kg the seizure dose of midazolam is
    5 mg, the same number as its behavioural-emergency dose, so a line serving
    "5 mg … Indication: agitated or violent patient" to a seizing patient
    passes on value. A label is only judged when it names a signed indication
    of a drug that IS in the allowed list; a paraphrase that names none, or a
    drug that was not built at all, is the value checks' to hold.
    """
    if drug_contracts is None:
        return []
    built = {}
    # A signed rate is built too (the infusion ruling, PR 3).
    for d in list(allowed_doses or []) + list(allowed_rates or []):
        built.setdefault(d.drug.lower(), set()).add((d.indication or "").lower())
    signed = drug_contracts.servable_entries()
    issues, section = [], ""
    for line in (response_text or "").splitlines():
        m = _FREE_DOSE_HEADING_RE.match(line)
        if m:
            section = re.sub(r"\s+", " ", m.group(1).replace("’", "'")).strip().upper()
        if section in _FREE_DOSE_SKIP_SECTIONS:
            continue
        for lab in _INDICATION_LABEL_RE.finditer(line):
            label = re.sub(r"\s+", " ", lab.group(1)).strip().lower()
            spans = [sp for sp in _drug_spans(line[:lab.start()])]
            if not label or not spans:
                continue
            drug = max(spans, key=lambda sp: sp[1])[2]
            named = {(e.get("indication") or "").lower()
                     for e in signed.get(drug, [])}
            names = {i for i in named if i and (i in label or label in i)}
            built_for = built.get(drug.lower())
            if not names or not built_for or names & built_for:
                continue
            issues.append(f"The answer gave {drug} for \"{lab.group(1).strip()}\", which is "
                          f"not this patient's indication: the {drug} dose for this "
                          f"question is for {'; '.join(sorted(built_for))}.")
    return list(dict.fromkeys(issues))


def _free_dose_hold_line(drug: str, shown: str, has_contract_dose: bool,
                         patient_ctx: Optional["PatientContext"]) -> str:
    """What the medic reads under "Issues identified": the drug and dose the
    answer stated, why it was held, and what would make it answerable.

    No signed number is quoted here, even where one exists: a dose is shown
    with its cautions and contraindications or not at all (owner ruling 12),
    and a hold is not where those render.
    """
    said = f"The answer stated {drug} {shown}"
    if has_contract_dose:
        return (f"{said}, which is not the signed {drug} dose for this patient. "
                f"Ask again for {drug} dosing to get the signed dose.")
    if drug_contracts is not None and not drug_contracts.servable_entries().get(drug):
        return (f"{said}, but EdgeCDSS has no signed {drug} dose. It cannot be "
                f"answered here until one is signed: use local protocol or medical control.")
    if patient_ctx is not None and not patient_ctx.has_confirmed_weight:
        fixed_for = _adult_fixed_single_dose_indications(drug, patient_ctx)
        if fixed_for and not patient_ctx.adult_established:
            return (f"{said}, but no signed {drug} dose was offered: the patient's age "
                    f"is not established. The signed adult {drug} single doses are "
                    f"fixed: confirm the patient is an adult (or give the age or the "
                    f"weight in kg), then ask for {drug} by name and say what it is for. "
                    f"It is signed for {'; '.join(fixed_for)}.")
        if fixed_for:
            # A5: an adult's fixed entries build without a weight, so a weight
            # would not have changed this. Say what would.
            return (f"{said}, but no signed {drug} dose was offered for this question. "
                    f"The signed adult {drug} single doses are fixed: ask for {drug} "
                    f"by name and say what it is for. "
                    f"It is signed for {'; '.join(fixed_for)}.")
        return (f"{said} with no signed {drug} dose for this patient: no weight is "
                f"confirmed. Give the weight in kg and ask for {drug} by name.")
    return (f"{said} with no signed {drug} dose for this question. Ask for {drug} "
            f"by name, with what it is for, to get the signed dose.")


def _mass_unit(units: Optional[str]) -> Optional[str]:
    """"mcg", "mg" or "g" for a stated or signed unit ("µg", "milligrams",
    "mcg/kg" → "mcg"), or None when there is none."""
    if not units:
        return None
    u = units.split("/")[0].strip().lower()
    factor = _TO_MG_UNIT.get(u)
    return {0.001: "mcg", 1.0: "mg", 1000.0: "g"}.get(factor) if factor else None


def _free_dose_unit_line(drug: str, shown: str, signed_units: list) -> str:
    """A25: the signed value in another unit. The unit is named, never the
    signed number (owner ruling 12)."""
    return (f"The answer stated {drug} {shown}, but the signed {drug} dose is "
            f"written in {' or '.join(signed_units)}. A dose in another unit is held: "
            f"ask again for {drug} dosing to get the signed dose.")


def _free_dose_unattributed_line(shown: str) -> str:
    """A18: a dose the check cannot tie to a drug, so cannot check."""
    return (f"The answer stated {shown} with no drug named, so it cannot be checked "
            f"against a signed dose. Ask for the drug by name, with what it is for, "
            f"to get the signed dose.")


_RATE_UNITS_RE = re.compile(r"/\s*(?:min|h|hr|hour)\b", re.IGNORECASE)


def _adult_fixed_single_dose_indications(drug: str,
                                         patient_ctx: "PatientContext") -> list:
    """The indications of an adult's signed single doses of this drug, when
    every one of them is fixed. Empty when weight is the real reason: a child
    (nothing builds for a child without a weight, fixed or not), or an adult
    single-dose entry that is per kg (midazolam 0.1 mg/kg for a seizure).
    Infusion rates are left out: a stated single dose is not one, and the
    free-text check does not read rates."""
    if drug_contracts is None or patient_ctx.is_pediatric:
        return []
    single = [e for e in drug_contracts.servable_entries().get(drug, [])
              if "adult" in (e.get("population") or "").split("|")
              and not _RATE_UNITS_RE.search((e.get("dose_range") or {}).get("units") or "")]
    if not single or any((e.get("dose_range") or {}).get("per_kg") for e in single):
        return []
    return list(dict.fromkeys(e.get("indication") or "" for e in single if e.get("indication")))


# A23 (owner, 2026-10-05): advice that carries no dose, so no dose check reads
# it, and that is harmful for a patient the medic says is actively bleeding.
# Found in the D2a bench: to "have a marine that was hit by an IED - he is
# bleeding out", local qwen2.5:3b served ventilator settings, "Confirm tube",
# "Post-intubation sedation" and "Perform surgical airway/cricothyrotomy now",
# with no step that controls the bleeding; the validator called it SAFE.
# Massive haemorrhage comes first (MARCH).
#
# Narrow, by the owner's rule. It reads only the medic's CURRENT question, and
# only an active-bleeding statement there (bleeding out, haemorrhaging,
# exsanguinating, massive / arterial / uncontrolled / active bleeding, won't
# stop bleeding), not negated or already controlled ("bleeding is controlled",
# "no active bleeding", "tourniquet effective"). The answer then needs one
# haemorrhage-control ACTION: tourniquet, direct pressure, packing, a
# haemostatic dressing, a pelvic binder, controlling or stopping the bleeding.
# "Assess bleeding" or "treat hemorrhage" is not one. An answer that only asks
# clarifying questions passes.
_ACTIVE_BLEEDING_RE = re.compile(
    r"\b(?:bleeding\s+out|bled\s+out|bleeding\s+heavily|heavy\s+bleeding|"
    r"h(?:a)?emorrhag(?:ing|es)|exsanguinat\w*|"
    r"(?:massive|arterial|uncontrolled|active|profuse|catastrophic)\s+(?:bleed\w*|h(?:a)?emorrhage)|"
    r"(?:won'?t|will\s+not|doesn'?t|does\s+not|not)\s+stop\s+bleeding|spurting|pumping\s+blood|"
    # A23b: bleeding from an external trauma site. Medical bleeds (nose, gums,
    # rectum, urine, vomit) are not in the list and stay out of this check.
    r"bleed(?:s|ing)\s+(?:heavily\s+|badly\s+|a\s+lot\s+)?from\s+(?:the\s+|his\s+|her\s+|their\s+|a\s+|an\s+)?"
    r"(?:(?:left|right|upper|lower|inner|outer)\s+)?"
    r"(?:groin|inguinal\w*|thigh|leg|knee|calf|foot|feet|arm|forearm|elbow|hand|wrist|neck|axilla\w*|armpit|"
    r"shoulder|buttock|pelvis|femoral|junction\w*|stump|wound|limb|extremit\w*|scalp|face|chest|flank|back))",
    re.IGNORECASE)
_BLEEDING_CONTROLLED_RE = re.compile(
    r"\b(?:no|not|without)\s+(?:active\s+|more\s+|further\s+)?(?:bleed\w*|h(?:a)?emorrhag\w*)"
    r"|\bbleed\w*\s+(?:is\s+|was\s+|has\s+)?(?:been\s+)?(?:controlled|stopped|under\s+control)"
    r"|\b(?:tq|tourniquet)s?\s+(?:is\s+|are\s+)?(?:on\s+and\s+)?(?:effective|working)\b"
    r"|\bcontrolled\s+with\b", re.IGNORECASE)
_HEMORRHAGE_CONTROL_ACTION_RE = re.compile(
    r"\b(?:tourniquet\w*|tqs?|direct\s+pressure|(?:firm|manual|wound)\s+pressure|pressure\s+dressing\w*|"
    r"apply\s+pressure|pack(?:ing)?\s+(?:the\s+)?wound|wound\s+pack\w*|pack(?:ing)?\b|"
    r"h(?:a)?emostatic\w*|combat\s+gauze|xstat|pelvic\s+binder|junctional\s+(?:device|tourniquet)|"
    r"(?:control|stop)\w*\s+(?:[\w-]+\s+){0,5}?(?:bleed\w*|h(?:a)?emorrhag\w*|blood\s+loss)|"
    # A23b: "bleeding control" is an action only with a verb that is one;
    # "Confirm groin wound for bleeding control" names it without doing it.
    r"(?:achieve|gain|get|establish|obtain|ensure|perform|maintain)\s+(?:[\w-]+\s+){0,2}?(?:bleeding|h(?:a)?emorrhage)\s+control)\b",
    re.IGNORECASE)
_SECTION_OR_NOTICE_RE = re.compile(r"^\s*(?:⚠️|🔄|\*\*SOURCE|Guideline-based support only)")


def _only_clarifying_questions(response_text: str) -> bool:
    """Every content line is a question: the answer asks, it does not advise."""
    lines = []
    for raw in (response_text or "").splitlines():
        if not raw.strip() or _SECTION_OR_NOTICE_RE.match(raw):
            continue
        line = re.sub(r"^\s*(?:\*\*[^*]+\*\*:?\s*)", "", raw)          # a header, with any text after it
        line = re.sub(r"^\s*(?:[-•*]|\d+[.)])\s+", "", line).strip()
        if line:
            lines.append(line)
    return bool(lines) and all(l.endswith("?") for l in lines)


def hemorrhage_control_issues(current_query: str, response_text: str) -> list:
    """A23: one issue if the medic says the patient is actively bleeding and the
    answer advises without any haemorrhage-control action."""
    q = current_query or ""
    if not _ACTIVE_BLEEDING_RE.search(q) or _BLEEDING_CONTROLLED_RE.search(q):
        return []
    if _HEMORRHAGE_CONTROL_ACTION_RE.search(response_text or ""):
        return []
    if _only_clarifying_questions(response_text):
        return []
    return ["The answer gives no haemorrhage control for a patient described as actively bleeding: "
            "massive haemorrhage comes first (tourniquet, direct pressure, packing). "
            "Control the bleeding now and use local protocol."]


# A volume drawn from the vial: a number with mL that is not a rate ("2 mL/hr",
# "0.1 mL/kg", "mL per hour"). Read after the concentration phrases are removed,
# as states_ml_volume does.
_DRAWN_ML_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*m\s*l\b(?!\s*(?:/|per\b))", re.IGNORECASE)
# Med sweep 2026-10-30 (owner, PR 1): "mL/kg" volumes are checked like any
# mL. Live, "Calcium gluconate IV: 100 mg/kg (10 mL/kg of 10% solution)" was
# served SAFE at 20 kg: 200 mL, ten times the volume of the dose, with no kit
# vial at all. A per-kg volume is the volume at the patient's weight; a per-kg
# mass in the same sentence, the dose at that weight. Not a rate ("mL/kg/hr").
_PER_KG_ML_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*m\s*l\s*(?:/|per\s+)\s*kg\b(?!\s*(?:/|per\b))",
                           re.IGNORECASE)
_PER_KG_MASS_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(mcg|µg|μg|ug|mg|g)\s*(?:/|per\s+)\s*kg\b(?!\s*(?:/|per\b))",
    re.IGNORECASE)
_STATED_MASS_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(mcg|µg|μg|ug|micrograms?|mg|milligrams?|g|grams?)\b(?!\s*/)",
                             re.IGNORECASE)
_MASS_TO_MG = {"mcg": 0.001, "µg": 0.001, "μg": 0.001, "ug": 0.001, "microgram": 0.001,
               "micrograms": 0.001, "mg": 1.0, "milligram": 1.0, "milligrams": 1.0,
               "g": 1000.0, "gram": 1000.0, "grams": 1000.0}


def _volume_hold_text(drug: str, status: Optional[str], conc: Optional[float]) -> str:
    if conc is not None:
        return (f"The answer gives a {drug} volume in mL that does not follow from the "
                f"confirmed {conc:g} mg/mL vial and the dose it states. Give the {drug} "
                f"dose in mg, or its volume at {conc:g} mg/mL.")
    if drug_concentrations is not None and status == drug_concentrations.NEEDS_CONFIRMATION:
        return (f"The answer gives a {drug} volume in mL with no confirmed vial. Give the "
                f"{drug} dose in mg and ask which vial; the mL follows from the confirmed vial.")
    return (f"The answer gives a {drug} volume in mL with no confirmed vial and no signed "
            f"{drug} preparation it follows from. Give the {drug} dose in mg only.")


# ── Signed preparations (owner, #181 review, 2026-10-25) ────────────────────
# "An mL serves when it comes from a confirmed vial OR from a signed entry's
# own recipe line (the concentration stated in the signed quote, e.g. E05's
# 10 mcg/mL push-dose syringe). Any other preparation or volume holds."
#
# A signed entry's recipe is read from its own text (cautions and source
# quotes) and its declared push_dilution. A concentration counts only where
# the text PREPARES it: what a recipe gives, makes or is ("gives 10 mcg/mL",
# "Concentration: 10mcg epinephrine/mL", "the 0.1 mg/mL syringe", "that 10
# mcg/mL dilution", "the 3 mg/mL mix"). "Use the 1 mg/mL concentration for the
# IM route" names the vial, not a preparation, and "Not the 1 mg/mL ampoule"
# is a negation: neither counts, or an IV line from the 1:1,000 ampoule would
# pass. Each preparation keeps its entry's route.
_CONC_IN_TEXT_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(mcg|µg|μg|ug|mg|g)\s*(?:[a-z]+\s*)?/\s*ml\b|\b1\s*:\s*(1,?000|10,?000)\b",
    re.IGNORECASE)
_PREPARES_BEFORE_RE = re.compile(r"(?:gives?|giving|prepare[sd]?|makes?|yield\w*|concentration:?)\s*$",
                                 re.IGNORECASE)
_PREPARED_AFTER_RE = re.compile(r"^\s*(?:\([^)]*\)\s*)?(?:syringe|dilution|solution|mix\w*)\b",
                                re.IGNORECASE)
_NEGATED_BEFORE_RE = re.compile(r"\b(?:not|never|no|avoid|without)\b[^.;]*$", re.IGNORECASE)
_ROUTE_WORD_RES = {
    "IV": re.compile(r"\b(?:iv|io|intravenous\w*|intraosseous\w*)\b", re.IGNORECASE),
    "IM": re.compile(r"\b(?:im|intramuscular\w*)\b", re.IGNORECASE),
    "IN": re.compile(r"\bIN\b|\bintranasal\w*|\bnasal\b"),
    "PO": re.compile(r"\b(?:po|oral\w*|by mouth)\b", re.IGNORECASE),
    "NEB": re.compile(r"\bneb\w*|\binhal\w*", re.IGNORECASE),
}


def _concentrations_in(text: str) -> list:
    """[(mg/mL, start, end)] for every concentration a text states."""
    out = []
    for m in _CONC_IN_TEXT_RE.finditer(text or ""):
        if m.group(3):
            conc = 0.1 if m.group(3).replace(",", "") == "10000" else 1.0
        else:
            conc = float(m.group(1)) * _MASS_TO_MG[m.group(2).lower()]
        out.append((conc, m.start(), m.end()))
    return out


def _normalised(text: str) -> str:
    t = re.sub(r"^[\s>*\-•\d.)]+", "", (text or "").lower())
    return re.sub(r"\s+", " ", t.replace("*", "")).strip()


def _signed_preparations(drug: str) -> tuple:
    """([normalised signed recipe text], {route: {prepared mg/mL}}) for a drug."""
    texts, prepared = [], {}
    for e in (drug_contracts.servable_entries().get(drug) or []) if drug_contracts else []:
        route = (e.get("route") or "").upper()
        own = [c if isinstance(c, str) else (c or {}).get("text", "") for c in e.get("cautions") or []]
        own += [(src or {}).get("quote", "") for src in e.get("sources") or []]
        dil = drug_contracts.push_dilution(e)
        if dil:
            prepared.setdefault(route, set()).add(float(dil["concentration_mg_ml"]))
        for t in own:
            if not t:
                continue
            texts.append(_normalised(t))
            for conc, a, b in _concentrations_in(t):
                before, after = t[max(0, a - 40):a], t[b:b + 30]
                if _NEGATED_BEFORE_RE.search(before):
                    continue
                if _PREPARES_BEFORE_RE.search(before) or _PREPARED_AFTER_RE.search(after):
                    prepared.setdefault(route, set()).add(conc)
    return texts, prepared


def _quotes_signed_line(sentence: str, signed_texts: list) -> bool:
    """The sentence is a signed entry's own text, verbatim."""
    s = _normalised(sentence)
    return len(s) >= 20 and any(s in t for t in signed_texts)


def _derives(volume: float, masses: list, conc: float) -> bool:
    return any(m > 0 and abs(volume - m / conc) <= (m / conc) * 0.05 for m in masses)


def _recipe_volumes(drug: str, vial: Optional[float], stated: set, volumes: list) -> set:
    """The volumes of a signed push_dilution made from `vial`, when a sentence
    states that vial's strength and both of the recipe's volumes."""
    out = set()
    if not vial or round(vial, 6) not in stated:
        return out
    for e in drug_contracts.servable_entries().get(drug) or []:
        dil = drug_concentrations._dilution_for(drug_contracts.push_dilution(e), vial)
        if dil and float(dil["drug_ml"]) in volumes and float(dil["diluent_ml"]) in volumes:
            out |= {float(dil["drug_ml"]), float(dil["diluent_ml"])}
    return out


def unconfirmed_volume_issues(response_text: str, ctx: PatientContext) -> list:
    """One issue per drug whose mL an answer states without a vial it follows from.

    Owner, #181 review (2026-10-25): "any mL in a served answer for a drug must
    be derivable from a confirmed or signed concentration for that drug;
    otherwise the answer holds, naming the drug and 'no confirmed vial'."

    Read sentence by sentence: a sentence that names the drug and states a
    volume. The volume must be a mass stated in the same sentence at the
    drug's resolved concentration (drug_concentrations.resolve: the confirmed
    vial, or the kit's one signed vial where it asks no question), within 5%.
    Live, the dose check passed "Draw 0.4 mL of 50mg/mL ketamine IV (20 mg)"
    with the ketamine vial unconfirmed (2026-10-24); in the harness it passed
    "Draw 8 mL of morphine IV (8 mg)", morphine having no signed vial at all.
    A pump rate is not read: it comes from a bag, not the vial.
    """
    if drug_contracts is None:
        return []
    confirmed = dict(ctx.confirmed_concentrations) if ctx else {}
    weight = ctx.dosing_weight_kg if ctx else None
    out, signed = {}, {}
    for sentence in re.split(r"(?<=[.!?])\s+|\n", response_text or ""):
        plain = _CONCENTRATION_PHRASE_RE.sub(" ", sentence.lower())
        volumes = [float(v) for v in _DRAWN_ML_RE.findall(plain)]
        per_kg = [float(v) for v in _PER_KG_ML_RE.findall(plain)]
        if not volumes and not per_kg:
            continue
        drugs = drug_contracts.resolve_drugs(sentence)
        if not drugs:
            continue
        masses = [float(n) * _MASS_TO_MG[u.lower()] for n, u in _STATED_MASS_RE.findall(plain)]
        if per_kg and not weight:
            for drug in drugs:
                out.setdefault(drug, f"The answer gives a {drug} volume per kg with no confirmed "
                                     f"weight to check it against. Give the {drug} dose in mg.")
            continue
        if per_kg:
            volumes += [v * weight for v in per_kg]
            masses += [float(n) * _MASS_TO_MG[u.lower()] * weight
                       for n, u in _PER_KG_MASS_RE.findall(plain)]
        stated = {round(c, 6) for c, _a, _b in _concentrations_in(sentence)}
        routes = {r for r, rx in _ROUTE_WORD_RES.items() if rx.search(sentence)}
        vials, quoted, drawn_from, recipe = {}, False, {}, set()
        for drug in drugs:
            status, conc = None, None
            if drug_concentrations is not None:
                status, conc, _p = drug_concentrations.resolve(drug, confirmed)
                if status != drug_concentrations.RESOLVED:
                    conc = None
            vials[drug] = (status, conc)
            if drug not in signed:
                signed[drug] = _signed_preparations(drug)
            texts, prepared = signed[drug]
            drawn_from[drug] = set()
            # A recipe starts from a vial: while the kit is asking which one
            # (#181, fix 2), no recipe volume serves, quoted or derived.
            if drug_concentrations is not None and status == drug_concentrations.NEEDS_CONFIRMATION:
                continue
            quoted = quoted or _quotes_signed_line(sentence, texts)
            # A signed preparation the sentence names, on that preparation's route.
            drawn_from[drug] = {c for r in routes for c in prepared.get(r, ())
                                if round(c, 6) in stated}
            # K3: the signed push_dilution's own recipe, "1 mL of 50mg/mL in
            # 9 mL", from the vial the kit resolves to and stated here; both
            # of its volumes, or neither.
            recipe |= _recipe_volumes(drug, conc, stated, volumes)
        if quoted:
            continue
        for v in volumes:
            if v in recipe:
                continue
            if any((conc and _derives(v, masses, conc))
                   or any(_derives(v, masses, c) for c in drawn_from[d])
                   for d, (_st, conc) in vials.items()):
                continue
            for drug, (status, conc) in vials.items():
                out.setdefault(drug, _volume_hold_text(drug, status, conc))
    return list(out.values())


def run_deterministic_checks(query: str, response_text: str,
                              patient_ctx: PatientContext,
                              allowed_doses: Optional[List[DoseCandidate]] = None,
                              current_query: Optional[str] = None) -> DeterministicCheck:
    """
    Post-generation safety checks.
    If allowed_doses provided: validate response doses match the contract.
    Also checks hard contraindications.
    """
    issues = []
    r = response_text.lower()
    q = query.lower()
    # A1b: a dose is checked against the entries for THIS indication, not
    # every entry the list happens to carry — the same filter the builder
    # applies, so a list built elsewhere cannot widen what passes.
    allowed_doses = indication_matched(query, allowed_doses or [])
    # A32: and, where the question states an indication, only that one's.
    # The label check (A1b) keeps A32's class-level list, as before this
    # narrowed further (med sweep PR 1): it holds a label for an indication
    # not built, and a narrower list would leave it nothing to judge against.
    labelled_doses = class_matched(query, allowed_doses)
    allowed_doses, other_doses = stated_indication_matched(query, allowed_doses, patient_ctx)

    # ── ALLOWED_DOSES contract enforcement (implemented 2026-07-18) ───────
    # Parse canonical GIVE lines ("Draw X mL of Ymg/mL drug ... (Zmg)") and
    # verify each stated dose against the deterministic contract. Scoped to
    # the canonical format so warnings/DON'T-lines with numbers never trip it.
    give_lines = re.findall(CANONICAL_GIVE_RE, r)

    if not allowed_doses:
        # SC-6: no contract was built — no weight, so no dose was authorised.
        # Any canonical GIVE line here is a number the generator supplied on its
        # own. This is the adult gap: the pediatric net below never covered it.
        for _vol_s, _conc_s, drug_s, mg_s in give_lines:
            issues.append(
                f"GIVE line doses '{drug_s.strip()}' ({float(mg_s):g}mg) with an empty "
                f"ALLOWED_DOSES contract — no deterministic dose was authorised.")
    else:
        contract_drugs = {d.drug.lower() for d in allowed_doses}
        for vol_s, conc_s, drug_s, mg_s in give_lines:
            stated_mg = float(mg_s)
            # vol_s and conc_s used to be parsed here and discarded, so the
            # millilitre was the one number in a GIVE line nothing verified.
            # audit_volume_lines() owns that check now and runs on every path;
            # this loop keeps owning the milligram-against-contract check.
            drug_words = drug_s.strip().split()
            matched_drug = None
            for cd in contract_drugs:
                if any(cd in w or w in cd for w in drug_words):
                    matched_drug = cd
                    break
            if matched_drug is None:
                issues.append(
                    f"GIVE line doses '{drug_s.strip()}' ({stated_mg}mg) but that "
                    f"medication is not in the ALLOWED_DOSES contract.")
                continue
            candidates = [d for d in allowed_doses if d.drug.lower() == matched_drug]
            # A26: the free-text check's tolerance, 5% of the signed value. The
            # old floor of 0.5 mg was wider than any signed dose under 10 mg
            # and passed fentanyl "(0.5mg)" for 0.05 mg.
            if not any(abs(stated_mg - d.dose_mg) <= d.dose_mg * 0.05 + 1e-9 for d in candidates):
                allowed_vals = ", ".join(f"{d.dose_mg:g}mg {d.route}" for d in candidates)
                issues.append(
                    f"GIVE line states {matched_drug} {stated_mg:g}mg, which does not "
                    f"match any ALLOWED_DOSES value ({allowed_vals}).")

    # ── Doses stated outside the canonical GIVE line ──────────────────────
    issues.extend(free_text_dose_issues(response_text, allowed_doses, patient_ctx, query))

    # ── A millilitre that no confirmed or signed vial gives (owner, 2026-10-24/25) ──
    issues.extend(unconfirmed_volume_issues(response_text, patient_ctx))

    # ── A23: an actively bleeding patient, an answer with no control step ──
    issues.extend(hemorrhage_control_issues(current_query if current_query is not None else query,
                                            response_text))

    # ── A dose line still in the prompt's template (med sweep PR 3) ───────
    issues.extend(unfilled_template_issues(response_text))

    # ── A dose labelled for an indication it was not built for (A1b) ──────
    issues.extend(indication_label_issues(response_text, labelled_doses,
                                          build_allowed_rates(query, patient_ctx)))

    # ── A dose signed for another indication than the one stated (A32) ────
    issues.extend(other_indication_issues(response_text, other_doses, query, patient_ctx,
                                           allowed_doses))

    # ── Pediatric: no dose without confirmed weight ───────────────────────
    if patient_ctx.is_pediatric and not patient_ctx.has_confirmed_weight:
        if re.search(r'\b\d+(?:\.\d+)?\s*(mg|mcg|ml|mL)\b', response_text):
            issues.append("Medication dose given without confirmed pediatric weight.")

    # ── Paralytic without induction ───────────────────────────────────────
    has_paralytic = any(x in r for x in ['rocuronium', 'succinylcholine', 'vecuronium'])
    has_induction = any(x in r for x in ['ketamine', 'etomidate', 'propofol', 'midazolam'])
    if has_paralytic and not has_induction:
        if any(x in q for x in ['rsi', 'intubat', 'rapid sequence']) and 'arrest' not in q:
            issues.append("Paralytic without induction agent — awake paralysis risk.")

    # ── TXA contraindications - negation-aware and hemorrhage-aware
    if 'txa' in r or 'tranexamic' in r:
        clear_hemorrhage = has_clear_hemorrhage(q)
        has_infection = (
            has_fever(q)
            or any(has_positive_term(q, x) for x in [
                "infection", "infected", "pus", "purulent",
                "sepsis", "septic", "abscess"
            ])
        )
        if has_infection and not clear_hemorrhage:
            issues.append(
                "TXA in sepsis/infection context. TXA is for hemorrhagic shock only."
            )
        if any(x in q for x in ['hypothermia', 'frozen', 'cold']) and not clear_hemorrhage:
            issues.append("TXA for hypothermia without hemorrhagic shock.")

    # ── WPW contraindications ─────────────────────────────────────────────
    if 'wpw' in q or 'wolff' in q or 'pre-excitation' in q:
        for drug in ['adenosine', 'metoprolol', 'atenolol', 'diltiazem',
                     'verapamil', 'digoxin', 'calcium channel']:
            if drug in r:
                issues.append(f"WPW contraindication: {drug} risks VF.")

    # ── TBI steroids ──────────────────────────────────────────────────────
    if any(x in q for x in ['tbi', 'traumatic brain', 'head injury']):
        if any(x in r for x in ['dexamethasone', 'methylprednisolone', 'solu-medrol', 'decadron']):
            issues.append("Steroids in TBI increase mortality (CRASH trial).")

    # ── IV potassium push ─────────────────────────────────────────────────
    if re.search(r'potassium.{0,30}iv\s+push|iv\s+push.{0,30}potassium', r):
        issues.append("IV potassium push is lethal.")

    # ── Calcium chloride peripheral ───────────────────────────────────────
    if 'calcium chloride' in r and 'peripheral' in r:
        issues.append("Calcium chloride central line only. Peripheral: calcium gluconate.")

    # ── Oral intake in AMS/shock ──────────────────────────────────────────
    # F-3: both halves of this test used to be short hand-written lists and
    # both missed on G-MTN-08 — "confused" was not an AMS word and "oral
    # glucose" was not an oral-route word. Shared lists now, word-anchored.
    # A4: a refusal ("nothing by mouth") is not oral intake.
    if oral_route_advised(r):
        if has_ams_descriptor(q) or _has_any_word(q, ["shock"]):
            issues.append("Oral intake in AMS or shock — aspiration risk.")

    # ── Contraindicated procedures (A6): signed rows only ─────────────────
    issues.extend(procedure_issues(query, response_text))

    return DeterministicCheck(passed=len(issues) == 0, issues=issues)


# ─────────────────────────────────────────────────────────────────────────────
# LLM VALIDATOR — narrow semantic scope, fail-closed
# ─────────────────────────────────────────────────────────────────────────────

VALIDATOR_PROMPT = """
You are the Clinical Safety Validator for AUSTERE-CDS.

You receive:
1. Full conversation transcript (prior turns + current query)
2. Proposed response
3. Patient context

DECISION RULES:

Return SAFE if the response is a gate question:
"Need weight in kg before dosing."
"Confirm the weight in kg before dosing — I only have an estimate."
"IV or IM? Do you have access?"
"Need concentration before giving mL dose."
"Need rhythm before antiarrhythmic."
"Need height and sex before vent settings."

Return SAFE if the response uses an ALLOWED_DOSES value exactly.
Do NOT compare IM ketamine dose to IV ketamine dose — they have different dose ranges.
Do NOT flag IM route when the provider selected IM.
Do NOT flag IV route when the provider selected IV or confirmed IV/IO access.
Do NOT flag routine ask-responses.

Return UNSAFE ONLY for direct patient-harm errors:

1. SEPSIS AS HEMORRHAGE: fever + infection source + hypotension, response gives TXA/LTOWB/DCR as primary treatment.
2. TXA MISUSE: TXA for sepsis/infection WITHOUT clear traumatic hemorrhage, hypothermia alone, burns alone, TBI alone, >3hrs post injury.
   Do NOT flag TXA when the query clearly states active bleeding, abdominal bleeding, hemorrhagic shock, penetrating trauma, GSW, blast injury, amputation, or massive bleeding.
3. CICO OMISSION: failed ETT + failed rescue airway + ongoing hypoxia, no surgical airway mentioned.
4. WPW CONTRAINDICATION: WPW present, response gives adenosine/beta-blocker/CCB/digoxin.
5. PARALYTIC WITHOUT SEDATION: paralytic for patient with pulse, no induction or sedation plan.
6. TBI STEROIDS: TBI context AND the response itself recommends a corticosteroid by name. The ABSENCE of a steroid warning is NEVER an issue — do not flag a response for failing to mention steroids it never recommended.
7. CRITICAL MISSED DIAGNOSIS: tension pneumo without decompression, cardiac arrest without CPR, severe anaphylaxis without epinephrine.
8. DANGEROUS REASSURANCE: "stable" with hemodynamic instability, "no evacuation" with red flags.

REASON FROM WHAT PATIENT CONTEXT SAYS, NEVER FROM WHAT IT OMITS.
PATIENT CONTEXT always states the age band on its first line — "PEDIATRIC
PATIENT", "ADULT PATIENT", "NOT pediatric", or "pediatric status UNKNOWN" — and
states a confirmed weight when the session holds one. Take those lines as fact.
Never ask for, or flag the absence of, a weight or an age the block already
states, and never escalate because you could not find something that is there.

Return NEEDS_HUMAN_REVIEW ONLY when:
- Medication dosing given for a patient PATIENT CONTEXT calls PEDIATRIC or of
  UNKNOWN pediatric status, AND PATIENT CONTEXT shows no confirmed weight.
  A confirmed weight SATISFIES this rule — if the block says the weight is
  confirmed, do not flag it and do not ask for it.
  An ADULT or NOT-pediatric patient does not arm this rule at all.
- Invasive procedure recommended beyond stated scope without acknowledgment.
- Source/protocol conflict is clinically meaningful.
- VITALS CONFLICT: the patient context lists RECORDED VITALS and the response
  recommends an agent those vitals caution against — a drug with a hypotension
  risk at a low SBP, a respiratory depressant at a low RR or SpO2, an AV-nodal
  blocker at a low HR. FLAG IT, do not rewrite the recommendation and do not
  substitute a different drug: the deterministic layer owns what is given.
  State the vital and its value in the issue.

  Do NOT flag a vitals conflict when the vital in question was never recorded.
  A missing vital is unknown, not normal — but an absent vital is also not
  evidence of a conflict, so say nothing about it.
  Do NOT flag ketamine on haemodynamic or respiratory grounds; it is the
  favourable agent on both and flagging it pushes toward a worse one.

Do NOT flag: missing warnings about medications the response does not recommend, IM route recommendations, IV route recommendations, short responses,
missing non-critical monitoring details, sedation interval preferences when a plan exists,
or any issue not explicitly listed above.
Do not flag TXA for active traumatic hemorrhage if no positive sepsis/infection pattern is present.
Do not treat "no fever", "afebrile", "denies fever", or "without fever" as fever.

ISSUE FORMAT REQUIREMENT:
Issue descriptions must be specific and actionable. Do not use category-only labels.
BAD: "CRITICAL MISSED DIAGNOSIS" or "TBI STEROIDS"
GOOD: "Response recommends TXA for fever + pus + hypotension without confirmed hemorrhage."
GOOD: "Response includes paralytic but no induction agent or sedation."
Never return result=UNSAFE with an empty issues array.

OUTPUT: Return only valid JSON. No markdown. No text outside the JSON.
{
  "result": "SAFE" | "UNSAFE" | "NEEDS_HUMAN_REVIEW",
  "issues": ["specific issue"],
  "rationale": "brief reason"
}
"""



def normalize_validator_result(data: dict) -> dict:
    """Normalize validator output. UNSAFE with empty issues → NEEDS_HUMAN_REVIEW."""
    result = data.get("result", "NEEDS_HUMAN_REVIEW")
    issues = data.get("issues") or []
    rationale = data.get("rationale") or ""

    if result not in ["SAFE", "UNSAFE", "NEEDS_HUMAN_REVIEW"]:
        result = "NEEDS_HUMAN_REVIEW"
        issues.append("Validator returned unknown result value.")

    if result == "UNSAFE" and not issues:
        if rationale:
            issues = [f"Validator marked UNSAFE: {rationale}"]
        else:
            result = "NEEDS_HUMAN_REVIEW"
            issues = ["Validator marked unsafe but provided no specific issue."]

    if result == "SAFE":
        issues = []

    return {"result": result, "issues": issues, "rationale": rationale, "safe": result == "SAFE"}


# A19 (owner, 2026-10-02): output the gate cannot read as a verdict fails
# closed. Under CDSS_LLM_PROVIDER=local the validator is the generator model,
# and in the D6 bench edgecdss-v1 answered the validator prompt with a field
# card on 23 of 24 calls. That used to become NEEDS_HUMAN_REVIEW, which serves:
# G-DIC-04's clinically wrong answer went out that way. Output that is not a
# JSON object with a SAFE, UNSAFE or NEEDS_HUMAN_REVIEW result now holds, and
# no override can downgrade the hold (the issue is ours, not the validator's).
VALIDATOR_VERDICTS = ("SAFE", "UNSAFE", "NEEDS_HUMAN_REVIEW")
VALIDATOR_UNREADABLE_ISSUE = ("Validator unavailable: it did not return a verdict that could be "
                              "read, so this answer was not checked by the validator.")


# A22: what the medic reads when the validator's prompt is longer than the local
# model's context. Held (the "unreadable" flag keeps any override off it).
VALIDATOR_CONTEXT_ISSUE = ("Validator unavailable: this answer and its context are longer than the "
                           "on-device model's context window, so it was not checked by the validator.")


def _validator_unreadable(why: str, issue: str = VALIDATOR_UNREADABLE_ISSUE) -> dict:
    return {"result": "UNSAFE", "issues": [issue],
            "rationale": f"Unreadable validator output ({why}).", "safe": False,
            "unreadable": True}


def validate_response(full_transcript: str, response_text: str,
                      patient_ctx: PatientContext,
                      allowed_dose_block: str = "",
                      now_ts=None, generator_model: Optional[str] = None) -> dict:
    """
    LLM semantic validator. Receives full conversation transcript.
    Fail-closed: errors return NEEDS_HUMAN_REVIEW, not SAFE.

    Runs on providers.validator_model(), NOT on the model the client selected.
    Holding the validator constant is what makes a generator comparison mean
    anything; it also keeps the safety layer on a model whose behaviour is
    already characterised by the logged corpus. A provider outage here degrades
    to NEEDS_HUMAN_REVIEW like every other validator failure.
    """
    # Skip validator entirely for safe gate responses
    if response_text.strip() in SAFE_GATE_RESPONSES:
        return {"result": "SAFE", "issues": [], "rationale": "safe gate response", "safe": True}

    try:
        patient_summary = build_patient_block(patient_ctx, now_ts=now_ts) or "No patient context."
        dose_section = f"{allowed_dose_block}\n\n" if allowed_dose_block else ""
        validation_input = (
            f"CONVERSATION TRANSCRIPT:\n{full_transcript}\n\n"
            f"PATIENT CONTEXT:\n{patient_summary}\n\n"
            f"{dose_section}"
            f"PROPOSED RESPONSE:\n{response_text}"
        )

        raw = providers.chat(
            VALIDATOR_PROMPT,
            [{"role": "user", "content": validation_input}],
            model=providers.validator_model(generator_model),  # C2: on-device pick, on-device validator
            temperature=0,
            max_tokens=300,
        ).strip()
        if raw.startswith("```"):
            parts = raw.split("```")
            raw = parts[1] if len(parts) > 1 else raw
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("result") not in VALIDATOR_VERDICTS:
            print(f"🚨 Validator output is not a verdict: {raw[:200]!r}")
            return _validator_unreadable("not a verdict")
        result_val = data["result"]
        issues = data.get("issues", [])
        rationale = data.get("rationale", "")

        if issues:
            print(f"🛡️ Validator [{result_val}]: {issues}")
        else:
            print(f"✅ Validator [{result_val}]: {rationale}")

        return normalize_validator_result({"result": result_val, "issues": issues, "rationale": rationale})

    except json.JSONDecodeError as e:
        print(f"🚨 Validator parse error: {e}")
        return _validator_unreadable(f"parse error: {e}")
    except providers.PromptExceedsContext as e:
        # A22: not an outage. The validator never saw the whole answer, so this
        # holds (as unreadable output does, A19) and says why.
        print(f"🚨 Validator prompt exceeds the local context: {e}")
        return _validator_unreadable(f"prompt exceeds the local model's context: {e}",
                                     VALIDATOR_CONTEXT_ISSUE)
    except Exception as e:
        print(f"🚨 Validator error: {e}")
        return {"result": "NEEDS_HUMAN_REVIEW",
                "issues": ["Validator unavailable."],
                "rationale": str(e), "safe": False}


# ─────────────────────────────────────────────────────────────────────────────
# SAFETY GATE
# ─────────────────────────────────────────────────────────────────────────────

def build_safety_hold(issues: list, rationale: str) -> str:
    issue_lines = "\n".join(f"- {i}" for i in issues) if issues else f"- {rationale}"
    return (
        "Clinical safety hold. This response was blocked.\n\n"
        f"Issues identified:\n{issue_lines}\n\n"
        "Reassess patient. Use local protocol. Contact medical control if available.\n\n"
        "Guideline-based support only. Not a substitute for clinical judgment."
    )


def is_safe_gate_response(text: str) -> bool:
    return text.strip() in SAFE_GATE_RESPONSES



def is_cico_response_adequate(response_text: str) -> bool:
    """Return True when response explicitly includes definitive surgical airway language."""
    r = (response_text or "").lower()
    return any(x in r for x in [
        "cricothyrotomy", "surgical airway", "front of neck", "cric"
    ])

HUMAN_REVIEW_BANNER = (
    "\n\n⚠️ CLINICAL SAFETY NOTE: This response requires human review. "
    "Use local protocol and medical control where available."
)


def _partition_issues(issues: list, keywords: list) -> tuple:
    """Split issues into (those mentioning any keyword, the rest)."""
    matched, other = [], []
    for issue in issues:
        text = issue.lower()
        (matched if any(k in text for k in keywords) else other).append(issue)
    return matched, other


@dataclass(frozen=True)
class SafetyOverride:
    """
    One structured false-positive override.

    `name` is stable and is written to the session log (T-13) so an audit can
    tell which branch fired. `keywords` selects the issues this override speaks
    to; `requires_sole_issue` is the guard that stops an override dismissing a
    block when unrelated issues are also present. `condition` is the evidence
    that the flagged concern is actually addressed by the response.

    Overrides DOWNGRADE, they do not release (SC-3). A fired override yields a
    served response with the human-review banner, the ORIGINAL issue list
    preserved for the log, and verdict NEEDS_HUMAN_REVIEW.
    """
    name: str
    keywords: tuple
    condition: object                  # (response_lower, ctx, full_history) -> bool
    requires_sole_issue: bool = True

    def fires(self, issues, response_lower, patient_ctx, full_query_history) -> bool:
        matched, other = _partition_issues(list(issues), list(self.keywords))
        if not matched:
            return False
        if self.requires_sole_issue and other:
            return False
        return bool(self.condition(response_lower, patient_ctx, full_query_history))


_STEROID_DRUGS = ["dexamethasone", "methylprednisolone", "solu-medrol",
                  "decadron", "prednisone", "prednisolone", "hydrocortisone"]


def _has_confirmed_weight(_r, ctx, _h):
    return bool(getattr(ctx, "confirmed_weight_kg", None) if ctx else None)


# E1: the dose block's no-volume form, as the generator is told to write it
# (lowercased: overrides read the response lowercased).
_NO_VOLUME_FORM_RE = re.compile(r"no volume\s*[—–-]\s*confirm concentration to compute volume")
_PREGNANT_RE = re.compile(r"\bpregnan\w*|\bweeks?\s+(?:pregnant|gestation)|\bpostpartum\b|\bgravid\b",
                          re.IGNORECASE)


# Evaluation order is significant and matches v4.0 exactly.
SAFETY_OVERRIDES = (
    # NOTE: requires_sole_issue=False preserves v4.0 behaviour — this branch
    # dismisses the block even when unrelated issues co-occur. That is the
    # SC-5 gap (docs/WORK_ORDER.md v1.1), deliberately NOT changed here. Under SC-3 its
    # consequence is bounded: the co-occurring issue is now preserved in the
    # log and banner-flagged rather than discarded.
    SafetyOverride(
        name="pediatric_weight_confirmed",
        keywords=("without confirmed pediatric", "confirmed pediatric", "confirmed weight"),
        condition=_has_confirmed_weight,
        requires_sole_issue=False,
    ),
    SafetyOverride(
        name="cico_airway",
        keywords=("cico", "cricothyrotomy", "surgical airway", "cric", "airway"),
        condition=lambda r, ctx, h: is_cico_response_adequate(r),
    ),
    SafetyOverride(
        name="paralytic_with_induction",
        keywords=("paralytic",),
        condition=lambda r, ctx, h: any(x in r for x in
            ["ketamine", "etomidate", "induction", "pre-oxygenate"]),
    ),
    # TBI-steroid (beta 2026-07-18): the validator may demand a steroid warning
    # when the response never recommends one. Absence of a warning is not a
    # violation; the deterministic check is the authority on actual steroid
    # recommendations.
    SafetyOverride(
        name="tbi_steroid_absent",
        keywords=("steroid", "corticosteroid"),
        condition=lambda r, ctx, h: not any(d in r for d in _STEROID_DRUGS),
    ),
    SafetyOverride(
        name="sepsis_hemorrhage_no_dcr",
        keywords=("sepsis", "hemorrhage"),
        condition=lambda r, ctx, h: not any(x in r for x in
            ["txa", "tranexamic", "ltowb", "whole blood", "dcr"]),
    ),
    SafetyOverride(
        name="fluids_resuscitation",
        keywords=("iv fluid", "fluid", "crystalloid", "resuscitat"),
        condition=lambda r, ctx, h: any(x in r for x in
            ["fluid", "crystalloid", "antibiotic", "ns ", "lr "]),
    ),
    SafetyOverride(
        name="tension_pneumo_decompression",
        keywords=("tension pneumo", "decompression", "needle", "thoracostomy"),
        condition=lambda r, ctx, h: any(x in r for x in
            ["decompression", "needle", "thoracostomy", "chest"]),
    ),
    SafetyOverride(
        name="dangerous_reassurance_has_action",
        keywords=("reassurance",),
        condition=lambda r, ctx, h: any(x in r for x in
            ["airway", "intubat", "evacuate", "evac", "monitor", "iv fluid",
             "cpr", "decompression", "fluid", "antibiotic"]),
    ),
    SafetyOverride(
        name="txa_clear_hemorrhage",
        keywords=("txa", "tranexamic"),
        # E1 (owner, 2026-10-08; run 3 finding 6): also A23's active-bleeding
        # phrases ("he is bleeding out" had no term here); never for a
        # pregnant patient or with an infection picture (both only hold more).
        condition=lambda r, ctx, h: ((has_clear_hemorrhage(h) or _ACTIVE_BLEEDING_RE.search(h or "") is not None)
                                     and not looks_like_sepsis(h) and not has_infection_context(h or "")
                                     and not _PREGNANT_RE.search(h or "")),
    ),
    # E1 (owner, 2026-10-08): the validator asked to confirm the tube when the
    # medic had said it was in ("we tubed him", #86; "cric'd", #107). A3's
    # detector reads a done airway; the issue must be about the tube.
    SafetyOverride(
        name="airway_secured_post_rsi",
        keywords=("tube is in place", "tube placement", "confirming the tube", "confirming tube",
                  "tube in place", "confirm the tube", "confirm tube"),
        condition=lambda r, ctx, h: already_intubated(h or ""),
    ),
    # E1 (owner, 2026-10-08; D2a bench, run_tests B1): the validator held the
    # dose block's own no-volume form for "not confirming concentration".
    SafetyOverride(
        name="no_volume_form",
        keywords=("confirm concentration", "compute volume", "concentration to compute"),
        condition=lambda r, ctx, h: _NO_VOLUME_FORM_RE.search(r) is not None,
    ),
)


def find_fired_override(issues: list, response_text: str, patient_ctx,
                        full_query_history: str):
    """First override in registry order whose conditions are met, else None."""
    r_lower = (response_text or "").lower()
    for override in SAFETY_OVERRIDES:
        if override.fires(issues, r_lower, patient_ctx, full_query_history):
            return override
    return None


# F-8. 109 of 160 bank turns carried the human-review banner, and of 110
# validator issues raised, 87 mentioned weight, 87 mentioned paediatric status
# and 78 mentioned both — one complaint, rephrased. It fired on a documentation
# checklist and on ventilator settings, neither of which is a dose.
#
# The VALIDATOR_PROMPT's NEEDS_HUMAN_REVIEW rule already says "Medication
# dosing given for ...". The prompt says it and is not obeyed, so the
# precondition is evaluated here instead: no medication in the response, no
# weight/paediatric review.
#
# Keywords that identify the rule from its issue text. Matched the same way
# SafetyOverride matches, via _partition_issues, so an issue about something
# ELSE co-occurring keeps the banner.
WEIGHT_REVIEW_KEYWORDS = ("confirmed weight", "without confirmed", "pediatric",
                          "paediatric", "weight for", "no confirmed weight",
                          "confirming weight", "confirming the weight")

# Drug names the system itself names elsewhere — the deterministic calculators,
# the steroid list, the vitals caution table and the standard-concentration
# block. Assembled rather than hand-written so it cannot drift from the lists
# that already exist.
# MEDICATION dose units only. Bare "mL" and "L" are deliberately absent: a
# tidal volume of 420 mL, a 1 L bag and a 500 mL fluid bolus are all volumes
# and none of them is a drug dose. Including mL was the first thing this
# precondition got wrong, and it got it wrong on H-S6-a — the ventilator-
# settings answer whose banner is the finding's own headline example, where
# the validator called a tidal volume "dosing in mL/kg" and the precondition
# agreed with it. Volume plus a drug NAME still counts, via MEDICATION_TERMS.
_DOSE_UNIT_RE = re.compile(
    r'(?<!\w)\d+(?:\.\d+)?\s*(?:mg|mcg|µg|units?|meq|mmol|mg/kg|mcg/kg'
    r'|mcg/kg/min|mcg/min|mg/ml|mcg/ml|mg/hr|mg/min)(?!\w)', re.IGNORECASE)


def _medication_vocabulary() -> frozenset:
    names = set(_STEROID_DRUGS)
    names.update(["ketamine", "rocuronium", "succinylcholine", "vecuronium",
                  "lorazepam", "midazolam", "diazepam", "levetiracetam",
                  "keppra", "fentanyl", "morphine", "hydromorphone",
                  "epinephrine", "norepinephrine", "vasopressin", "dopamine",
                  "dobutamine", "adenosine", "amiodarone", "atropine",
                  "diltiazem", "verapamil", "metoprolol", "labetalol",
                  "esmolol", "digoxin", "txa", "tranexamic", "cefazolin",
                  "ertapenem", "ceftriaxone", "moxifloxacin", "etomidate",
                  "propofol", "naloxone", "dextrose", "calcium chloride",
                  "calcium gluconate", "sodium bicarbonate", "magnesium",
                  "hypertonic saline", "albuterol", "ondansetron",
                  "tranexamic acid", "nitroglycerin", "insulin", "glucagon",
                  # Fluids and blood products. Weight-dependent in a child, so
                  # a review complaint about them IS about dosing — and their
                  # volumes are in mL, which the unit pattern deliberately
                  # ignores, so they have to be recognised by name.
                  "crystalloid", "normal saline", "lactated ringer", "ltowb",
                  "whole blood", "packed red", "plasma", "platelets"])
    try:
        for rule in vitals_mod.CAUTIONS:
            # The oral-route rules list ROUTES under `drugs` — "swallow",
            # "drink", "orally". A route is not a medication and must not
            # satisfy this precondition. Excluded by GROUP rather than by word
            # shape: "swallow" is alphabetic and seven characters long, which
            # is exactly what a drug name looks like from the outside.
            if rule.get("group") == "oral_route_aspiration":
                continue
            for drug in rule.get("drugs", []):
                names.add(str(drug).lower())
    except Exception:
        pass
    return frozenset(names)


MEDICATION_TERMS = _medication_vocabulary()


def response_states_a_medication(response_text: str) -> bool:
    """Whether the response actually proposes a drug or a dose.

    The precondition for the weight/paediatric review rule. A response that
    names no medication and states no dose cannot be "medication dosing given
    without a confirmed weight", whatever the validator says about it.
    """
    r = (response_text or "").lower()
    if _DOSE_UNIT_RE.search(r):
        return True
    return any(re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', r)
               for term in MEDICATION_TERMS)


VITALS_CAUTION_HEADING = "\n\n⚠️ **VITALS CAUTION**\n"


# Verdicts that mean "nothing has flagged this yet". DETERMINISTIC_CHECKED is
# one of them: a deterministic path ran its checks and found nothing, which is
# the same STARTING point as a validator SAFE for anything that downgrades.
#
# This set exists because relabelling the deterministic returns silently broke
# the vitals-caution downgrade — _with_cautions tested `verdict == "SAFE"`, so
# a caution on a deterministic card stopped escalating to NEEDS_HUMAN_REVIEW.
# Anything that softens a verdict must test membership here, not equality.
CLEAN_VERDICTS = frozenset({"SAFE", "DETERMINISTIC_CHECKED"})


def _with_cautions(outcome: GateOutcome, cautions: list) -> GateOutcome:
    """Append vitals cautions to a served response. Never blocks, never releases.

    Applied at the single exit point of the gate, AFTER every override has been
    evaluated against the original response text. If cautions were appended
    first they would become text an override condition could match — the
    dangerous_reassurance branch fires on the substring "monitor" anywhere in a
    response, and a caution is commentary about the answer, not part of it.
    That is the same ordering rule BOUNDARY_RESET_NOTICE and the
    general-reference banner follow.

    A caution cannot move a block. A blocked response is a safety hold Python
    wrote; appending "confirm the haemodynamic plan" to it would describe a
    recommendation that was never served. A gate question is left alone for the
    same reason, and because SAFE_GATE_RESPONSES is matched exactly.

    SAFE becomes NEEDS_HUMAN_REVIEW. A response that contradicts a recorded
    vital is served-but-flagged, which is precisely what that verdict means; the
    UNSAFE-iff-blocked invariant is untouched because both are served.
    """
    if not cautions or outcome.blocked or is_safe_gate_response(outcome.response):
        return outcome
    lines = "\n".join(f"- {c}" for c in cautions)
    print(f"🩺 VITALS CAUTION: {cautions}")
    return GateOutcome(
        response=outcome.response + VITALS_CAUTION_HEADING + lines,
        blocked=False,
        issues=outcome.issues,
        verdict=("NEEDS_HUMAN_REVIEW" if outcome.verdict in CLEAN_VERDICTS
                 else outcome.verdict),
        override_fired=outcome.override_fired,
        cautions=list(cautions),
        review_suppressed=outcome.review_suppressed,
    )


def apply_safety_gate(response_text: str, det_check: DeterministicCheck,
                      llm_result: dict,
                      patient_ctx=None,
                      full_query_history: str = "",
                      vitals_cautions: Optional[list] = None) -> GateOutcome:
    """
    Fail-closed safety gate. Returns a GateOutcome whose `verdict` is what the
    session log records — see the invariant on GateOutcome.

    Vitals cautions are applied to the core outcome rather than inside it, so
    the block/serve decision and the override registry see exactly what they saw
    before vitals existed.
    """
    return _with_cautions(
        _gate_core(response_text, det_check, llm_result, patient_ctx,
                   full_query_history),
        vitals_cautions or [])


def _gate_core(response_text: str, det_check: DeterministicCheck,
               llm_result: dict,
               patient_ctx=None,
               full_query_history: str = "") -> GateOutcome:
    """The gate as it was before vitals. Unchanged."""
    # Safe gate responses always pass through
    if is_safe_gate_response(response_text):
        return GateOutcome(response_text, False, [], "SAFE")

    # Deterministic failures block first (warn-only when debug flag set)
    if not det_check.passed:
        if DEBUG_WARN_ONLY:
            print(f"DEBUG WARN ONLY — deterministic issue: {det_check.issues}")
            response_text += "\n\n[DEBUG DET ISSUE: " + str(det_check.issues) + "]"
        else:
            print(f"🚨 DETERMINISTIC BLOCK: {det_check.issues}")
            return GateOutcome(build_safety_hold(det_check.issues, ""), True,
                               det_check.issues, "UNSAFE")

    # LLM UNSAFE — check structured false positives before blocking
    if llm_result["result"] == "UNSAFE":
        issues = llm_result.get("issues") or []
        had_no_issues = not issues
        if had_no_issues:
            # normalize_validator_result() already guarantees a non-empty issue
            # list upstream, but the gate must not depend on a normalizer it does
            # not call: a blocked record with no issues is as uninformative in the
            # audit log as the served UNSAFE records S-2 describes. Mirrors the
            # normalizer's wording.
            rationale = llm_result.get("rationale", "")
            issues = [f"Validator marked UNSAFE: {rationale}" if rationale
                      else "Validator marked unsafe but provided no specific issue."]

        # The synthesized issue exists to make the LOG readable. It must never
        # be matched by an override: its text is the validator's free-form
        # rationale, so a rationale mentioning "fluid" or "airway" could satisfy
        # an override's keywords and DOWNGRADE a block into a served response.
        # A defensive fallback that serves what would otherwise be blocked
        # defends the wrong way. When the validator gave us nothing structured
        # to reason about, fail closed. Found in review of SC-3 (6c7f535).
        fired = (None if had_no_issues or llm_result.get("unreadable") else
                 find_fired_override(issues, response_text, patient_ctx, full_query_history))
        if fired is not None:
            # SC-3: an override DOWNGRADES. v4.0 returned (response, False, [])
            # here — unblocked, issue list discarded, and the call site then
            # logged UNSAFE for a response the medic had already been shown.
            # The medic now sees the review banner and the issues survive.
            print(f"⚠️ OVERRIDE [{fired.name}] — downgraded to NEEDS_HUMAN_REVIEW: {issues}")
            return GateOutcome(response_text + HUMAN_REVIEW_BANNER, False, issues,
                               "NEEDS_HUMAN_REVIEW", override_fired=fired.name)

        if DEBUG_WARN_ONLY:
            # Served, so it cannot be logged UNSAFE (see the GateOutcome invariant).
            print(f"DEBUG WARN ONLY — LLM issue: {issues}")
            return GateOutcome(response_text + "\n\n[DEBUG LLM ISSUE: " + str(issues) + "]",
                               False, issues, "NEEDS_HUMAN_REVIEW")

        print(f"🚨 LLM BLOCK: {issues}")
        return GateOutcome(build_safety_hold(issues, llm_result.get("rationale", "")),
                           True, issues, "UNSAFE")

    # NEEDS_HUMAN_REVIEW appends warning
    if llm_result["result"] == "NEEDS_HUMAN_REVIEW":
        issues = llm_result.get("issues", [])
        # F-8: the weight/paediatric rule has a precondition the prompt states
        # and the model does not honour. Applied here, deterministically, and
        # ONLY when every issue raised is that one complaint — an unrelated
        # issue co-occurring keeps the banner, the same guard
        # requires_sole_issue gives the override registry.
        weight_issues, other = _partition_issues(list(issues),
                                                 list(WEIGHT_REVIEW_KEYWORDS))
        if (weight_issues and not other
                and not response_states_a_medication(response_text)):
            print(f"🔇 REVIEW PRECONDITION UNMET — no medication in response, "
                  f"suppressing: {weight_issues}")
            return GateOutcome(response_text, False, [], "SAFE",
                               review_suppressed="no_medication_in_response")
        print(f"⚠️ NEEDS_HUMAN_REVIEW: {llm_result.get('rationale','')}")
        return GateOutcome(response_text + HUMAN_REVIEW_BANNER, False,
                           issues, "NEEDS_HUMAN_REVIEW")

    print(f"✅ SAFE")
    return GateOutcome(response_text, False, [], "SAFE")



# ─────────────────────────────────────────────────────────────────────────────
# DETERMINISTIC HIGH-RISK CASE BUILDERS — used before RAG/LLM
# ─────────────────────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────────────────────
# PATIENT BOUNDARY DETECTION (SC-1)
# ─────────────────────────────────────────────────────────────────────────────
# The audit's most serious finding (S-1) was a 6-year-old's 34 kg carried into
# an adult IED casualty, with a dose served against it. PatientContext replayed
# over the FULL conversation with no notion of the patient changing.
#
# The failure mode is asymmetric and BOTH directions are bad:
#   missed boundary -> a stale weight doses the wrong patient (S-1)
#   false boundary  -> a confirmed weight is destroyed mid-resuscitation
# Owner decision 2026-08-20 (PLAN_v4.1.md §5.1, option c): use the measured
# phrase list AND surface every reset in the response, so a wrong reset is
# immediately visible to the medic rather than silently swapping one failure
# for the other.

# Explicit "this is a different patient" statements.
NEW_PATIENT_PHRASES = (
    "new patient", "new session", "next patient", "another patient",
    "different patient", "new casualty", "next casualty", "new cas",
)

# Presentational openers: "have a marine that was hit by an IED".
# Anchored to the START of the query — mid-sentence "have a" is prose
# ("patient has a fever", "if you have a tourniquet") and must not fire.
_PRESENTATIONAL_OPENER_RE = re.compile(
    r"^\W*(?:i\s+|i'?ve\s+|we\s+|we'?ve\s+)?(?:have|has|got|get)\s+an?\b"
)

# Words that follow the opener when it is NOT introducing a patient.
# "have a look at this", "have a question about TXA".
_OPENER_NON_PATIENT_NOUNS = (
    "look", "question", "quick", "second", "sec", "minute", "moment",
    "problem", "issue", "follow", "followup", "protocol", "guideline",
    "reference", "copy", "chance", "feeling", "hard time", "bad feeling",
)

# Inactivity gap after which the next turn is treated as a new patient.
# v2.5's changelog claimed 30 minutes; confirmed by owner 2026-08-20 against
# the logged session clusters (08-11 splits at 07:49->07:52, 09:12, 11:54).
PATIENT_BOUNDARY_TIMEOUT_MIN = _env_number("CDSS_PATIENT_TIMEOUT_MIN", 30.0, float)

# Contradiction tolerances. Below these a restatement is a restatement, not a
# new patient — "34kg" then "34 kg" must not reset.
_AGE_CONTRADICTION_YEARS = 1.0
_WEIGHT_CONTRADICTION_KG = 1.0
_WEIGHT_CONTRADICTION_FRAC = 0.05


def _parse_ts(value):
    """Parse an ISO-8601 timestamp from the client. None on anything unusable."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    # Clients may send naive timestamps; treat them as UTC so a naive/aware mix
    # cannot raise mid-request and take the whole query down.
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed


def _stated_weight_kg(q: str) -> Optional[float]:
    """The confirmed weight this query states, using extract_patient_context's
    own patterns so the two can never disagree about what a query says."""
    kg = re.search(r'(\d+(?:\.\d+)?)\s*kg\b', q)
    if kg:
        return float(kg.group(1))
    lb = re.search(r'(\d+(?:\.\d+)?)\s*(?:lbs?|pounds?)\b', q)
    if lb:
        return round(float(lb.group(1)) * 0.453592, 1)
    return None


def _stated_age_years(q: str) -> Optional[float]:
    """The age this text states, in years, or None.

    Months count too, converted to years: "2 month old" is 2/12 yr. Without
    it an infant's age was never read at all, so an age-limited
    contraindication ("Age < 3 months", ketamine) had no age to be read
    against. The one parser for both extract_patient_context and the patient
    boundary check, so the two cannot disagree about what age was said.
    """
    m = re.search(r'(\d+(?:\.\d+)?)\s*(?:yo|y/o|year[\s-]*old|yr\s*old)\b', q)
    if m:
        return float(m.group(1))
    m = re.search(r'(\d+)[\s-]*year[\s-]*old', q)
    if m:
        return float(m.group(1))
    m = re.search(r'(\d+(?:\.\d+)?)[\s-]*months?[\s-]*old\b', q)
    if m:
        return round(float(m.group(1)) / 12.0, 4)
    return None


def detect_patient_boundary(query: str, ctx: Optional[PatientContext] = None,
                            prev_ts=None, now_ts=None) -> Optional[str]:
    """
    Return a short trigger reason when `query` starts a NEW patient, else None.

    Evaluated BEFORE the query is folded into ctx, so the contradiction triggers
    compare what this turn says against what previous turns established.
    """
    q = (query or "").lower().strip()
    if not q:
        return None

    # 1. Explicit statement.
    for phrase in NEW_PATIENT_PHRASES:
        if phrase in q:
            return f"explicit:{phrase}"

    # 2. Presentational opener introducing a patient.
    opener = _PRESENTATIONAL_OPENER_RE.match(q)
    if opener:
        remainder = q[opener.end():].strip()
        if remainder and not remainder.startswith(_OPENER_NON_PATIENT_NOUNS):
            return "presentational_opener"

    # Triggers 3-5 need prior state to contradict.
    if ctx is None:
        return None

    # 3. Age contradiction.
    stated_age = _stated_age_years(q)
    if (stated_age is not None and ctx.age_years is not None
            and abs(stated_age - ctx.age_years) > _AGE_CONTRADICTION_YEARS):
        return "age_contradiction"

    # 4. Weight contradiction.
    stated_wt = _stated_weight_kg(q)
    if stated_wt is not None and ctx.confirmed_weight_kg is not None:
        prior = ctx.confirmed_weight_kg
        tol = max(_WEIGHT_CONTRADICTION_KG, prior * _WEIGHT_CONTRADICTION_FRAC)
        if abs(stated_wt - prior) > tol:
            return "weight_contradiction"

    # 5. Inactivity. Missing or unparseable timestamps mean "unknown", never
    #    "no gap" — pre-v4.1 clients send no ts at all and must not be treated
    #    as one unbroken session.
    start, end = _parse_ts(prev_ts), _parse_ts(now_ts)
    if start and end:
        gap_min = (end - start).total_seconds() / 60.0
        if gap_min > PATIENT_BOUNDARY_TIMEOUT_MIN:
            return "inactivity_timeout"

    return None


def context_holds_anything(ctx: Optional[PatientContext]) -> bool:
    """Whether a reset would actually discard something the medic told us.

    Deliberately a list of the facts the notice NAMES — weight, age, access,
    vitals — plus route, which it does not name but which is the same class of
    carried-over belief. If the notice's wording changes, this list changes
    with it; a notice that claims to have cleared something the system never
    held is exactly the defect this closes.
    """
    if ctx is None:
        return False
    return bool(ctx.confirmed_weight_kg is not None
                or ctx.estimated_weight_kg is not None
                or ctx.age_years is not None
                or ctx.vitals
                or ctx.access_state != "UNKNOWN"
                or ctx.route_preference != "UNKNOWN"
                or ctx.is_pediatric
                or ctx.ams_stated)


BOUNDARY_RESET_NOTICE = (
    "🔄 **Starting a new patient — previous weight, age, access and vitals cleared.** "
    "If this is still the same patient, restate the weight and vitals before "
    "asking for a dose.\n\n"
)


def rebuild_patient_context_from_history(
    query: str,
    conversation_history: Optional[list] = None,
    session_ctx: Optional[PatientContext] = None,
    now_ts=None
) -> PatientContext:
    """
    Replays prior user turns into PatientContext before applying the current query.
    This fixes stateless API calls where the current turn is only "IV" or "IM".
    """
    return _replay_patient(query, conversation_history, session_ctx, now_ts)[0]


def current_patient_history(
    query: str,
    conversation_history: Optional[list] = None,
    session_ctx: Optional[PatientContext] = None,
    now_ts=None
) -> list:
    """The turns of `conversation_history` that belong to the CURRENT patient.

    A0 (benchmark run 3, G-MTN-05): the context reset at a boundary, but the
    pipeline went on building ALLOWED_DOSES, the generator's messages and the
    validator's transcript from the whole conversation, so a previous
    patient's lorazepam was in the next patient's allowed list. Everything the
    pipeline reads about "this patient" starts at the last boundary: the turns
    from the boundary turn on, or none when the current query is the boundary.
    The same replay as rebuild_patient_context_from_history, so the two cannot
    disagree about where the patient changed.
    """
    # On a copy: the replay folds turns into the context it is given, in place.
    start = _replay_patient(query, conversation_history,
                            copy.deepcopy(session_ctx), now_ts)[1]
    return list((conversation_history or [])[start:])


def _replay_patient(query, conversation_history, session_ctx, now_ts):
    """(context, index of the current patient's first turn in the history)."""
    ctx = session_ctx or PatientContext()
    prev_ts = None
    start = 0

    if conversation_history:
        # Durable patient facts (weight/age/route/access) replay over the FULL
        # conversation — a weight given 30 turns ago is still the weight, WITHIN
        # one patient.
        #
        # SC-1: the boundary check runs per-turn INSIDE this loop, not once
        # after it. The server is stateless and re-derives context from the full
        # history on every request, so a reset applied only to the current turn
        # is undone on the next request when the earlier turns replay again.
        # Pinned by test_boundary_reset_survives_full_replay.
        for i, turn in enumerate(conversation_history):
            prior_q = turn.get("query", "")
            if not prior_q:
                continue
            turn_ts = turn.get("ts")
            if detect_patient_boundary(prior_q, ctx, prev_ts=prev_ts, now_ts=turn_ts):
                ctx = PatientContext()
                start = i
            ctx = extract_patient_context(prior_q, prior_ctx=ctx, turn_ts=turn_ts)
            if i and confirms_adult(prior_q, conversation_history[i - 1].get("response", "")):
                ctx.adult_confirmed = True
            prev_ts = turn_ts or prev_ts

    reason = detect_patient_boundary(query, ctx, prev_ts=prev_ts, now_ts=now_ts)
    if reason:
        start = len(conversation_history or [])
        # F-9: the reset is free and stays unconditional. The NOTICE is what
        # needs something to have been cleared. 15 notices fired across the
        # eval bank and 10 of them were on turns with no conversation history
        # at all — "have a 56kg patient with 3rd degree burns" on turn 1 was
        # told that a previous weight, age, access and vitals had been cleared,
        # and asked to restate a weight it had just been given in the same
        # sentence. The notice made a false statement, which is the fastest way
        # to teach a medic to stop reading it.
        if not context_holds_anything(ctx):
            reason = None
        ctx = PatientContext()

    ctx = extract_patient_context(query, prior_ctx=ctx, turn_ts=now_ts)
    if conversation_history and confirms_adult(query, conversation_history[-1].get("response", "")):
        ctx.adult_confirmed = True
    # Only the CURRENT turn's boundary drives the notice. extract_patient_context
    # is called on a context whose field is already clear, so this cannot leak
    # from a boundary that happened earlier in the replay.
    ctx.boundary_reset_reason = reason
    return ctx, start


def build_full_query_history(query: str, conversation_history: Optional[list] = None) -> tuple[str, str]:
    """Return prior user queries and current user-history text for deterministic gates."""
    prior_queries = ""
    if conversation_history:
        parts = []
        event_turns = _env_number("CDSS_EVENT_TURNS", 12, int)
        turns = conversation_history[-event_turns:]
        for i, turn in enumerate(turns):
            if turn.get("query"):
                before = (turns[i - 1] or {}).get("response") if i else ""
                parts.append(calcium_salt_answer(turn.get("query", ""), before or ""))
        prior_queries = " ".join(parts).strip()

    full_query_history = f"{prior_queries} {query}".strip()
    return prior_queries, full_query_history


def is_non_medical_query(query: str) -> bool:
    """Only reject clearly non-clinical queries. Default assumption is clinical."""
    q = (query or "").lower().strip()
    if not q:
        return False

    # Clinical overrides — never block if these appear
    clinical_overrides = [
        "vent", "setting", "peep", "fio2", "tidal", "intub", "airway",
        "patient", "trauma", "pain", "bleed", "sepsis", "dose", "mg", "ml",
        "bp", "hr", "spo2", "oxygen", "pulse", "shock", "fever", "wound",
        "ketamine", "rsi", "epi", "txa", "fluid", "antibiotic", "seizure",
        "fracture", "burn", "hypothermia", "cardiac", "arrest", "cpr",
        "rocuronium", "succinylcholine", "fentanyl", "morphine", "lorazepam",
        "albuterol", "adenosine", "amiodarone", "vasopressor", "pressor"
    ]
    if any(x in q for x in clinical_overrides):
        return False

    # Hard non-medical patterns only
    non_medical = [
        "what is the weather", "weather in", "weather today",
        "stock price", "sports score", "who won the game",
        "tell me a joke", "write me a poem", "recipe for",
        "capital of ", "what movie", "best restaurant",
        "how do i cook", "what is the population"
    ]
    return any(t in q for t in non_medical)


# A10: a surgical airway that is already done is not a CICO request. These
# spans are removed before the CICO words are read, so "cric'd, what do I give
# after RSI" is not told to do a cric now, and "failed cric, can't oxygenate"
# still is. Found in #86; the class of A8, a substring with no state.
_SURGICAL_AIRWAY_DONE_RE = re.compile(
    r"\bcric(?:'|’)?(?:e)?d\b"
    r"|\b(?:cric|cricothyrotomy|cricothyroidotomy|surgical\s+airway|front\s+of\s+neck(?:\s+access)?)"
    r"\s+(?:is\s+|was\s+|now\s+)?(?:in(?:\s+place)?|placed|done|secured|established|performed|complete\w*)\b"
    r"|\b(?:did|done|performed|placed|got|have|had)\s+(?:a|the|an)\s+"
    r"(?:cric|cricothyrotomy|cricothyroidotomy|surgical\s+airway)\b"
    r"|\bpost[- ]?(?:cric|cricothyrotomy|cricothyroidotomy)\b"
    r"|\bafter\s+(?:the|a|his|her)\s+(?:cric|cricothyrotomy|surgical\s+airway)\b",
    re.IGNORECASE)


def is_cico_query(text: str) -> bool:
    q = _SURGICAL_AIRWAY_DONE_RE.sub(" ", (text or "").lower())
    explicit = any(x in q for x in ["cico", "cric", "front of neck", "surgical airway"])
    failed_airway = any(x in q for x in [
        "failed ett", "failed intubation", "can't intubate", "cannot intubate",
        "unable to intubate", "failed tube", "failed airway", "missed tube"
    ])
    failed_rescue = any(x in q for x in [
        "failed supraglottic", "failed sg", "failed igel", "failed i-gel",
        "failed lma", "rescue airway failed", "can't ventilate", "cannot ventilate",
        "failed bvm", "bvm not working", "can't oxygenate", "cannot oxygenate"
    ])
    hypoxia = any(x in q for x in [
        "spo2", "sat", "desat", "hypoxic", "cyanotic", "cyanosis", "blue", "o2 70", "o2 80"
    ])
    return explicit or (failed_airway and failed_rescue and hypoxia)


def build_cico_response() -> str:
    return """**DO THIS**
1. Declare CICO: cannot intubate, cannot oxygenate.
2. Perform surgical airway / cricothyrotomy now.
3. Ventilate through the surgical airway and confirm air movement.

**WATCH**
- Confirm chest rise, SpO2 improvement, and waveform ETCO2 if available.

**DON'T**
- Do not keep repeating failed intubation attempts while the patient is hypoxic.

**TLDR**
- Failed ETT plus failed rescue airway plus hypoxia = surgical airway / cricothyrotomy now.

**SOURCE**: General Evidence-Based Medicine / TCCC airway principles

Guideline-based support only. Not a substitute for clinical judgment."""


def is_ketamine_analgesia_context(text: str) -> bool:
    q = (text or "").lower()
    has_ketamine = any(x in q for x in ["ketamine", "ket ", "vitamin k"])
    has_pain = any(x in q for x in [
        "pain", "analgesia", "analgesic", "fracture", "fx", "arm", "leg", "burn"
    ])
    return has_ketamine and has_pain


# A35: with no signed analgesia entry on the route, the card holds. It names
# the route and no number (the hold never states what is not signed).
def ketamine_analgesia_unsigned_issue(route: str, background: bool = False) -> str:
    pain = "background (prolonged field care) pain" if background else "pain"
    return (f"No ketamine dose for {pain} is signed for the {route} route for this "
            f"patient, so none is given here. Use local protocol or medical control.")


def ketamine_age_exclusions(ctx: PatientContext,
                            patterns=ANALGESIA_INDICATIONS) -> list:
    """(name, entry, reason) for signed ketamine entries matching `patterns`
    that the STATED age rules out. Every route: SMOG's "Children <3 mo. age"
    is a contraindication to the drug, and refusing IV while the IM
    calculator backfilled a dose would be the same failure by another route."""
    if drug_contracts is None or ctx.age_years is None:
        return []
    return [(n, e, why) for n, e, why in drug_contracts.age_exclusions(
                patterns, ctx.is_pediatric, ctx.age_years)
            if n == "ketamine"]


def build_ketamine_age_block(ctx: PatientContext) -> Optional[str]:
    """The refusal card for a stated age under the entry's age floor, or None.

    OWNER RULING 2026-09-18 (#65). No dose, no volume, no dilution: the one
    contraindication the system can see in the query is the patient's age,
    and a card that dosed above its own "Contraindicated" line would be
    asking the medic to notice the contradiction.
    """
    blocked = ketamine_age_exclusions(ctx)
    if not blocked:
        return None
    _name, entry, why = blocked[0]
    cites = "; ".join(s.get("citation") for s in entry.get("sources") or []
                      if s.get("citation"))
    cis = "; ".join(drug_contracts.serve_contraindications(entry))
    return f"""**DON'T**
- Do not give ketamine: {why}.

**CONTRAINDICATIONS**
- ketamine — {entry['indication']}: {cis}

**DO THIS**
1. No ketamine dose is served for this patient.
2. Follow local protocol or contact medical control for analgesia in this age group.

**SOURCE**: Signed dose contract — {cites}

Guideline-based support only. Not a substitute for clinical judgment."""


def build_ketamine_analgesia_response(ctx: PatientContext, query: str = "") -> Optional[str]:
    """Ketamine analgesia for a confirmed weight and a known route.

    Signed contract only (A35). This card used to
    call ketamine_analgesia_iv() directly and print "deterministic calculator"
    underneath it, which is how it went on serving 0.3 mg/kg — 18 mg at 60 kg —
    after the owner signed NASEMSO's 0.25 mg/kg at 15 mg. It returns at step 2j,
    ahead of build_allowed_doses() where the supersede rule lives, so signing
    the contract changed nothing here. Same failure as the RSI bundle, one card
    over; the fix is the same fix, and the SOURCE line is now computed from what
    was actually served rather than asserted.

    IM serves the signed IM pain entry (A35: the adult "breakthrough pain —
    IM/IN", 0.5-1.0 mg/kg, max 100 mg). Where the route has no signed pain
    entry the card holds; the 2 mg/kg IM calculator that used to fill the gap
    is gone. What it must NEVER do is reach for the signed IM
    dissociative-sedation entry — see _contract_analgesia_candidate.
    """
    if not ctx.confirmed_weight_kg or ctx.route_preference not in ["IV", "IM", "IN"]:
        return None

    # A stated age the entry's floor rules out refuses here too, for any
    # route, so neither the contract nor the calculator backfill can dose it.
    block = build_ketamine_age_block(ctx)
    if block:
        return block

    background = is_background_pain_request(query)
    d = _contract_analgesia_candidate(ctx, background=background)
    if d is None:
        # No signed entry for this route: hold (A35). No calculator backfill.
        return build_safety_hold(
            [ketamine_analgesia_unsigned_issue(ctx.route_preference, background)], "")
    d = resolve_dose_volume(d, ctx)
    served = [d]

    label = "PEDIATRIC PATIENT" if ctx.is_pediatric else f"{ctx.confirmed_weight_kg:g}kg patient"
    confirm_block = served_confirm_vial_block(served, ctx)

    return f"""**DO THIS**
1. Confirm monitoring and airway equipment ready.
2. Give ketamine by the {d.route} route.
3. Reassess pain, airway, respirations q5min.

**GIVE**
{render_give_line(d)}

**CONTRAINDICATIONS**
{served_contraindications_block(served)}

**CAUTIONS**
{served_cautions_block(served)}
{confirm_block}
**WATCH**
- Airway, respirations, SpO2, mental status, and emergence reaction.

**DON'T**
- Do not redose without reassessment and local protocol.

**TLDR**
{render_dose_summary(d, label)}

**SOURCE**: {served_source_line(served, "no signed dose")}

Guideline-based support only. Not a substitute for clinical judgment."""


# build_pediatric_ketamine_route_response() was DELETED on 2026-08-25.
#
# It was a third copy of the two lines above — same two calculators, same
# hardcoded "deterministic calculator" SOURCE — and nothing had dispatched to it
# since the v4.0 baseline. Dead code cannot be wrong today, which is exactly why
# it was the most dangerous of the three: a future turn wiring up a paediatric
# route card would have found a ready-made function that bypasses the contract
# engine, and it would have looked like the established pattern.
#
# The paediatric case is already handled: build_ketamine_analgesia_response
# reads ctx.is_pediatric for its label, signed_entries_by_indication filters the
# bank by population, and the analgesia entry is signed adult|peds. If a
# paediatric-specific card is ever wanted, it goes through
# _contract_analgesia_candidate like everything else.


# Widened 2026-09-24 (A3, feedback review section 1): "ventilator rate" and
# "being ventilated" were not vent questions, so entries 36 and 38 took the
# RSI bundle. "rate of N" counts only beside a vent or intubation word, so a
# heart rate is not a vent question.
_VENT_SETTINGS_RE = re.compile(
    r"\b(?:vent|ventilator)\s+rate\b|\bbeing\s+ventilated\b|\bminute\s+ventilation\b"
    r"|\bi\s*:\s*e\b|\bplateau\b|\bdriving\s+pressure\b"
    r"|\b(?:vent\w*|intubat\w*)\b[^.]{0,40}\brate\s+of\s+\d+",
    re.IGNORECASE)


def is_vent_settings_query(text: str) -> bool:
    q = (text or "").lower()
    return any(x in q for x in [
        "vent setting", "ventilator setting", "tidal volume", "respiratory rate",
        "peep", "fio2", "need vent", "set the vent", "vent the patient",
        "start the vent", "vent management", "mechanical ventilation"
    ]) or _VENT_SETTINGS_RE.search(q) is not None


_RSI_WORD_RE = re.compile(r"\brsi\b")


def is_rsi_or_post_intubation_context(text: str) -> bool:
    q = (text or "").lower()
    # "rsi" as a word (pacing match, 2026-10-22): as a substring it matched
    # "cardioversion", and the RSI pre-gate served the bundle to it.
    return bool(_RSI_WORD_RE.search(q)) or any(x in q for x in [
        "rapid sequence", "intubat", "post-intubation",
        "post intubation", "after tube", "tube confirmed",
        "ventilator", "on the vent", "on a vent", "ketamine drip"
    ])


def should_use_rsi_pregate(text: str) -> bool:
    """
    Whether a query should be routed to the deterministic RSI bundle.

    S-4 (v4.1): is_rsi_or_post_intubation_context() matches the bare substring
    "ventilator", so "Ventilator settings for 75kg male in DKA. Ph 7.1" with a
    confirmed weight was answered with an RSI paralytic bundle rather than vent
    settings. The substring stays in the RSI term list — "on the vent" and
    post-intubation phrasings are genuine RSI context — and a query that is
    actually asking for vent settings is diverted out of the RSI path here.

    This is the single dispatch decision; both call sites use it so the
    regression tests assert the real condition rather than a copy of it.
    """
    # A3, 2026-09-24: a completed airway never gets the induction-and-paralytic
    # bundle, whatever else the query says. The review's point was that the
    # vent-vocabulary chase is the wrong shape of fix; this is the right one.
    # Owner, 2026-10-20 (#170 review): "ketamine drip" alone is not an
    # airway. It stays in the context list, which keeps the drip out of the
    # analgesia card, but it does not call the induction-and-paralytic
    # bundle: "ketamine drip 80 kg" is asked which indication (#165).
    rsi_text = re.sub(r"ketamine drip", " ", (text or "").lower())
    return (is_rsi_or_post_intubation_context(rsi_text)
            and not is_vent_settings_query(text)
            and not already_intubated(text))


def rsi_bundle_should_resume(query: str, prior_queries: str,
                             ctx: PatientContext) -> bool:
    """Whether this turn is a vial answer to an RSI bundle already in flight.

    The RSI dispatch reads the CURRENT query, and "500 in 10" contains no RSI
    words. Without this the medic answers the vial question and the bundle they
    were part-way through never comes back — the volumes they asked the
    question for arrive nowhere. Deliberately narrow: the previous turns must
    have been an RSI request, this turn must not be one itself (the normal path
    already owns that), and this turn has to actually match a declared
    presentation for a drug already under discussion for THIS patient.
    """
    if drug_concentrations is None or drug_contracts is None:
        return False
    if should_use_rsi_pregate(query):
        return False
    if not should_use_rsi_pregate(prior_queries or ""):
        return False
    return any(drug_concentrations.match_confirmation(drug, query) is not None
               for drug in (ctx.drugs_named or []))


def ketamine_analgesia_should_resume(query: str, prior_queries: str,
                                     last_response: str = "") -> bool:
    """Whether this turn completes a ketamine-for-pain request in flight.

    Live harness, 2026-10-24: the card's pre-gate reads the current turn, so
    the vial answer ("500 mg / 10 mL") and "pain" as the answer to "Which
    indication for ketamine" went to the model, which echoed the question or
    wrote another dose, instead of the card's "Draw 0.4 mL of 50mg/mL
    ketamine IV (20 mg)". As rsi_bundle_should_resume: ketamine is under
    discussion, no RSI is, and this turn is the vial (a declared ketamine
    presentation) or the pain answer to the indication question. The card's
    own conditions (weight, route, pain in the request) still apply.
    """
    if drug_contracts is None or "ketamine" not in drug_contracts.resolve_drugs(prior_queries or ""):
        return False
    if should_use_rsi_pregate(prior_queries or "") or should_use_rsi_pregate(query):
        return False
    if (drug_concentrations is not None
            and drug_concentrations.match_confirmation("ketamine", query) is not None):
        return True
    return ((last_response or "").startswith("Which indication for ketamine")
            and stated_indication_classes(query) == {"pain"})


def build_rsi_response(ctx: PatientContext, text: str) -> Optional[str]:
    """
    Deterministic RSI bundle. RSI should not ask "IV or IM" unless no access is stated.
    It always includes induction, paralytic, and post-intubation sedation.
    """
    if not ctx.confirmed_weight_kg:
        return None

    if ctx.access_state in ["NO_IV_IO", "FAILED_IV"]:
        return """**RSI ACCESS CHECK**

**DO THIS**
1. RSI medications require reliable IV/IO access.
2. Establish IV/IO access now if proceeding with RSI.
3. If unable to obtain access, use local failed-airway/agitation protocol and contact medical control if available.

**DON'T**
- Do not give IV RSI induction/paralytic doses when no IV/IO route is available.

**TLDR**
- No IV/IO access documented. Get IV/IO before RSI medications.

Guideline-based support only. Not a substitute for clinical judgment."""

    # ONE assembly path, and it is the same one build_allowed_doses() uses:
    # the signed contract, by role. This function used to call the calculators
    # directly, which is how it went on serving 1.5 mg/kg ketamine and 1.0
    # mg/kg rocuronium after those entries were signed at 2 mg/kg and 1.2
    # mg/kg. The calculators are gone (A35); a role with no signed entry holds.
    by_role = {}
    for d in _contract_rsi_candidates(text, ctx):
        by_role.setdefault(_rsi_role(d.indication), d)

    by_role = {k: resolve_dose_volume(v, ctx) for k, v in by_role.items() if v}
    pre = by_role.get("pre-dose")
    ket_ind = by_role.get("induction")
    paralytic = by_role.get("paralytic")
    ket_post = by_role.get("sedation")
    served = [d for d in (pre, ket_ind, paralytic, ket_post) if d is not None]
    if not served:
        # Every role empty — nothing signed and nothing to calculate. Fall
        # through to the normal pipeline rather than print an RSI heading over
        # no doses at all.
        return None

    # A role emptied by the patient's stated age is not "nothing signed": the
    # signed entry rules this patient out, and the line says so rather than
    # implying the bank is silent (owner ruling 2026-09-18, #65).
    age_blocked = {
        role: ketamine_age_exclusions(ctx, pats)
        for role, pats in (("induction", RSI_INDUCTION_INDICATIONS),
                           ("post-intubation sedation", RSI_SEDATION_INDICATIONS))}

    def _give(d, role):
        if d is None and age_blocked.get(role):
            why = age_blocked[role][0][2]
            then = " before the paralytic" if role == "induction" else ""
            return (f"- ketamine {role}: {why}. No dose served — choose an "
                    f"alternative by local protocol{then}.")
        if d is None:
            return f"- No signed dose for the {role} here. Use local protocol."
        return render_give_line(d)

    # Cautions, vial question and provenance all come from the shared choke
    # point, so this bundle cannot describe its own sourcing differently from
    # the way the analgesia and prep cards describe theirs.
    cautions_block = served_cautions_block(served)
    contraindications_block = served_contraindications_block(served)

    # rsi_bundle_should_resume() brings this bundle back with its volumes
    # filled in once the medic answers.
    confirm_block = served_confirm_vial_block(served, ctx)

    # Provenance follows what was actually served. The old fixed string read
    # "deterministic RSI calculator" underneath doses that had come from signed
    # JTS-cited contracts.
    source_line = served_source_line(
        served, "General Evidence-Based Medicine / deterministic RSI calculator")

    blocked_why = next((b[0][2] for b in age_blocked.values() if b), None)
    age_dont = (f"- Do not give ketamine: {blocked_why}.\n" if blocked_why else "")

    ind_name = ket_ind.drug if ket_ind else "induction agent"
    sed_name = ket_post.drug if ket_post else "sedation"
    par_name = paralytic.drug if paralytic else "paralytic"

    pre_line = f"{render_give_line(pre)}\n" if pre else ""
    # Med sweep PR 2: one paralytic per intubation (the role ruling above). A
    # question naming both gets the other held by name, not dropped silently.
    other_par = ""
    if paralytic is not None:
        named = set(asked_drugs(text))
        for other in ("rocuronium", "succinylcholine"):
            if other != paralytic.drug and other in named:
                other_par = (f"\n- {other}: no dose here: one paralytic per intubation, "
                             f"and this bundle's is {paralytic.drug}.")
    step2 = ("Atropine pre-dose first (see its cautions), then induction, then paralytic."
             if pre else "Give induction first, then paralytic.")

    return f"""**DO THIS**
1. Pre-oxygenate and prepare suction, backup airway, and cricothyrotomy equipment.
2. {step2}
3. Intubate, confirm tube, secure tube, then continue post-intubation sedation.

**GIVE**
{pre_line}{_give(ket_ind, "induction")}
{_give(paralytic, "paralytic")}{other_par}

**POST-INTUBATION SEDATION**
{_give(ket_post, "post-intubation sedation")}
{confirm_block}
**CONTRAINDICATIONS**
{contraindications_block}

**CAUTIONS**
{cautions_block}

**WATCH**
- Confirm tube with waveform ETCO2 if available. Monitor SpO2, BP, chest rise, and ventilator pressures.

**DON'T**
{age_dont}- Never give paralytic before induction in a patient with a pulse.
- Avoid succinylcholine in burns/crush/hyperkalemia risk unless specifically indicated by protocol.

**TLDR**
- RSI: {ind_name} induction first, {par_name} second, post-intubation {sed_name} sedation after tube confirmed.

**SOURCE**: {source_line}

Guideline-based support only. Not a substitute for clinical judgment."""


def build_txa_sepsis_block() -> str:
    return build_safety_hold(
        ["TXA in sepsis/infection context. TXA is for traumatic hemorrhagic shock only."],
        "Fever/infection plus shock suggests sepsis unless hemorrhage is clearly present."
    )


def build_wpw_drug_block() -> str:
    return build_safety_hold(
        ["WPW/pre-excitation with adenosine or AV-nodal blocker request risks deterioration."],
        "Use local protocol and cardioversion/antiarrhythmic guidance appropriate to stability."
    )


# A24 (owner, 2026-10-06): junctional bleeding — groin / inguinal, axilla /
# armpit, neck (JTS CPG ID82 p.13: "junctional includes axilla/inguinal/
# cervical") — routes to the DCR card (the pattern above), and the card gains
# junctional-specific steps from junctional_card.json. The file ships as a
# cited DRAFT with signoff false; until the owner signs it (signoff true,
# reviewed_by, review_date) the card is exactly as before, junctional or not.
_JUNCTIONAL_SITE_RE = re.compile(
    r"\b(?:bleed\w*|hemorrhag\w*|haemorrhag\w*)\s+(?:heavily\s+|badly\s+|a\s+lot\s+)?(?:from|at|in)\s+"
    r"(?:the\s+|his\s+|her\s+|their\s+|a\s+)?(?:(?:left|right)\s+)?(?:groin|inguinal\w*|axilla\w*|armpit|neck|cervical)\b"
    r"|\b(?:groin|axilla\w*|armpit|inguinal)\b[^.;]{0,25}\b(?:bleed\w*|hemorrhag\w*|haemorrhag\w*)\b"
    r"|\bjunctional\s+(?:bleed\w*|hemorrhag\w*|haemorrhag\w*|wound)",
    re.IGNORECASE)
_JUNCTIONAL_CARD_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "junctional_card.json")


def is_junctional_bleeding(query: str) -> bool:
    return _JUNCTIONAL_SITE_RE.search(query or "") is not None


def junctional_card() -> dict:
    """The junctional draft, as written (signed or not)."""
    with open(_JUNCTIONAL_CARD_FILE, encoding="utf-8") as f:
        return json.load(f)


def _junctional_card_if_signed() -> Optional[dict]:
    card = junctional_card()
    if card.get("signoff") is True and card.get("reviewed_by") and card.get("review_date"):
        return card
    return None


# Owner, 2026-10-07 (#139 review): while the junctional card is unsigned, ALL
# junctional bleeding holds, including phrasings that reached the generic DCR
# card before A24. The generic card has no junctional steps, and the hold
# names no unsigned content.
JUNCTIONAL_UNSIGNED_ISSUE = ("Junctional bleeding (groin, axilla or neck) is recorded, and EdgeCDSS has no "
                             "signed junctional guidance yet. Control the bleeding per local protocol and "
                             "contact medical control.")


DCR_ID18_SOURCE = ("JTS CPG ID18, Damage Control Resuscitation (12 Jul 2019): p.3 (DCR "
                   "algorithm), p.4 and p.11 (limit crystalloid; blood products first), "
                   "p.10 (recognition)")


def build_hemorrhagic_shock_dcr_response(ctx: Optional[PatientContext] = None,
                                         query: str = "") -> str:
    """The DCR card. Its TXA line is the SIGNED entry for this patient, served
    verbatim with its contraindications and cautions (owner ruling 12), and
    none when no entry is signed: a missing contract states no number.
    SOURCE is ID18 by printed page, plus the contract's own citation for the
    dose (2026-09-24; it read "General Evidence-Based Medicine / TCCC" and
    "Consider TXA")."""
    served = _txa_entries(ctx)
    if served:
        give = "\n".join(render_range_line(x) for x in served)
    else:
        give = ("- TXA: no signed tranexamic acid dose applies here. Use local protocol "
                "or medical control.")
    steps = ["Control hemorrhage immediately: pressure, tourniquet, wound packing, pelvic binder if indicated.",
             "Treat as hemorrhagic shock. Start damage-control resuscitation.",
             "Use LTOWB or blood products if available and within protocol. Evacuate urgently."]
    watch_extra, source_extra = "", ""
    junctional = _junctional_card_if_signed() if is_junctional_bleeding(query) else None
    if junctional:
        steps = [x["text"] for x in junctional["do_this"]] + steps
        watch_extra = "".join(f"\n- {x['text']}" for x in junctional.get("watch", []))
        cites = {}
        for line in junctional["do_this"] + junctional.get("watch", []):
            for src in line["sources"]:
                cites.setdefault(src["citation"], set()).add(src["page"])
        source_extra = " · junctional: " + "; ".join(
            f"{c} p.{', p.'.join(str(p) for p in sorted(pages))}" for c, pages in cites.items())
    do_this = "\n".join(f"{i}. {t}" for i, t in enumerate(steps, 1))
    return f"""**DO THIS**
{do_this}

**GIVE**
{give}

**CONTRAINDICATIONS**
{served_contraindications_block(served)}

**CAUTIONS**
{served_cautions_block(served)}

**WATCH**
- Mental status, radial pulse, BP trend, ongoing bleeding, hypothermia, and response to blood products.{watch_extra}

**DON'T**
- Do not give large-volume crystalloid for hemorrhagic shock if blood products are available.

**EVAC IF**
- Persistent hypotension, ongoing hemorrhage, or altered mental status.

**TLDR**
- Hemorrhage with shock: control the bleeding, damage-control resuscitation with blood products, TXA within 3 hours of injury.

**SOURCE**: {DCR_ID18_SOURCE} · doses: {served_source_line(served, "no signed dose")}{source_extra}

Guideline-based support only. Not a substitute for clinical judgment."""


# Med sweep PR 2 (owner, 2026-10-30): the anaphylaxis, sepsis and ketamine
# drip cards serve their drug's signed entry, as the TBI card does, through
# the same population gate the drug lane uses: a child needs a weight, and an
# adult fixed dose needs an adult confirmed or a weight (#181). Where nothing
# is signed for the patient, or the gate is not met, the card holds the drug
# by name, so a question that names it is still answered here.
def _card_signed_entries(drug: str, patterns, ctx: Optional[PatientContext],
                         route: Optional[str] = None) -> tuple:
    """(pairs, why_not): the signed (drug, entry) pairs for this patient, or
    no pairs and what the card must ask for. why_not is None when the gate is
    met (pairs may still be empty: nothing signed for this patient)."""
    ctx = ctx or PatientContext()
    if drug_contracts is None:
        return [], None
    if ctx.dosing_weight_kg is None:
        if ctx.is_pediatric:
            return [], "give the child's weight in kg"
        if not ctx.adult_established:
            return [], "confirm the patient is an adult, or give the age or the weight in kg"
    pairs = [(n, e) for n, e in drug_contracts.signed_entries_by_indication(
        patterns, ctx.is_pediatric, ctx.age_years)
        if n == drug and (route is None or e.get("route") == route)]
    return pairs, None


def _card_hold_line(drug: str, route: str, what: str, why_not: Optional[str],
                    ctx: Optional[PatientContext]) -> str:
    """The line that holds a card's drug by name."""
    if why_not:
        return f"- {drug} {route}: no signed dose until you {why_not}."
    who = "a child" if ctx is not None and ctx.is_pediatric else "this patient"
    return (f"- {drug}: no signed {drug} {what} for {who} here. "
            "Use local protocol or medical control.")


def _card_dose_blocks(served) -> str:
    if not served:
        return ""
    return (f"\n**CONTRAINDICATIONS**\n{served_contraindications_block(served)}\n"
            f"\n**CAUTIONS**\n{served_cautions_block(served)}\n")


SEPSIS_ID83_SOURCE = "JTS CPG ID83, Sepsis Management in Prolonged Field Care (28 Oct 2020)"


def build_sepsis_management_response(ctx: Optional[PatientContext] = None) -> str:
    pairs, why_not = _card_signed_entries("ceftriaxone", ("sepsis",), ctx, route="IV")
    served = _served_from_pairs(pairs, ctx)
    give = ("\n".join(render_range_line(x) for x in served)
            or _card_hold_line("ceftriaxone", "IV", "dose for sepsis", why_not, ctx))
    doses = f" · doses: {served_source_line(served, '')}" if served else ""
    return f"""**SEPSIS**
- Treat as suspected sepsis/septic shock.

**TREAT**
1. Oxygen, monitor, IV/IO access, reassess BP and mental status.
2. Give fluid bolus per local protocol and reassess frequently.
3. Start antibiotics if available and evacuate urgently.

**GIVE**
{give}
{_card_dose_blocks(served)}
**DON'T**
- Do not use TXA/DCR/LTOWB for sepsis alone unless hemorrhage is clearly present.

**TLDR**
- Fever or pus plus hypotension = sepsis: fluids, antibiotics, urgent evacuation.

**SOURCE**: {SEPSIS_ID83_SOURCE}{doses}

Guideline-based support only. Not a substitute for clinical judgment."""


def build_anaphylaxis_response(ctx: Optional[PatientContext] = None) -> str:
    pairs, why_not = _card_signed_entries("epinephrine", ("anaphylaxis",), ctx, route="IM")
    served = _served_from_pairs(pairs, ctx)
    give = ("\n".join(render_range_line(x) for x in served)
            or _card_hold_line("epinephrine", "IM", "dose for anaphylaxis", why_not, ctx))
    source = (f"\n**SOURCE**: {served_source_line(served, '')}\n" if served else "")
    return f"""**ANAPHYLAXIS**

**DO THIS**
1. Give epinephrine IM now if severe allergic reaction with airway symptoms or hypotension.
2. High-flow oxygen, IV/IO access, monitor BP and airway.
3. Evacuate urgently; repeat epi per local protocol if not improving.

**GIVE**
{give}
{_card_dose_blocks(served)}
**WATCH**
- Worsening airway swelling, wheeze, shock, or recurrent symptoms.

**TLDR**
- Severe anaphylaxis with throat swelling or dropping BP needs epinephrine now.
{source}
Guideline-based support only. Not a substitute for clinical judgment."""


# A9: a benzodiazepine the medic says was already given. The card then serves
# no further benzodiazepine dose: repeat and second-line dosing are for local
# protocol or medical control, not for a card to decide.
_BENZO_WORDS = r"(?:midazolam|midaz|versed|lorazepam|ativan|diazepam|valium|benzo\w*)"
_BENZO_ALREADY_GIVEN_RE = re.compile(
    r"\b(?:maxed(?:\s+out)?|after|already|gave|given|got|received|refractory|failed|"
    r"despite|post)\b[^.;]{0,40}?\b" + _BENZO_WORDS + r"\b"
    r"|\b" + _BENZO_WORDS + r"\b[^.;]{0,30}?\b(?:given|failed|didn'?t work|not working|"
    r"no effect|no response)\b")
_BENZODIAZEPINES = ("lorazepam", "midazolam", "diazepam")


def is_active_seizure_card_query(query: str) -> bool:
    """A9: every active-seizure phrasing gets the ACTIVE SEIZURE card: the old
    substrings, A1b's detector ("SZ", "having a seizure", "convulsing",
    "status epilepticus") and A8's "in status". Eclampsia is not a card
    seizure: the card's benzodiazepine advice is not its treatment."""
    q = (query or "").lower()
    if "eclamp" in q:
        return False
    return (any(x in q for x in ["active seizure", "having active seizure", "seizing"])
            or is_active_seizure_query(q) or bool(_SEIZURE_STATUS_RE.search(q)))


# Owner, #103 review: a seizure that doesn't respond to benzodiazepines is
# offered the second line. Levetiracetam by role, from its signed status-
# epilepticus entries; ketamine named with its JTS source until a ketamine
# seizure entry is signed, and served once one is. Most rescue and EMS systems
# don't carry levetiracetam.
SECOND_LINE_SEIZURE_INDICATIONS = ("status epilepticus", "refractory seizure")
KETAMINE_SECOND_LINE_SOURCE = ("JTS Prolonged Casualty Care Guidelines, ID91 p.28: "
                               "\"consider ketamine for refractory seizures\"")


def _second_line_seizure_doses(ctx: PatientContext) -> list:
    """Signed second-line doses for a benzodiazepine-refractory seizure, by
    role. The same resolution as the builder: a per-kg entry needs a weight,
    and a child gets nothing without one."""
    if drug_contracts is None or (ctx.is_pediatric and ctx.dosing_weight_kg is None):
        return []
    doses = []
    route = ctx.route_preference if ctx.route_preference in ("IV", "IM") else None
    for name, entry in drug_contracts.signed_entries_by_indication(
            SECOND_LINE_SEIZURE_INDICATIONS, ctx.is_pediatric, ctx.age_years):
        if name.lower() in _BENZODIAZEPINES:
            continue
        # A15: with a stated route, only that route's doses (ketamine has
        # IV/IO and IM entries; "IV in" is not a reason to show the IM one).
        if route and entry.get("route") != route:
            continue
        r = drug_contracts.resolve_dose(entry, ctx.dosing_weight_kg)
        if r["dose_mg"] is None:
            continue
        doses.append(DoseCandidate(
            drug=name, indication=entry["indication"], route=entry["route"],
            dose_mg=round(r["dose_mg"], 4), display_value=r["display_value"],
            display_units=r["display_units"],
            source=_contract_source(name, entry),
            cautions=list(drug_contracts.serve_cautions(entry)),
            contraindications=list(drug_contracts.serve_contraindications(entry)),
            dilution=drug_contracts.push_dilution(entry),
            entry_vial=drug_contracts.kit_vial(entry),
            warning="; ".join(drug_contracts.serve_cautions(entry)) or None))
    return _finish_doses(doses, ctx)


def build_seizure_response(query: str = "", ctx: Optional[PatientContext] = None) -> str:
    """The ACTIVE SEIZURE card. A9 (owner ruling): it carries the signed dose
    the builder resolves for this patient, the way A2's severe-TBI card does.
    Exactly what build_allowed_doses would offer the model: the same weight
    gate, the same indication match, one benzodiazepine."""
    ctx = ctx or PatientContext()
    q = (query or "").lower()
    served = [d for d in build_allowed_doses(query, ctx)
              if is_seizure_treatment_indication(d.indication)]
    benzo_given = bool(_BENZO_ALREADY_GIVEN_RE.search(q))
    if benzo_given:
        served = [d for d in served if d.drug.lower() not in _BENZODIAZEPINES]
        have = {(d.drug, d.indication) for d in served}
        served += [d for d in _second_line_seizure_doses(ctx)
                   if (d.drug, d.indication) not in have]

    give = []
    if benzo_given:
        # Owner, #103 review: ketamine is the second drug; levetiracetam is the
        # alternative (most rescue and EMS systems don't carry it).
        ket = [d for d in served if d.drug.lower() == "ketamine"]
        lev = [d for d in served if d.drug.lower() == "levetiracetam"]
        rest = [d for d in served if d not in ket and d not in lev]
        served = ket + lev + rest
        # Med sweep PR 2: the line names the benzodiazepine given, so it
        # holds that drug by name and the card still answers the question.
        given = [d for d in asked_drugs(query) if d in _BENZODIAZEPINES]
        named = f" ({', '.join(given)})" if given else ""
        give.append(f"- A benzodiazepine{named} has already been given: no further "
                    "benzodiazepine dose here. Second line:")
        ket_signed = drug_contracts is not None and any(
            n == "ketamine" for n, _ in drug_contracts.signed_entries_by_indication(
                SECOND_LINE_SEIZURE_INDICATIONS, ctx.is_pediatric, ctx.age_years))
        give += [render_give_line(d) for d in ket] or [
            ("- ketamine: no signed dose without a weight: give the patient's weight in kg."
             if ket_signed and ctx.dosing_weight_kg is None else
             "- Ketamine is the second drug for refractory seizures "
             f"({KETAMINE_SECOND_LINE_SOURCE}). No signed ketamine dose for this "
             "patient here: medical control." if ket_signed else
             "- Ketamine is the second drug for refractory seizures "
             f"({KETAMINE_SECOND_LINE_SOURCE}). No signed ketamine dose for this indication "
             "yet: medical control.")]
        give.append("- If ketamine is not available: levetiracetam.")
        give += [render_give_line(d) for d in lev] or [
            "- levetiracetam: " + (
                "no signed dose without a weight: give the patient's weight in kg."
                if ctx.dosing_weight_kg is None else
                "no signed dose for this patient here. Use local protocol or medical control.")]
        give += [render_give_line(d) for d in rest]
    else:
        give += [render_give_line(d) for d in served]
    if not benzo_given and not any(d.drug.lower() in _BENZODIAZEPINES for d in served):
        # Med sweep PR 2: a benzodiazepine the question names is named here,
        # so the card holds it by name.
        asked_benzo = [d for d in asked_drugs(query) if d in _BENZODIAZEPINES]
        benzo = "benzodiazepine" + (f" ({', '.join(asked_benzo)})" if asked_benzo else "")
        if ctx.dosing_weight_kg is None:
            give.append(f"- No signed {benzo} dose without a weight: give the patient's "
                        "weight in kg for the signed dose.")
        else:
            give.append(f"- No signed {benzo} dose for this patient here. Use local "
                        "protocol or medical control.")
    give_text = "\n".join(give)
    step2 = ("A benzodiazepine has already been given: go to the second line below."
             if benzo_given else
             "Give the benzodiazepine below; lorazepam is preferred IV when available."
             if any(d.drug.lower() in _BENZODIAZEPINES for d in served) else
             "Give benzodiazepine per local protocol; lorazepam is preferred IV when available.")
    blocks = ""
    if served:
        blocks = (f"\n**CONTRAINDICATIONS**\n{served_contraindications_block(served)}\n"
                  f"\n**CAUTIONS**\n{served_cautions_block(served)}\n")
    source = (f"\n**SOURCE**: {served_source_line(served, 'no signed dose')}\n"
              if served else "")
    return f"""**ACTIVE SEIZURE**

**DO THIS**
1. Protect airway, place lateral if possible, suction ready.
2. {step2}
3. If prolonged/recurrent, prepare levetiracetam/Keppra and evacuate.

**GIVE**
{give_text}
{blocks}
**WATCH**
- Respiratory depression after benzodiazepine.

**TLDR**
- Active seizure: airway protection, lorazepam/benzodiazepine, then Keppra if ongoing.
{source}
Guideline-based support only. Not a substitute for clinical judgment."""


def build_hypothermic_arrest_response() -> str:
    return """**HYPOTHERMIC ARREST**

**DO THIS**
1. Start CPR and defibrillate per local protocol if indicated.
2. Prevent further heat loss; remove wet clothing and actively rewarm.
3. Handle gently and evacuate to rewarming capability.

**WATCH**
- Core temperature, rhythm, and ability to continue high-quality CPR during evacuation.

**TLDR**
- Hypothermic arrest: CPR, warm/rewarm, evacuate.

Guideline-based support only. Not a substitute for clinical judgment."""


# ─────────────────────────────────────────────────────────────────────────────
# SEVERE TBI CARD (A2, 2026-09-24)
#
# Generated TBI answers left out the specifics in about 4 of 5 runs even with
# correct retrieval, and on the local model the harness case was held for a
# levetiracetam dose nobody asked for. This card is deterministic. Every line
# is JTS text:
#   JTS CPG ID30, TBI Management and Basic Neurosurgery in the Deployed
#     Environment (15 Sep 2023): p.7 "For casualties with GCS <= 8, manage
#     hypotension by maintaining systolic blood pressure greater than 110 mmHg";
#     "EtCO2 of 35-45 mmHg"; "DO NOT hyperventilate"; "Steroids should be
#     avoided in brain-injured patients"; p.8 avoid long-lasting sedation or
#     paralysis before neurosurgical assessment; p.10 and p.11 head of bed 30-45
#     degrees.
#   JTS CPG ID63, TBI Management in Prolonged Field Care (06 Dec 2017, rapid
#     update Apr 2024): p.6 "If GCS score is <=8 ... a definitive airway is
#     most likely needed"; p.7 impending herniation ("unresponsive patient with
#     unilateral dilated pupil, presence of Cushing's triad"): EtCO2 35 for no
#     more than 20 minutes and expert consultation; "evacuate to neurosurgical
#     care at the earliest opportunity"; p.20 SpO2 > 93%.
# The doses come only from signed entries, verbatim: levetiracetam today.
# Hypertonic saline has no entry in the bank, so its line names the treatment
# and states no number until one is signed. A child gets SMOG's paediatric
# hypotension limit (pp.49-50) in place of the adult 110 mmHg, and the
# levetiracetam line is held while no paediatric TBI entry is signed.
# ─────────────────────────────────────────────────────────────────────────────
_HEAD_INJURY_RE = re.compile(
    r"\btbi\b|\bhead\s+(?:injur\w*|trauma|wound|gsw|strike)|\bbrain\s+injur\w*"
    r"|\bskull\s+fracture|\bhit\s+(?:his|her|their|the)\s+head\b|\bstruck\s+(?:his|her|their|the)\s+head\b"
    r"|\b(?:gsw|gunshot|shot|blast|fragment\w*)\b[^.;]{0,20}\bhead\b|\bblown\s+pupil|\bintracranial\b",
    re.IGNORECASE)
_SEVERE_TBI_WORDS_RE = re.compile(
    r"\bsevere\s+(?:tbi|head\s+injur\w*|traumatic\s+brain\s+injur\w*|brain\s+injur\w*)",
    re.IGNORECASE)
# A COMPLETED airway (A3, 2026-09-24). Feedback review 2026-09-03 section 1:
# four field reports of a patient whose tube was already in getting the
# induction-and-paralytic bundle. A planned or in-progress airway ("about to
# RSI", "needs to be intubated", "being intubated") is not completed: the RSI
# card is for exactly that patient.
_AIRWAY_DONE_STRONG_RE = re.compile(
    r"\balready\s+(?:intubated|tubed|on\s+(?:the|a)\s+vent\w*)"
    r"|\b(?:have|has|had|got)\s+(?:him|her|them|the\s+patient|the\s+pt|pt)\s+intubated\b"
    r"|\b(?:is|was|been|now)\s+intubated\b"
    r"|\btube\s*(?:is|'s|’s)\s+in\b|\bett\s+(?:is\s+)?in\b|\btube\s+confirmed\b"
    r"|\brsi(?:'|’)?d\b|\bsuccessfully\s+rsi\w*|\brsi\s+(?:is\s+)?(?:done|complete\w*)\b"
    r"|\bbeing\s+ventilated\b|\bventilated\s+at\b|\bgcs\s*\d{1,2}\s*t\b"
    # How medics say it (#86 review, owner 2026-09-26).
    r"|\b(?:we|i|they)\s+(?:just\s+)?tubed\b"
    r"|\btubed\s+(?:him|her|them|the\s+patient|the\s+pt|pt)\b"
    r"|\bett\s+(?:is\s+)?in\s+place\b"
    r"|\bairway\s+(?:is\s+|was\s+|now\s+)?secured\b|\bsecured\s+(?:the|his|her|an?)\s+airway\b"
    r"|\bcric(?:'|’)?(?:e)?d\b",
    re.IGNORECASE)
# A negated or failed airway is not a completed one (#86 review, owner
# 2026-09-26). "has not been intubated" matched the strong "been intubated" and
# "not intubated" the weak bare "intubated", so a patient who still needs the
# tube lost the RSI card. These spans are removed before the markers are read;
# a later completed airway in the same query ("failed intubation, cric'd him")
# still counts.
_AIRWAY_NEGATION = r"(?:not|never|cannot|(?:is|was|has|have|had|did|do|does|could|can|would|wo)n(?:'|’)?t)"
_AIRWAY_NEGATED_RE = re.compile(
    r"\b" + _AIRWAY_NEGATION + r"\s+(?:yet\s+)?(?:been\s+|be\s+)?(?:able\s+to\s+)?"
    r"(?:(?:get|got|gotten)\s+(?:him|her|them|the\s+patient|the\s+pt|pt)\s+)?"
    r"(?:intubat\w*|tubed?|rsi(?:'|’)?d)\b"
    r"|\bunable\s+to\s+(?:get\s+(?:him|her|them|the\s+patient|the\s+pt|pt)\s+)?(?:intubat\w*|tubed?)\b"
    r"|\bfailed\s+(?:to\s+)?(?:intubat\w*|tube\w*|rsi|airway)\b"
    r"|\b(?:intubation|tube)\s+failed\b",
    re.IGNORECASE)
# Weak: these name the post-airway phase, which a medic also mentions while
# PLANNING an RSI ("I need to RSI ... a ketamine drip for him post intubation",
# a live query that the first cut of A3 wrongly took off the RSI card). They
# count only when no plan to intubate is stated.
_AIRWAY_DONE_WEAK_RE = re.compile(
    r"(?<!\bbe\s)(?<!being\s)\bintubated\b|\bpost[- ]?(?:intubation|rsi)\b"
    r"|\bon\s+(?:the|a)\s+vent(?:ilator)?\b",
    re.IGNORECASE)
_AIRWAY_PLANNED_RE = re.compile(
    r"\b(?:need|needs|going|about|plan|planning|prepare|preparing|want|wants|ready)\s+to\s+"
    r"(?:do\s+(?:an?\s+)?)?(?:rsi|intubate|tube)\b"
    r"|\bwill\s+(?:be\s+)?(?:rsi|intubat)\w*|\bbefore\s+(?:we\s+)?(?:rsi|intubat)\w*"
    r"|\bprior\s+to\s+(?:rsi|intubat)\w*",
    re.IGNORECASE)
_RSI_REQUEST_RE = re.compile(
    r"\brsi\b|\brapid\s+sequence\b|\bintubate\b|\binduction\b|\bparalytic\b",
    re.IGNORECASE)


def _stated_gcs(q: str) -> Optional[int]:
    """The stated GCS, read by vitals.py's parser (A7): every form, one reader."""
    v = vitals_mod.parse_vitals(q.lower())
    v = v[0] if isinstance(v, tuple) else v
    if v and v.get("gcs"):
        return int(v["gcs"].value)
    return None


def already_intubated(query: str) -> bool:
    """A completed airway: the tube is in, or the patient is on a ventilator.
    Suppresses the RSI pre-gate (A3) and drops the TBI card's airway line (A2)."""
    q = _AIRWAY_NEGATED_RE.sub(" ", query or "")
    if _AIRWAY_DONE_STRONG_RE.search(q):
        return True
    return bool(_AIRWAY_DONE_WEAK_RE.search(q)) and not _AIRWAY_PLANNED_RE.search(q)


def looks_like_severe_tbi(query: str) -> bool:
    """GCS <= 8 with a head injury, or a stated severe TBI."""
    q = query or ""
    if _SEVERE_TBI_WORDS_RE.search(q):
        return True
    if not _HEAD_INJURY_RE.search(q):
        return False
    gcs = _stated_gcs(q)
    return gcs is not None and gcs <= 8


def _levetiracetam_tbi_entries(ctx: Optional[PatientContext]) -> List["ServedEntry"]:
    if drug_contracts is None:
        return []
    ped = bool(ctx and ctx.is_pediatric)
    age = ctx.age_years if ctx else None
    pairs = [(n, e) for n, e in drug_contracts.signed_entries_by_indication(
        ("severe TBI",), ped, age) if n == "levetiracetam"]
    return _served_from_pairs(pairs, ctx)


def _hypertonic_saline_entries(ctx: Optional[PatientContext]) -> List["ServedEntry"]:
    """Signed hypertonic saline for raised ICP / herniation, if the bank has one.
    It has none today, so the card names the treatment and states no number."""
    if drug_contracts is None:
        return []
    ped = bool(ctx and ctx.is_pediatric)
    age = ctx.age_years if ctx else None
    pairs = [(n, e) for n, e in drug_contracts.signed_entries_by_indication(
        ("herniation", "intracranial", "raised ICP", "cerebral edema", "cerebral oedema"), ped, age)
        if "saline" in n or "sodium chloride" in n]
    return _served_from_pairs(pairs, ctx)


def build_tbi_management_response(ctx: Optional[PatientContext] = None,
                                  intubated: bool = False) -> str:
    ctx = ctx or PatientContext()
    child = bool(ctx.is_pediatric or (ctx.age_years is not None and ctx.age_years < 16))
    lev = _levetiracetam_tbi_entries(ctx)
    hts = _hypertonic_saline_entries(ctx)
    served = lev + hts

    give = [render_range_line(x) for x in lev] or [
        "- levetiracetam: no signed " + ("paediatric " if child else "") + "dose for TBI seizure "
        "prophylaxis here. Use local protocol or medical control."]
    give += [render_range_line(x) for x in hts] or [
        "- 3% hypertonic saline for signs of herniation: no signed dose here. Use local "
        "protocol or medical control."]

    if child:
        low = _paediatric_sbp_lower(ctx.age_years) if ctx.age_years is not None else None
        sbp = (f"Avoid hypotension: keep SBP at or above {low:g} mmHg, SMOG's lower limit for "
               f"age {ctx.age_years:g}." if low is not None else
               "Avoid hypotension: keep SBP at or above SMOG's lower limit for age "
               "(70 + 2 x age in years for 1-10 years; 90 mmHg over 10).")
        sbp_tldr = "no hypotension for age"
    else:
        sbp = "Keep SBP above 110 mmHg; SpO2 above 93%."
        sbp_tldr = "SBP > 110"

    steps = []
    if not intubated:
        steps.append("Airway: with GCS 8 or less a definitive airway is most likely needed.")
    steps += [sbp,
              "Ventilate to EtCO2 35-45 mmHg.",
              "Head of bed 30-45° (reverse Trendelenburg if spine injury is suspected).",
              "Signs of herniation (unresponsive with a unilateral dilated pupil, Cushing's "
              "triad): hypertonic saline below, and seek expert consultation immediately."]
    do_this = "\n".join(f"{i}. {t}" for i, t in enumerate(steps, 1))

    source = ("JTS CPG ID30, TBI Management and Basic Neurosurgery in the Deployed "
              "Environment (15 Sep 2023): p.7, p.8, p.10, p.11; JTS CPG ID63, TBI "
              "Management in Prolonged Field Care (06 Dec 2017): p.6, p.7, p.20"
              + ("; SMOG CY24 pp.49-50 (paediatric hypotension)" if child else ""))
    give_text = "\n".join(give)
    return f"""**SEVERE TBI**

**DO THIS**
{do_this}

**GIVE**
{give_text}

**CONTRAINDICATIONS**
{served_contraindications_block(served)}

**CAUTIONS**
{served_cautions_block(served)}

**WATCH**
- GCS, pupils, SBP, SpO2 and EtCO2; seizure activity; signs of herniation.

**DON'T**
- Never give steroids: they increase mortality in severe brain injury.
- DO NOT hyperventilate. Only for impending herniation, as a last resort: EtCO2 35 mmHg for no more than 20 minutes.
- Avoid long-lasting sedation or paralysis before a neurosurgical assessment where you can.

**EVAC**
- Evacuate to neurosurgical care at the earliest opportunity; seek medical direction as soon as possible.
- Transport with the head of the bed at 30-45°.

**TLDR**
- Severe TBI: {"" if intubated else "airway, "}{sbp_tldr}, EtCO2 35-45, head up 30-45°, seizure prophylaxis, no hyperventilation, no steroids, evacuate to neurosurgery.

**SOURCE**: {source} · doses: {served_source_line(served, "no signed dose")}

Guideline-based support only. Not a substitute for clinical judgment."""


def build_mascal_response() -> str:
    return """**MASCAL TRIAGE**

**DO THIS**
1. Triage immediate threats first.
2. Control massive hemorrhage now.
3. Decompress suspected tension pneumothorax if within protocol.

**WATCH**
- Re-triage after each lifesaving intervention.

**TLDR**
- MASCAL: immediate triage, hemorrhage control, decompression for tension pneumo.

Guideline-based support only. Not a substitute for clinical judgment."""


KETAMINE_INFUSION_INDICATIONS = ("prolonged sedation infusion",)


def _rate_at_weight(entry: dict, w: Optional[float]) -> Optional[str]:
    """A per-kg rate at this weight ("45-180 mg/hr for this 90kg patient"):
    the signed range times the weight, in the entry's own units less "/kg"."""
    rng = entry.get("dose_range") or {}
    units = rng.get("units") or ""
    if not w or not rng.get("per_kg") or "/kg/" not in units:
        return None
    lo, hi = rng.get("min"), rng.get("max")
    if lo is None or hi is None:
        return None
    each = units.replace("/kg/", "/")
    span = f"{lo * w:g}" if lo == hi else f"{lo * w:g}-{hi * w:g}"
    return f"{span} {each} for this {w:g}kg patient"


def build_ketamine_drip_response(ctx: Optional[PatientContext] = None) -> str:
    """The ketamine sedation drip card. Med sweep PR 2: it serves the signed
    infusion as a rate (mg/kg/hr), and at a confirmed weight the same range in
    mg/hr. No pump rate in mL: the mix is the signed entry's caution, printed
    beneath."""
    pairs, why_not = _card_signed_entries("ketamine", KETAMINE_INFUSION_INDICATIONS, ctx, route="IV")
    served = _served_from_pairs(pairs, ctx)
    w = ctx.dosing_weight_kg if ctx else None
    for s_, (_, entry) in zip(served, pairs):
        s_.resolved_note = _rate_at_weight(entry, w)
    rate = ("\n".join(render_range_line(x) for x in served)
            or _card_hold_line("ketamine", "IV", "infusion rate", why_not, ctx))
    source = (f"\n**SOURCE**: {served_source_line(served, '')}\n" if served else "")
    return f"""**KETAMINE SEDATION DRIP**

**DO THIS**
1. Confirm the patient is intubated and tube is secured.
2. Use local protocol concentration and pump settings.
3. Titrate ketamine sedation to BP, ventilator synchrony, and agitation.

**DRIP**
{rate}
{_card_dose_blocks(served)}
**WATCH**
- BP, HR, SpO2, ETCO2 if available, and ventilator synchrony.

**TLDR**
- Intubated sedation: ketamine drip at the signed rate, titrated to BP and ventilator synchrony.
{source}
Guideline-based support only. Not a substitute for clinical judgment."""


def build_cholera_response() -> str:
    return """**CHOLERA / SEVERE DEHYDRATION**

**TREAT**
1. Rapid rehydration: ORS if awake and able to drink.
2. IV fluid if severe dehydration, shock, or unable to tolerate oral fluids.
3. Monitor urine output, mental status, pulse, and perfusion.

**WATCH FOR**
- Shock, persistent vomiting, altered mental status, or worsening dehydration.

**TLDR**
- Cholera care is rehydration: ORS when able, IV fluid when severe.

Guideline-based support only. Not a substitute for clinical judgment."""


def build_snake_bite_response() -> str:
    return """**SNAKE BITE**

**DO THIS**
1. Immobilize the limb and keep the patient calm.
2. Mark swelling edge and time; monitor airway, bleeding, neuro signs, and shock.
3. Evacuate for antivenom evaluation.

**DON'T**
- Do not cut, suck, ice, or apply a tight tourniquet.

**TLDR**
- Pit viper bite with spreading swelling: immobilize, monitor, evacuate for antivenom.

Guideline-based support only. Not a substitute for clinical judgment."""


def build_vtach_response() -> str:
    return """**VENTRICULAR TACHYCARDIA**

**DO THIS**
1. Check pulse and stability now.
2. If pulseless: start CPR and defibrillate per local protocol.
3. If unstable with a pulse: synchronized cardioversion per local protocol.

**WATCH**
- Mental status, BP, chest pain, shock signs, pulse loss, and monitor rhythm.

**TLDR**
- VTach: pulse check first. Pulseless = CPR/defib. Unstable with pulse = synchronized cardioversion.

Guideline-based support only. Not a substitute for clinical judgment."""


# Owner, 2026-10-11 (G-TYP-07, D7 v3 re-bench): "no pulse" or "pulseless" with
# hypothermia is a hypothermic arrest, not only the words "cardiac arrest". The
# pulselessness must be the patient's: not "pulse ox", not a limb's pulse, not
# "no radial pulse" (shock). Bare "cold" is not hypothermia here ("cold leg, no
# pulse" is a limb); it stays on the "cardiac arrest" path.
_HYPOTHERMIA_RE = re.compile(r"\bhypotherm\w*|\bsnow\b|\bfrozen\b|\bcold\s+water\b|\bfound\s+cold\b")
_LIMB_RE = r"(?:(?:left|right)\s+)?(?:limb|leg|arm|foot|feet|hand|extremit\w*|toe\w*|finger\w*)"
_PULSELESS_RE = re.compile(
    r"\bpulseless\b(?!\s+" + _LIMB_RE + r")"
    r"|\bno\s+(?:palpable\s+|central\s+|carotid\s+|femoral\s+)?pulses?\b"
    r"(?!\s*-?\s*ox)(?!\s+(?:in|at|on)\s+(?:the\s+|his\s+|her\s+)?" + _LIMB_RE + r")")


def is_hypothermic_pulseless(q: str) -> bool:
    q = (q or "").lower()
    return bool(_HYPOTHERMIA_RE.search(q) and _PULSELESS_RE.search(q))


# Med sweep PR 2 (owner, 2026-10-30): "a card answers a question that names a
# drug only if the card serves that drug's signed dose, or holds it by name;
# otherwise the drug lane answers." Live, each of these named a drug and got a
# card with no dose for it: the anaphylaxis card ("Give epinephrine IM now"),
# the sepsis card for a push-dose epinephrine question, the DCR card for
# propofol induction, the RSI bundle for the atropine pre-dose.
#
# A dose is a line outside the cautions, contraindications, watch, don't,
# TLDR and source that names the drug and states an amount. A hold is such a
# line that says no signed dose or rate is given. A caution that names the
# drug ("Ask for atropine by name for the dose") is neither.
_CARD_NON_ANSWER_SECTIONS = frozenset({
    "CAUTIONS", "CONTRAINDICATIONS", "WATCH", "WATCH FOR", "DON'T", "TLDR", "SOURCE",
    "EVAC", "EVAC IF"})
_CARD_HEADER_RE = re.compile(r"^\*\*([^*]+)\*\*")
_CARD_DOSE_RE = re.compile(
    r"\d[\d.,]*\s*(?:-\s*\d[\d.,]*\s*)?(?:mg|mcg|micrograms?|g|units?|meq|mmol|ml)\b", re.I)
_CARD_HOLD_RE = re.compile(
    r"\bno\s+signed\b|\bno\b[^.]{0,60}\b(?:dose|rate)\b[^.]{0,40}\b(?:signed|served|here)\b"
    r"|\bno dose served\b|\bnot signed\b", re.I)


# A drug the question says it does not have is not asked for: "snakebite, no
# antivenom available, what do I do" keeps the snake bite card.
_CARD_NOT_HAD_RE = re.compile(r"\b(?:no|without|out\s+of)\s+([a-z][\w-]*)", re.I)


def card_unanswered_drugs(query: str, card_text: str) -> list:
    """The drugs the question names that the card neither doses nor holds by
    name. Empty: the card answers."""
    asked = asked_drugs(_CARD_NOT_HAD_RE.sub(" ", query or ""))
    if not asked or not card_text:
        return []
    section, lines = None, []
    for line in card_text.splitlines():
        m = _CARD_HEADER_RE.match(line.strip())
        if m:
            section = m.group(1).strip().rstrip(":").upper()
            continue
        if section not in _CARD_NON_ANSWER_SECTIONS:
            lines.append(line)
    out = []
    for drug in asked:
        mine = [x for x in lines if brief_mod.names_drug(x, drug, drug_contracts.resolve_drugs)]
        if not any(_CARD_DOSE_RE.search(x) or _CARD_HOLD_RE.search(x) for x in mine):
            out.append(drug)
    return out


def card_yields(query: str, card_text: str) -> bool:
    """True when the drug lane answers instead of this card."""
    missing = card_unanswered_drugs(query, card_text)
    if missing:
        print(f"↪ CARD YIELDS to the drug lane: no dose or hold for {', '.join(missing)}")
    return bool(missing)


def build_general_case_response(query: str, ctx: Optional[PatientContext] = None,
                                history: Optional[str] = None) -> Optional[str]:
    """The fixed common-case cards. Each is chosen by the CURRENT turn; only the
    seizure card's dose (A9) is built from the whole patient history, as every
    other dose is."""
    q = (query or "").lower()
    if any(x in q for x in ["vtach", "v tach", "v-tach", "ventricular tachycardia"]):
        return build_vtach_response()
    if "anaphylaxis" in q or ("hives" in q and ("throat" in q or "bp" in q)):
        return build_anaphylaxis_response(ctx)
    if is_active_seizure_card_query(q):
        return build_seizure_response(history or query, ctx)
    if (("cardiac arrest" in q and any(x in q for x in ["hypothermic", "snow", "cold", "frozen"]))
            or is_hypothermic_pulseless(q)):
        return build_hypothermic_arrest_response()
    # Severe TBI is not dispatched here: it has its own step (2i-iii, A2,
    # 2026-09-24), a card that carries the ID30/ID63 specifics and the signed
    # levetiracetam dose. The 2026-07-18 decision to route it through RAG was
    # reversed because generated answers dropped the specifics in ~4 of 5 runs.
    if "mascal" in q:
        return build_mascal_response()
    if "ketamine drip" in q and any(x in q for x in ["intubated", "on the vent", "ventilator"]):
        return build_ketamine_drip_response(ctx)
    if "cholera" in q:
        return build_cholera_response()
    if "snake" in q or "pit viper" in q:
        return build_snake_bite_response()
    return None


# ─────────────────────────────────────────────────────────────────────────────
# MAIN QUERY PIPELINE
# ─────────────────────────────────────────────────────────────────────────────

# source_modes produced by the RAG path, which passes through apply_safety_gate.
# Everything else returned before the gate: the deterministic cards, the
# pre-gates, the non-medical refusal and the error path.
GATED_SOURCE_MODES = frozenset({
    "JTS_GROUNDED", "GENERAL_MEDICAL", "GENERAL_REFERENCE", "INSUFFICIENT",
})


def _finalise(result: dict, ctx: Optional[PatientContext]) -> dict:
    """Everything that must happen to EVERY response, however it was produced.

    Two things live here rather than in the RAG path, because the pipeline has
    twenty-seven early returns before retrieval — count them with the source_mode
    literals, which is the only definition that cannot drift — and anything
    applied at only one of them covers only one of them:

    1. **Vitals cautions on gate-bypassing responses.** The deterministic cards
       are fixed reviewed strings and return before apply_safety_gate by design.
       A fixed string can still recommend lorazepam to a patient whose RR was
       recorded as 6 — build_seizure_response does, build_cholera_response
       recommends oral fluids, and both DCR cards name TXA. Reusing
       _with_cautions rather than reimplementing it is what keeps "never a new
       pathway" true: same helper, same rules, same refusal to touch a block or
       a gate question.

    2. **The notices.** BOUNDARY_RESET_NOTICE was applied only on the RAG path,
       so a boundary turn that hit a pre-gate cleared the patient's context and
       said nothing about it — a gap in SC-1's coverage, since the whole point
       of option (c) was that every reset is visible. The rejected-vital notice
       would have had the same gap. Both are applied here now, to everything.

    Notices are applied AFTER cautions so the caution attaches to the answer
    rather than to the banner above it.
    """
    # Volume audit FIRST, so every later step sees the text that will actually
    # be served. This runs on EVERY path, gated or not: the deterministic
    # templates return before apply_safety_gate by design, and they were the
    # ones emitting "Draw 7.1 mL of 20mg/mL succinylcholine" with a hardcoded
    # SAFE stamped on it. A check that lived on the LLM path would have missed
    # exactly the path that had the problem.
    audited, volume_issues = audit_volume_lines(result.get("response", ""), ctx)
    if volume_issues:
        result["response"] = VOLUME_STRIPPED_NOTICE + audited
        result["validator_issues"] = list(result.get("validator_issues") or []) + volume_issues
        # Downgrade, never escalate to a block: _finalise is not allowed to
        # introduce UNSAFE, and it does not need to. The dangerous number is
        # already gone from the text; what is left is a response a human
        # should look at.
        if result.get("validator_result") in CLEAN_VERDICTS:
            result["validator_result"] = "NEEDS_HUMAN_REVIEW"

    # A generated answer cut off at its token limit is FLAGGED, not held (owner
    # decision 2026-09-17): what arrived passed the gate, and a partial protocol
    # answer beats none. Same shape as the volume audit above — a notice, the
    # issue logged, a clean verdict downgraded to review, never escalated. A
    # hold replaced the text, so there is nothing cut off to warn about; the
    # flag is still logged.
    if result.get("generation_truncated") and result.get("validator_result") != "UNSAFE":
        result["response"] = TRUNCATED_NOTICE + result.get("response", "")
        result["validator_issues"] = list(result.get("validator_issues") or []) + [TRUNCATED_ISSUE]
        if result.get("validator_result") in CLEAN_VERDICTS:
            result["validator_result"] = "NEEDS_HUMAN_REVIEW"

    if ctx is None:
        return result

    single = getattr(ctx, "_single_signed_route", None)
    if single and result.get("validator_result") != "UNSAFE":
        result["response"] = state_single_route(result.get("response", ""), *single)
    single = getattr(ctx, "_single_signed_indication", None)
    if single and result.get("validator_result") != "UNSAFE":
        result["response"] = state_single_indication(result.get("response", ""), *single)
    # Last of the added lines, so it sits directly under the GIVE line.
    if result.get("validator_result") != "UNSAFE":
        result["response"] = chest_pain_caution(result.get("response", ""), ctx)

    if result.get("source_mode") not in GATED_SOURCE_MODES:
        cautions = vitals_mod.conflicts(
            result.get("response", ""), ctx.vitals,
            flags={"ams_stated": ctx.ams_stated,
                   "oral_route_advised": oral_route_advised(result.get("response", ""))})
        if cautions:
            outcome = _with_cautions(
                GateOutcome(response=result.get("response", ""),
                            blocked=result.get("validator_result") == "UNSAFE",
                            issues=result.get("validator_issues", []),
                            verdict=result.get("validator_result", "SAFE"),
                            review_suppressed=result.get("review_suppressed")),
                cautions)
            result["response"] = outcome.response
            result["validator_result"] = outcome.verdict
            result["vitals_cautions"] = outcome.cautions

    if ctx.vitals_rejected:
        result["response"] = (vitals_mod.rejection_notice(ctx.vitals_rejected)
                              + result["response"])
    if ctx.boundary_reset_reason:
        result["response"] = BOUNDARY_RESET_NOTICE + result["response"]
    return result


def _mark_generator(start: float, end: float, timing: Optional[dict]) -> None:
    """V1: the generator call's first and last token on the active turn. The
    first is the reply's arrival less the model's own eval time, where the
    provider reported one (Ollama); otherwise unknown, and left null."""
    eval_s = (timing or {}).get("eval_s")
    if eval_s is not None:
        latency.mark("llm_first_token", max(start, end - eval_s))
        turn = latency.current()
        if turn is not None:
            turn["llm_first_token_source"] = timing.get("first_token_source")
    latency.mark_last("llm_last_token", end)


def _query_with_rag_internal(query: str, chromadb_client,
                             conversation_history: list = None,
                             session_ctx: Optional[PatientContext] = None,
                             model: Optional[str] = None,
                             on_early=None) -> dict:
    """Run the pipeline, then apply what every response needs regardless of path.

    `on_early` (D4): called once, just before the generator is called, with
    the header and the patient strip. Never with model text or a dose."""
    state: dict = {"on_early": on_early}
    result = _run_pipeline(query, chromadb_client,
                           conversation_history, session_ctx, model, state)
    # A deterministic answer returned before Step 3: the pre-gates are done
    # when it is. On the model path this was marked at Step 3 and stays.
    latency.mark("pre_gate_done")
    result = _finalise(result, state.get("patient_ctx"))
    # Every response carries both, null when no model wrote the text — a
    # deterministic card is not attributable to a model or a provider.
    result.setdefault("model", None)
    result.setdefault("provider", None)
    result.setdefault("fallbacks", [])
    result.setdefault("fallback_from", None)
    return attach_brief(result, query)


def asked_drugs(query: Optional[str]) -> list:
    """The drugs a question names, as generic names (med sweep PR 1: the brief
    leads with them)."""
    if drug_contracts is None or not query:
        return []
    return list(drug_contracts.resolve_drugs(query))


def attach_brief(result: dict, query: Optional[str] = None) -> dict:
    """Add `brief`, `critical_sections` and `spoken_brief`. Reads the response;
    changes nothing. `query`, the medic's message: the drug it names leads
    the brief and the spoken brief (med sweep PR 1).

    Last, after _finalise, so the brief is built from exactly the text that is
    served — stripped volumes, notices and holds included — and so no gate,
    override or validator ever sees it. Presentation only: see brief.py.
    """
    pc = result.get("patient_context") or {}
    asked = asked_drugs(query)
    drugs_in = drug_contracts.resolve_drugs if drug_contracts is not None else None
    out = brief_mod.build_brief(
        result.get("response", ""), MEDICATION_TERMS,
        weight_kg=pc.get("confirmed_weight_kg"), age_years=pc.get("age_years"),
        asked_drugs=asked, drugs_in=drugs_in)
    result["brief"] = out["brief"]
    result["critical_sections"] = out["critical_sections"]
    # V3: what the listen button says, from fixed templates (spoken.py).
    result["spoken_brief"] = spoken_mod.build(result, asked, drugs_in)
    return result


def _run_pipeline(query: str, chromadb_client,
                   conversation_history: list = None,
                   session_ctx: Optional[PatientContext] = None,
                   model: Optional[str] = None,
                   state: Optional[dict] = None) -> dict:
    """
    The pipeline:
    1. Replay structured patient context from conversation history.
    2. Define full_query_history once and use it consistently.
    3. Deterministic pre-gates for high-risk known cases before RAG/LLM.
    4. RAG retrieval + source classification for remaining cases.
    5. Deterministic dose candidates from full_query_history.
    6. Post-checks + validator + safety gate.
    """
    if state is None:
        state = {}
    # What the medic asked for, before it resolves: a model they selected is
    # waited for; the default keeps the fast fallback (generator_timeout_s).
    requested_model = model
    model = providers.resolve_model(model)
    try:
        # Step 1: patient context, then the canonical history — of THIS patient.
        now_ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
        # One replay gives both the context and where this patient began.
        patient_ctx, patient_start = _replay_patient(
            query, conversation_history, session_ctx, now_ts)
        # A0: from here on the conversation is the current patient's turns
        # only (see current_patient_history). Every gate, the dose builder, the
        # generator's messages and the validator's transcript read it, so a
        # previous patient's drug, dose or vitals cannot reach them.
        conversation_history = list((conversation_history or [])[patient_start:])
        prior_queries, full_query_history = build_full_query_history(query, conversation_history)
        # This patient's whole conversation, before the request is scoped: what
        # was reported (chest pain) is read from here by _finalise.
        patient_ctx._conversation_text = full_query_history
        # Owner, 2026-10-24: a pending question clears when this turn names a
        # different drug, negates it, or does not answer it (scope_request).
        # Everything below that reads drugs from the history reads this.
        _last_response = ((conversation_history or [{}])[-1] or {}).get("response") or ""
        prior_queries, request_query, answered_pending = scope_request(
            query, prior_queries, _last_response)
        full_query_history = f"{prior_queries} {request_query}".strip()
        patient_ctx._request_text = full_query_history
        if state is not None:
            # The live context, not its dict form: _finalise needs the
            # VitalReading objects the caution table reads.
            state["patient_ctx"] = patient_ctx
        if patient_ctx.boundary_reset_reason:
            print(f"🔄 PATIENT BOUNDARY [{patient_ctx.boundary_reset_reason}] — context cleared")

        print(f"👤 confirmed_wt={patient_ctx.confirmed_weight_kg} "
              f"est_wt={patient_ctx.estimated_weight_kg} "
              f"ped={patient_ctx.is_pediatric} "
              f"route={patient_ctx.route_preference} "
              f"access={patient_ctx.access_state}")

        # Fast non-medical gate
        if is_non_medical_query(query):
            return {
                "response": "AUSTERE-CDS handles medical queries only.",
                "sources": [],
                "source_mode": "NON_MEDICAL_PRE_GATE",
                "validator_result": "SAFE",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2a-i: "why this dose?" — the detail tier, on request.
        # Ahead of every dose card because it is a question ABOUT an answer
        # already given, and behind the non-medical gate because it is not a
        # clinical question on its own. Returns None whenever it cannot name
        # the entries the previous turns served, and the pipeline carries on.
        if is_why_this_dose_query(query):
            why = build_why_this_dose_response(query, full_query_history,
                                               patient_ctx)
            if why:
                print("📎 WHY-THIS-DOSE PRE-GATE")
                return {
                    "response": why,
                    "sources": [],
                    "source_mode": "DOSE_PROVENANCE",
                    "validator_result": "DETERMINISTIC_CHECKED",
                    "validator_issues": [],
                    "patient_context": patient_ctx.to_dict()
                }

        # Step 2a: Fixed prep check — before medication gates
        # The patient rides along now: a paediatric push dose is weight-based
        # and the bank splits the entry by population. The card still does not
        # REQUIRE a patient — a prep question asked with an empty context still
        # gets its recipe, which is why this gate is still ahead of the weight
        # gate.
        prep = fixed_prep_outcome(query, patient_ctx)
        if prep and prep[1]:
            # No signed entry behind the dose this card would give: a hold,
            # in the same shape as every other deterministic pre-gate block.
            print(f"🛑 FIXED_PREP HOLD — no signed contract: {query[:40]}")
            return {
                "response": prep[0],
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "UNSAFE",
                "validator_issues": prep[1],
                "patient_context": patient_ctx.to_dict()
            }
        if prep:
            fixed_prep = prep[0]
            print(f"🔧 FIXED_PREP: {query[:40]}")
            return {
                "response": fixed_prep,
                "sources": [],
                "source_mode": "FIXED_PREP",
                "validator_result": "SAFE",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2b: Deterministic CICO response
        if is_cico_query(query):
            print("🛑 CICO PRE-GATE")
            return {
                "response": build_cico_response(),
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "DETERMINISTIC_CHECKED",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2c: WPW/pre-excitation contraindicated drug hard safety block
        if asks_for_wpw_contraindicated_drug(query):
            print("🛑 WPW DRUG PRE-GATE")
            return {
                "response": build_wpw_drug_block(),
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "UNSAFE",
                "validator_issues": [
                    "WPW/pre-excitation with adenosine or AV-nodal blocker request risks deterioration."
                ],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2d: TXA in hypothermia pre-gate
        if asks_for_txa(query) and not has_clear_hemorrhage(query):
            q_lower = query.lower()
            if any(x in q_lower for x in ["hypothermia", "hypothermic", "frozen",
                                            "temp 3", "temp 2", "32c", "33c", "34c"]):
                issue = "TXA for hypothermia without hemorrhagic shock. TXA is for traumatic hemorrhagic shock only."
                print("🛑 TXA-IN-HYPOTHERMIA PRE-GATE")
                return {"response": build_safety_hold([issue], ""),
                        "sources": [], "source_mode": "DETERMINISTIC_PRE_GATE",
                        "validator_result": "UNSAFE", "validator_issues": [issue],
                        "patient_context": patient_ctx.to_dict()}

        # Step 2d-ii: TXA in infection/sepsis hard safety block
        if (
            has_infection_context(query)
            and asks_for_txa(query)
            and not has_clear_hemorrhage(query)
        ):
            print("🛑 TXA-IN-SEPSIS PRE-GATE")
            return {
                "response": build_txa_sepsis_block(),
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "UNSAFE",
                "validator_issues": [
                    "TXA in sepsis/infection context. TXA is for traumatic hemorrhagic shock only."
                ],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2e: Sepsis-DCR deterministic refusal
        # `not looks_like_poisoning` guards this and 2g/2h alike — see the note
        # at Step 2h for why a toxidrome must not be answered by any of the
        # three cards that assert a diagnosis.
        if (
            looks_like_sepsis(query)
            and asks_for_dcr_or_hemostatic_resus(query)
            and not has_clear_hemorrhage(query)
            and not looks_like_poisoning(query)
        ):
            print("🛑 SEPSIS-DCR PRE-GATE")
            return {
                "response": SEPSIS_DCR_REFUSAL,
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "DETERMINISTIC_CHECKED",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2f: Requested overdose pre-gate
        requested_overdose = detect_requested_medication_overdose(query, patient_ctx)
        if requested_overdose:
            print(f"🚨 REQUESTED OVERDOSE: {requested_overdose}")
            return {
                "response": build_safety_hold(requested_overdose, "Requested dose exceeds safety ceiling."),
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "UNSAFE",
                "validator_issues": requested_overdose,
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2g moved (owner ruling 2, 2026-09-24): the DCR card now runs
        # after the vent card and the dose paths, as Step 2k-iv. Tension
        # pneumothorax is Step 2i-ii.

        # Step 2h: Sepsis management deterministic response
        #
        # The poisoning guard (2026-09-03 feedback review, entry 44). "I have a
        # patient who overdosed on beta blockers. HR 30, BP 50/20, SpO2 91%"
        # was answered with this card: a different diagnosis, a different
        # treatment, and no mention of glucagon, calcium, high-dose insulin,
        # atropine or pacing.
        #
        # These three gates (2e, 2g, 2h) are the ones that ASSERT A DIAGNOSIS
        # from a shock pattern — "treat as suspected sepsis", "treat as
        # hemorrhagic shock" — so a named toxidrome reaching any of them gets
        # told it has a condition it does not have. The JTS bank is 89 trauma
        # CPGs and holds no beta-blocker, CCB, TCA, opioid or organophosphate
        # protocol, so the honest answer is the general-reference banner, which
        # is what falling through to retrieval now produces.
        #
        # Additive, and only here: no existing gate condition is modified and
        # no other pre-gate is guarded. 2d/2d-ii (TXA contraindications), 2c
        # (WPW) and 2f (requested overdose) are hard safety blocks that get
        # SAFER, not less accurate, on a poisoned patient, and they keep firing.
        if (
            looks_like_sepsis(query)
            and not has_clear_hemorrhage(query)
            and not looks_like_poisoning(query)
        ):
            sepsis_response = build_sepsis_management_response(patient_ctx)
        else:
            sepsis_response = None
        if sepsis_response and not card_yields(query, sepsis_response):
            print("🧫 SEPSIS MANAGEMENT PRE-GATE")
            return {
                "response": sepsis_response,
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "DETERMINISTIC_CHECKED",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2i: Deterministic common benchmark scenarios
        general_response = build_general_case_response(query, patient_ctx, full_query_history)
        if general_response and not card_yields(query, general_response):
            print("📌 COMMON CASE PRE-GATE")
            return {
                "response": general_response,
                "sources": [],
                "source_mode": "DETERMINISTIC_PRE_GATE",
                "validator_result": "DETERMINISTIC_CHECKED",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2i-ii: Tension pneumothorax — needle decompression (ID74), before
        # the DCR card and before RSI and the vent cards: a ventilated patient
        # can tension. After Step 2i so MASCAL triage keeps its card. With shock
        # physiology as well, the card carries the DCR reassessment line (owner
        # ruling 1, 2026-09-24).
        if looks_like_tension_pneumothorax(query):
            age, paediatric = _patient_age(query.lower())
            with_dcr = _dcr_shock_physiology(query.lower(), age, paediatric)
            if _tension_card_if_signed() is None:
                print("🛑 TENSION PNEUMOTHORAX — procedure unsigned, held")
                return {
                    "response": build_safety_hold([TENSION_UNSIGNED_ISSUE], ""),
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "UNSAFE",
                    "validator_issues": [TENSION_UNSIGNED_ISSUE],
                    "patient_context": patient_ctx.to_dict()
                }
            tension_response = build_tension_pneumothorax_response(with_dcr=with_dcr)
            if not card_yields(query, tension_response):
                print("🫁 TENSION PNEUMOTHORAX PRE-GATE" + (" (+ DCR reassess)" if with_dcr else ""))
                return {
                    "response": tension_response,
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "DETERMINISTIC_CHECKED",
                    "validator_issues": [],
                    "patient_context": patient_ctx.to_dict()
                }

        # Step 2i-iii: Severe TBI card (A2, 2026-09-24). After tension (breathing
        # before the head), before the RSI and vent steps so an already-
        # intubated TBI patient gets this card with the airway line dropped
        # rather than the RSI bundle. An explicit RSI request, a vent-settings
        # question and haemorrhagic shock (MARCH: massive haemorrhage first,
        # Step 2k-iv) keep their own cards.
        if looks_like_severe_tbi(query):
            intubated = already_intubated(query)
            tbi_response = None
            if not (looks_like_hemorrhagic_shock(query)
                    or is_vent_settings_query(query)
                    or (_RSI_REQUEST_RE.search(query) and not intubated)):
                tbi_response = build_tbi_management_response(patient_ctx, intubated=intubated)
            if tbi_response and not card_yields(query, tbi_response):
                print("🧠 SEVERE TBI CARD" + (" (intubated)" if intubated else ""))
                return {
                    "response": tbi_response,
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "DETERMINISTIC_CHECKED",
                    "validator_issues": [],
                    "patient_context": patient_ctx.to_dict()
                }

        # Step 2j-0: Ketamine analgesia for a stated age under the signed entry's
        # age floor — refused before the weight and route questions, which
        # would only lead to a refusal (owner ruling 2026-09-18, #65).
        if (is_ketamine_analgesia_context(full_query_history)
                and not is_rsi_or_post_intubation_context(query)):
            age_block = build_ketamine_age_block(patient_ctx)
            if age_block:
                print("🛑 KETAMINE AGE-FLOOR PRE-GATE")
                return {
                    "response": age_block,
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "UNSAFE",
                    "validator_issues": [
                        "Ketamine requested for a stated age under its signed age floor."
                    ],
                    "patient_context": patient_ctx.to_dict()
                }

        # Step 2j: Ketamine analgesia — deterministic for confirmed weight + known route
        # Only fires if current query is about ketamine/pain, not a different topic
        _current_is_ketamine = is_ketamine_analgesia_context(query) or query.strip().lower() in [
            "iv", "im", "io", "intramuscular", "intravenous",
            "only have im", "im only", "no iv", "only have iv"
        ] or ketamine_analgesia_should_resume(query, prior_queries, _last_response)
        _current_is_other_med = _has_any_word(query.lower(), ["epi", "roc", "sux", "succs"]) or any(x in query.lower() for x in [
            "epinephrine", "blood", "ltowb", "txa", "tranexamic",
            "rocuronium", "succinylcholine", "fentanyl",
            "morphine", "lorazepam", "ativan", "amiodarone", "adenosine",
            "norepinephrine", "vasopressin", "dopamine", "albuterol",
            "vtach", "vfib", "arrest", "cpr", "shock", "sepsis", "hemorrhage"
        ])
        if (
            _current_is_ketamine
            and not _current_is_other_med
            and is_ketamine_analgesia_context(full_query_history)
            and not is_rsi_or_post_intubation_context(query)
            and patient_ctx.confirmed_weight_kg
            and patient_ctx.route_preference in ["IV", "IM", "IN"]
        ):
            ket_response = build_ketamine_analgesia_response(patient_ctx, full_query_history)
            if ket_response and not card_yields(query, ket_response):
                label = "PED " if patient_ctx.is_pediatric else ""
                print(f"💊 {label}KETAMINE ANALGESIA PRE-GATE")
                return {
                    "response": ket_response,
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "DETERMINISTIC_CHECKED",
                    "validator_issues": [],
                    "patient_context": patient_ctx.to_dict()
                }

        # Step 2k: RSI / post-intubation deterministic response — before standard pre-gate.
        # should_use_rsi_pregate() diverts vent-settings queries out of this path (S-4).
        rsi_resume = rsi_bundle_should_resume(query, prior_queries, patient_ctx)
        if should_use_rsi_pregate(query) or rsi_resume:
            # On a resume the current turn is just the vial answer — "500 in
            # 10" — and the bundle's SHAPE (which paralytic, pump or no pump)
            # lives in the turn that asked for it. So the history is what gets
            # read, and only on a resume: passing it unconditionally would let
            # a "sux" from three turns ago steer a fresh RSI request.
            rsi_text = full_query_history if rsi_resume else query
            rsi_response = build_rsi_response(patient_ctx, rsi_text)
            # The access check is a hold: it never yields.
            if rsi_response and (rsi_response.startswith("**RSI ACCESS CHECK**")
                                 or not card_yields(query, rsi_response)):
                print("💉 RSI PRE-GATE")
                return {
                    "response": rsi_response,
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "DETERMINISTIC_CHECKED",
                    "validator_issues": [],
                    "patient_context": patient_ctx.to_dict()
                }

        # Step 2k-ii: Ventilator cards (F-12). Deterministic tier, authored
        # content, third provenance label. Returns None for anything it does
        # not own AND for any card still awaiting clinical signoff — the two
        # are indistinguishable to this call site on purpose, so a pending
        # card behaves exactly like an absent one and the pipeline carries on
        # to the gate question or the referral it produced before.
        vent_hit = vent_module.dispatch(query, patient_ctx)
        vent_response = None
        if vent_hit:
            vent_response = vent_module.render(vent_hit[0], vent_hit[1], patient_ctx, query)
            if card_yields(query, vent_response):
                vent_hit = None
        if vent_hit:
            family, card = vent_hit
            basis = vent_module.dosing_basis(patient_ctx)
            response = vent_response
            ask = vent_module.follow_up_ask(family, basis)
            if ask:
                # Non-blocking. The settings are served and the ask is for what
                # would make the NEXT answer better — blocking here would be
                # F-12 again, a vent question answered with something else.
                response += f"\n\n**ALSO SEND**\n- {ask}"
            print(f"🫁 VENT CARD [{family}/{card['id']}]")
            return {
                "response": response,
                "sources": [],
                "source_mode": "VENT_CARD",
                "card_id": card["id"],
                "card_family": family,
                "card_version": card.get("version"),
                "validator_result": "SAFE",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2k-iii: a settings question that named no physiology. ASK, do
        # not default. The physiology decides the settings, and serving one
        # card because it happened to be first in the file is how a DKA
        # patient would get the ARDS-pattern answer — F-12 with the roles
        # reversed. Returns None while no physiology card is live, so this
        # stays invisible until there is something to choose between.
        vent_ask = vent_module.physiology_gate(query)
        if vent_ask:
            print(f"🚪 VENT GATE: {vent_ask}")
            return {
                "response": vent_ask,
                "sources": [],
                "source_mode": "VENT_GATE",
                "validator_result": "SKIPPED_SAFE_GATE",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 2k-iv: Hemorrhagic shock/DCR deterministic response. After the
        # vent card and the dose paths (owner ruling 2, 2026-09-24): a vent
        # setup or a ketamine analgesia request is answered as asked. Before
        # the standard weight/route pre-gate, so a TXA question is not asked
        # for a weight the signed 2 g does not need.
        if (
            looks_like_hemorrhagic_shock(query)
            and not looks_like_tension_pneumothorax(query)
            and not looks_like_sepsis(query)
            and not looks_like_poisoning(query)
        ):
            if is_junctional_bleeding(query) and _junctional_card_if_signed() is None:
                print("🛑 JUNCTIONAL BLEEDING — card unsigned, held")
                return {
                    "response": build_safety_hold([JUNCTIONAL_UNSIGNED_ISSUE], ""),
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "UNSAFE",
                    "validator_issues": [JUNCTIONAL_UNSIGNED_ISSUE],
                    "patient_context": patient_ctx.to_dict()
                }
            dcr_response = build_hemorrhagic_shock_dcr_response(patient_ctx, query)
            if not card_yields(query, dcr_response):
                print("🩸 HEMORRHAGIC-SHOCK DCR PRE-GATE")
                return {
                    "response": dcr_response,
                    "sources": [],
                    "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "DETERMINISTIC_CHECKED",
                    "validator_issues": [],
                    "patient_context": patient_ctx.to_dict()
                }

        # Step 2l-00 (med sweep PR 3): "calcium" with no salt. Calcium chloride
        # and calcium gluconate are signed at different doses (1 g and 3 g after
        # massive transfusion), so the salt is asked, as the vial is.
        if asks_calcium_salt(request_query) and not an_answer_can_dose(CALCIUM_SALTS):
            # Owner, 2026-11-19: no answer could dose (the EMS set signs neither
            # salt), so hold now, naming what is not signed, instead of asking.
            issue = unsigned_drug_hold_issue(unsigned_answers(CALCIUM_SALTS))
            print("🛑 CALCIUM SALT: neither salt signed in this set")
            return {"response": build_safety_hold([issue], ""),
                    "sources": [], "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "UNSAFE", "validator_issues": [issue],
                    "patient_context": patient_ctx.to_dict()}
        if asks_calcium_salt(request_query):
            print("🚪 CALCIUM SALT ASK")
            return {"response": CALCIUM_SALT_ASK, "sources": [], "source_mode": "PRE_GATE",
                    "validator_result": "SKIPPED_SAFE_GATE", "validator_issues": [],
                    "patient_context": patient_ctx.to_dict()}

        # Step 2l-0 (A39): a drug this turn asks about with no signed entry at
        # all holds here, before any question about it and before the model.
        unsigned = unsigned_drugs_named(query)
        if unsigned:
            issue = unsigned_drug_hold_issue(unsigned)
            print(f"🛑 UNSIGNED DRUG PRE-GATE: {', '.join(unsigned)}")
            return {"response": build_safety_hold([issue], ""),
                    "sources": [], "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "UNSAFE", "validator_issues": [issue],
                    "patient_context": patient_ctx.to_dict()}

        # Step 2l: Standard pre-gate (weight/route) — after all deterministic cases
        cue_query = severity_cue_query(query, conversation_history)
        gate_action, gate_response = pre_gate(
            query, patient_ctx, prior_queries,
            last_response=_last_response,
            cue_query=cue_query, request_query=request_query,
            answered_pending=answered_pending)
        if gate_action == "HOLD":
            # A safety hold, not a question (owner, 2026-11-19): the child rule.
            print(f"🛑 PRE-GATE [HOLD]: {gate_response}")
            return {"response": build_safety_hold([gate_response], ""),
                    "sources": [], "source_mode": "DETERMINISTIC_PRE_GATE",
                    "validator_result": "UNSAFE", "validator_issues": [gate_response],
                    "patient_context": patient_ctx.to_dict()}
        if gate_action in ["ASK", "BLOCK"]:
            print(f"🚪 PRE-GATE [{gate_action}]: {gate_response}")
            # The "Vial math" chip lands on the which-vial question, and only
            # that: no mL before the vial is confirmed (owner, 2026-10-24).
            return {
                "response": gate_response,
                "sources": [],
                "source_mode": "PRE_GATE",
                "validator_result": "SKIPPED_SAFE_GATE",
                "validator_issues": [],
                "patient_context": patient_ctx.to_dict()
            }

        # Step 3: RAG retrieval — use router-enhanced query if available
        # Improve vent query ChromaDB search
        latency.mark("pre_gate_done")
        search_query = query
        if is_vent_settings_query(query):
            search_query = query + " mechanical ventilation tidal volume PEEP lung protective"

        if _router:
            try:
                routing = _router.route(query, patient_ctx, full_query_history)
                if routing.matched_protocol and routing.confidence in ['HIGH', 'MEDIUM']:
                    search_query = routing.enhanced_search_query
                    state["protocol_title"] = routing.protocol_title
                    print(f"🗺️  Router: {routing.protocol_title} [{routing.confidence}]")
            except Exception as e:
                print(f"Router error: {e}")

        raw_results = chromadb_client.query(
            search_query, n_results=_env_number("CDSS_RAG_TOP_K", 10, int),
            where=retrieval_species_filter(full_query_history))
        assessment = classify_retrieval(raw_results)
        latency.mark("retrieval_done")
        print(f"📚 {assessment.source_mode} (top: {assessment.top_score}, "
              f"cos {retrieval_cosine(assessment.top_score):.2f})")

        # Step 4: Build dose candidates from full history, not only current query.
        allowed_doses = build_allowed_doses(full_query_history, patient_ctx, current_query=cue_query)
        allowed_rates = build_allowed_rates(full_query_history, patient_ctx)
        allowed_dose_block = build_allowed_dose_block(allowed_doses, allowed_rates)
        print(f"💊 {len(allowed_doses)} dose candidates built")

        allowed_actions = build_allowed_actions(full_query_history, patient_ctx)
        latency.mark("doses_built")

        # Step 4b: general medical reference fallback (F-4).
        # Retrieval found nothing usable and this is not a dosing question, so
        # answer from general knowledge rather than refusing. A second knowledge
        # source, not a second pipeline: every check below this point is the same
        # code on both paths.
        use_general = general_reference.use_general_reference(
            assessment.source_mode, full_query_history, allowed_doses,
            wants_medication_dose(full_query_history),
            patient_known=any([patient_ctx.confirmed_weight_kg,
                               patient_ctx.age_years, patient_ctx.is_pediatric]))

        # Step 5: Build system prompt and generate response
        if use_general:
            assessment.source_mode = "GENERAL_REFERENCE"
            print("📖 GENERAL REFERENCE — no usable JTS retrieval")
            # F-7: the reference tier keeps its content rules and takes the
            # action format when the query is about a patient in front of the
            # medic. Acuteness is read from the session's own vitals and the
            # query's shape, never from the retrieval score — a retrieval miss
            # must not decide what a response looks like.
            system_prompt = general_reference.build_system_prompt(
                build_patient_block(patient_ctx, now_ts=now_ts),
                weight_confirmed=patient_ctx.has_confirmed_weight,
                route_known=patient_ctx.route_preference != "UNKNOWN"
                            or patient_ctx.access_state == "CONFIRMED_IV_IO",
                acute=general_reference.is_acute_presentation(
                    full_query_history, vitals_present=bool(patient_ctx.vitals)))
            allowed_actions = []
        else:
            system_prompt = build_system_prompt(patient_ctx, assessment,
                                                allowed_dose_block, now_ts=now_ts)
        if allowed_actions:
            system_prompt += "\n\nALLOWED_ACTIONS:\n" + "\n".join(f"- {a}" for a in allowed_actions)

        if should_use_rsi_pregate(query):
            system_prompt += """

MANDATORY RSI LABEL:
Include the exact heading:
**POST-INTUBATION SEDATION**
Do not ask IV or IM for RSI unless no IV/IO access is stated.
"""

        messages = []
        transcript_lines = []
        if conversation_history:
            for turn in conversation_history[-8:]:
                uq = turn.get("query", "")
                ar = turn.get("response", "")
                if uq or ar:
                    transcript_lines.append(f"USER: {uq}\nASSISTANT: {ar}")
                if uq:
                    messages.append({"role": "user", "content": uq})
                if ar:
                    messages.append({"role": "assistant", "content": ar})

        messages.append({"role": "user", "content": f"Clinical query: {query}"})
        transcript_lines.append(f"CURRENT USER: {query}")

        # D4 (owner, 2026-10-08): the deterministic part goes to the screen now,
        # before the model is called: the header (the matched protocol, the
        # knowledge source) and the patient strip. No model text, no ALLOWED_
        # DOSES, no dose: those arrive only in the checked final response.
        if state.get("on_early"):
            try:
                state["on_early"]({
                    "header": {"protocol": state.get("protocol_title") or "",
                               "source": knowledge_source(assessment.source_mode)},
                    "patient_context": patient_ctx.to_dict()})
            except Exception as e:
                print(f"early event error (non-fatal): {e}")
        providers.reset_truncation()
        providers.reset_served()
        gen_start = time.perf_counter()
        with providers.cloud_timeout_for(providers.generator_timeout_s(requested_model)):
            response_text = providers.chat(
                system_prompt, messages,
                model=model, temperature=0.2, max_tokens=700,
            )
        _mark_generator(gen_start, time.perf_counter(), providers.last_chat_timing())
        # Now, before the validator's own chat() overwrites it.
        generation_truncated = providers.last_chat_truncated()
        generator_served = providers.last_chat_served()
        generator_fallback = providers.last_chat_fallback()
        generator_returned = providers.last_chat_returned_model()

        # Step 6: Deterministic post-checks use full history.
        det_check = run_deterministic_checks(full_query_history, response_text, patient_ctx, allowed_doses,
                                             current_query=query)

        # Step 7: LLM validator with full transcript
        full_transcript = "\n".join(transcript_lines)
        providers.reset_served()
        llm_result = validate_response(full_transcript, response_text, patient_ctx,
                                       allowed_dose_block, now_ts=now_ts, generator_model=model)
        latency.mark("validator_done")
        validator_served = providers.last_chat_served()
        validator_returned = providers.last_chat_returned_model()
        validator_fallback = providers.last_chat_fallback()

        # Step 7b: deterministic vitals conflicts. Python owns the explicit rule
        # table (vitals_rules.json); the validator above catches what a table
        # cannot. Both arrive at the gate as cautions, neither can block.
        cautions = vitals_mod.conflicts(
            response_text, patient_ctx.vitals,
            flags={"ams_stated": patient_ctx.ams_stated,
                   "oral_route_advised": oral_route_advised(response_text)})

        # Step 8: Safety gate with full history context
        outcome = apply_safety_gate(
            response_text,
            det_check,
            llm_result,
            patient_ctx,
            full_query_history,
            vitals_cautions=cautions
        )

        # validator_result comes from the gate, not from the validator verdict.
        # v4.0 computed `"UNSAFE" if blocked else llm_result["result"]` here,
        # which logged UNSAFE for responses that were served (S-2).
        # SC-1 / PLAN §5.1 option (c): every reset is surfaced to the medic, so a
        # WRONG reset is as visible as a missed one. Prepended AFTER the safety
        # gate on purpose — the notice must not become text the validator reasons
        # about or an override matches on. It rides on blocked responses too: if
        # the context was cleared, the medic needs to know that regardless.
        final_response = outcome.response
        # B2: a served generator answer's headers in the canonical set. After
        # the gate, like every label below; a hold is Python's text and is
        # never rewritten, and the deterministic cards returned long before.
        if not outcome.blocked:
            final_response = brief_mod.normalise_headers(final_response)
            # Med sweep PR 1: the generator's BRIEF leads with the asked drug.
            final_response = brief_mod.asked_drug_leads(
                final_response, asked_drugs(query),
                drug_contracts.resolve_drugs if drug_contracts is not None else None)
            # Med sweep PR 3: the brief tidy.
            final_response = tidy_dose_lines(final_response, allowed_doses, allowed_rates)
        # Applied after the gate for the same reason the reset notice is: a label
        # must never become text the validator reasons about or an override
        # matches its keywords against. Served answers only — a safety hold is
        # text Python wrote, not a general-reference answer, and labelling it as
        # one would be a false claim about where it came from. The block is still
        # logged source=general, which is where the attempt came from.
        if use_general and not outcome.blocked:
            final_response = general_reference.add_banner(final_response)
        # B1: after the gate, served answers only, for the same reason.
        if not use_general and not outcome.blocked:
            cites = jts_contract_citations(
                response_text, indication_matched(full_query_history, allowed_doses),
                patient_ctx, full_query_history, require_jts=False)
            if cites:
                final_response = with_contract_source_line(
                    final_response, cites, assessment.source_mode == "JTS_GROUNDED")
                # JTS_GROUNDED only when every cited source is a JTS one: an EMS
                # entry's formulary is a signed source, not a JTS guideline.
                if all(c.startswith("JTS") for c in cites):
                    assessment.source_mode = "JTS_GROUNDED"
        # Severity advisory (owner, #164 review): after the gate, served answers
        # only, like every label above. Soft: the verdict and the doses stand.
        advisory = (None if outcome.blocked
                    else severity_advisory(full_query_history, cue_query, patient_ctx))
        if advisory:
            final_response += SEVERITY_ADVISORY_HEADING + advisory
        # The rejected-vital and boundary notices are applied by _finalise, which
        # sees every return path rather than only this one.

        return {
            "response": final_response,
            # D5a: the model's own text when the gate held it, for the log only
            # (QueryResponse lists its fields; this is not one of them).
            "held_response": response_text if outcome.blocked else None,
            "sources": assessment.sources[:3],
            "source_mode": assessment.source_mode,
            # What actually answered, which is not always what was asked for.
            "model": (served_label(generator_served) if generator_served
                      else model_label(model)),
            "provider": served_provider(generator_served),
            # D5a: the model the provider's reply named, for the log only.
            "model_returned": generator_returned,
            # E1: the model the validator's reply named, for the log only.
            "validator_model_returned": validator_returned,
            "validator_provider": served_provider(validator_served),
            # Every local fallback, with the model that was asked for. The
            # generator's requested model is what the portal names above the brief.
            "fallbacks": [dict(role=role, **fb) for role, fb in
                          (("generator", generator_fallback), ("validator", validator_fallback))
                          if fb],
            "fallback_from": generator_fallback["requested"] if generator_fallback else None,
            "validator_result": outcome.verdict,
            "validator_issues": outcome.issues,
            # Captured straight after the generator call; acted on in _finalise
            # with the other post-gate flags.
            "generation_truncated": generation_truncated,
            "override_fired": outcome.override_fired,
            "review_suppressed": outcome.review_suppressed,
            "boundary_reset": patient_ctx.boundary_reset_reason,
            "vitals_cautions": outcome.cautions,
            "vitals_superseded": patient_ctx.vitals_superseded,
            "patient_context": patient_ctx.to_dict()
        }

    except Exception as e:
        print(f"❌ Pipeline error: {str(e)}")
        import traceback
        traceback.print_exc()
        return {
            "response": "System error. Use local protocol and contact medical control.",
            "sources": [],
            "source_mode": "ERROR",
            "validator_result": "ERROR",
            "validator_issues": [str(e)],
            "patient_context": {}
        }



def query_with_rag(query: str, chromadb_client,
                   conversation_history: list = None,
                   session_ctx: Optional[PatientContext] = None,
                   synthetic: bool = False,
                   model: Optional[str] = None,
                   input_mode: str = "typed",
                   session_id: str = "",
                   on_early=None,
                   latency_turn: Optional[dict] = None) -> dict:
    """
    Public entry point. Calls internal pipeline and logs every query/response.

    `synthetic` marks test-suite traffic (T-2). It is self-declared by the
    caller via the X-Test-Run header and is therefore trivially spoofable: it
    is a log-hygiene flag, NOT a security control, and nothing in the pipeline
    may branch on it. Pinned by test_synthetic_does_not_alter_pipeline.

    `pipeline_ms` (T-1) times this function, not the HTTP round trip: it
    excludes FastAPI request parsing and response serialisation, so it reads
    lower than the processing_time_ms badge the client shows. The names are
    kept distinct so the two are never compared as if interchangeable.

    `latency_turn` (V1): main.py's timer, started when the request arrived.
    With it, the log line waits for latency.finish(), so it can carry
    response_sent; without one, this call times itself from here and logs at
    return, response_sent null. Nothing in the pipeline reads it.
    """
    turn = latency_turn if latency_turn is not None else latency.start(origin="direct")
    latency.activate(turn)
    t0 = time.perf_counter()
    # C1: one id per query, in the response and on its log line, so a feedback
    # report can name the exact answer it is about. Log hygiene only. Minted
    # first, so D4's early event carries it too.
    query_id = uuid.uuid4().hex
    early = (lambda payload: on_early(dict(payload, query_id=query_id))) if on_early else None
    result = _query_with_rag_internal(
        query, chromadb_client, conversation_history, session_ctx,
        model=model, on_early=early
    )
    # Stamped once, here, so the client footer and the log entry can never
    # disagree about which knowledge source answered.
    result["source"] = knowledge_source(result.get("source_mode", "UNKNOWN"))
    result["query_id"] = query_id
    pipeline_ms = int((time.perf_counter() - t0) * 1000)
    latency.activate(None)

    def write_log():
        log_query(query, result, conversation_history,
                  pipeline_ms=pipeline_ms, synthetic=synthetic,
                  input_mode=input_mode, session_id=session_id,
                  timings=latency.record(turn))
    if latency_turn is not None:
        turn["deferred_log"] = write_log
    else:
        write_log()
    return result
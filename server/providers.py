"""
EdgeCDSS — LLM provider registry and dispatch.

One `chat()` call site for the whole clinical pipeline, so the generator and the
validator do not each grow their own idea of what a model call looks like.

Why this module exists
──────────────────────
Two model strings were hard-coded inside openai_client (`model="gpt-4o-mini"` at
the generator and again at the validator). Comparing models meant editing the
clinical core, which is the one file in this repo where an unrelated edit is
most expensive. The model is now config (providers.json) and the transport is
one adapter table.

Import discipline, same as tts.py and openai_client
───────────────────────────────────────────────────
This module must import with no API key, no network, and neither SDK installed.
The offline suite runs on the system interpreter, which has neither `openai` nor
`anthropic`; both are imported lazily inside their adapters. A provider whose
SDK or key is absent is simply absent from the menu — it can never be the reason
the server fails to start.

Adapters
────────
`openai_compat` speaks the OpenAI chat-completions wire format. OpenAI, Ollama,
llama.cpp and vLLM all answer it, so a future on-device model is a providers.json
entry with a base_url and no new code — which is the whole point of the split.

`anthropic` uses the native Anthropic SDK rather than a compatibility shim. The
two wire formats genuinely differ where it matters here: Claude takes `system`
as a top-level parameter rather than a message, and current Claude models reject
`temperature` outright. Those differences are handled once, here, in front of
the ModelSpec flags that describe them.
"""

import contextlib
import contextvars
import json
import os
import re
import pathlib
import threading
import time
from functools import lru_cache
from dataclasses import dataclass
from typing import Optional

_CONFIG_PATH = pathlib.Path(__file__).parent / "providers.json"

# Used when providers.json is missing or unparseable. A config typo must degrade
# to a working server with the shipped defaults, loudly — never to a box that
# will not boot. Same rule as _env_number in openai_client.
_BUILTIN_CONFIG = {
    "default_model": "gpt-4o-mini",
    "validator_model": "gpt-4o-mini",
    "providers": {
        "openai": {"label": "OpenAI", "adapter": "openai_compat",
                   "key_env": "OPENAI_API_KEY", "key_prefix": "sk-",
                   "base_url": None, "base_url_env": "CDSS_OPENAI_BASE_URL"},
        "anthropic": {"label": "Anthropic", "adapter": "anthropic",
                      "key_env": "ANTHROPIC_API_KEY", "key_prefix": "sk-ant-",
                      "base_url": None, "base_url_env": "CDSS_ANTHROPIC_BASE_URL"},
        "gemini": {"label": "Google Gemini", "adapter": "openai_compat",
                   "key_env": "GEMINI_API_KEY", "key_prefix": None,
                   "requires_key": True,
                   "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                   "base_url_env": "CDSS_GEMINI_BASE_URL"},
        "xai": {"label": "xAI", "adapter": "openai_compat",
                "key_env": "XAI_API_KEY", "key_prefix": None,
                "requires_key": True,
                "base_url": "https://api.x.ai/v1",
                "base_url_env": "CDSS_XAI_BASE_URL"},
    },
    "models": [
        {"id": "gpt-4o-mini", "provider": "openai", "label": "GPT-4o mini",
         "supports_temperature": True, "effort": None, "reserve_tokens": 0},
    ],
}


class ProviderUnavailable(Exception):
    """A model was requested that cannot be called, with the operator-readable why.

    Mirrors tts.VoiceUnavailable: the caller gets a specific reason, not a
    generic failure. The clinical pipeline turns this into a system error the
    medic can act on, never into a silently different answer.
    """


@dataclass(frozen=True)
class ModelSpec:
    id: str
    provider: str
    label: str
    supports_temperature: bool = True
    effort: Optional[str] = None
    reserve_tokens: int = 0
    # C2: an Ollama model offered in the picker; listed only when Ollama has it.
    on_device: bool = False
    # Owner, 2026-10-27: a bench model is never on the live picker and never
    # answers a request that names it; a bench server runs it by naming it in
    # CDSS_LLM_MODEL. edgecdss-v3 is one, so qwen2.5:3b, Kokoro and whisper
    # share the GPU.
    bench_only: bool = False


def _load_config() -> dict:
    try:
        with open(_CONFIG_PATH) as f:
            raw = json.load(f)
    except FileNotFoundError:
        print(f"⚠️  {_CONFIG_PATH.name} not found — using built-in provider defaults.")
        return _BUILTIN_CONFIG
    except (json.JSONDecodeError, OSError) as e:
        print(f"⚠️  {_CONFIG_PATH.name} is unreadable ({e}) — using built-in provider defaults.")
        return _BUILTIN_CONFIG

    if not raw.get("providers") or not raw.get("models"):
        print(f"⚠️  {_CONFIG_PATH.name} has no providers/models — using built-in defaults.")
        return _BUILTIN_CONFIG
    return raw


_CONFIG = _load_config()
PROVIDERS = {k: v for k, v in _CONFIG["providers"].items() if not k.startswith("_")}

MODELS = {}
for _m in _CONFIG["models"]:
    if _m.get("provider") not in PROVIDERS:
        print(f"⚠️  model {_m.get('id')!r} names unknown provider "
              f"{_m.get('provider')!r} — skipped.")
        continue
    MODELS[_m["id"]] = ModelSpec(
        id=_m["id"],
        provider=_m["provider"],
        label=_m.get("label", _m["id"]),
        supports_temperature=bool(_m.get("supports_temperature", True)),
        effort=_m.get("effort"),
        reserve_tokens=int(_m.get("reserve_tokens") or 0),
    )

# C2 (owner, 2026-10-12): the on-device Ollama models the picker offers beside
# the cloud ones, labelled "(on device)". On the local provider; listed only
# when Ollama reports the tag installed (available_models); a request for one
# goes to the device with an on-device validator and no cloud call.
for _m in _CONFIG.get("on_device_models") or []:
    MODELS[_m["id"]] = ModelSpec(id=_m["id"], provider="local",
                                 label=_m.get("label", f"{_m['id']} (on device)"),
                                 on_device=True, bench_only=bool(_m.get("bench_only")))

_CONFIGURED_MODELS = frozenset(MODELS)
DEFAULT_MODEL = _CONFIG.get("default_model") or next(iter(MODELS), "")
VALIDATOR_MODEL = _CONFIG.get("validator_model") or DEFAULT_MODEL


# ─────────────────────────────────────────────────────────────────────────────
# THE LLM PROVIDER SWITCH — cloud or on-device
#
# CDSS_LLM_PROVIDER   local (default) | openai
# CDSS_LLM_BASE_URL   the local OpenAI-compatible endpoint; default
#                     http://localhost:11434/v1 (Ollama on the Jetson)
# CDSS_LLM_MODEL      the model: default qwen2.5:3b for local, gpt-4o-mini for
#                     openai (providers.json's default_model)
#
# Local is the default (clean-up 3.10, owner, 2026-12-11): the site says "no
# cloud calls" and the owner's rule is no API accounts. Unset or a typo is
# local; the cloud is used only when a deployment names it.
#
# `local` sends the generator AND the validator to on-device models: the
# point is answering with no internet, and a validator left on the cloud would
# fail every query closed. CDSS_VALIDATOR_MODEL names the local validator
# (default qwen2.5:3b), set apart from CDSS_LLM_MODEL (D7). `openai` is the registry exactly as it was: a
# cloud request is unchanged by this switch. Read live from the
# environment, like CDSS_DEFAULT_MODEL, so a test or an A/B run can flip it.
# ─────────────────────────────────────────────────────────────────────────────
LLM_PROVIDERS = ("openai", "local")
LOCAL_PROVIDER = "local"
LOCAL_DEFAULT_BASE_URL = "http://localhost:11434/v1"
LOCAL_DEFAULT_MODEL = "qwen2.5:3b"
# A22 (owner, 2026-10-05): the context every local call asks Ollama for. Ollama
# ran qwen2.5:3b at its default 4096, and a longer prompt was cut to about 2050
# tokens keeping the END, so the local model answered without the generator's
# fixed instructions (12 of 12 protocol-path prompts in the 30-set). 8192 holds
# the longest 30-set generator prompt (about 4,400 tokens) plus 700 to write,
# and qwen2.5:3b at 8192 is 2.4 GB, 100% on the Jetson GPU (measured
# 2026-10-05). One fixed value, not one per call: a different num_ctx makes
# Ollama reload the model (65 s measured).
LOCAL_DEFAULT_NUM_CTX = 8192


def local_num_ctx() -> int:
    """CDSS_LOCAL_NUM_CTX, else 8192. Every local client must ask for the same
    value, or the model reloads between them."""
    raw = (os.getenv("CDSS_LOCAL_NUM_CTX") or "").strip()
    try:
        return int(raw) if raw else LOCAL_DEFAULT_NUM_CTX
    except ValueError:
        print(f"⚠️  CDSS_LOCAL_NUM_CTX={raw!r} is not a number — using {LOCAL_DEFAULT_NUM_CTX}")
        return LOCAL_DEFAULT_NUM_CTX


class PromptExceedsContext(RuntimeError):
    """A22: the prompt is longer than the context the local model was given.
    Raised, never served: Ollama is asked not to truncate ("truncate": false)
    and refuses with exceed_context_size_error instead of cutting the start."""


def llm_provider() -> str:
    """"local" (the default) or "openai". Anything else is a typo: say so, serve the default."""
    value = (os.getenv("CDSS_LLM_PROVIDER") or "").strip().lower()
    if not value:
        return LOCAL_PROVIDER
    if value not in LLM_PROVIDERS:
        print(f"⚠️  CDSS_LLM_PROVIDER={value!r} is not one of {LLM_PROVIDERS} — using local.")
        return LOCAL_PROVIDER
    return value


def local_base_url() -> str:
    """The on-device endpoint. CDSS_LOCAL_BASE_URL is the older name for it."""
    return ((os.getenv("CDSS_LLM_BASE_URL") or "").strip()
            or (os.getenv("CDSS_LOCAL_BASE_URL") or "").strip()
            or LOCAL_DEFAULT_BASE_URL)


def local_model_spec(model_id: Optional[str] = None) -> ModelSpec:
    """The on-device model, registered on the `local` provider on first use.

    A local model is whatever `ollama pull` fetched, so it is named by the
    environment rather than listed in providers.json. Registering it in MODELS
    is what lets model_label() and resolve_model() treat it like any other.
    """
    mid = (model_id or (os.getenv("CDSS_LLM_MODEL") or "").strip()
           or LOCAL_DEFAULT_MODEL)
    spec = MODELS.get(mid)
    if spec is None or spec.provider != LOCAL_PROVIDER:
        spec = ModelSpec(id=mid, provider=LOCAL_PROVIDER, label=f"{mid} (local)")
        MODELS[mid] = spec
    return spec


# The hybrid fallback. With CDSS_LLM_PROVIDER=openai, a cloud call that cannot
# CONNECT — a timeout, a refused or dropped connection, no route — is retried
# once against the local model, and the answer is stamped "local-fallback". A
# call that connected and was REFUSED (401, 403, 404, 429, 400, 5xx) is not: the
# network is fine and something is misconfigured, and serving the local model
# would hide that until the next outage. Those surface as they always did.
FALLBACK_PROVIDER = "local-fallback"
CLOUD_TIMEOUT_DEFAULT_S = 8.0
# A model the medic picked from the menu is waited for. Benchmark run 3
# (2026-09-25): at 8 s, 20 of 25 Opus and 24 of 25 gemini-3.1-pro answers were
# the local model's. The 8 s fast fallback is for the default model only.
SELECTED_TIMEOUT_DEFAULT_S = 60.0
# Both SDKs name their transport failures the same way, and APITimeoutError
# subclasses APIConnectionError in both. Matched by name so neither SDK has to
# be importable for the check — the offline suite has neither.
_CONNECTIVITY_ERRORS = frozenset({"APIConnectionError", "APITimeoutError"})


def cloud_timeout_s() -> float:
    """CDSS_LLM_CLOUD_TIMEOUT: seconds before a cloud call counts as unreachable."""
    raw = (os.getenv("CDSS_LLM_CLOUD_TIMEOUT") or "").strip()
    if not raw:
        return CLOUD_TIMEOUT_DEFAULT_S
    try:
        value = float(raw)
        if value > 0:
            return value
    except ValueError:
        pass
    print(f"⚠️  CDSS_LLM_CLOUD_TIMEOUT={raw!r} is not a positive number of seconds "
          f"— using {CLOUD_TIMEOUT_DEFAULT_S:g}.")
    return CLOUD_TIMEOUT_DEFAULT_S


def selected_model_timeout_s() -> float:
    """CDSS_LLM_SELECTED_TIMEOUT: seconds to wait for a model the medic selected."""
    raw = (os.getenv("CDSS_LLM_SELECTED_TIMEOUT") or "").strip()
    if not raw:
        return SELECTED_TIMEOUT_DEFAULT_S
    try:
        value = float(raw)
        if value > 0:
            return value
    except ValueError:
        pass
    print(f"⚠️  CDSS_LLM_SELECTED_TIMEOUT={raw!r} is not a positive number of seconds "
          f"— using {SELECTED_TIMEOUT_DEFAULT_S:g}.")
    return SELECTED_TIMEOUT_DEFAULT_S


def is_explicit_selection(requested: Optional[str]) -> bool:
    """Did the request name a model other than the default?

    The portal always sends its dropdown's value, which starts on the default,
    so "selected" means a model that is not the default: choosing the default
    is the same request as choosing nothing. An unknown model resolves to the
    default and is not a selection.
    """
    return (llm_provider() == "openai" and bool(requested)
            and requested in MODELS and requested != default_model())


def generator_timeout_s(requested: Optional[str]) -> float:
    """The cloud timeout for the generator call of a request that asked for `requested`."""
    return selected_model_timeout_s() if is_explicit_selection(requested) else cloud_timeout_s()


def is_connectivity_error(exc: BaseException) -> bool:
    """A timeout or connection failure — not an error the provider answered with."""
    return any(cls.__name__ in _CONNECTIVITY_ERRORS for cls in type(exc).__mro__)


def fallback_model_id() -> str:
    """The local model a failed cloud call is retried on.

    CDSS_LLM_MODEL names the CLOUD model while the provider is openai, so the
    fallback has its own override.
    """
    return (os.getenv("CDSS_LLM_FALLBACK_MODEL") or "").strip() or LOCAL_DEFAULT_MODEL


def default_model() -> str:
    """The model used when the client asks for none. Env override for A/B runs."""
    if llm_provider() == "local":
        return local_model_spec().id
    requested = (os.getenv("CDSS_LLM_MODEL") or "").strip()
    if requested in MODELS:
        return requested
    requested = (os.getenv("CDSS_DEFAULT_MODEL") or "").strip()
    return requested if requested in MODELS else DEFAULT_MODEL


def _is_on_device(model_id: Optional[str]) -> bool:
    spec = MODELS.get(model_id or "")
    return spec is not None and spec.provider == LOCAL_PROVIDER


def validator_model(generator: Optional[str] = None) -> str:
    """The safety validator's model.

    Deliberately NOT the model the client dropdown selects. The validator is the
    control in every cross-model comparison: if choosing a generator also swapped
    the validator, a difference in blocked-response rate could not be attributed
    to either. Change it here (providers.json 'validator_model') when that is the
    thing being measured.

    D7 (owner, 2026-10-10): offline, CDSS_VALIDATOR_MODEL names the validator
    too, default qwen2.5:3b, independent of CDSS_LLM_MODEL. A distilled
    generator made its own validator answered the validator prompt with a field
    card (edgecdss-v1, edgecdss-v3). A cloud model named there is not used
    offline: it would fail every query closed.
    """
    requested = (os.getenv("CDSS_VALIDATOR_MODEL") or "").strip()
    # C2: a request the medic sent to an on-device model is validated on the
    # device by the same rule, with no cloud call.
    if llm_provider() == "local" or _is_on_device(generator):
        cloud = requested in MODELS and MODELS[requested].provider != LOCAL_PROVIDER
        if cloud:
            print(f"⚠️  CDSS_VALIDATOR_MODEL={requested!r} is a cloud model — "
                  f"offline, the validator is {LOCAL_DEFAULT_MODEL}.")
        return local_model_spec(LOCAL_DEFAULT_MODEL if cloud or not requested
                                else requested).id
    return requested if requested in MODELS else VALIDATOR_MODEL


# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION AND AUTH DIAGNOSIS
# ─────────────────────────────────────────────────────────────────────────────

def _api_key(provider_id: str) -> str:
    provider = PROVIDERS.get(provider_id) or {}
    return (os.getenv(provider.get("key_env", "")) or "").strip()


def _base_url(provider_id: str) -> Optional[str]:
    if provider_id == LOCAL_PROVIDER and llm_provider() == "local":
        return local_base_url()
    provider = PROVIDERS.get(provider_id) or {}
    env_name = provider.get("base_url_env")
    override = (os.getenv(env_name) or "").strip() if env_name else ""
    return override or provider.get("base_url") or None


def config_problem(provider_id: str) -> Optional[str]:
    """Why this provider cannot work, decided before any network call.

    Conservative in the same way tts.config_problem is: it rejects only values
    that CANNOT be a key. A well-formed but revoked or out-of-quota key still has
    to fail upstream, which is what auth_problem() is for.

    Never includes the key itself — only its declared env var name.
    """
    provider = PROVIDERS.get(provider_id)
    if provider is None:
        return f"unknown provider {provider_id!r}"

    key_env = provider.get("key_env", "")
    key = _api_key(provider_id)
    if not key:
        # A self-hosted endpoint is legitimately keyless, and "has a base_url"
        # was the proxy for self-hosted. That proxy breaks for a hosted
        # provider reached through an OpenAI-compatibility endpoint: Gemini
        # ships a PUBLIC base_url in providers.json and still requires a key,
        # so without `requires_key` it looked configured, and /status made a
        # real network round trip for it every five minutes — on a device that
        # may have no network at all.
        if _base_url(provider_id) and not provider.get("requires_key"):
            return None
        return f"{provider.get('label', provider_id)} is not configured ({key_env} is unset)"

    prefix = provider.get("key_prefix")
    if prefix and not key.startswith(prefix):
        return (f"{key_env} does not look like a {provider.get('label', provider_id)} "
                f"key — those start with '{prefix}'. Check that the right provider's "
                f"key is in the right variable.")
    return None


# Auth checks cost a network round trip, and /status is polled once a minute by
# every open client. Cache the verdict; a key that starts working is picked up
# within the TTL, and _reset_status_cache() exists for the tests.
_STATUS_TTL_S = 300.0
_status_cache: dict = {}
_status_lock = threading.Lock()


def _reset_status_cache():
    with _status_lock:
        _status_cache.clear()


# Providers quote the offending key back in their own error bodies, partially
# masked ("sk-clear*****-xyz"). Their masking is not ours to rely on, and
# /status is unauthenticated — the same endpoint the web client polls once a
# minute without a token.
#
# This was a SHAPE denylist matching /\bsk-.../ and nothing else, which covered
# OpenAI and Anthropic and silently missed every other credential this process
# holds: xAI (xai-), Gemini (AQ.), and ElevenLabs — whose keys begin "sk_" with
# an underscore, so it looked covered and was not. A denylist of shapes fails
# closed only for the shapes someone remembered.
#
# It is now FIELD-based. The field list is read from providers.json's own
# key_env declarations, so a provider added there is redacted from the moment
# it is added rather than the moment someone remembers to add a pattern here.
# ELEVENLABS_API_KEY stays listed after V2 removed cloud voice: a key left in
# an existing .env is still a secret this process can read.
_EXTRA_SECRET_ENV = ("ELEVENLABS_API_KEY", "CDSS_ACCESS_TOKEN")

# Below this a value is not a credential — it is "", "0" or a test stub — and
# blanking it would eat ordinary words out of a diagnostic.
_MIN_SECRET_LEN = 8

# Shape backstop, still needed: the value pass cannot match what this process
# does not hold — a key quoted back partially masked, or one rotated upstream
# but not here.
_KEY_SHAPED_RE = re.compile(
    r'\b(?:sk[-_][A-Za-z0-9_*\-]{4,}'
    r'|xai-[A-Za-z0-9_*\-]{4,}'
    r'|AIza[A-Za-z0-9_*\-]{10,}'
    r'|AQ\.[A-Za-z0-9_*\-]{10,})', re.IGNORECASE)

# Provider error bodies quote the console URL of the account that failed — the
# xAI team URL is one of these. An account identifier is not something a
# diagnostic needs to carry onto an unauthenticated endpoint.
_URL_RE = re.compile(r'https?://\S+')


def _secret_values() -> list:
    """Every secret this process holds, by field, read live from the environment.

    Live rather than cached at import: a key rotated into the environment and
    the process reloaded must not leave the old value unredacted, and provider
    status is cached for five minutes anyway so the cost is nothing.
    """
    names = [(p.get("key_env") or "") for p in PROVIDERS.values()]
    names += list(_EXTRA_SECRET_ENV)
    values = {v for v in ((os.getenv(n) or "").strip() if n else "" for n in names)
              if len(v) >= _MIN_SECRET_LEN}
    # Longest first: where one secret contains another as a prefix, replacing
    # the shorter first would leave the tail of the longer one behind.
    return sorted(values, key=len, reverse=True)


def _redact(text: str) -> str:
    """Strip anything secret from a string bound for /status, a log or a caller."""
    out = text or ""
    for secret in _secret_values():
        out = out.replace(secret, "[redacted]")
    out = _KEY_SHAPED_RE.sub("[redacted]", out)
    return _URL_RE.sub("[url removed]", out)


def _auth_problem(provider_id: str) -> Optional[str]:
    """Ask the provider whether the key actually works. None when it does.

    A real authenticated call, not key presence: the failure this is here to
    catch is a well-formed key that is revoked, out of quota, or from the wrong
    account — exactly the class that key-presence checks report as healthy. Uses
    the models listing, the cheapest authenticated endpoint both providers offer.
    """
    adapter = (PROVIDERS.get(provider_id) or {}).get("adapter")
    try:
        if adapter == "anthropic":
            client = _anthropic_client(provider_id)
            client.with_options(timeout=10.0, max_retries=0).models.list(limit=1)
        else:
            client = (_local_client() if provider_id == LOCAL_PROVIDER
                      else _openai_client(provider_id))
            client.with_options(timeout=10.0, max_retries=0).models.list()
        return None
    except ProviderUnavailable as e:
        return _redact(str(e))
    except Exception as e:
        # Type and message only, with key-shaped substrings removed. Provider
        # errors quote the key back partially masked; that masking is theirs,
        # not ours, and this reaches an unauthenticated endpoint.
        return _redact(f"{type(e).__name__}: {str(e)[:200]}")


def provider_status(force: bool = False) -> dict:
    """Per-provider {available, detail} for /status.

    `detail` is empty when the provider is usable and names the specific problem
    when it is not — the voice_detail pattern from tts.py, for the same reason:
    a dead menu entry with no explanation cost this project weeks once already.
    """
    out = {}
    now = time.monotonic()
    local_only = llm_provider() == "local"
    for provider_id, provider in PROVIDERS.items():
        if local_only:
            # Local-only portal (owner, 2026-10-12): offline, a cloud provider
            # is off and is not checked over the network, even with a key left
            # set; the local provider is available when Ollama answers.
            if provider_id == LOCAL_PROVIDER:
                detail = (None if _ollama_tags(force=force) is not None
                          else f"Ollama is not answering at {_ollama_native_url('')}")
            else:
                detail = "off in local mode (CDSS_LLM_PROVIDER=local): no cloud call is made"
            out[provider_id] = {"label": provider.get("label", provider_id),
                                "available": detail is None, "detail": detail or ""}
            continue
        with _status_lock:
            cached = _status_cache.get(provider_id)
            fresh = cached and not force and (now - cached[0]) < _STATUS_TTL_S
        if fresh:
            detail = cached[1]
        else:
            detail = config_problem(provider_id)
            if detail is None:
                detail = _auth_problem(provider_id)
            with _status_lock:
                _status_cache[provider_id] = (now, detail)
        out[provider_id] = {
            "label": provider.get("label", provider_id),
            "available": detail is None,
            "detail": detail or "",
        }
    return out


_OLLAMA_TAGS_TIMEOUT_S = 2.0
_ollama_cache: dict = {}


def _ollama_tags(force: bool = False) -> Optional[set]:
    """The model tags Ollama reports installed ("name" and "name:latest" both),
    or None when Ollama does not answer. Cached like provider_status, with a
    short timeout, so a host without Ollama costs one quick failed call per TTL."""
    import urllib.request
    now = time.monotonic()
    with _status_lock:
        cached = _ollama_cache.get("tags")
        if cached and not force and (now - cached[0]) < _STATUS_TTL_S:
            return cached[1]
    try:
        with urllib.request.urlopen(_ollama_native_url("/api/tags"), timeout=_OLLAMA_TAGS_TIMEOUT_S) as r:
            names = {m.get("name", "") for m in json.load(r).get("models", [])}
        tags = names | {n[:-len(":latest")] for n in names if n.endswith(":latest")}
    except Exception:
        tags = None
    with _status_lock:
        _ollama_cache["tags"] = (now, tags)
    return tags


def on_device_validator_model() -> str:
    """The validator an on-device pick gets (D7's rule), for the picker."""
    first = next((m for m, s in MODELS.items() if s.on_device), LOCAL_DEFAULT_MODEL)
    return validator_model(first)


def available_models(force: bool = False) -> list:
    """Menu contents: every model whose provider authenticates, in config order.

    A provider with no key or a dead key contributes nothing here, so an
    unusable model can never be selected in the first place.
    """
    if llm_provider() == "local":
        # Local-only portal: exactly the on-device entries Ollama has; no cloud.
        tags = _ollama_tags(force=force) or set()
        return [{"id": spec.id, "label": spec.label, "provider": spec.provider,
                 "provider_label": PROVIDERS.get(spec.provider, {}).get("label", spec.provider)}
                for spec in MODELS.values()
                if spec.on_device and not spec.bench_only and spec.id in tags]
    status = provider_status(force=force)
    on_device = [s for s in MODELS.values() if s.on_device]
    tags = (_ollama_tags(force=force) or set()) if on_device else set()
    return [
        {"id": spec.id, "label": spec.label,
         "provider": spec.provider,
         "provider_label": status.get(spec.provider, {}).get("label", spec.provider)}
        for spec in MODELS.values()
        if not spec.bench_only
        and (spec.id in tags if spec.on_device else status.get(spec.provider, {}).get("available"))
    ]


def resolve_model(requested: Optional[str]) -> str:
    """The model to actually use for a request.

    An unknown or unconfigured model falls back to the default rather than
    failing the query: the medic asked a clinical question, not for a particular
    model, and the answer is labelled with what actually served it.

    With CDSS_LLM_PROVIDER=local the on-device model answers whatever was
    requested: the operator chose local, and a cloud model picked from a menu
    cached before the link dropped would fail every query.

    A bench-only model named in a request is not honoured either: the default
    answers, and the answer is labelled with it.
    """
    if llm_provider() == "local":
        # C2: an on-device model picked from the menu is honoured offline too.
        if requested and requested in MODELS and MODELS[requested].on_device \
                and not MODELS[requested].bench_only:
            return requested
        return local_model_spec().id
    if requested and requested in MODELS and not MODELS[requested].bench_only:
        return requested
    return default_model()


# ─────────────────────────────────────────────────────────────────────────────
# ADAPTERS
# ─────────────────────────────────────────────────────────────────────────────

_clients: dict = {}
_client_lock = threading.Lock()


def _openai_client(provider_id: str):
    with _client_lock:
        if provider_id in _clients:
            return _clients[provider_id]
    try:
        from openai import OpenAI
    except ImportError:
        raise ProviderUnavailable(
            "the openai package is not installed — see requirements-server.txt")
    problem = config_problem(provider_id)
    if problem:
        raise ProviderUnavailable(problem)
    kwargs = {"api_key": _api_key(provider_id) or "not-required"}
    base_url = _base_url(provider_id)
    if base_url:
        kwargs["base_url"] = base_url
    client = OpenAI(**kwargs)
    with _client_lock:
        _clients[provider_id] = client
    return client


def _local_client():
    """The on-device endpoint's client. Keyless; no config check to fail.

    Separate from _openai_client("local") because it must exist whether or not
    the `local` provider is configured for the menu — the hybrid fallback
    reaches it while CDSS_LLM_PROVIDER is openai.
    """
    url = local_base_url()
    key = ("__local__", url)
    with _client_lock:
        if key in _clients:
            return _clients[key]
    try:
        from openai import OpenAI
    except ImportError:
        raise ProviderUnavailable(
            "the openai package is not installed — see requirements-server.txt")
    client = OpenAI(api_key=_api_key(LOCAL_PROVIDER) or "not-required", base_url=url)
    with _client_lock:
        _clients[key] = client
    return client


def _anthropic_client(provider_id: str):
    with _client_lock:
        if provider_id in _clients:
            return _clients[provider_id]
    try:
        import anthropic
    except ImportError:
        raise ProviderUnavailable(
            "the anthropic package is not installed — see requirements-server.txt")
    problem = config_problem(provider_id)
    if problem:
        raise ProviderUnavailable(problem)
    kwargs = {"api_key": _api_key(provider_id)}
    base_url = _base_url(provider_id)
    if base_url:
        kwargs["base_url"] = base_url
    client = anthropic.Anthropic(**kwargs)
    with _client_lock:
        _clients[provider_id] = client
    return client


# Whether the most recent chat() in this context stopped at its token limit:
# True, False, or None when the provider did not say or no call has been made.
# A context variable, not a return value, so chat() still returns the text and
# every caller and stand-in that treats it as a string keeps working — the eval
# harness wraps chat() and passes its result straight through. A ContextVar
# rather than a global so two requests in two threads cannot read each other's.
_TRUNCATED = contextvars.ContextVar("edgecdss_chat_truncated", default=None)


# Which provider and model actually served the last chat() in this context —
# (provider, model_id), or None. Same ContextVar reasoning as _TRUNCATED: chat()
# keeps returning plain text, and a caller that needs the provenance reads it
# straight after the call.
_SERVED = contextvars.ContextVar("edgecdss_chat_served", default=None)

# The model the provider's reply named for the last chat() in this context,
# often a dated snapshot of the id that was sent ("gpt-4o-mini-2024-07-18"), or
# None when the reply named none or no call completed. Same ContextVar reasoning.
_RETURNED = contextvars.ContextVar("edgecdss_chat_returned", default=None)

# The last chat()'s fallback, if it fell back: what was requested, what served,
# why, and after how long. None otherwise. Same ContextVar reasoning.
_FALLBACK = contextvars.ContextVar("edgecdss_chat_fallback", default=None)


# V1: what the last chat() in this context said about its own timing —
# {"eval_s": seconds the model spent generating, "first_token_source"} — or
# None. Ollama's non-streamed reply carries eval_duration, so the first token
# is the reply's arrival less that, with no change to the request (owner,
# 2026-10-25: no behaviour change). A cloud reply says nothing: None.
_TIMING = contextvars.ContextVar("edgecdss_chat_timing", default=None)


# The cloud bound for chat() calls made inside cloud_timeout_for(); None is
# CDSS_LLM_CLOUD_TIMEOUT. A ContextVar rather than a chat() argument so the
# many stand-ins for chat() in the suite keep their signature.
_TIMEOUT = contextvars.ContextVar("edgecdss_chat_timeout", default=None)


@contextlib.contextmanager
def cloud_timeout_for(seconds: float):
    """Bound the cloud calls made inside the block at `seconds`."""
    token = _TIMEOUT.set(seconds)
    try:
        yield
    finally:
        _TIMEOUT.reset(token)


def last_chat_fallback() -> Optional[dict]:
    """{"requested", "served", "error", "timeout_s"} if the last chat() here fell
    back to the local model, else None. Read it straight after the call."""
    return _FALLBACK.get()


def last_chat_served() -> Optional[tuple]:
    """(provider, model_id) of the last chat() here, or None if none completed.

    provider is the registry id ("openai", "anthropic", "local"), or
    "local-fallback" when a cloud call could not connect and the local model
    answered instead. Read it immediately after the call it describes; the next
    chat() overwrites it.
    """
    return _SERVED.get()


def reset_served() -> None:
    """Forget which provider served the last call, before one that may not run."""
    _SERVED.set(None)
    _FALLBACK.set(None)
    _RETURNED.set(None)
    _TIMING.set(None)


def last_chat_timing() -> Optional[dict]:
    """{"eval_s", "first_token_source"} for the last chat() here, or None.
    Read it immediately after the call; the next chat() overwrites it."""
    return _TIMING.get()


def last_chat_returned_model() -> Optional[str]:
    """The model the provider's reply named for the last chat() here, or None.

    Beside last_chat_served(), which gives the id that was sent: the reply's
    name is often a dated snapshot of it. Read it immediately after the call.
    """
    return _RETURNED.get()


def last_chat_truncated() -> Optional[bool]:
    """Did the last chat() here stop because it ran out of tokens?

    A truncated answer is served silently otherwise: the text simply ends, and
    whatever the format put last — DON'T, EVAC, TLDR, SOURCE, the
    disclaimer — is not there. Read it immediately after the call it describes;
    the next chat() overwrites it.
    """
    return _TRUNCATED.get()


def reset_truncation() -> None:
    """Forget the last call. For callers that read last_chat_truncated() after
    a chat() that may be a stand-in, so a real call's answer cannot leak into
    a later one that never reported."""
    _TRUNCATED.set(None)


def _reset_clients():
    """Drop cached clients so a changed key or base_url is picked up. Tests only."""
    with _client_lock:
        _clients.clear()
    # A local model registered by an earlier test's CDSS_LLM_MODEL.
    for mid in [m for m, spec in MODELS.items()
                if spec.provider == LOCAL_PROVIDER and m not in _CONFIGURED_MODELS]:
        del MODELS[mid]


def _chat_openai_compat(spec: ModelSpec, system: str, messages: list,
                        temperature: float, max_tokens: int,
                        timeout: Optional[float] = None) -> str:
    client = (_local_client() if spec.provider == LOCAL_PROVIDER
              else _openai_client(spec.provider))
    if timeout is not None:
        client = client.with_options(timeout=timeout, max_retries=0)
    wire = ([{"role": "system", "content": system}] if system else []) + list(messages)
    kwargs = {"model": spec.id, "messages": wire,
              "max_tokens": max_tokens + spec.reserve_tokens}
    if spec.supports_temperature:
        kwargs["temperature"] = temperature
    result = client.chat.completions.create(**kwargs)
    choice = result.choices[0]
    finish = getattr(choice, "finish_reason", None)
    _TRUNCATED.set(None if finish is None else finish == "length")
    _RETURNED.set(getattr(result, "model", None))
    return (choice.message.content or "").strip()


def _ollama_native_url(path: str) -> str:
    """local_base_url() names the OpenAI-compatible root (…/v1); the native API
    is beside it."""
    root = local_base_url().rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return root + path


def _chat_local_native(spec: ModelSpec, system: str, messages: list,
                       temperature: float, max_tokens: int,
                       timeout: Optional[float] = None) -> str:
    """A22: the on-device model through Ollama's native /api/chat, which takes
    options the OpenAI-compatible endpoint does not: num_ctx on every call, and
    "truncate": false so an oversized prompt is an error, never a silent cut."""
    import urllib.error
    import urllib.request
    num_ctx = local_num_ctx()
    wire = ([{"role": "system", "content": system}] if system else []) + list(messages)
    body = {"model": spec.id, "messages": wire, "stream": False, "truncate": False,
            "options": {"num_ctx": num_ctx, "temperature": temperature,
                        "num_predict": max_tokens + spec.reserve_tokens}}
    req = urllib.request.Request(_ollama_native_url("/api/chat"), data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout or 600) as resp:
            result = json.load(resp)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        if "exceed_context_size_error" in detail or "exceeds the available context" in detail:
            n = re.search(r'n_prompt_tokens\\?"?:\s*(\d+)', detail)
            raise PromptExceedsContext(
                f"local/{spec.id}: the prompt ({n.group(1) + ' tokens' if n else 'its size'}) "
                f"exceeds the context it was given (num_ctx {num_ctx}); refused, not cut"
            ) from None
        raise ProviderUnavailable(f"local/{spec.id}: HTTP {e.code}: {_redact(detail)[:200]}") from None
    _TRUNCATED.set(result.get("done_reason") == "length" if result.get("done") else None)
    _RETURNED.set(result.get("model"))
    eval_ns = result.get("eval_duration")
    _TIMING.set({"eval_s": eval_ns / 1e9 if isinstance(eval_ns, (int, float)) else None,
                 "first_token_source": ("ollama_eval_duration"
                                        if isinstance(eval_ns, (int, float)) else None)})
    return ((result.get("message") or {}).get("content") or "").strip()


@lru_cache(maxsize=1)
def _anthropic_accepts_temperature() -> bool:
    """Whether the INSTALLED anthropic SDK still takes a temperature.

    Two independent things decide whether temperature is sent, and conflating
    them is what broke the menu: models[].supports_temperature says whether the
    MODEL accepts it, and this says whether the SDK exposes it at all.

    anthropic 1.0.0 removed `temperature` from Messages.create and the method
    takes no **kwargs, so passing it raises TypeError before any request is
    made. Measured on the deployed venv 2026-08-22: claude-haiku-4-5, whose
    config says supports_temperature: true, failed every call with
    "Messages.create() got an unexpected keyword argument 'temperature'" while
    claude-sonnet-5 worked — because its config already said false.

    Inspected rather than version-compared: a version table is another thing to
    keep in step with reality, and the signature IS the reality. Fails toward
    dropping the parameter, which costs default sampling; the other direction
    costs every query.
    """
    try:
        import inspect
        import anthropic
        sig = inspect.signature(anthropic.Anthropic(api_key="probe").messages.create)
        if any(prm.kind is inspect.Parameter.VAR_KEYWORD
               for prm in sig.parameters.values()):
            return True
        return "temperature" in sig.parameters
    except Exception:
        return False


def _chat_anthropic(spec: ModelSpec, system: str, messages: list,
                    temperature: float, max_tokens: int,
                    timeout: Optional[float] = None) -> str:
    client = _anthropic_client(spec.provider)
    if timeout is not None:
        client = client.with_options(timeout=timeout, max_retries=0)
    kwargs = {"model": spec.id, "messages": list(messages),
              "max_tokens": max_tokens + spec.reserve_tokens}
    if system:
        kwargs["system"] = system
    # Both must agree: the model accepts it AND the installed SDK exposes it.
    if spec.supports_temperature and _anthropic_accepts_temperature():
        kwargs["temperature"] = temperature
    if spec.effort:
        kwargs["output_config"] = {"effort": spec.effort}
    result = client.messages.create(**kwargs)
    stop = getattr(result, "stop_reason", None)
    _TRUNCATED.set(None if stop is None else stop == "max_tokens")
    _RETURNED.set(getattr(result, "model", None))
    # content is a list of blocks — thinking blocks come first on models that
    # think, and only text blocks carry the answer.
    return "".join(b.text for b in result.content if getattr(b, "type", "") == "text").strip()


_ADAPTERS = {
    "openai_compat": _chat_openai_compat,
    "anthropic": _chat_anthropic,
}


def chat(system: str, messages: list, *, model: str,
         temperature: float = 0.2, max_tokens: int = 700) -> str:
    """One chat completion. `system` is separate from `messages` on purpose.

    Claude takes the system prompt as a top-level parameter and the OpenAI wire
    format takes it as messages[0]; keeping them separate at this boundary means
    neither call site has to know which. `messages` carries user/assistant turns
    only.

    `temperature` is a request, not a guarantee: models that reject sampling
    parameters (Claude Opus 5, Sonnet 5) drop it. See models[].supports_temperature.

    A cloud call is bounded by CDSS_LLM_CLOUD_TIMEOUT before the local
    fallback, or by the bound set with cloud_timeout_for(); the pipeline sets
    generator_timeout_s() around the generator call, so a model the medic
    selected is waited for.
    """
    _TRUNCATED.set(None)
    _SERVED.set(None)
    _FALLBACK.set(None)
    _RETURNED.set(None)
    _TIMING.set(None)
    spec = MODELS.get(model)
    if spec is None:
        raise ProviderUnavailable(f"unknown model {model!r}")
    adapter = _ADAPTERS.get(PROVIDERS[spec.provider].get("adapter", "openai_compat"))
    if adapter is None:
        raise ProviderUnavailable(
            f"provider {spec.provider!r} names an unknown adapter")
    if spec.provider == LOCAL_PROVIDER:
        adapter = _chat_local_native          # A22: num_ctx, never a silent cut
    if spec.provider == LOCAL_PROVIDER or llm_provider() != "openai":
        text = adapter(spec, system, messages, temperature, max_tokens)
        _SERVED.set((spec.provider, spec.id))
        return text

    # A cloud model: bounded, and retried on the local model if unreachable.
    # max_retries=0 because the SDK's own retries would triple the wait before
    # the medic gets any answer at all.
    timeout = _TIMEOUT.get()
    if timeout is None:
        timeout = cloud_timeout_s()
    try:
        text = adapter(spec, system, messages, temperature, max_tokens,
                       timeout=timeout)
    except Exception as cloud_error:
        if not is_connectivity_error(cloud_error):
            raise
        local = local_model_spec(fallback_model_id())
        print(f"🛰️  {spec.provider}/{spec.id} unreachable "
              f"({type(cloud_error).__name__} after {timeout:g} s) — retrying on local/{local.id}")
        _TRUNCATED.set(None)
        try:
            text = _chat_local_native(local, system, messages, temperature, max_tokens)
        except PromptExceedsContext:
            raise                             # A22: loud, as itself
        except Exception as local_error:
            raise ProviderUnavailable(
                f"{spec.provider} unreachable ({type(cloud_error).__name__}) and the "
                f"local fallback failed ({type(local_error).__name__}: "
                f"{_redact(str(local_error))[:160]})") from local_error
        _SERVED.set((FALLBACK_PROVIDER, local.id))
        _FALLBACK.set({"requested": f"{spec.provider}/{spec.id}",
                       "served": f"{LOCAL_PROVIDER}/{local.id}",
                       "error": type(cloud_error).__name__, "timeout_s": timeout})
        return text
    _SERVED.set((spec.provider, spec.id))
    return text

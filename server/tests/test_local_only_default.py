"""GitHub clean-up, item 3.10: the repository default is local-only.

Owner, 2026-12-11: the default becomes local-only now, in the code's default and
in every document a new user follows. The website says "no cloud calls", and the
owner's rule is no API accounts. Cloud providers stay, as an option a deployment
names (CDSS_LLM_PROVIDER=openai); v6 retires that code.

The rest of the suite tests the cloud path with CDSS_LLM_PROVIDER=openai set
(tests/conftest.py). These tests clear it, so they read the real default.

    cd server && ./run_unit_tests.sh
"""
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("OPENAI_API_KEY", "test-offline")

import providers  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def unset(monkeypatch):
    for name in ("CDSS_LLM_PROVIDER", "CDSS_LLM_MODEL", "CDSS_DEFAULT_MODEL",
                 "CDSS_VALIDATOR_MODEL"):
        monkeypatch.delenv(name, raising=False)


# ── the code's default ──────────────────────────────────────────────────────

def test_with_nothing_set_the_provider_is_local(unset):
    assert providers.llm_provider() == "local"


def test_with_nothing_set_both_models_are_on_the_device(unset):
    assert providers.default_model() == providers.LOCAL_DEFAULT_MODEL == "qwen2.5:3b"
    assert providers.validator_model() == "qwen2.5:3b"
    assert providers.MODELS[providers.default_model()].provider == "local"


def test_a_typo_falls_back_to_local_not_to_the_cloud(unset, monkeypatch):
    monkeypatch.setenv("CDSS_LLM_PROVIDER", "ollama")
    assert providers.llm_provider() == "local"


def test_the_cloud_is_still_there_when_named(unset, monkeypatch):
    monkeypatch.setenv("CDSS_LLM_PROVIDER", "openai")
    assert providers.llm_provider() == "openai"
    assert providers.default_model() == "gpt-4o-mini"


# ── the documents a new user follows ────────────────────────────────────────

ENV_EXAMPLE = (ROOT / ".env.example").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
GUIDE = (ROOT / "START-HERE" / "FIRST_TIME_GUIDE.md").read_text(encoding="utf-8")
REFERENCE = (ROOT / "docs" / "REFERENCE.md").read_text(encoding="utf-8")
SETUP = (ROOT / "jetson_cdss_setup_v2.sh").read_text(encoding="utf-8")
CLOUD_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "XAI_API_KEY")


def test_the_env_template_sets_local_first_and_leaves_cloud_keys_commented():
    lines = ENV_EXAMPLE.splitlines()
    local = lines.index("CDSS_LLM_PROVIDER=local")
    for key in CLOUD_KEYS:
        assert f"\n{key}=" not in "\n" + ENV_EXAMPLE, f"{key} is set, not commented"
        at = next(i for i, line in enumerate(lines) if line.startswith(f"# {key}="))
        assert at > local, key


def test_the_readme_setup_needs_no_api_key():
    run_your_own = README[README.index("**Run your own server**"):README.index("**Test it:**")]
    assert "OPENAI_API_KEY" not in run_your_own
    assert "ollama pull qwen2.5:3b" in run_your_own


def test_the_readme_model_section_leads_with_the_device():
    section = README[README.index("## Choosing a model"):README.index("## Validation status")]
    assert section.index("qwen2.5:3b") < section.index("gpt-4o-mini")
    assert section.index("ANTHROPIC_API_KEY") > section.index("CDSS_LLM_PROVIDER=local")
    assert "openai (default)" not in README


def test_the_first_time_guide_asks_for_no_api_key():
    assert "add OPENAI_API_KEY" not in GUIDE
    assert "**Getting an OpenAI API key:**" not in GUIDE
    assert "ollama pull qwen2.5:3b" in GUIDE


def test_the_reference_names_offline_as_the_default():
    rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| \*\*(\w+)\*\* \| ([^|]*) \|", REFERENCE, re.M)}
    assert "unset (the default)" in rows["Offline"]
    assert "unset" not in rows["Cloud"]


def test_the_jetson_setup_script_asks_for_no_api_key():
    for key in CLOUD_KEYS:
        assert not re.search(rf"^{key}=", SETUP, re.M), key
    assert "real OPENAI_API_KEY" not in SETUP
    assert re.search(r"^CDSS_LLM_PROVIDER=local$", SETUP, re.M)

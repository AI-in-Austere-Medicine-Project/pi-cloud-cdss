"""Session rules (owner, 2026-12-22): CLAUDE.md is short, and .claude/settings.json sets the model and the guards."""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_claude_md_is_the_short_rules():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# Rules for every session") and len(text.splitlines()) <= 40
    assert "Signing is the owner" in text and "~/report.txt" in text


def test_settings_set_the_model_and_the_guards():
    s = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert s["model"] == "sonnet"
    assert any(".env" in r and r.startswith("Read(") for r in s["permissions"]["deny"])
    ask = " ".join(s["permissions"]["ask"])
    assert "gh release" in ask and "--force" in ask and "-f" in ask


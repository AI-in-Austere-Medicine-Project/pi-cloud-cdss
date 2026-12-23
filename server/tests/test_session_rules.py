"""Session rules (owner, 2026-12-22): CLAUDE.md is short, and .claude/settings.json sets the model and the guards."""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_claude_md_is_the_short_rules():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("# Rules for every session") and len(text.splitlines()) <= 50
    assert "Signing is the owner" in text and "~/report.txt" in text


def test_claude_md_has_the_added_rules():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for line in (
        "Serve a missing, unsigned or uncited value. It holds.",
        "Leave signed content changed but unsigned. If a job needs that, stop and ask.",
        "The dose check stays indication-specific.",
        "Wording and format changes must not change what is decided, held or dosed.",
        "An answer that moves between held and served is quoted in the report for the owner to approve.",
        "Test servers run on their own port, never the live service.",
        "If a model, key or file is missing, record it and stop that part. Never substitute.",
        "Replay output always goes in ~/edgecdss-replays/<job>/, with absolute paths. It can hold WMS text.",
        "Replay output never goes in a worktree, the main checkout, /tmp or a shared folder.",
        "Say anything you found that was not asked for.",
    ):
        assert "- " + line in text, line
    assert "docs/V6_BETA_FINDINGS.md, on the v6 branch" in text, "where findings go"


def test_claude_md_has_the_added_rules():
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for line in (
        "Serve a missing, unsigned or uncited value. It holds.",
        "Leave signed content changed but unsigned. If a job needs that, stop and ask.",
        "The dose check stays indication-specific.",
        "Wording and format changes must not change what is decided, held or dosed.",
        "An answer that moves between held and served is quoted in the report for the owner to approve.",
        "Test servers run on their own port, never the live service.",
        "If a model, key or file is missing, record it and stop that part. Never substitute.",
        "Replay output always goes in ~/edgecdss-replays/<job>/, with absolute paths. It can hold WMS text.",
        "Replay output never goes in a worktree, the main checkout, /tmp or a shared folder.",
        "Say anything you found that was not asked for.",
    ):
        assert "- " + line in text, line
    assert "docs/V6_BETA_FINDINGS.md, on the v6 branch" in text, "where findings go"


def test_settings_set_the_model_and_the_guards():
    s = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert s["model"] == "sonnet"
    deny = s["permissions"]["deny"]
    # .env files are denied at any depth, but .env.example stays readable.
    for name in (".env", ".env.local", ".env.production", ".env.bak"):
        assert f"Read(./{name})" in deny and f"Read(./**/{name})" in deny, name
    assert "Read(~/env-with-keys*)" in deny
    assert not any(r.rstrip(")").endswith((".env.*", ".env*", ".env.example")) for r in deny)
    ask = " ".join(s["permissions"]["ask"])
    assert "gh release" in ask and "--force" in ask and "-f" in ask


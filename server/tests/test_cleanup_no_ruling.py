"""GitHub clean-up, items 3.2-3.5 and 3.7: EdgeCDSS clean-up that needs no ruling.

Owner, 2026-12-10: "Items 3.2 to 3.5 and 3.7: the EdgeCDSS clean-up that
needs no ruling." Each test reads the file the item names, so the old text
cannot come back unnoticed.

    cd server && ./run_unit_tests.sh
"""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "server"


# 3.2: the app is EdgeCDSS, and it runs offline. "Cloud" was the old name.

def test_the_app_is_named_edgecdss_not_cdss_cloud():
    main = (SERVER / "main.py").read_text(encoding="utf-8")
    assert "Cloud API" not in main
    assert 'FastAPI(title="EdgeCDSS API", version=__version__)' in main
    assert '{"message": "EdgeCDSS API", "status": "running"' in main


# 3.3: the Jetson setup script writes the ChromaDB path under $APP_DIR.

SETUP = ROOT / "jetson_cdss_setup_v2.sh"


def test_the_jetson_setup_script_names_no_home_directory():
    assert "/home/" not in SETUP.read_text(encoding="utf-8")


def test_the_jetson_setup_script_writes_chromadb_under_app_dir(tmp_path):
    """Run the script's own .env block with APP_DIR set to a scratch folder."""
    text = SETUP.read_text(encoding="utf-8")
    block = re.search(r'^\s*cat > "\$APP_DIR/server/\.env" <<.*?^ENV$', text, re.M | re.S)
    assert block, "the .env block is missing from the setup script"
    (tmp_path / "server").mkdir()
    subprocess.run(["bash", "-c", block.group(0)], check=True,
                   env={"APP_DIR": str(tmp_path), "PATH": os.environ["PATH"]})
    env = (tmp_path / "server" / ".env").read_text(encoding="utf-8")
    assert f"CHROMADB_PATH={tmp_path}/server/cache/chromadb\n" in env


# 3.4: the two tools take the cdss-eval folder from CDSS_EVAL_DIR.

TOOLS = {
    "latency_run": SERVER / "tools" / "latency_run.py",
    "build_distill_dataset": ROOT / "tools" / "build_distill_dataset.py",
}


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_the_tool_names_no_home_directory(name):
    assert "/home/andrew" not in TOOLS[name].read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_the_tool_reads_the_eval_folder_from_the_environment(name, tmp_path, monkeypatch):
    monkeypatch.setenv("CDSS_EVAL_DIR", str(tmp_path))
    spec = importlib.util.spec_from_file_location(f"_cleanup_{name}", TOOLS[name])
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.SCENARIOS_30 == tmp_path / "runs/run-tests-mm3-20260925/scenarios-30.jsonl"


# 3.5: the SW3 record is a finished item record, so it lives with the others.

SW3 = "SWEEP_PR3_PARSER_2026-10-30.md"


def test_the_sw3_record_is_archived_with_the_other_item_records():
    assert not (ROOT / "docs" / SW3).exists()
    assert (ROOT / "docs" / "archive" / "items" / SW3).exists()


def test_every_link_to_the_sw3_record_resolves():
    reference = (ROOT / "docs" / "REFERENCE.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)]*" + re.escape(SW3) + r")\)", reference)
    assert links, "REFERENCE.md no longer links the SW3 record"
    for link in links:
        assert (ROOT / "docs" / link).exists(), link
    archive = (ROOT / "docs" / "archive" / "README.md").read_text(encoding="utf-8")
    assert f"[SW3](items/{SW3})" in archive


# 3.7: the website and the README state the same test count, and it is true.
# They read 4,000+ and 4,100+; the suite collects 4,491.

def _stated_counts():
    site = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    return (re.findall(r"([\d,]+)\+ tests", site),
            re.findall(r"([\d,]+)\+ (?:offline )?tests", readme))


def test_the_website_and_readme_state_one_test_count():
    # The site's only count was on the v5.1 card, removed 2026-12-22 (owner). The site may state none; if it
    # does, it matches the README.
    site, readme = _stated_counts()
    assert readme
    assert not site or set(site) == set(readme), (site, readme)
    assert len(set(readme)) == 1


@pytest.mark.skipif(os.environ.get("CDSS_SKIP_COLLECT_COUNT") == "1",
                    reason="nested collection switched off")
def test_the_stated_test_count_is_true():
    """The stated count may not exceed the suite.

    Only a floor: an upper bound would fail every PR that adds tests past the next hundred.
    Checked when written (2026-12-11): 4,491 collected, stated 4,400+.
    """
    _, readme = _stated_counts()
    stated = int(readme[0].replace(",", ""))
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "."],
        cwd=SERVER, capture_output=True, text=True,
        env={**os.environ, "CDSS_SKIP_COLLECT_COUNT": "1"}).stdout
    collected = int(re.search(r"(\d+) tests? collected", out).group(1))
    assert stated <= collected, (stated, collected)

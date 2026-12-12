"""Make the application modules importable from tests/.

The suite used to sit beside the code it tests, so `import openai_client`
worked because pytest puts a test file's own directory on sys.path. The tests
moved into their own directory on 2026-08-26; this puts server/ back on the
path so that import means the same thing it always did.

A shim rather than a package: adding __init__.py would make the tests an
importable package and change how pytest resolves rootdir and conftest, which
is a behaviour change to the test runner in a commit that is supposed to be a
move. This is the smaller thing that does the same job.
"""
import pathlib
import sys

SERVER = pathlib.Path(__file__).resolve().parent.parent
TOOLS = SERVER / "tools"

# tools/ too: test_set_contract.py imports the signing tool as a module, and
# the tools are run as `python3 tools/set_contract.py`, which puts tools/ on
# the path the same way. Both directories, so an import here means what it
# means at the command line.
for path in (SERVER, TOOLS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

# The v5.1 portal is offline by default while v6 is built (owner, 2026-12-12).
# The suite tests the v5.1 code, which is kept, so it runs with the portal on;
# tests/test_v51_portal_offline.py unsets this to test the default.
import os as _os
_os.environ.setdefault("CDSS_V51_PORTAL", "on")


# ── the concentration kit the suite runs against ────────────────────────────
# drug_concentrations.json is deployment state: gitignored, and signed for
# whatever is in THIS box's bag. The suite used to read it, so it passed on a
# deployed device and failed on a clean checkout (no file: no vials, 19
# failures and 24 errors), and would have started failing on the device the
# day the kit changed. Tests are not allowed to depend on which machine they
# run on, so they run against a pinned kit instead: the committed example
# file, with exactly the presentations below signed.
#
# Only the suite sees this. drug_concentrations.CONFIG is left pointing at the
# live file, so nothing here can be written to it or read by a server, and the
# live kit is still checked on the device by
# test_the_live_kit_on_this_device_is_signed_properly.
import json as _json
import tempfile as _tempfile

TEST_KIT_SIGNED = {
    ("ketamine", "500 mg / 10 mL vial"),
    ("succinylcholine", "100 mg / 2 mL ampoule"),
    ("rocuronium", "100 mg / 10 mL vial"),
    ("lorazepam", "4 mg / 2 mL ampoule"),
    ("tranexamic acid", "1000 mg / 10 mL ampoule"),
    ("naloxone", "0.4 mg / 1 mL ampoule"),
}


def _install_test_kit():
    import drug_concentrations as dcn

    kit = _json.loads((SERVER / "drug_concentrations.example.json").read_text())
    kit["kit_id"] = "test-kit"
    signed = set()
    for entry in kit["entries"]:
        for pres in entry["presentations"]:
            key = (entry["generic_name"], pres["label_text"])
            if key in TEST_KIT_SIGNED:
                pres.update(signoff=True, reviewed_by="clinician",
                            review_date="2026-08-25")
                signed.add(key)
    missing = TEST_KIT_SIGNED - signed
    if missing:
        raise RuntimeError(f"the test kit signs presentations the example file "
                           f"no longer declares: {sorted(missing)}")

    live = dcn.CONFIG
    with _tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "drug_concentrations.test.json"
        path.write_text(_json.dumps(kit))
        dcn.CONFIG = path
        try:
            dcn.ENTRIES, dcn.REJECTIONS, dcn._RAW = dcn._load()
        finally:
            dcn.CONFIG = live


_install_test_kit()


# C2: the menu asks Ollama which on-device models are installed. The offline
# suite never touches the network: here Ollama is absent unless a test says
# otherwise (test_c2_on_device_picker.py's `ollama` fixture).
import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_ollama(monkeypatch):
    import providers
    monkeypatch.setattr(providers, "_ollama_tags", lambda force=False: None)


# ── Pocket's private files ──────────────────────────────────────────────────
# The owner token, the contributor password file and the recorded clips live in
# ~/pocket-web on the device, outside the repo. No test may read or write them
# (2026-11-17: a test that cleared POCKET_OWNER_CLIPS for the rest of the run let
# the suite move the owner's real clips). Every test gets its own; a test that
# needs the defaults deletes the variable with monkeypatch, which restores it.
@_pytest.fixture(autouse=True)
def _private_pocket_files(tmp_path_factory, monkeypatch):
    d = tmp_path_factory.mktemp("pocket-web")
    monkeypatch.setenv("POCKET_OWNER_CLIPS", str(d / "owner-clips"))
    monkeypatch.setenv("POCKET_CONTRIBUTORS_FILE", str(d / "contributors.json"))
    monkeypatch.setenv("POCKET_OWNER_TOKEN_FILE", str(d / "owner-token"))


# ── the cloud path's tests name the cloud ───────────────────────────────────
# Clean-up 3.10 (owner, 2026-12-11): with CDSS_LLM_PROVIDER unset the server is
# local-only. The suite's cloud-path tests were written when unset meant the
# cloud, so every test starts with the cloud named. A test of the local path sets
# CDSS_LLM_PROVIDER=local itself; test_local_only_default.py clears it to read
# the real default.
import pytest as _pytest


@_pytest.fixture(autouse=True)
def _cloud_provider_named(monkeypatch):
    monkeypatch.setenv("CDSS_LLM_PROVIDER", "openai")

"""The Pocket pin and the portal's accepted interface version must agree (owner, 2026-12-13).

pocket_web.portal() refuses a pinned Pocket whose pocket_portal.API_VERSION is not POCKET_API, so a pin bump
to a Pocket with a new interface (API 4, Pocket #91) that forgets POCKET_API leaves /pocket unavailable. These
tests fail on that bump instead:
- always: the interface version the pin records (pocket_pin.json "portal_api") is the one this portal accepts;
- with the pinned checkout present: the pinned Pocket's own pocket_portal.py declares that version, read from its
  source at the pinned commit (not imported, so a stale import cannot hide it).
"""
import json
import pathlib
import re
import subprocess

import pytest

pytest.importorskip("fastapi", reason="fastapi is not installed")

import pocket_web as pw  # noqa: E402

SERVER = pathlib.Path(__file__).resolve().parents[1]
PIN = json.loads((SERVER / "pocket_pin.json").read_text())
CHECKOUT = pw.checkout_dir()
_API = re.compile(r"^API_VERSION\s*=\s*(\d+)", re.M)


def test_the_pin_records_the_interface_version_this_portal_accepts():
    assert isinstance(PIN.get("portal_api"), int), "pocket_pin.json must record the pinned Pocket's portal_api"
    assert PIN["portal_api"] == pw.POCKET_API, (
        f"pocket_pin.json pins a Pocket with portal API {PIN['portal_api']}, "
        f"but pocket_web accepts {pw.POCKET_API}: change POCKET_API in the same PR")


@pytest.mark.skipif(not (CHECKOUT / ".git").exists(), reason="the pinned Pocket checkout is not installed")
def test_the_pinned_pockets_own_source_declares_that_version():
    src = subprocess.run(["git", "-C", str(CHECKOUT), "show", f"{PIN['commit']}:pocket_portal.py"],
                         capture_output=True, text=True, check=True).stdout
    found = _API.search(src)
    assert found, "the pinned Pocket's pocket_portal.py declares no API_VERSION"
    assert int(found.group(1)) == PIN["portal_api"] == pw.POCKET_API


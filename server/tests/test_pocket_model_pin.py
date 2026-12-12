"""/pocket hears with the model Pocket adopted (Pocket #47, adoption 3/5, owner 2026-12-01).
The pin's vosk_model is Pocket's model/adopted.json at the pinned commit; the model is
checked by its full fingerprint (every file of its folder) when it is installed, when an
existing folder is found, and when the hearing loads.
"""
import json
import pathlib
import sys

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))
sys.path.insert(0, str(SERVER / "tools"))

import pocket_web as pw  # noqa: E402
import install_pocket as ip  # noqa: E402

CHECKOUT = pw.checkout_dir()
needs_checkout = pytest.mark.skipif(
    not (CHECKOUT / ".git").exists(),
    reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")


def fake_model(d: pathlib.Path) -> pathlib.Path:
    for rel, data in {"am/final.mdl": b"am", "graph/HCLr.fst": b"h", "graph/Gr.fst": b"g",
                      "conf/model.conf": b"c"}.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(data)
    return d


@needs_checkout
def test_the_pin_is_the_model_pocket_adopted_at_the_pinned_commit():
    adopted = json.loads((CHECKOUT / "model" / "adopted.json").read_text())
    assert pw.PIN["vosk_model"] == {k: adopted[k] for k in ("name", "url", "zip_sha256", "model_sha256")}


@needs_checkout
def test_the_installer_fingerprint_is_pockets(tmp_path):
    pw._import_pocket(CHECKOUT)
    from voice.hearing_list import model_fingerprint      # Pocket #79: voice.grammar renamed
    m = fake_model(tmp_path / "m")
    assert ip.model_fingerprint(m) == model_fingerprint(m)


def test_an_existing_folder_that_is_not_the_pinned_model_is_refused(tmp_path, monkeypatch):
    m = fake_model(tmp_path / pw.PIN["vosk_model"]["name"])
    monkeypatch.setattr(pw, "vosk_model_dir", lambda: m)
    with pytest.raises(SystemExit, match="REFUSED"):
        ip.install_models()


@needs_checkout
def test_the_hearing_refuses_a_grammar_with_only_the_old_acoustic_model_hash(tmp_path):
    pytest.importorskip("vosk")
    pw._import_pocket(CHECKOUT)
    from engine.bank import load_bank
    import hashlib
    bank = load_bank(CHECKOUT / "bank" / "ems")
    m = fake_model(tmp_path / "m")
    g = json.loads((CHECKOUT / "voice" / "hearing_list.json").read_text())   # Pocket #79: grammar/vosk_grammar.json moved here
    old = {k: v for k, v in g.items() if k != "model_sha256"}
    # what used to pass: the acoustic model's hash alone (Pocket #87 dropped model_am_sha256)
    old["model_am_sha256"] = hashlib.sha256((m / "am" / "final.mdl").read_bytes()).hexdigest()
    for grammar in (old, {**g, "model_sha256": "0" * 64}):
        path = tmp_path / "hearing_list.json"
        path.write_text(json.dumps(grammar))
        with pytest.raises(pw.Unavailable, match="another Vosk model"):
            pw.VoskHearing(m, path, bank)

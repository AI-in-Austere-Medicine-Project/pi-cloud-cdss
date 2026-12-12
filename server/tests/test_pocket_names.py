"""/pocket says drug names as the owner signed them and ruled by ear (Pocket #48, owner
2026-12-02 to 2026-12-05) and hears with the model rebuilt from those readings (Pocket #51).
Pocket's voice/say_names.py replaces only a name's phonemes in Piper's reading; the page's
own Piper must use it, or the web page would say the names the old way. The text shown and
logged keeps the written name.
"""
import json
import pathlib
import sys

import pytest

SERVER = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))

import pocket_web as pw  # noqa: E402

CHECKOUT = pw.checkout_dir()
needs_checkout = pytest.mark.skipif(
    not (CHECKOUT / ".git").exists(),
    reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")


def test_the_pin_has_the_spoken_names_and_the_rebuilt_model():
    # Pocket #87 (2026-12-12): rebuilt with the owner's round 4 readings by ear (41 words)
    assert pw.PIN["vosk_model"]["name"] == "vosk-model-small-en-us-0.15-pocket-9c0855fea470"
    assert pw.PIN["vosk_model"]["model_sha256"].startswith("9c0855fea470")


@needs_checkout
def test_the_pinned_pocket_has_its_names_and_its_adopted_model():
    assert (CHECKOUT / "voice" / "say_names.py").exists()
    adopted = json.loads((CHECKOUT / "model" / "adopted.json").read_text())
    assert adopted["name"] == pw.PIN["vosk_model"]["name"]


@needs_checkout
def test_the_page_s_voice_says_the_names_the_owner_s_way():
    pytest.importorskip("piper")
    onnx = pw.piper_voice_path()
    if not onnx.exists():
        pytest.skip(f"no Piper voice at {onnx}")
    pw._import_pocket(CHECKOUT)
    from voice import say_names
    names = {w: say_names.ipa(p) for w, p, *_ in say_names.rows()}
    synth = pw.PiperSynth(onnx)
    said = lambda text: "".join(sum(synth._voice.phonemize(text), []))  # noqa: E731
    assert names["midazolam"] in said("No signed dose of midazolam for fever.")     # "versed"
    assert names["tranexamic acid"] in said("Tranexamic acid, eye vee, eighty kilos.")  # "T X A"
    assert names["atropine"] in said("Atropine, eye em.")
    assert synth("Midazolam.")[:4] == b"RIFF"


@needs_checkout
def test_the_teach_page_drops_the_names_the_owner_took_out():
    """Owner, 2026-12-05: "fent: remove it from Pocket entirely" and "drop the sulphate
    spellings ... from the spoken and teach lists"."""
    pw._import_pocket(CHECKOUT)
    import pocket_teach as pt
    pp = pw.portal()
    bank = pp.load_bank(CHECKOUT / "bank" / "ems")
    said = {w["say"] for w in pt.teach_words(bank, pp.vocabulary(bank))}
    assert not {"fent", "mag sulphate", "magnesium sulphate"} & said
    assert {"fentanyl", "mag sulfate"} <= said

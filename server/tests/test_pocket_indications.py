"""/pocket offers and accepts only a drug's own signed indications (owner, 2026-12-02): the
engine is Pocket's, so this holds from the pin that carries Pocket #49."""
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pocket_web as pw  # noqa: E402

CHECKOUT = pw.checkout_dir()
pytestmark = pytest.mark.skipif(not (CHECKOUT / ".git").exists(),
                                reason=f"Pocket is not installed at {CHECKOUT}: run server/tools/install_pocket.py")


def says(*phrases):
    pw._import_pocket(CHECKOUT)
    s = pw.portal().session(pw.load_served_bank(pw.bank_dir()), lambda r: None)
    return [s.handle(p) for p in phrases]


@pytest.mark.parametrize("drug,what", [("midazolam", "fever"), ("midazolam", "pain"), ("ketamine", "fever")])
def test_an_unsigned_drug_and_indication_pair_holds(drug, what):
    asked, confirmed = says(f"{drug} for {what} iv eighty kilos", "confirm")
    # Pocket #70 (owner, 2026-12-06): the hold names the drug's signed uses.
    assert asked.kind == "hold" and asked.written_text.startswith(f"No signed dose of {drug} for {what}. Signed for: ")
    assert confirmed.kind != "dose"
    question, answer = says(f"{drug} iv eighty kilos", what)
    assert "fever" not in question.written_text.lower() and answer.kind == "hold"

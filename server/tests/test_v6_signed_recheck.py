"""The signed re-check (V6_PLAN.md section 17.6): every quote checked against the new version; nothing changed."""
import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("recheck", pathlib.Path(__file__).resolve().parents[1] / "tools/v6_signed_recheck.py")
rc = importlib.util.module_from_spec(spec)
import sys
sys.modules["recheck"] = rc
spec.loader.exec_module(rc)

OLD = ["cover", "Needle decompression should be performed with a large bore (14 gauge or larger)\n3.25in/8cm needle.",
       "Tourniquets should be converted within 2 hours."]


def q(text, page=2):
    return rc.Quote("card", "line", "JTS CPG ID74", page, text)


def test_same_words_same_page_is_unchanged_despite_line_breaks_and_bullets():
    r = rc.verdict(q("• Needle decompression should be performed with a large bore (14 gauge or larger) 3.25in/8cm"), OLD, OLD)
    assert r["result"] == "unchanged" and r["new_pages"] == [2]


def test_a_moved_quote_is_listed_with_both_pages():
    new = ["cover", "intro", OLD[1], OLD[2]]
    r = rc.verdict(q("Needle decompression should be performed with a large bore"), OLD, new)
    assert r["result"] == "same words, page changed" and (r["old_pages"], r["new_pages"]) == ([2], [3])


def test_a_planted_change_of_words_is_caught_with_the_nearest_page_and_the_missing_words():
    new = ["cover", "Needle decompression should be performed with a 10 gauge 3.25in/8cm needle.", OLD[2]]
    r = rc.verdict(q("Needle decompression should be performed with a large bore (14 gauge or larger) 3.25in/8cm"), OLD, new)
    assert r["result"] == "words changed" and r["nearest_page"] == 2
    assert {"large", "bore", "larger"} <= set(r["missing"])


def test_a_quote_gone_from_the_new_version_is_not_found():
    r = rc.verdict(q("Apply a pelvic binder at the level of the greater trochanters"), OLD, ["cover", "other text"])
    assert r["result"] == "not found"


def test_every_signed_card_quote_is_collected_and_none_is_changed():
    before = {p: p.read_bytes() for p in (rc.HERE / "v6_cards").glob("*.json")}
    qs = rc.card_quotes()
    assert len(qs) >= 33 + 8 + 16 - 2           # the v6 cards, junctional, needle decompression
    assert all(x.quote and x.cited for x in qs)
    assert all(rc.source_files(x.cited, pathlib.Path("o"), pathlib.Path("n"))[0] is not None for x in qs)
    assert before == {p: p.read_bytes() for p in (rc.HERE / "v6_cards").glob("*.json")}


def test_ligatures_are_read_as_letters_and_layout_order_is_not_a_change():
    r = rc.verdict(q("Confirm equipment availability and function"), [], ["x", "1. 2. Conﬁrm equipment availability and function"])
    assert r["result"] in ("unchanged", "same words, page changed")
    r = rc.verdict(q("Shock or Distress then Epinephrine-Pen"), [], ["x", "Epinephrine-Pen\nShock or Distress then"])
    assert r["result"].startswith("same words, set in another order")


def test_a_changed_comparison_sign_is_a_change_of_words():
    """SMOG p.25: "SPO2>90%" became "SPO2 ≥ 90%"; letters and digits alone hid it (2026-12-15)."""
    old = ["cover", "Goal: SPO2>90%; Improved RR"]
    r = rc.verdict(q("Goal: SPO2>90%; Improved RR"), old, ["cover", "Goal: SPO2 ≥ 90%; improved RR"])
    assert r["result"] == "words changed"
    assert rc.verdict(q("Goal: SPO2>90%"), old, ["cover", "Goal: SPO2 > 90%"])["result"] == "unchanged"

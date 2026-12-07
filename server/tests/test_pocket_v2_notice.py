"""The prototype notice on the new Pocket page, on a phone (owner, 2026-12-07).

1. An "OK" button on the notice. Tapping it collapses the notice to one slim line that stays at
   the top of the page: "Research prototype. Not for patient care." Tapping that line opens the
   full notice again.
2. The choice is remembered for this browser tab only. A new visit shows the full notice first.
3. The notice wording does not change. The full text is also in "How it works".
4. On a phone the full notice is smaller too (tighter padding and type), so the device is
   visible without scrolling on a screen 390 px wide.
5. A real button, works by keyboard, and a screen reader hears whether the notice is open or
   collapsed.
"""
import re

from tests.test_pocket_v2_sound_how import HTML, needs_node, run
from tests.test_pocket_web import _portal_banner_sentences

SLIM = "Research prototype. Not for patient care."


def _notice():
    return HTML[HTML.index('<div class="notice"'):HTML.index('<div class="statusline"')]


# ── 1 and 5: the buttons ─────────────────────────────────────────────────────

def test_the_notice_has_a_real_ok_button_that_says_it_is_open():
    assert re.search(r'<button id="notice-ok"[^>]*type="button"[^>]*aria-expanded="true"'
                     r'[^>]*aria-controls="notice-full"[^>]*>OK</button>', _notice())


def test_the_slim_line_is_a_real_button_that_says_it_is_collapsed():
    m = re.search(r'<button id="notice-slim"([^>]*)>(.*?)</button>', _notice(), re.S)
    assert m and m.group(2).strip() == SLIM
    attrs = m.group(1)
    assert 'type="button"' in attrs and 'aria-expanded="false"' in attrs
    assert 'aria-controls="notice-full"' in attrs and " hidden" in attrs   # the full notice comes first


def test_the_slim_line_stays_at_the_top_of_the_page():
    # Only the collapsed notice stays put; the full one scrolls away with the page.
    assert re.search(r"\.notice\.collapsed\s*{[^}]*position:\s*sticky;[^}]*top:\s*0", HTML)
    assert "classList.toggle('collapsed'" in HTML[HTML.index("<script>"):]


@needs_node
def test_ok_collapses_to_the_slim_line_and_the_line_opens_it_again():
    r = run("notice")
    assert r["at_load"] == {"full_hidden": False, "slim_hidden": True, "ok_expanded": "true",
                            "slim_expanded": "false", "stored": None, "focused": None}
    after_ok = r["after_ok"]
    assert (after_ok["full_hidden"], after_ok["slim_hidden"]) == (True, False)
    assert after_ok["slim_expanded"] == "false" and after_ok["focused"] == "notice-slim"   # keyboard
    assert after_ok["stored"] == "collapsed"
    after_slim = r["after_slim"]
    assert (after_slim["full_hidden"], after_slim["slim_hidden"]) == (False, True)
    assert after_slim["ok_expanded"] == "true" and after_slim["focused"] == "notice-ok"
    assert after_slim["stored"] == "open"


# ── 2: this tab only ─────────────────────────────────────────────────────────

@needs_node
def test_the_choice_is_kept_in_this_tab():
    r = run("notice-again")
    assert (r["at_load"]["full_hidden"], r["at_load"]["slim_hidden"]) == (True, False)
    assert r["at_load"]["focused"] is None                   # loading moves no focus


def test_the_choice_is_kept_for_this_tab_only():
    js = HTML[HTML.index("<script>"):]
    assert "sessionStorage.setItem('pocket-notice'" in js
    assert "localStorage" not in js and "document.cookie" not in js


# ── 3: the wording ───────────────────────────────────────────────────────────

def test_the_notice_wording_is_unchanged_and_is_also_in_how_it_works():
    disclaimer, demo = _portal_banner_sentences()
    full = HTML[HTML.index('<div id="notice-full"'):HTML.index('<button id="notice-ok"')]
    assert disclaimer in full and demo in full
    how = HTML[HTML.index("<dialog"):HTML.index("</dialog>")]
    assert disclaimer in how and demo in how


# ── 4: on a phone ────────────────────────────────────────────────────────────

def test_on_a_phone_the_full_notice_is_smaller():
    # The phone rule comes after the notice's own rule, or the notice's own rule wins.
    base = re.search(r"\n\.notice\s*{", HTML).start()
    phone = [m for m in re.finditer(r"@media \(max-width: 560px\) {(.*?)\n}", HTML, re.S)
             if m.start() > base and re.search(r"\.notice\s*{", m.group(1))]
    assert phone
    rule = re.search(r"\.notice\s*{([^}]*)}", phone[0].group(1)).group(1)
    assert re.search(r"padding:\s*8px 10px", rule) and re.search(r"font-size:\s*12px", rule)


def test_the_typed_box_never_makes_the_page_wider_than_a_phone():
    # The input's default width made the device 378 px wide in a 358 px column at 390 px.
    assert re.search(r"\.typedbox input\s*{[^}]*(?<![-\w])width:\s*0;", HTML)

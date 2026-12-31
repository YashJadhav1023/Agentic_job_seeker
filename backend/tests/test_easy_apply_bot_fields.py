"""The page scripts of the Easy Apply bot in a real browser, on a made-up dialog: what a block already holds is reported with
its question, a wrong value is replaced, the right one is left alone, and only the option an answer names is chosen."""
import ast
from pathlib import Path

import pytest

SOURCE = (Path(__file__).resolve().parents[1] / "tools" / "multi-platform-job-apply-bot" / "linkedin_bot.py").read_text(encoding="utf-8")
SCRIPTS = {t.id: ast.literal_eval(n.value) for n in ast.parse(SOURCE).body if isinstance(n, ast.Assign) for t in n.targets
           if isinstance(t, ast.Name) and t.id in ("_LABELS_JS", "_FILL_JS", "_BLOCK_SEL")}
BLOCK = '<div class="fb-form-element">'
HTML = f"""
{BLOCK}<label for=city>City</label><input id=city value="Mumbai"></div>
{BLOCK}<label for=mail>Email</label><select id=mail><option value="">Select an option</option><option>old@example.com</option><option selected>asha@example.com</option></select></div>
{BLOCK}<label for=first>No placeholder</label><select id=first><option>One</option><option>One hundred</option></select></div>
{BLOCK}<fieldset><legend>Willing to relocate?</legend><input type=radio name=r id=r1 value=1><label for=r1>Yes</label><input type=radio name=r id=r2 value=2 checked><label for=r2>No</label></fieldset></div>
{BLOCK}<fieldset><legend>Which clouds?</legend><input type=checkbox id=c1 checked><label for=c1>Azure</label><input type=checkbox id=c2><label for=c2>AWS</label></fieldset></div>
{BLOCK}<label for=t>Send me tips</label><input type=checkbox id=t checked></div>
{BLOCK}<label for=k>Badge</label><input id=k value="7" readonly></div>
"""


@pytest.fixture
def page():
    from conftest import launch_chromium
    for browser in launch_chromium():
        p = browser.new_page()
        p.set_content(HTML)
        yield p


def run(page, name, *args):
    return page.evaluate("([code, args]) => (function() { return new Function(code).apply(null, args); })()", [SCRIPTS[name], list(args)])


def test_blocks_are_read_with_what_they_hold_and_only_wrong_values_change(page):
    blocks = run(page, "_LABELS_JS", SCRIPTS["_BLOCK_SEL"])
    assert [(b["label"], b["kind"], b.get("value"), b["filled"]) for b in blocks] == [
        ("City", "text", "Mumbai", True), ("Email", "select", "asha@example.com", True), ("No placeholder", "select", "One", True),
        ("Willing to relocate?", "radio", "No", True), ("Which clouds?", "checkbox", "", True), ("Send me tips", "checkbox", "Yes", True), ("Badge", "text", "7", True)]
    assert blocks[2]["options"] == ["One", "One hundred"] and blocks[4]["many"] and blocks[4]["options"] == ["Azure", "AWS"] and blocks[6]["fixed"]
    changed = run(page, "_FILL_JS", SCRIPTS["_BLOCK_SEL"], ["Pune", "asha@example.com", "One hundred", "Yes", "AWS", "No", ""])
    assert changed == 6  # the city, the select, the radio, two clouds and the tips; the right e-mail address stays as it is
    after = run(page, "_LABELS_JS", SCRIPTS["_BLOCK_SEL"])
    assert [b.get("value") for b in after] == ["Pune", "asha@example.com", "One hundred", "Yes", "", "", "7"]
    assert page.evaluate("[c1.checked, c2.checked, t.checked]") == [False, True, False]


def test_an_answer_that_no_option_names_chooses_nothing(page):
    assert run(page, "_FILL_JS", SCRIPTS["_BLOCK_SEL"], ["", "asha", "hundred", "Maybe", "", "", ""]) == 0

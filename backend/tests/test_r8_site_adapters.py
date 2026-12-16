"""R8 reproductions using sanitized public controls; all browser tests are offline."""
import logging
from pathlib import Path

import pytest

import ats
from test_ats_fillers import F, browser, isolated, run  # noqa: F401


FIXTURES = Path(__file__).parent / "fixtures"
LEVER = "https://jobs.lever.co/example/example"
WORKABLE = "https://apply.workable.com/j/EXAMPLE"
FIELDS = """
<label for="name">Name*</label><input id="name" required>
<label for="email">Email*</label><input id="email" type="email" required>
<label for="company">Current company</label><input id="company">
"""


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Requires shared runner application-root integration")
def test_lever_application_control_scope(browser, F, tmp_path):
    html = (FIXTURES / "r8_lever_submit.html").read_text(encoding="utf-8")
    # Synthetic sibling section and decoy link model a competing application root.
    html = html.replace('<form id="application-form">', '<form id="application-form">'
                        '<div class="application-form">' + FIELDS
                        + '<a href="/unrelated">SUBMIT APPLICATION</a></div>')
    html = '<title>DevOps Engineer</title><h1>DevOps Engineer</h1>' + html
    html += """
<script>
document.getElementById('btn-submit').addEventListener('click', () => {
  fetch('/__event/submitted');
  document.body.innerHTML = '<h2>Thank you for applying.</h2>';
});
document.querySelector('a[href="/unrelated"]').addEventListener('click', () => fetch('/__event/unrelated'));
</script>
"""
    res, events = run(browser, F, tmp_path, LEVER, {LEVER + "/apply": html}, dry=False)
    assert res["status"] == "applied", res["reason"]
    assert events == ["submitted"] and res["submission_confirmed"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Requires shared runner's bounded navigation wait")
def test_lever_delayed_submit(browser, F, tmp_path):
    html = (FIXTURES / "r8_lever_submit.html").read_text(encoding="utf-8")
    # Synthetic delayed rendering after a field is filled; the captured button is unchanged.
    html = html.replace('<button id="btn-submit"', FIELDS + '<button id="btn-submit"')
    html += """
<script>
const submit = document.getElementById('btn-submit');
const host = submit.parentElement;
submit.remove();
let scheduled = false;
document.getElementById('name').addEventListener('input', () => {
  if (scheduled) return;
  scheduled = true;
  setTimeout(() => host.appendChild(submit), 1500);
});
submit.addEventListener('click', () => fetch('/__event/submitted'));
</script>
"""
    html = '<title>DevOps Engineer</title><h1>DevOps Engineer</h1>' + html
    res, events = run(browser, F, tmp_path, LEVER, {LEVER + "/apply": html}, dry=True)
    assert not events and not res["submission_attempted"]
    assert res["status"] == "dry_filled", res["reason"]


def test_workable_phone_diagnostics(browser, caplog):
    html = (FIXTURES / "r8_workable_phone.html").read_text(encoding="utf-8")
    page = browser.new_page()
    try:
        page.set_content(html)
        # Deliberately invalid synthetic digits; no candidate number is used.
        page.locator("#input_phone").fill("00000-00000")
        with caplog.at_level(logging.INFO, logger="ats.workable"):
            assert ats.prepare("workable", page, {"phone": "000000000000"}, {}) == []
        assert "type=tel country_picker=True digit_count=10 profile_digit_count=12" in caplog.text
        assert "00000" not in caplog.text
        assert page.locator("#input_phone").input_value() == "00000-00000"
        assert ats.detect(WORKABLE) == "workable"
    finally:
        page.close()

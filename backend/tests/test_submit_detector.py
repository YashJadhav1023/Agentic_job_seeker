"""One detector for Submit / Next / Apply on career forms, link navigation, and job-title evidence. Synthetic pages only,
served through ctx.route: nothing leaves the machine."""
import pytest

import career_apply_browser as cb
from conftest import launch_chromium
from test_r9_redirect import F, _run, isolated  # noqa: F401 - shared synthetic profile, runner and isolation

URL = "https://careers.acme.example/jobs/devops-engineer-123"
SENT = ("fetch('/__event/sent',{method:'POST'});document.body.innerHTML="
        "'<h2>Thank you! Your application has been submitted.</h2>'")
FIELDS = """<label for="fn">First name *</label><input id="fn" name="first_name" required>
<label for="ln">Last name *</label><input id="ln" name="last_name" required>
<label for="em">Email *</label><input id="em" type="email" name="email" required>
<label for="ph">Phone *</label><input id="ph" type="tel" name="phone" required>"""


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(cb, "ENTRY_WAIT_MS", 1200)
    monkeypatch.setattr(cb, "SLOW_CONFIRMATION_MS", 2500)


def page_html(body, title="DevOps Engineer", head=""):
    return f"<!doctype html><html><head><meta charset=utf-8><title>{title}</title>{head}</head><body>{body}</body></html>"


def form(control, after="", inner=FIELDS):
    return page_html(f"<h1>DevOps Engineer</h1><form id=app onsubmit=\"event.preventDefault();{SENT.replace(chr(34), '&quot;')}\">"
                     f"{inner}{control}</form>{after}<script>function sent(){{{SENT}}}</script>")


@pytest.mark.parametrize("control,after", [
    ('<button type="submit">Bewerbung absenden</button>', ""),
    ('<button type="submit">Envoyer ma candidature</button>', ""),
    ('<button type="submit">Enviar candidatura</button>', ""),
    ('<button type="submit">応募する</button>', ""),
    ('<button type="submit">Submit your application</button>', ""),
    ('<button type="submit">Complete my application</button>', ""),
    ('<button type="submit"><i class="material-icons">arrow_forward</i> Submit</button>', ""),
    ('<input type="submit">', ""),
    ('<input type="image" alt="Submit application" width="90" height="30">', ""),
    ('<button type="submit" aria-label="Submit application"><svg width="20" height="20"></svg></button>', ""),
    ('<div class="btn" style="cursor:pointer" onclick="sent()">Submit application</div>', ""),
    ('<a role="button" href="#" onclick="event.preventDefault();sent()">Submit application</a>', ""),
    ("", '<footer style="position:fixed;bottom:0"><button onclick="sent()">Submit application</button></footer>'),
    ("", '<button type="submit" form="app">Submit application</button>'),
    ('<x-go></x-go><script>customElements.define("x-go",class extends HTMLElement{connectedCallback(){'
     'this.attachShadow({mode:"open"}).innerHTML="<button type=button>Submit application</button>";'
     'this.shadowRoot.querySelector("button").onclick=()=>sent()}})</script>', ""),
], ids=["de", "fr", "es", "ja", "your", "complete", "icon-font", "bare-input", "image", "aria-only", "div", "anchor",
        "footer", "form-attr", "shadow"])
def test_submit_control_is_recognised_and_pressed_once(browser, F, tmp_path, control, after):  # noqa: F811
    res, events = _run(browser, F, tmp_path, URL, {URL: form(control, after)}, dry=False)
    assert res["status"] == "applied" and res["submission_confirmed"], res
    assert events.count("sent") == 1


def test_action_bar_beside_the_application_box(browser, F, tmp_path):  # noqa: F811
    html = page_html(f'<h1>DevOps Engineer</h1><div class="application-form">{FIELDS}</div>'
                     f'<div class="bar"><button onclick="sent()">Submit application</button></div><script>function sent(){{{SENT}}}</script>')
    res, events = _run(browser, F, tmp_path, URL, {URL: html}, dry=False)
    assert res["status"] == "applied" and events == ["sent"], res


def test_late_and_blur_enabled_submit(browser, F, tmp_path):  # noqa: F811
    late = """<span id=slot></span><script>setTimeout(()=>{slot.innerHTML='<button id=go type=submit disabled>Submit application</button>';
      ph.addEventListener('blur',()=>{go.disabled=false})},1)</script>"""
    res, events = _run(browser, F, tmp_path, URL, {URL: form(late)}, dry=False)
    assert res["status"] == "applied" and events == ["sent"], res


@pytest.mark.parametrize("control", [
    '<button type="button">Save draft</button>', '<button type="button">Cancel</button>',
    '<button type="button">Apply with LinkedIn</button>', '<button type="button">Sign in</button>',
    '<button type="button" aria-label="Submit feedback">Submit</button>', '<button type="button">Withdraw application</button>',
    '<button type="button" aria-label="Upload resume">Continue</button>', '<a href="/thanks">Submit application</a>',
])
def test_other_controls_are_never_final(browser, F, tmp_path, control):  # noqa: F811
    res, _ = _run(browser, F, tmp_path, URL, {URL: form(control)}, dry=False)
    assert res["status"] == "no_form" and res["reason"] == "no Next/Submit button found", res
    assert res["submission_attempted"] is False


def test_newsletter_submit_is_ignored(browser, F, tmp_path):  # noqa: F811
    news = ('<form class="newsletter" onsubmit="event.preventDefault();fetch(\'/__event/news\')">'
            '<input type="email" name="nl" aria-label="Newsletter email"><button type="submit">Submit</button></form>')
    res, events = _run(browser, F, tmp_path, URL, {URL: form('<button type="submit">Submit</button>', news)}, dry=False)
    assert res["status"] == "applied" and events == ["sent"], res


def test_covered_submit_is_reported_as_not_sent(browser, F, tmp_path):  # noqa: F811
    cover = '<div style="position:fixed;inset:0;z-index:9;background:#0001"></div>'
    res, events = _run(browser, F, tmp_path, URL, {URL: form('<button type="submit">Submit application</button>', cover)}, dry=False)
    assert res["submission_attempted"] is False and "Nothing was sent" in res["reason"], res
    assert events == []


def test_slow_confirmation_is_awaited_without_second_click(browser, F, tmp_path):  # noqa: F811
    slow = ("<h1>DevOps Engineer</h1><form onsubmit=\"event.preventDefault();fetch('/__event/click',{method:'POST'});go.disabled=true;"
            "setTimeout(()=>{document.body.innerHTML='<p>Vielen Dank für Ihre Bewerbung!</p>'},2300)\">"
            f"{FIELDS}<button id=go type=submit>Bewerbung absenden</button></form>")
    res, events = _run(browser, F, tmp_path, URL, {URL: page_html(slow)}, dry=False)
    assert res["status"] == "applied" and events == ["click"], res


@pytest.mark.parametrize("entry", [
    '<header><h1>DevOps Engineer</h1><a href="/jobs/devops-engineer-123/form">Apply now</a></header>',
    '<main><header><h1>DevOps Engineer</h1><a href="/jobs/devops-engineer-123/form">Apply for this position now</a></header></main>',
    '<h1>DevOps Engineer</h1><a href="/jobs/devops-engineer-123/form">Jetzt bewerben</a>',
    '<h1>DevOps Engineer</h1><span class="button" style="cursor:pointer" onclick="location=\'/jobs/devops-engineer-123/form\'">Postuler</span>',
    '<form action="/jobs/devops-engineer-123/form"><h1>DevOps Engineer</h1><input type="submit" value="Apply now"></form>',
    '<h1>DevOps Engineer</h1><a href="/jobs/devops-engineer-123/form?utm_source=a">Apply</a><a href="/jobs/devops-engineer-123/form?utm_source=b">Apply</a>',
    '<h1>DevOps Engineer</h1><button onclick="location=\'/jobs/devops-engineer-123/form\'">Apply</button><p>x</p>'
    '<button onclick="location=\'/jobs/devops-engineer-123/form\'">Apply</button>',
], ids=["page-header", "main-header", "de", "span", "wrapper-form", "tracked-twice", "twin-buttons"])
def test_apply_control_opens_the_form(browser, F, tmp_path, entry):  # noqa: F811
    target = URL + "/form"
    pages = {URL: page_html(entry), target: form('<button type="submit">Submit</button>'),
             target + "?": form('<button type="submit">Submit</button>'),
             target + "?utm_source=a": form('<button type="submit">Submit</button>')}
    res, _ = _run(browser, F, tmp_path, URL, pages, dry=True)
    assert res["status"] == "dry_filled", res


def test_several_apply_buttons_of_a_list_still_stop(browser, F, tmp_path):  # noqa: F811
    html = page_html("<h1>Open roles</h1><p>DevOps Engineer</p><button>Apply</button><p>QA Engineer</p><button>Apply</button>")
    res, _ = _run(browser, F, tmp_path, URL, {URL: html}, dry=False)
    assert res["status"] == "no_form" and res["reason_code"] == "ambiguous_posting", res


def test_plain_link_without_a_form_is_not_uncertain(browser, F, tmp_path):  # noqa: F811
    pages = {URL: page_html('<h1>DevOps Engineer</h1><a href="/jobs/devops-engineer-123/form">Apply</a>'),
             URL + "/form": page_html("<h1>DevOps Engineer</h1><p>Our form is unavailable today.</p>")}
    res, _ = _run(browser, F, tmp_path, URL, pages, dry=False)
    assert res["status"] == "no_form" and res["submission_attempted"] is False, res


def test_scripted_apply_without_a_result_stays_uncertain(browser, F, tmp_path):  # noqa: F811
    html = page_html("<h1>DevOps Engineer</h1><button onclick=\"fetch('/__event/apply')\">Apply</button>")
    res, events = _run(browser, F, tmp_path, URL, {URL: html}, dry=False)
    assert res["status"] == "unconfirmed" and res["submission_attempted"] is True and events == ["apply"], res


def test_exact_title_in_page_identity_only():
    class Page:
        def __init__(self, names, doc=""):
            self.found = {"names": names, "doc": doc}

        def evaluate(self, _js):
            return self.found
    job = {"title": "DevOps Engineer - Pune", "location": "Pune, India", "company": "Acme"}
    assert cb._exact_title(Page(["DevOps Engineer (m/w/d)"]), job)
    assert cb._exact_title(Page([], "DevOps Engineer | Acme"), job)
    assert not cb._exact_title(Page(["Senior DevOps Engineer"], "Careers | Acme"), job)
    assert not cb._exact_title(Page(["DevOps Engineer - Platform"]), job)


@pytest.mark.parametrize("text,ok", [
    ("Votre candidature a bien été envoyée.", True), ("Gracias por postularte", True), ("Thanks for your application!", True),
    ("Votre candidature n'a pas été envoyée.", False), ("Bewerbung absenden", False),
    ("Once we received your application we will write", False), ("Thank you for your interest", False),
])
def test_confirmation_wording(text, ok):
    assert bool(cb.submission_evidence("DevOps Engineer", "DevOps Engineer\n" + text)) is ok

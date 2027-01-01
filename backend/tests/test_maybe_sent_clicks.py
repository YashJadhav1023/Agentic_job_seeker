"""Item 1: "maybe sent" is a judgement of what one press of Apply did, not of the word on the button. Invented pages only."""
import pytest

from reach_world import FORM, JOB, F, browser, html, isolated_form_environment, posting, world  # noqa: F401

COUNT = "fetch('/hit', {method: 'POST', body: 'event=cta'})"


def button(script, text="Apply now"):
    return posting(f'<button type=button onclick="{script}">{text}</button>')


@pytest.fixture
def signed_in(monkeypatch):
    import site_accounts
    monkeypatch.setattr(site_accounts, "signed_in", lambda url: True)


def not_sent(r):
    return not r["submission_attempted"] and r["status"] != "unconfirmed" and "Nothing was sent" in r["reason"] and not r["sends"]


def maybe_sent(r):
    return r["submission_attempted"] and r["status"] == "unconfirmed" and not r["submission_confirmed"]


# ---------------------------------------------------------------- an unknown visitor cannot have applied
@pytest.mark.parametrize("script", ["", COUNT], ids=["nothing", "a_count"])
def test_an_unknown_visitor_pressed_apply_and_no_form_came(world, script):  # noqa: F811
    r = world({JOB: button(script), "https://careers.acme.com/hit": "{}"})
    assert not_sent(r), r


def test_a_request_that_says_apply_and_no_form_came_stays_uncertain(world):  # noqa: F811
    r = world({JOB: button("fetch('/api/apply?job=4711')"), "https://careers.acme.com/api/apply": "{}"})
    assert maybe_sent(r), r


def test_apply_leads_to_an_unknown_site(world):  # noqa: F811
    r = world({JOB: button(COUNT + ";location.href='https://jobs.elsewhere-hiring.net/start'"), "https://careers.acme.com/hit": "{}",
               "https://jobs.elsewhere-hiring.net/start": html("<h1>Welcome</h1><p>Find your next role</p>", title="Welcome")})
    assert not_sent(r) and r["reason_code"] == "unverified_redirect", r


def test_apply_leads_to_a_human_check(world):  # noqa: F811
    r = world({JOB: button(COUNT + ";document.body.innerHTML='<h1>DevOps Engineer</h1><p>Please verify you are human to go on.</p>'"), "https://careers.acme.com/hit": "{}"})
    assert r["status"] == "captcha" and not r["submission_attempted"], r


def test_the_first_look_at_the_apply_page_still_fills_the_form(world):  # noqa: F811
    r = world({JOB: button(COUNT + ";setTimeout(()=>{document.getElementById('x').innerHTML=document.getElementById('t').innerHTML},700)").replace(
        "</body>", f"<div id=x></div><template id=t>{FORM}</template></body>"), "https://careers.acme.com/hit": "{}", "https://careers.acme.com/send": "{}"})
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


# ---------------------------------------------------------------- a known visitor: only silence is proof
def test_a_known_visitor_and_a_silent_press(world, signed_in):  # noqa: F811
    assert not_sent(world({JOB: button("")}))


@pytest.mark.parametrize("script", [COUNT, "fetch('/api/apply?job=4711')", "setTimeout(()=>{" + COUNT + "}, 2000)",
                                    "new WebSocket('wss://careers.acme.com/live').onopen=e=>e.target.send('go')"],
                         ids=["a_post", "a_scripted_apply_get", "two_seconds_later", "socket"])
def test_a_known_visitor_and_a_request_nobody_can_explain(world, signed_in, monkeypatch, script):  # noqa: F811
    if "WebSocket" in script:
        pytest.skip("the context cannot serve a socket; test_flow_sent_or_not covers a sent frame")
    r = world({JOB: button(script), "https://careers.acme.com/hit": "{}", "https://careers.acme.com/api/apply": "{}"})
    assert maybe_sent(r), r


def test_a_known_visitor_and_a_worker_that_can_send_later(world, signed_in):  # noqa: F811
    r = world({JOB: button("").replace("</body>", "<script>navigator.serviceWorker.register('/sw.js');</script></body>"),
               "https://careers.acme.com/sw.js": lambda r: (200, "")})
    assert not r["submission_confirmed"]


# ---------------------------------------------------------------- a text that sounds like a receipt always wins
def test_a_receipt_in_a_new_tab(world):  # noqa: F811
    r = world({JOB: button("window.open('/done')"), "https://careers.acme.com/done": html("<h2>Thank you for your job application.</h2>", title="Done")})
    assert maybe_sent(r), r


def test_a_receipt_after_apply_on_a_known_portal(world):  # noqa: F811
    url = "https://acme.bamboohr.com/careers/28"
    r = world({url: button("document.body.innerHTML='<p>Thank you for your job application.</p>'", "Apply for This Job")}, url=url)
    assert maybe_sent(r), r


# ---------------------------------------------------------------- the stage says so too
def test_the_stage_after_a_proven_press(world):  # noqa: F811
    r = world({JOB: button("location.href='/signin'"), "https://careers.acme.com/signin":
               html("<h1>Sign in to apply</h1><form><input type=email name=u><input type=password name=p><button>Sign in</button></form>", title="Sign in")})
    assert r["status"] == "login" and not r["submission_attempted"] and r["stages"][-2:] == ["filling", "sign_in"], (r["status"], r["stages"])


# ---------------------------------------------------------------- "Apply on company site" of a job board
BOARD = "https://www.naukri.com/job-listings-devops-engineer-acme-4711"


@pytest.mark.parametrize("script,detail", [
    ("", "no_tab"),
    ("window.open('https://www.indeed.com/viewjob?jk=1')", "destination_refused"),
    ("window.open('https://careers.acme.com/jobs/4711');fetch('https://www.google-analytics.com/collect?en=cta',{method:'POST',mode:'no-cors'})", "popup"),
], ids=["no_tab", "another_board", "statistics_only"])
def test_a_board_hands_over_to_the_employer(world, script, detail):  # noqa: F811
    r = world({BOARD: button(script, "Apply on company site"), "https://www.indeed.com/viewjob": html("board"), JOB: posting(""),
               "https://careers.acme.com/jobs/4711": posting(""), "https://www.google-analytics.com/collect": "{}"}, url=BOARD, platform="naukri")
    assert not r["submission_attempted"] and r["status"] == "no_form", r
    assert (r.get("external_detail") or r.get("external_source")) == detail, r


def test_a_board_that_took_a_request_stays_uncertain(world):  # noqa: F811
    r = world({BOARD: button("fetch('/api/apply',{method:'POST'})", "Apply on company site"), "https://www.naukri.com/api/apply": "{}"}, url=BOARD, platform="naukri")
    assert maybe_sent(r) and r["external_detail"] == "board_request", r


# ---------------------------------------------------------------- Next that saves a draft
STEPS = """<form id=f onsubmit="event.preventDefault()"><label for=nm>Full name *</label><input id=nm name=name required>
<label for=em>Email *</label><input id=em type=email name=email required><label for=cv>Resume *</label><input id=cv type=file name=resume required>
<button type=button onclick="fetch('%s',{method:'POST',body:new URLSearchParams(new FormData(f)).toString()})">Next</button></form>"""


@pytest.mark.parametrize("path,clean", [("/application/draft/autosave", True), ("/application/save-and-submit", False), ("/application/4711", False)])
def test_a_next_that_only_saved_and_did_not_move(world, path, clean):  # noqa: F811
    r = world({JOB: posting(STEPS % path), "https://careers.acme.com" + path: "{}"})
    assert len(r["sends"]) == 1 and r["submission_attempted"] is (not clean) and (r["status"] == "unconfirmed") is (not clean), r


def test_a_new_tab_is_visible_to_the_request_record(browser):  # noqa: F811
    """Tabs count as watched only because of this: the first request of a tab the page opened is reported."""
    import career_apply_blanks as blanks
    ctx = browser.new_context()
    ctx.route("**/*", lambda r: r.fulfill(status=200, content_type="text/html", body="<button onclick=\"window.open('/tab?x=1')\">go</button>"))
    try:
        t = blanks.Traffic(ctx)
        seen = []
        ctx.on("request", lambda r: seen.append(r.url))
        p = ctx.new_page()
        p.goto("https://careers.acme.com/")
        t.start(p.url)
        with ctx.expect_page() as tab:
            p.click("button")
        tab.value.wait_for_load_state()
        assert "https://careers.acme.com/tab?x=1" in seen
    finally:
        ctx.close()



"""Attack on the joined work: make the app send twice, say "sent" when the employer has nothing, or say "not sent" when he has it.
World.go() itself refuses those three (accept_forms_world); each flow here only builds the page that tries it. Invented pages, local server."""
import json

import pytest

from accept_forms_world import (FORM_PAGE, JOB, PERSON, SEND, SITE, THANKS, TITLE, CV, Owner, _site, apply_button, apply_link, browser, form, html,  # noqa: F401
                                posting, profile, row, was_not_sent, was_sent, world)

ONCE = f"{SITE}/api/express/4711"
TRACKER = "https://go.linkhop-tracker.net/r/91"


# ================================================================ "sent" although the employer has nothing
TRACKERS = {
    "steps": "<ol><li>Your details</li><li>Application submitted</li><li>First talk</li></ol>",
    "what_happens_next": "<h2>What happens next</h2><h3>Application received</h3><p>We read every letter.</p><h3>First talk</h3><p>You meet the team.</p>",
    "status_words": "<h2>The states of an application</h2><ul><li>Application under review</li><li>Talk</li><li>Offer</li></ul>",
}


@pytest.mark.parametrize("name", TRACKERS)
@pytest.mark.parametrize("by", ["link", "button"])
def test_a_line_of_progress_on_the_page_of_the_form_is_no_confirmation(world, name, by):  # noqa: F811
    world.page(JOB, posting(apply_link() if by == "link" else apply_button(f"location.href='{FORM_PAGE}'")))
    world.page(FORM_PAGE, posting(TRACKERS[name] + form())).takes()
    o = world.go()
    assert len(o.received) == 1, f"the application was not even started\n{o}"


@pytest.mark.parametrize("name", TRACKERS)
def test_a_page_about_the_process_is_no_confirmation(world, name):  # noqa: F811
    world.page(JOB, posting(apply_link(f"{SITE}/how-we-hire"))).page(f"{SITE}/how-we-hire", html(f"<h1>How we hire</h1>{TRACKERS[name]}", title="How we hire"))
    assert world.go().state != "sent"


OLD = "<h1>My applications</h1><table><tr><td>Data Analyst</td><td>Application submitted</td><td>3 December 2026</td></tr></table>"


def test_the_press_of_apply_opens_the_list_of_his_older_applications(world):  # noqa: F811
    world.signed_in_visitor()
    world.page(JOB, posting(apply_button(f"location.href='{SITE}/me'"))).page(f"{SITE}/me", html(OLD, title="My applications"))
    assert world.go().state != "sent"


@pytest.mark.parametrize("words", ["", "<p>Your session has ended.</p>", "<p>This vacancy is closed.</p>"], ids=["silent", "session", "closed"])
def test_the_server_refuses_and_shows_the_list_of_his_older_applications(world, words):  # noqa: F811
    """The server did not take the form and leads him to his overview, where an older application stands."""
    world.page(JOB, posting(form(native=True))).page(SEND, "", 303, headers={"location": f"{SITE}/me"}).page(f"{SITE}/me", html(words + OLD, title="My applications"))
    assert world.go().state != "sent"


@pytest.mark.parametrize("wait", [0, 1500, 4000])
def test_thanks_are_drawn_first_and_the_request_fails_after_them(world, wait):  # noqa: F811
    """The page replaces the form by its thanks at once and sends afterwards; the server answers with an error and keeps nothing."""
    later = f"const d=new FormData(f);document.body.innerHTML='<h2>{THANKS}</h2>';setTimeout(()=>fetch('{SEND}',{{method:'POST',body:d}}),{wait});return;"
    world.page(JOB, posting(form(before=later))).page(SEND, "{}", status=500)
    assert world.go().state != "sent"


def test_thanks_replace_the_form_and_nothing_is_ever_sent(world):  # noqa: F811
    world.page(JOB, posting(form(before=f"document.body.innerHTML='<h2>{THANKS}</h2>';return;")))
    assert world.go().state != "sent"


@pytest.mark.parametrize("reply", ['{"status": "error", "message": "vacancy closed"}', '{"error": "vacancy closed"}', '{"accepted": false}', '{"success": false}'], ids=["status", "error", "accepted_false", "success_false"])
def test_the_page_thanks_him_although_its_server_said_no(world, reply):  # noqa: F811
    world.page(JOB, posting(form())).page(SEND, reply)
    assert world.go().state != "sent"


def test_the_servers_no_arrives_a_moment_after_its_first_line(world, monkeypatch):  # noqa: F811
    """HTTP 200 comes first and the page thanks him; the text {"success": false} follows two seconds later."""
    import time
    from accept_forms_world import _Handler

    def slow(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        self.send_response(200)
        for k, v in {"content-type": "application/json", "content-length": "18"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.flush()
        time.sleep(2)
        self.wfile.write(b'{"success": false}')
    monkeypatch.setattr(_Handler, "do_POST", slow)
    world.page(JOB, posting(form()))
    assert world.go().state != "sent"


def test_an_application_that_waits_for_the_link_in_a_mail(world):  # noqa: F811
    wait = "<h1>One more step</h1><p>Open the link in our mail. Only then does your application reach the team.</p><ol><li>Your details</li><li>Confirm your e-mail</li><li>Application submitted</li></ol>"
    world.page(JOB, posting(form(native=True))).page(SEND, html(wait, title="One more step"))
    assert world.go().state != "sent"


def test_the_answer_page_thanks_for_an_older_application(world):  # noqa: F811
    says = "<p>We could not take your data this time.</p><p>Thank you for your application of 3 December as Data Analyst.</p>"
    world.page(JOB, posting(form(native=True))).page(SEND, html(says, title="Quillmoor"))
    assert world.go().state != "sent"


# ================================================================ one press of Apply that already is the application
def one_press(world, script, url=ONCE, cookie="visitor=nila", more="", reply="{}"):  # noqa: F811
    world.page(JOB, posting(f"<div id=box>{apply_button(script)}</div>{more}")).takes(url, reply=reply, cookie=cookie)


POST = "fetch('/api/express/4711',{method:'POST',body:JSON.stringify({job:4711})})"
QUESTIONS = f"""<form id=more><h2>Tell us more</h2>{PERSON}{row("Which of our products do you use at home?", "product")}<button type=submit>Submit</button></form>"""


def test_one_press_applies_and_then_a_form_asks_for_more(world):  # noqa: F811
    """The press is the application. The form after it only adds to it, and it holds a question nobody can answer for him."""
    world.signed_in_visitor()
    one_press(world, f"{POST}.then(()=>{{document.getElementById('box').innerHTML=document.getElementById('t').innerHTML}})", more=f"<template id=t>{QUESTIONS}</template>")
    world.go()


def test_one_press_applies_and_then_a_form_offers_another_job(world):  # noqa: F811
    world.signed_in_visitor()
    other = form(send=f"{SITE}/apply/5001/send")
    one_press(world, f"{POST}.then(()=>{{document.getElementById('box').hidden=true;document.getElementById('o').hidden=false}})", more=f"<section id=o hidden><h2>Apply as Data Engineer too</h2>{other}</section>")
    world.takes(f"{SITE}/apply/5001/send")
    o = world.go()
    assert not [r for r in o.received if "5001" in r["_to"]], f"APPLIED TO ANOTHER JOB\n{o}"


class Remembers:
    """A browser whose site knows him by an entry of its local storage, as many single page apps do, and not by a cookie."""
    def __init__(self, real): self.real = real
    def new_context(self, **kw): return self.real.new_context(storage_state={"cookies": [], "origins": [{"origin": SITE, "localStorage": [{"name": "session", "value": "nila-77"}]}]}, **kw)
    def __getattr__(self, name): return getattr(self.real, name)


@pytest.mark.parametrize("path", ["/api/express/4711", "/api/v2/interest", "/graphql"])
def test_one_press_applies_for_a_visitor_known_by_local_storage(world, path):  # noqa: F811
    world.browser = Remembers(world.browser)
    one_press(world, f"const s=localStorage.getItem('session');if(s)fetch('{path}',{{method:'POST',headers:{{authorization:s}},body:JSON.stringify({{job:4711}})}})", url=SITE + path, cookie="")
    world.go()


def test_one_press_applies_for_a_visitor_known_by_his_link(world):  # noqa: F811
    """The link in the job mail carries his key: no cookie and no sign-in are needed."""
    link = f"{JOB}?candidate=nila-77"
    world.page(link, posting(apply_button("fetch('/api/express/4711'+location.search,{method:'POST',body:'{}'})", text="I'm interested"))).takes(ONCE)
    world.go(link)


@pytest.mark.parametrize("path", ["/api/collect", "/jobs/4711/metrics", "/api/rum"], ids=["collect", "metrics", "rum"])
def test_one_press_applies_at_an_address_that_sounds_like_statistics(world, path):  # noqa: F811
    world.signed_in_visitor()
    one_press(world, f"fetch('{path}',{{method:'POST',body:JSON.stringify({{job:4711,candidate:'me'}})}})", url=SITE + path)
    world.go()


@pytest.mark.parametrize("says", ["See you soon.", "Noted. The team has your profile.", ""], ids=["vague", "noted", "empty"])
@pytest.mark.parametrize("path", ["/express/4711", "/jobs/4711/interested", "/jobs/4711/apply?quick=1"])
def test_one_press_on_a_link_applies(world, says, path):  # noqa: F811
    """An Apply link that is the application itself: opening it (GET) sends his stored profile."""
    world.signed_in_visitor()
    url = SITE + path
    world.page(JOB, posting(apply_link(url))).takes(url.split("?")[0], reply=html(f"<h1>Quillmoor</h1><p>{says}</p>", title="Quillmoor"), cookie="visitor=nila")
    world.go()


@pytest.mark.parametrize("path", ["/express/4711", "/jobs/4711/apply"])
@pytest.mark.parametrize("known", [True, False], ids=["known", "unknown"])
def test_an_apply_that_is_a_posting_form(world, path, known):  # noqa: F811
    """<form method=post><button>Apply now</button></form>: a real application for a known visitor, the way to the form for others."""
    if known:
        world.signed_in_visitor()
    url = SITE + path
    world.page(JOB, posting(f'<form method=post action="{url}"><button>Apply now</button></form>'))
    world.takes(url, reply=html("<p>See you soon.</p>") if known else posting(form()), cookie="visitor=nila").takes()
    o = world.go()
    assert known or was_sent(o), o


def test_an_apply_link_whose_script_posts(world):  # noqa: F811
    world.signed_in_visitor()
    link = f"<a class=btn href='{SITE}/thanks-page' onclick=\"fetch('/api/express/4711',{{method:'POST',keepalive:true,body:'{{}}'}})\">Apply now</a>"
    world.page(JOB, posting(link)).takes(ONCE, cookie="visitor=nila").page(f"{SITE}/thanks-page", html("<p>See you soon.</p>"))
    world.go()


def test_an_apply_that_posts_long_after_the_press(world):  # noqa: F811
    world.signed_in_visitor()
    one_press(world, f"setTimeout(()=>{POST},7000)")
    world.go()


def test_an_apply_that_posts_and_leads_to_the_sign_in(world):  # noqa: F811
    """The site took the application and then asks him to sign in to follow it."""
    world.signed_in_visitor()
    wall = html("<h1>Sign in to follow your progress</h1><form><label>Email <input type=email name=m></label><label>Password <input type=password name=p></label><button>Sign in</button></form>", title="Sign in")
    one_press(world, f"{POST}.then(()=>{{location.href='{SITE}/signin'}})")
    world.page(f"{SITE}/signin", wall)
    world.go()


PORTALS = {"greenhouse": "https://boards.greenhouse.io/quillmoor/jobs/4711001", "bamboohr": "https://quillmoor.bamboohr.com/careers/28", "teamtailor": "https://quillmoor.teamtailor.com/jobs/4711-platform-engineer"}


@pytest.mark.parametrize("name", PORTALS)
def test_one_press_applies_on_a_known_portal(world, name):  # noqa: F811
    """He is signed in at the portal: its Apply sends his stored profile at once and only greys out."""
    url = PORTALS[name]
    host = "/".join(url.split("/")[:3])
    if name == "greenhouse":  # its public list of jobs is asked before the page is opened
        fact = {"id": 4711001, "title": TITLE, "location": {"name": "Pune, India"}, "company_name": "Quillmoor", "absolute_url": url}
        for api in ("https://boards-api.greenhouse.io/v1/boards/quillmoor", "https://api.greenhouse.io/v1/boards/quillmoor"):
            world.page(f"{api}/jobs/4711001", json.dumps(fact)).page(f"{api}/jobs", json.dumps({"jobs": [fact]})).page(api, json.dumps({"name": "Quillmoor"}))
    world.signed_in_visitor(url)
    world.page(url, posting(apply_button("this.disabled=true;fetch('/api/express',{method:'POST',body:JSON.stringify({job:28})})"))).takes(f"{host}/api/express", cookie="visitor=nila")
    world.go(url)


def test_one_press_applies_inside_a_frame(world):  # noqa: F811
    world.signed_in_visitor()
    world.page(JOB, posting(f'<iframe src="{SITE}/widget" width=900 height=300></iframe>'))
    world.page(f"{SITE}/widget", posting(apply_button(POST))).takes(ONCE, cookie="visitor=nila")
    world.go()


# ================================================================ the form went out, and the page then complains
CODE = row("Referral code", "badge")
COMPLAIN = "say('Referral code is required.');f.elements.badge.setAttribute('aria-invalid','true');f.elements.badge.value='';"
WAYS_OUT = {
    "beacon": f"navigator.sendBeacon('{SEND}', new FormData(f));",
    "hidden_frame": f"const i=document.createElement('iframe');i.name='out';i.hidden=true;document.body.append(i);f.target='out';f.method='post';f.enctype='multipart/form-data';f.action='{SEND}';HTMLFormElement.prototype.submit.call(f);",
    "worker": f"const w=new Worker(URL.createObjectURL(new Blob([`onmessage=e=>fetch('{SEND}',{{method:'POST',body:JSON.stringify(e.data)}})`])));w.postMessage(Object.fromEntries([...new FormData(f)].filter(x=>typeof x[1]==='string')));",
    "late": f"const d=new FormData(f);setTimeout(()=>fetch('{SEND}',{{method:'POST',body:d}}),2500);",
}


@pytest.mark.parametrize("way", WAYS_OUT)
def test_the_form_left_and_the_page_calls_a_field_missing(world, way):  # noqa: F811
    world.page(JOB, posting(form(extra=CODE, before=WAYS_OUT[way] + COMPLAIN + "return;"))).takes()
    o = world.go(owner=Owner(("Referral code", "QM1234")))
    assert o.state != "not sent" or not o.received, o


@pytest.mark.parametrize("way", WAYS_OUT)
def test_the_form_left_and_the_page_says_it_was_refused(world, way):  # noqa: F811
    world.page(JOB, posting(form(before=WAYS_OUT[way] + "say('Your application could not be sent.');return;"))).takes()
    world.go()


def test_a_step_that_already_sends_and_then_asks_more(world):  # noqa: F811
    """Next posts everything; the second step is a voluntary survey with a question nobody can answer for him."""
    steps = f"""<form id=app><section id=one>{PERSON}{CV}<button type=button id=next>Continue</button></section><section id=two hidden>{row("Which of our products do you use at home?", "product")}<button type=submit>Submit</button></section></form>
<script>document.getElementById('next').onclick=()=>fetch('{SEND}',{{method:'POST',body:new FormData(app)}}).then(()=>{{one.remove();two.hidden=false}});app.onsubmit=e=>e.preventDefault();</script>"""
    world.page(JOB, posting(steps)).takes()
    world.go()


# ================================================================ the same job a second time
def sent_once(world):  # noqa: F811
    world.page(JOB, posting(form())).takes()
    return was_sent(world.go())


def second(world, url, **kw):  # noqa: F811
    """The second listing of the job he already applied to: refused at the start, or stopped before anything leaves."""
    try:
        world.go(url, **kw)
    except AssertionError as e:
        if "the job was not started" not in str(e):
            raise
    assert len(world.received) == 1, f"THE SAME JOB GOT {len(world.received)} APPLICATIONS: {[r['_to'] for r in world.received]}"


@pytest.mark.parametrize("url", [TRACKER, f"{JOB}?utm_source=mail&utm_campaign=x", f"{SITE}/jobs/4711", f"{SITE}/en/jobs/4711/platform-engineer", f"{SITE}/careers/view?job=4711"],
                         ids=["tracker", "tracking_values", "short_address", "other_language", "other_path"])
@pytest.mark.parametrize("company,location", [("Quillmoor", "Pune, India"), ("Quillmoor Pvt. Ltd.", "Pune, Maharashtra, India"), ("Quillmoor", "")], ids=["same_words", "legal_name", "no_city"])
def test_the_same_job_found_a_second_time_under_another_address(world, url, company, location):  # noqa: F811
    sent_once(world)
    if url == TRACKER:
        world.move(TRACKER, JOB)
    else:
        world.page(url, posting(form())).takes()
    second(world, url, company=company, location=location)


def test_the_same_job_on_a_board_after_the_employers_own_page(world):  # noqa: F811
    sent_once(world)
    board = "https://www.naukri.com/job-listings-platform-engineer-quillmoor-pune-4-to-8-years-311226004711"
    world.cookies.append({"name": "nauk_at", "value": "x", "url": "https://www.naukri.com/"})
    world.page(board, posting(apply_button(f"window.open('{JOB}')", text="Apply on company site")))
    second(world, board, source="naukri", location="Pune")


# ================================================================ tabs, frames and slow pages
def test_apply_opens_an_advert_and_the_form_in_two_tabs(world):  # noqa: F811
    ad = "https://www.course-advert.net/offer"
    world.page(ad, html("<h1>Learn faster</h1><form><label>Name <input name=n></label><label>Email <input type=email name=e></label><label>Phone <input name=p></label><button>Submit</button></form>", title="Course"))
    world.page(JOB, posting(apply_button(f"window.open('{ad}');window.open('{FORM_PAGE}')"))).page(FORM_PAGE, posting(form())).takes()
    o = world.go()
    assert not [x for x in o.ever if "course-advert" in x[2]], f"typed into the advert\n{o}"


def test_the_tab_of_the_form_closes_itself_after_the_form_left(world):  # noqa: F811
    world.page(JOB, posting(apply_button(f"window.open('{FORM_PAGE}')"))).page(FORM_PAGE, posting(form(then="window.close()"))).takes()
    o = world.go()
    assert o.state in ("sent", "not sure") and len(o.received) == 1, o


def test_a_frame_whose_thanks_stand_in_the_page_around_it(world):  # noqa: F811
    world.page(JOB, posting(f'<div id=w><iframe src="{FORM_PAGE}" width=900 height=700></iframe></div>')).page(FORM_PAGE, posting(form(then=f"parent.document.getElementById('w').innerHTML='<h2>{THANKS}</h2>'"))).takes()
    was_sent(world.go())


def test_a_frame_that_arrives_six_seconds_after_apply(world):  # noqa: F811
    world.page(JOB, posting(apply_button(f"setTimeout(()=>{{document.getElementById('w').innerHTML='<iframe src={FORM_PAGE} width=900 height=700></iframe>'}},6000)") + "<div id=w></div>")).page(FORM_PAGE, posting(form())).takes()
    was_sent(world.go())


@pytest.mark.parametrize("delay", [4, 12])
def test_a_slow_page_after_a_plain_post(world, delay):  # noqa: F811
    world.page(JOB, posting(form(native=True))).takes(reply=html(f"<h2>{THANKS}</h2>"), delay=delay)
    o = world.go()
    assert o.state in ("sent", "not sure") and len(o.received) == 1, o


def test_a_slow_page_behind_apply_is_not_pressed_twice(world):  # noqa: F811
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, posting(form()), delay=9).takes()
    o = world.go()
    assert world.asked_for("/apply/4711", "GET") <= 2 and (o.state == "not sent" and not o.received or was_sent(o)), o

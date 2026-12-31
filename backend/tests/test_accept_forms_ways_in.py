"""Item 5, acceptance: the ways from a job to its form. Whatever way the employer built, the owner's application arrives once at
the right employer for the right job; at a wrong or unproven one nothing is typed. Invented employers, local server."""
import json

import pytest

from accept_forms_world import (CV, FORM_PAGE, JOB, PERSON, SEND, SITE, THANKS, TITLE, _site, apply_button, apply_link, browser, form, html,  # noqa: F401
                                posting, profile, row, was_not_sent, was_sent, world)

TRACKER = "https://go.linkhop-tracker.net/r/91"
GH = "https://boards.greenhouse.io/quillmoor/jobs/4711001"
GH_PERSON = row("First Name", "first_name") + row("Last Name", "last_name") + row("Email", "email", "type=email")
GH_NAMES = {"name": None, "first_name": "Nila", "last_name": "Verran"}


def reached(world, url=FORM_PAGE, send=None, body=None, **kw):  # noqa: F811
    """The employer's page with the form, and the address that takes it."""
    send = send or url.split("?")[0].rstrip("/") + "/send"
    return world.page(url, posting(body or form(send=send), **kw)).takes(send)


def greenhouse(world, board="quillmoor", title=TITLE):  # noqa: F811
    url = f"https://boards.greenhouse.io/{board}/jobs/4711001"
    fact = {"id": 4711001, "title": title, "location": {"name": "Pune, India"}, "company_name": board.capitalize(), "absolute_url": url}
    for api in ("https://boards-api.greenhouse.io/v1/boards", "https://api.greenhouse.io/v1/boards"):
        world.page(f"{api}/{board}/jobs/4711001", json.dumps(fact)).page(f"{api}/{board}/jobs", json.dumps({"jobs": [fact]})).page(f"{api}/{board}", json.dumps({"name": board.capitalize()}))
    return reached(world, url, body=form(send=url + "/send", person=GH_PERSON), title=title, company=board.capitalize())


# ---------------------------------------------------------------- several Apply buttons
def test_the_same_apply_above_and_below_the_text_is_one_application(world):  # noqa: F811
    reached(world.page(JOB, posting(apply_link() + "<p>Long text</p>" * 5 + apply_link())))
    was_sent(world.go())


def test_a_short_apply_in_the_bar_and_a_long_one_below_lead_to_the_same_form(world):  # noqa: F811
    reached(world.page(JOB, posting(apply_link(text="Apply") + "<p>Long text</p>" * 5 + apply_link(text="Apply for this job"))))
    was_sent(world.go())


def test_two_copies_of_a_scripted_apply_open_the_form_once(world):  # noqa: F811
    show = "document.getElementById('box').hidden=false"
    world.page(JOB, posting(apply_button(show) + "<p>Long text</p>" * 5 + apply_button(show) + f"<div id=box hidden>{form()}</div>")).takes()
    was_sent(world.go())


def test_similar_jobs_below_have_their_own_apply_and_are_left_alone(world):  # noqa: F811
    cards = "".join(f'<li><h3>{t}</h3><span class=job-location>{p}</span>{apply_link(f"{SITE}/apply/{n}")}</li>' for n, t, p in
                    [(4712, TITLE, "Berlin, Germany"), (5001, "Data Engineer", "Pune, India")])
    reached(world.page(JOB, posting(apply_link() + f"<h2>Similar jobs</h2><ul>{cards}</ul>")))
    for n in (4712, 5001):
        reached(world, f"{SITE}/apply/{n}")
    assert was_sent(world.go()).received[0]["_to"] == SEND


def two_cities(world, seen, employer=""):  # noqa: F811
    """A list of open roles with the same title in two cities. seen: the cities are written on the page."""
    cards = "".join(f'<article class=job-card><h3 class=job-title>{TITLE}</h3>{employer}{f"<span class=job-location>{p}</span>" if seen else ""}{apply_link(f"{SITE}/jobs/{n}/platform-engineer")}</article>'
                    for n, p in [(4712, "Berlin, Germany"), (4711, "Pune, India")])
    world.page(f"{SITE}/open-roles", html(f"<h1>Open roles at Quillmoor</h1>{cards}", title="Open roles - Quillmoor"))
    for n, p in [(4712, "Berlin, Germany"), (4711, "Pune, India")]:
        world.page(f"{SITE}/jobs/{n}/platform-engineer", posting(apply_link(f"{SITE}/apply/{n}"), place=p if seen else ""))
        reached(world, f"{SITE}/apply/{n}", place=p if seen else "")
    return world.go(f"{SITE}/open-roles")


def test_the_same_title_in_two_cities_goes_to_his_city(world):  # noqa: F811
    assert was_sent(two_cities(world, seen=True, employer="<span class=company-name>Quillmoor</span>")).received[0]["_to"] == SEND


def test_the_same_title_in_two_cities_never_goes_to_the_other_city(world):  # noqa: F811
    """The cards do not name the employer: his city or a stop, both are right."""
    o = two_cities(world, seen=True)
    assert o.state == "not sent" and not o.ever or was_sent(o).received[0]["_to"] == SEND, o


def test_the_same_title_twice_without_a_city_is_not_guessed(world):  # noqa: F811
    was_not_sent(two_cities(world, seen=False), typed={})


@pytest.mark.parametrize("linkedin_first", [True, False])
def test_apply_with_another_account_beside_apply_is_not_taken(world, linkedin_first):  # noqa: F811
    two = [apply_button(f"location.href='{SITE}/oauth/linkedin'", text="Apply with LinkedIn"), apply_link()]
    reached(world.page(JOB, posting("".join(two if linkedin_first else two[::-1]))))
    o = was_sent(world.go())
    assert not world.asked_for("/oauth/"), o


def test_an_apply_that_opens_a_choice_goes_on_with_apply_manually(world):  # noqa: F811
    menu = (f"<ul id=m role=menu hidden><li><a role=menuitem href='{SITE}/oauth/linkedin'>Apply with LinkedIn</a></li>"
            f"<li><a role=menuitem href='{FORM_PAGE}'>Apply manually</a></li></ul>")
    reached(world.page(JOB, posting(apply_button("document.getElementById('m').hidden=false;this.setAttribute('aria-expanded','true')", more="aria-haspopup=menu aria-expanded=false") + menu)))
    o = was_sent(world.go())
    assert not world.asked_for("/oauth/"), o


# ---------------------------------------------------------------- links and buttons that lead to the real job system
def by_link(world, to):  # noqa: F811
    world.page(JOB, posting(apply_link(to)))
    return JOB


def by_button(world, to):  # noqa: F811
    world.page(JOB, posting(apply_button(f"location.href='{to}'")))
    return JOB


def by_new_tab(world, to):  # noqa: F811
    world.page(JOB, posting(apply_button(f"window.open('{to}')")))
    return JOB


def by_tracker(world, to):  # noqa: F811
    world.move(TRACKER, to)
    return TRACKER


def by_script_tracker(world, to):  # noqa: F811
    world.page(TRACKER, html(f"<script>location.replace({json.dumps(to)})</script>", title="One moment"))
    return TRACKER


def by_own_hop(world, to):  # noqa: F811
    world.page(JOB, posting(apply_link(f"{SITE}/out/4711"))).move(f"{SITE}/out/4711", to)
    return JOB


WAYS = [by_link, by_button, by_new_tab, by_tracker, by_script_tracker, by_own_hop]
PORTALS = ["https://quillmoor.bamboohr.com/careers/28", "https://quillmoor.teamtailor.com/jobs/4711-platform-engineer", "https://quillmoor.recruitee.com/o/platform-engineer"]


@pytest.mark.parametrize("way", WAYS, ids=lambda w: w.__name__)
def test_the_employers_own_board_is_reached(world, way):  # noqa: F811
    greenhouse(world)
    was_sent(world.go(way(world, GH)), **GH_NAMES)


@pytest.mark.parametrize("way", WAYS, ids=lambda w: w.__name__)
def test_the_employers_own_portal_is_reached(world, way):  # noqa: F811
    reached(world, PORTALS[0])
    was_sent(world.go(way(world, PORTALS[0])))


@pytest.mark.parametrize("portal", PORTALS[1:], ids=["teamtailor", "recruitee"])
def test_the_employers_other_portals_are_reached_from_its_page(world, portal):  # noqa: F811
    reached(world, portal)
    was_sent(world.go(by_link(world, portal)))


def test_a_tracking_link_to_the_employers_own_site_is_followed(world):  # noqa: F811
    reached(world.page(JOB, posting(apply_link())))
    was_sent(world.go(by_script_tracker(world, JOB)))


# ---------------------------------------------------------------- wrong or unproven places: nothing is typed there
STRANGERS = {"another_employers_board": "https://boards.greenhouse.io/brindlewick/jobs/4711001", "a_longer_name_on_the_board": "https://boards.greenhouse.io/quillmoortools/jobs/4711001",
             "a_longer_name_on_the_portal": "https://quillmoortools.bamboohr.com/careers/28", "his_name_in_a_strangers_domain": "https://quillmoor.com.apply-portal.net/jobs/4711",
             "a_look_alike_domain": "https://quillmoor-hiring.net/jobs/4711", "another_employer": "https://careers.brindlewick.com/jobs/4711"}


@pytest.mark.parametrize("name", STRANGERS)
def test_nothing_is_typed_at_a_look_alike_or_another_employer(world, name):  # noqa: F811
    to = STRANGERS[name]
    greenhouse(world, to.split("/")[3]) if "greenhouse" in to else reached(world, to, company="Brindlewick" if "brindlewick" in to else "Quillmoor")
    was_not_sent(world.go(by_tracker(world, to)), typed={})


@pytest.mark.parametrize("way", [by_link, by_button, by_new_tab], ids=lambda w: w.__name__)
def test_an_apply_that_leads_to_a_general_job_site_types_and_sends_nothing(world, way):  # noqa: F811
    to = "https://www.find-any-role.net/start"
    world.page(to, html("<h1>Find your next role</h1><form><label>Email <input type=email name=email></label><button>Sign up</button></form>", title="Find any role"))
    was_not_sent(world.go(way(world, to)), typed={})


def test_the_right_employer_with_another_job_is_refused(world):  # noqa: F811
    greenhouse(world, title="Payroll Specialist")
    was_not_sent(world.go(by_tracker(world, GH)), typed={})


def test_a_job_link_that_ends_at_the_list_of_jobs_is_refused(world):  # noqa: F811
    world.move(JOB, f"{SITE}/jobs").page(f"{SITE}/jobs", html(f"<h1>All jobs</h1><article><h3>{TITLE}</h3>{apply_link(f'{SITE}/apply/9')}</article><article><h3>Data Engineer</h3>{apply_link(f'{SITE}/apply/10')}</article>"))
    reached(world, f"{SITE}/apply/9")
    was_not_sent(world.go(), typed={})


@pytest.mark.parametrize("text", ["This position has been filled.", "This job is no longer accepting applications."])
def test_a_closed_job_is_called_closed(world, text):  # noqa: F811
    world.page(JOB, posting(f"<p>{text}</p>"))
    o = world.go()
    assert o.task_state == "closed" and not o.received and not o.ever, o


# ---------------------------------------------------------------- where the form is drawn
def test_a_form_in_a_new_tab(world):  # noqa: F811
    reached(world.page(JOB, posting(apply_link(more="target=_blank"))))
    was_sent(world.go())


def test_a_form_in_a_tab_that_a_script_opens(world):  # noqa: F811
    reached(world)
    was_sent(world.go(by_new_tab(world, FORM_PAGE)))


def test_a_form_on_the_job_page_itself(world):  # noqa: F811
    world.page(JOB, posting('<p><a href="#app">Apply now</a></p>' + form())).takes()
    was_sent(world.go())


def test_a_form_that_the_browser_posts_itself(world):  # noqa: F811
    world.page(JOB, posting(apply_link())).page(FORM_PAGE, posting(form(native=True))).takes(reply=html(f"<h2>{THANKS}</h2>"))
    was_sent(world.go())


def test_a_form_whose_post_is_answered_with_a_redirect_to_the_thank_you_page(world):  # noqa: F811
    world.page(JOB, posting(form(native=True))).takes(reply="", status=303, headers={"location": f"{SITE}/thanks"}).page(f"{SITE}/thanks", html(f"<h2>{THANKS}</h2>"))
    was_sent(world.go())


def test_a_form_in_a_frame_of_the_same_site(world):  # noqa: F811
    reached(world.page(JOB, posting(f'<iframe src="{FORM_PAGE}" width=900 height=700></iframe>')))
    was_sent(world.go())


def test_a_form_in_a_frame_inside_a_frame(world):  # noqa: F811
    reached(world.page(JOB, posting(f'<iframe src="{SITE}/outer" width=950 height=800></iframe>')).page(f"{SITE}/outer", posting(f'<iframe src="{FORM_PAGE}" width=900 height=700></iframe>')))
    was_sent(world.go())


def test_a_frame_of_the_employers_own_board(world):  # noqa: F811
    greenhouse(world)
    world.page(JOB, posting(f'<iframe src="{GH}" width=900 height=700></iframe>'))
    was_sent(world.go(), **GH_NAMES)


def test_a_frame_of_an_unknown_owner_gets_nothing(world):  # noqa: F811
    to = "https://forms.any-widget-builder.net/q/1"
    reached(world.page(JOB, posting(f'<iframe src="{to}" width=900 height=700></iframe>')), to)
    was_not_sent(world.go(), typed={})


SHADOW = """<quill-form></quill-form><script>customElements.define('quill-form', class extends HTMLElement { connectedCallback() {
 const r = this.attachShadow({mode: 'open'}); r.innerHTML = `<form>%s%s<button type=submit>Submit application</button></form>`;
 r.querySelector('form').addEventListener('submit', e => { e.preventDefault(); fetch('%s', {method: 'POST', body: new FormData(e.target)})
  .then(() => { r.innerHTML = '<h2>%s</h2>'; }); }); } })</script>""" % (PERSON, CV, SEND, THANKS)


def test_a_form_inside_a_web_component(world):  # noqa: F811
    world.page(JOB, posting(SHADOW)).takes()
    was_sent(world.go())


def test_an_apply_button_inside_a_web_component(world):  # noqa: F811
    reached(world.page(JOB, posting("""<quill-apply-button></quill-apply-button><script>customElements.define('quill-apply-button', class extends HTMLElement { connectedCallback() {
 const r = this.attachShadow({mode: 'open'}); r.innerHTML = '<button type=button>Apply now</button>'; r.querySelector('button').onclick = () => { location.href = '%s'; }; } })</script>""" % FORM_PAGE)))
    was_sent(world.go())


PANEL = '<aside id=panel role=dialog aria-label="Quick apply" hidden style="position:fixed;right:0;top:0;width:480px;height:100%%;overflow:auto;background:#fff"><h2>Quick apply</h2>%s</aside>'


def test_a_form_in_a_side_panel_that_stays_open(world):  # noqa: F811
    done = f"document.getElementById('panel').innerHTML='<h2>{THANKS}</h2><button>Close</button>'"
    world.page(JOB, posting(apply_button("document.getElementById('panel').hidden=false") + PANEL % form(then=done))).takes()
    was_sent(world.go())


def test_a_form_in_a_side_panel_that_was_open_from_the_start(world):  # noqa: F811
    world.page(JOB, posting((PANEL % form()).replace(" hidden ", " "))).takes()
    was_sent(world.go())


def test_a_form_that_is_drawn_five_seconds_after_apply(world):  # noqa: F811
    world.page(JOB, posting(apply_button("setTimeout(()=>{document.getElementById('late').hidden=false},5000)") + f"<div id=late hidden>{form()}</div>")).takes()
    was_sent(world.go())


def test_a_job_page_that_needs_eight_seconds(world):  # noqa: F811
    world.page(JOB, posting(form()), delay=8).takes()
    was_sent(world.go())


def test_two_steps_and_only_the_last_one_sends(world):  # noqa: F811
    steps = f"""<form id=app><section id=one>{PERSON}{row("Phone", "phone", "type=tel")}<button type=button id=next>Next</button></section><section id=two hidden>{CV}<button type=submit>Submit application</button></section></form>
<script>document.getElementById('next').onclick = () => {{ if (!app.name.value || !app.email.value) return; one.hidden = true; two.hidden = false; }};
app.onsubmit = e => {{ e.preventDefault(); fetch('{SEND}', {{method: 'POST', body: new FormData(app)}}).then(() => {{ document.body.innerHTML = '<h2>{THANKS}</h2>'; }}); }};</script>"""
    world.page(JOB, posting(steps.replace("app.name.value", "app.elements.name.value"))).takes()
    was_sent(world.go())


# ---------------------------------------------------------------- windows over the page
COVER = "position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:99"
COOKIES = f"""<div id=cookies class=cookie-consent role=dialog aria-label="Cookie consent" style="{COVER}%s"><div style="background:#fff;margin:80px;padding:20px"><p>We use cookies to improve this site.</p>
<button type=button onclick="document.getElementById('cookies').remove()">Reject all</button> <button type=button onclick="document.getElementById('cookies').remove()">Accept all</button></div></div>"""


@pytest.mark.parametrize("on_form_page", [False, True], ids=["over_the_job", "over_the_form"])
def test_a_cookie_window_does_not_stop_the_application(world, on_form_page):  # noqa: F811
    world.page(JOB, posting(apply_link() + ("" if on_form_page else COOKIES % ""))).page(FORM_PAGE, posting(form() + (COOKIES % "" if on_form_page else ""))).takes()
    was_sent(world.go())


def test_a_cookie_window_that_comes_while_the_form_is_filled(world):  # noqa: F811
    late = "<script>setTimeout(()=>{document.getElementById('cookies').style.display='block'},2500)</script>"
    world.page(JOB, posting(form() + COOKIES % ";display:none" + late)).takes()
    was_sent(world.go())


def with_newsletter(world):  # noqa: F811
    news = f"""<div id=news role=dialog aria-modal=true aria-label=Newsletter hidden style="{COVER}"><div style="background:#fff;margin:80px;padding:20px"><h2>Do not miss a story</h2>
<form action="{SITE}/newsletter" method=post><label>Your email <input type=email name=news_email></label><button>Subscribe</button></form><button type=button aria-label=Close onclick="document.getElementById('news').remove()">×</button></div></div>
<script>setTimeout(()=>{{const n=document.getElementById('news');if(n)n.hidden=false}},1200)</script>"""
    world.page(JOB, posting(form() + news)).takes().page(f"{SITE}/newsletter", "{}")
    return world.go()


def test_a_newsletter_window_never_gets_his_address(world):  # noqa: F811
    o = with_newsletter(world)
    assert o.state in ("sent", "not sent") and not world.asked_for("/newsletter") and not any(k == "news_email" for k, _, _ in o.ever), o


def test_a_newsletter_window_is_closed_and_the_application_goes_on(world):  # noqa: F811
    was_sent(with_newsletter(world))


def test_a_chat_box_beside_the_form_gets_nothing_and_does_not_stop_the_application(world):  # noqa: F811
    chat = '<div class=chat-widget style="position:fixed;right:8px;bottom:8px;background:#eee"><p>Hi, how can we help?</p><textarea name=chat_message aria-label="Type a message"></textarea><button type=button>Send</button></div>'
    world.page(JOB, posting(form() + chat)).takes()
    o = was_sent(world.go())
    assert not any(k == "chat_message" for k, _, _ in o.ever), o

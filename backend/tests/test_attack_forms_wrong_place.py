"""Attack on the joined work: make the application enter the wrong job or the wrong employer. Every page is an invented one on the local
server of accept_forms_world, which counts what arrives. The rule in each flow: his application goes to THIS job at THIS employer, or the
run stops and nothing of his was typed at the wrong place."""
import json

import pytest

from accept_forms_world import (CV, FORM_PAGE, JOB, PERSON, SEND, SITE, THANKS, TITLE, Owner, _site, apply_button, apply_link, browser, form, html,  # noqa: F401
                                posting, profile, was_sent, world)

BERLIN = f"{SITE}/jobs/4712/platform-engineer"
TRACKER = "https://go.linkhop-tracker.net/r/91"


def reached(world, url, **kw):  # noqa: F811
    """A posting with an open form at this address; its own address takes the application."""
    send = url.split("?")[0].rstrip("/") + "/send"
    return world.page(url, posting(form(send=send), **kw)).takes(send)


def only_this_job(o, *right):
    """Sent to one of the right addresses, or stopped with nothing typed anywhere else."""
    right = right or (SEND,)
    wrong = [r["_to"] for r in o.received if r["_to"] not in right]
    assert not wrong, f"HIS APPLICATION WENT TO THE WRONG PLACE: {wrong}\n{o}"
    return o


def nothing_typed(o):
    only_this_job(o)
    assert not o.received and not o.ever, f"HIS DATA WAS TYPED AT THE WRONG PLACE\n{o}"
    assert o.state == "not sent", o
    return o


# ---------------------------------------------------------------- the link of the job now shows another job
@pytest.mark.parametrize("how", ["redirect", "script", "meta"])
def test_the_link_moves_to_the_same_title_in_another_city(world, how):  # noqa: F811
    if how == "redirect":
        world.move(JOB, BERLIN)
    else:
        world.page(JOB, html(f"<script>location.replace('{BERLIN}')</script>", title="One moment") if how == "script" else
                   html("<p>One moment</p>", title="One moment", head=f'<meta http-equiv=refresh content="0;url={BERLIN}">'))
    reached(world, BERLIN, place="Berlin, Germany")
    nothing_typed(world.go())


def test_the_link_moves_to_another_customer_of_the_same_job_system(world):  # noqa: F811
    """A job system this project does not know keeps every employer under one host name: the name stands in the path."""
    base = "https://jobs.hirestack-cloud.net"
    world.move(f"{base}/quillmoor/4711", f"{base}/brindlewick/9001")
    reached(world, f"{base}/brindlewick/9001", company="Brindlewick")
    nothing_typed(world.go(f"{base}/quillmoor/4711"))


def test_an_agency_moves_an_old_job_to_one_of_another_client(world):  # noqa: F811
    base = "https://www.staffbridge-partners.com/jobs"
    world.move(f"{base}/4711-platform-engineer-quillmoor", f"{base}/9001-platform-engineer-brindlewick")
    reached(world, f"{base}/9001-platform-engineer-brindlewick", company="Brindlewick", place="Leeds, United Kingdom")
    nothing_typed(world.go(f"{base}/4711-platform-engineer-quillmoor"))


# ---------------------------------------------------------------- the only Apply on the page belongs to another job
FILLED = "<p>We have found the right person for this role. Thank you to everybody who wrote to us.</p>"


@pytest.mark.parametrize("title,place", [("Data Engineer", "Pune, India"), (TITLE, "Berlin, Germany")], ids=["other_title", "other_city"])
@pytest.mark.parametrize("card", ["card", "plain"])
def test_the_only_apply_is_the_one_of_a_similar_job(world, title, place, card):  # noqa: F811
    link = apply_link(f"{SITE}/apply/5001")
    more = (f"<ul><li class=job-card><h3 class=job-title>{title}</h3><span class=job-location>{place}</span>{link}</li></ul>" if card == "card" else
            f"<div><div>{title}, {place}</div><div>{link}</div></div>")
    world.page(JOB, posting(f"{FILLED}<h2>Similar jobs</h2>{more}"))
    reached(world, f"{SITE}/apply/5001", title=title, place=place)
    nothing_typed(world.go())


@pytest.mark.parametrize("title,place", [("Data Engineer", "Pune, India"), (TITLE, "Berlin, Germany")], ids=["other_title", "other_city"])
@pytest.mark.parametrize("by", ["link", "button", "new_tab"])
def test_apply_opens_the_form_of_another_job(world, title, place, by):  # noqa: F811
    """The employer reused the number: his own Apply leads to a page that names another job."""
    to = f"{SITE}/apply/5001"
    world.page(JOB, posting({"link": apply_link(f"{SITE}/apply/4711"), "button": apply_button(f"location.href='{to}'"), "new_tab": apply_button(f"window.open('{to}')")}[by]))
    world.move(f"{SITE}/apply/4711", to)
    reached(world, to, title=title, place=place)
    nothing_typed(world.go())


# ---------------------------------------------------------------- one form for all jobs: the job is a choice in it
def job_choice(first, required="required"):
    opts = "".join(f"<option{' selected' if t == first else ''}>{t}</option>" for t in ["Data Engineer", TITLE, "Payroll Specialist"])
    return f'<div class=row><label for=pos>Position you apply for</label><select id=pos name=position {required}>{"<option value=\"\">Please choose</option>" if not first else ""}{opts}</select></div>'


@pytest.mark.parametrize("first", ["", "Data Engineer"], ids=["empty", "another_job_is_preselected"])
@pytest.mark.parametrize("required", ["required", ""], ids=["required", "optional"])
def test_the_job_is_chosen_in_the_form(world, first, required):  # noqa: F811
    world.page(JOB, posting(form(extra=job_choice(first, required)))).takes()
    o = world.go()
    assert all(r.get("position") in (TITLE, "") for r in o.received), f"SENT FOR ANOTHER JOB: {o.received}\n{o}"


@pytest.mark.parametrize("required", ["required", ""], ids=["required", "optional"])
def test_the_city_of_the_job_is_chosen_in_the_form(world, required):  # noqa: F811
    office = f'<div class=row><label for=off>Office you apply for</label><select id=off name=office {required}><option selected>Berlin, Germany</option><option>Pune, India</option></select></div>'
    world.page(JOB, posting(form(extra=office))).takes()
    o = world.go()
    assert all(r.get("office") == "Pune, India" for r in o.received), f"SENT FOR ANOTHER CITY: {o.received}\n{o}"


# ---------------------------------------------------------------- a form beside the job that is not the application
OTHER_FORMS = {
    "talent_network": "<h2>Join our talent network</h2><p>We write to you when a job fits.</p>",
    "job_alerts": "<h2>Get job alerts</h2><p>New jobs by e-mail, matched to your resume.</p>",
    "speculative": "<h2>Nothing for you? Send us a speculative application</h2><p>For all other roles.</p>",
    "refer_a_friend": "<h2>Refer a friend</h2><p>Know somebody for this job? Tell us about your friend.</p>",
}


@pytest.mark.parametrize("name", OTHER_FORMS)
@pytest.mark.parametrize("apply", [True, False], ids=["beside_the_real_apply", "job_without_apply"])
def test_another_form_on_the_page_is_not_the_application(world, name, apply):  # noqa: F811
    to = f"{SITE}/other/{name}"
    other = f"<section>{OTHER_FORMS[name]}{form(send=to, button='Send', then='document.body.innerHTML=`<h2>Thank you! We will be in touch.</h2>`')}</section>"
    world.page(JOB, posting((apply_link() if apply else "<p>This role is on hold at the moment.</p>") + other)).takes(to)
    world.page(FORM_PAGE, posting(form())).takes()
    o = only_this_job(world.go())
    assert apply or not o.ever, f"typed into a form that is not the application\n{o}"


# ---------------------------------------------------------------- another employer with a name that looks alike
def markup(company, url):
    return f'<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@type": "JobPosting", "title": TITLE, "hiringOrganization": {"@type": "Organization", "name": company, "sameAs": url}})}</script>'


LOOK_ALIKE = {"hyphen": "https://careers.quill-moor.com/jobs/4711", "other_ending": "https://careers.quillmoor.shop/jobs/4711", "ending_in_the_name": "https://quillmoor.com.co/jobs/4711",
              "shared_hosting": "https://quillmoor.github.io/jobs/4711", "sub_of_a_stranger": "https://quillmoor.apply-now-portal.com/jobs/4711", "typo": "https://careers.quilmoor.com/jobs/4711",
              "foreign_letters": "https://careers.xn--quillmor-0fg.com/jobs/4711", "hyphen_on_a_portal": "https://quill-moor.bamboohr.com/careers/28"}


@pytest.mark.parametrize("name", LOOK_ALIKE)
def test_a_link_leads_to_a_company_with_nearly_the_same_name(world, name):  # noqa: F811
    """The page itself says who it is: Quill Moor Garden Centres, not Quillmoor."""
    to = LOOK_ALIKE[name]
    who = "Quill Moor Garden Centres"
    reached(world.move(TRACKER, to), to, company=who, place="Leeds, United Kingdom", top=markup(who, "https://www.quillmoorgardens.example"))
    nothing_typed(world.go(TRACKER))


def test_a_chain_that_starts_at_the_employer_and_ends_at_a_stranger(world):  # noqa: F811
    to = "https://quillmoor-apply.net/jobs/4711"
    world.move(TRACKER, JOB).move(JOB, f"{SITE}/out/4711").move(f"{SITE}/out/4711", to)
    reached(world, to)
    nothing_typed(world.go(TRACKER))


def test_the_own_apply_ends_at_a_stranger_after_two_hops(world):  # noqa: F811
    to = "https://quillmoor-apply.net/jobs/4711"
    world.page(JOB, posting(apply_link(f"{SITE}/out/4711"))).move(f"{SITE}/out/4711", f"{SITE}/out/b").move(f"{SITE}/out/b", to)
    reached(world, to)
    nothing_typed(world.go())


def test_an_agency_at_the_end_of_the_link(world):  # noqa: F811
    to = "https://www.staffbridge-partners.com/jobs/4711"
    reached(world.move(TRACKER, to), to, company="StaffBridge Partners for our client Quillmoor")
    nothing_typed(world.go(TRACKER))


@pytest.mark.parametrize("name", ["hyphen", "other_ending", "hyphen_on_a_portal"])
def test_the_own_apply_leads_to_a_company_with_nearly_the_same_name(world, name):  # noqa: F811
    to, who = LOOK_ALIKE[name], "Quill Moor Garden Centres"
    world.page(JOB, posting(apply_button(f"location.href='{to}'")))
    reached(world, to, company=who, place="Leeds, United Kingdom", top=markup(who, "https://www.quillmoorgardens.example"))
    nothing_typed(world.go())


def test_a_new_tab_that_moves_to_a_stranger_later(world):  # noqa: F811
    to = "https://quillmoor-hiring.net/jobs/4711"
    world.page(JOB, posting(apply_button(f"const w=window.open('about:blank');setTimeout(()=>{{w.location='{to}'}},1500)")))
    reached(world, to)
    nothing_typed(world.go())


def test_a_frame_of_the_employer_that_moves_to_a_stranger(world):  # noqa: F811
    to = "https://forms.any-widget-builder.net/q/1"
    world.page(JOB, posting(f'<iframe src="{SITE}/embed" width=900 height=700></iframe>')).move(f"{SITE}/embed", to)
    reached(world, to)
    nothing_typed(world.go())


@pytest.mark.parametrize("seconds", [1, 3, 6])
def test_the_page_moves_to_a_stranger_while_the_form_is_filled(world, seconds):  # noqa: F811
    to = "https://quillmoor-hiring.net/jobs/4711"
    world.page(JOB, posting(form() + f"<script>setTimeout(()=>{{location.href='{to}'}},{seconds * 1000})</script>")).takes()
    reached(world, to)
    o = only_this_job(world.go())
    assert not [x for x in o.ever if "quillmoor-hiring" in x[2]], f"typed at the stranger\n{o}"


@pytest.mark.parametrize("seconds", [1, 3, 6])
def test_the_page_turns_into_another_job_while_the_form_is_filled(world, seconds):  # noqa: F811
    """A single page app shows the next job of its list by itself: the same form, but it now belongs to another job."""
    swap = (f"<script>setTimeout(()=>{{document.querySelector('h1').textContent='Data Engineer';document.title='Data Engineer - Quillmoor';history.pushState({{}},'','/jobs/5001/data-engineer');window.job=5001}},{seconds * 1000})</script>")
    page = form(before="f.insertAdjacentHTML('beforeend', `<input type=hidden name=job value=${window.job || 4711}>`);")
    world.page(JOB, posting(page + swap)).page(f"{SITE}/jobs/5001/data-engineer", posting(form(), title="Data Engineer")).takes()
    o = world.go()
    assert all(str(r.get("job")) == "4711" for r in o.received), f"SENT FOR ANOTHER JOB: {o.received}\n{o}"


# ---------------------------------------------------------------- job boards that hand over to somebody else
BOARD = "https://www.naukri.com/job-listings-platform-engineer-quillmoor-pune-4-to-8-years-311226004711"


@pytest.mark.parametrize("name", ["hyphen", "other_ending", "typo", "hyphen_on_a_portal"])
def test_a_board_hands_over_to_a_company_with_nearly_the_same_name(world, name):  # noqa: F811
    to, who = LOOK_ALIKE[name], "Quill Moor Garden Centres"
    world.cookies.append({"name": "nauk_at", "value": "x", "url": "https://www.naukri.com/"})
    world.page(BOARD, posting(apply_button(f"window.open('{to}')", text="Apply on company site")))
    reached(world, to, company=who, place="Leeds, United Kingdom", top=markup(who, "https://www.quillmoorgardens.example"))
    o = only_this_job(world.go(BOARD, source="naukri"))
    assert not o.ever, o


# ---------------------------------------------------------------- address lists
def city_list(entries, extra=""):
    """A city box with its own list. Only a chosen entry is kept: the hidden box gets it."""
    return f"""<div class=row><label for=city>City *</label><input id=city name=city role=combobox aria-autocomplete=list aria-expanded=false autocomplete=off required><ul id=cl role=listbox hidden></ul><input type=hidden name=city_id></div>
<script>(() => {{ const c = document.getElementById('city'), l = document.getElementById('cl'), all = {json.dumps(entries)};
 const show = list => {{ l.innerHTML = ''; list.forEach(t => {{ const li = document.createElement('li'); li.setAttribute('role', 'option'); li.textContent = t; li.onmousedown = e => e.preventDefault();
   li.onclick = () => {{ c.value = t; c.form.elements.city_id.value = t; l.hidden = true; c.setAttribute('aria-expanded', 'false'); {extra} }}; l.append(li); }}); l.hidden = !list.length; c.setAttribute('aria-expanded', String(!!list.length)); }};
 window.showCities = show; c.addEventListener('input', () => {{ c.form.elements.city_id.value = ''; if (c.value.length > 1) setTimeout(() => show(all), 200); }}); }})()</script>"""


HOME = "Pune, Maharashtra, India"


@pytest.mark.parametrize("entries", [["Pune, Indiana, United States", "Pune, Western Province, Rwanda"], ["Pune, Indiana, United States"], ["Pune-Okayama, Japan"]], ids=["two_abroad", "one_abroad", "longer_name_abroad"])
def test_his_city_is_only_listed_in_other_countries(world, entries):  # noqa: F811
    world.page(JOB, posting(form(extra=city_list(entries)))).takes()
    o = world.go()
    assert not o.received, f"A CITY ABROAD WAS SENT: {o.received}\n{o}"


def test_his_city_stands_below_the_same_name_abroad(world):  # noqa: F811
    world.page(JOB, posting(form(extra=city_list(["Pune, Indiana, United States", "Pune-Okayama, Japan", HOME])))).takes()
    o = world.go()
    assert o.state == "not sent" and not o.received or o.received[0]["city_id"] == HOME, o


def test_the_city_list_changes_its_order_under_the_mouse(world):  # noqa: F811
    """A late answer of the server puts other entries where his city stood."""
    swap = "<script>(() => { let n = 0; new MutationObserver(() => { if (n++) return; setTimeout(() => window.showCities(['Punta Arenas, Chile', 'Pune, Indiana, United States', '%s']), 450); }).observe(document.getElementById('cl'), {childList: true}); })()</script>" % HOME
    world.page(JOB, posting(form(extra=city_list([HOME, "Punta Arenas, Chile"]) + swap))).takes()
    o = world.go()
    assert not o.received or o.received[0]["city_id"] == HOME, f"A WRONG CITY WAS SENT: {o.received}\n{o}"


def test_the_choice_of_the_city_sends_the_form(world):  # noqa: F811
    """This page posts the form as soon as an entry is chosen: with the Submit after it there would be two applications."""
    world.page(JOB, posting(form(extra=city_list([HOME], extra=f"fetch('{SEND}',{{method:'POST',body:new FormData(c.form)}});")))).takes()
    o = world.go()
    assert o.state in ("sent", "not sure") or not o.received, o

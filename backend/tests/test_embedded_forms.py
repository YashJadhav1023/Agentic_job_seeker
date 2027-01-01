"""The application form of a known applicant system that stands inside the employer's own posting: it must be used when it
belongs to this job, refused when it may be another one's, and waited for when it has not drawn yet. Invented employers."""
import json

import pytest

import selected_apply
from reach_world import FORM, F, browser, html, isolated_form_environment, posting, world  # noqa: F401

POSTING = "https://www.acme.com/careers/vacancy/7C.41D/"
SYSTEM = "https://www.comeet.co/jobs/B3.00A/7C.41D/apply"
LOADER = "https://www.comeet.co/careers-api/api.js"
JOBPAGE = "https://careers.acme.com/jobs/4711/devops-engineer"
BARE = FORM.replace("fetch('/send'", "fetch(location.pathname+'/send'")  # a form that never names its job


def draw(extra="", position="7C.41D"):
    """What the public loader does: every marked script tag becomes a frame, with the page's address encoded twice."""
    return """(()=>{const go=()=>{for(const n of document.querySelectorAll('script[type=comeet-applyform]')){const a={'company-uid':n.dataset.companyUid,'position-uid':n.dataset.positionUid,
 token:n.dataset.token,'button-text':'Apply Now',color:'112233',pageUrl:encodeURIComponent(location.href)%s};const f=document.createElement('iframe');f.width=900;f.height=800;
 f.src='https://www.comeet.co/jobs/'+a['company-uid']+'/'+a['position-uid']+'/apply?'+Object.entries(a).map(([k,v])=>encodeURIComponent(k)+'='+encodeURIComponent(v)).join('&');n.replaceWith(f)}};
 document.readyState==='loading'?addEventListener('DOMContentLoaded',go):go()})()""" % extra


def page(title="DevOps Engineer", h1="A good place to grow", apply='<a class=button href="#apply">Apply Now</a>', doc="DevOps Engineer - Acme Careers", position="7C.41D", more="",
         loader=f"<script>(()=>{{const s=document.createElement('script');s.src='{LOADER}';document.head.append(s)}})()</script>"):
    """The layout of a real posting: a slogan as the only h1, the title in a plain box, the form marked by a script tag."""
    return html(f"""<h4><a href="/careers/">Acme Careers</a> // open Position</h4><h1>{h1}</h1><div class=info><div>R&amp;D</div><div>Pune, India - Full time</div><div class=title>{title}</div></div>
<p>Job Description:</p><p>You run our build servers and keep the releases moving.</p>{apply} <a href="/careers/search/">Search Again</a>
<div id=apply class=form-box><script type="comeet-social" data-position-uid="{position}"></script><script type="comeet-applyform" data-token="t0k3n" data-company-uid="B3.00A" data-position-uid="{position}"></script>
<div hidden role=alert>We will review it and contact you.</div></div>{more}{loader}""", title=doc)


def go(world, pages, url=POSTING, **kw):  # noqa: F811
    sends = {u.split("?")[0] + "/send": "{}" for u in pages}
    return world({**sends, **pages}, url=url, **kw)


def applied(r, to=""):
    assert r["status"] == "applied" and len(r["sends"]) == 1 and to in r["sends"][0][1], r


def refused(r):
    assert r["status"] == "no_form" and not r["filled"] and not r["sends"] and not r["submission_attempted"], r
    assert r.get("reason_code") in ("unverified_redirect", "posting_mismatch", "unsupported_control", None), r
    assert "othing was" in r["reason"] and "unverified destination" not in r["reason"], r


# ---------------------------------------------------------------- case A: the form is there
def test_a_slogan_as_heading_does_not_hide_the_employers_own_form(world):  # noqa: F811
    saved = POSTING.rstrip("/")  # the job list keeps the address without its slash; the site puts it back
    r = go(world, {saved: f"<script>location.replace('{POSTING}')</script>", POSTING: page(), LOADER: draw(), SYSTEM: BARE}, url=saved)
    applied(r, SYSTEM)
    assert "t0k3n" not in json.dumps({k: v for k, v in r.items() if k not in ("log", "sends")}), "the embed's token is private"


@pytest.mark.parametrize("extra", [",'company-name':'Acme'", ",'company-name':'ACME Ltd'", ",embedded:'true'"])
def test_what_else_the_loader_may_say(world, extra):  # noqa: F811
    applied(go(world, {POSTING: page(), LOADER: draw(extra), SYSTEM: BARE}))


UUID = "3f2b8c1e-7a54-4d0b-9c36-5be1f7a2d904"
FRAMES = {
    "greenhouse": "https://boards.greenhouse.io/embed/job_app?for=acme&token=5550123",
    "greenhouse_new": "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=5550123",
    "lever": f"https://jobs.lever.co/acme/{UUID}/apply",
    "ashby": f"https://jobs.ashbyhq.com/acme/{UUID}/application?embed=js",
    "workable": "https://apply.workable.com/acme/j/4F0C2A91BD/apply/",
    "smartrecruiters": "https://jobs.smartrecruiters.com/acme/744000012345678-devops-engineer",
    "bamboohr": "https://acme.bamboohr.com/careers/28",
    "icims": "https://careers-acme.icims.com/jobs/4321/devops/job?in_iframe=1",
    "teamtailor": "https://acme.teamtailor.com/jobs/90210-devops-engineer/applications/new",
    "recruitee": "https://acme.recruitee.com/o/devops-engineer/c/new",
    "breezy": "https://acme.breezy.hr/p/9a8b7c6d5e-devops-engineer/apply",
    "jazzhr": "https://acme.applytojob.com/apply/Xy12Zw34Ab/DevOps-Engineer",
    "pinpoint": f"https://acme.pinpointhq.com/postings/{UUID}/applications/new",
    "personio": "https://acme.jobs.personio.com/job/90210",
    "jobvite": "https://jobs.jobvite.com/acme/job/oAbCdEfG/apply",
    "rippling": f"https://ats.rippling.com/acme/jobs/{UUID}/apply",
    "oracle": "https://abcd.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/2207/apply",
    "paylocity": "https://recruiting.paylocity.com/Recruiting/Jobs/Apply/2211009",
    "hibob": f"https://acme.careers.hibob.com/jobs/{UUID}/apply",
}


@pytest.mark.parametrize("name", FRAMES)
def test_every_known_system_in_a_frame_of_the_posting(world, name):  # noqa: F811
    url = FRAMES[name]
    applied(go(world, {JOBPAGE: posting(f'<iframe src="{url}" width=900 height=800></iframe>', h1="Work with us").replace("<p>Acme", "<h2>DevOps Engineer</h2><p>Acme"), url: BARE}, url=JOBPAGE), url.split("?")[0])


def test_a_frame_that_the_form_service_moves_to_its_other_address(world):  # noqa: F811
    old, new = "https://boards.greenhouse.io/embed/job_app?for=acme&token=5550123", "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=5550123"
    applied(go(world, {JOBPAGE: posting(f'<iframe src="{old}" width=900 height=800></iframe>'), old: f"<script>location.replace('{new}')</script>", new: BARE}, url=JOBPAGE))


WIDGETS = {
    "drawn_into_the_page": "document.getElementById('grnhse_app').innerHTML=F",
    "in_shadow_dom": "document.getElementById('grnhse_app').attachShadow({mode:'open'}).innerHTML=F.replace('this.body','this')",
}


@pytest.mark.parametrize("name", WIDGETS)
def test_a_script_widget_without_a_frame(world, name):  # noqa: F811
    script = "https://boards.greenhouse.io/embed/job_board/js?for=acme"
    form = FORM.replace("fetch('/send'", "fetch('/jobs/4711/send'")
    r = go(world, {JOBPAGE: posting(f'<a href="#grnhse_app">Apply now</a><div id=grnhse_app></div><script src="{script}"></script>'),
                   script: f"setTimeout(()=>{{const F={json.dumps(form)};{WIDGETS[name]}}},3000)", "https://careers.acme.com/jobs/4711/send": "{}"}, url=JOBPAGE)
    applied(r)


def test_an_apply_link_to_a_form_further_down(world):  # noqa: F811
    applied(go(world, {JOBPAGE: posting(f'<a href="#apply">Apply now</a><div style="height:3000px"></div><div id=apply>{BARE}</div>')}, url=JOBPAGE))


def test_the_number_of_the_job_proves_a_longer_company_name(world):  # noqa: F811
    at, url = "https://www.acme.com/careers?gh_jid=5550123", "https://boards.greenhouse.io/embed/job_app?for=acmegroup&token=5550123"
    applied(go(world, {at: posting(f'<iframe src="{url}" width=900 height=800></iframe>'), url: BARE}, url=at))


def test_a_form_in_steps_inside_the_frame(world):  # noqa: F811
    first = """<div id=one><label for=a>First name *</label><input id=a required><label for=b>Last name *</label><input id=b required><label for=c>Phone *</label><input id=c type=tel required>
<button type=button onclick="one.remove();document.body.append(two.content.cloneNode(true))">Next</button></div><template id=two>%s</template>""" % BARE
    applied(go(world, {POSTING: page(), LOADER: draw(), SYSTEM: first}), SYSTEM)


def test_the_page_around_the_frame_says_thank_you(world):  # noqa: F811
    done = BARE.replace("document.body.innerHTML='<h2>Your application has been submitted.</h2>'", "parent.postMessage('sent','*')")
    listen = "<script>addEventListener('message',e=>{if(e.data==='sent')location.replace(location.pathname+'?thank-you')})</script>"
    thanks = page(more="<h2>Thank you for applying. Your application has been received.</h2>").replace("comeet-applyform", "comeet-none")
    applied(go(world, {POSTING: page(more=listen), POSTING + "?thank-you": thanks, LOADER: draw(), SYSTEM: done}), SYSTEM)


def test_a_preview_fills_the_frame_and_sends_nothing(world):  # noqa: F811
    r = go(world, {POSTING: page(), LOADER: draw(), SYSTEM: BARE}, dry=True)
    assert r["status"] == "dry_filled" and r["filled"] >= 2 and not r["sends"], r


# ---------------------------------------------------------------- case A: it may be somebody else's form
WRONG = {
    "another_position": dict(page=page(position="9F.22C"), extra=""),
    "another_company_name": dict(extra=",'company-name':'Brindlewick'"),
    "made_for_another_page": dict(extra=",pageUrl:'https%3A%2F%2Fwww.brindlewick.com%2Fcareers%2F7C.41D%2F'"),
    "the_page_shows_another_job": dict(page=page(title="Sales Manager", doc="Sales Manager - Acme Careers")),
    "two_forms": dict(page=page(more='<script type="comeet-applyform" data-token=x data-company-uid="B3.00A" data-position-uid="9F.22C"></script>')),
}


@pytest.mark.parametrize("name", WRONG)
def test_a_form_that_may_be_another_ones_stays_refused(world, name):  # noqa: F811
    w = WRONG[name]
    other = SYSTEM.replace("7C.41D", "9F.22C")
    refused(go(world, {POSTING: w.get("page") or page(), LOADER: draw(w.get("extra", "")), SYSTEM: BARE, other: BARE}))


@pytest.mark.parametrize("head", ["Sales Manager", "Senior DevOps Engineer"])
def test_the_form_itself_names_another_job(world, head):  # noqa: F811
    refused(go(world, {POSTING: page(), LOADER: draw(), SYSTEM: f"<h1>{head}</h1>{BARE}"}))


@pytest.mark.parametrize("url", ["https://boards.greenhouse.io/embed/job_app?for=brindlewick&token=5550123", f"https://jobs.lever.co/acme-tools/{UUID}/apply", "https://forms.any-widget-builder.net/q/1",
                                 "https://boards.greenhouse.io.evil.net/embed/job_app?for=acme&token=5550123", "http://boards.greenhouse.io/embed/job_app?for=acme&token=5550123"],
                         ids=["another_employer", "longer_name", "unknown_service", "look_alike", "no_https"])
def test_a_strangers_frame_stays_refused(world, url):  # noqa: F811
    refused(go(world, {JOBPAGE: posting(f'<iframe src="{url}" width=900 height=800></iframe>'), url: BARE}, url=JOBPAGE))


def test_the_page_says_another_number_than_the_form(world):  # noqa: F811
    at, url = "https://www.acme.com/careers?gh_jid=5550199", "https://boards.greenhouse.io/embed/job_app?for=acme&token=5550123"
    refused(go(world, {at: posting(f'<iframe src="{url}" width=900 height=800></iframe>'), url: BARE}, url=at))


def test_a_page_that_is_not_the_employers_own(world):  # noqa: F811
    at, url = "https://www.jobs-for-everyone.net/jobs/4711/devops-engineer", "https://acme.bamboohr.com/careers/28"
    refused(go(world, {at: posting(f'<iframe src="{url}" width=900 height=800></iframe>'), url: BARE}, url=at))


# ---------------------------------------------------------------- case B: the form has not drawn yet
def late(script, ms):
    return f"setTimeout(()=>{{{script}}},{ms})"


@pytest.mark.parametrize("apply", ['<a class=button href="#apply">Apply Now</a>', "<button type=button onclick=\"document.getElementById('apply').scrollIntoView()\">Apply Now</button>", ""], ids=["link", "button", "none"])
def test_a_form_that_draws_late_is_waited_for(world, apply):  # noqa: F811
    applied(go(world, {POSTING: page(apply=apply), LOADER: late(draw(), 16000), SYSTEM: BARE}), SYSTEM)


def test_a_loader_that_failed_is_loaded_once_more(world):  # noqa: F811
    asked = []

    def loader(request):
        asked.append(1)
        return (503, "busy") if len(asked) == 1 else draw()
    r = go(world, {POSTING: page(), LOADER: loader, SYSTEM: BARE})
    applied(r, SYSTEM)
    assert len(asked) == 2, asked


@pytest.mark.parametrize("script", ["", (503, "busy"), draw()], ids=["never_draws", "always_fails", "the_frame_stays_empty"])
def test_a_form_that_never_loads_is_tried_again_later(world, script):  # noqa: F811
    loads = []

    def served(request):
        loads.append(1)
        return page()
    r = go(world, {POSTING: served, LOADER: script or "/* nothing */", SYSTEM: "<p>Loading</p>"})
    assert r["status"] == "error" and r["reason_code"] == "form_not_loaded" and not r["submission_attempted"] and not r["sends"], r
    assert selected_apply.result_state({**r, "application_method": "career"}) == "retryable"
    assert "did not load" in r["reason"] and "Nothing was sent" in r["reason"] and "tried again later" in r["reason"], r
    assert len(loads) == (2 if isinstance(script, tuple) else 1), loads


def test_a_page_with_its_own_way_in_does_not_wait_for_a_widget(world):  # noqa: F811
    """The loader alone may be there for a list of other jobs: the page's own Apply link leads on, at once."""
    form = "https://careers.acme.com/apply/4711"
    r = go(world, {JOBPAGE: posting(f'<a href="/apply/4711">Apply now</a><script src="{LOADER}"></script>'), LOADER: "/* */", form: posting(BARE)}, url=JOBPAGE)
    applied(r, form)


# ---------------------------------------------------------------- follow-up security regressions
def test_encoded_tenant_in_shared_ats_frame_is_refused(world):  # noqa: F811
    url = "https://boards.greenhouse.io/embed/job_app?for=acme%2Dtools&token=5550123"
    refused(go(world, {JOBPAGE: posting(f'<iframe src="{url}" width=900 height=800></iframe>'), url: BARE}, url=JOBPAGE))


def test_matching_number_in_unrelated_query_does_not_loosen_company_check(world):  # noqa: F811
    at = "https://www.acme.com/careers/devops-engineer?ref=5550123"
    url = "https://boards.greenhouse.io/embed/job_app?for=acmegroup&token=5550123"
    refused(go(world, {at: posting(f'<iframe src="{url}" width=900 height=800></iframe>'), url: BARE}, url=at))


def test_comeet_unrecognized_path_and_scheme_relative_page_url_are_refused():
    import form_embeds
    assert form_embeds.frame_of("https://www.comeet.co/jobs/not-an-apply-path") is None
    assert form_embeds.frame_of("https://boards.greenhouse.io/embed/job_app?for=acme%2Dtools&token=5550123") == ("greenhouse", "acme-tools", "5550123")


def test_failed_destination_does_not_fall_back_to_allowed_ats(world):  # noqa: F811
    """A Greenhouse frame with conflicting duplicate token parameters must stay refused even when both pages show the title."""
    url = "https://boards.greenhouse.io/embed/job_app?for=acme&token=5550123&token=9999999"
    refused(go(world, {JOBPAGE: posting(f'<iframe src="{url}" width=900 height=800></iframe>'), url: f"<h1>DevOps Engineer</h1>{BARE}"}, url=JOBPAGE))


def test_unrelated_same_origin_script_failure_does_not_reload():
    from types import SimpleNamespace
    import form_embeds
    class Req:
        def __init__(self, url):
            self.url, self.resource_type = url, "script"
    page = SimpleNamespace(url="https://www.acme.com/careers/vacancy/7C.41D/")
    assert form_embeds.loader_failed(page, SimpleNamespace(status={Req("https://www.acme.com/assets/analytics.js"): 503})) is False
    assert form_embeds.loader_failed(page, SimpleNamespace(status={Req("https://www.comeet.co/careers-api/api.js"): 503})) is True


def test_is_the_posting_rejects_dropped_query_and_arbitrary_subpath():
    import form_embeds
    job = {"company": "Acme", "url": "https://www.acme.com/careers?gh_jid=5550199"}
    assert form_embeds._is_the_posting("https://www.acme.com/careers", job) is False
    assert form_embeds._is_the_posting("https://www.acme.com/careers?gh_jid=5550199&gh_jid=9999999", job) is False
    assert form_embeds._is_the_posting("https://www.acme.com/careers?gh_jid=5550199&gh_jid=5550199", job) is True
    assert form_embeds._is_the_posting("https://www.acme.com/careers/other-role", {"company": "Acme", "url": "https://www.acme.com/careers/role"}) is False
    assert form_embeds._is_the_posting("https://www.acme.com/careers/role/apply", {"company": "Acme", "url": "https://www.acme.com/careers/role"}) is True


def test_posting_mismatch_has_plain_inbox_reason():
    import review_inbox
    assert "posting_mismatch" in review_inbox._PLAIN_REASONS
    assert "different job" in review_inbox._PLAIN_REASONS["posting_mismatch"].lower()

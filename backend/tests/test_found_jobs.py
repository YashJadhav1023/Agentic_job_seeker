"""Good jobs are not put aside because a link was not looked up yet, the employer check knows how names are really written,
and what the owner sees says what happened and what happens next."""
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

import autopilot
import career_discovery as cd
import career_page_finder
import career_resolve as cr
import core
import requests
import review_inbox
import server
from found_jobs_kit import lookups  # noqa: F401 - pytest fixture

SRE = "Site Reliability Engineer"
UUID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def go(name):
    return f"https://freehire.me/api/v1/go/{name}?src=web"


def put_aside(name, company="Quillmoor", *, title=SRE, location="Pune, India", reason=cd.UNSAFE_SKIP_REASON, days=0, source="career-freehire", url=""):
    url, at = url or go(name), (datetime.now().astimezone() - timedelta(days=days)).isoformat(timespec="seconds")
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,ext_id,url,apply_url,title,company,location,description,status,reason,jd_emails,found_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,'','skip',?,'[]',?,?)", (source, name, url, url, title, company, location, reason, at, at)).lastrowid


def job(jid):
    with core.db() as db:
        return dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())


def found(name, company="Quillmoor", **more):
    return {"company": company, "title": SRE, "location": "Pune, India", "external_id": name, "url": "", "apply_url": go(name), **more}


def lever(n=0, tenant="quillmoor"):
    return f"https://jobs.lever.co/{tenant}/{n:08d}-d9cb-469f-a165-70867728950e"


# ---------------------------------------------------------------- "not looked up yet" is not "unsafe"
@pytest.mark.parametrize("hiccup", [requests.Timeout("slow"), requests.ConnectionError("down"), (500, {}), (503, {}), (403, {}), (200, {}), (302, {})])
def test_one_failed_lookup_waits_for_the_next_run(lookups, hiccup):
    jid = put_aside("a")
    lookups.answers[go("a")] = hiccup
    cd.look_again(lookups.profile, lookups.config)
    waiting = job(jid)
    assert waiting["status"] == "skip" and waiting["reason"].startswith(cd.WAITING) and "next run" in waiting["reason"]
    lookups.answers[go("a")] = lever()
    cd.look_again(lookups.profile, lookups.config)
    assert (job(jid)["status"], job(jid)["reason"], job(jid)["url"], job(jid)["apply_url"]) == ("new", "", lever(), lever())


def test_a_host_that_asks_to_slow_down_is_left_alone_until_then(lookups, monkeypatch):
    ids = [put_aside(f"a{n}", title=f"{SRE} {n}") for n in range(12)]
    for n in range(12):
        lookups.answers[go(f"a{n}")] = (429, {"Retry-After": "1800"})
    cd.look_again(lookups.profile, lookups.config)
    assert 1 <= len(lookups.asked) <= cd.LOOKUP_WORKERS  # those already on their way
    assert all(job(i)["reason"].startswith(cd.WAITING) for i in ids)
    before = len(lookups.asked)
    cd.look_again(lookups.profile, lookups.config)  # the next run comes too early
    assert len(lookups.asked) == before
    now = time.time()
    monkeypatch.setattr(cd, "_now", lambda: now + 1900)
    for n in range(12):
        lookups.answers[go(f"a{n}")] = lever(n)
    cd.look_again(lookups.profile, lookups.config)
    assert [job(i)["status"] for i in ids] == ["new"] * 12


@pytest.mark.parametrize("header,low,high", [("120", 119, 121), ("", 600, 3600), ("nonsense", 600, 3600), ("99999999", 80000, 90000), ("-5", 1, 3600)])
def test_retry_after_is_read_with_sense(header, low, high):
    assert low <= cd._pause_seconds(header) <= high


def test_retry_after_can_be_a_date():
    from email.utils import format_datetime
    from datetime import timezone
    at = format_datetime(datetime.now(timezone.utc) + timedelta(minutes=10), usegmt=True)
    assert 590 <= cd._pause_seconds(at) <= 601


def test_good_fits_are_looked_up_first_when_time_is_short(lookups, monkeypatch):
    scores = {f"{SRE} {n}": float(n) for n in range(20)}
    monkeypatch.setattr(autopilot, "score_job", lambda p, c, rp, j: (scores[j["title"]], ["a"], ""))
    monkeypatch.setattr(cd, "LOOKUP_WORKERS", 1)
    clock = [1000.0]
    monkeypatch.setattr(cd, "_clock", lambda: clock[0])
    ids = [put_aside(f"a{n}", title=f"{SRE} {n}") for n in range(20)]
    real = cd.requests.head

    def head(url, **kw):
        clock[0] += cd.LOOKUP_SECONDS / 4
        return real(url, **kw)
    monkeypatch.setattr(cd.requests, "head", head)
    for n in range(20):
        lookups.answers[go(f"a{n}")] = lever(n)
    cd.look_again(lookups.profile, lookups.config)
    assert [u for u in lookups.asked] == [go(f"a{n}") for n in (19, 18, 17, 16)]
    assert [job(i)["status"] for i in ids] == ["skip"] * 16 + ["new"] * 4


def test_stop_ends_the_lookups_at_once(lookups, monkeypatch):
    jid = put_aside("a")
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    cd.look_again(lookups.profile, lookups.config)
    assert lookups.asked == [] and job(jid)["reason"] == cd.UNSAFE_SKIP_REASON


def test_never_more_than_a_few_questions_at_once(lookups, monkeypatch):
    busy, most = [0], [0]
    real = cd.requests.head

    def head(url, **kw):
        with lookups.lock:
            busy[0] += 1
            most[0] = max(most[0], busy[0])
        time.sleep(0.02)
        with lookups.lock:
            busy[0] -= 1
        return real(url, **kw)
    monkeypatch.setattr(cd.requests, "head", head)
    for n in range(20):
        put_aside(f"a{n}", title=f"{SRE} {n}")
        lookups.answers[go(f"a{n}")] = lever(n)
    cd.look_again(lookups.profile, lookups.config)
    assert 1 < most[0] <= cd.LOOKUP_WORKERS <= 5 and len(lookups.asked) == 20


def test_a_search_finds_more_than_twenty_five_jobs(lookups, monkeypatch):
    import careerops
    rows = [found(f"a{n}", title=f"{SRE} {n}") for n in range(40)]
    for n in range(40):
        lookups.answers[go(f"a{n}")] = lever(n)
    monkeypatch.setattr(careerops, "freehire_search", lambda *a, **k: rows)
    assert careerops.freehire_run(lookups.profile, log=lambda m: None)["saved"] == 40
    got = cd.discover({**lookups.profile}, SRE, "", log=lambda m: None)  # the same jobs again: known, nothing is asked twice
    assert len(lookups.asked) == 40 and len(got["jobs"]) == 40


@pytest.mark.parametrize("answer,words", [
    ((404, {}), "no longer"), ((410, {}), "no longer"),
    ("https://127.0.0.1/jobs/123", "not public"), ("https://user@jobs.quillmoor.com/123", "not public"),
    ("https://www.linkedin.com/jobs/view/4000000001", "job site"), ("https://freehire.me/api/v1/go/second", "job site"),
])
def test_a_real_refusal_keeps_its_exact_reason_and_is_final(lookups, answer, words):
    jid = put_aside("a")
    lookups.answers[go("a")] = answer
    for _ in range(3):
        cd.look_again(lookups.profile, lookups.config)
    assert job(jid)["status"] == "skip" and words in job(jid)["reason"] and not job(jid)["reason"].startswith(cd.WAITING)
    assert len(lookups.asked) == 1 and lookups.opened == []
    got = cd._record_job(lookups.profile, lookups.profile, SRE, found("a"), "career-freehire", cd.new_state())
    assert not got["saved"] and len(lookups.asked) == 1


# ---------------------------------------------------------------- whose page is it?
@pytest.mark.parametrize("label,company,fit", [
    ("quillmoorandco", "Quillmoor & Co.", "exact"), ("quillmoor-and-co", "Quillmoor & Co.", "exact"), ("quillmoor", "Quillmoor & Co.", "exact"),
    ("quillmoorco", "Quillmoor &amp; Co", "exact"), ("quillmoorfinancialservicesgroup", "Quillmoor Financial Services Group", "exact"),
    ("quillmoortechnologiesindia", "Quillmoor Technologies (India) Private Limited", "exact"),
    ("QUILLMOORITSERVICESPVTLTD", "Quillmoor IT Services Pvt. Ltd", "exact"), ("quillmoordata", "Quillmoor Data", "exact"),
    ("bluefenn", "Alderwick (Formerly Blue Fenn)", "exact"), ("bluefenn", "Alderwick, formerly known as Blue Fenn", "exact"),
    ("alderwick", "Alderwick (Formerly Blue Fenn)", "exact"), ("brackenfenn", "Bracken Fenn", "exact"), ("brackenfenn", "Bracken & Fenn", "exact"),
    ("quillmoor", "careers.quillmoor.com", "exact"), ("quillmoor", "jobs.quillmoor.com/quillmoor.com", "exact"),
    ("quillmoorinc", "Quillmoor", "near"), ("quillmoor-inc", "Quillmoor", "near"), ("quillmoorinc", "Quillmoor Business Solutions", "near"),
    ("quillmoor", "Quillmoor Consulting Services Pvt Ltd", "near"), ("quillmoorus", "Quillmoor", "near"),
    ("quillmoorit", "QuillmoorIT Consulting Services Pvt Ltd", "near"), ("quillmoorit", "Quillmoor", "near"),
    # Somebody else.
    ("tarn-motors", "Tarn Elxi", ""), ("tarn", "Tarn One", ""), ("quillmoorhealth", "Quillmoor", ""), ("quillmoor", "Quillmoor Health", ""),
    ("alderwick", "Quillmoor & Co.", ""), ("co", "Quillmoor & Co.", ""), ("and", "Bracken and Fenn", ""), ("india", "Quillmoor India", ""),
    ("global", "Global Solutions", ""), ("business", "Business Solutions", ""), ("solutionsinc", "Business Solutions", ""), ("othertech", "Tech Solutions", ""),
    ("quill-moor", "Quillmoor", ""), ("bluetech", "Blue Systems", ""), ("blue", "Blue Fenn", ""), ("formerly", "Alderwick (Formerly Blue Fenn)", ""),
    ("campus", "Camp", ""), ("tarndigital", "Tarn Motors", ""), ("quil", "Quillmoor", ""), ("myquillmoor", "Quillmoor", ""), ("", "Quillmoor", ""), ("quillmoor", "", ""), ("com", "careers.quillmoor.com", ""),
])
def test_a_tenant_name_belongs_to_the_company_or_to_somebody_else(label, company, fit):
    assert cr.tenant_fit(label, company) == fit


@pytest.mark.parametrize("url,tenant", [
    ("https://quillmoorandco.wd5.myworkdayjobs.com/External/job/Pune/Dev_R-0160720", "quillmoorandco"), (lever(), "quillmoor"),
    ("https://job-boards.greenhouse.io/quillmoor/jobs/8476128", "quillmoor"), ("https://quillmoor.keka.com/careers/jobdetails/88515", "quillmoor"),
    ("https://quillmoor.bamboohr.com/careers/201", "quillmoor"), ("https://ats.rippling.com/quillmoor-inc/jobs/abc-123456", "quillmoor-inc"),
    ("https://quillmoor.zohorecruit.in/jobs/Careers/246796000005527009", "quillmoor"), ("https://jobs.gem.com/quillmoor/am9icG9zdDpt", "quillmoor"),
    ("https://apply.clearcompany.com/quillmoor?jobId=" + UUID, "quillmoor"), ("https://jobs.pyjamahr.com/quillmoor/cloud-engineer", "quillmoor"),
    # These say nothing about the company; a name further back in the path of somebody else's portal is no tenant either.
    ("https://apply.workable.com/j/9F0F87E4F6", ""), ("https://recruiting.paylocity.com/Recruiting/Jobs/Details/4759106", ""),
    ("https://brackenfold.keka.com/quillmoor/jobdetails/1", "brackenfold"), ("https://quillmoor.example.com/jobs/1", ""),
])
def test_the_tenant_an_address_names(url, tenant):
    assert cr.address_tenant(url) == tenant


@pytest.mark.parametrize("company,target", [
    ("Quillmoor & Co.", "https://quillmoorandco.wd5.myworkdayjobs.com/External/job/Pune/Dev_R-0160720"), ("Quillmoor Data", lever(1, "quillmoordata")),
    ("Quillmoor Technologies (India) Private Limited", "https://job-boards.greenhouse.io/quillmoortechnologiesindia/jobs/5435160008"),
    ("Quillmoor", "https://apply.clearcompany.com/quillmoor?jobId=" + UUID), ("Quillmoor", "https://jobs.pyjamahr.com/quillmoor/cloud-engineer"),
    ("quillmoor", "https://join.quillmoorcareers.com/global/en/job/QMDUS10162471EXTERNALENGLOBAL"),
])
def test_an_exact_name_needs_no_look_at_the_page(lookups, company, target):
    jid = put_aside("a", company)
    lookups.answers[go("a")] = target + ("&" if "?" in target else "?") + "utm_source=freehire.me"
    cd.look_again(lookups.profile, lookups.config)
    assert job(jid)["status"] == "new" and job(jid)["url"] == target and lookups.opened == []
    assert cd.is_safe_career_job(job(jid))  # the check right before auto-apply agrees


@pytest.mark.parametrize("says,status", [("nothing", "new"), ("company", "new"), ("unreadable", "new"), ("other", "skip"), ("gone", "skip")])
def test_a_shortened_name_counts_unless_the_page_names_somebody_else(lookups, says, status):
    target = "https://quillmoorinc.zohorecruit.in/jobs/Careers/246796000005527009"
    jid = put_aside("a", "Quillmoor Business Solutions")
    lookups.answers[go("a")], lookups.pages[target] = target, {"says": says, "name": "Alderwick"}
    cd.look_again(lookups.profile, lookups.config)
    assert job(jid)["status"] == status and lookups.opened == [target]
    assert cd.is_safe_career_job(job(jid)) is (status == "new")


@pytest.mark.parametrize("target,final", [
    ("https://apply.workable.com/j/9F0F87E4F6", "https://apply.workable.com/quillmoor-group/j/9F0F87E4F6"),
    ("https://recruiting.paylocity.com/Recruiting/Jobs/Details/4759106", ""), (lever(3, "a3c41b8b71eff8c4"), ""),
])
def test_an_address_without_the_company_is_decided_by_the_page(lookups, target, final):
    final = final or target
    jid = put_aside("a", "Quillmoor School of Arts")
    lookups.answers[go("a")], lookups.pages[target] = target, {"says": "company", "name": "Quillmoor School of Arts", "url": final}
    cd.look_again(lookups.profile, lookups.config)
    assert job(jid)["status"] == "new" and job(jid)["url"] == final and cd.is_safe_career_job(job(jid))
    assert not cd.is_safe_career_job({**job(jid), "company": "Alderwick"})  # the proof is for this company only
    for n, says in enumerate(("nothing", "other", "unreadable")):
        other = put_aside(says, "Quillmoor School of Arts", title=f"{SRE} {says}")
        link = f"{target[:-1]}{n}"
        lookups.answers[go(says)], lookups.pages[link] = link, {"says": says, "name": "Alderwick"}
        cd.look_again(lookups.profile, lookups.config)
        assert job(other)["status"] == "skip" and job(other)["url"] == go(says)
        assert job(other)["reason"].startswith(cd.WAITING) is (says == "unreadable")  # a page that did not open is asked again


def test_a_host_as_company_gets_the_employers_real_name(lookups):
    target = "https://careers.quillmoor.com/in/en/job/QMDQMD101757EXTERNALENIN"
    jid = put_aside("a", "careers.quillmoor.com")
    lookups.answers[go("a")], lookups.pages[target] = target, {"says": "company", "name": "Quillmoor Limited"}
    cd.look_again(lookups.profile, lookups.config)
    assert (job(jid)["status"], job(jid)["company"]) == ("new", "Quillmoor Limited")
    silent = put_aside("b", "jobs.alderwick.com", title="Cloud Engineer")
    lookups.answers[go("b")] = "https://jobs.alderwick.com/jobs/4711"  # its own host only repeats itself: no proof of an employer
    cd.look_again(lookups.profile, lookups.config)
    assert job(silent)["status"] == "skip"


# ---------------------------------------------------------------- what a page says about its employer
def page(title="", org=None, job_title=SRE, og="", extra="", links=()):
    import json
    data = {"@type": "JobPosting", "title": job_title, "hiringOrganization": {"name": org, "sameAs": list(links) or None}}
    block = f'<script type="application/ld+json">{json.dumps(data)}</script>' if org else ""
    return f'<html><head><title>{title}</title><meta property="og:site_name" content="{og}"></head><body>{block}{extra}</body></html>'


PAYLOCITY = "https://recruiting.paylocity.com/Recruiting/Jobs/Details/4759106"
GREENHOUSE = "https://job-boards.greenhouse.io/a3c41b8b71eff8c4/jobs/8044644003"
OWN = "https://careers.quill-moor.com/jobs/8940990-sre"


@pytest.mark.parametrize("company,url,html,says", [
    ("Quillmoor School of Arts", PAYLOCITY, page("x", "Quillmoor School of  Arts"), "company"),
    ("Dunn Bracken", lever(0, "dunnbracken"), page("x", "Dunn &amp; Bracken"), "company"),
    ("Quillmoor", PAYLOCITY, page(f"{SRE} at Quillmoor"), "company"),
    ("Quillmoor", PAYLOCITY, page(f"{SRE} - Quillmoor Inc."), "company"),
    ("Quillmoor", GREENHOUSE, page(f"Job Application for {SRE} at Quillmoor"), "company"),
    ("Quillmoor Consulting", PAYLOCITY, page(f"{SRE} - Quillmoor Consulting Pvt Ltd | Career Page"), "company"),
    ("Quillmoor", PAYLOCITY, page(f"Quillmoor, Inc. - {SRE} in Pune, Hyderabad"), "company"),
    ("Quillmoor", OWN, page("x", "Quillmoor", links=["https://careers.quill-moor.com"]), "company"),
    ("careers.quillmoor.com", "https://careers.quillmoor.com/en/job/QMR4711EXTERNALEN",
     page("x", "QUILLMOOR TECH SERV INDIA LTD", links=["https://careers.quillmoor.com/us/en"]), "company"),
    # Another employer, an agency that posts for a client, two jobs on one page, a job site, another job.
    ("Quillmoor", PAYLOCITY, page("x", "Alderwick"), "other"),
    ("Quillmoor", "https://quillmoorinc.zohorecruit.in/jobs/Careers/246796000005527009", page(f"{SRE} - Quillmoor", "Alderwick"), "other"),
    ("Quillmoor", PAYLOCITY, page(f"{SRE} at Quillmoor - Alderwick Staffing"), "nothing"),
    ("Quillmoor", "https://alderwick.keka.com/careers/jobdetails/1", page("x", "Quillmoor"), "nothing"),
    ("Quillmoor", PAYLOCITY, page("x", "Quillmoor", extra=page("y", "Quillmoor", "Chef")), "nothing"),
    ("Quillmoor", PAYLOCITY, page("x", "Quillmoor", "Head Chef"), "nothing"),
    ("Quillmoor", "https://jobs.alderwick.com/jobs/4711", page(f"{SRE} at Quillmoor", "Quillmoor", links=["https://quillmoor.com"]), "nothing"),
    ("Quillmoor", "https://jobs.alderwick.com/jobs/4711", page(f"{SRE} at Quillmoor"), "nothing"),
    ("careers.alderjobs.com", "https://careers.alderjobs.com/jobs/4711", page("x", "Quillmoor", links=["https://quillmoor.com"]), "nothing"),
    ("careers.alderjobs.com", "https://careers.alderjobs.com/jobs/4711", page(f"{SRE} at Alderjobs"), "nothing"),
    ("Quillmoor", PAYLOCITY, page("Careers at Quillmoor"), "nothing"), ("Quillmoor", PAYLOCITY, "", "nothing"),
])
def test_what_a_page_says_about_its_employer(monkeypatch, company, url, html, says):
    monkeypatch.setattr(career_page_finder, "safe_fetch_page", lambda u, **k: (True, u, html, [], 200, ""))
    monkeypatch.setattr(career_page_finder, "safe_fetch_json", lambda u, **k: (False, None, 0, "no"))
    assert cr.read_employer({"company": company, "title": SRE}, url)["says"] == says


@pytest.mark.parametrize("reply,says", [
    ((False, PAYLOCITY, "", [], 410, "HTTP 410"), "gone"), ((False, PAYLOCITY, "", [], 404, "HTTP 404"), "gone"),
    ((False, PAYLOCITY, "", [], 403, "HTTP 403"), "unreadable"), ((False, PAYLOCITY, "", [], 429, "HTTP 429"), "unreadable"),
    ((False, PAYLOCITY, "", [], 0, "Could not connect"), "unreadable"),
    ((True, "https://recruiting.paylocity.com/login", page(f"{SRE} at Quillmoor"), [], 200, ""), "nothing"),
    ((True, "https://quillmoor.otherhost.com/jobs/4759106", page(f"{SRE} at Quillmoor", "Quillmoor"), [], 200, ""), "nothing"),
])
def test_a_page_that_is_gone_or_did_not_open(monkeypatch, reply, says):
    monkeypatch.setattr(career_page_finder, "safe_fetch_page", lambda u, **k: reply)
    assert cr.read_employer({"company": "Quillmoor", "title": SRE}, PAYLOCITY)["says"] == says


def test_a_greenhouse_link_back_to_the_list_of_jobs_means_it_is_closed(monkeypatch):
    monkeypatch.setattr(career_page_finder, "safe_fetch_page",
                        lambda u, **k: (True, "https://job-boards.greenhouse.io/a3c41b8b71eff8c4?error=true", page("Jobs at Quillmoor"), [], 200, ""))
    assert cr.read_employer({"company": "Quillmoor", "title": SRE}, GREENHOUSE)["says"] == "gone"


@pytest.mark.parametrize("org,says", [("Quillmoor Information Services Inc", "company"), ("Alderwick", "other"), ("", "nothing")])
def test_workdays_own_public_answer_names_the_employer(monkeypatch, org, says):
    url = "https://qis.wd5.myworkdayjobs.com/Ext/job/Pune/Cloud-Engineer_RQ234431"
    body = {"jobPostingInfo": {"title": SRE, "jobReqId": "RQ234431", "canApply": True}, "hiringOrganization": {"name": org}}
    monkeypatch.setattr(career_page_finder, "safe_fetch_json", lambda u, **k: (True, body, 200, ""))
    monkeypatch.setattr(career_page_finder, "safe_fetch_page", lambda u, **k: pytest.fail("Workday answers without its page"))
    assert cr.read_employer({"company": "Quillmoor Information Services", "title": SRE}, url)["says"] == says
    body["jobPostingInfo"]["canApply"] = False
    assert cr.read_employer({"company": "Quillmoor Information Services", "title": SRE}, url)["says"] == "gone"


# ---------------------------------------------------------------- a second look, once, in small portions
def test_the_old_ones_are_looked_at_once_in_small_portions(lookups, monkeypatch):
    monkeypatch.setattr(cd, "LOOK_AGAIN", 5)
    ids = [put_aside(f"a{n}", title=f"{SRE} {n}") for n in range(12)]
    for n in range(12):
        lookups.answers[go(f"a{n}")] = lever(n) if n % 2 else (404, {})
    for run in range(1, 5):
        cd.look_again(lookups.profile, lookups.config)
        assert len(lookups.asked) == min(12, 5 * run)
    assert [job(i)["status"] for i in ids] == ["skip", "new"] * 6


def test_then_they_go_through_score_place_experience_and_history_like_new_ones(lookups, monkeypatch):
    jid = put_aside("a")
    lookups.answers[go("a")] = lever()
    cd.look_again(lookups.profile, lookups.config)
    monkeypatch.setattr(autopilot.composer, "resume_profile", lambda p: {"text": "", "skills": set(), "bullets": []})
    monkeypatch.setattr(autopilot, "score_job", lambda *a: (12.0, [], ""))
    autopilot.score_new(lookups.profile, lookups.config)
    assert job(jid)["status"] == "skip" and job(jid)["reason"].startswith("score 12")


def test_too_old_ones_rest_and_nothing_promises_another_try(lookups):
    limit = cd.look_again_days(lookups.config)
    assert limit >= int(lookups.config["job_age_days"])
    old, waited = put_aside("a", days=limit + 1), put_aside("b", title="SRE", days=limit + 1, reason=cd.WAITING + " The next run tries again.")
    cd.look_again(lookups.profile, lookups.config)
    assert lookups.asked == [] and job(old)["status"] == job(waited)["status"] == "skip"
    assert "next run" not in job(waited)["reason"] and "next run" not in job(old)["reason"]


def test_a_job_that_does_not_fit_costs_no_lookup_and_comes_back_when_his_settings_change(lookups, monkeypatch):
    jid = put_aside("a")
    monkeypatch.setattr(autopilot, "score_job", lambda *a: (0, [], "needs 9+ years"))
    cd.look_again(lookups.profile, lookups.config)
    assert lookups.asked == [] and "needs 9+ years" in job(jid)["reason"] and job(jid)["status"] == "skip"
    autopilot.recheck_experience(lookups.profile, lookups.config)
    assert job(jid)["status"] == "skip"  # never Ready under the link of the index
    monkeypatch.setattr(autopilot, "score_job", lambda *a: (80.0, ["a", "b"], ""))
    lookups.answers[go("a")] = lever()
    cd.look_again(lookups.profile, lookups.config)
    assert job(jid)["status"] == "new"


def test_one_broken_job_does_not_stop_the_others(lookups, monkeypatch):
    bad, good = put_aside("a", "Quillmoor"), put_aside("b", "Quillmoor", title="SRE")
    lookups.answers.update({go("a"): "https://[bad", go("b"): lever()})
    cd.look_again(lookups.profile, lookups.config)
    assert job(bad)["status"] == "skip" and job(good)["status"] == "new"


def test_the_address_is_already_known_from_another_row(lookups):
    with core.db() as db:
        db.execute("INSERT INTO jobs(source,url,apply_url,title,company,status) VALUES('career',?,?,'Other words','Quillmoor','scored')", (lever(), lever()))
    jid = put_aside("a")
    lookups.answers[go("a")] = lever()
    cd.look_again(lookups.profile, lookups.config)
    assert job(jid)["status"] == "skip" and "already in the list" in job(jid)["reason"]


def test_every_run_takes_the_second_look(lookups, monkeypatch):
    seen = []
    monkeypatch.setattr(core, "load_profile", lambda: lookups.profile)
    monkeypatch.setattr(cd, "look_again", lambda p, c, log=print: seen.append(c["min_score"]) or {"opened": 2})
    monkeypatch.setattr(autopilot, "score_new", lambda *a: seen.append("score") or {})
    out = autopilot.run({"platforms": [], "apply": False, "form": False, "email": False, "career": False, "careerops": False, "feeds": False, "posts": False})
    assert seen == [45, "score"] and out["put_aside"] == {"opened": 2}


# ---------------------------------------------------------------- what the owner sees
def test_a_good_job_only_he_can_apply_to_stands_in_need_you_with_its_link(lookups):
    target = "https://jobs.alderwick.com/jobs/4711"
    jid = put_aside("a", "Quillmoor")
    lookups.answers[go("a")] = target
    cd.look_again(lookups.profile, lookups.config)
    item = next(i for i in review_inbox.items() if i["job_id"] == jid)
    assert item["need"] == "company_site" and item["display"]["action"] == "open_site" and item["display"]["url"] == target
    assert "Quillmoor" in item["detail"] and "jobs.alderwick.com" in item["detail"] and "nothing was sent" in item["detail"].lower()
    assert next(j for j in server.list_jobs({"needs_review": True})["jobs"] if j["id"] == jid)["display"]["url"] == target
    assert job(jid)["status"] == "skip"  # the runs never take it up themselves
    cd.look_again(lookups.profile, lookups.config)
    assert len(lookups.asked) == 1 and sum(i["job_id"] == jid for i in review_inbox.items()) == 1
    assert review_inbox.act("skip", [jid])["done"] == [jid] and not review_inbox.items()


def test_a_weak_fit_is_not_pushed_to_him(lookups, monkeypatch):
    monkeypatch.setattr(autopilot, "score_job", lambda *a: (20.0, ["a"], "weak skill overlap"))
    jid = put_aside("a", "Quillmoor")
    lookups.answers[go("a")] = "https://jobs.alderwick.com/jobs/4711"
    cd.look_again(lookups.profile, lookups.config)
    assert review_inbox.items() == [] and "jobs.alderwick.com" in job(jid)["reason"]


@pytest.mark.parametrize("target", ["https://jobs.alderwick.com/careers", "http://jobs.quillmoor.com/jobs/4711", "https://apply.clearcompany.com/quillmoor",
                                    "https://www.quillmoor.com/quillmoor-jobs#career-sec", "https://www.quillmoor.com/en/open-positions/"])
def test_a_general_page_or_an_open_connection_is_left_to_him(lookups, target):
    jid = put_aside("a", "Quillmoor")
    lookups.answers[go("a")] = target
    cd.look_again(lookups.profile, lookups.config)
    assert job(jid)["status"] == "skip" and lookups.opened == []
    assert [i["job_id"] for i in review_inbox.items()] == [jid]


def test_a_new_find_says_the_same(lookups):
    lookups.answers.update({go("a"): requests.Timeout("slow"), go("b"): "https://jobs.alderwick.com/jobs/4711"})
    for name, title in (("a", SRE), ("b", "Cloud Engineer")):
        got = cd._record_job(lookups.profile, lookups.profile, title, found(name, title=title), "career-freehire", cd.new_state())
        assert not got["saved"] and not got["auto_eligible"]
    with core.db() as db:
        rows = {r["ext_id"]: r["reason"] for r in db.execute("SELECT ext_id,reason FROM jobs")}
    assert rows["a"].startswith(cd.WAITING) and "jobs.alderwick.com" in rows["b"] and len(review_inbox.items()) == 1


def test_a_company_page_with_a_greenhouse_number_is_proven_by_the_board(lookups, monkeypatch):
    page_url, board = "https://quillmoor.com/careers/board/?gh_jid=4761222005", "https://job-boards.greenhouse.io/quillmoor/jobs/4761222005"
    jid = put_aside("a", "Quillmoor", source="career-web", url=page_url)
    monkeypatch.setattr(cr, "_greenhouse_of_company_page", lambda j, u: board if u == page_url and j["company"] == "Quillmoor" else "")
    cd.look_again(lookups.profile, lookups.config)
    assert (job(jid)["status"], job(jid)["url"]) == ("new", board) and lookups.asked == []
    # The board did not answer now: it is asked again in the next runs, and then it is his.
    other = put_aside("b", "Quillmoor", title="Cloud Engineer", source="career-web", url=page_url.replace("2005", "3006"))
    for n in range(cd.PAGE_TRIES):
        assert not review_inbox.items()
        cd.look_again(lookups.profile, lookups.config)
        assert job(other)["reason"].startswith(cd.WAITING) is (n < cd.PAGE_TRIES - 1)
    assert [i["job_id"] for i in review_inbox.items()] == [other]


def test_the_number_of_a_company_page_may_stand_twice(monkeypatch):
    import career_apply_browser
    monkeypatch.setattr(career_apply_browser, "_fallback_greenhouse_from_403", lambda url, j: "board")
    mine = {"company": "Quillmoor", "title": SRE}
    assert cr._greenhouse_of_company_page(mine, "https://www.quillmoor.com/jobs/apply?gh_jid=5266036007&gh_jid=5266036007") == "board"
    assert not cr._greenhouse_of_company_page(mine, "https://www.quillmoor.com/jobs/apply?gh_jid=5266036007&gh_jid=5266036008")


def test_a_page_that_never_opens_is_left_to_him_after_a_few_runs(lookups):
    target = "https://recruiting.paylocity.com/Recruiting/Jobs/Details/4759106"
    jid = put_aside("a", "Quillmoor")
    lookups.answers[go("a")], lookups.pages[target] = target, {"says": "unreadable"}
    for n in range(cd.PAGE_TRIES + 2):
        cd.look_again(lookups.profile, lookups.config)
    assert len(lookups.opened) == cd.PAGE_TRIES and [i["job_id"] for i in review_inbox.items()] == [jid]

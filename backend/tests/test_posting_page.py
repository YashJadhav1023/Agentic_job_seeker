"""The proof that a page, a button or a form belongs to another job than the chosen one, and what a site's answer says. Without
a browser: the page is a stand-in that gives what the reader of the page would find. People, employers and pages are invented."""
import pytest

import career_apply_blanks as blanks
import career_apply_browser as cb
import career_apply_decide as decide
import posting_page as pp
import site_accounts

SITE = "https://careers.quillmoor.com"
JOB = {"title": "Platform Engineer", "company": "Quillmoor", "location": "Pune, India", "url": f"{SITE}/jobs/4711/platform-engineer"}


class Page:
    def __init__(self, path, h1, near=(), doc="", url=""):
        self.url = url or SITE + path
        self.seen = {"h1": h1, "near": list(near), "doc": doc, "site": "", "data": [], "text": " ".join([*h1, *near])}

    def evaluate(self, *_):
        return self.seen


@pytest.mark.parametrize("page, more", [
    (Page("/apply/5001", ["Platform Engineer"], ["Quillmoor, Berlin, Germany"]), {}),
    (Page("/apply/4711", ["Platform Engineer"], ["Quillmoor, Mumbai, India"]), {}),
    (Page("/apply/5001", ["Data Engineer"], ["Quillmoor, Pune, India"]), {}),
    (Page("", ["Platform Engineer"], ["Brindlewick, Pune, India"], "Platform Engineer - Brindlewick", "https://jobs.hirestack-cloud.net/brindlewick/9001"),
     {"url": "https://jobs.hirestack-cloud.net/quillmoor/4711"}),
], ids=["other_country", "other_city", "other_title", "other_customer"])
def test_a_page_of_another_job_is_told(page, more):
    assert pp.another_job(page, {**JOB, **more})


def test_a_form_of_another_number_that_never_names_the_job_is_told():
    page = Page("/apply/98765", ["Apply now"], ["Full name *"])
    assert pp.another_job(page, JOB, form=True) and not pp.another_job(page, JOB)


@pytest.mark.parametrize("page, place", [
    (Page("/apply/4711", ["Platform Engineer"], ["Quillmoor, Pune, India"]), "Pune, India"),
    (Page("/apply/4711", ["Platform Engineer"], ["Bangalore"]), "Bengaluru, Karnataka, India"),
    (Page("/apply/4711", ["Platform Engineer"], ["Quillmoor, Berlin, Germany"]), "Remote"),
    (Page("/apply/4711", ["Platform Engineer"], ["Full time, Permanent", "Req 4711", "Pune, Maharashtra"]), "Pune, India"),
    (Page("/apply/4711", ["Apply now"], ["Full name *"]), "Pune, India"),
], ids=["same", "other_spelling", "remote", "other_lines", "names_nothing"])
def test_the_page_of_his_job_is_not_refused(page, place):
    assert pp.another_job(page, {**JOB, "location": place}) == ""


@pytest.mark.parametrize("text, other", [("Data Engineer", True), ("Office Manager", True), ("Platform Engineer", False), ("Pune. We look for an engineer.", False),
                                         ("Our engineers love this place", False), ("Full time", False)])
def test_a_sentence_is_no_title(text, other):
    assert pp.is_other_title(text, JOB, True) is other


@pytest.mark.parametrize("entry, his", [("Pune, Maharashtra, India", True), ("Pune", True), ("Pune City, Maharashtra", True), ("Pune, Indiana, United States", False),
                                        ("Pune-Okayama, Japan", False), ("Pune, Somewhere Else, Narnia", False)])
def test_a_city_of_his_name_elsewhere_is_not_his(entry, his):
    assert cb._in_his_country(entry, {"city": "Pune", "state": "Maharashtra", "country": "India"}) is his


@pytest.mark.parametrize("data, no", [({"status": "error"}, True), ({"error": "closed"}, True), ({"accepted": False}, True), ({"success": False}, True), ({"data": {"success": False}}, True),
                                      ({"status": 404}, True), ({"success": True, "errors": []}, False), ({"id": 3, "status": "received"}, False), ({"error": None}, False), ({}, False)])
def test_what_the_server_says_about_the_application(data, no):
    assert blanks.says_no(data) is no


@pytest.mark.parametrize("line, about", [("Your application for Platform Engineer has been submitted.", True), ("Data Analyst\tApplication submitted\t3 December 2026", False),
                                         ("Thank you for your application of 3 December as Data Analyst.", False)])
def test_a_receipt_of_an_older_application_is_not_the_one_of_this_job(line, about):
    assert bool(cb._about_this(line, JOB)) is about


@pytest.mark.parametrize("url, company, own", [(f"{SITE}/x", "Quillmoor Pvt Ltd", True), ("https://careers.quill-moor.com/x", "Quill Moor", True), ("https://careers.quill-moor.com/x", "Quillmoor", False)])
def test_a_hyphen_makes_another_name(url, company, own):
    assert bool(cb._employer_own_domain(url, company)) is own


def box(label, *entries):
    return {"kind": "select", "label": label, "required": True, "options": [{"text": e, "value": e} for e in entries]}


@pytest.mark.parametrize("field, want", [
    (box("Position you apply for *", "Data Engineer", "Platform Engineer"), "Platform Engineer"),
    (box("Office you apply for", "Berlin, Germany", "Pune, India"), "Pune, India"),
    (box("Which job are you applying for?", "Data Engineer", "Platform Engineer", "Platform Engineer"), None),
    (box("Position you apply for", "Data Engineer", "Senior Platform Engineer"), None),
    (box("Office you apply for", "Berlin, Germany", "Mumbai, India"), None),
    (box("Current position", "Data Engineer", "Platform Engineer"), None),
    (box("Which position did you apply for before?", "Data Engineer", "Platform Engineer"), None),
], ids=["title", "office", "twice", "other_level", "not_listed", "his_own_job", "the_past"])
def test_the_chosen_job_answers_which_job_he_applies_for(field, want):
    act, value, _ = decide.decide(field, {"country": "India"}, JOB)
    assert (field["options"][value]["text"] if act == "select" else None) == want


def test_a_shared_portal_has_one_login_for_each_employer():
    wall = "https://career5.successfactors.eu/careers/login"
    keys = []
    for company in ("Quillmoor", "Brindlewick", ""):
        token = pp.job_of_run.set({"company": company})
        keys.append(site_accounts.account_key(wall, "career5.successfactors.eu"))
        pp.job_of_run.reset(token)
    assert keys[0] != keys[1] and all(keys[:2]) and keys[2] == ""

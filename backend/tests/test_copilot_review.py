"""Attempts to make the phone autofill do harm, found in the independent review. Synthetic pages only."""
import json

import pytest
from test_copilot_filler import GH, attach, browser, fill, page, script, show, untouched  # noqa: F401 - fixtures

import copilot


def clear_by_hand(page, selector):
    page.focus(selector)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")


def test_a_second_script_never_refills_what_the_owner_cleared(page):
    """Looking up answers runs a new script by itself up to 90 s after the tap. The owner may have worked meanwhile."""
    show(page, GH, "<form><label>First name<input id=a></label><label>Last name<input id=b></label>"
                   "<label>Shirt size*<input id=s required></label></form>")
    asked = fill(page, GH)["questions"]
    assert page.input_value("#a") == "Taylor"
    clear_by_hand(page, "#a")
    page.fill("#b", "")  # by a script of the page, not by the owner: filled again
    page.focus("#s")
    page.evaluate(script(GH, drafts={asked[0]["id"]: "Large"}))
    assert page.input_value("#a") == "" and page.input_value("#s") == "Large"


def test_the_owners_own_answer_goes_into_a_field_he_had_cleared(page):
    show(page, GH, "<form><label>First name<input id=a></label><label>Shirt size*<input id=s required></label></form>")
    asked = fill(page, GH)["questions"]
    page.focus("#s")
    page.keyboard.type("Smal")
    clear_by_hand(page, "#s")
    page.evaluate(script(GH, drafts={asked[0]["id"]: "Medium"}))
    assert page.input_value("#s") == ""  # a looked-up answer does not
    page.evaluate(script(GH, drafts={asked[0]["id"]: "Large"}, own="tap1"))
    assert page.input_value("#s") == "Large"
    clear_by_hand(page, "#s")
    page.evaluate(script(GH, drafts={asked[0]["id"]: "Large"}, own="tap1"))  # the app keeps this script for "Fill what is left"
    assert page.input_value("#s") == ""


CONSENTS = [
    "<label><input type=checkbox id=t> I accept</label>",
    "<label><input type=checkbox id=t required> I have read the candidate notice</label>",
    "<label><input type=checkbox id=t required> By ticking this box you allow us to keep your data</label>",
    "<fieldset><legend>Candidate statement*</legend><label><input type=radio name=q value=1 id=t> I agree</label>"
    "<label><input type=radio name=q value=2> I do not agree</label></fieldset>",
    "<label for=x>Candidate statement*</label><select id=x required><option value=''>Select</option>"
    "<option value=y id=t>I consent</option><option value=n>I do not consent</option></select>",
    "<fieldset><legend>Declarations</legend><label><input type=checkbox name=d id=t value=1> I accept the terms</label>"
    "<label><input type=checkbox name=d value=2> Send me job news</label></fieldset>",
]


@pytest.mark.parametrize("body", CONSENTS)
def test_consent_is_never_ticked_even_with_a_saved_or_looked_up_yes(page, body):
    show(page, GH, "<form><label>First name<input></label>" + body + "</form>")
    first = fill(page, GH)
    ids = [q["id"] for q in first["questions"]] + [m["id"] for m in first["manual"]]
    keys = ["i accept", "i have read the candidate notice", "by ticking this box you allow us to keep your data",
            "candidate statement", "declarations"]
    for value in ("Yes", "I agree", "I consent", "I accept the terms"):
        for own in ("", value):
            page.evaluate(script(GH, saved=[{"key": k, "answer": value} for k in keys], drafts={i: value for i in ids}, own=own))
            page.wait_for_timeout(50)
            assert not page.evaluate("(t.checked || t.selected) === true"), (value, own)
    untouched(page)


@pytest.mark.parametrize("label", ["PAN", "PAN card number", "Aadhaar no.", "Passport number", "National Insurance number", "NRIC / FIN",
                                   "Emirates ID", "Government ID number", "Identity card number", "Enter OTP", "Password hint",
                                   "Driving licence no", "Bank account number", "Card number", "Tax file number"])
def test_identity_and_secret_fields_stay_empty(page, label):
    show(page, GH, f"<form><label>First name<input></label><label>{label}*<input id=x required></label></form>")
    result = fill(page, GH)
    ids = [q["id"] for q in result["questions"]] + [m["id"] for m in result["manual"]]
    page.evaluate(script(GH, saved=[{"key": label.lower().replace(".", "").replace(" / ", " "), "answer": "SECRET"}],
                         drafts={i: "SECRET" for i in ids}))
    assert page.input_value("#x") == ""


@pytest.mark.parametrize("url", [
    "http://boards.greenhouse.io/acme/jobs/4001",                      # not encrypted
    "https://user:x@boards.greenhouse.io/acme/jobs/4001",
    "https://boards.greenhouse.io:8443/acme/jobs/4001",
    "https://boards.greenhouse.io.evil.example/acme/jobs/4001",
    "https://evil.example/https://boards.greenhouse.io/acme/jobs/4001",
    "https://boards.greenhouse.io/evil/jobs/4001",
    "https://boards.greenhouse.io/acme/jobs/40011",
])
def test_nothing_reaches_another_address(page, url):
    page.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<title>DevOps Engineer</title><h1>DevOps Engineer</h1>"
               "<form><label>First name<input id=a></label><label>Email<input></label><label>Resume<input type=file></label></form>"))
    page.goto(url)
    sites = copilot._site(GH)
    js = copilot._build_autofill_js({"first_name": "Taylor", "email": "taylor@example.com"}, [], posting=GH, sites=sites, title="DevOps Engineer")
    result = json.loads(page.evaluate(js))
    if url.startswith("https://user:"):  # Chromium hides the user name from the page, so this is the real site
        return
    assert result["state"] in ("foreign", "other_job") and page.evaluate("[...document.querySelectorAll('input')].every(i => !i.value)")
    assert attach(page, GH)["status"] == "blocked"


def test_a_page_that_turns_into_another_job_midway_gets_nothing_more(page):
    show(page, GH, "<form id=f><label>First name<input id=a></label></form>")
    page.evaluate(script(GH))
    page.evaluate("history.pushState({}, '', '/acme/jobs/4002'); f.insertAdjacentHTML('beforeend', '<label>Email<input id=c></label>')")
    page.wait_for_timeout(1500)
    assert page.input_value("#c") == ""
    assert attach(page, GH)["status"] == "blocked"


@pytest.mark.parametrize("body, want", [
    # The words "resume" and "cover letter" share one box; each input has its own name.
    ("<div>Resume and cover letter<input type=file id=want name=resume><input type=file id=no name=cover_letter></div>", "want"),
    ("<div><h3>Resume</h3><p>Upload your CV</p><input type=file id=want></div><div><h3>Additional documents</h3><input type=file></div>", "want"),
    ("<div><label for=no>Certificates (add to your resume)</label><input type=file id=no></div>", ""),
    ("<div><label for=no>Work samples</label><input type=file id=no></div><p>Your resume was sent earlier</p>", ""),
    ("<div><label for=no>Photo for your CV</label><input type=file id=no accept='image/*'></div>", ""),
    ("<div><label for=no>ID proof</label><input type=file id=no></div><div><label for=want>CV</label><input type=file id=want multiple></div>", "want"),
])
def test_resume_never_lands_in_another_upload_field(page, body, want):
    show(page, GH, "<form><label>First name<input></label>" + body + "</form>")
    attach(page, GH)
    files = page.evaluate("[...document.querySelectorAll('input[type=file]')].filter(i => i.files.length).map(i => i.id)")
    assert files in ([want], []) if want else files == []


def test_values_already_on_the_page_survive_every_script(page):
    show(page, GH, "<form><label>First name<input id=a value=Tess></label><label>Email<input id=e value='own@example.org'></label>"
                   "<label>Country<select id=c><option value=''>Select</option><option>India</option><option selected>Nepal</option></select></label>"
                   "<fieldset><legend>Willing to relocate</legend><label><input type=radio name=r value=y>Yes</label>"
                   "<label><input type=radio name=r value=n id=n checked>No</label></fieldset></form>")
    for _ in range(2):
        fill(page, GH)
    assert [page.input_value(s) for s in ("#a", "#e", "#c")] == ["Tess", "own@example.org", "Nepal"] and page.is_checked("#n")
    untouched(page)


@pytest.mark.parametrize("label, status", [
    ("Attach", "attached"), ("Upload file (PDF or DOCX, max 5 MB)", "attached"), ("Drag and drop your file here or browse", "attached"),
    ("Certificates of training", "no_field"), ("Work samples", "unclear"),
])
def test_a_plain_upload_label_under_a_resume_heading_is_the_resume_field(page, label, status):
    show(page, GH, f"<form><label>First name<input></label><div><h3>Resume / CV</h3><label for=f>{label}</label><input type=file id=f></div></form>")
    assert attach(page, GH)["status"] == status


@pytest.mark.parametrize("label", ["Emirates ID", "National Insurance number", "NRIC", "Tax file number", "Driver's license number"])
def test_identity_numbers_are_never_saved(label, monkeypatch):
    import core
    from test_b81_funnel_copilot import _seed_job
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"name": "Taylor Example"}})
    jid, _ = _seed_job("DevOps Engineer", "Acme", GH, score=80)
    out = copilot.owner_answer(jid, {"id": "q12345", "label": label}, "784-0000", save=True)
    assert out["saved"] is False and "never saved" in out["note"]

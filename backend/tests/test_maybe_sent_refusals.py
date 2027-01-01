"""Items 1 and 21: after Submit the site's own words are read. A refusal in the form panel is no question, a request that
may have carried the form stays "maybe sent", and a press that did nothing sent nothing. Invented pages only."""
import pytest

import career_apply_blanks as blanks
import career_apply_browser as cb
from reach_world import JOB, F, browser, isolated_form_environment, posting, world  # noqa: F401

SEND = "fetch('/send',{method:'POST',body:new URLSearchParams(new FormData(f)).toString()})"


def panel(on_submit):
    """The form stands in a panel that is open before Submit is pressed."""
    return posting(f"""<div role=dialog aria-label="Quick apply"><h2>Quick apply</h2><form id=f novalidate>
<label for=nm>Full name *</label><input id=nm name=name required><label for=em>Email *</label><input id=em type=email name=email required>
<label for=cv>Resume *</label><input id=cv type=file name=resume required><p id=er role=alert></p><button type=submit>Submit application</button></form></div>
<script>f.onsubmit=e=>{{e.preventDefault();const say=t=>{{er.textContent=t}};{on_submit}}}</script>""")


def once(world, on_submit, routes=None):  # noqa: F811
    return world({JOB: panel(on_submit), "https://careers.acme.com/send": "{}", **(routes or {})})


SAYINGS = ["We could not submit your application for this role. It may have just closed.", "Your application could not be submitted.",
           "We were unable to process your application.", "Your application was not submitted.", "Sorry, the job has closed.",
           "You have reached the maximum number of applications.", "You are not eligible to apply for this position.",
           "The file is too large.", "Your session has expired.", "Too many requests, slow down.", "Your application was flagged as possible spam.",
           "Submission failed.", "Application failed."]


@pytest.mark.parametrize("says", SAYINGS[:3] + SAYINGS[4:5])
def test_a_refusal_in_the_open_panel_is_reported_word_for_word(world, says):  # noqa: F811
    r = once(world, f"say('{says}')")
    assert r["status"] == "unresolved" and r["reason_code"] == "site_refused" and not r["submission_attempted"], r
    assert says.rstrip(".")[:60] in r["reason"] and "Nothing was sent" in r["reason"] and "asked" not in r["reason"], r


def test_a_refusal_that_disappears_is_still_read(world):  # noqa: F811
    r = once(world, "say('Your application could not be submitted.');setTimeout(()=>say(''),900)")
    assert r["reason_code"] == "site_refused" and not r["submission_attempted"], r


def test_a_refusal_after_a_request_that_was_taken_stays_uncertain(world):  # noqa: F811
    r = once(world, SEND + ".then(()=>say('Your application could not be submitted.'))")
    assert r["status"] == "unconfirmed" and r["submission_attempted"] and "could not be submitted" in r["reason"], r


def test_a_press_that_did_nothing_sent_nothing(world):  # noqa: F811
    r = once(world, "")
    assert r["status"] == "unresolved" and r["reason_code"] == "step_stuck" and not r["submission_attempted"] and "did nothing" in r["reason"] and "Nothing was sent" in r["reason"], r


def test_a_scripted_get_that_says_submit_is_no_silence(world):  # noqa: F811
    r = once(world, "fetch('/api/submit?job=4711')", {"https://careers.acme.com/api/submit": "{}"})
    assert r["status"] == "unconfirmed" and r["submission_attempted"], r


def test_a_real_question_is_still_a_question(world):  # noqa: F811
    r = once(world, "const d=document.createElement('div');d.setAttribute('role','dialog');d.innerHTML='<p>Send now?</p><button>Yes, submit</button>';document.body.append(d)")
    assert r["reason_code"] == "second_confirmation" and not r["submission_attempted"], r


def test_a_question_inside_the_panel_that_was_open_already(world):  # noqa: F811
    r = once(world, "er.innerHTML='Are you sure you want to submit your application? <button type=button>Yes</button>'")
    assert r["reason_code"] == "second_confirmation" and not r["submission_attempted"], r


def test_the_server_says_no_inside_a_success_reply(world):  # noqa: F811
    r = once(world, SEND + ".then(()=>{document.body.innerHTML='<h2>Your application has been submitted.</h2>'})",
             {"https://careers.acme.com/send": '{"success": false, "errors": ["duplicate"]}'})
    assert r["status"] == "unconfirmed" and not r["submission_confirmed"], r


# ---------------------------------------------------------------- the reader of the site's words, without a browser
@pytest.mark.parametrize("says", SAYINGS)
def test_the_reader_knows_a_refusal(says):
    kind, line = blanks.site_refusal(["DevOps Engineer", says])
    assert kind and line == says


@pytest.mark.parametrize("text", [
    "If your application could not be submitted, call us.", "What happens when the job has closed?", "Your application has been submitted.",
    "Please make sure the file is not larger than 5 MB.", "You can submit your application until Friday.", "Applications are processed within two weeks.",
    "Thank you for applying.", "Once the position is closed we will inform you.", "Can I still apply if the job has closed?"])
def test_ordinary_words_are_no_refusal(text):
    assert blanks.site_refusal([text]) == ("", "")


@pytest.mark.parametrize("text", ["Submission successful", "Your form was successfully submitted.", "Your submission has been received.",
                                  "You applied on 3 March 2026", "Your application has now been submitted."])
def test_more_receipts_count_only_with_proof(text):
    assert cb.submission_evidence("Name Email", text, form_gone=True, sent=True)


@pytest.mark.parametrize("text", ["Thank you for your interest", "Reference number 4711", "Applied", "Submission failed", "Submission is not complete"])
def test_these_words_never_count(text):
    assert not cb.submission_evidence("Name Email", text, form_gone=True, sent=True)


@pytest.mark.parametrize("text", ["Submission successful", "Your submission has been received.", "You applied on 3 March 2026"])
def test_the_weak_words_alone_are_not_enough(text):
    assert not cb.submission_evidence("Name Email", text)

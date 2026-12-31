"""What the phone checklist relies on: next step, open answers, and the owner's own answers. Synthetic pages only."""
import json

import pytest
from conftest import launch_chromium
from fastapi.testclient import TestClient

import api
import copilot
import core
import form_qa
from test_b81_funnel_copilot import _seed_job
from test_copilot_filler import App

URL = "https://boards.greenhouse.io/acme/jobs/4001"
PROFILE = {"applicant": {"name": "Taylor Example"}}
PEEK = "window.__nrCopilot.peek()"


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def page(browser):
    tab = browser.new_page()
    tab.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<html></html>"))
    yield tab
    tab.close()


@pytest.fixture
def job(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    # The board's display name differs from the short name on the job, as on real boards. Cached: no request is made.
    core.kv_set("greenhouse:board_name:acme", "Acme Widgets Ltd")
    return _seed_job("DevOps Engineer", "Acme", URL, score=80)[0]


def load(page, body):
    page.goto(URL)
    page.set_content(f"<title>DevOps Engineer</title><h1>DevOps Engineer</h1><form>{body}</form>")


def run(page, js):
    result = json.loads(page.evaluate(js))
    page.wait_for_function("!window.__nrCopilot.status().pending")
    return json.loads(page.evaluate(copilot.copilot_js.STATUS)) if result["state"] == "form" else result


def test_next_step_of_the_same_page_is_noticed_but_not_filled(page, job):
    load(page, '<label>First name<input id=a></label><div id=two hidden><label>Last name<input id=b></label>'
               '<label>Team size<input id=c></label></div>')
    assert run(page, copilot.payload(job)["js"])["filled"] == 1
    assert page.evaluate(PEEK)["fresh"] == 0
    page.evaluate("window.__nrCopilot.stop(); document.getElementById('two').hidden = false")
    page.wait_for_timeout(500)
    assert page.evaluate(PEEK)["fresh"] == 2 and page.input_value("#b") == ""
    assert run(page, copilot.payload(job)["js"])["filled"] == 1 and page.input_value("#b") == "Example"


def test_answers_given_on_the_page_are_no_longer_open(page, job):
    load(page, '<label>First name<input id=a></label><label>Last name<input></label><label>Team size*<input id=c required></label>'
               '<label>Resume<input type=file id=f></label>')
    question = run(page, copilot.payload(job)["js"])["questions"][0]
    seen = page.evaluate(PEEK)
    assert seen["left"] == [question["id"]] and seen["resume"] is False
    page.fill("#c", "12")
    page.set_input_files("#f", {"name": "a.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4"})
    seen = page.evaluate(PEEK)
    assert seen["left"] == [] and seen["resume"] is True


def test_saved_answers_are_reused_for_one_and_for_many_choices(page, job):
    body = """<label>First name<input></label><label>Last name<input></label><label for=s>Shirt size*</label><select id=s required><option value="">Select</option><option>Small</option>
      <option>Large</option></select><fieldset><legend>Which clouds have you used?*</legend>
      <label><input type=checkbox name=cloud value=a>AWS</label><label><input type=checkbox name=cloud value=b>Azure, or similar</label>
      <label><input type=checkbox name=cloud value=c>GCP</label></fieldset>"""
    load(page, body)
    asked = {q["label"]: q for q in run(page, copilot.payload(job)["js"])["questions"]}
    many = asked["Which clouds have you used?"]
    assert many["multi"] is True
    assert copilot.owner_answer(job, asked["Shirt size"], "Large", save=True)["saved"] is True
    out = copilot.owner_answer(job, many, ["AWS", "Azure, or similar"], save=True)
    assert out["saved"] is True
    for js in (out["js"], copilot.payload(job)["js"]):  # now, and on the next form
        load(page, body)
        app = App(page, job, PROFILE)
        app.payload["js"] = js
        assert app.tap()["questions"] == []
        assert page.input_value("#s") == "Large"
        assert page.evaluate("[...document.querySelectorAll('[name=cloud]')].map(c => c.checked)") == [True, True, False]


def test_an_unsaved_answer_is_only_used_once(page, job):
    load(page, "<label>Team size*<input id=c required></label><label>First name<input></label>")
    question = run(page, copilot.payload(job)["js"])["questions"][0]
    out = copilot.owner_answer(job, question, "12")
    run(page, out["js"])
    assert page.input_value("#c") == "12" and out["saved"] is False
    assert not [q for q in form_qa.all_questions() if q.get("answer") == "12"]


@pytest.mark.parametrize("change", [
    {"question": {"id": "x\")+alert(1)", "label": "Team size"}}, {"question": {"id": "q12345", "label": " "}},
    {"question": "Team size"}, {"answer": ""}, {"answer": None}, {"answer": ["a"]}, {"answer": "x" * 5001},
    {"job_id": 0}, {"job_id": True},
])
def test_answer_route_checks_its_input(job, change, monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    client = TestClient(api.create_app())
    head = {"Authorization": "Bearer " + "t" * 40}
    good = {"job_id": job, "question": {"id": "q12345", "label": "Team size"}, "answer": "12"}
    assert client.post("/api/v1/copilot/answer", json=good, headers=head).status_code == 200
    assert client.post("/api/v1/copilot/answer", json={**good, "job_id": 999999}, headers=head).status_code == 404
    assert client.post("/api/v1/copilot/answer", json={**good, **change}, headers=head).status_code == 422


def test_answer_route_needs_the_token(job, monkeypatch):
    # Once only: repeated bad tokens lock the address out for the whole test run.
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(api, "lockout", api._Lockout())
    good = {"job_id": job, "question": {"id": "q12345", "label": "Team size"}, "answer": "12"}
    assert TestClient(api.create_app()).post("/api/v1/copilot/answer", json=good).status_code in (401, 403)

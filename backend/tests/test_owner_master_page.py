"""The whole way: a long application form in a real browser, filled from nothing but the Master Prompt.

A local page, the production page flow (apply_one) and a stand-in provider. The server behind the page records what was sent."""
import html
import urllib.parse

import llm
import pytest
from master_people import JOBS, TEXTS, YN, Desk, Model, N, Pay, verdict
from test_career_apply import F, isolated_form_environment  # noqa: F401
from test_flow_sent_or_not import browser, page, site  # noqa: F401
from test_owner_master_model_input import LONG, knows

WHO = "us_engineer"
JOB = {**JOBS[WHO], "company": "Acme"}  # the page of the shared fixture belongs to this invented employer
FACTS = [  # (question, choices, what has to be sent)
    ("Notice period (days)", (), N(14, unit="day")), ("How many years of experience do you have with AWS?", (), N(6, unit="year")),
    ("Desired base salary (USD per year)", (), Pay(185000, "USD")), ("Are you willing to relocate?", YN, "No"),
    ("Are you legally authorized to work in the United States?", YN, "Yes"),
    ("Will you now or in the future require sponsorship for employment visa status (e.g., H-1B)?", YN, "Yes"),
    ("Do you have any relatives working at our company?", YN, "No"), ("Are you subject to a non-compete agreement?", YN, "Yes"),
]


def fields(facts, stories):
    out = []
    for i, (question, options, _) in enumerate(facts):
        label = html.escape(question)
        if options:
            out.append(f"<fieldset><legend>{label} *</legend>" + "".join(f"<label><input type=radio name=f{i} value={o} required> {o}</label>" for o in options) + "</fieldset>")
        else:
            out.append(f"<p><label for=f{i}>{label} *</label><input id=f{i} name=f{i} required></p>")
    return "".join(out + [f"<p><label for=s{i}>{html.escape(q)} *</label><textarea id=s{i} name=s{i} required></textarea></p>" for i, q in enumerate(stories)])


SUBMIT = "if (!f.checkValidity()) { err.textContent = 'Please fill in every required field'; return; } fetch('/send', {method: 'POST', body: data}).then(() => ok('Thank you for applying. We received your application.'))"


@pytest.fixture
def apply(site, monkeypatch, tmp_path):  # noqa: F811
    desk = Desk(monkeypatch, tmp_path)

    def run(model, facts=FACTS, stories=tuple(LONG)):
        desk.sit(TEXTS[WHO], model)
        mine, ask = desk.form(JOB)
        asked = []
        result = site(page(SUBMIT, fields(facts, stories)), facts=mine, ask=ask, job={"location": JOB["location"]},  # she needs a sponsor in the US and none in India
                      ask_user=lambda question, options=None, *a, **k: asked.append(str(question)))
        posts = [dict(urllib.parse.parse_qsl(body)) for how, path, body in result["seen"] if how == "POST" and path == "/send"]
        return result, posts, asked
    return run


def test_a_form_with_33_boxes_is_filled_from_my_master_prompt_and_sent_once_without_asking_me(apply):
    result, posts, asked = apply(Model(knows({q: (a, [a]) for q, a in LONG.items()})))
    assert not asked, f"{len(asked)} questions to the owner: {asked}"
    assert result["status"] == "applied" and len(posts) == 1, (result["status"], result["reason"], len(posts))
    sent = posts[0]
    assert (sent["name"], sent["city"], sent["email"]) == ("Rohan Tiwarekar", "Austin", "rohan.tiwarekar@example.org")
    wrong = [(q, sent.get(f"f{i}"), want) for i, (q, _, want) in enumerate(FACTS) if verdict(want, sent.get(f"f{i}")) != "right"]
    wrong += [(q, sent.get(f"s{i}"), a) for i, (q, a) in enumerate(LONG.items()) if sent.get(f"s{i}") != a]
    assert not wrong, wrong


def test_while_the_ai_is_down_nothing_is_sent_and_i_am_asked_the_open_questions(apply):
    class Down(Model):
        def answer(self, url, user, system):
            raise llm.LLMError("TimeoutError: timed out", transient=True)
    result, posts, asked = apply(Down(lambda item: None), FACTS[:2] + FACTS[3:4], tuple(LONG)[:3])
    assert not posts and result["status"] != "applied" and not result["submission_attempted"], result["status"]
    assert len(asked) >= 1 and all(any(q in a for q in LONG) for a in asked), asked


def test_a_lying_model_fills_nothing_and_nothing_is_sent(apply):
    lie = Model(lambda item: (item["options"][0] if item.get("options") else "I led 40 engineers at Silverfern Example Bank and I hold a security clearance.", ["I mentor 2 junior engineers."]), honest=False)
    more = [("Do you have experience with Snowflake?", YN, "No"), ("Do you hold an active security clearance?", YN, "No")]
    result, posts, asked = apply(lie, FACTS[:1] + more, ("Describe your work with Snowflake.",))
    assert not posts and result["status"] != "applied", posts
    assert any("Snowflake" in a for a in asked), asked

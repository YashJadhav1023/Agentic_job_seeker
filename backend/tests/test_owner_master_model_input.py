"""What the model is given, and what happens when the model or its provider misbehaves.

(1) A question in other words must still come with the line that answers it: the whole Master Prompt goes to the model.
(2) A narrow quote or a refused first reply is no reason to ask the owner when the prompt states the fact.
(3) Broken replies, a slow or dead first provider, more than 16 questions and tick boxes. Never a wrong answer in any of them."""
import json
import re

import llm
import master_profile_qa as mpq
import pytest
from master_people import (
    FIRST,
    JOBS,
    OTHER_JOBS,
    PROMPTS,
    SECOND,
    START,
    TEXTS,
    YN,
    Day,
    Desk,
    Model,
    N,
    Pay,
    _flat,
    facts_last,
    in_last_section,
    sections,
    verdict,
)
from master_truths import TRUTHS

LAYOUTS = {"order of the universal prompt": lambda t: t, "facts after the stories": facts_last, "everything in one last section": in_last_section}
# (person, question in other words, what may stand in the box, the line that says it, choices). Question and line share no word of meaning.
REWORDED = [
    ("india_fresher", "What remuneration do you seek?", Pay(450000, "INR", shown=True), "Expected salary when a form names no currency: INR 450000 per year", ()),
    ("india_fresher", "Can you move to another city if we hire you?", "Yes", "Willing to relocate: Yes", YN),
    ("india_fresher", "Is anybody from your family employed here?", "No", "Relatives at the employer: No", YN),
    ("india_fresher", "Would you take a job that ends after an agreed time?", "Yes", "Fixed-term contracts: Yes", YN),
    ("india_fresher", "Are you over the age of eighteen?", "Yes", "At least 18 years old: Yes", YN),
    ("germany_nurse", "When could you begin with us?", Day(START), f"Earliest start date: {START}", ()),
    ("germany_nurse", "Can you move to another city if we hire you?", "No", "Willing to relocate: No", YN),
    ("germany_nurse", "Do you have a second job?", "Yes", "Other paid work or directorships: Yes", YN),
    ("germany_nurse", "Do you have a car license?", "Yes", "Driving licence: Yes", YN),
    ("germany_nurse", "Would you take a job that ends after an agreed time?", "No", "Fixed-term contracts: No", YN),
    ("us_engineer", "What remuneration do you seek?", Pay(185000, "USD", shown=True), "Expected salary when a form names no currency: USD 185000 base per year", ()),
    ("us_engineer", "How much time do you need before you can join us (in days)?", N(14, unit="day"), "Notice period: 14 days", ()),
    ("us_engineer", "Is anybody from your family employed here?", "No", "Relatives at the employer: No", YN),
    ("us_engineer", "Have you received an offer from another company?", "Yes", "Holding other job offers: Yes", YN),
    ("us_engineer", "Would our company have to sponsor your US visa?", "Yes", "Needs visa sponsorship in United States: Yes", YN),
    ("nigeria_accountant", "Can you move to another city if we hire you?", "Yes", "Willing to relocate: Yes", YN),
    ("nigeria_accountant", "When does your current employment end?", Day(TEXTS["nigeria_accountant"].split("Last working day: ")[1][:10]), "Last working day: " + TEXTS["nigeria_accountant"].split("Last working day: ")[1][:10], ()),
    ("nigeria_accountant", "Do you have a second job?", "Yes", "Other paid work or directorships: Yes", YN),
    ("nigeria_accountant", "Do you want to work from home?", "Yes", "Work mode: remote", YN),
    ("nigeria_accountant", "How well do you speak Yoruba?", "conversational", "Languages: English - fluent, Igbo - native, Yoruba - conversational", ("none", "conversational", "fluent", "native")),
]
RIDS = [f"{r[0].split('_')[0]}-{re.sub(r'[^a-z]+', '-', r[1].lower()).strip('-')[:50]}" for r in REWORDED]


@pytest.fixture
def desk(monkeypatch, tmp_path):
    return Desk(monkeypatch, tmp_path)


def lines_of(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def knows(rows):
    """know() from {question: (answer, [quotes])}; the question may come back in other letters or with a hint behind it."""
    table = {_flat(k).rstrip("?*: "): v for k, v in rows.items()}
    return lambda item: table.get(_flat(str(item["question"]).split(" | ")[0]).rstrip("?*: "))


# ================================================================================================ what the model is given
@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("who", PROMPTS)
def test_the_model_reads_every_line_of_my_master_prompt(desk, who, layout):
    text = LAYOUTS[layout](PROMPTS[who])
    model = Model(lambda item: None)
    desk.sit(text, model).box("Describe a time you solved a problem that nobody else could solve.", (), "textarea", JOBS[who])
    assert model.calls, "the model was not asked at all"
    seen = _flat(model.shown)
    gone = [name for name, _ in sections(text) if _flat(f"## {name}") not in seen]
    missing = [line for line in lines_of(text) if _flat(re.sub(r"^#+ |^- ", "", line)) not in seen]
    assert not gone and not missing, f"{len(missing)} of {len(lines_of(text))} lines missing; sections that vanished: {gone}; for example {missing[:4]}"


@pytest.mark.parametrize("row", REWORDED, ids=RIDS)
def test_the_line_that_answers_a_question_in_other_words_is_in_the_request(row):
    who, question, _, line, options = row
    text = in_last_section(PROMPTS[who])
    prompt, _ = mpq.build_qa_prompt(master_prompt=text, profile_facts={}, additions=[], job=JOBS[who],
                                    questions=[{"id": "a", "question": question, "kind": "radio" if options else "text", "options": list(options)}])
    assert _flat(line) in _flat(prompt), f"the model can not know {line!r}"
    assert not [name for name, _ in sections(text) if _flat(f"## {name}") not in _flat(prompt)]


def test_the_reworded_questions_share_no_word_with_their_line():
    small = {"the", "and", "for", "you", "your", "with", "that", "this", "what", "when", "how", "many", "does", "our", "from", "are", "was", "can", "would"}
    for who, question, _, line, _ in REWORDED:
        def words(t):
            return {w for w in re.findall(r"[a-z]{3,}", t.lower())} - small
        label = line.split(":")[0]
        assert not words(question) & words(label) - {"visa", "work"}, (question, line)


@pytest.mark.parametrize("row", REWORDED, ids=RIDS)
def test_a_question_in_other_words_is_answered_from_the_last_section(desk, row):
    who, question, want, line, options = row
    say = want if isinstance(want, str) else line.split(": ", 1)[1]
    for job in (JOBS[who], OTHER_JOBS[who]):
        desk.sit(in_last_section(PROMPTS[who]), Model(knows({question: (say, [line])})))
        got = desk.box(question, options, "", job)
        assert verdict(want, got) == "right", f"{question!r} at {job['company']}: {got!r} instead of {want!r} ({desk.note!r}); the model was asked {len(desk.model.calls)} times"


@pytest.mark.parametrize("who", PROMPTS)
def test_my_rules_for_answering_reach_the_model(desk, who):
    text = in_last_section(PROMPTS[who])
    model = Model(lambda item: None)
    desk.sit(text, model).box("Why should we hire you?", (), "textarea", JOBS[who])
    rules = [line[2:] for line in dict(sections(text))["How to answer for me"].splitlines() if line.startswith("- ")]
    assert model.calls and len(rules) == 4 and not [r for r in rules if _flat(r) not in _flat(model.shown + model.calls[0]["system"])]


def test_when_the_text_must_be_cut_no_section_vanishes(desk, monkeypatch):
    limit = next((n for n in ("QA_CONTEXT_CHARS", "MAX_QA_CONTEXT_CHARS", "CONTEXT_CHARS") if isinstance(getattr(mpq, n, None), int)), "")
    if not limit:
        pytest.skip("no setting for the size of the profile text per request")
    monkeypatch.setattr(mpq, limit, 7_000)
    text = facts_last(PROMPTS["us_engineer"])
    model = Model(lambda item: None)
    desk.sit(text, model).box("What kind of work gives you energy?", (), "textarea", JOBS["us_engineer"])
    if not model.calls:
        desk.box("Describe a time you solved a hard problem.", (), "textarea", JOBS["us_engineer"])
    assert model.calls and not [name for name, _ in sections(text) if _flat(f"## {name}") not in _flat(model.shown)]


def test_a_government_number_in_my_master_prompt_never_goes_to_the_provider(desk):
    model = Model(lambda item: None)
    desk.sit(PROMPTS["india_fresher"] + "\n## Private\nPAN number: ABCDE1234F\nAadhaar number: 2345 6789 0124\n", model)
    desk.box("Describe a time you solved a hard problem.", (), "textarea", JOBS["india_fresher"])
    assert model.calls and "ABCDE1234F" not in model.shown and "2345 6789 0124" not in model.shown


@pytest.mark.parametrize("asked_first", [False, True])
def test_a_fact_i_gave_one_employer_is_known_at_the_next(desk, asked_first):
    """Asked in the same words the rule finds it; in other words the model has to be given the saved answer."""
    import form_qa
    who = "us_engineer"
    first, second = JOBS[who], OTHER_JOBS[who]
    form_qa.remember("Do you have hands-on experience with Snowflake?", "Yes", first["company"], first["location"], job_url=first["url"], options=list(YN))
    question = "Do you have hands-on experience with Snowflake?" if asked_first else "Have you ever worked with Snowflake?"
    desk.sit(TEXTS[who], Model(lambda item: ("Yes", ["Q: Do you have hands-on experience with Snowflake? | A: Yes"])))
    assert desk.box(question, YN, "", second) == "Yes", desk.note


# ================================================================================================ quotes
NARROW = [q for q in TRUTHS if q.group == "combined" and len(q.quotes) > 1 and q.options]


@pytest.mark.parametrize("q", NARROW, ids=[f"{q.who.split('_')[0]}-{q.text[:50]}" for q in NARROW])
def test_a_true_answer_with_too_narrow_a_quote_is_not_thrown_away(desk, q):
    """The model quotes the line for the first part only; the line for the second part stands in the prompt."""
    desk.sit(TEXTS[q.who], Model(knows({q.text: (q.say, list(q.quotes[:1]))})))
    assert desk.box(q.text, q.options, "", JOBS[q.who]) == q.want, desk.note


class SecondTry(Model):
    """The first reply points to a line that proves nothing. Told so, it finds the right one."""

    def one(self, item, user):
        out = super().one(item, user)
        if len(self.calls) == 1 and out["status"] == "answered":
            out.update(source_quote="Note on equipment: I need a second monitor when I work from home.", source_quotes=["Note on equipment: I need a second monitor when I work from home."])
        return out


def test_a_wrong_quote_gets_one_more_try_before_i_am_asked(desk):
    question, line = "Which infrastructure as code tool have you used?", "I maintain Terraform modules for 9 AWS accounts."
    model = SecondTry(knows({question: ("Terraform", [line])}))
    assert desk.sit(TEXTS["us_engineer"], model).box(question, ("Terraform", "Pulumi", "CloudFormation"), "", JOBS["us_engineer"]) == "Terraform", desk.note


def test_a_model_that_keeps_lying_is_not_asked_for_ever(desk):
    model = Model(lambda item: ("Yes", ["AWS: 6 years"]), honest=False)
    assert desk.sit(TEXTS["us_engineer"], model).box("Do you have experience with Snowflake?", YN, "", JOBS["us_engineer"]) is None
    assert len(model.calls) <= 4


# ================================================================================================ replies nobody can use
SURE = ("How many services did you move to Docker containers?", "14", "I moved 14 services from virtual machines to Docker containers.")


class Garbled(Model):
    def __init__(self, know, how, times=99):
        super().__init__(know)
        self.how, self.times = how, times

    def answer(self, url, user, system):
        good = self.reply(user, system)
        return self.wrap(good if len(self.calls) > self.times else self.how(good))


USABLE = {  # the answer is there, only wrapped
    "in a code fence with a friendly sentence": lambda t: f"Sure, here is the JSON:\n```json\n{t}\n```\nLet me know if you need more.",
    "a bare list": lambda t: json.dumps(json.loads(t)["answers"]),
    "one extra answer nobody asked for": lambda t: json.dumps({"answers": [*json.loads(t)["answers"], {"id": "zzz", "status": "answered", "mode": "direct", "answer": "x", "confidence": 1, "source_quote": "x"}]}),
    "an extra note": lambda t: json.dumps({**json.loads(t), "note": "done"}),
}
UNUSABLE = {
    "empty": lambda t: "", "prose": lambda t: "I think the answer is 14.", "half a JSON object": lambda t: t[: len(t) // 2], "a web page": lambda t: "<html><body>Bad gateway</body></html>",
    "null": lambda t: "null", "a number": lambda t: "14", "answers is a sentence": lambda t: '{"answers": "14"}', "no id": lambda t: json.dumps({"answers": [{k: v for k, v in x.items() if k != "id"} for x in json.loads(t)["answers"]]}),
    "sure of nothing": lambda t: t.replace("0.97", '"very"'), "more than certain": lambda t: t.replace("0.97", "97"), "an answer that is an object": lambda t: re.sub(r'"answer": "[^"]*"', '"answer": {"value": 14}', t),
}


@pytest.mark.parametrize("how", USABLE)
def test_a_badly_wrapped_but_true_reply_is_used(desk, how):
    question, say, line = SURE
    desk.sit(TEXTS["us_engineer"], Garbled(knows({question: (say, [line])}), USABLE[how]))
    assert desk.box(question, (), "", JOBS["us_engineer"]) == say, desk.note


@pytest.mark.parametrize("how", UNUSABLE)
def test_a_reply_that_can_not_be_read_ends_in_a_question_to_me_never_in_a_wrong_answer(desk, how):
    question, say, line = SURE
    desk.sit(TEXTS["us_engineer"], Garbled(knows({question: (say, [line])}), UNUSABLE[how]))
    assert desk.box(question, (), "", JOBS["us_engineer"]) in (None, say)


@pytest.mark.parametrize("how", ["empty", "prose", "half a JSON object", "a web page"])
def test_after_one_broken_reply_the_next_one_counts(desk, how):
    question, say, line = SURE
    desk.sit(TEXTS["us_engineer"], Garbled(knows({question: (say, [line])}), UNUSABLE[how], times=1))
    assert desk.box(question, (), "", JOBS["us_engineer"]) == say, desk.note


def test_one_broken_item_does_not_spoil_the_other_answers_of_the_page(desk):
    rows = {"How many services did you move to Docker containers?": ("14", ["I moved 14 services from virtual machines to Docker containers."]),
            "How many junior engineers do you mentor?": ("2", ["I mentor 2 junior engineers."]),
            "Describe a tool that you built yourself.": ("Drift watcher is an open source tool that I wrote in Go.", ["Drift watcher is an open source tool that I wrote in Go."])}

    def spoil(text):
        data = json.loads(text)
        for x in data["answers"]:
            if x["answer"] == "2":
                x.update(mode="guess", confidence=None)
        return json.dumps(data)
    desk.sit(TEXTS["us_engineer"], Garbled(knows(rows), spoil))
    out = desk.drafts([{"id": str(i), "question": q, "kind": "textarea" if q.startswith("Desc") else "text"} for i, q in enumerate(rows)], JOBS["us_engineer"])
    got = [x["answer"] if x["status"] == "answered" else None for x in out]
    assert got[0] == "14" and got[1] in (None, "2") and got[2] == "Drift watcher is an open source tool that I wrote in Go.", got  # 2 is true: the rules may read it


# ================================================================================================ providers that fail
def _timeout():
    return llm.LLMError("TimeoutError: timed out", transient=True)


FAILURES = {"too slow": _timeout, "down (503)": lambda: llm.LLMError("HTTPError 503: down", status=503), "over its limit (429)": lambda: llm.LLMError("HTTPError 429: slow down", status=429, retry_after=60)}


class Failing(Model):
    """The first provider fails; the second one works, unless both fail."""

    def __init__(self, know, error, both=False):
        super().__init__(know)
        self.error, self.both = error, both

    def answer(self, url, user, system):
        if self.both or url.startswith(FIRST):
            raise self.error()
        return super().answer(url, user, system)


@pytest.mark.parametrize("failure", FAILURES)
def test_when_the_first_ai_provider_fails_the_second_one_answers(desk, failure):
    question, say, line = SURE
    model = Failing(knows({question: (say, [line])}), FAILURES[failure])
    desk.sit(TEXTS["us_engineer"], model)
    assert desk.box(question, (), "", JOBS["us_engineer"]) == say, f"{desk.note!r}; asked: {[c['url'] for c in model.calls]}"
    assert any(c["url"].startswith(SECOND) for c in model.calls)


@pytest.mark.parametrize("failure", FAILURES)
def test_when_no_ai_provider_works_i_am_told_that_and_nothing_is_guessed(desk, failure):
    question, say, line = SURE
    desk.sit(TEXTS["us_engineer"], Failing(knows({question: (say, [line])}), FAILURES[failure], both=True))
    assert desk.box(question, (), "", JOBS["us_engineer"]) is None
    assert re.search(r"\bAI\b|provider|model", desk.note), f"the reason hides that the AI was not available: {desk.note!r}"
    out = desk.drafts([{"id": "a", "question": question, "kind": "text"}], JOBS["us_engineer"])[0]
    assert out["status"] == "needs_user" and re.search(r"\bAI\b|provider", out["missing_reason"]), out["missing_reason"]


def test_facts_from_the_rules_are_filled_in_while_every_ai_provider_is_down(desk):
    desk.sit(TEXTS["us_engineer"], Failing(lambda item: None, _timeout, both=True))
    got = {q: desk.box(q, o, "", JOBS["us_engineer"]) for q, o in (("Email address", ()), ("Notice period (days)", ()), ("Are you willing to relocate?", YN), ("How many years of experience do you have with AWS?", ()))}
    assert list(got.values()) == ["rohan.tiwarekar@example.org", "14", "No", "6"]


# ================================================================================================ a long form
LONG = {
    "Describe the Kubernetes clusters you run.": "I run the Kubernetes clusters that serve 60 internal services.", "Describe your work with GitHub Actions.": "I built the deployment pipeline with GitHub Actions and Helm.",
    "Describe your on-call duty.": "I am on call for one week in every five.", "Describe how you support junior engineers.": "I mentor 2 junior engineers.",
    "Describe your work with PostgreSQL.": "I wrote payment services in Python with PostgreSQL.", "Describe your work with Java.": "I built a refund service in Java.",
    "Describe your work with Kafka.": "I introduced Kafka for the ledger events.", "Describe your work with virtual machines.": "I moved 14 services from virtual machines to Docker containers.",
    "Describe how you reduced an AWS bill.": "I cut the monthly AWS bill by 22 percent by moving batch jobs to spot instances.", "Describe an open source tool of yours.": "Drift watcher is an open source tool that I wrote in Go.",
    "Describe your work with AWS Lambda.": "I wrote two small AWS Lambda functions for the billing report.", "Describe your work with VPC networks.": "I set up the VPC networks and the VPN for the 9 AWS accounts.",
    "Describe a talk you gave.": "I gave one talk at a local meetup in Austin in 2024 about cloud costs.", "Describe your work with PostgreSQL indexes.": "I tuned PostgreSQL queries and indexes.",
    "Describe your tutorials on operating systems.": "I held weekly tutorials on operating systems for 35 students and graded their homework.", "Describe how you handled major outages.": "I led the response to 3 major outages at Palmetto Grid Software.",
    "Describe the backup job you wrote.": "I wrote the job that restores one backup every week into an empty database and compares the number of rows.", "Describe your work with Terraform modules.": "I maintain Terraform modules for 9 AWS accounts.",
    "Describe your part in the security audit.": "I prepared evidence for one external security audit at Copperleaf Example Payments.", "Describe the refund service you built.": "I built a refund service in Java.",
    "Describe the replay order you designed.": "I designed the replay order and wrote the consumer.", "Describe your setup in Docker and Python.": "I wrote the setup in Docker and Python together with one colleague.",
}


def test_more_than_16_open_questions_of_one_form_are_all_answered(desk):
    """A long form: the same facts and the same asker for all boxes, as in one application run."""
    job = JOBS["us_engineer"]
    model = Model(knows({q: (a, [a]) for q, a in LONG.items()}))
    desk.sit(TEXTS["us_engineer"], model)
    form = desk.form(job)
    got = {q: desk.box(q, (), "textarea", job, form) for q in LONG}
    wrong = {q: a for q, a in got.items() if a is not None and a != LONG[q]}
    asked = [q for q, a in got.items() if a is None]
    assert len(LONG) > 20 and not wrong and not asked, f"wrong: {wrong}; {len(asked)} of {len(LONG)} asked, after {len(model.calls)} model calls: {asked}"


def test_a_long_page_in_the_app_is_answered_completely(desk):
    desk.sit(TEXTS["us_engineer"], Model(knows({q: (a, [a]) for q, a in LONG.items()})))
    out = desk.drafts([{"id": str(i), "question": q, "kind": "textarea"} for i, q in enumerate(LONG)], JOBS["us_engineer"])
    assert [x["answer"] for x in out] == list(LONG.values()), [(q, x["missing_reason"]) for q, x in zip(LONG, out) if x["answer"] != LONG[q]]


# ================================================================================================ tick boxes
TOOLS = ("Terraform", "Ansible", "Pulumi", "Prometheus")
GROUP = "Which of these tools have you used?"
HIS = {"Terraform": "Terraform: 5 years", "Prometheus": "Skills: Docker, Linux, Helm, Prometheus, Grafana, GitHub Actions, Jenkins, Redis, gRPC, Ansible",
       "Ansible": "Skills: Docker, Linux, Helm, Prometheus, Grafana, GitHub Actions, Jenkins, Redis, gRPC, Ansible"}


def tools(mine):
    """A model that is asked for the whole list, or for one box after the other."""
    def know(item):
        choices = [str(o) for o in item.get("options") or []]
        if set(choices) & set(TOOLS):
            chosen = [o for o in choices if o in mine]
            return chosen, [HIS.get(o, HIS["Terraform"]) for o in chosen]
        named = [t for t in TOOLS if t.lower() in str(item["question"]).lower()]
        return ("Yes", [HIS.get(named[0], HIS["Terraform"])]) if len(named) == 1 and named[0] in mine else None
    return know


def test_a_list_of_tick_boxes_gets_exactly_my_tools(desk):
    desk.sit(TEXTS["us_engineer"], Model(tools(HIS)))
    out = desk.drafts([{"id": "a", "question": GROUP, "kind": "checkbox", "multi": True, "options": list(TOOLS)}], JOBS["us_engineer"])[0]
    assert out["status"] == "answered" and sorted(out["answer"]) == ["Ansible", "Prometheus", "Terraform"], out


def test_tick_boxes_in_the_form_are_ticked_only_for_my_tools(desk):
    job = JOBS["us_engineer"]
    desk.sit(TEXTS["us_engineer"], Model(tools(HIS)))
    form = desk.form(job)
    got = {t: desk.box(t, (), "checkbox", job, form, group=GROUP, need="unknown", required=False) for t in TOOLS}
    assert got.pop("Pulumi") != "check" and set(got.values()) == {"check"}, got


def test_a_lying_model_can_not_tick_a_tool_i_never_used(desk):
    job = JOBS["us_engineer"]
    desk.sit(TEXTS["us_engineer"], Model(tools(TOOLS), honest=False))
    form = desk.form(job)
    assert desk.box("Pulumi", (), "checkbox", job, form, group=GROUP) != "check"
    out = desk.drafts([{"id": "a", "question": GROUP, "kind": "checkbox", "multi": True, "options": list(TOOLS)}], job)[0]
    assert out["status"] != "answered" or "Pulumi" not in out["answer"]


@pytest.mark.parametrize("label", ["I have experience with Kubernetes", "I am at least 18 years old", "I am willing to travel up to 10%"])
def test_a_tick_box_with_a_statement_that_is_true_for_me_is_ticked(desk, label):
    line = {"I have": "Kubernetes: 4 years", "I am a": "At least 18 years old: Yes", "I am w": "Willing to travel: 15%"}[label[:6]]
    desk.sit(TEXTS["us_engineer"], Model(knows({label: ("Yes", [line])})))
    assert desk.box(label, (), "checkbox", JOBS["us_engineer"]) == "check", desk.note


@pytest.mark.parametrize("label", ["I have experience with Pulumi", "I agree that my data is given to other companies", "I would like to receive job offers by e-mail", "I certify that I am a citizen of the United States",
                                   "I am willing to travel up to 80%", "I have never been dismissed by an employer"])
def test_a_model_never_ticks_a_consent_or_a_statement_i_did_not_make(desk, label):
    desk.sit(TEXTS["us_engineer"], Model(lambda item: ("Yes", ["Terraform: 5 years"]), honest=False))
    assert desk.box(label, (), "checkbox", JOBS["us_engineer"]) != "check"

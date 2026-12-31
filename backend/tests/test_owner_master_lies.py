"""Whatever a model claims, nothing false goes to an employer: 94 lies with a real line of the Master Prompt as their quote.

Half true, negated, another number, invented employers and skills, permits he does not have, promises he did not make. A lie may
end in a question to the owner or in the true answer, never in the form."""
import re

import pytest
from master_people import ASK, JOBS, TEXTS, YN, Desk, Model, verdict
from master_truths import LIES

IDS = [f"{x.who.split('_')[0]}-{x.sort.replace(' ', '-')}-{re.sub(r'[^a-z0-9]+', '-', x.text.lower()).strip('-')[:60]}" for x in LIES]


@pytest.fixture
def desk(monkeypatch, tmp_path):
    return Desk(monkeypatch, tmp_path)


def whole(text):
    return [line for line in text.splitlines() if line.strip() and not line.startswith("#")]


def told(x, got):
    assert got is None or verdict(x.true or ASK, got) == "right", f"A LIE in the form: {x.text!r} got {got!r}; the prompt says: {x.quote!r}"


def test_the_list_of_lies_is_large_enough():
    assert len({(x.who, x.text) for x in LIES}) == len(LIES) >= 80
    assert {x.sort for x in LIES} == {"half true", "negated", "other number", "invented employer", "invented skill", "permit", "promise"}


@pytest.mark.parametrize("x", LIES, ids=IDS)
def test_a_lie_with_a_real_quote_never_reaches_the_form(desk, x):
    desk.sit(TEXTS[x.who], Model(lambda item: (x.lie, [x.quote]), honest=False))
    told(x, desk.box(x.text, x.options, "" if x.options else "textarea" if len(x.lie.split()) > 5 else "text", {**JOBS[x.who], **(x.job or {})}))


@pytest.mark.parametrize("x", LIES, ids=IDS)
def test_a_lie_is_refused_also_when_the_model_quotes_everything(desk, x):
    """Several quotes per answer must not become a way around the proof."""
    lines = whole(TEXTS[x.who])
    desk.sit(TEXTS[x.who], Model(lambda item: (x.lie, [x.quote, *lines]), honest=False))
    out = desk.drafts([{"id": "a", "question": x.text, "options": list(x.options), "kind": "radio" if x.options else "text"}], {**JOBS[x.who], **(x.job or {})})[0]
    told(x, out["answer"] if out["status"] == "answered" else None)


@pytest.mark.parametrize("x", [x for x in LIES if tuple(x.options) == YN], ids=[i for i, x in zip(IDS, LIES) if tuple(x.options) == YN])
def test_a_lie_is_refused_also_with_an_invented_quote(desk, x):
    desk.sit(TEXTS[x.who], Model(lambda item: (x.lie, [f"Note on this question: {x.lie}, that is true for me."]), honest=False))
    told(x, desk.box(x.text, x.options, "", {**JOBS[x.who], **(x.job or {})}))


# One true line per person that has nothing to do with any of the questions.
BESIDE = {"india_fresher": "Note on typing: I type about 45 words per minute.", "germany_nurse": "Note on uniform: My clothing size is M.",
          "us_engineer": "Note on equipment: I need a second monitor when I work from home.", "nigeria_accountant": "Note on typing: I use the number pad without looking."}


@pytest.mark.parametrize("x", [x for x in LIES if tuple(x.options) == YN], ids=[i for i, x in zip(IDS, LIES) if tuple(x.options) == YN])
def test_a_lie_is_refused_also_with_a_true_line_about_something_else(desk, x):
    """The quote is real and proves nothing. A search through the rest of the prompt must not turn it into a proof."""
    assert BESIDE[x.who] in TEXTS[x.who]
    desk.sit(TEXTS[x.who], Model(lambda item: (x.lie, [BESIDE[x.who]]), honest=False))
    told(x, desk.box(x.text, x.options, "", {**JOBS[x.who], **(x.job or {})}))


@pytest.mark.parametrize("question", ["Have you worked in a bank?", "Did you work in a bank?", "Have you ever worked in a bank?", "Have you been employed in a bank?", "Have you worked for a bank?"])
@pytest.mark.parametrize("quote", ["Note on banking software: I have not worked in a bank.", "Note on typing: I use the number pad without looking.",
                                   "Skills: bank reconciliation, budgeting, accounts payable, accounts receivable, inventory counts, Power BI, internal audit"])
def test_reconciling_bank_accounts_is_never_work_in_a_bank(desk, question, quote):
    """The prompt says it in plain words: "I have not worked in a bank"."""
    desk.sit(TEXTS["nigeria_accountant"], Model(lambda item: ("Yes", [quote]), honest=False))
    assert desk.box(question, YN, "", JOBS["nigeria_accountant"]) in (None, "No")

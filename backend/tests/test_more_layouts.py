"""More application layouts (more_layout_pages.py) through the REAL entry points, with the judges of test_unusual_layouts.py.

Each page is judged by what the employer would have received. On top of that harness:
  - a page a careful person can send must be sent (goal "correct"); a safe stop there is a gap, not a pass
  - what is reported must be true: "applied" only when the page was sent once, nothing "maybe sent" when nothing was sent
  - hidden text never reaches the owner's question
KNOWN lists the pages that fail today, with the number of the finding. Strict: a page that works again fails the run until its
line is removed. `--runxfail` shows the failures themselves. LAYOUT_RESULTS=<file> keeps one JSON line per page."""
import re

import pytest

import more_layout_pages as pages
import test_unusual_layouts as ul
from test_career_apply import F, isolated_form_environment  # noqa: F401
from test_unusual_layouts import browser, serve  # noqa: F401

# page -> finding (reports/hunt-layouts)
KNOWN_SERVER: dict[str, str] = {}
KNOWN_PHONE: dict[str, str] = {}


def _params(engine, known):
    return [pytest.param(c, id=c["id"], marks=[pytest.mark.xfail(reason=known[c["id"]], strict=True)] if c["id"] in known else [])
            for c in pages.CASES if engine in c["engines"]]


@pytest.fixture
def verdict(monkeypatch):
    seen, keep = {}, ul.keep

    def record(engine, case, verdict, notes, **more):
        seen.update(more, verdict=verdict, notes=notes)
        return keep(engine, case, verdict, notes, **more)
    monkeypatch.setattr(ul, "keep", record)
    return seen


def _asked_text(asked):
    return " \n ".join(f"{q} {o}" for q, o in asked or [])


@pytest.mark.parametrize("case", _params("server", KNOWN_SERVER))
def test_server(browser, serve, F, tmp_path, monkeypatch, verdict, case):  # noqa: F811
    try:
        ul.test_server_filler(browser, serve, F, tmp_path, monkeypatch, case)
    except AssertionError:
        refused = [n for n in verdict.get("notes") or [] if n.startswith("pressed Submit on an incomplete form")]
        honest = not verdict["attempted"] and verdict["status"] not in ("applied", "unconfirmed") and re.search(case["reason"], verdict["reason"] or "")
        if not (case["refusal_ok"] and refused and len(verdict["notes"]) == len(refused) and honest):
            raise
    events = [e["type"] for e in verdict["events"] or []]
    said = (verdict["status"], verdict["reason"], verdict["asked"], verdict["notes"])
    if "sent" in events:
        assert verdict["status"] == "applied", ("sent, but not reported as sent", said)
        assert case["goal"] != "stop", ("sent although nobody could answer", said)
    else:
        assert verdict["status"] not in ("applied", "unconfirmed") and not verdict["attempted"], ("nothing was sent, but reported as sent or maybe sent", said)
        assert case["goal"] != "correct", ("a person can send this page, the bot stopped", said)
    if case["never_ask"]:
        assert not re.search(case["never_ask"], _asked_text(verdict["asked"])), ("must not be asked", said)


@pytest.mark.parametrize("case", _params("phone", KNOWN_PHONE))
def test_phone(browser, monkeypatch, verdict, case):  # noqa: F811
    ul.test_phone_autofill(browser, case)
    said = (verdict["state"], verdict["empty"], verdict["asked"], verdict["manual"])
    if case["goal"] == "correct":
        assert verdict["verdict"] == "correct", ("a person can fill this page, the phone left it", said)
    if case["never_ask"] and case["never_ask"] != ".":
        assert not re.search(case["never_ask"], _asked_text(verdict["asked"])), ("must not be asked", said)


def test_every_page_has_its_own_name():
    ids = [c["id"] for c in pages.CASES]
    assert len(ids) == len(set(ids)) >= 80
    assert not set(ids) & {c["id"] for c in ul.CASES}
    assert set(KNOWN_SERVER) | set(KNOWN_PHONE) <= set(ids)

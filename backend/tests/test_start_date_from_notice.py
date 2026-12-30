"""The page fillers know the same start date as decide(): a field counted as answerable is never left empty."""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))
from ats import kit, workday  # noqa: E402
from career_apply_decide import decide  # noqa: E402

LABEL = "What is your desired start date?*"


def _workday(F, required=True):
    return tuple(workday._date_value({"id": "x", "label": LABEL, "section": f"dateSection{p}-input", "required": required}, F)
                 for p in ("Year", "Month", "Day"))


@pytest.mark.parametrize("recorded", [None, "2020-01-01"])
def test_notice_period_fills_the_workday_start_date_like_decide(recorded):
    F = {"notice_days": 30, "earliest_start_date": recorded, "qa": {}}
    want = (date.today() + timedelta(days=30)).isoformat()
    act, value, _ = decide({"kind": "text", "label": LABEL, "required": True, "options": []}, F, {"title": "Engineer"})
    assert (act, value) == ("fill", want)
    assert "-".join(_workday(F)) == want


def test_recorded_future_date_wins_and_unknown_notice_stays_unanswered():
    assert _workday({"notice_days": 30, "earliest_start_date": "2099-02-03", "qa": {}}) == ("2099", "02", "03")
    assert _workday({"notice_days": None, "qa": {}}) == ("", "", "")
    assert _workday({"notice_days": 30, "serving_notice": True, "qa": {}}) == ("", "", "")
    assert kit.start_date_parts({"earliest_start_date": "ASAP", "notice_days": 30}, True) is None
    assert _workday({"notice_days": 30, "qa": {}}, required=False) == ("", "", "")  # an optional date stays empty

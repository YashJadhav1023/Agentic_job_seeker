"""'No' to 'Is this for this job?' is kept on the server; a single failure of a site is no outage; a missing limit is not 'no limit'."""
import copy
from pathlib import Path

import pytest
import yaml

import apply_confirm
import core
import review_inbox
import services
from flow_world import ME, Imap, pushes, raw, world  # noqa: F401
from test_flow_evidence import _state, _uncertain


def _mail(n=1):
    return raw("Globex <jobs@globex.com>", f"Thank you for applying {n}", "Thank you for applying to Globex. We received your application.")


def test_no_keeps_the_job_open_and_that_mail_is_never_offered_again(world, pushes):
    """One mail is one question: it used to be put to both jobs."""
    a, b = _uncertain("Data Engineer", ago=2 * 3600), _uncertain("Platform Engineer")  # two open attempts: the mail proves neither

    def offered():
        return {i["job_id"] for i in review_inbox.items() if i.get("maybe_receipt")}

    first, second = _mail(), _mail(2)  # the same mails are read again on every check
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([first]))
    assert offered() == {a}  # the attempt the mail follows most closely
    assert review_inbox.act("not_this_mail", [a]) == {"done": [a], "skipped": [], "run_id": None}
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([first]))
    assert offered() == set() and _state(a) == _state(b) == "form_unconfirmed"
    assert not review_inbox.act("not_this_mail", [a])["done"]  # nothing is waiting any more
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([first, second]))
    assert offered() == {a}  # another mail is a new question


def test_a_service_is_shown_as_down_only_after_the_owner_was_told(world, pushes):
    for n in range(1, 4):
        services.down("naukri_search", "The page could not be read.", ME, after=3)
        assert bool(services.down_now()) == (n >= 3) == bool(pushes)
    services.up("naukri_search")
    assert not services.down_now()
    services.down("mail_read", "Google refused the password.", ME, after=1)
    services.down("mail_read", "The connection timed out.", ME, after=6)
    assert services.down_now()["mail_read"]  # the refused password still stands


@pytest.mark.parametrize("limit, shown", [({}, "missing"), ({"max_applies_per_day_total": None}, None), ({"max_applies_per_day_total": 7}, 7)])
def test_a_missing_daily_limit_is_not_reported_as_no_limit(world, monkeypatch, limit, shown):
    import server
    profile = copy.deepcopy(yaml.safe_load((Path(core.__file__).parents[1] / "profile.example.yaml").read_text(encoding="utf-8")))
    profile["limits"].pop("max_applies_per_day_total", None)
    profile["limits"].update(limit)
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    assert server.HANDLERS["hub_status"]({})["today"]["caps"].get("applications", "missing") == shown

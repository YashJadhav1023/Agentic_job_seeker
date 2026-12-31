"""What the app keeps about accounts at employer sites, and the sign-in window's commands. No browser."""
import json

import pytest

import account_step
import core
import remote_view
import site_accounts as sa

HOST = "jobs.nordwind.example"
URL = f"https://{HOST}/careers/login"
ME = "asha@example.com"


@pytest.fixture(autouse=True)
def secrets_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")


def test_a_repeated_sign_up_keeps_its_password():
    pw = sa.reserve(HOST, ME)
    assert not sa.open_claim(HOST)["sent"]
    sa.mark_sent(HOST, pw)
    assert sa.open_claim(HOST)["sent"] and sa.reserve(HOST, ME) == pw


def test_a_sign_up_that_was_not_sent_leaves_nothing_but_a_sent_one_stays():
    pw = sa.reserve(HOST, ME)
    sa.mark_sent(HOST, pw)
    sa.unsent(HOST, pw, pressed=True)
    assert not sa.pending(HOST)
    pw = sa.reserve(HOST, ME)
    sa.mark_sent(HOST, pw)
    assert sa.reserve(HOST, ME) == pw
    sa.unsent(HOST, pw, pressed=False)
    assert sa.pending(HOST) and sa.open_claim(HOST)["password"] == pw


def test_sign_up_alone_is_not_proof_and_a_refusal_reopens_it():
    pw = sa.reserve(HOST, ME)
    sa.mark_sent(HOST, pw)
    assert sa.confirm(HOST) and sa.get(HOST)["password_unproven"]
    sa.refuse_password(HOST, pw)
    claim = sa.open_claim(HOST)
    assert not sa.get(HOST) and claim["tested"] and claim["password"] == pw
    assert not sa.owner_managed(URL)


def test_a_login_that_once_worked_and_is_refused_belongs_to_the_owner():
    pw = sa.create(HOST, ME)
    sa.record_sign_in(URL, by_owner=False)
    sa.refuse_password(HOST, pw)
    assert sa.owner_managed(URL) and not sa.get(HOST)


def test_no_account_here_reopens_the_sign_up_but_keeps_a_working_login():
    pw = sa.reserve(HOST, ME)
    sa.mark_exists(HOST, pw)
    assert sa.account_exists(HOST) and sa.owner_managed(URL)
    assert sa.no_account_here(URL) and not sa.owner_managed(URL) and not sa.account_exists(HOST)
    sa.record_sign_in(URL)
    assert sa.no_account_here(URL) and not sa.owner_managed(URL)
    pw = sa.create(HOST, ME)
    sa.no_account_here(URL)
    assert sa.get(HOST)["password"] == pw


def _forget_proof():
    data = json.loads(sa._sessions_path().read_text())
    for rec in data["sites"].values():
        rec.pop("proven", None)
    sa._write_private(sa._sessions_path(), data)


def test_records_made_from_a_tap_on_done_stop_blocking_and_are_shown_honestly():
    sa.record_sign_in(URL)
    assert sa.owner_managed(URL) and sa.signed_in(URL)
    _forget_proof()
    assert not sa.owner_managed(URL) and not sa.signed_in(URL)
    row = next(r for r in sa.employer_overview() if r["host"] == HOST)
    assert row["state"] == "unfinished" and "never saw this site signed in" in row["detail"]


@pytest.mark.parametrize("text,want", [
    ("Password must be 8-12 characters.", {"min": 8, "max": 12}),
    ("Your password must be at least 10 characters and contain a special character (!@#)", {"min": 10, "symbols": "!@#"}),
    ("Passwords cannot contain special characters", {"symbols": ""}),
    ("Password: no more than 2 identical characters", {}),
    ("Upload a file up to 5 MB", {}),
])
def test_password_rules(text, want):
    assert sa.password_rules(text) == want


def test_passwords_follow_the_rules():
    for _ in range(50):
        pw = sa._password(False, {"min": 8, "max": 12, "symbols": "!"})
        assert len(pw) == 12 and pw[0].isalpha() and "!" in pw and all(a != b for a, b in zip(pw, pw[1:]))
        assert sa._password(False, {"symbols": ""}).isalnum()


@pytest.mark.parametrize("text,said", [
    ("Already have an account? Sign in", False), ("An account with this email already exists.", True),
    ("Diese Adresse ist bereits registriert", True), ("Is this email already registered?", False)])
def test_only_a_statement_says_that_an_account_exists(text, said):
    assert account_step._says(account_step.EXISTS_RX, text) is said


@pytest.mark.parametrize("issue", ["", "account_exists", "owner_account", "unconfirmed_registration", "mail_timeout"])
def test_sign_in_request_fits_and_names_google(issue):
    text = account_step.sign_in_request("the form asks to create an account / log in", issue, True)
    assert len(text) <= 300 and "Google sign-in does not work in this window" in text and "create one for me" in text


class Page:
    url = URL

    def __init__(self):
        self.pages = []


def test_create_account_command_only_where_it_is_offered():
    taps = []
    assert "create_account" in remote_view.FEATURES
    with remote_view.session(7, Page()):
        with pytest.raises(ValueError):
            remote_view.enqueue_batch(7, [{"type": "create_account"}])
    remote_view.on_create_account(8, lambda: taps.append(1))
    with remote_view.session(8, Page()) as tick:
        remote_view.enqueue_batch(8, [{"type": "create_account"}])
        tick()
    assert taps == [1]
    with remote_view.session(8, Page()):
        with pytest.raises(ValueError):
            remote_view.enqueue_batch(8, [{"type": "create_account"}])


def test_frame_headers_tell_the_offer_and_the_google_note():
    head = remote_view.frame_headers({"create_account": True, "url": "https://accounts.google.com/v3/signin"})
    assert head["X-Sign-In-Options"] == "create_account" and head["X-Page-Note"] == "google_sign_in_blocked"
    assert not {"X-Sign-In-Options", "X-Page-Note"} & set(remote_view.frame_headers({"url": URL}))

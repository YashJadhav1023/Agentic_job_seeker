"""Contract 3.3, P8 and 12.4: "sent", "not sent" or "unknown" is decided from proof, and Submit is pressed once.

A loopback server records every request that reaches it, so each test compares what the bot says with what was sent.
Synthetic people only. The 700 ms production pause between the steps stays."""
import base64
import hashlib
import http.server
import threading
import time

import pytest

import career_apply as ca
import career_apply_browser as cb
from conftest import launch_chromium
from test_career_apply import F, isolated_form_environment  # noqa: F401

PAUSE_MS = 700


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


class _Handler(http.server.BaseHTTPRequestHandler):
    log_message = lambda *a, **k: None  # noqa: E731

    def _answer(self, body: bytes):
        path = self.path.split("?")[0]
        self.server.seen.append((self.command, self.path, body.decode("utf-8", "replace")))
        route = self.server.routes.get(path, (200, "{}", 0))
        status, text, delay, *headers = route(self) if callable(route) else route
        time.sleep(delay)
        if not status:  # the line is cut
            self.close_connection = True
            return
        self.send_response(status)
        for name, value in (headers[0] if headers else {}).items():
            self.send_header(name, value)
        self.send_header("content-type", "text/javascript" if path.endswith(".js") else "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(text.encode())

    def do_POST(self):
        self._answer(self.rfile.read(int(self.headers.get("content-length") or 0)))

    def do_GET(self):
        if self.path == "/ws":  # one WebSocket message, recorded like a POST
            key = self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
            self.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "
                              + base64.b64encode(hashlib.sha1(key.encode()).digest()).decode() + "\r\n\r\n").encode())
            size = self.rfile.read(2)[1] & 127
            size = int.from_bytes(self.rfile.read(2), "big") if size == 126 else size
            mask = self.rfile.read(4)
            self.server.seen.append(("WS", self.path, bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(size))).decode()))
            self.close_connection = True
            return
        self._answer(b"")


@pytest.fixture
def site(browser, tmp_path, monkeypatch, F):  # noqa: F811
    refuse = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else refuse(u))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def run(html, routes=None, facts=None, dry=False, platform="career", job=None, **kw):
        srv.routes = {"/form.html": (200, html, 0), **(routes or {})}
        srv.seen = []
        ctx = browser.new_context()
        try:
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("http://127.0.0.1:", "http://localhost:")) else r.abort())
            res = ca.apply_one(ctx, {"id": 91, "url": f"http://127.0.0.1:{srv.server_address[1]}/form.html", "title": "DevOps Engineer",
                                     "company": "Acme", **(job or {})}, facts or F, dry, platform=platform, shot_dir=tmp_path / "shots",
                               step_pause_ms=PAUSE_MS, **kw)
            print(f"RESULT {res['status']} {res.get('reason_code')} {res.get('reason')}")  # shown only when a test fails
            res["seen"] = list(srv.seen)
            res["sends"] = [s for s in srv.seen if "asha@example.com" in s[2] or "asha%40example.com" in s[1] + s[2]]
            return res
        finally:
            ctx.close()
    yield run
    srv.shutdown()
    srv.server_close()


def page(on_submit, fields="", script="", button="Submit application"):
    """on_submit runs with `data` (the form as text) and may use ok(text): the form is replaced by that text."""
    return f"""<!doctype html><meta charset=utf-8><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f novalidate><label for=nm>Name *</label><input id=nm name=name required>
 <label for=ct>City *</label><input id=ct name=city required>
 <label for=em>Email *</label><input id=em type=email name=email required>{fields}
 <div id=err role=alert></div><button type=submit>{button}</button></form>
<script>
 window.presses = 0;
 const $ = id => document.getElementById(id), ok = t => {{ document.body.innerHTML = '<h2>' + t + '</h2>'; }};
 f.onsubmit = e => {{ e.preventDefault(); window.presses++; const data = new URLSearchParams(new FormData(f)).toString(); {on_submit} }};
 {script}
</script></body>"""


SEND = "fetch('/send', {method: 'POST', body: data})"
WEAK = "Thank you for your job application."


# ---------------------------------------------------------------- P8: the weaker success sentences
@pytest.mark.parametrize("text", [WEAK, "Application submitted", "Your job application was received.", "We got your job application, thank you!"])
def test_a_receipt_counts_when_the_form_is_gone_and_the_site_took_a_request(site, text):
    r = site(page(f"{SEND}.then(() => ok('{text}'));"))
    assert r["status"] == "applied" and r["submission_confirmed"] and len(r["sends"]) == 1, r


@pytest.mark.parametrize("on_submit,routes", [
    (f"ok('{WEAK}');", {}),
    (f"{SEND}.then(() => ok('{WEAK}'));", {"/send": (500, "no", 0)}),
    (f"{SEND}.then(() => {{ $('err').textContent = '{WEAK}'; }});", {}),
], ids=["no_request", "server_error", "form_still_there"])
def test_a_receipt_without_proof_is_unknown_never_sent_or_not_sent(site, on_submit, routes):
    r = site(page(on_submit), routes)
    assert r["status"] == "unconfirmed" and r["submission_attempted"] and not r["submission_confirmed"], r
    assert len(r["sends"]) <= 1


@pytest.mark.parametrize("text", [
    "Your application will be complete once you verify your email address.",
    "Your application has not been submitted.",
    "Before your application is submitted, please check your data.",
])
def test_a_condition_or_a_denial_is_no_receipt(site, text):
    r = site(page(f"{SEND}.then(() => ok('{text}'));"))
    assert r["status"] != "applied" and not r["submission_confirmed"] and len(r["sends"]) == 1, r


# ---------------------------------------------------------------- 12.4: no second Submit
ERROR = "$('err').textContent = 'Please enter a valid email address';"


@pytest.mark.parametrize("send", [
    SEND,
    "navigator.sendBeacon('/send', data)",
    "navigator.sendBeacon('/send', new Blob([data], {type: 'application/json'}))",
    "(() => { const w = new WebSocket('ws://' + location.host + '/ws'); w.onopen = () => w.send(data); })()",
    "(() => { const i = document.createElement('iframe'); i.name = 'out'; document.body.append(i); const g = f.cloneNode(true); g.id = 'g';"
    " g.action = '/send'; g.method = 'post'; g.target = 'out'; g.hidden = true; document.body.append(g); g.submit(); g.remove(); })()",
    "(() => { const w = new SharedWorker('/w.js'); w.port.postMessage(data); })()",
    "(() => { new Image().src = '/pixel?' + data; })()",
], ids=["fetch", "beacon", "blob_beacon", "websocket", "form_in_a_frame", "shared_worker", "get_with_the_answers"])
def test_an_error_after_a_request_left_the_browser_is_unknown_and_not_pressed_again(site, send):
    r = site(page(f"{send}; setTimeout(() => {{ {ERROR} }}, 400);"),
             {"/w.js": (200, "onconnect = e => { e.ports[0].onmessage = m => fetch('/send', {method: 'POST', body: m.data}); };", 0)})
    assert r["status"] == "unconfirmed" and r["submission_attempted"], r
    assert len(r["sends"]) == 1, r["seen"]


def test_an_error_before_the_application_is_sent_late_is_not_pressed_again(site):
    # The site refuses at once and still sends what it holds a second later.
    r = site(page(f"{ERROR} setTimeout(() => {SEND}, 1200);"))
    assert r["status"] == "unconfirmed" and len(r["sends"]) == 1, r


def test_a_late_confirmation_is_waited_for(site, monkeypatch):
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 8000)
    r = site(page(f"{SEND}.then(() => ok('Thank you! Your application has been submitted.'));"), {"/send": (200, "{}", 2)})
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


def test_a_redirect_after_an_error_is_followed_and_nothing_is_sent_twice(site):
    r = site(page(f"{SEND}.then(() => {{ {ERROR} setTimeout(() => {{ location.href = '/done.html'; }}, 1500); }});"),
             {"/done.html": (200, "<h1>Thank you! Your application has been submitted.</h1>", 0)})
    assert r["status"] in ("applied", "unconfirmed") and len(r["sends"]) == 1, r


def test_a_refusal_with_no_request_at_all_is_not_sent(site):
    r = site(page("$('err').textContent = 'Badge number is required';", '<label for=bn>Badge number</label><input id=bn name=badge>'))
    assert r["status"] == "unresolved" and not r["submission_attempted"] and r["sends"] == [], r


# ---------------------------------------------------------------- a second question after Submit
DIALOG = ("document.body.insertAdjacentHTML('beforeend', '<div role=dialog aria-modal=true style=\"position:fixed;inset:20px;background:#fff\"><p>Are you sure you want "
          "to submit your application?</p><button type=button id=yes>Yes, submit</button><button type=button>Cancel</button></div>');"
          "$('yes').onclick = () => { fetch('/send', {method:'POST', body:data}); };")


@pytest.mark.parametrize("on_submit", [DIALOG, "if (confirm('Are you sure you want to submit?')) " + SEND + ";"], ids=["dialog", "browser_box"])
def test_a_second_confirmation_is_reported_and_not_pressed(site, on_submit):
    r = site(page(on_submit))
    assert r["status"] == "unresolved" and r["reason_code"] == "second_confirmation" and not r["submission_attempted"], r
    assert r["sends"] == [] and "Are you sure" in r["reason"], r


# ---------------------------------------------------------------- the wording rule by itself
@pytest.mark.parametrize("text,form_gone,sent,counts", [
    (WEAK, True, True, True), (WEAK, True, False, False), (WEAK, False, True, False), (WEAK, False, False, False),
    ("Thank you! Your application has been submitted.", False, False, True),
    ("If your application has been received, you will get an email.", True, True, False),
    ("Your application could not be submitted.", True, True, False),
    ("Thank you for visiting our careers page.", True, True, False),
    ("Submit your application", True, True, False),
])
def test_submission_evidence(text, form_gone, sent, counts):
    assert bool(cb.submission_evidence("Name Email", text, form_gone=form_gone, sent=sent)) is counts


def test_old_text_is_never_evidence():
    assert not cb.submission_evidence(WEAK, WEAK, form_gone=True, sent=True)

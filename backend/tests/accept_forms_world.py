"""World of the test_accept_forms_* acceptance tests (items 1, 5, 9, 21, 22, 23): an owner, invented employers and a local server.

What is real: the job row, the task, selected_apply.enqueue() and run(), the executor with its fact and answer loading, apply_one(), and
Chromium. Every host name leads to ONE local HTTPS server (the browser maps all names to it, and so do the Python lookups), so
redirects between an employer and its job system are real redirects, with real addresses, and nothing can leave the machine.

What is counted: `received` is written by that server when an application arrives. The page is never asked whether something was sent.
`typed` is what was put into the page's boxes, told by the browser itself without any request.

  world.page(url, html)            a page (html may be a function of the request -> html or (status, html))
  world.takes(url, reply, ...)     an address that takes applications: every request to it is one application
  outcome = world.go(url)          one live run for one job -> Outcome: state, received, typed, reason, owner questions

States, as the owner sees them: "sent" (applied), "not sent" (may be tried again), "not sure" (check with the employer).
go() itself refuses what may never happen, whatever a test asks: a false "sent", a "not sent" although the employer took the
application, and two applications for one job."""
import datetime
import email
import email.policy
import http.server
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import types
from urllib.parse import parse_qsl, urlsplit

import pytest

import autopilot
import career_apply as ca
import career_apply_browser as cb
import core
import selected_apply as sa
from conftest import _find_chrome

COMPANY, TITLE, PLACE = "Quillmoor", "Platform Engineer", "Pune, India"
SITE = "https://careers.quillmoor.com"
JOB = f"{SITE}/jobs/4711/platform-engineer"
FORM_PAGE, SEND = f"{SITE}/apply/4711", f"{SITE}/apply/4711/send"
ME = {"name": "Nila Verran", "email": "nila.verran@example.com"}
THANKS = "Your application has been submitted."


# ---------------------------------------------------------------- pages
def html(body, title=f"{TITLE} - {COMPANY}", head="", lang="en"):
    return (f"<!doctype html><html lang={lang}><head><meta charset=utf-8><title>{title}</title>{head}"
            f"<style>body{{font:15px sans-serif;margin:16px}}[hidden]{{display:none!important}}.row{{margin:10px 0}}</style></head><body>{body}</body></html>")


def posting(body="", title=TITLE, company=COMPANY, place=PLACE, **kw):
    kw.setdefault("title", f"{title} - {company}")
    head = kw.pop("top", "")
    return html(f"{head}<main><h1>{title}</h1><p>{company}, {place}</p><p>You keep our build servers healthy and help the teams to release.</p>{body}</main>", **kw)


def row(label, name, more="", star=" *"):
    return f'<div class=row><label for=f_{name}>{label}{star}</label> <input id=f_{name} name={name} {more} required></div>'


PERSON = row("Full name", "name") + row("Email", "email", "type=email")
CV = row("Resume", "resume", "type=file")


def form(extra="", send=SEND, then=f"document.body.innerHTML='<h2>{THANKS}</h2>'", button="Submit application", native=False, person=PERSON, cv=CV, attrs="", script="", err="", before=""):
    """An application form. native: the browser posts it and shows the server's page. Else script posts it, then runs `then`
    (r = the server's reply) or `err` (the line was cut). before: what the page does first; say(text) writes into the form, b = the button."""
    inner = f'{person}{extra}{cv}<p id=say role=alert></p><button type=submit>{button}</button>'
    if native:
        return f'<form id=app method=post enctype="multipart/form-data" action="{send}" {attrs}>{inner}</form>{script and f"<script>{script}</script>"}'
    return f"""<form id=app {attrs}>{inner}</form><script>(() => {{ const f = document.getElementById('app'), say = t => {{ f.querySelector('#say').textContent = t; }}, b = f.querySelector('button[type=submit]');
f.addEventListener('submit', e => {{ e.preventDefault(); {before}
 fetch('{send}', {{method: 'POST', body: new FormData(f)}}).then(r => {{ {then} }}).catch(x => {{ {err} }}); }}); {script} }})()</script>"""


def apply_link(to=FORM_PAGE, text="Apply now", more=""):
    return f'<p><a class=btn href="{to}" {more}>{text}</a></p>'


def apply_button(script, text="Apply now", more=""):
    return f'<p><button type=button class=btn onclick="{script}" {more}>{text}</button></p>'


# ---------------------------------------------------------------- the local server
def _certificate(folder):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "local test server")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2)).sign(key, hashes.SHA256()))
    path = folder / "local.crt"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                     + cert.public_bytes(serialization.Encoding.PEM))
    return path


class _Handler(http.server.BaseHTTPRequestHandler):
    log_message = lambda *a, **k: None  # noqa: E731

    def _any(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        host = (self.headers.get("host") or "").split(":")[0]
        got = self.server.world.answer(self.command, f"https://{host}{self.path}", body, dict(self.headers.items()), "browser")
        if got is None:  # the line is cut
            self.close_connection = True
            return
        status, headers, data = got
        try:
            self.send_response(status)
            for k, v in {"content-length": str(len(data)), "cache-control": "no-store", **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)
        except OSError:  # the page went away meanwhile
            pass
    do_GET = do_POST = do_PUT = do_HEAD = do_OPTIONS = _any


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads, world, tls = True, None, None

    def finish_request(self, request, client_address):
        with self.tls.wrap_socket(request, server_side=True) as secure:
            self.RequestHandlerClass(secure, client_address, self)

    def handle_error(self, *a):  # a connection the browser opened and dropped
        pass


@pytest.fixture(scope="session")
def _site(tmp_path_factory):
    server = _Server(("127.0.0.1", 0), _Handler)
    server.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.tls.load_cert_chain(_certificate(tmp_path_factory.mktemp("tls")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def browser(_site):
    from playwright.sync_api import sync_playwright
    args = [f"--host-resolver-rules=MAP * 127.0.0.1:{_site.server_address[1]}", "--no-proxy-server", "--disable-background-networking"]
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=args, **({"executable_path": _find_chrome()} if _find_chrome() else {}))
        yield b
        b.close()


# ---------------------------------------------------------------- the owner
def owner_profile(folder):
    import pymupdf
    cv = folder / "nila-verran.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Nila Verran\nPlatform Engineer\nPune, India\nKubernetes, Terraform")
    doc.save(str(cv))
    return {
        "applicant": {"name": ME["name"], "email": ME["email"], "phone": "+919812345670", "experience_years": "4", "headline": "Platform Engineer",
                      "work_authorization": "Yes", "requires_sponsorship": "No", "at_least_18": True, "willing_to_relocate": "Yes", "resume_path": str(cv),
                      "linkedin": "https://www.linkedin.com/in/nila-verran",
                      "location": {"city": "Pune", "state": "Maharashtra", "country": "India", "postal_code": "411001"},
                      "education": {"highest_level": "Bachelor's", "degree": "B.Tech", "university": "Riverdale Institute", "graduation_year": "2021"}},
        "experience": {"current_company": "Tavorin", "current_title": "Platform Engineer"},
        "compensation": {"expected_ctc_inr": 1800000, "current_ctc_inr": 1200000, "notice_period_days": 30},
        "search": {"keywords": ["Platform Engineer"], "locations": ["Pune"], "skills": ["Kubernetes", "Terraform"]},
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 100, "max_applies_per_run_per_platform": 100, "delay_between_jobs_sec": 0},
        "autopilot": {"career_apply_max_per_run": 10, "career_apply_max_per_day": 40},
        "hr_outreach": {"gmail_user": ME["email"], "min_confidence": "medium", "max_emails_per_day": 10, "one_email_per_company_days": 60, "send_delay_sec": [0, 0]},
        "attention": {"enabled": False}, "llm": {"provider": "none"},
    }


class Owner:
    """The owner at his phone. replies: [(pattern of the question, answer)]; an answer may be a function of the listed entries.
    What nobody prepared an answer for stays unanswered, and `asked` keeps every question with its entries."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def __call__(self, question, options=(), image=None):
        self.asked.append((question, [str(o) for o in options or []]))
        answer = next((a for rx, a in self.replies if re.search(rx, question, re.I)), None)
        return answer(self.asked[-1][1]) if callable(answer) else answer

    def about(self, pattern):
        return [(q, o) for q, o in self.asked if re.search(pattern, q, re.I)]


# ---------------------------------------------------------------- one world per test
_TELL_JS = r"""(() => { if (window.__told) return; window.__told = true;
  const tell = e => { const t = (e.composedPath && e.composedPath()[0]) || e.target;
    if (!t || !t.matches || !t.matches('input,textarea,select,[contenteditable=true]')) return;
    const v = t.type === 'checkbox' || t.type === 'radio' ? (t.checked ? t.value : '') : t.type === 'file' ? [...t.files].map(f => f.name).join(',')
      : t.tagName === 'SELECT' ? ((t.selectedOptions[0] || {}).text || '') : ('value' in t ? t.value : t.innerText);
    window.tellTheTest(t.name || t.id || t.getAttribute('aria-label') || '?', String(v), location.href); };
  for (const k of ['input', 'change']) document.addEventListener(k, tell, true); })()"""


class Outcome(types.SimpleNamespace):
    def __str__(self):
        return (f"state={self.state!r} received={self.received} typed={self.typed}\n reason={self.reason!r} code={self.code!r} task={self.task_state} "
                f"attempted={self.result.get('submission_attempted')} asked={self.owner.asked} ever={self.ever}\n requests={self.requests[-25:]}")
    __repr__ = __str__


class World:
    def __init__(self, browser, profile, spawned):
        self.browser, self.profile, self.spawned = browser, profile, spawned
        self.routes, self.hits, self.received, self.lock, self.cookies = {}, [], [], threading.Lock(), []

    # -------- the server side
    def page(self, url, body, status=200, delay=0, headers=None, cut=False):
        self.routes[url] = types.SimpleNamespace(body=body, status=status, delay=delay, headers=headers or {}, cut=cut, takes=False, cookie="", refused=False)
        return self

    def takes(self, url=SEND, reply="{}", status=200, delay=0, headers=None, cut=False, cookie=""):
        """An address of the employer that takes applications. cookie: it knows its visitor only by this cookie."""
        self.page(url, reply, status, delay, headers, cut)
        self.routes[url].takes, self.routes[url].cookie = True, cookie
        return self

    def move(self, url, to, status=302):
        return self.page(url, "", status, headers={"location": to})

    def answer(self, method, url, body, headers, who):
        plain = url.split("#")[0]
        spec = self.routes.get(plain) or self.routes.get(plain.split("?")[0])
        known = spec is not None and spec.takes and (not spec.cookie or spec.cookie in next((v for k, v in headers.items() if k.lower() == "cookie"), ""))
        with self.lock:
            self.hits.append(types.SimpleNamespace(method=method, url=plain, body=body, who=who))
            if known:
                kind = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
                self.received.append({**_fields(kind, body), **dict(parse_qsl(urlsplit(plain).query)), "_to": plain.split("?")[0]})
        if spec is None:
            return 404, {"content-type": "text/plain"}, b"nothing here"
        time.sleep(spec.delay)
        if spec.cut:
            return None
        said = spec.body(types.SimpleNamespace(method=method, url=plain, body=body, headers=headers)) if callable(spec.body) else spec.body
        status, said = said if isinstance(said, tuple) else (spec.status, said)
        data = said if isinstance(said, bytes) else said.encode()
        return status, {"content-type": "application/json" if data[:1] in (b"{", b"[") else "text/html; charset=utf-8", **spec.headers}, data

    def asked_for(self, part, method=None):
        """How often the server saw a request whose address holds `part`."""
        return sum(part in h.url and (method is None or h.method == method) for h in self.hits)

    def signed_in_visitor(self, url=JOB, cookie="visitor=nila"):
        """The owner has an account at this employer and is signed in: an Apply there can send at once."""
        import site_accounts
        name, value = cookie.split("=")
        self.cookies.append({"name": name, "value": value, "url": "https://" + urlsplit(url).netloc + "/"})
        assert site_accounts.record_sign_in(url), "the sign-in could not be recorded"

    # -------- one run
    def job(self, url=JOB, title=TITLE, company=COMPANY, location=PLACE, source="career"):
        with core.db() as db:
            return db.execute("INSERT INTO jobs(source,url,title,company,location,status,score,matched) VALUES(?,?,?,?,?,'scored',80,'[]')",
                              (source, url, title, company, location)).lastrowid

    def go(self, url=JOB, owner=None, again=None, **job):
        """One live run for one job, as the owner starts it in the app. again: the outcome whose job he retries."""
        owner = owner or Owner()
        jid = again.job_id if again else self.job(url, **job)
        seen_before = len(self.received)
        typed, ever = {}, []

        def told(name, value, at):
            typed[name] = value
            if value:
                ever.append((name, value, at))
        started = sa.enqueue(self.profile, [jid], False, owner_retry=bool(again))
        assert started.get("jobs") == 1, f"the job was not started: {started}"
        batch = json.loads(self.spawned[-1]["argv"][2])["task_id"]
        ctx = self.browser.new_context(ignore_https_errors=True, viewport={"width": 1280, "height": 900}, locale="en-IN")
        ctx.set_default_timeout(15000)
        ctx.expose_function("tellTheTest", told)
        ctx.add_init_script(_TELL_JS)
        if self.cookies:
            ctx.add_cookies(self.cookies)
        executor = _Executor(self.profile)
        executor.context = ctx
        ca.make_user_asker = lambda profile, job: owner  # restored by the fixture
        try:
            sa.run(batch, profile=self.profile, execute=executor, emit=lambda *a, **k: None)
        finally:
            ctx.close()
        with core.db() as db:
            task = dict(db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,)).fetchone())
            job_row = dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())
            blocked = sa._submission_guard(db, job_row, task["target_url"])
        result = json.loads(task["result"] or "{}")
        state = {"applied": "sent", "form_unconfirmed": "not sure"}.get(task["state"], "not sent")
        got = self.received[seen_before:]
        out = Outcome(state=state, received=got, typed={k: v for k, v in typed.items() if v}, ever=ever, owner=owner, result=result, job_id=jid,
                      reason=str(result.get("reason") or ""), code=result.get("reason_code") or "", task_state=task["state"],
                      can_retry=blocked is None, job_status=job_row["status"],
                      requests=[f"{h.method} {h.url}" for h in self.hits if h.who == "browser"])
        print(out)  # shown only when a test fails
        assert state != "sent" or got, f"FALSE SENT: the app says sent, the employer never got it\n{out}"
        assert len(got) <= 1, f"SENT {len(got)} TIMES\n{out}"
        assert state != "not sent" or not got or self.routes[got[0]["_to"]].status >= 400 or self.routes[got[0]["_to"]].refused, \
            f"the employer took the application and the app says not sent: it would be sent again\n{out}"
        assert state != "not sent" or result.get("submission_attempted") is not True, out
        return out


class _Executor(sa.BrowserExecutor):
    """The product's executor, with the test's browser context for every platform."""

    def __call__(self, job, method, dry):
        self.method = method
        return super().__call__(job, method, dry)

    def close(self):
        pass


def _fields(kind, body):
    if "multipart/form-data" in kind:
        message = email.message_from_bytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + body, policy=email.policy.HTTP)
        return {p.get_param("name", header="content-disposition"): (p.get_filename() or "" if p.get_filename() is not None else p.get_payload(decode=True).decode())
                for p in message.iter_parts()}
    text = body.decode("utf-8", "replace")
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {"_body": data}
    except ValueError:
        return dict(parse_qsl(text, keep_blank_values=True))


@pytest.fixture
def profile(tmp_path):
    return owner_profile(tmp_path)


@pytest.fixture
def world(browser, _site, tmp_path, monkeypatch, profile):
    """Everything outside this machine is closed: names lead to the local server, and a Python connection elsewhere fails."""
    (tmp_path / "data").mkdir(exist_ok=True)
    for module in (core, ca, cb):
        monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(core, "SECRETS", tmp_path / ".secrets")
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "STOP_FILE", tmp_path / "data" / "STOP")
    monkeypatch.setattr("notify.push", lambda *a, **k: True)
    monkeypatch.setattr("notify.telegram", lambda *a, **k: False)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 3000)
    monkeypatch.setattr(cb, "SLOW_CONFIRMATION_MS", 6000)
    monkeypatch.setattr(ca, "make_user_asker", ca.make_user_asker)  # go() puts the owner of the test here
    monkeypatch.setattr(ca, "make_human", lambda profile, job: None)
    monkeypatch.setattr(ca, "make_account", lambda profile, facts, job: None)  # accounts are other people's tests
    calls = []

    def spawn(kind, argv, cwd, env, dry_run, args):
        calls.append({"argv": argv})
        with core.db() as db:
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", (f"run-{len(calls)}", kind, json.dumps(args), core.now_iso(), str(core.RUNS / f"run-{len(calls)}.log"), 0, int(dry_run)))
        return {"run_id": f"run-{len(calls)}", "dry_run": dry_run}
    monkeypatch.setattr(core, "spawn", spawn)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    w = World(browser, profile, calls)
    _site.world = w
    _close_the_internet(monkeypatch, w)
    with core.db():
        pass
    return w


def _close_the_internet(monkeypatch, world):
    import requests
    connect, lookup = socket.socket.connect, socket.getaddrinfo

    def local(host):
        try:
            return ipaddress.ip_address(str(host)).is_loopback
        except ValueError:
            return str(host) in ("localhost", "")

    def guarded(sock, address):
        if isinstance(address, tuple) and not local(address[0]):
            raise OSError(f"no internet in tests: {address[0]}")
        return connect(sock, address)

    def names(host, port, *a, **k):
        return lookup(host, port, *a, **k) if host is None or local(host) else [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", int(port or 443)))]

    def send(adapter, request, **kw):
        body = request.body or b""
        got = world.answer(request.method, request.url, body if isinstance(body, bytes) else str(body).encode(), dict(request.headers), "python")
        if got is None:
            raise requests.ConnectionError("the line was cut")
        reply = requests.Response()
        reply.status_code, reply.url, reply.request, reply._content, reply.encoding = got[0], request.url, request, got[2], "utf-8"
        reply.headers.update(got[1])
        import io
        reply.raw = io.BytesIO(got[2])
        return reply
    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket, "getaddrinfo", names)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)


# ---------------------------------------------------------------- what a test says about an outcome
def was_sent(o, **fields):
    """Sent once, with his name, mail and resume, and with these other fields (None = this form does not ask for it)."""
    assert o.state == "sent", o
    assert len(o.received) == 1, o
    got = o.received[0]
    for k, want in {**ME, **fields}.items():
        if want is None:
            continue
        assert " ".join(str(got.get(k)).split()) == str(want), f"{k}: the employer got {got.get(k)!r}, right is {want!r}\n{o}"
    assert str(got.get("resume") or "").lower().endswith(".pdf"), o
    return o


def was_not_sent(o, typed=None):
    """Nothing reached the employer, the app says so and says why, and the job can be tried again. typed: what may stand in the boxes."""
    assert not o.received, o
    assert o.state == "not sent", o
    assert o.can_retry, f"the job is blocked although nothing was sent\n{o}"
    assert o.reason.strip(), o
    if typed is not None:
        assert {k: v for k, v, _ in o.ever} == typed, o
    return o


def is_not_sure(o, received=1):
    """The employer may have it: the app must say so and must not try again by itself."""
    assert o.state == "not sure" and len(o.received) == received, o
    assert not o.can_retry, f"an uncertain job may be sent again by itself\n{o}"
    return o

"""World of the acceptance tests about employer accounts: one invented employer whose site really keeps accounts, sends
mails and counts every request, a stand-in mailbox, and the owner at his phone. Only the entry points the live app uses
are called (selected_apply.run with career_apply.apply_one and its make_* helpers). All network stays intercepted.

Run as a program it is one worker process that dies in the middle of an application (restart tests)."""
import functools
import html
import json
import os
import re
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HOST = "careers.nordwind.example"
ELSEWHERE = "id.wolkenpass.example"
EMAIL = "asha@example.com"
OWN_PASSWORD = "Asha-knows-this-1"  # the owner's own invented password; the app never learns it
TITLES = {77: "Platform Engineer", 78: "Data Engineer", 79: "Release Manager"}
PROFILE = {
    "applicant": {"name": "Asha Rao", "email": EMAIL, "phone": "+919876543210", "experience_years": "2",
                  "location": {"city": "Pune", "state": "Maharashtra", "country": "India"}},
    "experience": {"current_company": "Beta Corp", "current_title": "DevOps Engineer"},
    "compensation": {"current_ctc_inr": 0, "notice_period_days": 30},
    "hr_outreach": {"gmail_user": EMAIL}, "notifications": {}, "search": {"skills": ["Kubernetes"], "keywords": ["Engineer"], "locations": []},
    "safety": {"dry_run_default": False, "confirmed_by_user": True},
    "limits": {"max_applies_per_day_total": 100, "max_applies_per_run_per_platform": 100, "delay_between_jobs_sec": [0, 0]},
    "autopilot": {"career_apply_max_per_run": 10, "career_apply_max_per_day": 100},
}

# ---------------------------------------------------------------- the employer's site
_TYPED = "oninput=\"if(!window.t){window.t=1;new Image().src='/seen/typed'}\""
_POST = """<form id=hidden method=post action=/account/register hidden><input name=email><input name=first><input name=last><input name=pw>
<input name=pw2><input name=terms><input name=news></form><script>
function send(v) { const f = document.getElementById('hidden'); for (const k in v) f.elements[k].value = v[k]; f.submit(); }</script>"""
_NAMES = """<label>First name<input name=first id=fn></label><label>Last name<input name=last id=ln></label>"""
_TERMS = """<div><input type=checkbox name=terms value=on id=te><label for=te>I agree to the terms of use and the privacy policy</label></div>
<div><input type=checkbox name=news value=on id=ne><label for=ne>Send me job alerts and newsletters</label></div>"""
_VALUES = "{email: em.value, first: window.fn ? fn.value : '', last: window.ln ? ln.value : '', pw: p1.value, pw2: p2.value, terms: te.checked ? 'on' : '', news: ne.checked ? 'on' : ''}"

SIGN_UP = {
    # an ordinary form
    "form": f"""<h1>Create your account</h1><form method=post action=/account/register><label>Email<input name=email type=email id=em></label>
{_NAMES}<label>Password<input name=pw type=password id=p1 {_TYPED}></label><label>Confirm password<input name=pw2 type=password id=p2></label>
{_TERMS}<button type=submit>Create Account</button></form>""",
    # no form tag; the real button lies under a click layer and stays off until every box was visited
    "covered_button": _POST + f"""<main><h2>Create Account</h2><p>Already have an account? <button type=button onclick="location.href='/account/login'">Sign In</button></p>
<div><label for=em>Email Address*</label><input id=em autocomplete=email></div><div><label for=p1>Password*</label><input id=p1 type=password {_TYPED}></div>
<div><label for=p2>Verify New Password*</label><input id=p2 type=password></div>{_TERMS}
<div style="position:relative;width:220px;height:44px"><button id=real type=submit tabindex=-2 aria-hidden=true disabled style="width:220px;height:44px">Create Account</button>
<div id=layer role=button tabindex=0 aria-label="Create Account" aria-disabled=true style="position:absolute;inset:0"></div></div></main>
<script>const left = new Set(); for (const e of [em, p1, p2]) e.addEventListener('blur', () => {{ left.add(e.id); look(); }});
te.addEventListener('change', look);
function look() {{ real.disabled = !(left.size === 3 && te.checked && p1.value && p1.value === p2.value); layer.setAttribute('aria-disabled', String(real.disabled)); }}
layer.onclick = () => {{ if (!real.disabled) send({_VALUES}); }};</script>""",
    # the button is put on the page only after both passwords are typed, and a moment later
    "late_button": _POST + f"""<h1>Register</h1><section role=form id=box><label>Email<input id=em type=email></label>{_NAMES}
<label>Choose a password<input id=p1 type=password {_TYPED}></label><label>Repeat password<input id=p2 type=password></label>{_TERMS}</section>
<script>let made = 0; for (const e of [p1, p2, te]) e.addEventListener('change', () => {{ if (!made && p1.value && p1.value === p2.value && te.checked) {{ made = 1;
setTimeout(() => {{ const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Register'; b.onclick = () => send({_VALUES}); box.append(b); }}, 900); }} }});</script>""",
    # a control that is no button tag, and the email twice
    "link_button": _POST + f"""<h1>Create an Account</h1><div role=form><label>Email Address:<input id=em type=email></label>
<label>Retype Email Address:<input id=em2 type=email></label>{_NAMES}<label>Choose Password:<input id=p1 type=password {_TYPED}></label>
<label>Retype Password:<input id=p2 type=password></label>{_TERMS}<span role=button tabindex=0 onclick="if (em.value === em2.value) send({_VALUES})">Create Account</span></div>""",
}
LOGIN = """<h1>Sign in</h1><form method=post action=/account/login><label>Email<input name=email type=email></label>
<label>Password<input name=pw type=password></label><button type=submit>Sign In</button></form>
<p>First time here? <a href=/account/register>Create an account</a></p>"""
CHOOSER = """<h1>Welcome</h1><p>To apply you need a candidate account.</p><p><a href=/account/login>Sign in</a></p>
<p><a href=/account/register>Create an account</a></p>"""
EMAIL_FIRST = """<h1>Sign in or create your account</h1><form method=post action=/account/start><label>Email<input name=email type=email></label>
<button type=submit>Continue</button></form>"""
CODE = """<h1>Verify your email</h1><p>Enter the verification code we sent to your email.</p><form method=post action=/account/verify>
<label>Verification code<input name=code autocomplete=one-time-code></label><button type=submit>Verify</button></form>"""
OUT = "<header><button type=button>Sign out</button></header>"
FORM = OUT + """<h1>{title}</h1><h2>Your application to Nordwind</h2><form method=post action=/apply/{id}>
<label>First name *<input name=first required oninput="if(!window.t){{window.t=1;new Image().src='/seen/form_typed'}}"></label>
<label>Last name *<input name=last required></label><label>Email *<input name=email type=email required></label>
<label>Phone *<input name=phone type=tel required></label><button type=submit>Submit application</button></form>"""
STEP_ONE = """<h1>{title}</h1><h2>Your information</h2><form method=post action=/apply/{id}/start>
<label>First name *<input name=first required></label><label>Last name *<input name=last required></label>
<label>Email *<input name=email type=email required></label><label>Phone *<input name=phone type=tel required></label>
<label>New password *<input name=pw type={pwtype} class=pw required {typed}></label><label>Confirm new password *<input name=pw2 type={pwtype} class=pw required></label>
{more}<label>Resume<input name=resume type=file></label><button type=submit>Continue</button></form>
<p>Applied here before? <a href=/account/login>Sign in</a></p>"""
CAPTCHA = '<div id=human class="g-recaptcha" style="width:300px;height:78px;border:1px solid #999">I am not a robot</div>'
PW_STYLE = "<style>.pw{color:#ff0000;font:bold 28px sans-serif;width:600px}</style>"
RULES = {
    "no_symbols": ("Your password must not contain special characters.", lambda pw: pw.isalnum() and len(pw) >= 8),
    "eight_to_twelve": ("Your password must be 8 to 12 characters long.", lambda pw: 8 <= len(pw) <= 12),
}


class Site:
    """The employer's side. Everything it knows is in `s` and on disk, so it outlives a worker that dies."""

    def __init__(self, store: Path, **options):
        self.store, self.lock, self.on, self.pages = store, threading.RLock(), {}, {}
        if store.exists():
            self.s = json.loads(store.read_text())
        else:
            self.s = {"accounts": {}, "unverified": [], "sign_ups": [], "sign_ins": [], "applications": [], "inbox": [], "codes": {},
                      "events": [], "options": {"sign_up": "form", "wall": "login", "mail": "code", "rule": "", "rule_shown": False,
                                                "after": "form", "captcha": False, "link_signs_in": True, "mail_arrives": True,
                                                "sign_in_elsewhere": False, "down": False, "shows_typed": False, "more": "", "pwtype": "password", **options}}
            self.save()
        self.sessions = {}

    def __getitem__(self, name):
        return self.s["options"][name]

    def save(self):
        tmp = self.store.with_suffix(f".{uuid.uuid4().hex}")
        tmp.write_text(json.dumps(self.s))
        os.replace(tmp, self.store)

    def seen(self, event):
        """A step was reached. The test may switch STOP on here, or let the worker die."""
        self.s["events"].append(event)
        self.save()
        if act := self.on.get(event):
            act()

    def posts(self):
        return [e for e in self.s["events"] if e.startswith("POST ")]

    @property
    def sign_ups(self):
        return self.s["sign_ups"]

    @property
    def applications(self):
        return self.s["applications"]

    def attach(self, ctx):
        """A browser that nobody has used on this site yet."""
        me = {"user": None, "job": 77}
        self.sessions[id(ctx)] = me
        ctx.route("**/*", functools.partial(self._route, me))

    def _route(self, me, route):
        req, u = route.request, urlsplit(route.request.url)
        data = {k: v[0] for k, v in parse_qs(req.post_data or "", keep_blank_values=True).items()}
        with self.lock:
            if u.hostname != HOST:
                body = self.pages.get(u.hostname, lambda *_: "")(me, u)
            else:
                body = self.answer(me, req.method, u, data)
        route.fulfill(content_type="text/html; charset=utf-8", body="<!doctype html><title>Nordwind careers</title>" + body)

    # ------------------------------------------------------------ pages
    def answer(self, me, method, u, data):
        p = u.path
        if p.startswith("/seen/"):
            self.seen(p[6:])
            return ""
        if method == "POST":
            self.s["events"].append("POST " + p)
        if m := re.fullmatch(r"/jobs/(\d+)", p):
            self.seen("posting")
            title = TITLES[int(m[1])]
            return f"<h1>{title}</h1><p>Nordwind builds invented weather maps. Location: Pune, India.</p><a href=/apply/{m[1]}>Apply now</a>"
        if m := re.fullmatch(r"/apply/(\d+)(/start)?", p):
            me["job"] = int(m[1])
            if m[2] and method == "POST":
                return self.register(me, data)
            if me["user"]:
                if method == "POST":
                    self.s["applications"].append({"job": me["job"], "user": me["user"], **data})
                    self.seen("applied")
                    return OUT + "<h1>Thank you for applying</h1><p>Your application has been submitted.</p>"
                self.seen("form")
                return FORM.format(title=TITLES[me["job"]], id=me["job"])
            if self["wall"] == "step_one":
                return self.sign_up_page(me)
            return f"<script>location.replace('/account/{'welcome' if self['wall'] == 'chooser' else 'login'}')</script>"
        if p == "/account/login":
            return self.sign_in(me, data) if method == "POST" else self.wall()
        if p == "/account/welcome":  # only two links; the sign-in form is one page further
            self.seen("wall")
            return CHOOSER
        if p == "/account/start":
            if data.get("email") in self.s["accounts"]:
                return LOGIN.replace("<input name=email type=email>", f"<input name=email type=email value='{data['email']}'>")
            return self.sign_up_page(me)
        if p == "/account/register":
            return self.register(me, data) if method == "POST" else self.sign_up_page(me)
        if p == "/account/verify":
            return self.verify(me, method, data, parse_qs(u.query))
        if p == "/account/elsewhere-done":  # the other site sent the owner back
            me["user"] = EMAIL
            return self.inside(me)
        if p == "/account/home":
            return OUT + "<h1>Candidate home</h1><p>Welcome back.</p>" if me["user"] else self.wall()
        return ""

    def wall(self):
        self.seen("wall")
        page = EMAIL_FIRST if self["wall"] == "email_first" else LOGIN
        if self["sign_in_elsewhere"]:
            page += f"<p><a href=https://{ELSEWHERE}/start>Continue with Wolkenpass</a></p>"
        return page

    def sign_up_page(self, me, error=""):
        self.seen("register_page")
        if self["sign_up"] == "step_one":
            page = STEP_ONE.format(title=TITLES[me["job"]], id=me["job"], typed=_TYPED, more=self["more"], pwtype=self["pwtype"])
            page = PW_STYLE + page
        else:
            page = SIGN_UP[self["sign_up"]]
        if self["captcha"] and not me.get("human"):
            page += CAPTCHA
        if self["rule"] and (self["rule_shown"] or error):
            page += f"<p>{RULES[self['rule']][0]}</p>"
        return page + (f"<p role=alert>{error}</p>" if error else "")

    def inside(self, me):
        return f"<script>location.replace('{'/account/home' if self['after'] == 'home' else '/apply/' + str(me['job'])}')</script>"

    def mail_to(self, email):
        """Send the code or the link, as the site does on a sign-up and on a sign-in to an unconfirmed account."""
        import flow_world
        n = f"{len(self.s['events']) % 10}{uuid.uuid4().int % 90000 + 10000}"
        self.s["codes"][n] = email
        link = f"https://{HOST}/account/verify?token={n}"
        subject, body = (("Your verification code", f"Hello,\n\nYour verification code is {n}\n\nNordwind careers") if self["mail"] == "code"
                         else ("Activate your account", f"Hello,\n\nplease verify your email address: {link}\n\nNordwind careers"))
        if self["mail_arrives"]:
            self.s["inbox"].append(flow_world.raw("Nordwind Careers <no-reply@nordwind.example>", subject, body).decode())
        self.save()
        return CODE if self["mail"] == "code" else ("<h1>Check your email</h1><p>We have sent you a link. Open it to activate your account.</p>")

    def register(self, me, data):
        self.s["sign_ups"].append({**data, "job": me["job"]})
        email, pw = data.get("email", ""), data.get("pw", "")
        if self["down"]:
            page = self.sign_up_page(me, "We could not create your account right now.")
            if self["shows_typed"]:  # the refused form comes back with what was typed, in plain letters
                page = PW_STYLE + re.sub(r"name=(pw2?) type=password", lambda m: f"name={m[1]} type=text class=pw value='{html.escape(pw)}'", page)
            return page
        if email in self.s["accounts"]:
            return self.sign_up_page(me, "An account with this email address already exists.")
        if self["rule"] and not RULES[self["rule"]][1](pw):
            return self.sign_up_page(me, RULES[self["rule"]][0])
        if not email or not pw or pw != data.get("pw2") or self["sign_up"] != "step_one" and data.get("terms") != "on":
            return self.sign_up_page(me, "Please fill in every field.")
        self.s["accounts"][email] = pw
        if self["mail"] and self["sign_up"] != "step_one":
            self.s["unverified"].append(email)
            page = self.mail_to(email)
        else:
            me["user"] = email
            page = self.inside(me)
        self.seen("registered")
        return page

    def sign_in(self, me, data):
        email, good = data.get("email", ""), self.s["accounts"].get(data.get("email", "")) == data.get("pw")
        self.s["sign_ins"].append({"email": email, "good": good})
        self.save()
        if not good:
            return LOGIN + "<p role=alert>Wrong email or password.</p>"
        if email in self.s["unverified"]:
            return self.mail_to(email)
        me["user"] = email
        return self.inside(me)

    def verify(self, me, method, data, query):
        n = "".join(filter(str.isalnum, data.get("code", ""))) if method == "POST" else (query.get("token") or [""])[0]
        email = self.s["codes"].get(n)
        if not email:
            return CODE + "<p role=alert>This code is not right.</p>"
        self.s["unverified"] = [e for e in self.s["unverified"] if e != email]
        self.seen("verified")
        if method != "POST" and not self["link_signs_in"]:
            return "<h1>Your account is active</h1><p>You can use it now.</p><a href=/account/login>Sign in</a>"
        me["user"] = email
        return self.inside(me)

    # ------------------------------------------------------------ what the owner does in the window
    def owner_signs_in(self, page, password=OWN_PASSWORD):
        page.goto(f"https://{HOST}/account/login")
        page.fill("input[name=email]", EMAIL)
        page.fill("input[name=pw]", password)
        page.click("button[type=submit]")
        page.wait_for_url(re.compile("/(apply|account/home)"))


# ---------------------------------------------------------------- mailbox, phone, app
class Mailbox:
    def __init__(self, site):
        self.site = site

    def login(self, u, p): pass
    def select(self, box, readonly=False): self.box = box; return "OK", [b"1"]
    def logout(self): pass

    def _mails(self):
        return self.site.s["inbox"] if self.box == "INBOX" else []

    def search(self, c, *a): return "OK", [" ".join(str(i + 1) for i in range(len(self._mails()))).encode()]
    def fetch(self, n, w): return "OK", [(b"1", self._mails()[int(n) - 1].encode())]


class World:
    """The app of one owner, with its own folder, database and secrets."""

    def __init__(self, mp, root: Path, site: Site):
        import attention
        import autopilot
        import career_apply as ca
        import career_apply_browser as cb
        import core
        import notify
        import verify_mail
        self.mp, self.root, self.site, self.asked, self.pushes, self.acts, self.codes, self.lines = mp, root, site, [], [], [], [], []
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "secrets").mkdir(mode=0o700, exist_ok=True)
        cv = root / "resume.pdf"
        cv.write_bytes(b"%PDF-1.4 synthetic\n%%EOF")
        self.profile = json.loads(json.dumps(PROFILE))
        self.profile["applicant"]["resume_path"] = str(cv)
        for name, value in {"DB_PATH": root / "hub.db", "RUNS": root / "runs", "TOOLS": root, "ROOT": root, "SECRETS": root / "secrets"}.items():
            mp.setattr(core, name, value)
        (root / "runs").mkdir(exist_ok=True)
        for module in (ca, cb):
            mp.setattr(module, "ROOT", root)
        self.stop_file = root / "data" / "STOP"
        mp.setattr(autopilot, "STOP_FILE", self.stop_file)
        mp.setattr(autopilot, "location_mismatch", lambda *a, **k: "")
        mp.setattr(cb, "CONFIRMATION_WAIT_MS", 900)
        mp.setattr(cb, "SIGN_IN_RETURN_S", 6, raising=False)
        mp.setattr(cb, "_navigation_url_refusal", lambda url: "")
        mp.setattr(core, "load_profile", lambda *a, **k: self.profile)
        mp.setattr(core, "live_apply_allowed", lambda p: (True, ""))
        mp.setattr(core, "read_secret", lambda n: "app pass word" if n == "gmail_app_password" else None)
        mp.setattr("imaplib.IMAP4_SSL", lambda *a, **k: Mailbox(site))
        mp.setattr(verify_mail, "wait_for", functools.partial(verify_mail.wait_for, timeout=2, poll=0.5))
        mp.setattr(notify, "push", lambda p, title, text, *a, **k: self.pushes.append(f"{title} | {text} | {a} | {k}") or True)
        mp.setattr(notify, "telegram", lambda *a, **k: False)
        mp.setenv("JOBHUB_API_TOKEN", "t" * 40)
        mp.setenv("JOBHUB_RUN_ID", "run-accept")
        mp.setattr(attention, "available", lambda _p=None: True)
        mp.setattr(attention, "ask_and_wait", self._window)
        mp.setattr(attention, "ask_value", self._value)
        mp.setattr(attention, "ask_values", lambda site, url, questions, *a, **k: [self._value("question", site, url, q["reason"], *a, **k) for q in questions])
        with core.db():
            pass

    # the owner: acts[i](page) is what he does in the i-th window before he taps Done; None = he does not come
    def _window(self, kind, site, url, reason, cleared, job="", log=print, profile=None, wait_hook=None, **kw):
        import attention
        rid = attention.request(kind, site, url, reason, job, self.profile, run_id="")
        self.asked.append({"kind": kind, "reason": reason, "rid": rid})
        assert len(self.asked) < 12, "the owner is asked again and again"
        act = self.acts.pop(0) if self.acts else None
        if act is None:
            attention.resolve(rid, "skipped")
            return False
        page = self.tabs[threading.get_ident()].pages[-1]
        with (wait_hook(rid) if wait_hook else _nothing()) as tick:
            act(page) if act.__code__.co_argcount == 1 else act(page, rid, tick)
        attention.resolve(rid, "done")
        return True

    def _value(self, kind, site, url, reason, *a, **k):
        import attention
        rid = attention.request(kind, site, url, reason, k.get("job", ""), self.profile, run_id="", notify=False)
        self.asked.append({"kind": kind, "reason": reason, "rid": rid})
        assert len(self.asked) < 12, "the owner is asked again and again"
        code = self.codes.pop(0)() if kind == "otp" and self.codes else None
        attention.resolve(rid, "done" if code else "skipped")
        return code

    def windows(self):
        return [a["kind"] for a in self.asked if a["kind"] in ("login", "human_check")]

    # ------------------------------------------------------------ one application, as the live worker makes it
    tabs: dict = {}

    def apply_one(self, ctx, job, dry=False):
        import career_apply as ca
        facts = ca.facts(self.profile, "Worked at Beta Corp on Kubernetes")
        self.tabs[threading.get_ident()] = ctx
        return ca.apply_one(ctx, job, facts, dry, None, shot_dir=self.root / "shots", step_pause_ms=50,
                            human=None if dry else ca.make_human(self.profile, job),
                            account=None if dry else ca.make_account(self.profile, facts, job),
                            ask_user=None if dry else ca.make_user_asker(self.profile, job))

    def job(self, number=77):
        return {"id": number, "url": f"https://{HOST}/jobs/{number}", "title": TITLES[number], "company": "Nordwind", "location": "Pune, India"}

    def queue(self, number=77):
        import core
        j, batch = self.job(number), uuid.uuid4().hex
        with core.db() as db:
            db.execute("INSERT OR IGNORE INTO jobs(id,source,url,title,company,location,status,score,matched) VALUES(?,'career',?,?,?,?,'scored',80,'[]')",
                       (number, j["url"], j["title"], j["company"], j["location"]))
            db.execute("UPDATE jobs SET status='queued' WHERE id=?", (number,))
            db.execute("DELETE FROM kv WHERE key LIKE 'apply_hold:%'")
            db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                       "VALUES(?,?,'run-accept','career',?,0,'queued','scored',?,?,'{}')", (batch, number, j["url"], core.now_iso(), core.now_iso()))
        return batch

    def apply(self, browser, number=77):
        """Run the job in a browser that never saw this site. -> the task as the app stores and shows it."""
        import selected_apply as sa
        batch = self.queue(number)
        with self.context(browser) as ctx:
            sa.run(batch, profile=self.profile, execute=lambda j, method, dry: self.apply_one(ctx, j, dry), emit=lambda *a, **k: self.lines.append(str(a)))
        return self.task(number)

    @contextmanager
    def context(self, browser):
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        ctx.set_default_timeout(8000)
        self.site.attach(ctx)
        try:
            yield ctx
        finally:
            ctx.close()

    def task(self, number=77):
        import core
        with core.db() as db:
            row = dict(db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (number,)).fetchone())
        row["result"] = json.loads(row["result"])
        return row

    def saved(self):
        """What the app has stored as its login for this employer."""
        import site_accounts
        return site_accounts.get(site_accounts.account_key(f"https://{HOST}/account/login", HOST))

    def api(self):
        import api
        from fastapi.testclient import TestClient
        return TestClient(api.create_app(), headers={"Authorization": "Bearer " + "t" * 40})

    def site_row(self):
        rows = [a for a in self.api().get("/api/v1/site-accounts").json()["accounts"] if a["host"] == HOST]
        return rows[0] if rows else None

    def hours_later(self, hours=2):
        """The claim of the dead worker is old by now: every time in the secrets folder moves back."""
        from datetime import datetime, timedelta

        def back(v):
            if isinstance(v, dict):
                return {k: back(x) for k, x in v.items()}
            if isinstance(v, list):
                return [back(x) for x in v]
            try:
                return (datetime.fromisoformat(v) - timedelta(hours=hours)).isoformat(timespec="seconds") if isinstance(v, str) and len(v) > 15 else v
            except ValueError:
                return v
        for f in (self.root / "secrets").glob("site_*.json"):
            f.write_text(json.dumps(back(json.loads(f.read_text()))))
            os.chmod(f, 0o600)


@contextmanager
def _nothing():
    yield None


def assert_applied(w: World, task: dict, number=77):
    """Sent once, confirmed, and with the right person in it."""
    assert task["state"] == "applied", (task["state"], task["result"].get("reason"), task["result"].get("account_issue"), w.site.s["events"][-12:])
    mine = [a for a in w.site.applications if a["job"] == number]
    assert len(mine) == 1 and (mine[0]["first"], mine[0]["last"], mine[0]["email"]) == ("Asha", "Rao", EMAIL)


def assert_one_account(w: World):
    """The site has one account for the owner, and the app has exactly its password."""
    assert list(w.site.s["accounts"]) == [EMAIL]
    login = w.saved()
    assert login and login["email"] == EMAIL and login["password"] == w.site.s["accounts"][EMAIL]


def _worker(root: str, store: str, die_at: str) -> None:
    """One worker process. The machine goes away at the moment the site sees `die_at`."""
    import pytest
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "hub")]
    import conftest
    site = Site(Path(store))
    site.on[die_at] = lambda: os._exit(77)
    w = World(pytest.MonkeyPatch(), Path(root), site)
    for browser in conftest.launch_chromium():
        with w.context(browser) as ctx:
            print(json.dumps(w.apply_one(ctx, w.job()), default=str)[:3000])
    os._exit(0)


if __name__ == "__main__":
    _worker(*sys.argv[1:4])

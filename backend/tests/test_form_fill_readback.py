"""Server-side form filling: a resume or an ordinary answer must never be lost silently.

Synthetic pages only (loopback, no personal data). Every page shows, on its confirmation line, what the form held when
Submit was pressed, so a lost answer is visible in the evidence."""
import functools
import http.server
import threading
import time

import pytest

import career_apply as ca
import career_apply_browser as cb
import career_apply_upload as up
from conftest import launch_chromium
from test_apply_limits_and_pauses import Form, bot  # noqa: F401
from test_career_apply import F, isolated_form_environment  # noqa: F401


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


class _Handler(http.server.SimpleHTTPRequestHandler):
    log_message = lambda *a, **k: None  # noqa: E731

    def do_POST(self):  # /upload/<status>/<delay ms>
        self.rfile.read(int(self.headers.get("content-length") or 0))
        _, _, status, delay = self.path.split("/")
        time.sleep(int(delay) / 1000)
        self.send_response(int(status))
        self.end_headers()
        self.wfile.write(b"{}")


@pytest.fixture
def serve(browser, tmp_path, monkeypatch, F):  # noqa: F811
    refuse = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else refuse(u))
    www = tmp_path / "forms"
    www.mkdir()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(www)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def run(html, facts=None, dry=False):
        (www / "form.html").write_text(html, encoding="utf-8")
        ctx = browser.new_context()
        try:
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith("http://127.0.0.1:") else r.abort())
            return ca.apply_one(ctx, {"id": 91, "url": f"http://127.0.0.1:{srv.server_address[1]}/form.html",
                                      "title": "DevOps Engineer", "company": "Acme"}, facts or F, dry, platform="career",
                                shot_dir=tmp_path / "shots", step_pause_ms=20)
        finally:
            ctx.close()
    yield run
    srv.shutdown()


def form(upload, script="", extra="", req="required"):
    """No native `required` when req="": the page itself would then accept a blank answer."""
    return f"""<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f><div id=fields><label for=nm>Name *</label><input id=nm name=name {req}>
 <label for=em>Email *</label><input id=em type=email name=email {req}>
 <label for=cc>Current company</label><input id=cc name=org></div>
 {upload}{extra}
 <button type=submit>Submit application</button></form>
<script>
 window.sent = '';
 const $ = id => document.getElementById(id);
 f.onsubmit = e => {{ e.preventDefault(); const held = $('nm').value + '/' + $('em').value + '/' + $('cc').value + '/file=' + (window.sent || $('rs')?.files?.[0]?.name || '');
   fetch('/upload/200/0', {{method: 'POST', body: held}}); document.body.innerHTML = '<h2>Thank you! Your application has been submitted. ' + held + '</h2>'; }};
 {script}
</script></body>"""


ALL = "Asha Rao/asha@example.com/Beta Corp/file=resume.pdf"
PLAIN = '<div><label for=rs>Resume *</label><input id=rs type=file name=resume required></div>'
BLANK = "document.querySelectorAll('#fields input').forEach(i => { i.value = ''; });"
REBUILD = "$('fields').innerHTML = $('fields').innerHTML;"  # new, empty nodes: tags and typed values are gone


def sent_all(r):
    assert r["status"] == "applied" and ALL in r["evidence"], (r["status"], r.get("reason"), r.get("evidence"), r.get("field_failures"))


# ---------------------------------------------------------------- answers cleared by the page
@pytest.mark.parametrize("script", [
    f"$('rs').onchange = () => fetch('/upload/200/900', {{method:'POST', body:new FormData(f)}}).then(() => {{ {REBUILD} }});",
    f"$('rs').onchange = () => fetch('/upload/200/300', {{method:'POST', body:new FormData(f)}}).then(() => setTimeout(() => {{ {BLANK} }}, 2200));",
    f"let once = 0; $('cc').onchange = () => {{ if (!once++) setTimeout(() => {{ {BLANK} }}, 60); }};",
], ids=["rebuilt_after_parsing", "cleared_late", "cleared_by_a_later_field"])
def test_answers_cleared_by_the_page_are_filled_again(serve, script):
    sent_all(serve(form(PLAIN, script, req="")))


def test_resume_parser_does_not_overwrite_verified_answers(serve):
    sent_all(serve(form(PLAIN, "$('rs').onchange = () => setTimeout(() => { $('nm').value = 'CURRICULUM VITAE'; $('cc').value = 'Skills'; }, 1500);")))


def test_a_field_that_is_always_cleared_stops_with_its_name(serve):
    r = serve(form(PLAIN, "$('nm').oninput = () => setTimeout(() => { $('nm').value = ''; }, 100);", req=""))
    assert r["status"] == "unresolved" and not r["submission_attempted"], r
    assert r["reason"].startswith("could not fill required field Name") and "cleared" in r["reason"], r


# ---------------------------------------------------------------- upload widgets
HIDDEN = """<section class=up><h3>Resume *</h3><div style="display:none"><input type=hidden name=token value=x>
 <input type=file name=file id=rs></div><button type=button onclick="rs.click()">Select File</button><p id=fn></p></section>"""
SHOW = "$('rs').addEventListener('change', () => { $('fn').textContent = $('rs').files[0].name; });"
CHOOSER = """<section class=up><h3>Resume *</h3><button type=button id=pick>Upload resume</button><p id=fn></p></section>"""
PICK = """$('pick').onclick = () => { const i = document.createElement('input'); i.type = 'file';
  i.onchange = () => setTimeout(() => { window.sent = i.files[0].name; $('fn').textContent = window.sent; }, 400); i.click(); };"""
DROP = """<section class=up><h3>Resume *</h3><div class=dropzone id=dz style="height:60px">Drag and drop your resume here</div><p id=fn></p></section>"""
DROPPED = """dz.ondragover = e => e.preventDefault(); dz.ondrop = e => { e.preventDefault();
  window.sent = e.dataTransfer.files[0].name; $('fn').textContent = window.sent; };"""


@pytest.mark.parametrize("html,script", [(HIDDEN, SHOW), (CHOOSER, PICK), (DROP, DROPPED)], ids=["hidden_input", "file_chooser", "drop_zone"])
def test_styled_upload_widgets_receive_the_resume(serve, html, script):
    sent_all(serve(form(html, script)))


def test_slow_upload_is_waited_for(serve):
    # The input is emptied at once and the file name appears only when the server has answered, 6.5 s later.
    slow = """$('rs').onchange = () => { const d = new FormData(); d.append('f', $('rs').files[0]); const n = $('rs').files[0].name; $('rs').value = '';
      fetch('/upload/200/6500', {method:'POST', body:d}).then(() => { window.sent = n; $('lb').textContent = n + ' Replace'; }); };"""
    box = '<div><label id=lb for=rs>Drag & drop file. Only .doc,.docx,.pdf are supported for resume. Select File</label></div><div><input id=rs type=file name=resume style="opacity:0"></div>'
    r = serve(form(box, slow))
    sent_all(r)
    assert r["field_failures"] == [], r


def test_resume_goes_to_the_resume_slot_not_the_cover_letter(serve):
    two = """<div><h4>Cover letter</h4><div><input type=file id=cl name=file1><button type=button>Attach</button></div></div>
     <div><h4>Resume *</h4><div><input type=file id=rs name=file2><button type=button>Attach</button></div></div>"""
    note = "f.addEventListener('submit', () => { if ($('cl').files.length) window.sent = 'WRONG SLOT'; }, true);"
    sent_all(serve(form(two, note)))


@pytest.mark.parametrize("label,want", [("Resume/CV and cover letter *", "resume"), ("Cover letter", "cover_file"),
                                        ("Cover letter (not your resume)", "cover_file"), ("Motivation letter", "cover_file")])
def test_file_slot_intent(label, want):
    assert cb.intent({"kind": "file", "label": label, "name": "", "id": ""}) == want


def test_hidden_file_input_without_an_upload_control_is_left_alone(serve):
    trap = '<div style="display:none"><input type=file id=hp name=file></div>'
    r = serve(form(PLAIN + trap, "f.addEventListener('submit', () => { if ($('hp').files.length) window.sent = 'TRAP'; }, true);"))
    sent_all(r)


def test_an_upload_button_that_submits_the_form_is_never_pressed(serve):
    r = serve(form('<div><h3>Resume *</h3><button id=pick>Upload resume</button></div>',
                   "$('pick').onclick = () => { document.title = 'pressed'; window.sent = 'PRESSED'; };"))
    assert "PRESSED" not in (r.get("evidence") or ""), r


# ---------------------------------------------------------------- exact reasons
@pytest.mark.parametrize("upload,script,words", [
    ('<div><label for=rs>Resume *</label><input id=rs type=file name=resume accept=".doc,.docx" required></div>', "", ".doc, .docx"),
    ('<div><label for=rs>Resume *</label><input id=rs type=file name=resume required><p>Maximum file size 1 KB</p></div>', "", "1 KB"),
    ('<div><label for=rs>Resume *</label><input id=rs type=file name=resume required><p id=er></p></div>',
     "$('rs').onchange = () => setTimeout(() => { $('er').textContent = 'Upload failed: the virus scan did not finish'; }, 700);", "virus scan"),
    ('<div><label for=rs>Resume *</label><input id=rs type=file name=resume></div>',
     "$('rs').onchange = () => { const d = new FormData(f); $('rs').value = ''; fetch('/upload/413/200', {method:'POST', body:d}); };", "413"),
], ids=["type", "size", "late_error", "http_error"])
def test_a_refused_resume_stops_with_the_exact_reason(serve, F, tmp_path, upload, script, words):  # noqa: F811
    big = tmp_path / "resume.pdf"
    big.write_bytes(b"%PDF-1.4 " + b"x" * 3000)
    r = serve(form(upload, script))
    assert r["status"] == "unresolved" and r["reason_code"] == "resume_upload_failed" and not r["submission_attempted"], r
    assert "resume" in r["reason"].lower() and words in r["reason"], r["reason"]


def test_missing_resume_file_is_named(serve, F, tmp_path):  # noqa: F811
    r = serve(form(PLAIN), facts=dict(F, resume_path=str(tmp_path / "gone.pdf")))
    assert r["reason_code"] == "resume_upload_failed" and "missing on the server" in r["reason"], r


def test_parser_message_is_not_an_upload_failure(serve):
    # Lever: the file is attached although the site could not read it to pre-fill the form.
    sent_all(serve(form(PLAIN + "<p role=alert id=er></p>", "$('rs').onchange = () => { $('er').textContent = \"Couldn't auto-read resume.\"; };")))


def test_resume_dropped_by_a_page_update_is_attached_again(serve):
    sent_all(serve(form(f"<div id=slot>{PLAIN}</div>", """let once = 0; document.addEventListener('change', e => {
      if (e.target.id === 'cc' && !once++) setTimeout(() => { $('slot').innerHTML = $('slot').innerHTML; }, 50); });""")))


def test_optional_resume_that_did_not_attach_is_not_sent_without_it(serve):
    r = serve(form('<div><label for=rs>Resume</label><input id=rs type=file name=resume></div>', "$('rs').onchange = () => { $('rs').value = ''; };"))
    assert r["reason_code"] == "resume_upload_failed" and not r["submission_attempted"], r


@pytest.mark.parametrize("accept,ok", [("", True), (".pdf,.doc", True), ("application/pdf", True), ("application/*", True),
                                       (".doc,.docx", False), ("image/*", False), ("PDF", True), ("*", True)])
def test_accept_rule(accept, ok):
    assert (up.type_problem(accept, ".pdf") == "") is ok


@pytest.mark.parametrize("text,limit", [("Max file size: 5MB", 5 * 1048576), ("up to 500 KB", 500 * 1024), ("5 MB max", 5 * 1048576), ("Upload 2 files", None)])
def test_size_rule(text, limit):
    assert up.size_limit(text) == limit


# ---------------------------------------------------------------- the LinkedIn bot
@pytest.mark.parametrize("state,reason", [
    (("step 0", []), "did not finish"), (("step 0", ["Failed to upload resume. Please try again."]), "Failed to upload resume"),
], ids=["never_listed", "refused"])
def test_linkedin_bot_does_not_go_on_without_the_resume(bot, state, reason):  # noqa: F811
    form_ = Form(bot, [([], "Next"), ([], "Submit")])
    run = form_.execute_script

    def execute(script, *args):
        if script == bot._STEP_JS:
            return {"text": state[0], "errors": state[1] if form_.uploads else [], "resume": False}
        return run(script, *args)
    form_.execute_script = execute
    assert bot.handle_easy_apply_modal(form_, "Engineer @ Example") is False
    assert form_.pressed == ["dismiss"] and form_.uploads == 1 and reason in bot.reviews[0][0]

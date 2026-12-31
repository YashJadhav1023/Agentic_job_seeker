"""Contract 12.8: the current NextRole resume takes the place of an older one, only in this application's resume slot.

Each page keeps a list of the files its "server" holds (sent with the form), so a wrong removal shows."""
import json

import pytest

import career_apply_upload as up
from test_career_apply import F, isolated_form_environment  # noqa: F401
from test_flow_sent_or_not import SEND, browser, page, site  # noqa: F401

DONE = f"{SEND}.then(() => ok('Thank you! Your application has been submitted.'));"
YES = {"replace_old_resume": True}


def slot(controls, *files, extra="", script=""):
    """A resume box with `files`; every change of the list is redrawn. controls(name) -> HTML beside one file."""
    html = f"""<section id=rsec><h3>Resume *</h3><ul id=list></ul>{extra}</section>
      <section id=csec><h3>Cover letter</h3><div><span>old_letter.pdf</span> <button type=button id=cx onclick="window.letter='';this.parentElement.remove()">Remove</button></div></section>
      <input type=hidden name=resumes id=held><input type=hidden name=letter id=letter>"""
    js = """window.files = %s; window.letter = 'old_letter.pdf'; window.log = [];
      const draw = () => { $('list').innerHTML = files.map((n, i) => `<li><span>${n}</span> %s</li>`).join(''); };
      const gone = i => { log.push('removed ' + files[i]); files.splice(i, 1); draw(); %s };
      f.addEventListener('submit', () => { $('held').value = files.join(','); $('letter').value = window.letter; }, true);
      draw(); %s""" % (json.dumps(files), controls, "window.onGone && onGone();", script)
    return page(DONE, html, js)


REMOVE = "<button type=button onclick='gone(${i})'>Remove</button>"
FILE = "<input type=file id=rs>"
TAKE = "$('rs').onchange = () => { %s; draw(); };"


def body(r):
    from urllib.parse import parse_qs
    assert len(r["sends"]) == 1, r
    return {k: v[0] for k, v in parse_qs(r["sends"][0][2], keep_blank_values=True).items()}


def replaced(r, how):
    got = body(r)
    assert r["status"] == "applied" and got["resumes"] == "resume.pdf" and got["letter"] == "old_letter.pdf", (r["reason"], got)
    assert r["resume_action"] == how and r["resume_replaced"] == {"old": ["asha_2019.pdf"], "new": "resume.pdf"}, r


def test_an_upload_that_replaces_needs_no_removal(site, F):  # noqa: F811
    r = site(slot("", "asha_2019.pdf", extra=FILE, script=TAKE % "files = [$('rs').files[0].name]"), facts=dict(F, **YES))
    replaced(r, "replaced")


def test_a_replace_button_with_a_file_chooser(site, F):  # noqa: F811
    script = "window.pick = () => { const i = document.createElement('input'); i.type = 'file'; i.onchange = () => { files = [i.files[0].name]; draw(); }; i.click(); };"
    r = site(slot("<button type=button onclick='pick()'>Replace</button>" + REMOVE, "asha_2019.pdf", script=script), facts=dict(F, **YES))
    replaced(r, "replaced")


def test_an_added_file_beside_the_old_one_takes_its_place(site, F):  # noqa: F811
    r = site(slot(REMOVE, "asha_2019.pdf", extra=FILE, script=TAKE % "files.push($('rs').files[0].name)"), facts=dict(F, **YES))
    replaced(r, "added")


RADIO = "<label><input type=radio name=pick ${n === window.sel ? 'checked' : ''} onchange='window.sel=window.files[${i}]'>${n}</label>"


def test_a_saved_current_resume_is_only_selected(site, F):  # noqa: F811
    html = slot("", "asha_2019.pdf", "resume.pdf", script="window.sel = 'asha_2019.pdf'; draw(); f.addEventListener('submit', () => { $('held').value = sel; }, true);")
    r = site(html.replace("<li><span>${n}</span> </li>", f"<li>{RADIO}</li>"), facts=F)
    assert r["status"] == "applied" and body(r)["resumes"] == "resume.pdf" and r["resume_action"] == "selected", r


UPLOAD_AFTER = "window.onGone = () => { $('list').insertAdjacentHTML('afterend', '<div id=up><label for=rs>Upload resume</label><input type=file id=rs></div>'); %s };"


def test_only_remove_is_offered(site, F):  # noqa: F811
    after = UPLOAD_AFTER % "$('rs').onchange = () => { files = [$('rs').files[0].name]; $('up').remove(); draw(); }"
    replaced(site(slot(REMOVE, "asha_2019.pdf", script=after), facts=dict(F, **YES)), "removed_and_uploaded")


@pytest.mark.parametrize("after", [
    UPLOAD_AFTER % "$('rs').onchange = () => { $('rs').value = ''; $('err').textContent = 'Upload failed. Please try again.'; }",
    "window.onGone = () => 0;",
], ids=["refused", "no_upload_offered"])
def test_an_upload_that_fails_after_the_removal_is_never_submitted(site, F, after):  # noqa: F811
    r = site(slot(REMOVE, "asha_2019.pdf", script=after), facts=dict(F, **YES))
    assert r["status"] == "unresolved" and r["reason_code"] == "resume_upload_failed" and not r["submission_attempted"], r
    assert r["sends"] == [] and "no longer in this form" in r["reason"], r


def test_nothing_is_removed_before_the_current_file_is_known_to_fit(site, F, tmp_path):  # noqa: F811
    cv = tmp_path / "resume.odt"
    cv.write_bytes(b"%PDF-1.4 x")
    html = slot(REMOVE, "asha_2019.pdf", extra="<p>PDF only, max 2 MB</p><input type=file id=rs accept='.pdf' disabled>", script="window.onGone = () => fetch('/draft', {method: 'POST'});")
    r = site(html, facts=dict(F, resume_path=str(cv), **YES))
    assert r["status"] == "unresolved" and r["sends"] == [] and not [s for s in r["seen"] if s[1] == "/draft"], r


def test_the_current_file_is_left_alone(site, F):  # noqa: F811
    r = site(slot(REMOVE, "resume.pdf"), facts=dict(F, **YES))
    assert r["status"] == "applied" and body(r)["resumes"] == "resume.pdf" and "resume_replaced" not in r, r


def test_without_a_decision_the_owner_is_asked(site, F):  # noqa: F811
    html = slot("", "asha_2019.pdf", extra=FILE, script=TAKE % "files = [$('rs').files[0].name]")
    r = site(html, facts=dict(F, qa={}))
    assert r["status"] == "unresolved" and r["reason_code"] == "input_required" and r["sends"] == [] and "older resume" in str(r["missing_fields"]), r
    asked = []

    def ask(answer):
        def ask_user(question, options, **_):
            asked.append(question)
            return answer
        return ask_user
    replaced(site(html, facts=dict(F, qa={}), ask_user=ask("Yes")), "replaced")
    kept = site(html, facts=dict(F, qa={}), ask_user=ask("No"))
    assert body(kept)["resumes"] == "asha_2019.pdf" and kept["resume_action"] == "kept_old" and len(asked) == 2, kept


def test_the_owner_can_keep_the_old_one(site, F):  # noqa: F811
    r = site(slot("", "asha_2019.pdf", extra=FILE, script=TAKE % "files = [$('rs').files[0].name]"), facts=dict(F, replace_old_resume=False))
    assert body(r)["resumes"] == "asha_2019.pdf", r


def test_another_documents_file_is_no_resume(browser, F):  # noqa: F811
    p = browser.new_page()
    try:
        p.set_content("""<form><section><h3>Resume</h3><input type=file id=a></section>
          <section><h3>Cover letter</h3><span>letter_2019.pdf</span><button type=button>Remove</button></section>
          <section><h3>Certificates</h3><span>aws_cert.pdf</span><button type=button>Remove</button></section></form>""")
        assert up.old_resume(p, F["resume_path"]) is None
    finally:
        p.close()


@pytest.mark.parametrize("host", ["https://www.linkedin.com/jobs/1", "https://www.naukri.com/x", "https://smartapply.indeed.com/x"])
def test_job_boards_keep_every_saved_file(browser, F, host):  # noqa: F811
    ctx = browser.new_context()
    try:
        ctx.route("**/*", lambda r: r.fulfill(content_type="text/html", body="""<form><section><h3>Resume</h3><ul><li><span>asha_2019.pdf</span>
          <button type=button onclick="window.gone=1;this.parentElement.remove()">Remove</button></li></ul></section></form>"""))
        p = ctx.new_page()
        p.goto(host)
        state, why = up.FormState(), {}
        assert up.replace_old_resume(p, up.old_resume(p, F["resume_path"]), F["resume_path"], state, why) == ""
        assert p.evaluate("window.gone") is None and why["reason"] and not state.old_resume.get("removed")
    finally:
        ctx.close()


def test_a_preview_changes_nothing(site, F):  # noqa: F811
    r = site(slot(REMOVE, "asha_2019.pdf", script="window.onGone = () => fetch('/draft', {method: 'POST'});"), facts=dict(F, **YES), dry=True)
    assert r["status"] == "dry_filled" and r["resume_action"] == "would_replace" and not [s for s in r["seen"] if s[1] == "/draft"], r


@pytest.mark.parametrize("shown,name,same", [("resume.pdf", "resume.pdf", True), ("Asha Rao Resume.pdf", "Asha_Rao_Resume.pdf", True),
                                             ("Asha_Rao_Se...r_2026.pdf", "Asha_Rao_Senior_Engineer_2026.pdf", True),
                                             ("old_resume.pdf", "resume.pdf", False), ("resume_2019.pdf", "resume.pdf", False)])
def test_same_file(shown, name, same):
    assert up._same_file(shown, name) is same


def test_missing_preference_is_none():
    assert up.preference({}, "replace_old_resume") is None
    assert up.preference({"answer_rules": {"replace_old_resume": True}}, "replace_old_resume") is True
    assert up.preference({"replace_old_resume": False, "answer_rules": {"replace_old_resume": True}}, "replace_old_resume") is False


def test_an_older_resume_that_comes_back_is_never_sent(site, F):  # noqa: F811
    script = TAKE % "files = [$('rs').files[0].name]; setTimeout(() => { files = ['asha_2019.pdf']; draw(); }, 1500)"
    r = site(slot("", "asha_2019.pdf", extra=FILE, script=script), facts=dict(F, **YES))
    assert r["status"] == "unresolved" and r["reason_code"] == "resume_upload_failed" and r["sends"] == [], r

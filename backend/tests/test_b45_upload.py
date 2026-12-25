"""B45: never press Submit while the resume is missing, still uploading, or a required answer is empty.

Live jobs (25 Dec 2026): Greenhouse job 729 pressed Submit with its Resume/CV "Attach" slot empty (the collector read the
upload as an optional field called "Attach"); Lever job 868 pressed Submit while the page still said "Analyzing resume...".
These synthetic pages copy the markup of the live forms (no personal data, loopback only)."""
import pytest

import career_apply_browser as cb
from test_career_apply import (F, browser, fixture_url, isolated_form_environment,  # noqa: F401
                               platform_run, site)

# Greenhouse job-boards upload widget, copied from the live page (25 Dec 2026): the label tied to the hidden input
# says "Attach"; the field name and the required mark sit on the role=group wrapper.
GH_UPLOAD = """
<div class="field-wrapper"><div role="group" aria-labelledby="upload-label-{id}" aria-required="{req}" class="file-upload">
 <div id="upload-label-{id}" class="label upload-label">{title}{star}</div>
 <div class="file-upload__wrapper"><div class="button-container">
  <div class="secondary-button"><div><button type="button" class="btn btn--pill">Attach</button>
   <label class="visually-hidden" for="{id}">Attach</label>
   <input id="{id}" class="visually-hidden" type="file" accept=".pdf,.doc,.docx,.txt,.rtf"
     style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)"/></div></div>
  <div class="secondary-button"><button type="button" class="btn btn--pill">Dropbox</button></div>
  <div class="secondary-button"><button type="button" class="btn btn--pill">Google Drive</button></div>
  <div class="secondary-button"><div><button type="button" class="btn btn--pill">Enter manually</button></div></div>
  <p class="file-upload__filetypes">Accepted file types: pdf, doc, docx, txt, rtf</p></div></div>
</div></div>"""


def gh_form(resume_js: str, cover_js: str = "") -> str:
    """resume_js / cover_js run on the input's change event (`el` is the input, `f` its file)."""
    up = (GH_UPLOAD.format(id="resume", req="true", title="Resume/CV", star='<span class="required">*</span>')
          + GH_UPLOAD.format(id="cover_letter", req="false", title="Cover Letter", star=""))
    return """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault(); window.pressed=(window.pressed||0)+1;
  if (!window.ghResume) { document.getElementById('out').textContent='Resume/CV is required.'; return; }
  document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'">
 <label for=fn>First Name *</label><input id=fn name=first_name required>
 <label for=ln>Last Name *</label><input id=ln name=last_name required>
 <label for=em>Email *</label><input id=em type=email name=email required>
 """ + up + """
 <button type=submit>Submit application</button>
</form><div id=out></div>
<script>
 function hook(id, body) { const el = document.getElementById(id);
   el.addEventListener('change', () => { const f = el.files[0]; if (f) body(el, f); }); }
 hook('resume', (el, f) => { """ + resume_js + """ });
 hook('cover_letter', (el, f) => { """ + cover_js + """ });
</script></body>"""


# What the live Greenhouse widget does after a good upload: React swaps the button row (and its input) for the file name.
GH_TAKES = ("window.ghResume=f.name; el.closest('.file-upload__wrapper').innerHTML="
            "'<div class=file-upload__filename>'+f.name+'</div><button type=button aria-label=\"Remove file\">X</button>';")
# An upload the site did not take: the input is emptied and the slot stays empty.
GH_DROPS = "el.value='';"


def _gh(browser, F, tmp_path, site, name, resume_js, cover_js=""):
    url = fixture_url(tmp_path, site, name, gh_form(resume_js, cover_js))
    return platform_run(browser, F, tmp_path, url, "career")


def _collect(browser, tmp_path, site, name, html):
    url = fixture_url(tmp_path, site, name, html)
    ctx = browser.new_context()
    try:
        page = ctx.new_page()
        page.goto(url)
        return cb._collect(page.main_frame)
    finally:
        ctx.close()


def test_greenhouse_upload_slot_takes_its_name_and_required_mark_from_the_group(browser, site, tmp_path):
    descs = _collect(browser, tmp_path, site, "gh-collect.html", gh_form(GH_TAKES))
    files = {d["id"]: d for d in descs if d["kind"] == "file"}
    assert "Resume/CV" in files["resume"]["label"] and files["resume"]["required"] is True, files["resume"]
    assert "Cover Letter" in files["cover_letter"]["label"] and files["cover_letter"]["required"] is False, files


def test_greenhouse_resume_attached_when_the_widget_swaps_in_the_file_name(browser, site, F, tmp_path):
    r = _gh(browser, F, tmp_path, site, "gh-takes.html", GH_TAKES, cover_js=GH_DROPS)
    assert r["status"] == "applied", r
    assert r["field_failures"] == [], r  # the optional cover letter is not uploaded and does not block


def test_greenhouse_resume_not_taken_stops_before_submit(browser, site, F, tmp_path):
    r = _gh(browser, F, tmp_path, site, "gh-drops.html", GH_DROPS)
    assert r["status"] == "unresolved" and r["reason_code"] == "resume_upload_failed", r
    assert r["submission_attempted"] is False and r["submission_confirmed"] is False, r
    # Had Submit been pressed, the page's "Resume/CV is required." would end it as submit_rejected instead.
    assert "resume" in r["reason"].lower() and "not sent" in r["reason"].lower(), r


# Lever's resume row, after the owner's file is chosen: the file name on the button and a working line beside it.
LEVER_FORM = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault(); window.pressed=(window.pressed||0)+1;
  if (window.analyzing) { window.pressedWhileBusy=1; return; }
  document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'">
 <ul>
 <li class="application-question resume"><label>
  <div class="application-label">Resume/CV<span class="required">&#x2731;</span></div>
  <div class="application-field"><a class="postings-btn visible-resume-upload" style="position:relative;display:inline-block">
    <span class="default-label">ATTACH RESUME/CV</span><span class="filename"></span>
    <input class="application-file-input invisible-resume-upload" id="resume-upload-input" name="resume" type="file"
      style="position:absolute;opacity:0;width:100%;height:100%;left:0;top:0"></a>
   <span class="resume-upload-working" style="display:none">Analyzing resume...</span>
   <span class="resume-upload-success" style="display:none">Success!</span></div></label></li>
 <li class="application-question"><label><div class="application-label">Full name<span class="required">&#x2731;</span></div>
  <div class="application-field"><input type="text" name="name" required></div></label></li>
 <li class="application-question"><label><div class="application-label">Email<span class="required">&#x2731;</span></div>
  <div class="application-field"><input type="email" name="email" required></div></label></li>
 {extra}
 </ul>
 <button type=submit>Submit application</button>
</form>
<script>
 const inp = document.getElementById('resume-upload-input');
 inp.addEventListener('change', () => { const f = inp.files[0]; if (!f) return;
   document.querySelector('.filename').textContent = f.name; document.querySelector('.default-label').style.display='none';
   window.analyzing = true; document.querySelector('.resume-upload-working').style.display='';
   if ({analyze_ms} >= 0) setTimeout(() => { window.analyzing = false;
     document.querySelector('.resume-upload-working').style.display='none';
     document.querySelector('.resume-upload-success').style.display=''; }, {analyze_ms}); });
 {script}
</script></body>"""


def _lever(browser, F, tmp_path, site, name, analyze_ms, extra="", script=""):
    html = LEVER_FORM.replace("{analyze_ms}", str(analyze_ms)).replace("{extra}", extra).replace("{script}", script)
    url = fixture_url(tmp_path, site, name, html)
    return platform_run(browser, F, tmp_path, url, "career")


def test_lever_waits_for_resume_analysis_before_submit(browser, site, F, tmp_path):
    r = _lever(browser, F, tmp_path, site, "lever-wait.html", 2500)
    assert r["status"] == "applied", r


def test_lever_analysis_that_never_ends_stops_before_submit(browser, site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "UPLOAD_SETTLE_MS", 1500)
    r = _lever(browser, F, tmp_path, site, "lever-stuck.html", -1)
    assert r["status"] == "unresolved" and r["reason_code"] == "resume_upload_pending", r
    assert r["submission_attempted"] is False and r["submission_confirmed"] is False, r
    assert "not sent" in r["reason"].lower(), r


# Lever custom question: the required mark is a star in the label box, the radios carry no `required` attribute.
# The page clears the answer after the bot picked it (as a re-render would), so it is empty at Submit time.
HEAR = """<li class="application-question custom-question">
 <div class="application-label full-width multiple-choice"><div class="text">How did you hear about this job?
   <span class="required">&#x2731;</span></div></div>
 <div class="application-field full-width"><ul data-qa="multiple-choice">
  <li><label><input type="radio" name="cards[q][field0]" value="LinkedIn"><span class="application-answer-alternative">LinkedIn</span></label></li>
  <li><label><input type="radio" name="cards[q][field0]" value="Naukri"><span class="application-answer-alternative">Naukri</span></label></li>
  <li><label><input type="radio" name="cards[q][field0]" value="Company website"><span class="application-answer-alternative">Company website</span></label></li>
  <li><label><input type="radio" name="cards[q][field0]" value="Others"><span class="application-answer-alternative">Others</span></label></li>
 </ul></div></li>"""
HEAR_RESET = """document.querySelectorAll('input[type=radio]').forEach(r => r.addEventListener('change', () =>
   setTimeout(() => document.querySelectorAll('input[type=radio]').forEach(x => { x.checked = false; }), 50)));"""


def test_required_radio_empty_at_submit_time_stops_before_submit(browser, site, F, tmp_path):
    r = _lever(browser, F, tmp_path, site, "lever-radio.html", 0, extra=HEAR, script=HEAR_RESET)
    assert r["status"] == "unresolved" and r["reason_code"] == "required_unfilled", r
    assert r["submission_attempted"] is False and r["submission_confirmed"] is False, r
    assert "How did you hear about this job?" in r["reason"] and "Company website" not in r["reason"], r

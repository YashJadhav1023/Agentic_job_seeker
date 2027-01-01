"""B45: never press Submit while the resume is missing, still uploading, or a required answer is empty.

Live jobs (25 Dec 2026): Greenhouse job 729 pressed Submit with its Resume/CV "Attach" slot empty (the collector read the
upload as an optional field called "Attach"); Lever job 868 pressed Submit while the page still said "Analyzing resume...".
These synthetic pages copy the markup of the live forms (no personal data, loopback only)."""
import career_apply_browser as cb
import pytest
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
  fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'">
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
  fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'">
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


def test_lever_analysis_that_never_ends_still_submits_after_the_limit(browser, site, F, tmp_path, monkeypatch):
    # Final B45 shape: the wait never blocks an application; Submit is pressed once the limit is reached.
    monkeypatch.setattr(cb, "RESUME_SETTLE_MS", 1500)
    r = _lever(browser, F, tmp_path, site, "lever-stuck.html", -1)
    # Changed on purpose (item 1): Submit is pressed (the picture after it proves that), the page ignores it, nothing is sent.
    assert r["after_submit_screenshot"] and r.get("reason_code") != "resume_upload_pending", r
    assert r["submission_attempted"] is False and "Submit did nothing" in r["reason"], r


# Review 3: the general required re-check before Submit is gone. A required yes/no checkbox answered No stays
# unchecked and the form still submits. (value="": decide() leaves a native box with the default value 'on'
# unresolved, a separate gap noted in the report.)
JOIN_NO = """<li class="application-question"><label><input type="checkbox" name="join" value="" aria-required="true">
  Can you join immediately? <span class="required">&#x2731;</span></label></li>"""


def test_required_yes_no_checkbox_answered_no_still_submits(browser, site, F, tmp_path):
    F = dict(F, can_join_immediately=False)
    r = _lever(browser, F, tmp_path, site, "lever-join-no.html", 0, extra=JOIN_NO)
    assert r["status"] == "applied", r


# Review 3, finding 6: an enclosing role=group around several controls does not name or require the file slot.
SECTION = """<!doctype html><body><form>
<div role="group" aria-labelledby="sec-h" aria-required="true"><h3 id="sec-h">Additional Application Info</h3>
 <label for=nt>Notes</label><input id=nt name=notes>
 <label for=opt>Cover Letter (optional)</label><input id=opt type=file name=cover_letter>
</div></form></body>"""
TWO_IDS = GH_UPLOAD.format(id="resume", req="true", title="Resume/CV", star="*").replace(
    'aria-labelledby="upload-label-resume"', 'aria-labelledby="upload-label-resume upload-help"').replace(
    '<div class="file-upload__wrapper">', '<div id="upload-help">PDF only</div><div class="file-upload__wrapper">')


def test_enclosing_section_group_does_not_name_or_require_the_upload(browser, site, tmp_path):
    d = next(x for x in _collect(browser, tmp_path, site, "section.html", SECTION) if x["kind"] == "file")
    assert d["required"] is False and "Additional Application Info" not in d["label"], d


def test_group_label_ids_keep_their_order(browser, site, tmp_path):
    d = next(x for x in _collect(browser, tmp_path, site, "two-ids.html", "<form>" + TWO_IDS + "</form>")
             if x["kind"] == "file")
    assert d["label"].startswith("Resume/CV"), d

# ---- B45 round 2. A: only a real in-progress status (or a busy resume area) holds Submit.
STATIC_HELP = """<li><p>By uploading your resume, you agree to our privacy policy.</p></li>
 <li><p>Uploading files over 5 MB is not supported.</p></li>
 <li><p>Parsing your resume fills the form for you</p></li>
 <li><div aria-busy="true" style="width:100px;height:20px">Chat</div></li>"""


def test_static_upload_help_text_and_unrelated_busy_box_do_not_hold_submit(browser, site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "RESUME_SETTLE_MS", 1500)
    r = _lever(browser, F, tmp_path, site, "lever-static.html", 0, extra=STATIC_HELP)
    assert r["status"] == "applied", r


RESUME_BUSY = """inp.addEventListener('change', () => document.querySelector('li.resume').setAttribute('aria-busy', 'true'));"""


def test_busy_resume_area_that_never_settles_still_submits_after_the_limit(browser, site, F, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "RESUME_SETTLE_MS", 1500)
    r = _lever(browser, F, tmp_path, site, "lever-busy.html", 0, script=RESUME_BUSY)
    assert r["status"] == "applied", r


# ---- B: an optional resume slot (Ashby "Autofill from resume") that clears itself does not stop the bot when the
# real Resume field holds the file; with no slot holding it, the bot stops before Submit.
ASHBY = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault(); window.pressed=1;
  fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'">
 <div class=autofill><label for=af>Autofill from resume</label><input id=af type=file name=autofill></div>
 <div><label for=nm>Name *</label><input id=nm name=name required></div>
 <div><label for=em>Email *</label><input id=em type=email name=email required></div>
 {resume}
 <button type=submit>Submit application</button>
</form>
<script>
 const af = document.getElementById('af');
 af.addEventListener('change', () => { af.value = ''; });   // reads the file, then clears itself
</script></body>"""
ASHBY_RESUME = '<div><label for=rs>Resume *</label><input id=rs type=file name=resume required></div>'


def _ashby(browser, F, tmp_path, site, name, resume):
    url = fixture_url(tmp_path, site, name, ASHBY.replace("{resume}", resume))
    return platform_run(browser, F, tmp_path, url, "career")


def test_optional_autofill_slot_failure_does_not_stop_when_the_resume_field_holds_it(browser, site, F, tmp_path):
    r = _ashby(browser, F, tmp_path, site, "ashby-two.html", ASHBY_RESUME)
    assert r["status"] == "applied", r



# ---- B45 round 3. A failed REQUIRED upload names the resume only when the slot is the resume.
GH_REQ_COVER = gh_form(GH_TAKES, GH_DROPS).replace(
    'aria-labelledby="upload-label-cover_letter" aria-required="false"',
    'aria-labelledby="upload-label-cover_letter" aria-required="true"')


def test_failed_required_cover_letter_upload_is_not_reported_as_the_resume(browser, site, F, tmp_path, monkeypatch):
    real = cb.decide

    def decide(d, F_, job, ask=None):  # force an upload attempt into the required cover letter slot
        if d.get("kind") == "file" and d.get("id") == "cover_letter":
            return "upload", F_["resume_path"], "cover letter"
        return real(d, F_, job, ask)

    monkeypatch.setattr(cb, "decide", decide)
    url = fixture_url(tmp_path, site, "gh-req-cover.html", GH_REQ_COVER)
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "unresolved" and r.get("reason_code") != "resume_upload_failed", r
    assert r["reason"].startswith("could not fill required field"), r
    assert r["submission_attempted"] is False, r


# ---- A resume that attached on one step lets Submit go ahead past a failed optional resume slot on another step,
# even when the final step has no file input.
AUTOFILL = '<div class=autofill><label for=af>Autofill from resume</label><input id=af type=file name=autofill></div>'
TWO_STEP = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1><form onsubmit="event.preventDefault()">
<div id=s1>{s1}<label for=nm>Name *</label><input id=nm name=name required>
 <button type=button onclick="s1.hidden=true;s2.hidden=false">Next</button></div>
<div id=s2 hidden>{s2}<label for=em>Email *</label><input id=em type=email name=email required>
 <label for=ph>Phone *</label><input id=ph type=tel name=phone required>
 <button type=button onclick="window.pressed=1;fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'">Submit application</button></div></form>
<script>
 document.querySelectorAll('#af').forEach(af => af.addEventListener('change', () => { af.value = ''; }));
 const rs = document.getElementById('rs');
 if (rs) rs.addEventListener('change', () => { const f = rs.files[0]; if (!f) return;
   rs.closest('.rs').innerHTML = '<span class=filename>' + f.name + '</span>'; });
</script></body>"""
RESUME_TAKES = '<div class=rs><label for=rs>Resume *</label><input id=rs type=file name=resume required></div>'


@pytest.mark.parametrize("s1, s2", [(RESUME_TAKES, AUTOFILL), (AUTOFILL + RESUME_TAKES, "")],
                         ids=["optional_slot_fails_after", "optional_slot_fails_before"])
def test_resume_attached_on_another_step_lets_submit_go_ahead(browser, site, F, tmp_path, s1, s2):
    url = fixture_url(tmp_path, site, "two-step.html", TWO_STEP.replace("{s1}", s1).replace("{s2}", s2))
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "applied", (r["status"], r.get("reason"), r.get("field_failures"), r.get("steps"), r.get("submission_attempted"))



# ---- Final B45 shape (brief b45-upload-final.md).
# 1. A hidden / collapsed "enter manually" box inside the Greenhouse group does not hide the group's name.
GH_MANUAL = gh_form(GH_DROPS).replace(
    '<p class="file-upload__filetypes">',
    '<div class="manual" style="display:none"><textarea name="resume_text"></textarea></div>'
    '<p class="file-upload__filetypes">', 1)


def test_hidden_enter_manually_box_keeps_the_group_name_and_required_mark(browser, site, tmp_path):
    d = next(x for x in _collect(browser, tmp_path, site, "gh-manual-c.html", GH_MANUAL)
             if x["kind"] == "file" and x["id"] == "resume")
    assert d["label"].startswith("Resume/CV") and d["required"] is True, d


def test_hidden_enter_manually_box_failed_resume_stops_before_submit(browser, site, F, tmp_path):
    url = fixture_url(tmp_path, site, "gh-manual.html", GH_MANUAL)
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "unresolved" and r["reason_code"] == "resume_upload_failed", r
    assert r["submission_attempted"] is False, r


# 4. A dropzone that reads the file and clears itself, then shows a conditional field (replan): the verified resume
# slot is not uploaded into again, and the application goes through.
DROPZONE_REPLAN = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault(); if (!window.dz) return;
  fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted.</h2>'">
 <div><label for=nm>Name *</label><input id=nm name=name required></div>
 <div><label for=em>Email *</label><input id=em type=email name=email required></div>
 <div class=dz><label for=rs>Resume *</label><input id=rs type=file name=resume><span class=fn></span></div>
 <div id=more></div>
 <button type=submit>Submit application</button>
</form>
<script>
 const rs = document.getElementById('rs');
 rs.addEventListener('change', () => { const f = rs.files[0]; if (!f) return; window.dz = f.name;
   document.querySelector('.fn').textContent = f.name; rs.value = '';
   if (!document.getElementById('ph')) document.getElementById('more').innerHTML =
     '<label for=ph>Phone *</label><input id=ph type=tel name=phone required>'; });
</script></body>"""


def test_dropzone_that_clears_itself_then_shows_a_new_field_still_submits(browser, site, F, tmp_path):
    url = fixture_url(tmp_path, site, "dz-replan.html", DROPZONE_REPLAN)
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "applied" and r["field_failures"] == [], (r["status"], r.get("reason"), r.get("field_failures"))


# 5. Only the resume box counts as busy: "Uploading 100%" there, "Analyzing ..." in the job text and aria-busy on the
# body do not hold Submit.
NOT_BUSY = ("document.querySelector('li.resume .application-field').insertAdjacentHTML('beforeend',"
            "'<span>Uploading 100%</span>');"
            "document.querySelector('h1').insertAdjacentHTML('afterend','<p>Analyzing petabytes of data...</p>');"
            "document.body.setAttribute('aria-busy','true');")


def test_finished_upload_job_text_and_busy_body_do_not_hold_submit(browser, site, F, tmp_path):
    import time
    t0 = time.monotonic()
    r = _lever(browser, F, tmp_path, site, "lever-not-busy.html", 0, script=NOT_BUSY)
    took = time.monotonic() - t0
    assert r["status"] == "applied", r
    assert took < 15, took


# ---- B45 fix 5 (review 5, blocker 1): resume_slots skipped a fresh empty resume input on a later page/step.
TWO_PAGE_S1 = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault()">
 <div><label for=nm>Name *</label><input id=nm name=name required></div>
 <div><label for=em>Email *</label><input id=em type=email name=email required></div>
 <div><label for=resume>Resume</label><input id=resume type=file name=resume></div>
 <button type=button onclick="location.href='two-page-s2.html?s1='+(window.s1||0)">Next</button>
</form>
<script>
 document.getElementById('resume').addEventListener('change', e => { window.s1 = e.target.files.length; });
</script></body>"""

TWO_PAGE_S2 = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault();
  const s1 = new URLSearchParams(location.search).get('s1') || '0';
  const s2 = document.getElementById('resume').files.length;
  fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted. step1_files='+s1+' step2_files='+s2+'</h2>'">
 <div><label for=ph>Phone *</label><input id=ph type=tel name=phone required></div>
 <div><label for=resume>Resume</label><input id=resume type=file name=resume></div>
 <button type=submit>Submit application</button>
</form></body>"""


def test_two_page_form_same_id_name_uploads_resume_on_both_pages(browser, site, F, tmp_path):
    fixture_url(tmp_path, site, "two-page-s2.html", TWO_PAGE_S2)
    url = fixture_url(tmp_path, site, "two-page-s1.html", TWO_PAGE_S1)
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "applied", r
    assert "step1_files=1" in r["evidence"] and "step2_files=1" in r["evidence"], r["evidence"]


# ---- B45 fix 5 (review 5, blocker 2): pre-existing filename in helper text must not fail the upload.
EXAMPLE_DROPZONE = """<!doctype html><title>Apply - DevOps Engineer</title><body><h1>DevOps Engineer</h1>
<form id=f onsubmit="event.preventDefault();
  fetch('/applications',{method:'POST'});document.body.innerHTML='<h2>Thank you! Your application has been submitted. uploaded='+(!!window.dz)+'</h2>'">
 <div><label for=nm>Name *</label><input id=nm name=name required></div>
 <div><label for=em>Email *</label><input id=em type=email name=email required></div>
 <div class=dz><label for=rs>Resume *</label><input id=rs type=file name=resume aria-required="true">
  <p>Example: resume.pdf</p><span class=fn></span></div>
 <button type=submit>Submit application</button>
</form>
<script>
 const rs = document.getElementById('rs');
 rs.addEventListener('change', () => { const f = rs.files[0]; if (!f) return; window.dz = f.name;
   document.querySelector('.fn').textContent = 'Attached: ' + f.name; rs.value = ''; });
</script></body>"""


def test_dropzone_with_example_filename_that_appends_attached_submits(browser, site, F, tmp_path):
    url = fixture_url(tmp_path, site, "dz-example.html", EXAMPLE_DROPZONE)
    r = platform_run(browser, F, tmp_path, url, "career")
    assert r["status"] == "applied", r
    assert "uploaded=true" in r["evidence"], r["evidence"]

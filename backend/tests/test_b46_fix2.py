"""TDD tests for b46-fix2 (independent review findings C1, H1, M4-M7, L1-L6)."""
from __future__ import annotations

import json
import socket
import struct
import zlib

import pytest

import career_apply as ca
import career_apply_browser as cab
import career_apply_decide as cad
import career_apply_fields as caf
import career_page_finder as cpf
import career_resolve
import career_scan
import core
import form_qa
import selected_apply
from conftest import launch_chromium


def _parse_png_rgb_samples(data: bytes):
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    pos = 8
    idat = b""
    w = h = color_type = 0
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            w, h, bit_depth, color_type = struct.unpack(">IIBB", body[:10])
            assert bit_depth == 8
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    raw = zlib.decompress(idat)
    bpp = 4 if color_type == 6 else 3
    stride = w * bpp
    rows = []
    prev = bytearray(stride)
    i = 0
    for _ in range(h):
        flt = raw[i]
        i += 1
        cur = bytearray(raw[i:i + stride])
        i += stride
        if flt == 1:
            for x in range(bpp, stride):
                cur[x] = (cur[x] + cur[x - bpp]) & 0xFF
        elif flt == 2:
            for x in range(stride):
                cur[x] = (cur[x] + prev[x]) & 0xFF
        elif flt == 3:
            for x in range(stride):
                a = cur[x - bpp] if x >= bpp else 0
                cur[x] = (cur[x] + ((a + prev[x]) // 2)) & 0xFF
        elif flt == 4:
            for x in range(stride):
                a = cur[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                cur[x] = (cur[x] + pr) & 0xFF
        rows.append(cur)
        prev = cur
    return w, h, bpp, rows


def _has_rgb_near(png_bytes: bytes, target: tuple[int, int, int], tol: int = 25) -> bool:
    w, h, bpp, rows = _parse_png_rgb_samples(png_bytes)
    tr, tg, tb = target
    for row in rows:
        for x in range(0, w * bpp, bpp):
            if abs(row[x] - tr) <= tol and abs(row[x + 1] - tg) <= tol and abs(row[x + 2] - tb) <= tol:
                return True
    return False


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


# ------------------------------------------------------------------ C1: invisible reCAPTCHA
@pytest.mark.parametrize("src,expected", [
    ("https://www.recaptcha.net/recaptcha/enterprise/anchor?size=invisible", False),
    ("https://www.google.com/recaptcha/api2/anchor?ar=1&size=invisible&cb=123", False),
    ("https://www.recaptcha.net/recaptcha/enterprise/anchor?size=normal", True),
    ("https://www.recaptcha.net/recaptcha/enterprise/anchor?k=abc", True),
    ("https://www.recaptcha.net/recaptcha/enterprise/bframe?size=invisible", True),
    ("https://www.google.com/recaptcha/api2/anchor?size=normal", True),
])
def test_c1_invisible_recaptcha_not_treated_as_challenge(browser, src, expected):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        page.set_content(f'<!doctype html><html><body><iframe src="{src}" style="width:256px;height:60px"></iframe></body></html>')
        assert cab._blockers(page)["challenge"] is expected
    finally:
        ctx.close()


# ------------------------------------------------------------------ H1: scanned job links & browser guard
def test_h1_scan_pages_refuses_private_links_and_blocks_offsite_from_auto_apply(monkeypatch, tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    profile = {
        "applicant": {"name": "Test User", "experience_years": 3, "resume_path": str(resume)},
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Pune"],
            "title_include": "devops|sre|cloud",
            "title_exclude": "senior|lead",
            "skills": ["kubernetes", "docker", "aws", "terraform"],
        },
        "autopilot": {"min_score": 40, "career_apply": True, "career_apply_max_per_run": 10, "company_blocklist": []},
        "safety": {"dry_run_default": True},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(cpf.composer, "resume_text", lambda p: "DevOps Engineer Kubernetes Docker AWS Terraform")
    monkeypatch.setattr(
        cpf.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    jsonld = json.dumps([
        {
            "@type": "JobPosting",
            "title": "DevOps Engineer",
            "url": "http://169.254.169.254/x",
            "hiringOrganization": {"name": "Acme"},
            "jobLocation": {"address": {"addressLocality": "Pune"}},
            "description": "Kubernetes Docker AWS Terraform",
        },
        {
            "@type": "JobPosting",
            "title": "DevOps Engineer",
            "url": "http://127.0.0.1:9000/secret",
            "hiringOrganization": {"name": "Acme"},
            "jobLocation": {"address": {"addressLocality": "Pune"}},
            "description": "Kubernetes Docker AWS Terraform",
        },
        {
            "@type": "JobPosting",
            "title": "DevOps Engineer",
            "url": "file:///etc/passwd",
            "hiringOrganization": {"name": "Acme"},
            "jobLocation": {"address": {"addressLocality": "Pune"}},
            "description": "Kubernetes Docker AWS Terraform",
        },
        {
            "@type": "JobPosting",
            "title": "DevOps Engineer",
            "url": "https://evil.example/jobs/1",
            "hiringOrganization": {"name": "Acme"},
            "jobLocation": {"address": {"addressLocality": "Pune"}},
            "description": "Kubernetes Docker AWS Terraform",
        },
        {
            "@type": "JobPosting",
            "title": "Cloud DevOps Engineer",
            "url": "https://acme.example.com/jobs/2",
            "hiringOrganization": {"name": "Acme"},
            "jobLocation": {"address": {"addressLocality": "Pune"}},
            "description": "Kubernetes Docker AWS Terraform",
        },
        {
            "@type": "JobPosting",
            "title": "SRE DevOps Engineer",
            "url": "https://boards.greenhouse.io/acme/jobs/3",
            "hiringOrganization": {"name": "Acme GH"},
            "jobLocation": {"address": {"addressLocality": "Pune"}},
            "description": "Kubernetes Docker AWS Terraform",
        },
    ])
    html = f'<html><head><script type="application/ld+json">{jsonld}</script></head><body>Jobs</body></html>'
    beta_html = (
        '<html><head><script type="application/ld+json">'
        + json.dumps([{
            "@type": "JobPosting",
            "title": "SRE DevOps Engineer",
            "url": "https://boards.greenhouse.io/beta/jobs/4",
            "jobLocation": {"address": {"addressLocality": "Pune"}},
            "description": "Kubernetes Docker AWS Terraform",
        }])
        + '</script></head><body>Jobs</body></html>'
    )
    monkeypatch.setattr(
        cpf,
        "safe_fetch_page",
        lambda url, timeout=25: (True, url, beta_html if "beta.example.com" in url else html, [], 200, ""),
    )

    cpf.scan_pages({"urls": ["https://acme.example.com/careers", "https://beta.example.com/careers"]})
    with core.db() as db:
        saved_urls = {r[0] for r in db.execute("SELECT url FROM jobs").fetchall()}

    # Unsafe addresses must NEVER be saved.
    assert "http://169.254.169.254/x" not in saved_urls
    assert "http://127.0.0.1:9000/secret" not in saved_urls
    assert "file:///etc/passwd" not in saved_urls
    # Off-site link is saved for visibility, NOT auto-eligible.
    assert "https://evil.example/jobs/1" in saved_urls
    assert "https://acme.example.com/jobs/2" in saved_urls
    assert "https://boards.greenhouse.io/acme/jobs/3" in saved_urls
    assert "https://boards.greenhouse.io/beta/jobs/4" in saved_urls

    eligible_jobs, _ = ca.eligible(profile)
    eligible_urls = {j["url"] for j in eligible_jobs}
    assert "http://169.254.169.254/x" not in eligible_urls
    assert "https://evil.example/jobs/1" not in eligible_urls
    assert "https://acme.example.com/jobs/2" in eligible_urls
    assert "https://boards.greenhouse.io/beta/jobs/4" in eligible_urls


def test_h1_role_override_does_not_leave_title_excluded_job_auto_eligible(monkeypatch, tmp_path):
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    profile = {
        "applicant": {"name": "Test User", "experience_years": 3, "resume_path": str(resume)},
        "search": {
            "keywords": ["DevOps Engineer"],
            "locations": ["Pune"],
            "title_include": "devops",
            "title_exclude": "senior|staff",
            "skills": ["kubernetes", "docker", "aws", "terraform"],
        },
        "autopilot": {"min_score": 40, "career_apply": True, "career_apply_max_per_run": 10, "company_blocklist": []},
        "safety": {"dry_run_default": True},
    }
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(cpf.composer, "resume_text", lambda p: "DevOps Engineer Kubernetes Docker AWS Terraform")
    monkeypatch.setattr(
        cpf.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))],
    )
    monkeypatch.setattr(
        cpf,
        "read_ats_board",
        lambda provider, info, max_pages=5, max_jobs=150: (
            [{
                "title": "Senior DevOps Engineer",
                "company": "Acme",
                "location": "Pune, India",
                "url": "https://boards.greenhouse.io/acme/jobs/501",
                "description": "Kubernetes Docker AWS Terraform",
                "ext_id": "501",
            }],
            "",
        ),
    )

    out = cpf.scan_pages({"urls": ["https://boards.greenhouse.io/acme"], "role": "Senior DevOps Engineer"})
    assert out["jobs"][0]["matches_profile"] is True
    eligible_jobs, _ = ca.eligible(profile)
    assert eligible_jobs == []


@pytest.mark.parametrize("bad_url", [
    "http://169.254.169.254/latest/meta-data/",
    "http://127.0.0.1:8080/apply",
    "http://[::ffff:127.0.0.1]/apply",
    "http://10.0.0.1/apply",
    "http://localhost/apply",
    "http://metadata.google.internal/computeMetadata/v1/",
    "file:///etc/passwd",
    "javascript:alert(1)",
])
def test_h1_apply_browser_refuses_unsafe_urls_before_goto(bad_url):
    class FakePage:
        def __init__(self):
            self.goto_calls = []

        def goto(self, url, **kwargs):
            self.goto_calls.append(url)
            raise AssertionError(f"page.goto must not be called for unsafe URL {url!r}")

    page = FakePage()
    res = {"status": "error", "reason": ""}
    opened = cab._navigate_initial(page, bad_url, res)
    assert opened is False
    assert page.goto_calls == []
    assert res.get("reason_code") == "unsafe_url"


# ------------------------------------------------------------------ M4: background security check != captcha
@pytest.mark.parametrize("label", [
    "Are you willing to undergo a background security check?",
    "I consent to a pre-employment security check",
])
def test_m4_background_security_check_is_not_captcha(label):
    assert caf.intent({"kind": "radio", "label": label}) != "captcha"
    assert caf.intent({"kind": "checkbox", "label": label}) != "captcha"


def test_m4_standalone_security_check_is_still_captcha():
    assert caf.intent({"kind": "text", "label": "Security check"}) == "captcha"


# ------------------------------------------------------------------ M5: grouped checkboxes obey single-checkbox rules
def test_m5_grouped_checkboxes_untick_marketing_and_tick_required_consent():
    F = {"qa": {}}
    marketing = {
        "kind": "checkbox",
        "label": "Send me marketing updates and job alerts",
        "group": "Preferences",
        "checked": True,
        "required": False,
    }
    consent = {
        "kind": "checkbox",
        "label": "I agree to the Privacy Policy and processing of my personal data",
        "group": "Preferences",
        "checked": False,
        "required": True,
    }
    assert cad.decide(marketing, F, {"company": "Acme"})[0] == "uncheck"
    assert cad.decide(consent, F, {"company": "Acme"})[0] == "check"


# ------------------------------------------------------------------ M6: multi-word company tenant check
@pytest.mark.parametrize("url,company", [
    ("https://tata-motors.contactrh.com/jobs/1/2", "Tata Elxsi"),
    ("https://ats.rippling.com/tata-motors/jobs/abc-1", "Tata Elxsi"),
])
def test_m6_other_company_sharing_one_word_is_refused(url, company):
    assert selected_apply._ats_tenant_owned(url, company, career_resolve) is False


# ------------------------------------------------------------------ M7: queued job with no task != Applying…
def test_m7_queued_job_without_task_does_not_say_applying():
    import server
    with core.db() as db:
        db.execute(
            "INSERT INTO jobs(source,ext_id,url,title,company,location,status,found_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            ("email", "m7-1", "https://example.com/jobs/m7", "DevOps Engineer", "Acme", "Pune", "queued",
             core.now_iso(), core.now_iso()),
        )
    out = server.list_jobs({})
    row = next(j for j in out["jobs"] if j["url"] == "https://example.com/jobs/m7")
    assert row["display"]["label"] != "Applying…"
    assert row["display"]["action"] != "view_progress"


# ------------------------------------------------------------------ L1: index pages rejected
@pytest.mark.parametrize("url", [
    "https://ats.rippling.com/netwrix-corporation/en-US/jobs",
    "https://jobs.smartrecruiters.com/Acme/departments/engineering",
])
def test_l1_index_pages_are_not_single_postings(url):
    assert selected_apply._is_single_no_endpoint_posting(url, career_resolve) is False


# ------------------------------------------------------------------ L2: trailing digits in company name
def test_l2_company_with_trailing_digits_matches_tenant():
    assert selected_apply._ats_tenant_owned("https://level3.keka.com/careers/jobdetails/1", "Level3", career_resolve) is True


# ------------------------------------------------------------------ L3: large ATS JSON & recaptcha/api script
def test_l3_safe_fetch_json_allows_large_greenhouse_payload(monkeypatch):
    payload = json.dumps({"jobs": [{"id": 1, "title": "DevOps", "content": "x" * (2 * 1024 * 1024 + 50000)}]}).encode("utf-8")

    class FakeResp:
        status_code = 200
        headers = {}
        encoding = "utf-8"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def iter_content(self, chunk_size=65536):
            for idx in range(0, len(payload), chunk_size):
                yield payload[idx:idx + chunk_size]

    monkeypatch.setattr(cpf, "validate_public_url", lambda url: ("93.184.216.34", ""))
    monkeypatch.setattr(career_scan._DirectSession, "get", lambda session, url, **kw: FakeResp())
    ok, data, status, err = cpf.safe_fetch_json("https://boards-api.greenhouse.io/v1/boards/big/jobs?content=true")
    assert ok is True and status == 200 and err == "" and len(data["jobs"]) == 1


def test_l3_recaptcha_script_tag_alone_not_blocked():
    html = '<html><head><script src="https://www.google.com/recaptcha/api.js"></script></head><body><h1>Careers</h1></body></html>'
    assert cpf.detect_page_blocker(200, html) == ""


# ------------------------------------------------------------------ L4: captcha crop excludes printed personal info on div review step
def test_l4_captcha_crop_excludes_printed_personal_info_in_div_step(browser, tmp_path):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        page = ctx.new_page()
        page.set_content("""<!doctype html><html><body>
          <div class="review-step" style="padding:16px;display:inline-block">
            <div style="background:#dc0000;padding:12px;margin-bottom:8px;color:#fff">
              <div>Name: Asha Test</div>
              <div>Email: asha@example.invalid</div>
              <div>Phone: +91 99999 88888</div>
            </div>
            <div style="background:#0064dc;padding:12px;display:inline-block">
              <label for="cap">Captcha *</label>
              <input id="cap" name="captcha" data-ajs="e1" type="text" required>
            </div>
          </div>
        </body></html>""")
        png, _sig = cab._capture_captcha_image(page, page, {"i": "e1"})
        assert png and png.startswith(b"\x89PNG")
        assert _has_rgb_near(png, (0, 100, 220)), "crop should include the captcha block"
        assert not _has_rgb_near(png, (220, 0, 0)), "crop must NOT cover printed name/email/phone"
    finally:
        ctx.close()


# ------------------------------------------------------------------ L5: parse_targets cap
def test_l5_parse_targets_is_capped():
    raw = [f"https://company{i}.example.com/careers" for i in range(100)]
    targets = cpf.parse_targets(raw)
    assert len(targets) < 100
    assert len(targets) == cpf.MAX_TARGETS_CAP


# ------------------------------------------------------------------ L6: shared option label across groups
def test_l6_per_option_saved_yes_not_shared_across_groups_with_same_label():
    F = {"qa": {form_qa.answer_key("Other"): "Yes"}}
    g1 = [
        {"kind": "checkbox", "label": "Alpha", "group": "Group One", "required": True, "checked": False},
        {"kind": "checkbox", "label": "Other", "group": "Group One", "required": True, "checked": False},
    ]
    g2 = [
        {"kind": "checkbox", "label": "Beta", "group": "Group Two", "required": True, "checked": False},
        {"kind": "checkbox", "label": "Other", "group": "Group Two", "required": True, "checked": False},
    ]
    plan = cad._with_group_saved_yes(F, g1 + g2)
    assert cad.decide(g1[1], plan, {"company": "Acme"})[0] == "unresolved"
    assert cad.decide(g2[1], plan, {"company": "Acme"})[0] == "unresolved"

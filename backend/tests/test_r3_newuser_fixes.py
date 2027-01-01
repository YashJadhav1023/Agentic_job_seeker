"""Round 3 new-user flow (NU-1..NU-11): a first-time user anywhere, in any profession, language and currency.
All people, companies and addresses are invented."""
from __future__ import annotations

import json
from email.message import EmailMessage
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

import api
import autopilot
import composer
import core
import email_scanner as es
import guided_questions as gq
import post_analyzer
import resume
import verify_mail
from master_profile_draft import reconcile

EXAMPLE = Path(__file__).resolve().parents[1] / "profile.example.yaml"
H = {"Authorization": "Bearer " + "t" * 40}
NURSE = "Registered Nurse"


def example() -> dict:
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


def legacy_sample() -> dict:
    """A profile seeded by the old example file, before it was blanked."""
    p = example()
    p["applicant"].update(name="Your Name", email="you@example.com", phone="+91XXXXXXXXXX", headline="DevOps & Cloud Engineer",
                          education={"degree": "B.Tech Computer Science", "university": "Your College"})
    p["experience"].update(current_company="Your Company", current_title="DevOps Engineer")
    return p


# ---------------------------------------------------------------- NU-1
def test_nu1_first_boot_profile_holds_no_sample_choice_about_him():
    p = example()
    assert p["search"]["keywords"] == [] and p["search"]["skills"] == [] and p["search"]["locations"] == []
    assert p["search"]["min_job_years"] is None and p["search"]["max_job_years"] is None
    assert p["hr_outreach"]["gmail_user"] == "" and p["hr_outreach"]["industries"] == []
    assert not any(p["applicant"][k] for k in ("name", "email", "phone", "headline", "experience_years", "work_authorization"))


# ---------------------------------------------------------------- NU-2
def _work_profile(country=""):
    p = example()
    p["applicant"]["location"]["country"] = country
    return p


def test_nu2_order_of_the_keys_does_not_change_what_is_saved():
    a = {"country": "Germany", "work_auth": "no", "sponsorship": "yes"}
    one, two = gq.preview(_work_profile(), a), gq.preview(_work_profile(), dict(reversed(list(a.items()))))
    assert one["master_prompt"] == two["master_prompt"] and one["review"] == two["review"]
    assert "Authorized to work in Germany: No" in one["master_prompt"]


def test_nu2_the_review_code_belongs_to_the_changes_shown():
    p = _work_profile("Germany")
    shown = gq.preview(p, {"work_auth": "yes"})["review"]
    assert shown == gq.preview(p, {"work_auth": True})["review"]  # the same change
    assert shown != gq.preview(p, {"work_auth": "no"})["review"]


# ---------------------------------------------------------------- NU-3
@pytest.mark.parametrize("line", ["Current salary: EUR 52000 gross per year", "Current salary: JPY 400000 per month",
                                  "Current CTC: CHF 45 per hour", "Current salary in Germany: EUR 4000 per month", "Currently employed: No"])
def test_nu3_pay_in_any_currency_and_period_completes_the_profile(line):
    p = {"applicant": {"master_prompt": line}, "compensation": {"notice_period_days": 30}}
    assert "compensation.current_ctc_inr" not in core.missing_profile_fields(p)


@pytest.mark.parametrize("line", ["", "Current salary: 52000", "Current salary: EUR 52000", "Expected salary: EUR 60000 per year",
                                  "Current salary: EUR 1 per year\nCurrent salary: EUR 2 per year"])
def test_nu3_pay_without_currency_period_or_agreement_is_still_missing(line):
    p = {"applicant": {"master_prompt": line}, "compensation": {"notice_period_days": 30}}
    assert "compensation.current_ctc_inr" in core.missing_profile_fields(p)


# ---------------------------------------------------------------- NU-4
@pytest.fixture
def client(tmp_path, monkeypatch):
    p = tmp_path / "profile.yaml"
    p.write_text(EXAMPLE.read_text(encoding="utf-8").replace("/app/data/resume.pdf", (tmp_path / "data" / "resume.pdf").as_posix()),
                 encoding="utf-8")
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setenv("JOBHUB_PROFILE", str(p))
    monkeypatch.setattr(core, "PROFILE_PATH", p)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    return TestClient(api.create_app())


@pytest.mark.parametrize("char", ["\u770b", "\U00020BB7"])
def test_nu4_a_full_master_prompt_in_any_script_can_be_saved(client, char):
    body = {"applicant": {"master_prompt": char * 24000}}
    for raw in (json.dumps(body), json.dumps(body, ensure_ascii=False)):  # escaped and plain JSON count the same
        r = client.patch("/api/v1/profile", headers={**H, "content-type": "application/json"}, content=raw.encode())
        assert r.status_code == 200, r.text
    whole = core.stored_profile()
    for raw in (json.dumps(whole), yaml.safe_dump(whole, allow_unicode=True)):
        r = client.put("/api/v1/profile", headers=H, content=raw.encode())
        assert r.status_code == 200, r.text


def test_nu4_an_oversized_profile_is_still_refused(client):
    assert client.patch("/api/v1/profile", headers=H, json={"x": "a" * api.MAX_PROFILE_BYTES}).status_code == 413
    assert client.put("/api/v1/profile", headers=H, content=b"x: " + b"a" * api.MAX_PROFILE_BYTES).status_code == 413


# ---------------------------------------------------------------- NU-5
def _pdf(*boxes) -> bytes:
    """boxes: (x, y, text, size), written in this order."""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, text, size in boxes:
        page.insert_text((x, y), text, fontsize=size)
    return doc.tobytes()


def _suggest(tmp_path, data) -> dict:
    path = tmp_path / "cv.pdf"
    path.write_bytes(data)
    composer._cache.clear()
    return resume.suggest_profile({"applicant": {"resume_path": str(path)}}, use_llm=False)


def test_nu5_two_columns_give_the_name_and_keep_it_out_of_the_skills(tmp_path):
    got = _suggest(tmp_path, _pdf((40, 60, "CONTACT", 11), (40, 80, "lea@example.org", 10), (40, 120, "SKILLS", 11),
                                  (40, 140, "CPR, ICU, BLS", 10), (40, 160, "Triage", 10),
                                  (300, 60, "Lea Weiss", 22), (300, 90, "Registered Nurse", 13), (300, 130, "EXPERIENCE", 11),
                                  (300, 150, "Ward nurse at Example Clinic", 10)))
    assert got["applicant"]["name"] == "Lea Weiss"
    assert got["search"]["skills"] == ["CPR", "ICU", "BLS", "Triage"]


@pytest.mark.parametrize("born", ["DOB: 1995-06-18", "Born 18-06-1995", "2019-2022"])
def test_nu5_a_date_is_no_phone_number(born):
    assert resume.find_phone(born) == ""
    assert resume.find_phone(born + "\nTel: +81 90 0000 0000") == "+819000000000"


def test_nu5_uppercase_skills_stay_and_a_heading_still_ends_the_list():
    assert resume.section_skills("SKILLS\nCPR, ICU, BLS\nTriage, Wound care\n") == ["CPR", "ICU", "BLS", "Triage", "Wound care"]
    assert resume.section_skills("SKILLS\nTERRAFORM\nKUBERNETES\nEDUCATION\nExample School") == ["TERRAFORM", "KUBERNETES"]
    assert resume.section_skills("Skills\nTriage, Wound care\nWORK HISTORY\nNurse") == ["Triage", "Wound care"]


# ---------------------------------------------------------------- NU-6
def test_nu6_a_short_resume_with_facts_updates_the_profile(client):
    data = _pdf((40, 60, "Lea Weiss", 14), (40, 80, "lea@example.org", 10))
    r = client.post("/api/v1/resume", headers=H, files={"file": ("cv.pdf", data, "application/pdf")}).json()
    assert r["resume"]["readable"] and r["profile_update"]["applied"]
    assert core.load_profile()["applicant"]["email"] == "lea@example.org"


def test_nu6_a_skipped_import_is_reported(client):
    r = client.post("/api/v1/resume", headers=H, files={"file": ("cv.pdf", _pdf((40, 60, "x", 10)), "application/pdf")}).json()
    assert r["profile_update"]["applied"] is False and r["profile_update"]["reason"]


# ---------------------------------------------------------------- NU-7
def test_nu7_import_replaces_legacy_samples_field_by_field():
    p = legacy_sample()
    resume.apply_suggestion(p, {"applicant": {"name": "Lea Weiss", "headline": "Ward nurse"}}, False)
    assert p["applicant"]["name"] == "Lea Weiss" and p["applicant"]["headline"] == "Ward nurse"


def test_nu7_onboarding_asks_what_only_the_sample_says():
    keys = {q["key"] for q in gq.questions(legacy_sample())["questions"]}
    assert {"name", "email", "phone", "title", "company", "degree", "university"} <= keys
    real = legacy_sample()
    real["experience"].update(current_company="Example Labs")  # then the title can be his own
    assert "title" not in {q["key"] for q in gq.questions(real)["questions"]}


# ---------------------------------------------------------------- NU-8
def test_nu8_draft_uses_his_currency_and_no_sample_values():
    p = legacy_sample()
    p["applicant"]["master_prompt"] = "Expected salary: EUR 60000 gross per year\nNotice period: 60 days"
    draft = es.build_ai_reply_draft(p, "Priya Example", "Details", "Please share your details", "ctc_inquiry")
    assert "EUR 60000 gross per year" in draft and "60 days" in draft and "Current CTC: To be confirmed" in draft
    assert "Your Name" not in draft and "XXXX" not in draft and "LPA" not in draft


def test_nu8_only_a_recipient_we_wrote_to_can_bounce():
    known = {"hr@acme.example"}
    assert es.extract_bounced_address("Undeliverable. From lea@example.org, cc boss@other.example", known) == ""
    assert es.extract_bounced_address("Final-Recipient: rfc822; lea@example.org\nhr@acme.example", known) == ""
    assert es.extract_bounced_address("Final-Recipient: rfc822; hr@acme.example", known) == "hr@acme.example"
    assert es.extract_bounced_address("Nobody at aahr@acme.example", known) == ""
    assert es.extract_bounced_address("Undeliverable mail, write to help@mail.example") == ""


def _mail(subject, sender="hr@acme.example"):
    msg = EmailMessage()
    msg["From"], msg["Subject"], msg["Message-ID"] = f"HR <{sender}>", subject, f"<{abs(hash(subject))}@acme.example>"
    msg["Date"] = "Mon, 01 Jan 2001 10:00:00 +0000"
    msg.set_content("<p>ignored html</p>", subtype="html")
    msg.make_alternative()
    msg.add_alternative("Your application is shortlisted for an interview.", subtype="plain")
    return msg


def test_nu8_a_reply_marks_its_own_job_reads_plain_text_and_trusts_the_mailbox_clock(monkeypatch):
    import alerts
    import time
    es._init_db()
    with core.db() as db:
        for i, title in enumerate(("Ward Nurse", "Night Nurse"), 1):
            db.execute("INSERT INTO jobs(id,url,title,contact,status) VALUES(?,?,?,?,'emailed')",
                       (i, f"https://jobs.example.com/{i}", title, "hr@acme.example"))
    queued = []
    monkeypatch.setattr(alerts, "queue", lambda *a, **kw: queued.append(a))
    msg = _mail("Re: Application for Night Nurse")
    msg.arrived = time.time()
    es._handle_message({}, "me@example.org", msg, {"hr@acme.example"}, {"replies_found": 0, "interviews": 0, "items": []})
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT status FROM jobs ORDER BY id")] == ["emailed", "replied"]
        assert db.execute("SELECT body FROM email_replies").fetchone()[0].strip() == "Your application is shortlisted for an interview."
    assert queued  # arrived today, whatever the sender's date says


# ---------------------------------------------------------------- NU-9
def _berlin():
    return {"search": {"locations": ["Berlin, Germany"]}}


@pytest.mark.parametrize("location", ["Berlin", "Berlin, DE", "Mitte, Berlin", "Germany", "Berlin, Deutschland",
                                      "Berlin, Berlin, Germany", "Berlin, Germany (Hybrid)"])
def test_nu9_the_same_place_written_another_way(location):
    assert autopilot.location_mismatch(_berlin(), {"location": location}) == ""


@pytest.mark.parametrize("location", ["Munich, Germany", "Berlin, NH, USA", "Berlin, NH", "France", "Potsdam"])
def test_nu9_another_place_stays_out(location):
    assert autopilot.location_mismatch(_berlin(), {"location": location})


def test_nu9_skills_of_the_master_prompt_count():
    p = {"applicant": {"master_prompt": "Skills: Triage, Wound care"}, "search": {}}
    assert {"Triage", "Wound care"} <= set(composer.skills_in("Triage and wound care on a ward", p))


def test_nu9_a_weak_overlap_skip_comes_back_when_his_skills_are_there(tmp_path, monkeypatch):
    p = {"applicant": {"master_prompt": "Skills: Triage, Wound care", "experience_years": 3},
         "search": {"keywords": [NURSE], "locations": [], "skills": []}}
    monkeypatch.setattr(composer, "resume_profile", lambda profile: {
        "text": "", "bullets": [], "skills": set(composer.skills_in("Triage, Wound care", profile))})
    with core.db() as db:
        db.execute("INSERT INTO jobs(id,url,title,company,description,status,reason) VALUES(1,?,?,?,?,'skip','weak skill overlap')",
                   ("https://jobs.example.com/n", NURSE, "Example Clinic", "Triage and wound care. " * 20))
    autopilot.score_new(p, autopilot.cfg(p))
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs").fetchone()[0] == "scored"


def test_nu9_resume_profile_counts_prompt_skills(monkeypatch):
    monkeypatch.setattr(composer, "resume_text", lambda path: "Lea Weiss")
    got = composer.resume_profile({"applicant": {"resume_path": "x.pdf", "master_prompt": "Skills: Triage, k8s"}})
    assert {"Triage", "Kubernetes"} <= got["skills"]


def test_nu9_post_rules_work_without_filters_and_in_german():
    p = {"applicant": {}, "search": {"keywords": [NURSE], "locations": ["Berlin, Germany"]}}
    text = "Wir suchen eine Registered Nurse in Berlin."
    assert post_analyzer.gate(text) == (True, "")
    assert post_analyzer.rules_verdict(p, text) == (True, "ok")
    assert post_analyzer.location_ok(p, text)
    assert not post_analyzer.gate("Ich suche eine neue Stelle in Berlin.")[0]


# ---------------------------------------------------------------- NU-10
def _draft(profile, existing="", brief=""):
    return reconcile({"master_prompt": "Nurse.", "missing_items": []}, profile, existing, brief, "", [])


def test_nu10_two_answers_to_one_fact_are_asked_not_verified():
    out = _draft({}, existing="Notice period: 60 days", brief="Notice period: 90 days")
    assert "Notice period:" not in out["master_prompt"]
    assert any("60 days" in x and "90 days" in x for x in out["missing_items"])
    assert "Notice period: 90 days" in _draft({}, brief="Notice period: 90 days")["master_prompt"]
    assert "Notice period: 30 days" in _draft({"compensation": {"notice_period_days": 30}}, brief="Notice period: 90 days")["master_prompt"]


def test_nu10_sample_values_are_never_verified():
    out = _draft(legacy_sample(), existing="Full name: Your Name")["master_prompt"]
    assert not any(x in out for x in ("Your Name", "Your Company", "Your College", "DevOps Engineer", "B.Tech"))


# ---------------------------------------------------------------- NU-11
@pytest.mark.parametrize("line", ["Tw\u00f3j kod weryfikacyjny: 482913", "\u8a8d\u8a3c\u30b3\u30fc\u30c9\u306f482913\u3067\u3059",
                                  "\u0631\u0645\u0632 \u0627\u0644\u062a\u062d\u0642\u0642: 482913", "\u60a8\u7684\u9a8c\u8bc1\u7801\uff1a482913",
                                  "\uc778\uc99d\ubc88\ud638 482913", "\u041a\u043e\u0434 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u0438\u044f: 482913",
                                  "Il tuo codice \u00e8 482913", "Je code is 482913, jouw kode"])
def test_nu11_codes_in_other_languages(line):
    assert verify_mail.extract("Acme", line, "careers.acme.com", "no-reply@acme.com")["code"] == "482913"


def test_nu11_sender_and_ambiguity_checks_stay_strict():
    text = "\u8a8d\u8a3c\u30b3\u30fc\u30c9\u306f482913\u3067\u3059"
    assert verify_mail.extract("x", text, "careers.acme.com", "no-reply@bank.example")["code"] is None
    assert verify_mail.extract("Acme", "kod: 111222 kod: 333444", "careers.acme.com", "a@acme.com")["code"] is None
    assert verify_mail.extract("Acme", "kod pocztowy: 482913", "careers.acme.com", "a@acme.com")["code"] is None


# ---------------------------------------------------------------- review of this change
def test_skill_groups_stay_inside_the_skills_section():
    assert resume.section_skills("Technical Skills\nLanguages:\nPython, Go\nCloud:\nAWS, Azure\nEDUCATION\nSchool") == ["Python", "Go", "AWS", "Azure"]


def test_a_word_in_a_sentence_labels_no_phone_number():
    assert resume.find_phone("+91 98765 43210\nGrew mobile app to 10 000 000 downloads") == "+919876543210"


def test_a_real_headline_stays_beside_a_real_employer():
    p = {"applicant": {"headline": "DevOps & Cloud Engineer"}, "experience": {"current_company": "Example Labs"}}
    assert resume.without_placeholders(p) == p


def test_answering_the_company_does_not_revive_the_sample_title():
    p = legacy_sample()
    out, _ = gq._changed(p, {"company": "Example Labs"})
    assert out["experience"]["current_title"] == "" and out["applicant"]["name"] == ""


def test_a_forwarded_bounce_names_the_address_we_wrote_to():
    body = "Your message to hr@acme.example couldn't be delivered.\nFinal-Recipient: rfc822; box@other.example"
    assert es.extract_bounced_address(body, {"hr@acme.example"}) == "hr@acme.example"


def test_nu8_the_seeded_pay_block_is_not_quoted_but_a_confirmed_zero_is():
    p = legacy_sample()
    p["compensation"].update(expected_ctc_inr=600000, min_ctc_inr=450000, current_ctc_inr=0, notice_period_days=30)
    draft = es.build_ai_reply_draft(p, "Priya Example", "Details", "Please share", "ctc_inquiry")
    assert all(f"{x}: To be confirmed" in draft for x in ("Current CTC", "Expected CTC", "Notice Period"))
    p["compensation"]["expected_ctc_inr"] = 700000  # he has set his pay: the numbers are his
    draft = es.build_ai_reply_draft(p, "Priya Example", "Details", "Please share", "ctc_inquiry")
    assert "Current CTC: INR 0" in draft and "7.0 LPA" in draft and "30 days" in draft

import pymupdf
import pytest

import resume_ats
from test_api import H, client, tmp_profile


def pdf(*pages):
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text)
        return doc.tobytes()


def test_multpage_case_insensitive_keywords_and_gaps():
    out = resume_ats.analyze(pdf("Python JavaScript", "Terraform and C++"), ["python", "Java", "Terraform", "C++"])
    assert out["pages"] == 2
    assert out["readable"]
    assert out["matched_keywords"] == ["python", "Terraform", "C++"]
    assert out["missing_keywords"] == ["Java"]
    assert out["keyword_coverage_pct"] == 75


def test_image_only_pdf_has_no_numeric_match():
    out = resume_ats.analyze(pdf(""), ["Python"])
    assert not out["readable"]
    assert out["keyword_coverage_pct"] is None


def test_saved_and_temporary_upload_are_read_only(client, tmp_profile, tmp_path):
    saved = pdf("Python", "Docker")
    (tmp_path / "data" / "resume.pdf").write_bytes(saved)
    profile_before = tmp_profile.read_bytes()
    out = client.post("/api/v1/resume/ats", headers=H, data={"keywords": "python, docker"})
    assert out.status_code == 200, out.text
    assert out.json()["source"] == "saved"
    assert out.json()["keyword_coverage_pct"] == 100
    out = client.post("/api/v1/resume/ats", headers=H, data={"keywords": "AWS, Python"},
                      files={"file": ("other.pdf", pdf("AWS"), "application/pdf")})
    assert out.status_code == 200, out.text
    assert out.json()["source"] == "upload"
    assert out.json()["keyword_coverage_pct"] == 50
    assert (tmp_path / "data" / "resume.pdf").read_bytes() == saved
    assert tmp_profile.read_bytes() == profile_before


def test_invalid_pdf_missing_keywords_and_auth(client, tmp_profile):
    assert client.post("/api/v1/resume/ats", data={"keywords": "Python"}).status_code == 401
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": " , "}).status_code == 422
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"}).status_code == 422
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"},
                       files={"file": ("broken.pdf", b"%PDF-1.4 invalid", "application/pdf")}).status_code == 422


def test_aliases_dedupe_and_single_letter_ignored():
    out = resume_ats.analyze(pdf("Kubernetes Amazon Web Services GCP JavaScript Google"),
                             ["K8s", "KUBERNETES", "kubernetes", "AWS", "Google Cloud Platform", "a", "Java", "Go"])
    assert out["matched_keywords"] == ["K8s", "AWS", "Google Cloud Platform"]
    assert out["missing_keywords"] == ["Java", "Go"]
    assert out["keyword_coverage_pct"] == 60


def test_invalid_keywords_not_truncated(client, tmp_profile):
    # Keywords are now optional, so a single ignored letter returns 200 with no keyword score.
    r_opt = client.post("/api/v1/resume/ats", headers=H, data={"keywords": "a"},
                        files={"file": ("cv.pdf", pdf("Python"), "application/pdf")})
    assert r_opt.status_code == 200
    assert r_opt.json()["keyword_coverage_pct"] is None
    for keywords in ("a" * 300, "Python " + "a" * 300):
        r = client.post("/api/v1/resume/ats", headers=H, data={"keywords": keywords},
                        files={"file": ("cv.pdf", pdf("Python"), "application/pdf")})
        assert r.status_code == 422
    with pytest.raises(ValueError):
        resume_ats.parse_keywords(["a" * 300])


def test_invalid_replacement_preserves_bytes_metadata_history(client, tmp_profile, tmp_path, monkeypatch):
    import core
    import server
    from unittest.mock import Mock
    sync = Mock()
    update = Mock()
    monkeypatch.setattr(server, "sync_resume", sync)
    monkeypatch.setattr(server, "resume_to_profile", update)
    saved = pdf("Original resume")
    r = client.post("/api/v1/resume?update_profile=false", headers=H,
                    files={"file": ("original.pdf", saved, "application/pdf")})
    assert r.status_code == 200
    meta = core.kv_get("resume:meta")
    history = {f.name: f.read_bytes() for f in (tmp_path / "data/resumes").glob("*.pdf")}
    with pymupdf.open() as doc:
        doc.new_page()
        encrypted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    for bad in (b"%PDF-1.4 invalid", encrypted, saved[:len(saved)//2]):
        r = client.post("/api/v1/resume?sync_naukri=true", headers=H,
                        files={"file": ("bad.pdf", bad, "application/pdf")})
        assert r.status_code == 422, r.text
        assert (tmp_path / "data" / "resume.pdf").read_bytes() == saved
        assert core.kv_get("resume:meta") == meta
        assert {f.name: f.read_bytes() for f in (tmp_path / "data/resumes").glob("*.pdf")} == history
    sync.assert_not_called()
    update.assert_not_called()


def test_valid_blank_pdf_can_be_saved_but_not_scored(client, tmp_profile):
    r = client.post("/api/v1/resume?update_profile=false", headers=H,
                    files={"file": ("scan.pdf", pdf(""), "application/pdf")})
    assert r.status_code == 200
    assert not r.json()["resume"]["readable"]
    assert client.post("/api/v1/resume/ats", headers=H, data={"keywords": "Python"}).json()["keyword_coverage_pct"] is None


def _multiline_pdf(lines: list[str], extra_cols: list[tuple[int, int, str]] | None = None) -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page()
        y = 48
        for line in lines:
            page.insert_text((48, y), line, fontsize=9)
            y += 13
            if y > 780:
                page = doc.new_page()
                y = 48
        if extra_cols:
            for x, cy, text in extra_cols:
                page.insert_text((x, cy), text, fontsize=9)
        return doc.tobytes()


STRONG_RESUME_LINES = [
    "Sample Candidate",
    "sample.candidate@example.com | +1 555 010 9999 | linkedin.com/in/sample-cand | github.com/sample-cand",
    "SUMMARY",
    "Cloud and DevOps Engineer with hands-on experience automating cloud platforms, CI/CD pipelines,",
    "and container orchestration across AWS and Azure environments to improve reliability and speed.",
    "EXPERIENCE",
    "DevOps Engineer - Example Cloud Corp | Jan 2022 - Present",
    "- Automated deployment pipelines using GitHub Actions and Docker, cutting release time by 45%.",
    "- Managed Kubernetes clusters hosting 40+ microservices and maintained 99.95% uptime SLA.",
    "- Provisioned AWS VPC, EKS, RDS, and IAM stacks with Terraform and Ansible across 3 regions.",
    "- Built Prometheus and Grafana dashboards with alerting rules, reducing MTTR by 35%.",
    "Cloud Support Engineer - Example Tech Ltd | Jun 2019 - Dec 2021",
    "- Resolved 120+ monthly Linux and networking incidents while improving first-response time by 28%.",
    "- Scripted Python and Bash backup verification checks that saved 12 hours of manual work weekly.",
    "- Configured CI/CD builds in Jenkins and Nginx reverse proxies for 15 internal web applications.",
    "TECHNICAL SKILLS",
    "AWS, Azure, Kubernetes, Docker, Terraform, Ansible, Helm, Jenkins, GitHub Actions, CI/CD,",
    "Linux, Python, Bash, Prometheus, Grafana, Nginx, Git, PostgreSQL, Redis, Networking, SRE",
    "EDUCATION",
    "Bachelor of Technology in Computer Science | Example University | 2015 - 2019",
    "Additional coursework in operating systems, distributed computing, databases, and computer networks.",
    "Completed capstone project automating container log collection and latency anomaly detection with Python.",
    "CERTIFICATIONS",
    "Certified Kubernetes Administrator practice labs and cloud security fundamentals workshop attendee.",
    "Published internal runbooks covering incident triage, rollback drills, database failover, DNS checks,",
    "TLS certificate renewal, cost optimization reviews, and infrastructure drift detection procedures.",
    "Collaborated with backend and QA engineering teams on blue-green deployments and load testing cycles.",
    "Documented observability SLO targets, error budgets, and post-incident action items every sprint.",
]


def _word_present(term: str, text: str) -> bool:
    import re
    norm = " ".join(text.casefold().split())
    t = " ".join(term.casefold().split())
    return bool(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", norm))


def test_whole_resume_score_strong_vs_weak_without_keywords():
    strong_text = "\n".join(STRONG_RESUME_LINES)
    strong = resume_ats.analyze(_multiline_pdf(STRONG_RESUME_LINES), [])
    assert strong["score"] >= 85, strong
    assert strong["keyword_coverage_pct"] is None
    assert sum(item["max"] for item in strong["breakdown"]) == 100
    assert sum(item["points"] for item in strong["breakdown"]) == strong["score"]
    for item in strong["breakdown"]:
        assert {"part", "points", "max", "reason"} <= set(item)
        assert 0 <= item["points"] <= item["max"]
        assert isinstance(item["reason"], str) and item["reason"].strip()
    assert len(strong["fixes"]) <= 5
    assert 3 <= len(strong["roles"]) <= 6, strong["roles"]
    for role in strong["roles"]:
        assert role["title"] and role["why"] and role["evidence"]
        assert all(_word_present(w, strong_text) for w in role["evidence"]), role

    # Owner's bug: typing "devops" gave "100% keyword match" with no whole-resume score.
    weak = resume_ats.analyze(pdf("devops"), ["devops"])
    assert weak["keyword_coverage_pct"] == 100
    assert weak["score"] < 60, weak
    assert len(weak["fixes"]) >= 3 and len(weak["fixes"]) <= 5


def test_unreadable_pdf_scores_zero_with_no_roles():
    out = resume_ats.analyze(pdf(""), [])
    assert not out["readable"]
    assert out["score"] == 0
    assert out["roles"] == []
    assert sum(item["max"] for item in out["breakdown"]) == 100
    assert sum(item["points"] for item in out["breakdown"]) == 0
    assert out["fixes"] and "text" in out["fixes"][0].lower()


def test_keywords_included_in_score_and_sum_to_100():
    with_all = resume_ats.analyze(_multiline_pdf(STRONG_RESUME_LINES), ["Kubernetes", "Terraform"])
    with_miss = resume_ats.analyze(_multiline_pdf(STRONG_RESUME_LINES), ["Kubernetes", "Snowflake", "COBOL"])
    assert sum(item["max"] for item in with_all["breakdown"]) == 100
    assert sum(item["points"] for item in with_all["breakdown"]) == with_all["score"]
    kw_all = next(i for i in with_all["breakdown"] if i.get("key") == "keywords")
    kw_miss = next(i for i in with_miss["breakdown"] if i.get("key") == "keywords")
    assert kw_all["max"] == 20 and kw_all["points"] == 20
    assert kw_miss["points"] < kw_all["points"]
    assert with_miss["score"] < with_all["score"]


def test_weak_bullets_and_multicolumn_layout_detected():
    lines = [
        "Candidate Name",
        "c@example.com",
        "EXPERIENCE",
        "Engineer 2021 - 2023",
        "- Responsible for server updates.",
        "- Worked on deployments.",
        "- Helped with testing.",
    ]
    extra = [
        (320, 48, "SIDEBAR INFO"),
        (320, 61, "Skills column"),
        (320, 74, "Extra item"),
        (320, 87, "Another row"),
        (320, 100, "More details"),
    ]
    out = resume_ats.analyze(_multiline_pdf(lines, extra_cols=extra), [])
    parts = {i.get("key"): i for i in out["breakdown"]}
    assert parts["action_verbs"]["points"] < parts["action_verbs"]["max"]
    assert "weak" in parts["action_verbs"]["reason"].lower() or "responsible" in parts["action_verbs"]["reason"].lower()
    assert parts["layout"]["points"] < parts["layout"]["max"]
    assert "column" in parts["layout"]["reason"].lower() or "table" in parts["layout"]["reason"].lower()


def test_ollama_refines_roles_and_never_calls_groq(monkeypatch):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received = []
    groq_hits = []

    class FakeOllama(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode())
            received.append((self.path, body))
            reply = {
                "roles": [
                    {
                        "title": "Platform Engineer",
                        "why": "Matches Kubernetes, Terraform, and Docker in your resume.",
                        "evidence": ["Kubernetes", "Terraform", "Docker"],
                    },
                    {
                        "title": "Site Reliability Engineer",
                        "why": "Matches Prometheus, Grafana, and SLA in your resume.",
                        "evidence": ["Prometheus", "Grafana", "SLA"],
                    },
                    {
                        "title": "AWS Cloud Engineer",
                        "why": "Matches AWS, VPC, and EKS in your resume.",
                        "evidence": ["AWS", "VPC", "EKS"],
                    },
                    {
                        "title": "Quantum Architect",
                        "why": "Matches Quantum Computing in your resume.",
                        "evidence": ["Quantum Computing"],
                    },
                    {
                        "title": "Data Platform Engineer",
                        "why": "Uses Snowflake and Kafka with Python pipelines.",
                        "evidence": ["Python"],
                    },
                ]
            }
            data = json.dumps({"message": {"content": json.dumps(reply)}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    class FakeGroq(BaseHTTPRequestHandler):
        def do_POST(self):
            groq_hits.append(self.path)
            self.send_response(500)
            self.end_headers()

        def log_message(self, *args):
            pass

    ollama_srv = HTTPServer(("127.0.0.1", 0), FakeOllama)
    groq_srv = HTTPServer(("127.0.0.1", 0), FakeGroq)
    t1 = threading.Thread(target=ollama_srv.serve_forever, daemon=True)
    t2 = threading.Thread(target=groq_srv.serve_forever, daemon=True)
    t1.start()
    t2.start()
    try:
        ollama_url = f"http://127.0.0.1:{ollama_srv.server_port}"
        groq_url = f"http://127.0.0.1:{groq_srv.server_port}"
        monkeypatch.setenv("JOBHUB_OLLAMA_URL", ollama_url)
        monkeypatch.setenv("JOBHUB_ATS_MODEL", "qwen2.5:0.5b-test")
        profile = {
            "llm": {
                "provider": "openai",
                "base_url": groq_url,
                "model": "openai/gpt-oss-120b",
                "fallback_provider": "none",
            }
        }
        out = resume_ats.analyze(_multiline_pdf(STRONG_RESUME_LINES), [], profile=profile, use_llm=True)
        assert groq_hits == []
        assert len(received) == 1
        assert received[0][0] == "/api/chat"
        assert received[0][1]["model"] == "qwen2.5:0.5b-test"
        assert received[0][1]["format"] == "json"
        assert out["roles_source"] == "ollama"
        titles = [r["title"] for r in out["roles"]]
        assert titles == ["Platform Engineer", "Site Reliability Engineer", "AWS Cloud Engineer"], out["roles"]
    finally:
        ollama_srv.shutdown()
        groq_srv.shutdown()


def test_ollama_failure_falls_back_to_rules(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class BadOllama(BaseHTTPRequestHandler):
        def do_POST(self):
            data = b'{"message":{"content":"not json at all"}}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), BadOllama)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setenv("JOBHUB_OLLAMA_URL", f"http://127.0.0.1:{srv.server_port}")
        out = resume_ats.analyze(_multiline_pdf(STRONG_RESUME_LINES), [], profile={}, use_llm=True)
        assert out["roles_source"] == "rules"
        assert 3 <= len(out["roles"]) <= 6
    finally:
        srv.shutdown()


def test_api_keywords_optional_and_full_report(client, tmp_profile, tmp_path, monkeypatch):
    import socket
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    dead_port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("JOBHUB_OLLAMA_URL", f"http://127.0.0.1:{dead_port}")
    saved = _multiline_pdf(STRONG_RESUME_LINES)
    (tmp_path / "data" / "resume.pdf").write_bytes(saved)

    r1 = client.post("/api/v1/resume/ats", headers=H)
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["source"] == "saved"
    assert body["score"] >= 85
    assert body["keyword_coverage_pct"] is None
    assert sum(i["max"] for i in body["breakdown"]) == 100
    assert 3 <= len(body["roles"]) <= 6
    assert body["roles_source"] == "rules"

    r2 = client.post("/api/v1/resume/ats", headers=H, data={"keywords": " , "},
                     files={"file": ("cv.pdf", saved, "application/pdf")})
    assert r2.status_code == 200, r2.text
    assert r2.json()["source"] == "upload"
    assert r2.json()["keyword_coverage_pct"] is None

"""Career-page scan with Firecrawl mocked: finds the careers page, keeps relevant titles, saves external jobs."""
import json
import pytest

import career_scan
import core


@pytest.fixture
def profile():
    return {"search": {"title_include": "devops|cloud|sre", "title_exclude": "senior|lead|manager"}}


def _fake_post(path, body, timeout=90):
    if path == "/map":
        return {"links": [{"url": "https://acme.com/about"}, {"url": "https://acme.com/company/careers/team"},
                          {"url": "https://acme.com/careers"}]}
    return {"data": {"json": {"jobs": [
        {"title": "DevOps Engineer", "location": "Pune", "url": "/careers/devops-1", "description": "Kubernetes, AWS"},
        {"title": "Senior DevOps Engineer", "url": "/careers/devops-2"},
        {"title": "Account Executive", "url": "/careers/ae-1"},
        {"title": "Cloud Engineer", "url": "https://acme.com/careers/cloud-1"}]}}}


def _fake_direct(url, timeout=25):
    """Mock _fetch_direct: homepage links to /careers, /careers lists the open jobs."""
    if url.rstrip("/") == "https://acme.com":
        return (
            "[About](https://acme.com/about) [Team](https://acme.com/company/careers/team) [Careers](https://acme.com/careers)",
            ["https://acme.com/about", "https://acme.com/company/careers/team", "https://acme.com/careers"],
        )
    if "acme.com/careers" in url:
        return (
            """[DevOps Engineer](https://acme.com/careers/devops-1)
[Senior DevOps Engineer](https://acme.com/careers/devops-2)
[Account Executive](https://acme.com/careers/ae-1)
[Cloud Engineer](https://acme.com/careers/cloud-1)""",
            ["https://acme.com/careers/devops-1", "https://acme.com/careers/devops-2",
             "https://acme.com/careers/ae-1", "https://acme.com/careers/cloud-1"],
        )
    return "", []


@pytest.fixture(autouse=True)
def monkeypatch_env(monkeypatch, tmp_path):
    for v in ("JOBHUB_FIRECRAWL_API_KEY", "FIRECRAWL_API_KEY", "JOBHUB_JINA_API_KEY",
              "JINA_API_KEY", "JOBHUB_LLM_API_KEY", "GROQ_API_KEY", "LLM_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")


def test_finds_shortest_careers_url(monkeypatch):
    monkeypatch.setattr(career_scan, "_post", _fake_post)
    assert career_scan.find_career_url("acme.com") == "https://acme.com/careers"


def test_scan_saves_only_relevant_external_jobs(monkeypatch, profile):
    monkeypatch.setattr(career_scan, "_post", _fake_post)
    assert career_scan.scan_company(profile, "acme.com") == 2
    with core.db() as c:
        rows = c.execute("SELECT title, url, source, apply_type, company_site FROM jobs ORDER BY title").fetchall()
    assert [(r["title"], r["url"]) for r in rows] == [
        ("Cloud Engineer", "https://acme.com/careers/cloud-1"),
        ("DevOps Engineer", "https://acme.com/careers/devops-1")]
    assert {r["source"] for r in rows} == {"career"} and {r["apply_type"] for r in rows} == {"external"}
    assert career_scan.scan_company(profile, "acme.com") == 0  # same jobs are not saved twice


def test_run_succeeds_via_direct_open_source(monkeypatch, monkeypatch_env):
    """Run career_scan with zero Firecrawl/Jina keys: should use direct mode and succeed."""
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda *a, **k: {})
    out = career_scan.run({"companies": ["acme.com"]})
    assert "error" not in out, f"Expected no error, got: {out}"
    assert out["scanned"] == 1


def test_find_career_url_via_direct(monkeypatch, monkeypatch_env):
    """find_career_url should work in direct mode with mocked _fetch_direct."""
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    result = career_scan.find_career_url("acme.com")
    assert result == "https://acme.com/careers"


def test_keyless_autopilot_discovers_career_pages(monkeypatch, profile):
    import autopilot

    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(autopilot, "score_new", lambda *a: {})
    monkeypatch.setattr(autopilot, "sync_existing_job_contacts", lambda: 0)
    monkeypatch.setattr(career_scan, "default_companies", lambda limit: ["acme.com"])
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda *a, **k: {})
    result = autopilot.run({"dry_run": True, "platforms": ["career"], "apply": False,
                            "form": False, "email": False, "careerops": False})
    assert result["career"] == {"scanned": 1, "saved": 2, "failed": 0}


def test_extract_jobs_via_direct(monkeypatch, monkeypatch_env, profile):
    """extract_jobs should work in direct mode with mocked _fetch_direct + llm.chat_json."""
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan, "scanner_provider", lambda: "direct")
    # Mock llm.chat_json to return structured jobs
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda prompt, *a, **k: {
        "jobs": [{"title": "DevOps Engineer", "location": "Pune", "url": "/careers/devops-1",
                  "description": "Kubernetes, AWS"}]
    })
    jobs = career_scan.extract_jobs("https://acme.com/careers")
    assert len(jobs) == 1
    assert jobs[0]["title"] == "DevOps Engineer"


def test_run_falls_back_when_credits_run_out(monkeypatch, profile):
    monkeypatch.setenv("JOBHUB_FIRECRAWL_API_KEY", "fc-test")
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda *a, **k: {})

    def broke(path, body, timeout=90):
        raise career_scan.OutOfCredits("Firecrawl credits exhausted")

    monkeypatch.setattr(career_scan, "_post", broke)
    import career_scrapy
    monkeypatch.setattr(career_scrapy, "is_available", lambda: False)
    out = career_scan.run({"companies": ["acme.com"]})
    assert "error" not in out and "stopped" not in out
    assert out["scanned"] == 1 and out["saved"] == 2
    assert out["fallback_used"] is True
    assert any(ev["from"] == "firecrawl" and "exhausted" in ev["reason"] for ev in out["fallbacks"])


def test_tool_is_registered():
    import server
    assert "career_scan" in server.HANDLERS and "career_scan" in {t["name"] for t in server.tool_list()}
    json.dumps(server.tool_list())


def test_extract_jobs_caps_markdown_prompt_to_12000(monkeypatch):
    import llm
    seen = {}
    monkeypatch.setenv("JOBHUB_JINA_API_KEY", "jina_" + "a" * 32)
    monkeypatch.setattr(career_scan, "_get", lambda url, json_format=False: "X" * 30000)

    def fake_chat_json(prompt, *a, **k):
        seen["prompt"] = prompt
        return {"jobs": [{"title": "DevOps Engineer", "location": "Pune", "url": "https://acme.com/jobs/1", "description": ""}]}

    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    jobs = career_scan.extract_jobs("https://acme.com/careers")
    assert len(jobs) == 1
    data_part = seen["prompt"].split("DATA:\n", 1)[1]
    assert len(data_part) <= 12000


def test_jina_429_retries_without_6h_lockout(monkeypatch):
    import keys
    monkeypatch.setenv("JOBHUB_JINA_API_KEY", "jina_" + "a" * 32)
    monkeypatch.setattr(career_scan.time, "sleep", lambda s: None)

    class Resp:
        def __init__(self, status_code, text="", headers=None):
            self.status_code, self.text, self.headers = status_code, text, headers or {}
        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    seq = [Resp(429, "Too Many Requests", {"Retry-After": "0"}), Resp(200, "markdown content")]
    monkeypatch.setattr(career_scan.requests, "get", lambda *a, **k: seq.pop(0))
    assert career_scan._get("https://acme.com/careers") == "markdown content"
    assert keys.failed("jina") == ""


def test_jina_429_with_http_date_still_retries(monkeypatch):
    import keys
    monkeypatch.setenv("JOBHUB_JINA_API_KEY", "jina_" + "a" * 32)
    delays = []
    monkeypatch.setattr(career_scan.time, "sleep", delays.append)
    responses = [DirectResponse(429, headers={"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}),
                 DirectResponse(200)]
    responses[0].text = "Too Many Requests"
    responses[1].text = "markdown content"
    responses[1].raise_for_status = lambda: None
    monkeypatch.setattr(career_scan.requests, "get", lambda *a, **k: responses.pop(0))
    assert career_scan._get("https://acme.com/careers") == "markdown content"
    assert delays == [3]
    assert keys.failed("jina") == ""


def test_jina_lookalike_host_is_not_used_as_reader_endpoint(monkeypatch):
    monkeypatch.setenv("JOBHUB_JINA_API_KEY", "jina_" + "a" * 32)
    seen = []

    def get(url, **kwargs):
        seen.append(url)
        response = DirectResponse()
        response.text = "markdown"
        response.raise_for_status = lambda: None
        return response

    monkeypatch.setattr(career_scan.requests, "get", get)
    assert career_scan._get("https://r.jina.ai.evil.example") == "markdown"
    assert seen == ["https://r.jina.ai/https://r.jina.ai.evil.example"]


class DirectResponse:
    def __init__(self, status=200, html=b"", headers=None):
        self.status_code = status
        self.html = html
        self.headers = headers or {}
        self.encoding = "utf-8"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def iter_content(self, chunk_size):
        for pos in range(0, len(self.html), chunk_size):
            yield self.html[pos:pos + chunk_size]


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/jobs",
    "http://169.254.169.254/jobs",
    "http://[::1]/jobs",
    "http://[::ffff:127.0.0.1]/jobs",
    "http://internal.example/jobs",
    "https://user:password@acme.com/jobs",
    "https://@acme.com/jobs",
    "file:///etc/passwd",
])
def test_direct_rejects_unsafe_url_before_fetch(monkeypatch, url):
    def resolve(host, port, **kwargs):
        ip = "10.0.0.7" if host == "internal.example" else host
        return [(None, None, None, "", (ip, port))]

    monkeypatch.setattr(career_scan.socket, "getaddrinfo", resolve)
    calls = []
    monkeypatch.setattr(career_scan._DirectSession, "get", lambda *a, **k: calls.append((a, k)))
    assert career_scan._fetch_direct(url) == ("", [])
    assert not calls


def test_direct_rejects_mixed_public_private_dns_results(monkeypatch):
    monkeypatch.setattr(career_scan.socket, "getaddrinfo", lambda *a, **k: [
        (None, None, None, "", ("93.184.216.34", 443)),
        (None, None, None, "", ("172.16.0.5", 443)),
    ])
    calls = []
    monkeypatch.setattr(career_scan._DirectSession, "get", lambda *a, **k: calls.append((a, k)))
    assert career_scan._fetch_direct("https://acme.com/jobs") == ("", [])
    assert not calls


@pytest.mark.parametrize("scheme, port", [("http", 80), ("https", 443)])
def test_direct_socket_uses_validated_ip_even_if_dns_changes(monkeypatch, scheme, port):
    import socket
    from urllib3.connectionpool import HTTPConnectionPool

    queries, connections, requests_seen = [], [], []
    original_request = HTTPConnectionPool._make_request

    def resolve(host, port, *args, **kwargs):
        ip = host
        if host == "acme.com":
            ip = "127.0.0.1" if queries else "93.184.216.34"
            queries.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    def observe(pool, conn, *args, **kwargs):
        requests_seen.append((kwargs["headers"].get("Host"), conn))
        return original_request(pool, conn, *args, **kwargs)

    def connect(sock, address):
        connections.append(address)
        raise OSError("stop before network I/O")

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(HTTPConnectionPool, "_make_request", observe)
    assert career_scan._fetch_direct(f"{scheme}://acme.com/jobs") == ("", [])
    assert connections == [("93.184.216.34", port)]
    assert queries == ["acme.com"]
    (host, conn), = requests_seen
    assert host == "acme.com"
    if scheme == "https":
        assert conn.server_hostname == conn.assert_hostname == "acme.com"
        assert conn.cert_reqs == "CERT_REQUIRED"


def test_direct_checks_every_redirect_before_fetch(monkeypatch):
    def resolve(host, port, **kwargs):
        ip = "169.254.169.254" if host == "metadata.example" else "93.184.216.34"
        return [(None, None, None, "", (ip, port))]

    monkeypatch.setattr(career_scan.socket, "getaddrinfo", resolve)
    calls = []

    def get(session, url, **kwargs):
        assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
        assert not session.trust_env
        calls.append(url)
        return DirectResponse(302, headers={"Location": "http://metadata.example/latest"})

    monkeypatch.setattr(career_scan._DirectSession, "get", get)
    assert career_scan._fetch_direct("https://acme.com") == ("", [])
    assert calls == ["https://acme.com"]


def test_direct_stops_before_following_a_redirect(monkeypatch):
    calls = []

    def redirect(session, url, **kwargs):
        calls.append(url)
        return DirectResponse(302, headers={"Location": "/careers"})

    monkeypatch.setattr(career_scan.autopilot, "stopped", lambda: bool(calls))
    monkeypatch.setattr(career_scan, "_resolve_public_ip", lambda url: "93.184.216.34")
    monkeypatch.setattr(career_scan._DirectSession, "get", redirect)
    assert career_scan._fetch_direct("https://acme.com") == ("", [])
    assert calls == ["https://acme.com"]


def test_direct_relative_redirect_and_html_links(monkeypatch):
    monkeypatch.setattr(career_scan.socket, "getaddrinfo", lambda *a, **k: [
        (None, None, None, "", ("93.184.216.34", 443)),
    ])
    calls = []

    def get(session, url, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return DirectResponse(301, headers={"Location": "/company/"})
        return DirectResponse(html=b'<p>Join us</p><script>ignore me</script>'
                                   b'<a href="careers"><strong>Careers</strong> &amp; Jobs</a>'
                                   b'<a href="/careers">Find a role</a>')

    monkeypatch.setattr(career_scan._DirectSession, "get", get)
    markdown, links = career_scan._fetch_direct("https://acme.com")
    assert calls == ["https://acme.com", "https://acme.com/company/"]
    assert links == ["https://acme.com/company/careers", "https://acme.com/careers"]
    assert "[Careers & Jobs](https://acme.com/company/careers)" in markdown
    assert "<strong>" not in markdown and "ignore me" not in markdown


def test_direct_caps_redirects_and_response_body(monkeypatch):
    monkeypatch.setattr(career_scan.socket, "getaddrinfo", lambda *a, **k: [
        (None, None, None, "", ("93.184.216.34", 443)),
    ])
    calls = []

    def redirect(session, url, **kwargs):
        calls.append(url)
        return DirectResponse(302, headers={"Location": "/next"})

    monkeypatch.setattr(career_scan._DirectSession, "get", redirect)
    assert career_scan._fetch_direct("https://acme.com") == ("", [])
    assert len(calls) == 6

    monkeypatch.setattr(career_scan._DirectSession, "get", lambda *a, **k:
                        DirectResponse(html=b"x" * (career_scan.MAX_DIRECT_BYTES + 1)))
    assert career_scan._fetch_direct("https://acme.com") == ("", [])


def test_direct_redirect_body_is_not_preloaded_by_requests(monkeypatch):
    def resolve(host, port, **kwargs):
        ip = "169.254.169.254" if host == "metadata.example" else "93.184.216.34"
        return [(None, None, None, "", (ip, port))]

    class RedirectBody:
        def close(self):
            pass

        def release_conn(self):
            pass

        def read(self, *args, **kwargs):
            pytest.fail("Redirect body must not be downloaded")

        def stream(self, *args, **kwargs):
            pytest.fail("Redirect body must not be downloaded")

    calls = []

    def send(adapter, request, **kwargs):
        calls.append(request.url)
        assert not kwargs.get("proxies")  # no environment-controlled proxy resolution
        assert kwargs["stream"]
        response = career_scan.requests.Response()
        response.status_code = 302
        response.headers["Location"] = "http://metadata.example/latest"
        response.request = request
        response.url = request.url
        response.raw = RedirectBody()
        return response

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:8080")
    monkeypatch.setattr(career_scan.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(career_scan.requests.adapters.HTTPAdapter, "send", send)
    assert career_scan._fetch_direct("https://acme.com") == ("", [])
    assert calls == ["https://acme.com/"]


def test_direct_only_uses_target_host_and_clean_relative_path(monkeypatch):
    monkeypatch.setattr(career_scan, "scanner_provider", lambda: "direct")
    monkeypatch.setattr(career_scan, "_fetch_direct", lambda url: (
        "[Careers](/careers/open-roles)",
        ["https://elsewhere.example/jobs", "https://acme.com.evil.example/jobs",
         "http://127.0.0.1/jobs", "https://@acme.com/jobs"],
    ))
    assert career_scan.find_career_url("acme.com") == "https://acme.com/careers/open-roles"


def test_career_links_accept_employer_subdomain_but_reject_other_tenants():
    careers = "https://careers.acme.com/jobs"
    links = [careers, "https://acme.com.evil.org/jobs", "https://linkedin.com/jobs", "https://other.com/jobs"]
    assert career_scan._career_links("https://acme.com", links) == [careers]
    assert career_scan._career_links("https://acme.com", ["https://careers.acme.com/"]) == ["https://careers.acme.com/"]
    assert not career_scan._career_links("https://first.duckdns.org", ["https://second.duckdns.org/jobs"])
    assert not career_scan._career_links("https://first.github.io", ["https://careers.first.github.io/jobs"])


def test_direct_no_unverified_fallback_when_missing(monkeypatch):
    monkeypatch.setattr(career_scan, "scanner_provider", lambda: "direct")
    monkeypatch.setattr(career_scan, "_fetch_direct", lambda url: ("", []))
    assert career_scan.find_career_url("acme.com") == ""


def test_mocked_firecrawl_takes_precedence_over_jina(monkeypatch):
    monkeypatch.setenv("JOBHUB_JINA_API_KEY", "jina_" + "a" * 32)
    monkeypatch.setattr(career_scan, "_post", _fake_post)
    assert career_scan.scanner_provider() == "firecrawl"


def test_run_falls_back_during_jina_cooldown(monkeypatch, profile):
    monkeypatch.setenv("JOBHUB_JINA_API_KEY", "jina_" + "a" * 32)
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(career_scan.keys, "failed", lambda service: "Jina unavailable" if service == "jina" else "")
    monkeypatch.setattr(career_scan, "_get", lambda *a, **k: pytest.fail("Must not call Jina during cooldown"))
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda *a, **k: {})
    import career_scrapy
    monkeypatch.setattr(career_scrapy, "is_available", lambda: False)
    out = career_scan.run({"companies": ["acme.com"]})
    assert out["scanned"] == 1 and out["saved"] == 2
    assert out["provider_warnings"] == ["Jina unavailable"]


def test_extract_jobs_falls_back_from_firecrawl_to_scrapy_jsonld(monkeypatch):
    import career_scrapy
    monkeypatch.setenv("JOBHUB_FIRECRAWL_API_KEY", "fc-test")
    monkeypatch.setattr(career_scan, "_post", lambda *a, **k: (_ for _ in ()).throw(career_scan.OutOfCredits("no credits")))
    monkeypatch.setattr(career_scrapy, "is_available", lambda: True)
    monkeypatch.setattr(career_scrapy, "crawl_extract", lambda url: (
        "", [], [{"title": "DevOps Engineer", "location": "Remote", "url": "https://acme.com/jobs/1", "description": "AWS"}],
    ))
    events = []
    jobs = career_scan.extract_jobs("https://acme.com/careers", fallback_events=events)
    assert len(jobs) == 1 and jobs[0]["title"] == "DevOps Engineer"
    assert events and events[0]["from"] == "firecrawl"


def test_extract_jobs_drops_from_scrapy_to_direct_on_error(monkeypatch):
    import career_scrapy
    monkeypatch.setattr(career_scan, "scanner_provider", lambda: "scrapy")
    monkeypatch.setattr(career_scrapy, "is_available", lambda: True)
    monkeypatch.setattr(career_scrapy, "crawl_extract", lambda url: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda *a, **k: {})
    events = []
    jobs = career_scan.extract_jobs("https://acme.com/careers", fallback_events=events)
    assert len(jobs) >= 1
    assert any(ev["from"] == "scrapy" for ev in events)


def test_career_scrapy_jsonld_parsing_and_missing_package(monkeypatch):
    import career_scrapy
    html = (
        '<script type="application/ld+json">'
        '{"@context":"https://schema.org","@graph":[{"@type":"JobPosting","title":"SRE","url":"/jobs/sre",'
        '"jobLocation":{"address":{"addressLocality":"Pune","addressCountry":"IN"}},"description":"<p>K8s</p>"}]}'
        '</script>'
    )
    jobs = career_scrapy._extract_jsonld_jobs(html, "https://acme.com/careers")
    assert jobs == [{"title": "SRE", "location": "Pune, IN", "url": "https://acme.com/jobs/sre", "description": "K8s"}]
    monkeypatch.setattr(career_scrapy, "is_available", lambda: False)
    with pytest.raises(RuntimeError, match="not installed"):
        career_scrapy.crawl_find("https://acme.com")

def _obscura_chain(monkeypatch, scrapy_empty=True):
    import career_scrapy
    import obscura_client
    monkeypatch.setenv("JOBHUB_FIRECRAWL_API_KEY", "fc-test")
    monkeypatch.setattr(career_scan, "_post", lambda *a, **k: (_ for _ in ()).throw(career_scan.OutOfCredits("no credits")))
    monkeypatch.setattr(career_scrapy, "is_available", lambda: True)
    monkeypatch.setattr(career_scrapy, "crawl_extract", lambda url: ("", [], []))
    monkeypatch.setattr(obscura_client, "is_cli_available", lambda: True)
    return obscura_client


def test_no_keys_and_cooling_keys_use_available_local_providers_first(monkeypatch):
    import career_scrapy
    import obscura_client

    monkeypatch.setattr(career_scrapy, "is_available", lambda: True)
    monkeypatch.setattr(obscura_client, "is_cli_available", lambda: True)
    monkeypatch.setattr(career_scan.keys, "get", lambda service: "")
    assert career_scan.provider_chain("firecrawl") == ["scrapy", "obscura", "direct"]
    assert career_scan.scanner_provider() == "scrapy"
    monkeypatch.setattr(career_scan.keys, "get", lambda service: "fixture")
    monkeypatch.setattr(career_scan.keys, "failed", lambda service: "cooling" if service == "firecrawl" else "")
    assert career_scan.provider_chain("firecrawl") == ["jina", "scrapy", "obscura", "direct"]
    monkeypatch.setattr(career_scan.keys, "failed", lambda service: "cooling")
    assert career_scan.provider_chain() == ["scrapy", "obscura", "direct"]
    visited = []
    def find(provider, target):
        visited.append(provider)
        return target if provider == "obscura" else ""
    monkeypatch.setattr(career_scan, "_find_with_provider", find)
    assert career_scan.find_career_url("example.org")
    assert visited == ["scrapy", "obscura"]


def test_provider_chain_order_includes_obscura_before_direct(monkeypatch):
    _obscura_chain(monkeypatch)
    assert career_scan.provider_chain(None) == ["firecrawl", "scrapy", "obscura", "direct"]
    assert career_scan.provider_chain("firecrawl")[-3:] == ["scrapy", "obscura", "direct"]


def test_extract_jobs_firecrawl_exhausted_scrapy_empty_obscura_jsonld(monkeypatch):
    oc = _obscura_chain(monkeypatch)
    html = ('<html><script type="application/ld+json">{"@type":"JobPosting","title":"SRE Engineer",'
            '"url":"https://acme.com/jobs/9"}</script></html>')
    monkeypatch.setattr(oc, "fetch_rendered_html", lambda url, timeout=30: html)
    events = []
    jobs = career_scan.extract_jobs("https://acme.com/careers", fallback_events=events)
    assert [j["title"] for j in jobs] == ["SRE Engineer"]
    assert [e["from"] for e in events] == ["firecrawl"]


def test_extract_jobs_obscura_markdown_links(monkeypatch):
    oc = _obscura_chain(monkeypatch)
    monkeypatch.setattr(oc, "fetch_rendered_html", lambda url, timeout=30: (
        '<html><body><a href="/jobs/1">Cloud Engineer</a></body></html>'))
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda *a, **k: {})
    jobs = career_scan.extract_jobs("https://acme.com/careers")
    assert jobs and jobs[0]["url"] == "https://acme.com/jobs/1"


def test_extract_jobs_obscura_error_falls_back_to_direct(monkeypatch):
    oc = _obscura_chain(monkeypatch)
    monkeypatch.setattr(oc, "fetch_rendered_html", lambda url, timeout=30: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(career_scan, "_fetch_direct", _fake_direct)
    monkeypatch.setattr(career_scan.llm, "chat_json", lambda *a, **k: {})
    events = []
    jobs = career_scan.extract_jobs("https://acme.com/careers", fallback_events=events)
    assert len(jobs) >= 1
    assert any(e["from"] == "obscura" for e in events)


def test_find_career_url_obscura_then_direct(monkeypatch):
    oc = _obscura_chain(monkeypatch)
    import career_scrapy
    monkeypatch.setattr(career_scrapy, "crawl_find", lambda target, timeout=30: ("", []))
    monkeypatch.setattr(oc, "fetch_rendered_html", lambda url, timeout=30: (
        '<html><a href="https://acme.com/careers">Careers</a></html>'))
    assert career_scan.find_career_url("acme.com") == "https://acme.com/careers"

import json
from unittest.mock import Mock

import pytest

import hr_runner
from hr_runner import finder
import server_outreach
from server_tools_schema import REQUIRED, TOOLS


@pytest.fixture
def spawn(monkeypatch):
    monkeypatch.setattr(server_outreach.core, "load_profile", lambda: {
        "hr_outreach": {"cities": [{"city": "Oxford", "state": "Oxfordshire", "country": "UK"}],
                        "industries": ["IT services"], "company_sizes": ["51-200"]}})
    mocked = Mock(return_value={"run_id": "test", "note": "Queued"})
    monkeypatch.setattr(server_outreach.core, "spawn", mocked)
    return mocked


@pytest.mark.parametrize("args,location,parts,industry", [
    ({"country": " India "}, "India", ("", "", "India"), ""),
    ({"state": "Maharashtra"}, "Maharashtra", ("", "Maharashtra", ""), ""),
    ({"state": "Maharashtra", "country": "India", "industry": "All Industries"},
     "Maharashtra, India", ("", "Maharashtra", "India"), ""),
    ({"city": "Pune"}, "Pune, Maharashtra, India", ("Pune", "Maharashtra", "India"), ""),
    ({"city": "bangalore"}, "Bengaluru, Karnataka, India", ("Bengaluru", "Karnataka", "India"), ""),
    ({"city": "Oxford"}, "Oxford, Oxfordshire, UK", ("Oxford", "Oxfordshire", "UK"), ""),
    ({"city": "Oxford", "state": "Ohio", "country": "US", "industry": "  IT services  "},
     "Oxford, Ohio, US", ("Oxford", "Ohio", "US"), "IT services"),
    ({"city": "Solapur"}, "Solapur", ("Solapur", "", ""), ""),
])
def test_location_and_industry_forwarding(spawn, args, location, parts, industry):
    result = server_outreach.find_hr_emails(args)
    kind, argv, _, _, dry_run, params = spawn.call_args.args
    assert kind.startswith("hr-")
    assert dry_run is True
    assert json.loads(argv[-1]) == params
    assert tuple(params[k] for k in ("city", "state", "country")) == parts
    assert params["industry"] == industry
    assert params["roles"] == ["hr"] and params["verify"] is True
    assert params["sizes"] == ["51-200"]
    assert result["location"] == location
    assert result["industry"] == (industry or "All Industries")
    assert "Queued" in result["note"]


@pytest.mark.parametrize("args", [
    {}, {"city": "  "}, {"industry": "IT"}, {"country": 5},
    {"country": "---"}, {"city": "a" * 101}, {"country": "India", "limit": 0},
    {"country": "India", "limit": 101}, {"country": "India", "limit": True},
])
def test_invalid_input_does_not_start_run(spawn, args):
    assert "error" in server_outreach.find_hr_emails(args)
    spawn.assert_not_called()


def test_schema_allows_location_alternatives():
    assert "city" not in REQUIRED.get("find_hr_emails", [])
    props = TOOLS["find_hr_emails"][1]["properties"]
    assert {"city", "state", "country", "industry", "limit"} <= props.keys()


@pytest.mark.parametrize("industry,expected", [("", False), ("All Industries", False), ("IT services", True)])
def test_company_queries_include_every_location(industry, expected):
    search = Mock()
    search.text.return_value = []
    finder.discover_companies(search, industry, "India", "Maharashtra", "Pune", ["51-200"], 3, lambda _: None)
    queries = [c.args[0] for c in search.text.call_args_list]
    assert len(queries) == 5
    assert all(all(f'"{part}"' in q for part in ("Pune", "Maharashtra", "India")) for q in queries)
    assert all('""' not in q and "All Industries" not in q for q in queries)
    assert all(("IT services" in q) == expected for q in queries)
    if not expected:
        assert any("employers careers" in q for q in queries)


def test_candidate_count_bounded():
    search = Mock()
    search.text.side_effect = lambda q, **kw: [] if q.startswith("site:") else [
        {"href": f"https://company{i}.example", "title": f"Company {i}"} for i in range(30)]
    results = finder.discover_companies(search, "", "India", "", "", [], 2, lambda _: None)
    assert len(results) == 4


def test_blocked_smtp_remains_unknown_and_stops_attempts(monkeypatch):
    monkeypatch.setattr(finder, "_smtp_ok", None)
    monkeypatch.setattr(finder, "mx_host", lambda _: "mx.example")
    smtp = Mock(side_effect=OSError("connection blocked"))
    monkeypatch.setattr(finder.smtplib, "SMTP", smtp)
    email = "person@company.example"
    assert finder.smtp_check([email], "company.example") == {email: "unknown"}
    assert finder.smtp_check([email], "company.example") == {email: "unknown"}
    assert smtp.call_count == 1
    assert "unknown" in finder.smtp_status()


@pytest.mark.parametrize("responses,expected", [
    ([250], "catch-all"), ([450], "unknown"),
    ([550, 250], "valid"), ([550, 550], "invalid"), ([550, 450], "unknown"),
])
def test_smtp_outcomes(monkeypatch, responses, expected):
    monkeypatch.setattr(finder, "_smtp_ok", None)
    monkeypatch.setattr(finder, "mx_host", lambda _: "mx.example")
    server = Mock()
    server.helo.return_value = server.mail.return_value = (250, b"ok")
    server.rcpt.side_effect = [(code, b"response") for code in responses]
    monkeypatch.setattr(finder.smtplib, "SMTP", Mock(return_value=server))
    email = "person@company.example"
    assert finder.smtp_check([email], "company.example") == {email: expected}
    server.quit.assert_called_once()


@pytest.mark.parametrize("status,confidence", [("unknown", "low"), ("valid", "high"), ("invalid", None)])
def test_search_confidence_and_pattern(monkeypatch, status, confidence):
    domain = "company.example"
    monkeypatch.setattr(finder, "discover_companies", lambda *a: {
        domain: {"name": "Example", "domain": domain, "size": None}})
    monkeypatch.setattr(finder, "crawl_site", lambda *a: (
        [("https://company.example", "Example")],
        {"hr@company.example", "alice.smith@company.example"}, domain, "Example"))
    monkeypatch.setattr(finder, "extract_people", lambda *a: {
        "Alice Smith": "HR", "Jane Doe": "HR"})
    monkeypatch.setattr(finder, "search_people", lambda *a: ({}, {}))
    monkeypatch.setattr(finder, "mx_host", lambda *a: "mx.example")
    monkeypatch.setattr(finder, "_smtp_ok", False if status == "unknown" else True)
    monkeypatch.setattr(finder, "smtp_check", lambda emails, _: {e: status for e in emails})
    rows = []
    finder.run_search({"country": "India", "roles": ["hr"], "limit": 1},
                      rows.append, lambda _: None, lambda: False)
    assert len(rows) == 1 and rows[0]["industry"] == "All Industries"
    assert rows[0]["hr_emails"] == "hr@company.example"
    leads = {lead["name"]: lead for lead in rows[0]["leads"]}
    assert leads["Alice Smith"]["confidence"] == "high"
    if confidence is None:
        assert "Jane Doe" not in leads
    else:
        assert leads["Jane Doe"]["confidence"] == confidence
        assert leads["Jane Doe"]["email"] == "jane.doe@company.example"
        if status == "unknown":
            assert "unknown" in leads["Jane Doe"]["note"]


def test_runner_stores_location_and_deduplicates(monkeypatch, capsys):
    row = {"company": "Example", "domain": "company.example",
           "hr_emails": "hr@company.example",
           "leads": [{"kind": "hr", "email": "person@company.example", "confidence": "low"},
                     {"kind": "decision", "email": "ceo@company.example"}]}
    monkeypatch.setattr(finder, "run_search", lambda params, emit, log, stop: (emit(row), emit(row)))
    assert hr_runner.main({"country": "India", "state": "Maharashtra"}) == 2
    with hr_runner.core.db() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM hr_contacts ORDER BY email")]
    assert len(rows) == 2
    assert all(r["city"] == "Maharashtra, India" for r in rows)
    assert rows[0]["confidence"] == "high"
    assert "not verified" in rows[0]["note"]
    assert rows[1]["confidence"] == "low"
    assert "DONE new_contacts=2" in capsys.readouterr().out

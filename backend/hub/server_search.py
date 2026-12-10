"""job-hub tools: global / multi-board search, hiring posts, career scan inputs and the ai-job-search helpers.

Imported by server.py, which re-exports every name (server.<name>).
"""
import json, os, re

import core
import composer


AIJS = core.ROOT / "ai-job-search"
BUN = os.environ.get("JOBHUB_BUN") or str(core.ROOT / ".tools" / "node_modules" / ".bin" / "bun")
LI_CLI = ".agents/skills/linkedin-search/cli/src/cli.ts"
LOC_MAP = {"pune": "Pune, Maharashtra, India", "mumbai": "Mumbai, Maharashtra, India", "hyderabad": "Hyderabad, Telangana, India",
           "bangalore": "Bengaluru, Karnataka, India", "bengaluru": "Bengaluru, Karnataka, India",
           "navi mumbai": "Navi Mumbai, Maharashtra, India", "thane": "Thane, Maharashtra, India"}


def global_search(a):
    opts = {k: a[k] for k in ("query", "location", "locations", "sites", "hours_old", "per_search", "auto_apply", "apply_limit",
                              "dry_run") if k in a}
    if "locations" in opts:
        opts["locations"] = [str(l).strip()[:60] for l in opts["locations"] if str(l).strip()][:25]
    env = {"PYTHONUNBUFFERED": "1"}
    r = core.spawn("search-global", [core.PY, str(core.ROOT / "hub" / "globalsearch.py"), json.dumps(opts)], core.ROOT, env, True, opts)
    r["note"] = ("Searching all boards. Open the results with search_results(run_id) when the run is finished."
                 + (" The good matches are then applied to (dry-run unless you turned that off)." if a.get("auto_apply") else ""))
    return r


def search_results(a):
    rid = re.sub(r"[^A-Za-z0-9._-]", "", str(a["run_id"]))
    f = core.ROOT / "data" / "search_results" / f"{rid}.json"
    if not f.exists():
        st = core.run_status(rid, 5)
        return {"error": "no results yet", "state": st.get("state"), "queued": st.get("queued", False)} if "error" not in st else st
    out = json.loads(f.read_text())
    ids = [j["id"] for j in out.get("jobs", [])]
    if ids:  # statuses move on after the search (emailed / applied / skipped)
        with core.db() as db:
            now = {r["id"]: dict(r) for r in db.execute(
                f"SELECT id,status,reason,contact FROM jobs WHERE id IN ({','.join('?' * len(ids))})", ids)}
        for j in out["jobs"]:
            j.update({k: v for k, v in now.get(j["id"], {}).items() if k != "id"})
    import selected_apply
    selected_apply.reconcile()
    selected_apply.decorate(out.get("jobs", []))
    out["run_id"] = rid
    return out


def tailor_application(a):
    import shutil
    return {"workspace": str(AIJS), "job": a["job_url_or_id"],
            "profile_files": [str(AIJS / "CLAUDE.md"), str(AIJS / ".claude/skills/job-application-assistant/01-candidate-profile.md")],
            "workflow": str(AIJS / ".claude/commands/apply.md"),
            "master_cv": str(next(iter(sorted((AIJS / "cv").glob("*master*.tex"))), AIJS / "cv")),
            "master_cover_letter": str(next(iter(sorted((AIJS / "cover_letters").glob("*master*.tex"))), AIJS / "cover_letters")),
            "how": "Open the workspace in your agent (Kiro/Antigravity/Cline), read AGENTS.md, then follow apply.md with this job "
                   "as the argument. Drafts are LaTeX; PDF compile needs pdflatex/tectonic.",
            "latex_installed": bool(shutil.which("pdflatex") or shutil.which("tectonic"))}


def scan_hiring_posts(a):
    """Bulk scan of LinkedIn hiring posts. auto_apply=true also emails the published HR addresses and applies through
    the posts' company links (dry-run unless dry_run=false and the profile allows live actions)."""
    p = core.load_profile()
    env = {"PYTHONUNBUFFERED": "1", "PLAYWRIGHT_BROWSERS_PATH": str(core.ROOT / ".browsers")}
    kws = a.get("keywords")
    locs = a.get("locations")
    if kws or locs:
        prof_search = p.get("search") or {}
        effective_kws = [str(k).strip() for k in (kws if kws is not None else prof_search.get("keywords") or []) if str(k).strip()]
        effective_locs = [str(l).strip() for l in (locs if locs is not None else prof_search.get("locations") or []) if str(l).strip() and str(l).lower() != "all"]
        qs = [f"hiring {k} {l}" for k in effective_kws for l in effective_locs] + [f"hiring {k}" for k in effective_kws]
        env["JOBHUB_POST_QUERIES"] = json.dumps(list(dict.fromkeys(qs)))
    elif a.get("queries"):
        env["JOBHUB_POST_QUERIES"] = json.dumps(a["queries"])
    opts = {k: a[k] for k in ("max_posts", "scrolls", "max_queries", "auto_apply") if k in a}
    dry = a.get("dry_run")
    dry = p["safety"]["dry_run_default"] if dry is None else bool(dry)
    if a.get("auto_apply") and not dry:
        ok, why = core.real_actions_allowed(p)
        if not ok:
            return {"error": "live auto-apply blocked: " + why, "hint": "run with dry_run=true to preview"}
    opts["dry_run"] = dry
    env["JOBHUB_POST_OPTS"] = json.dumps(opts)
    r = core.spawn("posts", [core.PY, str(core.ROOT / "hub" / "post_scanner.py")], core.ROOT, env, dry,
                   {"queries": a.get("queries", "default"), **opts})
    r["note"] = ("Scanning hiring posts in bulk" + (" and applying to matches" + (" (DRY-RUN)" if dry else " (LIVE)")
                                                      if a.get("auto_apply") else " (nothing is sent)") + ".")
    return r


def hiring_post_queries(a):
    p = core.load_profile()
    cities = [a["city"]] if a.get("city") else [l for l in p["search"]["locations"] if str(l).lower() != "all"][:4]
    qs = []
    for c in cities or [""]:
        for role in (p["search"].get("keywords") or [])[:4]:
            qs.append(f'site:linkedin.com/posts hiring "{role}" {c} "email" OR "send your resume" OR "share your cv"'.replace("  ", " "))
    return {"queries": qs, "how": "Run each with a web search tool. Only store an email via add_hr_contact when the post itself "
            "invites applications to that address. Skip senior/10+ yrs roles. Max a few queries per session (low volume).",
            "target": ", ".join((p["search"].get("keywords") or [])[:4])}


def guard_job_posting(a):
    import sys
    aijs_tools = AIJS / "tools"
    if str(aijs_tools) not in sys.path:
        sys.path.insert(0, str(aijs_tools))
    import posting_guard
    mode = a.get("mode", "text")
    clean, findings = posting_guard.guard(a["jd_text"], mode)
    return {"verdict": posting_guard.verdict(findings), "clean_text": clean, "findings": findings,
            "has_warnings": bool(findings.get("instruction_like") or findings.get("invisible_flagged"))}


def verify_resume_pdf(a):
    import sys
    from pathlib import Path
    aijs_tools = AIJS / "tools"
    if str(aijs_tools) not in sys.path:
        sys.path.insert(0, str(aijs_tools))
    import verify_pdf
    p = core.load_profile()
    r_path = Path(a.get("resume_path") or p["applicant"]["resume_path"])
    if not r_path.exists():
        return {"error": f"resume not found at {r_path}"}
    if a.get("required_keywords"):
        req_words = a["required_keywords"]
    else:  # words the resume itself contains (exact case): checks the PDF text layer without assuming a profession
        text = composer.resume_text(str(r_path))
        cands = [w for w in (p["applicant"].get("name") or "").split()] + list(p["search"].get("skills") or []) + list(composer.SKILLS)
        req_words = [w for w in dict.fromkeys(cands) if len(w) > 2 and w in text][:4]
    exp_pages = a.get("expected_pages", 1)
    try:
        text, pages, extractor = verify_pdf.extract_text_layer(r_path)
        verify_pdf.verify_pdf(r_path, expected_pages=exp_pages, required_text=req_words)
        return {"valid": True, "pages": pages, "chars": len(text), "extractor": extractor,
                "verified_keywords": req_words, "resume_path": str(r_path)}
    except Exception as e:
        return {"valid": False, "error": str(e), "resume_path": str(r_path)}


def multi_board_search(a):
    import jobspy_tool
    return jobspy_tool.multi_board_search(a)

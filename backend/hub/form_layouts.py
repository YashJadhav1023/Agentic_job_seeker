"""Remember structural application layouts and fill strategies across runs.

Stores ONLY layout structure (ATS/host, control kinds, widget types, readback modes,
entry-button selectors, and trust counts). Never stores candidate values, answers,
passwords, emails, URLs with query tokens, or company-specific screening text.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import core
from career_apply_fields import intent, norm

_TABLE = """CREATE TABLE IF NOT EXISTS form_layouts(
  id INTEGER PRIMARY KEY,
  ats TEXT NOT NULL DEFAULT '',
  host TEXT NOT NULL DEFAULT '',
  layout_hash TEXT NOT NULL,
  step_kind TEXT NOT NULL DEFAULT 'form',
  recipe_json TEXT NOT NULL DEFAULT '{}',
  success_count INTEGER NOT NULL DEFAULT 0,
  fail_count INTEGER NOT NULL DEFAULT 0,
  last_status TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(ats, host, layout_hash, step_kind)
)"""

_ALLOWED_ENTRY_KEYS = {"hops", "tag", "role", "selector_hint", "shadow", "manual_link", "seq_param", "aria_fallback", "stagehand"}
_ALLOWED_FORM_KEYS = {"field_count", "widgets", "nav"}
_ALLOWED_WIDGET_KEYS = {"key", "kind", "widget", "act", "verified", "verify_mode"}
_ALLOWED_NAV_KEYS = {"tag", "kind", "label"}
_SAFE_HINT_RX = re.compile(r"^[a-z0-9_.:=\-/]{1,80}$", re.I)
_ACCOUNT_STEPS = {"login", "signup", "open_login", "open_signup", "email_first"}
_ALLOWED_STEP_KINDS = {"entry", "form"} | _ACCOUNT_STEPS
_GENERIC_KINDS = {"text", "textarea", "select", "radio", "checkbox", "file", "combobox", "other"}
_GENERIC_WIDGETS = {"chip_list", "combobox", "listbox", "split_phone", "native", "upload", "other"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure(db) -> None:
    db.execute(_TABLE)
    db.execute("CREATE INDEX IF NOT EXISTS form_layouts_ats_hash ON form_layouts(ats, layout_hash, step_kind)")
    db.execute("CREATE INDEX IF NOT EXISTS form_layouts_host_step ON form_layouts(host, step_kind)")


def normalize_host(url: str) -> str:
    try:
        host = (urlparse(url or "").hostname or "").strip().lower().rstrip(".")
        return host.removeprefix("www.")[:120]
    except ValueError:
        return ""


def _safe_str(value, limit: int = 40) -> str:
    return re.sub(r"[^a-z0-9_\-: ]+", "", str(value or "").strip().lower())[:limit].strip()


def _safe_hint(value) -> str:
    s = str(value or "").strip()
    return s if _SAFE_HINT_RX.fullmatch(s) else ""


def _field_structural_key(d: dict) -> str:
    """Return a PII-free structural key for one form field."""
    it = ""
    try:
        it = intent(d) or ""
    except Exception:  # noqa: BLE001
        it = ""
    if it and re.fullmatch(r"[a-z0-9_]{1,40}", it):
        return it
    kind = str(d.get("kind") or "other").lower()
    if kind not in _GENERIC_KINDS:
        kind = "other"
    if d.get("widget") == "chip_list":
        return "custom_chip_list"
    return f"q_{kind}"


def _site_key(kind: str, url: str) -> str:
    """Separate career sites sharing a host while allowing different jobs on the same site."""
    from ats import portals
    posting = portals.identity(kind, url) if kind in portals.HOSTS else None
    if posting:
        return posting[0]
    path = urlparse(url).path
    if kind in ("workday", "avature"):
        path = re.sub(r"^/[a-z]{2}[-_][a-z]{2}/", "/", path, flags=re.I)
    if kind == "workday":
        return path.strip("/").split("/job/")[0]
    return path.strip("/").split("/")[0]


def entry_fingerprint(ats: str, host: str, buttons: list[dict], *, url: str = "") -> str:
    """Hash only structural traits of candidate Apply controls (never posting URLs or titles)."""
    traits = sorted({
        (
            _safe_str(b.get("tag"), 24),
            bool(b.get("shadow")),
            bool(b.get("form") and b.get("type") == "submit"),
            _safe_hint(b.get("selector_hint") or ""),
            _safe_str("manual" if "apply manually" in norm(b.get("text") or "") else "apply", 20),
        )
        for b in (buttons or [])
    })
    raw = json.dumps({"a": _safe_str(ats, 32), "h": _safe_str(host, 120),
                      "site": _site_key(ats, url) if url else "", "t": traits}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def form_fingerprint(ats: str, host: str, descs: list[dict]) -> str:
    """Hash only field kinds, widgets, structural intents, and required flags (never values or raw prompts)."""
    items = sorted(
        (
            _field_structural_key(d),
            kind if (kind := str(d.get("kind") or "other").lower()) in _GENERIC_KINDS else "other",
            wid if (wid := str(d.get("widget") or "native").lower()) in _GENERIC_WIDGETS else "other",
            bool(d.get("required")),
        )
        for d in (descs or [])
    )
    raw = json.dumps({"a": _safe_str(ats, 32), "h": _safe_str(host, 120) if not ats else "", "f": items}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def sanitize_entry_recipe(recipe: dict | None) -> dict:
    src = recipe if isinstance(recipe, dict) else {}
    out: dict = {}
    for k in _ALLOWED_ENTRY_KEYS:
        if k not in src:
            continue
        v = src[k]
        if k == "hops":
            try:
                out[k] = max(1, min(3, int(v)))
            except (TypeError, ValueError):
                pass
        elif k in ("shadow", "manual_link", "aria_fallback", "stagehand"):
            out[k] = bool(v)
        elif k == "selector_hint":
            h = _safe_hint(v)
            if h:
                out[k] = h
        elif k == "seq_param":
            s = _safe_str(v, 32)
            if re.fullmatch(r"[a-z0-9_]{2,32}", s):
                out[k] = s
        else:
            s = _safe_str(v, 32)
            if s:
                out[k] = s
    return out


def sanitize_form_recipe(recipe: dict | None) -> dict:
    src = recipe if isinstance(recipe, dict) else {}
    out: dict = {}
    if "field_count" in src:
        try:
            out["field_count"] = max(0, min(200, int(src["field_count"])))
        except (TypeError, ValueError):
            pass
    widgets_out = []
    for item in (src.get("widgets") or [])[:60]:
        if not isinstance(item, dict):
            continue
        w: dict = {}
        for k in _ALLOWED_WIDGET_KEYS:
            if k not in item:
                continue
            v = item[k]
            if k == "verified":
                w[k] = bool(v)
            elif k == "kind":
                s = str(v or "other").lower()
                w[k] = s if s in _GENERIC_KINDS else "other"
            elif k == "widget":
                s = str(v or "native").lower()
                w[k] = s if s in _GENERIC_WIDGETS else "other"
            else:
                s = _safe_str(v, 40)
                if s:
                    w[k] = s
        if w:
            widgets_out.append(w)
    if widgets_out:
        out["widgets"] = widgets_out
    nav = src.get("nav")
    if isinstance(nav, dict):
        clean_nav = {k: _safe_str(nav[k], 32) for k in _ALLOWED_NAV_KEYS if k in nav and _safe_str(nav[k], 32)}
        if clean_nav:
            out["nav"] = clean_nav
    return out


def build_entry_recipe(button: dict | None, hops: int = 1, manual_link: bool = False,
                       seq_param: str = "", aria_fallback: bool = False, stagehand: bool = False) -> dict:
    b = button or {}
    return sanitize_entry_recipe({
        "hops": hops,
        "tag": b.get("tag") or "",
        "role": b.get("role") or "",
        "selector_hint": b.get("selector_hint") or "",
        "shadow": bool(b.get("shadow")),
        "manual_link": bool(manual_link),
        "seq_param": seq_param,
        "aria_fallback": bool(aria_fallback),
        "stagehand": bool(stagehand),
    })


def build_form_recipe(descs: list[dict], filled_items: list[dict], nav_button: dict | None = None,
                      nav_kind: str = "") -> dict:
    widgets = []
    for item in (filled_items or [])[:60]:
        d = item.get("desc") or {}
        widgets.append({
            "key": _field_structural_key(d),
            "kind": str(d.get("kind") or "other").lower(),
            "widget": str(d.get("widget") or "native").lower(),
            "act": _safe_str(item.get("act") or "", 24),
            "verified": bool(item.get("verified")),
            "verify_mode": _safe_str(item.get("verify_mode") or "readback", 32),
        })
    nav = {}
    if isinstance(nav_button, dict):
        nav = {
            "tag": nav_button.get("tag") or "",
            "kind": nav_kind or "",
            "label": "submit" if nav_kind == "submit" else "next" if nav_kind == "next" else "",
        }
    return sanitize_form_recipe({
        "field_count": len(descs or []),
        "widgets": widgets,
        "nav": nav,
    })


def _row_to_dict(row) -> dict:
    try:
        recipe = json.loads(row["recipe_json"] or "{}")
    except (ValueError, TypeError):
        recipe = {}
    return {
        "id": row["id"],
        "ats": row["ats"],
        "host": row["host"],
        "layout_hash": row["layout_hash"],
        "step_kind": row["step_kind"],
        "recipe": recipe,
        "success_count": int(row["success_count"] or 0),
        "fail_count": int(row["fail_count"] or 0),
        "last_status": row["last_status"] or "",
        "created_at": row["created_at"] or "",
        "updated_at": row["updated_at"] or "",
    }


def _upsert(ats: str, host: str, layout_hash: str, step_kind: str, recipe: dict,
            status: str, ok: bool) -> dict | None:
    if step_kind not in _ALLOWED_STEP_KINDS or not layout_hash:
        return None
    ats_clean = _safe_str(ats, 32)
    host_clean = normalize_host(host) if "://" in (host or "") else (host or "").strip().lower().removeprefix("www.")[:120]
    if step_kind in _ACCOUNT_STEPS:
        key = str((recipe or {}).get("control") or "")
        clean_recipe = {"control": key} if re.fullmatch("[a-f0-9]{24}", key) else {}
    else:
        clean_recipe = sanitize_entry_recipe(recipe) if step_kind == "entry" else sanitize_form_recipe(recipe)
    now = _now()
    succ_inc = 1 if ok else 0
    fail_inc = 0 if ok else 1
    try:
        with core.db() as db:
            _ensure(db)
            db.execute(
                """INSERT INTO form_layouts(
                       ats, host, layout_hash, step_kind, recipe_json,
                       success_count, fail_count, last_status, created_at, updated_at
                   ) VALUES(?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(ats, host, layout_hash, step_kind) DO UPDATE SET
                       recipe_json = CASE WHEN ? = 1 THEN excluded.recipe_json ELSE form_layouts.recipe_json END,
                       success_count = form_layouts.success_count + ?,
                       fail_count = form_layouts.fail_count + ?,
                       last_status = excluded.last_status,
                       updated_at = excluded.updated_at""",
                (
                    ats_clean, host_clean, layout_hash[:32], step_kind,
                    json.dumps(clean_recipe, sort_keys=True),
                    succ_inc, fail_inc, _safe_str(status, 32), now, now,
                    succ_inc, succ_inc, fail_inc,
                ),
            )
            row = db.execute(
                "SELECT * FROM form_layouts WHERE ats=? AND host=? AND layout_hash=? AND step_kind=?",
                (ats_clean, host_clean, layout_hash[:32], step_kind),
            ).fetchone()
            return _row_to_dict(row) if row else None
    except Exception:  # noqa: BLE001 - layout memory must never break applying
        return None


def record_entry(ats: str, host: str, layout_hash: str, recipe: dict, status: str = "verified") -> dict | None:
    return _upsert(ats, host, layout_hash, "entry", recipe, status, ok=True)


def record_step(ats: str, host: str, layout_hash: str, recipe: dict, status: str = "step_ok") -> dict | None:
    return _upsert(ats, host, layout_hash, "form", recipe, status, ok=True)


def record_failure(ats: str, host: str, layout_hash: str, step_kind: str, status: str = "failed") -> dict | None:
    return _upsert(ats, host, layout_hash, step_kind, {}, status, ok=False)


def lookup(ats: str, host: str, layout_hash: str = "", step_kind: str = "form") -> dict | None:
    """Return the highest-trust matching recipe. Prefers exact (ats, host, layout_hash), then same ATS."""
    if step_kind not in _ALLOWED_STEP_KINDS:
        return None
    ats_clean = _safe_str(ats, 32)
    host_clean = normalize_host(host) if "://" in (host or "") else (host or "").strip().lower().removeprefix("www.")[:120]
    try:
        with core.db() as db:
            _ensure(db)
            if step_kind in _ACCOUNT_STEPS or step_kind == "entry":
                # A changed layout or a different tenant must not inherit a navigation action.
                row = db.execute(
                    """SELECT * FROM form_layouts
                       WHERE ats=? AND host=? AND layout_hash=? AND step_kind=?
                         AND success_count > 0 AND last_status IN ('verified','form_opened','account_opened')""",
                    (ats_clean, host_clean, layout_hash[:32], step_kind),
                ).fetchone()
                return _row_to_dict(row) if row else None
            if layout_hash:
                row = db.execute(
                    """SELECT * FROM form_layouts
                       WHERE ats=? AND host=? AND layout_hash=? AND step_kind=?
                         AND success_count > 0 AND success_count >= fail_count
                       LIMIT 1""",
                    (ats_clean, host_clean, layout_hash[:32], step_kind),
                ).fetchone()
                if row:
                    return _row_to_dict(row)
                if ats_clean:
                    row = db.execute(
                        """SELECT * FROM form_layouts
                           WHERE ats=? AND layout_hash=? AND step_kind=?
                             AND success_count > 0 AND success_count >= fail_count
                           ORDER BY success_count DESC, updated_at DESC LIMIT 1""",
                        (ats_clean, layout_hash[:32], step_kind),
                    ).fetchone()
                    if row:
                        return _row_to_dict(row)
            if host_clean:
                row = db.execute(
                    """SELECT * FROM form_layouts
                       WHERE host=? AND step_kind=?
                         AND success_count > 0 AND success_count >= fail_count
                       ORDER BY success_count DESC, updated_at DESC LIMIT 1""",
                    (host_clean, step_kind),
                ).fetchone()
                if row:
                    return _row_to_dict(row)
            if ats_clean:
                row = db.execute(
                    """SELECT * FROM form_layouts
                       WHERE ats=? AND step_kind=?
                         AND success_count > 0 AND success_count >= fail_count
                       ORDER BY success_count DESC, updated_at DESC LIMIT 1""",
                    (ats_clean, step_kind),
                ).fetchone()
                if row:
                    return _row_to_dict(row)
    except Exception:  # noqa: BLE001 - lookup must never break applying
        return None
    return None


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()[:24]


def _account_control(button):
    # Only structural traits. No href, text, field names, credentials, job ID or answers.
    return _digest([_safe_str(button.get(k)) for k in ("tag", "type", "role")] +
                   [bool(button.get("form")), _safe_hint(button.get("selector_hint"))])


def select_account_control(url, step, buttons, roles=()):
    """Rank already verified account actions. Never manufacture a selector or use an old URL."""
    if step not in _ACCOUNT_STEPS or not buttons:
        return None, None
    import ats
    kind = ats.detect(url) or ""
    host = normalize_host(url)
    if not host:
        return None, None
    tenant = _site_key(kind, url)
    controls = [_account_control(b) for b in buttons]
    shapes = sorted({(str(b.get("tag")), str(b.get("type")), bool(b.get("form"))) for b in buttons})
    key = _digest([step, tenant, sorted(roles), shapes])
    previous = lookup(kind, host, key, step)
    hint = (previous or {}).get("recipe", {}).get("control")
    matches = [b for b, value in zip(buttons, controls) if value == hint]
    # Different live links, unknown buttons or independent form actions stay ambiguous.
    choice = buttons[0] if len(buttons) == 1 else None
    same_link = all(b.get("tag") == "a" and b.get("href") and not b.get("data_urls")
                    and b["href"] == buttons[0].get("href") for b in buttons)
    same_submit = all(b.get("same_account_submit") and b.get("selector_hint") for b in buttons)
    if same_link:
        choice = buttons[0]
    if len(matches) == 1 and (same_link or same_submit):
        choice = matches[0]
    if not choice:
        return None, None
    return choice, (kind, host, key, step, _account_control(choice), choice in matches)


def record_account_action(plan, ok):
    if not plan:
        return
    kind, host, key, step, control, reused = plan
    if ok:
        _upsert(kind, host, key, step, {"control": control}, "verified", ok=True)
    elif reused:
        record_failure(kind, host, key, step, "action_failed")


def prefer_by_recipe(cands: list[dict], entry_recipe: dict | None) -> list[dict]:
    """Safely reorder candidates matching a trusted entry recipe without dropping any candidate."""
    if not cands or len(cands) <= 1 or not isinstance(entry_recipe, dict):
        return list(cands or [])
    r = entry_recipe.get("recipe") if isinstance(entry_recipe.get("recipe"), dict) else entry_recipe
    want_tag = _safe_str(r.get("tag") or "", 24)
    want_hint = _safe_hint(r.get("selector_hint") or "")
    want_shadow = r.get("shadow")
    if not (want_tag or want_hint or want_shadow is True):
        return list(cands)

    def _score(b: dict) -> int:
        s = 0
        if want_hint and _safe_hint(b.get("selector_hint") or "") == want_hint:
            s += 4
        if want_tag and _safe_str(b.get("tag") or "", 24) == want_tag:
            s += 2
        if want_shadow is True and b.get("shadow"):
            s += 1
        return s

    scored = sorted(cands, key=_score, reverse=True)
    return scored


def list_layouts(limit: int = 100, ats: str = "", host: str = "") -> list[dict]:
    lim = max(1, min(500, int(limit or 100)))
    clauses, params = [], []
    if ats:
        clauses.append("ats=?")
        params.append(_safe_str(ats, 32))
    if host:
        h = normalize_host(host) if "://" in host else host.strip().lower().removeprefix("www.")[:120]
        clauses.append("host=?")
        params.append(h)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    try:
        with core.db() as db:
            _ensure(db)
            rows = db.execute(
                f"SELECT * FROM form_layouts {where} ORDER BY updated_at DESC, id DESC LIMIT ?",
                (*params, lim),
            ).fetchall()
            return [_row_to_dict(r) for r in rows]
    except Exception:  # noqa: BLE001
        return []

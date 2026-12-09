"""job-hub tools: WhatsApp outreach (whatsapp.py does the work).

Imported by server.py, which re-exports every name (server.<name>).
"""
import json

import core


def whatsapp_status(_):
    import whatsapp
    return whatsapp.status()


def whatsapp_link(a):
    import whatsapp
    return whatsapp.link(phone=str((a or {}).get("phone") or ""))


def whatsapp_unlink(_):
    import whatsapp
    return whatsapp.unlink()


def whatsapp_settings(a):
    import whatsapp
    try:
        return whatsapp.save_settings({k: a.get(k) for k in whatsapp.DEFAULTS if k in a}) if a else whatsapp.settings()
    except (ValueError, TypeError) as e:
        return {"error": str(e)}


def whatsapp_import_numbers(a):
    import whatsapp
    return whatsapp.import_numbers(a.get("text", ""), "text", a.get("default_country_code"), a.get("company", ""))


def whatsapp_contacts(a):
    import whatsapp
    rows = whatsapp.list_contacts(a.get("status", ""), a.get("limit", 100))
    return {"count": len(rows), "counts": whatsapp.counts(), "contacts": rows}


def whatsapp_send(a):
    import whatsapp
    p = core.load_profile()
    dry = a.get("dry_run")
    dry = True if dry is None else bool(dry)   # WhatsApp is always preview unless asked for explicitly
    limit = int(a.get("limit", 10))
    if dry:
        return whatsapp.preview(min(limit, 10))
    s = whatsapp.settings()
    ok, why = core.real_actions_allowed(p)
    if not ok:
        return {"error": "live sending blocked: " + why, "hint": "preview with dry_run=true"}
    if not s["recipients_expect_my_message"]:
        return {"error": "confirm first: set recipients_expect_my_message=true in whatsapp_settings"}
    r = core.spawn("task-whatsapp_send", [core.PY, str(core.ROOT / "hub" / "whatsapp.py"), "send", json.dumps({"limit": limit})],
                   core.ROOT, {"PYTHONUNBUFFERED": "1"}, False, {"limit": limit})
    r["note"] = f"LIVE: sending up to {min(limit, s['daily_cap'])} messages with pauses of {s['delay_sec'][0]}-{s['delay_sec'][1]} s."
    return r

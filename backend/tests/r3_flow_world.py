"""A form of several steps for the test_r3_flow_* files: one page whose script shows step after step, keeps the answers and sends them
all at the end, as most application systems do. World and checks come from accept_forms_world."""
import json

from accept_forms_world import CV, PERSON, SEND, THANKS, html, row

PHONE = row("Phone", "phone", "type=tel")
CITY = row("City", "city")
COMPANY_NOW = row("Current company", "company")
LINKEDIN = row("LinkedIn profile", "linkedin", "type=url")
SAVE = SEND.replace("/send", "/draft/save")


def yes_no(question, name):
    return (f"<fieldset class=row><legend>{question} *</legend>" + "".join(
        f"<label><input type=radio name={name} value={v} required> {v}</label> " for v in ("Yes", "No")) + "</fieldset>")


AUTHORIZED = yes_no("Are you legally authorized to work in India?", "authorized")
SPONSOR = yes_no("Do you require visa sponsorship?", "sponsor")
RELOCATE = yes_no("Are you willing to relocate?", "relocate")
NAME, EMAIL = row("Full name", "name"), row("Email", "email", "type=email")


def steps(*parts, go="Next", send="Submit application", save="", after_save="", on_error="", follow="n + 1", ready="", heading="Your application", lang="en", tail="", title=""):
    """go: the label of the button that leads on (or one per step). save: an address every step is sent to before the next one
    shows. after_save: script run when the next step is shown. on_error: script when that failed. follow: the next step's number
    (n = this one, kept = the answers). heading: shown above every step, {n} and {all} become numbers. ready: script run on every shown step (f = its form, b = its button)."""
    labels = [go] * (len(parts) - 1) if isinstance(go, str) else list(go)
    return html(f"""<div id=app></div>{tail}<script>
const HEAD = {json.dumps(heading)}, PARTS = {json.dumps(list(parts)).replace("</", "<" + chr(92) + "/")}, LABELS = {json.dumps([*labels, send])}, kept = {{}}, app = document.getElementById('app');
function show(n) {{
  const last = n === PARTS.length - 1;
  app.innerHTML = `<form novalidate>${{HEAD ? '<h2>' + HEAD.replace('{{n}}', n + 1).replace('{{all}}', PARTS.length) + '</h2>' : ''}}${{PARTS[n]}}<p id=say role=alert></p><button type="${{last ? 'submit' : 'button'}}" id=go>${{LABELS[n]}}</button></form>`;
  const f = app.querySelector('form'), b = app.querySelector('#go'), say = t => {{ app.querySelector('#say').textContent = t; }};
  {ready}
  b.onclick = async e => {{
    e.preventDefault();
    for (const x of f.elements) {{
      const empty = x.type === 'file' ? !x.files.length : x.type === 'radio' ? !f.querySelector(`[name="${{x.name}}"]:checked`) : x.type === 'checkbox' ? !x.checked : !x.value;
      if (x.required && empty) {{ say('Please complete the field ' + x.name); return; }}
    }}
    for (const [k, v] of new FormData(f)) kept[k] = v;
    const all = new FormData(); for (const k in kept) all.append(k, kept[k]);
    if (last) {{ b.disabled = true; await fetch('{SEND}', {{method: 'POST', body: all}}); app.innerHTML = '<h2>{THANKS}</h2>'; return; }}
    if ({json.dumps(save)}) {{
      b.disabled = true; const was = b.textContent; b.textContent = 'Saving...';
      try {{ const r = await fetch({json.dumps(save)}, {{method: 'POST', body: all}}); if (!r.ok) throw r.status; }}
      catch (x) {{ b.disabled = false; b.textContent = was; {on_error} return; }}
    }}
    show({follow});
    {after_save}
  }};
}}
show(0);
</script>""", lang=lang, **({"title": title} if title else {}))


THREE = (PERSON, PHONE + CITY, CV)

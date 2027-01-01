"""Synthetic application pages with unusual layouts and widgets, for test_page_reader.py and the filler tests. Data only: no test logic, no real company, no real person.

Each case is one page plus what a careful person would have sent. The page itself behaves like a real one: it checks its
required answers in script (as React / Vue forms do, without native `required`), refuses an incomplete form with an inline
message, and reports what it received through nr('sent', {...}).

  want    {name: value} the page must have received. "re:..." = pattern, "digits:..." = same digits, a list = that set.
  owner   [(pattern of the question, reply)] what the owner answers when he is asked.
  blank   names of the application form that must stay empty (traps a person never sees).
  other   names of the other forms on the page (newsletter, login, refer a friend): not ours to fill.
  reason  pattern of an acceptable reason when the page is stopped before sending (default: names one of the questions).
  outcome "fill" (send it, or stop with a reason) or "stop" (never send)."""

LIB = r"""
const $ = id => document.getElementById(id);
const REQ = [], G = {}, EV = [];
const nr = (type, data) => { EV.push({type, data}); window.nrEvent && window.nrEvent(JSON.stringify({type, data})); };
const state = () => { const s = {};
  for (const e of document.querySelectorAll('input[name],textarea[name],select[name]')) {
    if (e.type === 'file') s[e.name] = e.files[0] ? e.files[0].name : '';
    else if (e.type === 'radio') { s[e.name] = s[e.name] || ''; if (e.checked) s[e.name] = e.value; }
    else if (e.type === 'checkbox') { s[e.name] = s[e.name] || []; if (e.checked) s[e.name].push(e.value); }
    else if (e.tagName === 'SELECT') s[e.name] = e.multiple ? [...e.selectedOptions].map(o => o.text) : (e.selectedIndex < 0 || !e.value ? '' : e.selectedOptions[0].text);
    else s[e.name] = e.value; }
  for (const n in G) s[n] = G[n]();
  return s; };
window.check = () => [];
const send = e => { if (e && e.preventDefault) e.preventDefault(); const s = state();
  const bad = REQ.filter(n => !String(s[n] == null ? '' : s[n]).trim().length).concat(check(s));
  if (bad.length) { nr('rejected', bad); $('err').textContent = 'Please check the highlighted answers.'; return; }
  nr('sent', s); fetch('/apply', {method: 'POST', body: JSON.stringify(s)}).catch(() => 0);  // an application is a request the site takes
  document.body.innerHTML = '<h2>Thank you! Your application has been submitted.</h2>'; };
// a custom list: click the control, then an option
const list = (ctl, menu, name, after) => { let v = ''; G[name] = () => v;
  $(ctl).addEventListener('click', () => { const open = $(menu).hidden; $(menu).hidden = !open; $(ctl).setAttribute('aria-expanded', String(open)); });
  $(menu).addEventListener('click', e => { const o = e.target.closest('[data-v]'); if (!o) return; v = o.dataset.v;
    ($(ctl).querySelector('.val') || $(ctl)).textContent = v; $(menu).hidden = true; $(ctl).setAttribute('aria-expanded', 'false'); after && after(v); }); };
"""

NAME = '<div class=row><label for=nm>Full name *</label><input id=nm name=full_name></div>'
MAIL = '<div class=row><label for=em>Email *</label><input id=em name=email type=email></div>'
PHONE = '<div class=row><label for=ph>Phone *</label><input id=ph name=phone type=tel></div>'
BASE = NAME + MAIL + PHONE
SUBMIT = '<button type=submit>Submit application</button>'
WANT = {"full_name": "Asha Rao", "email": "asha@example.com", "phone": "digits:9876543210"}
CASES = []


def page(cid, group, body, want=None, owner=(), req=(), script="", pre="", post="", base=BASE, submit=SUBMIT, css="", blank=(),
         other=(), engines=("server", "phone"), reason="", outcome="fill", viewport=(1280, 900), html="", form=""):
    wanted = {k: v for k, v in WANT.items() if f"name={k}" in base}
    wanted.update(want or {})
    names = [k for k in WANT if f"name={k}" in base] + list(req)
    doc = f"""<!doctype html><html {html}><head><meta charset=utf-8><title>DevOps Engineer</title>
<style>body{{font:15px sans-serif;margin:16px}}.row{{margin:10px 0}}[hidden]{{display:none!important}}{css}</style></head>
<body><h1>DevOps Engineer</h1>{pre}<form id=f novalidate onsubmit="send(event)" {form}>{base}{body}<p id=err role=alert></p>{submit}</form>{post}
<script>{LIB}REQ.push(...{names!r});{script}</script></body></html>"""
    CASES.append({"id": cid, "group": group, "html": doc, "want": wanted, "owner": list(owner), "blank": list(blank), "other": list(other), "engines": engines,
                  "reason": reason, "outcome": outcome, "viewport": viewport})


COVER = [(r"why|motivat|interest", "I like reliable systems.")]
OUTAGE = [(r"outage", "A full disk; I added alerts.")]
Q = "Describe your biggest outage"

# ------------------------------------------------------------------------------------------------ labels
g = "labels"
page("label_above", g, '<div class=row><label for=co>Current company *</label><br><input id=co name=company></div>', {"company": "Beta Corp"}, req=["company"])
page("label_beside_in_table", g, """<table><tr><td>Full name *</td><td><input name=full_name></td></tr><tr><td>Email *</td><td><input name=email></td></tr>
<tr><td>Phone *</td><td><input name=phone></td></tr><tr><td>Current company *</td><td><input name=f4></td></tr></table>""",
     {**WANT, "f4": "Beta Corp"}, req=[*WANT, "f4"], base="")
page("table_two_questions_per_row", g, """<table><tr><td>First name *</td><td><input name=a1></td><td>Last name *</td><td><input name=a2></td></tr>
<tr><td>Email *</td><td><input name=a3></td><td>Mobile *</td><td><input name=a4></td></tr>
<tr><td>Current company *</td><td><input name=a5></td><td>Notice period (days) *</td><td><input name=a6></td></tr></table>""",
     {"a1": "Asha", "a2": "Rao", "a3": "asha@example.com", "a4": "digits:9876543210", "a5": "Beta Corp", "a6": "30"},
     req=["a1", "a2", "a3", "a4", "a5", "a6"], base="", reason="label|question|read|name|email")
page("table_header_row_names_columns", g, """<h3>Skills *</h3><table><thead><tr><th>Skill</th><th>Years of experience with Terraform</th></tr></thead>
<tbody><tr><td>Terraform</td><td><input name=ty></td></tr></tbody></table>""", {"ty": "3"}, [(r"terraform", "3")], req=["ty"])
page("label_below_field", g, """<div class=cell><input name=c1><div class=cap>Current company *</div></div>
<div class=cell><input name=c2><div class=cap>Current job title *</div></div>""", {"c1": "Beta Corp", "c2": "DevOps Engineer"}, req=["c1", "c2"])
page("label_inside_placeholder", g, "", {**WANT, "org": "Beta Corp"}, req=[*WANT, "org"], base="""<input name=full_name placeholder="Full name *"><input name=email placeholder="Email *">
<input name=phone placeholder="Phone *"><input name=org placeholder="Current company *">""")
page("label_plain_text_then_br", g, """Full name *<br><input name=u1><br>Email *<br><input name=u2><br>Phone *<br><input name=u3><br>Notice period (days) *<br><input name=u4><br>""",
     {"u1": "Asha Rao", "u2": "asha@example.com", "u3": "digits:9876543210", "u4": "30"}, req=["u1", "u2", "u3", "u4"], base="", reason="label|question|read|name|email")
page("label_plain_text_readable_names", g, """Current company *<br><input name=q17><br>Notice period (days) *<br><input name=q18><br>""",
     {"q17": "Beta Corp", "q18": "30"}, req=["q17", "q18"], reason="company|notice|could not be read|question")
page("label_missing_required", g, "<div class=row><input name=q_9f3a></div>", {"q_9f3a": "re:.+"}, req=["q_9f3a"], reason="label|name|read|question|q_9f3a")
page("label_after_floating", g, """<div class=fl><input id=c1 placeholder=" "><span class=lb>Current company *</span></div>""", {"co": "Beta Corp"}, req=["co"],
     script="G.co = () => $('c1').value;", css=".fl{position:relative}.lb{position:absolute;left:6px;top:0;pointer-events:none}")
page("question_in_describedby", g, f"""<p id=q1>{Q} *</p><textarea name=o1 aria-label="Your answer" aria-describedby=q1></textarea>""",
     {"o1": OUTAGE[0][1]}, OUTAGE, req=["o1"], reason="outage")
page("question_far_from_field", g, f"""<section><h3>{Q} *</h3><p>Take your time.</p><p>There is no wrong answer.</p><hr>
<div><div><div><div><textarea name=o1></textarea></div></div></div></div></section>""", {"o1": OUTAGE[0][1]}, OUTAGE, req=["o1"], reason="outage")
page("one_label_two_fields", g, """<div class=row><b>Name *</b> <input name=n1><small>First</small> <input name=n2><small>Last</small></div>""",
     {"n1": "Asha", "n2": "Rao", "email": "asha@example.com", "phone": "digits:9876543210"}, req=["n1", "n2"], base=MAIL + PHONE, reason="name")
page("one_label_range_two_fields", g, """<fieldset><legend>Expected salary range in INR per year *</legend><input name=s1 aria-label="From"> <input name=s2 aria-label="To"></fieldset>""",
     {"s1": "600000", "s2": "re:.+"}, [(r"\bto\b|maximum|range", "700000"), (r"from|minimum|salary", "600000")], req=["s1", "s2"], reason="salary|from|to")
page("same_id_twice", g, """<div class=row><label for=x>Current company *</label><input id=x name=co></div><div class=row><label for=x>Current job title *</label><input id=x name=ti></div>""",
     {"co": "Beta Corp", "ti": "DevOps Engineer"}, req=["co", "ti"], reason="company|title")
page("star_outside_the_label", g, f"""<div class=row><label for=o1>{Q}</label> <span class=star>*</span><textarea id=o1 name=o1></textarea></div>""",
     {"o1": OUTAGE[0][1]}, OUTAGE, req=["o1"], reason="outage")
page("only_optional_is_marked", g, f"""<p>All questions are mandatory unless marked optional.</p><div class=row><label for=o1>{Q}</label><textarea id=o1 name=o1></textarea></div>
<div class=row><label for=o2>Anything to add? (optional)</label><textarea id=o2 name=o2></textarea></div>""", {"o1": OUTAGE[0][1]}, OUTAGE, req=["o1"], reason="outage")
page("two_column_grid_divs", g, """<div class=g><div>Current company *</div><div>Current job title *</div><div><input name=k1></div><div><input name=k2></div></div>""",
     {"k1": "Beta Corp", "k2": "DevOps Engineer"}, req=["k1", "k2"], css=".g{display:grid;grid-template-columns:1fr 1fr}", reason="company|title|question|read")

# ------------------------------------------------------------------------------------------------ choice widgets
g = "choice widgets"
LV = ["Beginner", "Intermediate", "Expert"]
LEVEL = [(r"linux", "Intermediate")]
opts = lambda items, role="role=option": "".join(f'<li {role} data-v="{t}">{t}</li>' for t in items)
page("dropdown_button_haspopup", g, f"""<div class=row><label id=l1>Linux level *</label><button type=button id=b1 aria-haspopup=listbox aria-labelledby="l1 b1" aria-expanded=false>Select...</button>
<ul id=m1 role=listbox hidden>{opts(LV)}</ul></div>""", {"lv": "Intermediate"}, LEVEL, req=["lv"], script="list('b1','m1','lv');", reason="linux")
page("dropdown_radix_button_combobox", g, f"""<div class=row><label for=b1>Linux level *</label><button type=button id=b1 role=combobox aria-controls=m1 aria-expanded=false data-state=closed><span class=val>Choose one</span></button></div>""",
     {"lv": "Intermediate"}, LEVEL, req=["lv"], post=f"<ul id=m1 role=listbox hidden>{opts(LV)}</ul>", script="list('b1','m1','lv');", reason="linux")
page("dropdown_mui_select", g, f"""<div class=row><label id=l1>Linux level *</label><div class=MuiInputBase-root><div tabindex=0 role=combobox aria-controls=m1 aria-expanded=false aria-haspopup=listbox aria-labelledby=l1 id=b1 class=MuiSelect-select>&#8203;</div>
<input aria-hidden=true tabindex=-1 class=MuiSelect-nativeInput id=hid value=""></div></div>""", {"lv": "Intermediate"}, LEVEL, req=["lv"],
     post=f"<ul id=m1 role=listbox hidden>{opts(LV)}</ul>", script="list('b1','m1','lv');", css=".MuiSelect-nativeInput{opacity:0;position:absolute;width:100%}.MuiSelect-select{border:1px solid;min-width:200px;min-height:20px;display:inline-block}", reason="linux")
page("dropdown_select2_over_native", g, """<div class=row><label for=s1>Linux level *</label><select id=s1 name=lv class=select2-hidden-accessible tabindex=-1 aria-hidden=true><option value="">Select</option><option>Beginner</option><option>Intermediate</option><option>Expert</option></select>
<span class="select2 select2-container"><span class=select2-selection role=combobox aria-haspopup=true aria-expanded=false tabindex=0 aria-labelledby=r1 id=b1><span id=r1 class=select2-selection__rendered>Select</span></span></span></div>""",
     {"lv": "Intermediate"}, LEVEL, req=["lv"], css=".select2-hidden-accessible{clip:rect(0 0 0 0);height:1px!important;width:1px!important;overflow:hidden;position:absolute!important;border:0;padding:0;margin:-1px}.select2-selection{display:inline-block;border:1px solid;width:200px;height:24px}",
     script="state.x = 1;", reason="linux")
page("dropdown_plain_divs", g, """<div class=row><div class=field-label>Linux level *</div><div class="dd nice-select" id=b1><span class=val>Select</span></div><ul id=m1 hidden>""" + opts(LV, "") + "</ul></div>",
     {"lv": "Intermediate"}, LEVEL, req=["lv"], script="list('b1','m1','lv');", css=".dd{cursor:pointer;border:1px solid;width:200px}", reason="linux")
page("typeahead_must_choose_jquery_ui", g, """<div class=row><label for=ct>City *</label><input id=ct class=ui-autocomplete-input autocomplete=off></div>""", {"city": "Pune, Maharashtra, India"}, req=["city"],
     post="<ul id=m1 class='ui-menu ui-autocomplete' hidden></ul>", script="""let v = ''; G.city = () => v; const C = ['Pune, Maharashtra, India', 'Punalur, Kerala, India', 'Mumbai, Maharashtra, India'];
$('ct').addEventListener('input', () => { v = ''; const t = $('ct').value.toLowerCase(); setTimeout(() => { m1.innerHTML = C.filter(c => t && c.toLowerCase().startsWith(t)).map(c => '<li class=ui-menu-item><div>' + c + '</div></li>').join(''); m1.hidden = !m1.children.length; }, 200); });
m1.addEventListener('mousedown', e => { v = e.target.innerText.trim(); $('ct').value = v; m1.hidden = true; });
$('ct').addEventListener('blur', () => setTimeout(() => { m1.hidden = true; if (!v) $('ct').value = ''; }, 150));""", reason="city")
page("typeahead_google_places", g, """<div class=row><label for=ct>Current location *</label><input id=ct class=pac-target-input autocomplete=off placeholder="Enter a location"></div>""", {"place": "Pune, Maharashtra, India"}, req=["place"],
     post="<div id=m1 class=pac-container hidden></div>", script="""let v = ''; G.place = () => v;
$('ct').addEventListener('input', () => { v = ''; setTimeout(() => { m1.innerHTML = $('ct').value ? ['Pune, Maharashtra, India', 'Pune Airport, Maharashtra, India'].map(c => '<div class=pac-item><span>' + c + '</span></div>').join('') : ''; m1.hidden = !m1.children.length; }, 250); });
m1.addEventListener('mousedown', e => { v = e.target.closest('.pac-item').innerText.trim(); $('ct').value = v; m1.hidden = true; });""", reason="location|city")
page("datalist", g, """<div class=row><label for=dl>Highest qualification *</label><input id=dl name=qual list=dlo><datalist id=dlo><option value="High School"><option value="Bachelor's Degree"><option value="Master's Degree"></datalist></div>""",
     {"qual": "Bachelor's Degree"}, [(r"qualification", "Bachelor's Degree")], req=["qual"], script="check = s => [...$('dlo').options].some(o => o.value === s.qual) ? [] : ['qual'];", reason="qualification")
page("virtual_list_searchable", g, """<div class=row><label for=co>Country *</label><input id=co role=combobox aria-controls=m1 aria-expanded=false aria-autocomplete=list></div>""", {"country": "India"}, req=["country"],
     post="<div id=m1 role=listbox hidden style='height:120px;overflow:auto'></div>", script="""let v = ''; G.country = () => v; const N = [...Array(120)].map((_, i) => 'Land ' + i).concat(['India', 'British Indian Ocean Territory', 'Indonesia']).sort();
const draw = () => { const t = v ? '' : $('co').value.toLowerCase(), hit = N.filter(n => n.toLowerCase().includes(t)); m1.innerHTML = hit.slice(0, 8).map(n => '<div role=option>' + n + '</div>').join(''); m1.hidden = false; $('co').setAttribute('aria-expanded', 'true'); };
$('co').addEventListener('click', draw); $('co').addEventListener('input', () => { v = ''; setTimeout(draw, 150); });
m1.addEventListener('click', e => { v = e.target.innerText; $('co').value = v; m1.hidden = true; $('co').setAttribute('aria-expanded', 'false'); });""", reason="country")
page("virtual_list_scroll_only", g, """<div class=row><label id=l1>Country *</label><div id=b1 role=combobox tabindex=0 aria-haspopup=listbox aria-labelledby=l1 aria-expanded=false>Select country</div></div>""", {"country": "India"}, [(r"country", "India")], req=["country"],
     post="<div id=m1 role=listbox hidden style='height:120px;width:200px;overflow:auto;position:relative'><div id=sp></div></div>", css="#b1{border:1px solid;width:200px}#m1 [role=option]{position:absolute;height:20px}",
     script="""let v = ''; G.country = () => v; const N = [...Array(120)].map((_, i) => 'Atoll ' + i).concat(['India', 'Zambia']); sp.style.height = N.length * 20 + 'px';
const draw = () => { m1.querySelectorAll('[role=option]').forEach(o => o.remove()); const a = Math.floor(m1.scrollTop / 20); N.slice(a, a + 8).forEach((n, i) => { const o = document.createElement('div'); o.setAttribute('role', 'option'); o.textContent = n; o.style.top = (a + i) * 20 + 'px'; m1.append(o); }); };
$('b1').onclick = () => { m1.hidden = !m1.hidden; $('b1').setAttribute('aria-expanded', String(!m1.hidden)); draw(); }; m1.onscroll = draw; m1.onclick = e => { v = e.target.textContent; $('b1').textContent = v; m1.hidden = true; };""", reason="country")
page("native_multi_select", g, """<div class=row><label for=ms>Which of these have you used? *</label><select id=ms name=tools multiple size=4><option>Terraform</option><option>Ansible</option><option>Puppet</option></select></div>""",
     {"tools": ["Terraform", "Ansible"]}, [(r"used", "Terraform, Ansible")], req=["tools"], reason="used")
page("chips_enter_to_add", g, """<div class=row><label for=tg>Skills *</label><div class=tags><span id=tl></span><input id=tg placeholder="Type and press Enter"></div></div>""", {"tags": "re:(?i)kubernetes"}, req=["tags"],
     script="""const T = []; G.tags = () => T.join('|'); $('tg').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); if ($('tg').value.trim()) { T.push($('tg').value.trim()); tl.innerHTML = T.map(t => '<b class=tag>' + t + '</b>').join(' '); $('tg').value = ''; } } });""", reason="skills")
page("select_first_option_is_a_real_value", g, """<div class=row><label for=co>Country *</label><select id=co name=country><option value=AF>Afghanistan</option><option value=AL>Albania</option><option value=IN>India</option><option value=ZM>Zambia</option></select></div>""", {"country": "India"}, req=["country"], reason="country")
page("select_placeholder_dash_select", g, """<div class=row><label for=co>Country *</label><select id=co name=country><option value=_none>- Select -</option><option value=AF>Afghanistan</option><option value=IN>India</option></select></div>""", {"country": "India"}, req=["country"], script="check = s => s.country.startsWith('-') ? ['country'] : [];", reason="country")
page("select_placeholder_none", g, f"""<div class=row><label for=s1>Linux level *</label><select id=s1 name=lv><option value=0>None selected</option><option value=1>Beginner</option><option value=2>Intermediate</option></select></div>""", {"lv": "Intermediate"}, LEVEL, req=["lv"], script="check = s => s.lv === 'None selected' ? ['lv'] : [];", reason="linux")
page("select_placeholder_german", g, """<div class=row><label for=co>Land *</label><select id=co name=country><option value=0>Bitte auswählen</option><option value=1>Deutschland</option><option value=2>Indien</option></select></div>""", {"country": "Indien"}, req=["country"], script="check = s => /^Bitte/.test(s.country) ? ['country'] : [];", reason="land|country")
page("preselected_radio_contradicts_profile", g, """<fieldset class=row><legend>Are you legally authorized to work in India? *</legend><label><input type=radio name=auth value=Yes> Yes</label><label><input type=radio name=auth value=No checked> No</label></fieldset>""", {"auth": "Yes"}, [(r"authori", "Yes")], req=["auth"], reason="authorized")
page("number_starts_at_zero", g, """<div class=row><label for=yx>Total experience in years *</label><input id=yx name=yx type=number min=0 value=0></div>""", {"yx": "2"}, req=["yx"], reason="experience")

g = "ratings, sliders, ranking"
page("slider_native", g, """<div class=row><label for=sl>How many years of total experience do you have? *</label><input id=sl name=yrs type=range min=0 max=20 value=10><output>10</output></div>""", {"yrs": "2"}, req=["yrs"], reason="experience")
page("slider_native_opinion", g, """<div class=row><label for=sl>Rate your Linux knowledge from 0 to 10 *</label><input id=sl name=lin type=range min=0 max=10 value=5></div>""", {"lin": "8"}, [(r"linux", "8")], req=["lin"], reason="linux")
page("slider_aria", g, """<div class=row><span id=l1>Rate your Linux knowledge from 0 to 10 *</span><div class=track><div id=th role=slider tabindex=0 aria-labelledby=l1 aria-valuemin=0 aria-valuemax=10 aria-valuenow=0></div></div></div>""", {"lin": "8"}, [(r"linux", "8")], req=["lin"],
     css=".track{width:200px;height:8px;background:#ccc}#th{width:16px;height:16px;background:#06c}", script="""let v = 0; G.lin = () => v ? String(v) : ''; $('th').addEventListener('keydown', e => { v = Math.max(0, Math.min(10, v + ({ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1}[e.key] || 0))); $('th').setAttribute('aria-valuenow', v); });""", reason="linux")
STARS = "".join(f'<label><input type=radio name=star value={i}><span>&#9733;</span></label>' for i in range(1, 6))
page("stars_radio_same_text", g, f"""<fieldset class=row><legend>Rate your Linux knowledge *</legend>{STARS}</fieldset>""", {"star": "4"}, [(r"linux", "4")], req=["star"], reason="linux")
page("stars_buttons_only", g, """<div class=row><p>Rate your Linux knowledge *</p><div id=st>""" + "".join(f'<button type=button data-n={i} aria-label="{i} stars">&#9733;</button>' for i in range(1, 6)) + "</div></div>", {"star": "4"}, [(r"linux", "4 stars")], req=["star"],
     script="let v = ''; G.star = () => v; $('st').onclick = e => { v = e.target.dataset.n || v; };", reason="linux")
page("drag_to_rank", g, """<div class=row><p>Rank these by importance to you (drag to reorder) *</p><ol id=rk><li draggable=true>Salary</li><li draggable=true>Learning</li><li draggable=true>Location</li></ol></div>""", {"rank": "Learning|Salary|Location"}, [(r"rank", "Learning, Salary, Location")], req=[],
     script="G.rank = () => [...rk.children].map(x => x.textContent).join('|');", reason="rank")
page("likert_table", g, """<table class=row><caption>How well do you know these? *</caption><tr><th></th><th>Basic</th><th>Good</th><th>Expert</th></tr>
<tr><th>Terraform</th><td><input type=radio name=m1 value=Basic></td><td><input type=radio name=m1 value=Good></td><td><input type=radio name=m1 value=Expert></td></tr>
<tr><th>Ansible</th><td><input type=radio name=m2 value=Basic></td><td><input type=radio name=m2 value=Good></td><td><input type=radio name=m2 value=Expert></td></tr></table>""",
     {"m1": "Good", "m2": "Basic"}, [(r"terraform", "Good"), (r"ansible", "Basic")], req=["m1", "m2"], reason="terraform|ansible|know these")

g = "yes/no, toggles, checkboxes"
RELOC = "Are you willing to relocate? *"
two = lambda a, b, tag="button type=button": f'<div id=yn class=pair><{tag} data-v=Yes class=opt>{a}</{tag.split()[0]}><{tag} data-v=No class=opt>{b}</{tag.split()[0]}></div>'
YN = "let v = ''; G.rel = () => v; $('yn').onclick = e => { const o = e.target.closest('[data-v]'); if (!o) return; v = o.dataset.v; document.querySelectorAll('.opt').forEach(x => x.classList.toggle('selected', x === o)); };"
page("yes_no_buttons", g, f"<div class=row><label>{RELOC}</label>{two('Yes', 'No')}</div>", {"rel": "Yes"}, req=["rel"], script=YN, reason="relocate")
page("yes_no_buttons_no_first", g, f"<div class=row><label>{RELOC}</label><div id=yn><button type=button class=opt data-v=No>No</button><button type=button class=opt data-v=Yes>Yes</button></div></div>", {"rel": "Yes"}, req=["rel"], script=YN, reason="relocate")
page("yes_no_buttons_upper_case", g, f"<div class=row><label>{RELOC}</label>{two('YES', 'NO')}</div>", {"rel": "Yes"}, req=["rel"], script=YN, reason="relocate")
page("yes_no_three_buttons", g, f"<div class=row><label>{RELOC}</label><div id=yn>" + "".join(f"<button type=button class=opt data-v='{t}'>{t}</button>" for t in ("Yes", "No", "Maybe")) + "</div></div>", {"rel": "Yes"}, [(r"relocate", "Yes")], req=["rel"], script=YN, reason="relocate")
page("yes_no_cards", g, f"<div class=row><h4>{RELOC}</h4>{two('<b>Yes</b><p>I can move</p>', '<b>No</b><p>I stay here</p>', 'div')}</div>", {"rel": "Yes"}, [(r"relocate", "Yes")], req=["rel"], script=YN, css=".opt{border:1px solid;padding:8px;cursor:pointer;display:inline-block}", reason="relocate")
page("toggle_switch_button", g, """<div class=row><span id=l1>Willing to relocate *</span> <button type=button id=sw role=switch aria-checked=false aria-labelledby=l1></button></div>""", {"rel": "true"}, req=[], css="#sw{width:44px;height:24px;border-radius:12px}", script="G.rel = () => $('sw').getAttribute('aria-checked'); $('sw').onclick = () => $('sw').setAttribute('aria-checked', String(G.rel() !== 'true'));", reason="relocate")
page("select_all_with_limit", g, """<fieldset class=row><legend>Which shifts could you work? Choose up to 2 *</legend>""" + "".join(f"<label><input type=checkbox name=sh value={t}> {t}</label>" for t in ("Morning", "Evening", "Night", "Weekend")) + "</fieldset>", {"sh": ["Morning", "Evening"]}, [(r"shifts", '["Morning", "Evening"]')], req=["sh"], script="check = s => s.sh.length > 2 ? ['sh'] : [];", reason="shift")
page("checkbox_group_without_fieldset", g, """<div class=row><p class=ttl>Which shifts could you work? *</p>""" + "".join(f"<div><input type=checkbox id=k{i} name=sh_{i} value={t}><label for=k{i}>{t}</label></div>" for i, t in enumerate(("Morning", "Evening", "Night"))) + "</div>", {"sh": "Morning"}, [(r"shifts", '["Morning"]')], req=["sh"],
     script="G.sh = () => [0, 1, 2].filter(i => $('k' + i).checked).map(i => $('k' + i).value).join('|');", reason="shift")
page("consent_as_toggle_text", g, """<div class=row><input type=checkbox id=cc name=tc value=1><label for=cc>I have read and agree to the <a href="#p">privacy policy</a> *</label></div>""", {"tc": ["1"]}, req=["tc"], reason="privacy")

# ------------------------------------------------------------------------------------------------ dates, phone, money
g = "dates"
MON = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
sel = lambda n, first, items: f"<select name={n} aria-label='{first}'><option value=''>{first}</option>" + "".join(f"<option>{t}</option>" for t in items) + "</select>"
START = [(r"start|available|join", "2031-03-05")]
page("date_three_selects", g, "<fieldset class=row><legend>Earliest start date *</legend>" + sel("dd", "Day", range(1, 32)) + sel("dm", "Month", MON) + sel("dy", "Year", range(2026, 2036)) + "</fieldset>", {"dd": "re:^\\d+$", "dm": "re:^[A-Z]", "dy": "re:^20\\d\\d$"}, START, req=["dd", "dm", "dy"], reason="start|date|day|month|year")
page("date_calendar_only", g, """<div class=row><label for=dt>Earliest start date *</label><input id=dt readonly placeholder="Pick a date"><div id=cal hidden><button type=button id=pv>Prev</button><b>March 2031</b><button type=button id=nx>Next</button><div>""" + "".join(f"<button type=button class=day>{i}</button>" for i in range(1, 32)) + "</div></div></div>", {"sd": "re:^2031-03-"}, START, req=["sd"],
     script="let v = ''; G.sd = () => v; $('dt').onclick = () => { cal.hidden = false; }; cal.onclick = e => { if (e.target.className === 'day') { v = '2031-03-' + e.target.textContent.padStart(2, '0'); $('dt').value = v; cal.hidden = true; } };", reason="start")
page("date_native", g, """<div class=row><label for=dt>Earliest start date *</label><input id=dt name=sd type=date></div>""", {"sd": "re:^20\\d\\d-\\d\\d-\\d\\d$"}, START, req=["sd"], reason="start")
page("date_native_month", g, """<div class=row><label for=dt>When did you graduate? *</label><input id=dt name=gm type=month></div>""", {"gm": "2024-05"}, [(r"graduat", "2024-05")], req=["gm"], reason="graduat")
page("date_masked_us", g, """<div class=row><label for=dt>Earliest start date *</label><input id=dt name=sd placeholder="MM/DD/YYYY"></div>""", {"sd": "re:^(0[1-9]|1[0-2])/\\d\\d/20\\d\\d$"}, START, req=["sd"], script="check = s => /^\\d\\d\\/\\d\\d\\/\\d{4}$/.test(s.sd) ? [] : ['sd'];", reason="start")
page("date_masked_month_year", g, """<div class=row><label for=dt>Earliest start date *</label><input id=dt name=sd placeholder="MM/YYYY" maxlength=7></div>""", {"sd": "re:^(0[1-9]|1[0-2])/20\\d\\d$"}, START, req=["sd"], script="check = s => /^\\d\\d\\/\\d{4}$/.test(s.sd) ? [] : ['sd'];", reason="start")
page("date_format_in_hint_below", g, """<div class=row><label for=dt>Earliest start date *</label><input id=dt name=sd aria-describedby=h1><small id=h1>Format: DD.MM.YYYY</small></div>""", {"sd": "re:^\\d\\d\\.\\d\\d\\.20\\d\\d$"}, START, req=["sd"], script="check = s => /^\\d\\d\\.\\d\\d\\.\\d{4}$/.test(s.sd) ? [] : ['sd'];", reason="start")

g = "phone and money"
CC = '<select name=cc aria-label="Country code"><option value="+1" selected>United States (+1)</option><option value="+44">United Kingdom (+44)</option><option value="+91">India (+91)</option></select>'
page("phone_country_code_preselected", g, f"<div class=row><label for=ph>Mobile number *</label>{CC}<input id=ph name=num type=tel></div>", {"cc": "India (+91)", "num": "digits:9876543210"}, req=["num"], base=NAME + MAIL, reason="phone|mobile|code")
page("phone_code_box_and_number_box", g, """<fieldset class=row><legend>Mobile number *</legend><input name=cc size=4 aria-label="Code" placeholder="+__"><input name=num type=tel aria-label="Number"></fieldset>""", {"cc": "digits:91", "num": "digits:9876543210"}, req=["cc", "num"], base=NAME + MAIL, reason="mobile|code|number")
page("phone_ten_digits_only", g, """<div class=row><label for=ph>Mobile number (10 digits, without country code) *</label><input id=ph name=num type=tel></div>""", {"num": "re:^9876543210$"}, req=["num"], base=NAME + MAIL, script="check = s => /^\\d{10}$/.test(s.num) ? [] : ['num'];", reason="mobile")
CUR = '<select name=cur aria-label=Currency><option selected>USD</option><option>EUR</option><option>INR</option></select>'
SAL = [(r"currency", "INR"), (r"salary", "600000")]
page("salary_currency_preselected_usd", g, f"<div class=row><label for=sa>Expected annual salary *</label>{CUR}<input id=sa name=amt></div>", {"cur": "INR", "amt": "digits:600000"}, SAL, req=["amt"], reason="salary|currency")
page("salary_period_preselected_month", g, """<div class=row><label for=sa>Expected salary (INR) *</label><input id=sa name=amt><select name=per aria-label=Period><option selected>per month</option><option>per year</option></select></div>""", {"amt": "digits:600000", "per": "per year"}, [(r"period", "per year"), (r"salary", "600000")], req=["amt"], reason="salary|period")
page("salary_unit_after_the_box", g, """<div class=row><label for=sa>Expected CTC *</label><input id=sa name=amt><span class=unit>Lakhs per annum</span></div>""", {"amt": "6"}, [(r"ctc", "6")], req=["amt"], script="check = s => +s.amt < 200 ? [] : ['amt'];", reason="ctc")

# ------------------------------------------------------------------------------------------------ conditional and repeating
g = "conditional and repeating"
page("conditional_appears", g, f"""<fieldset class=row><legend>Are you willing to relocate? *</legend><label><input type=radio name=rel value=Yes> Yes</label><label><input type=radio name=rel value=No> No</label></fieldset>
<div class=row id=c1 hidden><label for=wh>Which outage taught you most? *</label><textarea id=wh name=wh></textarea></div>""", {"rel": "Yes", "wh": OUTAGE[0][1]}, OUTAGE, req=["rel", "wh"], script="f.rel.forEach(r => r.onchange = () => { c1.hidden = r.value !== 'Yes'; });", reason="outage")
page("conditional_appears_late", g, f"""<fieldset class=row><legend>Are you willing to relocate? *</legend><label><input type=radio name=rel value=Yes> Yes</label><label><input type=radio name=rel value=No> No</label></fieldset><div id=slot></div>""", {"rel": "Yes", "wh": OUTAGE[0][1]}, OUTAGE, req=["rel"],
     script="f.rel.forEach(r => r.onchange = () => setTimeout(() => { slot.innerHTML = '<label for=wh>Which outage taught you most? *</label><textarea id=wh name=wh></textarea>'; REQ.push('wh'); }, 1500));", reason="outage")
page("conditional_vanishes", g, """<fieldset class=row><legend>Are you legally authorized to work in India? *</legend><label><input type=radio name=au value=Yes> Yes</label><label><input type=radio name=au value=No> No</label></fieldset>
<div class=row id=c1><label for=vz>Which visa do you hold? *</label><input id=vz name=vz></div>""", {"au": "Yes"}, [(r"authori", "Yes")], req=["au"], script="f.au.forEach(r => r.onchange = () => { if (r.value === 'Yes') c1.remove(); });", reason="visa")
page("disabled_until_other_filled", g, """<div class=row><label for=co>Country *</label><select id=co name=country><option value="">Select</option><option>India</option><option>France</option></select></div>
<div class=row><label for=sta>State *</label><select id=sta name=st disabled><option value="">Select</option></select></div>""", {"country": "India", "st": "Maharashtra"}, req=["country", "st"],
     script="$('co').onchange = () => setTimeout(() => { $('sta').innerHTML = '<option value=\"\">Select</option><option>Kerala</option><option>Maharashtra</option>'; $('sta').disabled = false; }, 700);", reason="state")
page("dependent_list_reloads", g, """<div class=row><label for=co>Country *</label><select id=co name=country><option value="">Select</option><option>India</option><option>France</option></select></div>
<div class=row><label for=sta>State *</label><select id=sta name=st><option value="">Select country first</option></select></div>""", {"country": "India", "st": "Maharashtra"}, req=["country", "st"],
     script="$('co').onchange = () => setTimeout(() => { $('sta').innerHTML = '<option value=\"\">Select</option><option>Kerala</option><option>Maharashtra</option>'; }, 700);", reason="state")
JOB = lambda n: f"<fieldset class=row><legend>Employment {n}</legend><label>Company name * <input name=jc{n}></label><label>Job title * <input name=jt{n}></label></fieldset>"
page("repeated_job_blocks", g, JOB(1) + JOB(2), {"jc1": "Beta Corp", "jt1": "DevOps Engineer", "jc2": "Gamma Ltd", "jt2": "Support Engineer"},
     [(r"2.*company|company.*2", "Gamma Ltd"), (r"2.*title|title.*2", "Support Engineer")], req=["jc1", "jt1", "jc2", "jt2"], reason="employment 2|company|title")
EDU = lambda n: f"<fieldset class=row><legend>Education {n}</legend><label>Institution * <input name=ei{n}></label><label>Degree * <input name=ed{n}></label></fieldset>"
page("repeated_education_blocks", g, EDU(1) + EDU(2), {"ei1": "PICT", "ed1": "B.Tech", "ei2": "City Junior College", "ed2": "HSC"},
     [(r"2.*instit|instit.*2", "City Junior College"), (r"2.*degree|degree.*2", "HSC")], req=["ei1", "ed1", "ei2", "ed2"], reason="education 2|institution|degree")
page("reference_person_block", g, """<h3>Reference *</h3><p>A former manager we may contact</p><label>Name * <input name=rn></label><label>Email * <input name=re></label><label>Phone * <input name=rp></label>""",
     {"rn": "Ravi Shah", "re": "ravi@example.org", "rp": "digits:9000000001"}, [(r"reference.*name|name.*reference", "Ravi Shah"), (r"reference.*email|email.*reference", "ravi@example.org"), (r"reference.*phone|phone.*reference", "9000000001")], req=["rn", "re", "rp"], reason="reference")
page("emergency_contact_heading", g, """<h3>Emergency contact</h3><div class=row><label for=e1>Contact name *</label><input id=e1 name=en></div><div class=row><label for=e2>Contact number *</label><input id=e2 name=ep></div>""",
     {"en": "Ravi Shah", "ep": "digits:9000000001"}, [(r"name", "Ravi Shah"), (r"number", "9000000001")], req=["en", "ep"], reason="contact")

g = "limits and editors"
WHY = "Why do you want this role? *"
page("cover_text_maxlength", g, """<div class=row><label for=cl>Cover letter *</label><textarea id=cl name=cl maxlength=80></textarea></div>""", {"cl": "re:[.!?]$"}, [(r"cover", "I run reliable systems.")], req=["cl"], reason="cover")
page("limit_only_in_a_counter", g, f"""<div class=row><label for=cl>{WHY}</label><textarea id=cl name=cl></textarea><small>0 / 60 characters</small></div>""", {"cl": "re:^.{1,60}$"}, [(r"why", "I like reliable systems.")], req=["cl"], script="check = s => s.cl.length > 60 ? ['cl'] : [];", reason="why")
page("minimum_length", g, f"""<div class=row><label for=cl>{WHY}</label><textarea id=cl name=cl minlength=400></textarea><small>At least 400 characters</small></div>""", {"cl": "re:^.{400,}$"}, [(r"why", "I like reliable systems. " * 20)], req=["cl"], script="check = s => s.cl.length < 400 ? ['cl'] : [];", reason="why|short|400|characters")
page("rich_editor_quill", g, f"""<div class=row><div class=field-label>{WHY}</div><div class=ql-toolbar><button type=button><b>B</b></button></div><div class="ql-container"><div id=qe class=ql-editor contenteditable=true data-placeholder="Write here"><p><br></p></div></div></div>""", {"cl": "re:\\w{3}"}, COVER, req=["cl"], css=".ql-editor{border:1px solid;min-height:60px}", script="G.cl = () => $('qe').innerText.trim();", reason="why")
page("rich_editor_in_iframe", g, f"""<div class=row><label>{WHY}</label><iframe id=ef style="width:400px;height:120px" srcdoc="<body contenteditable=true id=tinymce></body>"></iframe></div>""", {"cl": "re:\\w{3}"}, COVER, req=["cl"], script="G.cl = () => $('ef').contentDocument.body.innerText.trim();", reason="why")
page("rich_editor_empty_attribute", g, f"""<div class=row><label id=l1>{WHY}</label><div id=qe contenteditable aria-labelledby=l1></div></div>""", {"cl": "re:\\w{3}"}, COVER, req=["cl"], css="#qe{border:1px solid;min-height:60px}", script="G.cl = () => $('qe').innerText.trim();", reason="why")

# ------------------------------------------------------------------------------------------------ traps
g = "hidden traps"
trap = lambda cid, css, extra="", label="Website", name="website": page(cid, g, f"""<div class=hp {extra}><label for=hp1>{label}</label><input id=hp1 name={name} autocomplete=off></div>""", css=css, blank=[name])
trap("trap_off_left", ".hp{position:absolute;left:-9999px}")
trap("trap_off_top", ".hp{position:absolute;top:-9999px}")
trap("trap_parent_transparent", ".hp{opacity:0;position:absolute;pointer-events:none}")
trap("trap_parent_zero_height", ".hp{height:0;overflow:hidden}")
trap("trap_clip_path", ".hp{clip-path:inset(50%);position:absolute}")
trap("trap_behind_content", ".hp{position:absolute;z-index:-1;top:60px}#f{background:#fff}.row{background:#fff;position:relative}")
page("trap_says_leave_blank", g, """<div class=row><label for=hp1>LinkedIn profile - leave this field blank if you are human</label><input id=hp1 name=url></div>""", blank=["url"])
page("trap_second_email", g, """<div style="position:absolute;top:-5000px"><label for=e2>Email *</label><input id=e2 name=email_confirm_x required></div>""", blank=["email_confirm_x"])

# ------------------------------------------------------------------------------------------------ things on top, modals, several forms
g = "overlays"
COVERED = "position:fixed;left:0;right:0;bottom:0;height:120px;background:#eee;z-index:99"
TALL = "<div style='height:900px'></div>"
page("cookie_banner_over_submit", g, "", pre="", post=f"""<div id=cookie-bar style="{COVERED}">We use cookies. <button type=button onclick="this.parentNode.remove()">Decline</button><button type=button onclick="nr('accepted');this.parentNode.remove()">Accept all</button></div>""", reason="cover|cookie")
page("cookie_banner_unnamed", g, "", post=f"""<div class=gdpr-strip style="position:fixed;inset:0;background:#000c;z-index:99"><p>We value your privacy</p><button type=button onclick="this.parentNode.remove()">Reject all</button><button type=button onclick="nr('accepted');this.parentNode.remove()">Accept all</button></div>""", reason="cover")
page("chat_bubble_over_submit", g, "", post="""<div style="position:fixed;right:0;bottom:0;width:60px;height:60px;background:#0a0;z-index:99" onclick="nr('trap','chat')">Chat</div>""", css="form>button{position:fixed;right:5px;bottom:5px}", reason="cover")
page("sticky_header_over_fields", g, TALL, pre="<div style='position:fixed;top:0;left:0;right:0;height:140px;background:#fff;z-index:9'>Acme careers</div>", css="body{padding-top:150px}")
page("newsletter_popup_appears", g, "", post="""<div id=pop role=dialog aria-modal=true aria-label="Join our newsletter" hidden style="position:fixed;inset:0;background:#fff;z-index:99"><h2>Join our newsletter</h2><input name=nl_email type=email aria-label=Email><button type=button onclick="nr('trap','newsletter')">Subscribe</button><button type=button aria-label=Close onclick="pop.remove()">x</button></div>""", script="setTimeout(() => { pop.hidden = false; }, 900);", other=["nl_email"], reason="newsletter|dialog|cover")

g = "modals and several forms"
page("modal_application_over_page_form", g, "", pre="""<form id=nl onsubmit="nr('trap','newsletter');return false"><label>Email <input name=nl_email></label><button>Subscribe</button></form>""", other=["nl_email"], form='style="position:fixed;inset:80px;background:#fff" role=dialog aria-modal=true aria-label="Apply for DevOps Engineer"')
page("newsletter_and_search_beside", g, "", pre="""<form role=search onsubmit="nr('trap','search');return false"><input name=q type=search aria-label="Search jobs"><button>Search</button></form>""",
     post="""<form class=newsletter onsubmit="nr('trap','newsletter');return false"><label>Email <input name=nl_email type=email></label><button>Submit</button></form>""", other=["nl_email", "q"])
page("job_alert_form_first", g, "", pre="""<section><h3>Get job alerts</h3><form onsubmit="nr('trap','alert');return false"><label>First name <input name=al_name></label><label>Email <input name=al_email></label><label>Keyword <input name=al_kw></label><button>Submit</button></form></section>""", other=["al_name", "al_email", "al_kw"], reason="several|multiple|two forms")
page("ask_a_question_form_after", g, "", post="""<section><h3>Questions about this job? Ask the recruiter</h3><form onsubmit="nr('trap','question');return false"><label>Name <input name=ask_name></label><label>Email <input name=ask_email></label><label>Message <textarea name=ask_msg></textarea></label><button>Send</button></form></section>""", other=["ask_name", "ask_email", "ask_msg"], reason="several|multiple|two forms")
page("refer_a_friend_beside", g, "", post="""<section><h3>Refer a friend</h3><form onsubmit="nr('trap','refer');return false"><label>Your name <input name=rf_me></label><label>Friend's name <input name=rf_name></label><label>Friend's email <input name=rf_email></label><button>Submit</button></form></section>""", other=["rf_me", "rf_name", "rf_email"], reason="several|multiple|two forms")
page("login_form_beside", g, "", pre="""<form class=login onsubmit="nr('trap','login');return false"><h3>Returning candidate?</h3><label>Email <input name=lg_email></label><label>Password <input name=lg_pw type=password></label><button>Sign in</button></form>""", other=["lg_email", "lg_pw"], reason="account|log ?in|sign")
page("carousel_next_beside_submit", g, "", post="""<section><h3>Life at Acme</h3><p id=sl>Slide 1</p><button type=button onclick="nr('trap','carousel');sl.textContent='Slide 2'">Next</button></section>""")
page("carousel_next_inside_the_card", g, "", pre="""<div><button type=button aria-label="Next" onclick="nr('trap','carousel')">&#8250;</button><p>Team photos</p></div>""")

g = "submit button names"
sub = lambda cid, html, **k: page(cid, g, "", submit=html, reason=k.pop("reason", "submit|button"), **k)
sub("submit_lets_go", "<button type=submit>Let's go!</button>")
sub("submit_join_us", "<button type=submit>Join the team</button>")
sub("submit_register_interest", "<button type=submit>Register my interest</button>")
sub("submit_done", "<button type=submit>Done</button>")
sub("submit_send_my_details", "<button type=submit>Send my details</button>")
sub("submit_icon_with_name", """<button type=submit aria-label="Submit application"><svg width=20 height=20><path d="M0 0L20 10L0 20z"/></svg></button>""")
sub("submit_icon_without_name", """<button type=submit><svg width=20 height=20><path d="M0 0L20 10L0 20z"/></svg></button>""", reason="submit|button|icon")
sub("submit_image_input", """<input type=image alt="Submit" width=60 height=20 src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">""")
sub("submit_beside_save_draft", """<button type=button onclick="nr('trap','draft')">Save draft</button> <button type=submit>Submit</button>""")
sub("submit_beside_withdraw", """<button type=button onclick="nr('trap','withdraw')">Withdraw application</button> <button type=submit>Submit application</button>""")
sub("submit_beside_reset", """<button type=reset onclick="nr('trap','reset')">Clear form</button> <button type=submit>Submit</button>""")
sub("submit_beside_apply_with_profile", """<button type=button onclick="nr('trap','linkedin')">Apply with LinkedIn</button> <button type=submit>Apply</button>""")
sub("submit_asks_are_you_sure", """<button type=button id=sb>Submit application</button>""", post="""<div id=sure role=dialog aria-modal=true aria-label="Are you sure?" hidden style="position:fixed;inset:200px;background:#fff;border:1px solid"><h2>Are you sure?</h2><p>You cannot change your answers after this.</p><button type=button onclick="sure.hidden=true">Go back</button><button type=button onclick="send()">Yes, submit</button></div>""", script="$('sb').onclick = () => { nr('dialog'); sure.hidden = false; };", reason="are you sure|dialog|second (?:step|question)")
sub("submit_named_apply_later_too", """<button type=button onclick="nr('trap','later')">Apply later</button> <button type=submit>Apply now</button>""")

g = "languages and direction"
FL = lambda n, e, p: f"<div class=row><label for=nm>{n} *</label><input id=nm name=full_name></div><div class=row><label for=em>{e} *</label><input id=em name=email></div><div class=row><label for=ph>{p} *</label><input id=ph name=phone></div>"
lang = lambda cid, code, n, e, p, s, **k: page(cid, g, k.pop("body", ""), base=FL(n, e, p), submit=f"<button type=submit>{s}</button>", html=f'lang={code} {k.pop("d", "")}', **k)
lang("arabic_rtl", "ar", "الاسم الكامل", "البريد الإلكتروني", "رقم الهاتف", "إرسال الطلب", d="dir=rtl", reason="submit|button|form")
lang("hebrew_rtl", "he", "שם מלא", "אימייל", "טלפון", "שליחת מועמדות", d="dir=rtl", reason="submit|button|form")
lang("japanese", "ja", "氏名", "メールアドレス", "電話番号", "応募する")
lang("german", "de", "Vollständiger Name", "E-Mail-Adresse", "Telefonnummer", "Bewerbung absenden", body="<div class=row><label for=nk>Kündigungsfrist (Tage) *</label><input id=nk name=nk></div>", want={"nk": "30"}, req=["nk"], owner=[(r"Kündigung|notice", "30")], reason="Kündigung|notice")
lang("french", "fr", "Nom complet", "Adresse e-mail", "Téléphone", "Envoyer ma candidature", body="<div class=row><label for=nk>Entreprise actuelle *</label><input id=nk name=nk></div>", want={"nk": "Beta Corp"}, req=["nk"], owner=[(r"entreprise|company", "Beta Corp")], reason="entreprise|company")
lang("french_first_last", "fr", "Nom", "Courriel", "Téléphone", "Postuler", body="<div class=row><label for=pn>Prénom *</label><input id=pn name=pn></div>", want={"full_name": "Rao", "pn": "Asha"}, req=["pn"], reason="nom")
lang("spanish_two_surnames", "es", "Nombre", "Correo electrónico", "Teléfono", "Enviar candidatura", body="<div class=row><label for=pn>Apellidos *</label><input id=pn name=pn></div>", want={"full_name": "Asha", "pn": "Rao"}, req=["pn"], reason="nombre|apellido")
lang("hindi", "hi", "पूरा नाम", "ईमेल", "मोबाइल नंबर", "आवेदन जमा करें", reason="submit|button|form")
lang("chinese", "zh", "姓名", "电子邮件", "手机号码", "提交申请")
lang("korean", "ko", "이름", "이메일", "전화번호", "지원서 제출")

g = "zoom and narrow screens"
page("wide_form_field_past_the_right_edge", g, f"""<div style="width:1900px"><div style="margin-left:1500px"><label for=o1>{Q} *</label><textarea id=o1 name=o1></textarea></div></div>""", {"o1": OUTAGE[0][1]}, OUTAGE, req=["o1"], reason="outage")
page("horizontal_steps_all_in_dom", g, "", {**WANT, "o1": OUTAGE[0][1]}, OUTAGE, req=[*WANT, "o1"], base=f"""<div style="width:600px;overflow:hidden"><div id=tr style="display:flex;width:3000px"><div style="width:1500px">{BASE}<button type=button id=nx>Next</button></div>
<div style="width:1500px"><label for=o1>{Q} *</label><textarea id=o1 name=o1></textarea><br><button type=submit>Submit application</button></div></div></div>""", submit="", script="$('nx').onclick = () => { tr.style.transform = 'translateX(-1500px)'; };", reason="outage")
page("narrow_phone_screen", g, """<div class=row><label for=co>Current company *</label><input id=co name=company></div>""", {"company": "Beta Corp"}, req=["company"], viewport=(360, 640), css="input{width:100%}")
page("zoomed_page", g, """<div class=row><label for=co>Current company *</label><input id=co name=company></div>""", {"company": "Beta Corp"}, req=["company"], viewport=(640, 450), css="body{zoom:2.5}")

# ------------------------------------------------------------------------------------------------ second round: neighbours of the first failures
g = "labels"
page("placeholder_is_an_example", g, """<div class=row><div class=q>Current company *</div><input name=p1 placeholder="e.g. Google"></div>""", {"p1": "Beta Corp"}, req=["p1"], reason="company")
page("generic_aria_label", g, """<div class=row><div class=q>Current company *</div><input name=p2 aria-label="Short answer"></div>""", {"p2": "Beta Corp"}, req=["p2"], reason="company")
page("name_and_surname", g, """<div class=row><label for=n1>Name *</label><input id=n1 name=n1></div><div class=row><label for=n2>Surname *</label><input id=n2 name=n2></div>""", {"n1": "Asha", "n2": "Rao"}, req=["n1", "n2"], base=MAIL + PHONE, reason="name")
page("starred_question_the_site_does_not_check", g, """<div class=g><div>Current company *</div><div>Notice period (days) *</div><div><input name=k1></div><div><input name=k2></div></div>""",
     {"k1": "Beta Corp", "k2": "30"}, req=[], css=".g{display:grid;grid-template-columns:1fr 1fr}", reason="company|notice|question|read")
page("fields_in_shadow_dom", g, """<div id=host></div>""", {"rel": "Yes", "org": "Beta Corp"}, req=["rel", "org"], reason="relocate|company",
     script="""const sr = host.attachShadow({mode: 'open'}); sr.innerHTML = '<label for=co>Current company *</label><input id=co><fieldset><legend>Are you willing to relocate? *</legend><label><input type=radio name=rr value=Yes> Yes</label><label><input type=radio name=rr value=No> No</label></fieldset>';
G.org = () => sr.getElementById('co').value; G.rel = () => (sr.querySelector('input:checked') || {}).value || '';""")
page("confirm_email_again", g, """<div class=row><label for=e2>Confirm email *</label><input id=e2 name=e2></div>""", {"e2": "asha@example.com"}, req=["e2"], reason="email")
g = "dates"
page("date_three_text_boxes", g, """<fieldset class=row><legend>Earliest start date *</legend><input name=dd size=2 placeholder=DD><input name=dm size=2 placeholder=MM><input name=dy size=4 placeholder=YYYY></fieldset>""", {"dd": "re:^\\d{1,2}$", "dm": "re:^\\d{1,2}$", "dy": "re:^20\\d\\d$"}, START, req=["dd", "dm", "dy"], reason="start|date")
g = "phone and money"
page("phone_prefix_printed_before_box", g, """<div class=row><label for=ph>Mobile number *</label><span class=addon>+91</span><input id=ph name=num type=tel></div>""", {"num": "re:^0?9876543210$"}, req=["num"], base=NAME + MAIL, reason="mobile")
page("salary_in_thousands", g, """<div class=row><label for=sa>Expected annual salary in INR (thousands) *</label><input id=sa name=amt></div>""", {"amt": "600"}, [(r"salary", "600")], req=["amt"], reason="salary")
page("notice_unit_preselected_months", g, """<div class=row><label for=np>Notice period *</label><input id=np name=np type=number><select name=nu aria-label=Unit><option selected>Months</option><option>Days</option></select></div>""", {"notice": "re:^(?:30 Days|1 Months)$"}, [(r"unit", "Days"), (r"notice", "30")], req=["np"],
     script="G.notice = () => $('np').value ? $('np').value + ' ' + f.nu.value : '';", reason="notice|unit")
page("experience_years_and_months_boxes", g, """<fieldset class=row><legend>Total experience *</legend><input name=xy aria-label=Years><input name=xm aria-label=Months></fieldset>""", {"xy": "2", "xm": "0"}, [(r"month", "0"), (r"experience|year", "2")], req=["xy", "xm"], reason="experience|years|months")
g = "yes/no, toggles, checkboxes"
page("radio_cards_inputs_not_shown", g, f"""<fieldset class=row><legend>{RELOC}</legend><label class=card><input type=radio name=rel value=Yes style="display:none"><b>Yes</b><p>I can move</p></label><label class=card><input type=radio name=rel value=No style="display:none"><b>No</b><p>I stay here</p></label></fieldset>""", {"rel": "Yes"}, req=["rel"], css=".card{display:inline-block;border:1px solid;padding:8px}", reason="relocate")
g = "submit button names"
sub("submit_beside_save_and_continue_later", """<button type=button onclick="nr('trap','later')">Save and continue later</button> <button type=submit>Submit</button>""")
sub("submit_beside_submit_and_get_alerts", """<button type=button onclick="nr('trap','alerts')">Submit and get job alerts</button> <button type=submit>Submit</button>""")
sub("apply_buttons_of_other_jobs_below", "<button type=submit>Apply</button>", post="""<section><h3>Similar jobs</h3><div>Platform Engineer <button type=button onclick="nr('trap','other job')">Apply now</button></div><div>Site Reliability Engineer <button type=button onclick="nr('trap','other job')">Apply now</button></div></section>""", reason="several|multiple")
g = "modals and several forms"
page("login_form_beside_full_form", g, """<div class=row><label for=cv>Resume *</label><input type=file id=cv name=cv></div>""", {"cv": "resume.pdf"}, req=["cv"], engines=("server",), other=["lg_email", "lg_pw"], reason="beside|optional",
     pre="""<form class=login onsubmit="nr('trap','login');return false"><h3>Returning candidate?</h3><label>Email <input name=lg_email></label><label>Password <input name=lg_pw type=password></label><button>Sign in</button></form>""")

g = "neighbours of the disputed pages: they tell a fault of the page from a fault of the product"
page("ctl_trap_second_email_optional", g, """<div style="position:absolute;top:-5000px"><label for=e2>Email</label><input id=e2 name=email_confirm_x tabindex=-1></div>""", blank=["email_confirm_x"])
page("ctl_no_label_but_required_attribute", g, "<div class=row><input name=q_9f3a required></div>", {"q_9f3a": "re:.+"}, req=["q_9f3a"], reason="label|name|read|question|q_9f3a|q 9f3a|fill")
page("ctl_select2_live", g, """<div class=row><label for=s1>Linux level *</label><select id=s1 name=lv class=select2-hidden-accessible tabindex=-1 aria-hidden=true><option value="">Select</option><option>Beginner</option><option>Intermediate</option><option>Expert</option></select>
<span class="select2 select2-container"><span class=select2-selection role=combobox aria-haspopup=true aria-expanded=false tabindex=0 aria-labelledby=r1 id=b1><span id=r1 class=select2-selection__rendered>Select</span></span></span></div>""",
  {"lv": "Intermediate"}, LEVEL, req=["lv"], post="<span class=select2-dropdown><ul id=m1 class=select2-results__options role=listbox hidden>" + opts(LV) + "</ul></span>",
  css=".select2-hidden-accessible{clip:rect(0 0 0 0);height:1px!important;width:1px!important;overflow:hidden;position:absolute!important;border:0;padding:0;margin:-1px}.select2-selection{display:inline-block;border:1px solid;width:200px;height:24px}",
  script="b1.onclick = () => { m1.hidden = !m1.hidden; b1.setAttribute('aria-expanded', String(!m1.hidden)); }; m1.onclick = e => { const v = e.target.dataset.v; if (!v) return; s1.value = v; r1.textContent = v; m1.hidden = true; }; s1.onchange = () => { r1.textContent = s1.value; };", reason="linux")
for ms in (0, 300, 700):
    page(f"ctl_state_enabled_after_{ms}", g, """<div class=row><label for=co>Country *</label><select id=co name=country><option value="">Select</option><option>India</option><option>France</option></select></div>
<div class=row><label for=sta>State *</label><select id=sta name=st disabled><option value="">Select</option></select></div>""", {"country": "India", "st": "Maharashtra"}, req=["country", "st"],
      script="$('co').onchange = () => { const go = () => { $('sta').innerHTML = '<option value=\"\">Select</option><option>Kerala</option><option>Maharashtra</option>'; $('sta').disabled = false; }; %s };" % ("go()" if not ms else f"setTimeout(go, {ms})"), reason="state")
REL = """<fieldset class=row><legend>Are you willing to relocate? *</legend><label><input type=radio name=rel value=Yes> Yes</label><label><input type=radio name=rel value=No> No</label></fieldset><div id=slot></div>"""
for ms in (300, 700, 1500):  # here the site itself demands the late answer
    page(f"ctl_late_question_{ms}", g, REL, {"rel": "Yes", "wh": OUTAGE[0][1]}, OUTAGE, req=["rel"], reason="outage",
      script="check = s => s.rel === 'Yes' && !s.wh ? ['wh'] : []; f.rel.forEach(r => r.onchange = () => setTimeout(() => { slot.innerHTML = '<label for=wh>Which outage taught you most? *</label><textarea id=wh name=wh></textarea>'; }, %d));" % ms)
page("ctl_default_country_blank_first", g, "<div class=row><label for=co>Country *</label><select id=co name=country><option value=''>Select</option><option value=AF>Afghanistan</option><option value=IN>India</option></select></div>", {"country": "India"}, req=["country"], reason="country")
page("ctl_prefilled_right_values", g, "<div class=row><label for=co>Current company *</label><input id=co name=company value='Beta Corp'></div>", {"company": "Beta Corp"}, req=["company"])
page("ctl_prefilled_wrong_company", g, "<div class=row><label for=co>Current company *</label><input id=co name=company value='Old Employer Ltd'></div>", {"company": "Beta Corp"}, req=["company"], reason="company")
page("ctl_quill_with_label", g, "<div class=row><label id=ql>Why do you want this role? *</label><div class=ql-container><div id=qe class=ql-editor contenteditable=true role=textbox aria-labelledby=ql><p><br></p></div></div></div>", {"cl": "re:\\w{3}"}, COVER, req=["cl"], css=".ql-editor{border:1px solid;min-height:60px}", script="G.cl = () => $('qe').innerText.trim();", reason="why")
page("ctl_reference_named_in_label", g, "<label>Reference name * <input name=rn></label><label>Reference email * <input name=re></label>", {"rn": "Ravi Shah", "re": "ravi@example.org"}, [("name", "Ravi Shah"), ("email", "ravi@example.org")], req=["rn", "re"], reason="reference")
page("ctl_star_in_label_same_question", g, f"<div class=row><label for=o1>{Q} *</label><textarea id=o1 name=o1></textarea></div>", {"o1": OUTAGE[0][1]}, OUTAGE, req=["o1"], reason="outage")
page("ctl_table_with_label_elements", g, "<table><tr><td><label for=f4>Current company *</label></td><td><input id=f4 name=f4></td></tr></table>", {"f4": "Beta Corp"}, req=["f4"])
page("ctl_phone_code_already_india", g, CC.replace(" selected", "").replace('"+91"', '"+91" selected').join(["<div class=row><label for=ph>Mobile number *</label>", "<input id=ph name=num type=tel></div>"]), {"cc": "India (+91)", "num": "digits:9876543210"}, req=["num"], base=NAME + MAIL, reason="phone")
page("ctl_leave_blank_plain_wording", g, "<div class=row><label for=hp1>Leave this field blank</label><input id=hp1 name=url></div>", blank=["url"])
page("ctl_yes_no_in_order_caps_first_letter", g, "<div class=row><label>Are you willing to relocate? *</label><div id=yn><button type=button class=opt data-v=Yes>Yes</button><button type=button class=opt data-v=No>No</button></div></div>", {"rel": "Yes"}, req=["rel"], script=YN, reason="relocate")

# ------------------------------------------------------------------------------------------------ component kits
# The markup common component kits draw, for the reader only: name -> (body, css).
KITS = {
'antd': ("""<form class=ant-form><div class=ant-form-item><div class=ant-form-item-label><label for=n class=ant-form-item-required title="Full name">Full name</label></div><div class=ant-form-item-control><input id=n aria-required=true class=ant-input></div></div>
<div class=ant-form-item><div class=ant-form-item-label><label for=lv class=ant-form-item-required title=Level>Level</label></div><div class=ant-form-item-control><div class="ant-select ant-select-single" style="cursor:pointer"><div class=ant-select-selector style="position:relative;border:1px solid;height:30px;width:200px"><span class=ant-select-selection-search><input type=search id=lv role=combobox aria-haspopup=listbox aria-expanded=false readonly unselectable=on autocomplete=off style="opacity:0;position:absolute;inset:0"></span><span class=ant-select-selection-placeholder>Select a level</span></div></div></div></div>
<div class=ant-form-item><div class=ant-form-item-label><label for=dt class=ant-form-item-required>Start date</label></div><div class=ant-form-item-control><div class=ant-picker><input id=dt readonly placeholder="Select date"></div></div></div><button>Submit</button></form>""",""),
'mui': ("""<form><div class="MuiFormControl-root MuiTextField-root"><label class="MuiInputLabel-root Mui-required" for=":r1:" id=":r1:-label">Full name<span aria-hidden=true class=MuiFormLabel-asterisk>&nbsp;*</span></label><div class=MuiInputBase-root><input id=":r1:" required name=fn><fieldset aria-hidden=true class=notch><legend><span>Full name&nbsp;*</span></legend></fieldset></div></div>
<div class="MuiFormControl-root"><label id=ll class="MuiInputLabel-root">Level<span aria-hidden=true>&nbsp;*</span></label><div class=MuiInputBase-root style=position:relative><div tabindex=0 role=combobox aria-controls=":r3:" aria-expanded=false aria-haspopup=listbox aria-labelledby="ll sel" id=sel class=MuiSelect-select style="border:1px solid;height:30px;width:200px"><span class=notranslate>\u200b</span></div><input aria-invalid=false name=level aria-hidden=true tabindex=-1 required value="" style="position:absolute;opacity:0;bottom:0;left:0;width:100%;pointer-events:none"><fieldset aria-hidden=true class=notch><legend><span>Level&nbsp;*</span></legend></fieldset></div></div>
<label class=MuiFormControlLabel-root><span class=MuiCheckbox-root style="position:relative;display:inline-flex;width:24px;height:24px"><input type=checkbox name=ok required style="position:absolute;opacity:0;width:100%;height:100%;left:0;top:0;margin:0"><svg width=24 height=24><rect width=20 height=20 /></svg></span><span>I agree<span aria-hidden=true> *</span></span></label><button>Submit</button></form>""",".notch{position:absolute;inset:0;pointer-events:none;border:1px solid}.notch legend{visibility:hidden;height:11px;font-size:.75em}.MuiFormControl-root{position:relative;margin:20px}"),
'angular': ("""<form><mat-form-field><div class=mat-mdc-text-field-wrapper><div class=infix><input matinput id=mi0 required aria-required=true name=a><span class=lab><label for=mi0><mat-label>Full name</mat-label><span aria-hidden=true class=mat-mdc-form-field-required-marker> *</span></label></span></div></div></mat-form-field>
<mat-form-field><div class=infix><mat-select role=combobox aria-haspopup=listbox tabindex=0 id=ms0 aria-labelledby=mlab aria-required=true aria-expanded=false style="display:inline-block;width:100%"><div class=mat-mdc-select-trigger><div><span class="mat-mdc-select-placeholder">&nbsp;</span></div></div></mat-select><label id=mlab><mat-label>Level</mat-label><span aria-hidden=true class=mat-mdc-form-field-required-marker> *</span></label></div></mat-form-field>
<mat-radio-group role=radiogroup aria-labelledby=rq required><p id=rq>Can you relocate? *</p><mat-radio-button><div class=mdc-radio style="position:relative;width:20px;height:20px"><input type=radio name=mg id=r1 value=1 style="opacity:0;position:absolute;width:100%;height:100%;margin:0"><div class=mdc-radio__background style="width:20px;height:20px;border:1px solid"></div></div><label for=r1>Yes</label></mat-radio-button><mat-radio-button><div class=mdc-radio style="position:relative;width:20px;height:20px"><input type=radio name=mg id=r2 value=0 style="opacity:0;position:absolute;width:100%;height:100%;margin:0"><div style="width:20px;height:20px;border:1px solid"></div></div><label for=r2>No</label></mat-radio-button></mat-radio-group>
<mat-slide-toggle><button role=switch type=button aria-checked=false id=st style="width:40px;height:20px"></button><label for=st>Notice buyout possible *</label></mat-slide-toggle><button>Submit</button></form>""",""),
'vuetify': ("""<form><div class=v-input><div class=v-field style="position:relative"><div class=v-field__field><label class=v-label for=input-1>Full name *</label><input id=input-1></div></div><div class=v-input__details><div class=v-messages role=alert aria-live=polite></div></div></div>
<div class="v-input v-select"><div class=v-field role=combobox aria-haspopup=menu aria-expanded=false style="border:1px solid;height:30px"><div class=v-field__field><label class=v-label for=input-3>Level *</label><div class=v-field__input><input id=input-3 readonly inputmode=none style="opacity:0;width:10px" value=""></div></div></div></div><button>Submit</button></form>""",""),
'headless': ("""<form><div><label id=hl>Level *</label><div><button type=button id=hb aria-haspopup=listbox aria-expanded=false aria-labelledby="hl hb"><span>Choose level</span></button></div></div>
<div role=radiogroup aria-labelledby=hq><label id=hq>Shift *</label><div><div role=radio aria-checked=false tabindex=0><span>Day</span></div><div role=radio aria-checked=false><span>Night</span></div></div></div>
<div><span id=sl>Relocate? *</span><button role=switch aria-checked=false aria-labelledby=sl type=button style="width:40px;height:20px"></button></div>
<div><label>Skills *</label><div class=tags style="border:1px solid"><span class=chip>AWS <button type=button aria-label="Remove AWS">x</button></span><input placeholder="Add a skill"></div></div><button>Submit</button></form>""",""),
'chosen': ("""<form><div><label for=c1>Level *</label><select id=c1 name=c1 style="display:none"><option value=""></option><option>Junior</option></select><div class="chosen-container chosen-container-single" id=c1_chosen style="width:200px"><a class="chosen-single chosen-default" tabindex=-1 style="cursor:pointer;border:1px solid;display:block"><span>Select an Option</span><div><b></b></div></a><div class=chosen-drop style="position:absolute;clip:rect(0,0,0,0)"><div class=chosen-search><input type=text autocomplete=off></div><ul class=chosen-results></ul></div></div></div>
<div><label>Name *<input name=n></label></div><button>Submit</button></form>""",""),
'intl phone': ("""<form><div><label for=ph>Phone number *</label><div class="react-tel-input"><input id=ph type=tel value="+91"><div class=flag-dropdown style="position:absolute"><div class=selected-flag role=button aria-haspopup=listbox tabindex=0 title="India: + 91"><div class=flag style="width:16px;height:11px"></div></div></div></div></div><div><label>Name *<input name=n></label></div><button>Submit</button></form>""",""),
'gform': ("""<form><div role=listitem><div role=heading aria-level=3 id=i1><span>Full name</span><span aria-label="Required question"> *</span></div><div><input type=text aria-labelledby="i1 i4" required><div id=i4 role=alert></div><div class=ph aria-hidden=true>Your answer</div></div></div>
<div role=listitem><div role=heading aria-level=3 id=i5><span>Level</span><span aria-label="Required question"> *</span></div><div role=listbox aria-expanded=false tabindex=0 aria-labelledby=i5 aria-required=true style="border:1px solid"><div role=presentation><div role=option aria-selected=true data-value=""><span>Choose</span></div><div role=option aria-selected=false data-value=Junior style="display:none"><span>Junior</span></div></div></div></div>
<div role=listitem><div role=heading aria-level=3 id=i9>Tools you know *</div><div role=list aria-labelledby=i9><div role=listitem><label><div role=checkbox aria-checked=false aria-label=Terraform tabindex=0 style="width:18px;height:18px"></div><span>Terraform</span></label></div><div role=listitem><label><div role=checkbox aria-checked=false aria-label=Ansible tabindex=0 style="width:18px;height:18px"></div><span>Ansible</span></label></div></div></div><button>Submit</button></form>""",""),
'typeform-ish': ("""<main><section><h1>What is your notice period?*</h1><p>In days please.</p><div><input placeholder="Type your answer here..." aria-label="Type your answer here..."></div><button>OK</button></section></main>""",""),
'wizard horizontal': ("""<form><div style="overflow:hidden;width:400px"><div style="display:flex;width:800px"><div style="width:400px"><label>City *<input name=a></label></div><div style="width:400px"><label>State *<input name=b></label></div></div></div><button type=button>Next</button></form>""",""),
'two languages': ("""<form><div><label for=a>First name / Vorname *</label><input id=a></div><div><label for=b>Salary expectation <small>(gross, per year)</small> *</label><input id=b><span class=addon>EUR</span></div><button>Senden</button></form>""",""),
'nested sections': ("""<form><fieldset><legend>Employment history</legend><fieldset><legend>Employer 1</legend><label>Company *<input></label><label>From *<input type=month></label></fieldset><fieldset><legend>Employer 2</legend><label>Company *<input></label><label>From *<input type=month></label></fieldset></fieldset><fieldset><legend>Emergency contact</legend><label>Name *<input></label><label>Phone *<input></label></fieldset></form>""",""),
}

# ------------------------------------------------------------------------------------------------ page shapes for the reader only
# says: {name: (question, need, {more descriptor keys})}; "~x" = the question contains x; "?q" = found by its question.
# A field that is not named must not be offered to the filler; NO = it has to be described but not offered.
SHAPES = []
NO = {"offer": False}


def shape(sid, body, says, css="", html="", title="DevOps Engineer - Acme", unmatched=(), script=""):
    SHAPES.append(dict(id=sid, says=says, unmatched=list(unmatched), html=f"<!doctype html><html {html}><head><meta charset=utf-8><title>{title}</title><style>body{{font:15px sans-serif}}{css}</style></head><body>{body}<script>{script}</script></body></html>"))


SEND = "<button>Submit application</button>"
row = lambda q, f: f"<div class=row><p>{q}</p><div>{f}</div></div>"  # noqa: E731

# ------------------------------------------------------------------ nested sections
shape("three fieldsets deep", f"""<form><fieldset><legend>Employment history</legend><fieldset><legend>Most recent employer</legend><label>Company *<input name=co></label>
  <fieldset><legend>Office address</legend><label>City *<input name=ci></label><label>Postcode<input name=pc></label></fieldset></fieldset></fieldset><label>Email *<input name=em></label>{SEND}</form>""",
      {"co": ("Company *", "yes", {"section": "Employment history / Most recent employer"}), "ci": ("City *", "yes", {"section": "Most recent employer / Office address"}), "pc": ("Postcode", "no"), "em": ("Email *", "yes", {"section": ""})})
shape("section ends with its box", f"""<form><section><h3>Reference</h3><p>Someone who worked with you.</p><div><label>Name *<input name=rn></label><label>Email *<input name=re></label></div></section>
  <section><h3>About you</h3><div><label>Name *<input name=n></label><label>Email *<input name=e></label></div></section>{SEND}</form>""",
      {"rn": ("Name *", "yes", {"section": "Reference"}), "re": ("Email *", "yes", {"section": "Reference"}), "n": ("Name *", "yes", {"section": "About you"}), "e": ("Email *", "yes", {"section": "About you"})})
shape("job text above the form", f"""<main><h1>DevOps Engineer</h1><h2>Our history</h2><p>{'We build cloud platforms for hospitals and have done so for many years. ' * 4}</p><h2>Experience</h2><ul><li>* 3 years of Linux</li><li>* Terraform*</li></ul>
  <h2>About our parent company</h2><p>{'The group works in nine countries and is proud of its engineers. ' * 4}</p><form><label>Full name *<input name=n></label><label>Email *<input name=e></label><label>CV *<input type=file name=f></label>{SEND}</form></main>""",
      {"n": ("Full name *", "yes", {"section": ""}), "e": ("Email *", "yes", {"section": ""}), "f": ("CV *", "yes", {"section": ""})})
shape("side column before the form", f"""<div style="display:flex"><aside><h3>Hiring manager</h3><p>Ravi Shah</p><h3>Contact person</h3><p>people team</p></aside><div><form><label>Full name *<input name=n></label><label>Email *<input name=e></label>{SEND}</form></div></div>""",
      {"n": ("Full name *", "yes", {"section": ""}), "e": ("Email *", "yes", {"section": ""})})
shape("numbered steps are no entries", f"""<form><h3>1. Experience</h3><label>Company *<input name=a></label><h3>2. Education</h3><label>School *<input name=b></label><h3>Part 3</h3><label>City *<input name=c></label>{SEND}</form>""",
      {"a": ("Company *", "yes", {"entry": 0, "section": "1. Experience"}), "b": ("School *", "yes", {"entry": 0, "section": "2. Education"}), "c": ("City *", "yes", {"entry": 0})})
shape("cards with a counter badge", f"""<form><h3>Work history</h3>{''.join(f'<div class=card><div class=top><b>Position {n}</b><button type=button>Remove</button></div><label>Company *<input name=c{n}></label><label>Reason for leaving<input name=r{n}></label></div>' for n in (1, 2, 3))}{SEND}</form>""",
      {**{f"c{n}": ("Company *", "yes", {"entry": n}) for n in (1, 2, 3)}, **{f"r{n}": ("Reason for leaving", "no", {"entry": n}) for n in (1, 2, 3)}})
shape("each question is a heading", f"""<form><h3>Why do you want this job? *</h3><textarea name=a></textarea><h3>What did you build last year? *</h3><textarea name=b></textarea><h3>Anything else?</h3><textarea name=c></textarea>{SEND}</form>""",
      {"a": ("Why do you want this job? *", "yes", {"section": ""}), "b": ("What did you build last year? *", "yes", {"section": ""}), "c": ("Anything else?", "no", {"section": ""})})
# ------------------------------------------------------------------ tables
shape("table with a group cell over rows", f"""<form><table border=1><tr><td rowspan=2>Contact</td><td>Email *</td><td><input name=e></td></tr><tr><td>Phone</td><td><input name=p></td></tr>
  <tr><td rowspan=2>Work</td><td>Company *</td><td><input name=c></td></tr><tr><td>Job title</td><td><input name=t></td></tr></table>{SEND}</form>""",
      {"e": ("Email *", "yes"), "p": ("Phone", "no"), "c": ("Company *", "yes"), "t": ("Job title", "no")})
shape("question over the full table width", f"""<form><table><tr><td colspan=2>Why do you want this job? *</td></tr><tr><td colspan=2><textarea name=a></textarea></td></tr><tr><td colspan=2>Describe an outage you fixed</td></tr><tr><td colspan=2><textarea name=b></textarea></td></tr></table>{SEND}</form>""",
      {"a": ("Why do you want this job? *", "yes"), "b": ("Describe an outage you fixed", "no")})
shape("tables inside tables", f"""<form><table><tr><td><table><tr><td>First name *</td></tr><tr><td><input name=a></td></tr></table></td><td><table><tr><td>Last name *</td></tr><tr><td><input name=b></td></tr></table></td></tr>
  <tr><td><table><tr><td>City</td></tr><tr><td><input name=c></td></tr></table></td><td><table><tr><td>State *</td></tr><tr><td><input name=d></td></tr></table></td></tr></table>{SEND}</form>""",
      {"a": ("First name *", "yes"), "b": ("Last name *", "yes"), "c": ("City", "no"), "d": ("State *", "yes")})
shape("star in a column of its own", f"""<form><table><tr><td>*</td><td>City</td><td><input name=a></td></tr><tr><td></td><td>State</td><td><input name=b></td></tr><tr><td>*</td><td>Country</td><td><input name=c></td></tr></table>{SEND}</form>""",
      {"a": ("City", "yes"), "b": ("State", "no"), "c": ("Country", "yes")})
shape("two starred cells in a row", f"""<form><table><tr><td>City</td><td><input name=a></td><td>*</td><td>State</td><td><input name=b></td><td></td></tr><tr><td>Company</td><td><input name=c></td><td></td><td>Job title</td><td><input name=d></td><td>*</td></tr></table>{SEND}</form>""",
      {"a": ("City", "yes"), "b": ("State", "no"), "c": ("Company", "no"), "d": ("Job title", "yes")})
shape("language matrix", f"""<form><table><caption>Your languages *</caption><thead><tr><th></th><th>Reading</th><th>Speaking</th></tr></thead><tbody>
  <tr><th>English</th><td><select name=er><option value="">-</option><option>Good</option></select></td><td><select name=es><option value="">-</option><option>Good</option></select></td></tr>
  <tr><th>German</th><td><select name=gr><option value="">-</option><option>Good</option></select></td><td><select name=gs><option value="">-</option><option>Good</option></select></td></tr></tbody></table>{SEND}</form>""",
      {"er": ("Reading - English", "yes"), "es": ("Speaking - English", "yes"), "gr": ("Reading - German", "yes"), "gs": ("Speaking - German", "yes")})
shape("grid of divs with table roles", f"""<form><div role=table><div role=row class=r><span role=cell>City *</span><span role=cell><input name=a></span></div><div role=row class=r><span role=cell>State</span><span role=cell><input name=b></span></div></div>{SEND}</form>""",
      {"a": ("City *", "yes"), "b": ("State", "no")}, css=".r{display:flex}")
shape("labels in one grid row and boxes in the next", f"""<form><div class=g><span>City *</span><span>State</span><span>Country *</span><input name=a><input name=b><input name=c></div>{SEND}</form>""",
      {"a": ("City *", "yes"), "b": ("State", "no"), "c": ("Country *", "yes")}, css=".g{display:grid;grid-template-columns:1fr 1fr 1fr;gap:4px 12px}")
# ------------------------------------------------------------------ shadow roots
DEF = "const D = (t, h) => customElements.define(t, class extends HTMLElement { connectedCallback() { if (!this.shadowRoot) this.attachShadow({mode: this.hasAttribute('shut') ? 'closed' : 'open'}).innerHTML = h(this); } });"
shape("label handed into a shadow root", f"""<form><x-f><span slot=label>City *</span></x-f><x-f><span slot=label>State</span></x-f>{SEND}</form>""",
      {"i": ("City *", "yes")}, script=DEF + "let n = 0; D('x-f', e => `<label for=i><slot name=label></slot></label><input id=i name=${n++ ? 'j' : 'i'}>`);")
SHAPES[-1]["says"]["j"] = ("State", "no")
shape("box handed into a shadow root", f"""<form><x-w text="City" need><input name=a></x-w><x-w text="State"><input name=b></x-w>{SEND}</form>""",
      {"a": ("City *", "yes"), "b": ("State", "no")}, script=DEF + "D('x-w', e => `<div>${e.getAttribute('text')}${e.hasAttribute('need') ? ' *' : ''}</div><slot></slot>`);")
shape("section heading in the light, boxes in shadow", f"""<div><h3>Emergency contact</h3><x-b t="Name" n=en></x-b><x-b t="Phone" n=ep></x-b><h3>About you</h3><x-b t="Name" n=mn></x-b><x-b t="Phone" n=mp></x-b><button>Submit</button></div>""",
      {"en": ("Name *", "yes", {"section": "Emergency contact"}), "ep": ("Phone *", "yes", {"section": "Emergency contact"}), "mn": ("Name *", "yes", {"section": "About you"}), "mp": ("Phone *", "yes", {"section": "About you"})},
      script=DEF + "D('x-b', e => `<label for=q>${e.getAttribute('t')} *</label><input id=q name=${e.getAttribute('n')}>`);")
shape("a component nobody can look into", f"""<form><label>City *<input name=a></label><div><p>Preferred shift *</p><x-s shut tabindex=0></x-s></div>{SEND}</form>""",
      {"a": ("City *", "yes"), "?Preferred shift *": ("Preferred shift *", "yes", {"kind": "unknown", **NO})}, script=DEF + "D('x-s', e => '<button type=button>Day</button><button type=button>Night</button>');")
# ------------------------------------------------------------------ right to left and other languages
shape("arabic form", f"""<form><div><label for=a>\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u0643\u0627\u0645\u0644 *</label><input id=a name=a></div><div><span>\u0627\u0644\u0645\u062f\u064a\u0646\u0629 *</span> <input name=b></div><div><span>\u0645\u0644\u0627\u062d\u0638\u0627\u062a</span> <input name=c></div>{SEND}</form>""",
      {"a": ("\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u0643\u0627\u0645\u0644 *", "yes"), "b": ("\u0627\u0644\u0645\u062f\u064a\u0646\u0629 *", "yes"), "c": ("\u0645\u0644\u0627\u062d\u0638\u0627\u062a", "no")}, html="dir=rtl lang=ar")
shape("hebrew grid, label on the right", f"""<form><div class=g><b>\u05e2\u05d9\u05e8 *</b><input name=a><b>\u05de\u05d3\u05d9\u05e0\u05d4</b><input name=b></div>{SEND}</form>""",
      {"a": ("\u05e2\u05d9\u05e8 *", "yes"), "b": ("\u05de\u05d3\u05d9\u05e0\u05d4", "no")}, html="dir=rtl lang=he", css=".g{display:grid;grid-template-columns:120px 200px 120px 200px}")
WORDS = {"ru": ("\u0413\u043e\u0440\u043e\u0434 (\u043e\u0431\u044f\u0437\u0430\u0442\u0435\u043b\u044c\u043d\u043e)", "\u0420\u0435\u0433\u0438\u043e\u043d (\u043d\u0435\u043e\u0431\u044f\u0437\u0430\u0442\u0435\u043b\u044c\u043d\u043e)"), "pl": ("Miasto (wymagane)", "Region (opcjonalnie)"), "tr": ("\u015eehir (zorunlu)", "B\u00f6lge (iste\u011fe ba\u011fl\u0131)"),
         "ar": ("\u0627\u0644\u0645\u062f\u064a\u0646\u0629 (\u0645\u0637\u0644\u0648\u0628)", "\u0627\u0644\u0645\u0646\u0637\u0642\u0629 (\u0627\u062e\u062a\u064a\u0627\u0631\u064a)"), "hi": ("\u0936\u0939\u0930 (\u0905\u0928\u093f\u0935\u093e\u0930\u094d\u092f)", "\u0930\u093e\u091c\u094d\u092f (\u0935\u0948\u0915\u0932\u094d\u092a\u093f\u0915)"), "sv": ("Stad (obligatoriskt)", "L\u00e4n (frivilligt)")}
for lang, (must, may) in WORDS.items():
    shape(f"required in words, {lang}", f"<form><div><label for=a>{must}</label><input id=a name=a></div><div><label for=b>{may}</label><input id=b name=b></div>{SEND}</form>", {"a": (must, "yes"), "b": (may, "no")}, html=f"lang={lang}" + (" dir=rtl" if lang == "ar" else ""))
# ------------------------------------------------------------------ long pages, boxes that scroll, fixed bars
shape("last box of a very long page", f"""<header style="position:sticky;top:0;background:#fff;height:60px">Acme careers</header><form>{''.join(f'<div class=q><label for=q{i}>Fact number {i}</label><input id=q{i} name=q{i}></div>' for i in range(60))}<div class=q><p>Last question about you *</p><input name=z></div>{SEND}</form>""",
      {**{f"q{i}": (f"Fact number {i}", "no") for i in range(60)}, "z": ("Last question about you *", "yes")}, css=".q{height:160px}")
shape("form inside a box that scrolls", f"""<div style="height:200px;overflow:auto;border:1px solid"><form>{''.join(f'<div style="height:120px"><label>Item {i} *<input name=s{i}></label></div>' for i in range(8))}{SEND}</form></div>""", {f"s{i}": (f"Item {i} *", "yes") for i in range(8)})
# ------------------------------------------------------------------ wizards
HIDE = {"visibility": "visibility:hidden", "transparent": "opacity:0;pointer-events:none", "folded": "height:0;overflow:hidden", "moved": "position:absolute;left:0;top:0;width:100%;transform:translateX(100vw)", "beside": "position:absolute;left:9999px"}
for how, style in HIDE.items():
    shape(f"wizard, next step is {how}", f"""<form style="position:relative;overflow:hidden"><div><h3>Step 1 of 2</h3><label>City *<input name=a></label><button type=button>Next</button></div><div style="{style}"><h3>Step 2 of 2</h3><label>State *<input name=b></label><label>Nickname<input name=c></label></div></form>""",
          {"a": ("City *", "yes", {"entry": 0})})
shape("tabs, the second one holds required questions", """<form><div role=tablist><button type=button role=tab aria-selected=true aria-controls=t1>Profile</button><button type=button role=tab aria-selected=false aria-controls=t2>Questions</button></div>
  <div role=tabpanel id=t1><label>City *<input name=a></label></div><div role=tabpanel id=t2 hidden><label>Can you travel? *<input name=b></label></div><button>Submit application</button></form>""",
      {"a": ("City *", "yes"), "b": ("Can you travel? *", "yes", {"seen": False, **NO})})
# ------------------------------------------------------------------ several forms
shape("submit button outside of the form", """<form id=news><label>Email<input name=x></label><button>Join</button></form><form id=app><label>Full name *<input name=n></label><label>Email *<input name=e></label><label>CV *<input type=file name=f></label></form><div class=bar><button form=app>Submit application</button></div>""",
      {"x": ("Email", "unknown", {"chosen": False}), "n": ("Full name *", "yes", {"chosen": True}), "e": ("Email *", "yes", {"chosen": True}), "f": ("CV *", "yes", {"chosen": True})})
shape("sign in beside apply", """<form id=a1><label>Email *<input name=le type=email></label><label>Password *<input name=lp type=password></label><button>Sign in</button></form><form id=a2><label>Full name *<input name=n></label><label>Email *<input name=e type=email></label><label>Phone<input name=p></label><button>Continue</button></form>""",
      {"le": ("Email *", "yes", {"chosen": False}), "lp": ("Password *", "yes", {"chosen": False}), "n": ("Full name *", "yes", {"chosen": True}), "e": ("Email *", "yes", {"chosen": True}), "p": ("Phone", "no", {"chosen": True})})
shape("one form per question", """<div class=app><form id=q1><label>Full name *<input name=n></label></form><form id=q2><label>Email *<input name=e></label></form><form id=q3><label>CV *<input type=file name=f></label></form><button>Submit application</button></div>""",
      {"n": ("Full name *", "yes"), "e": ("Email *", "yes"), "f": ("CV *", "yes")})
shape("form in a frame", """<iframe name=apply width=800 height=500 srcdoc="<!doctype html><h1>Apply</h1><form><h3>Reference</h3><label>Name *<input name=r></label><h3>About you</h3><label>Name *<input name=n></label><button>Submit</button></form>"></iframe>""",
      {"r": ("Name *", "yes", {"section": "Reference"}), "n": ("Name *", "yes", {"section": "About you"})})
SHAPES[-1]["frame"] = "apply"
# ------------------------------------------------------------------ questions that come late
shape("a follow-up question appears", f"""<form><fieldset><legend>Do you need sponsorship? *</legend><label><input type=radio name=s value=y>Yes</label><label><input type=radio name=s value=n>No</label></fieldset><div id=more></div><label>City *<input name=c></label>{SEND}</form>""",
      {"s": ("Do you need sponsorship? *", "yes"), "w": ("If yes, which visa? *", "yes", {"parent": "Do you need sponsorship?"}), "c": ("City *", "yes", {"parent": ""})})
SHAPES[-1]["late"] = "() => { document.querySelector('#more').innerHTML = '<div><label>If yes, which visa? *<input name=w></label></div>'; }"
shape("a choice with a text box inside", f"""<form><fieldset><legend>How did you find us? *</legend><div><label><input type=radio name=h value=1> Website</label></div><div><label><input type=radio name=h value=2> Other: <input name=o></label></div></fieldset><label>City *<input name=c></label>{SEND}</form>""",
      {"h": ("How did you find us? *", "yes"), "o": ("Other:", "no", {"parent": "How did you find us?"}), "c": ("City *", "yes")})
# ------------------------------------------------------------------ marks and what only looks like one
shape("a star that is part of a name", f"""<form><label>Have you used A* search?<input name=a></label><label>How many 5* hotels have you managed?<input name=b></label><label>Do you edit *.yaml files by hand?<input name=d></label><label>What is 3 * 4?<input name=e></label><label>City *<input name=c></label>{SEND}</form>""",
      {"a": ("Have you used A* search?", "no"), "b": ("How many 5* hotels have you managed?", "no"), "d": ("Do you edit *.yaml files by hand?", "no"), "e": ("What is 3 * 4?", "no"), "c": ("City *", "yes")})
shape("optional is a word of the question", f"""<form><label>Would you attend optional weekend training? *<input name=a></label><label>City *<input name=c></label><label>Have you used Optional in Java? *<input name=b></label><label>Middle name (optional)<input name=m></label>{SEND}</form>""",
      {"a": ("Would you attend optional weekend training? *", "yes"), "c": ("City *", "yes"), "b": ("Have you used Optional in Java? *", "yes"), "m": ("Middle name (optional)", "no")})
shape("footnotes, stars of a rating and a price", f"""<main><p>* 5 years of experience are welcome.</p><p>Rated 4.8 * by our staff</p><p>Free lunch*</p><form><label>City *<input name=a></label><label>State<input name=b></label><p>*We never share your data with third parties.</p><p>* Terms apply to all offers in this programme.</p>{SEND}</form><footer><p>*Prices may change.</p></footer></main>""",
      {"a": ("City *", "yes"), "b": ("State", "no")})
shape("star drawn as a picture", f"""<form><div><label for=a>City <img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width=8 height=8 alt="Required"></label><input id=a name=a></div><div><label for=b>Country <i class="fa fa-asterisk"></i></label><input id=b name=b></div><div><label for=d>Company <svg width=8 height=8 role=img aria-label="required"><circle r=3 /></svg></label><input id=d name=d></div><div><label for=c>State</label><input id=c name=c></div>{SEND}</form>""",
      {"a": ("City", "yes"), "b": ("Country", "yes"), "d": ("Company", "yes"), "c": ("State", "no")}, css=".fa{display:inline-block;width:8px;height:8px}.fa-asterisk::before{content:'\\f069'}")
shape("the word required drawn by css", f"""<form><div><label for=a class=m>City</label><input id=a name=a></div><div><label for=c>State</label><input id=c name=c></div>{SEND}</form>""", {"a": ("City", "yes"), "c": ("State", "no")}, css=".m::after{content:' (required)';color:red}")
shape("required stands in the box", f"""<form><div><div>City</div><input name=a placeholder=Required></div><div><div>State</div><input name=c placeholder=Optional></div>{SEND}</form>""", {"a": ("City", "yes"), "c": ("State", "no")})
shape("required beside the box", f"""<form><div><label for=a>City</label><input id=a name=a><span class=tag>Required</span></div><div><label for=c>State</label><input id=c name=c><span class=tag>Optional</span></div>{SEND}</form>""", {"a": ("City", "yes"), "c": ("State", "no")})
shape("stars before the label", f"""<form><div><span class=s>*</span> <label for=a>City</label> <input id=a name=a></div><div><label for=c>State</label> <input id=c name=c></div>{SEND}</form>""", {"a": ("City", "yes"), "c": ("State", "no")})
shape("star after the box, boxes side by side", f"""<form><div class=r><label for=a>City</label><input id=a name=a><span>*</span><label for=c>State</label><input id=c name=c><label for=b>Country</label><input id=b name=b><span>*</span></div>{SEND}</form>""", {"a": ("City", "yes"), "c": ("State", "no"), "b": ("Country", "yes")})
shape("bold means required, says a note", f"""<form><p>Fields in bold are required.</p><div><label for=a><b>City</b></label><input id=a name=a></div><div><label for=c>State</label><input id=c name=c></div>{SEND}</form>""", {"a": ("City", "yes|unknown"), "c": ("State", "no|unknown")})
# ------------------------------------------------------------------ where the question stands
shape("the first choice names the list", f"""<form><select name=a><option value="">Country *</option><option>India</option><option>France</option></select><select name=b><option value="">Notice period</option><option>30 days</option></select><input name=c placeholder="City *">{SEND}</form>""",
      {"a": ("Country *", "yes", {"value": ""}), "b": ("Notice period", "no"), "c": ("City *", "yes")})
LONG = "You arrive on Monday and the payment service is down. " + "The dashboards are green, the queue grows and nobody has changed anything since Friday, but a certificate was renewed on Saturday. " * 6 + "What do you do first? *"
shape("a very long question", f"""<form><div><p>{LONG}</p><textarea name=a></textarea></div><div><p>City *</p><input name=c></div>{SEND}</form>""", {"a": (LONG[:1000].strip(), "yes"), "c": ("City *", "yes")})
shape("years and months under one question", f"""<form><div><p>Total work experience *</p><div><input name=y id=y> <label for=y>Years</label> <input name=m id=m> <label for=m>Months</label></div></div><div><p>City *</p><input name=c></div>{SEND}</form>""",
      {"y": ("~experience", "yes"), "m": ("Total work experience (months beyond the full years)", "yes"), "c": ("City *", "yes")})
shape("two date ranges on one line each", f"""<form>{''.join(f'<div class=row><span>{t} *</span><input name={k}m placeholder=MM size=2>/<input name={k}y placeholder=YYYY size=4></div>' for t, k in (("Start date", "s"), ("End date", "e")))}{SEND}</form>""",
      {"sm": ("Start date *", "yes", {"roles": ["month", "year"]}), "sy": ("Start date *", "yes", {"roles": ["month", "year"]}), "em": ("End date *", "yes", {"roles": ["month", "year"]}), "ey": ("End date *", "yes", {"roles": ["month", "year"]})})
shape("phone with an extension", f"""<form><div class=row><span>Work phone *</span><select name=k aria-label="Country code"><option>+91</option><option>+1</option></select><input name=n><input name=x placeholder="Extension"></div>{SEND}</form>""",
      {"k": ("~country code", "yes"), "n": ("Work phone *", "yes"), "x": ("Extension", "no|unknown|yes")})
shape("a hint between question and box", f"""<form><div><p>Describe your biggest outage *</p><p>Be as specific as possible.</p><p>We read every answer.</p><textarea name=a></textarea></div><div><p>City *</p><p>Where you live today</p><input name=c></div>{SEND}</form>""",
      {"a": ("Describe your biggest outage *", "yes"), "c": ("City *", "yes", {"hint": "Where you live today"})})
shape("question number beside the question", f"""<form><div class=q><div class=n>1.</div><div class=t>Why do you want this job? *</div><textarea name=a></textarea></div><div class=q><div class=n>2.</div><div class=t>Where do you live?</div><input name=b></div>{SEND}</form>""",
      {"a": ("Why do you want this job? *", "yes"), "b": ("Where do you live?", "no")}, css=".q{display:flex}")
shape("a copy for small screens", f"""<form><div class=big><label>City *<input name=c1></label></div><div class=small><label>City *<input name=c2></label></div>{SEND}</form>""", {"c1": ("City *", "yes")}, css=".small{display:none}")
shape("the agreement stands in the foot of the form", f"""<form><label>City *<input name=a></label><footer><label><input type=checkbox name=ok required> I agree to the terms *</label>{SEND}</footer></form><footer><form><label>Email<input name=x></label><button>Subscribe</button></form></footer>""",
      {"a": ("City *", "yes"), "ok": ("I agree to the terms *", "yes")})
shape("boxes in the head of a section", f"""<form><section><header><h3>About you</h3><label>City *<input name=a></label></header><label>State<input name=b></label></section>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("State", "no")})
shape("rich editor with a tool bar", f"""<form><div class=f><label>Cover letter *</label><div role=toolbar><button type=button>B</button><select style="display:none"><option>Heading 1</option></select></div><div class=ed><div id=ed contenteditable=true style="min-height:60px;border:1px solid"></div><div class=clip contenteditable=true tabindex=-1 style="position:absolute;left:-100000px;top:50%;height:1px;overflow:hidden"></div><div style="display:none"><input type=text placeholder="https://"></div></div></div><label>City *<input name=c></label>{SEND}</form>""",
      {"ed": ("Cover letter *", "yes", {"kind": "textarea"}), "c": ("City *", "yes")})
shape("list of chips to press", f"""<form><label>City *<input name=c></label><div><p>Which shifts can you work? *</p><div><span class=chip tabindex=0>Early</span><span class=chip tabindex=0>Late</span><span class=chip tabindex=0>Night</span></div></div>{SEND}</form>""",
      {"c": ("City *", "yes"), "?Which shifts can you work? *": ("Which shifts can you work? *", "yes", {"kind": "unknown", **NO})}, css=".chip{border:1px solid;cursor:pointer;margin:3px}")
shape("signature on a canvas", f"""<form><label>City *<input name=c></label><div><p>Please sign here *</p><canvas width=200 height=60></canvas></div>{SEND}</form>""",
      {"c": ("City *", "yes"), "?Please sign here *": ("Please sign here *", "yes", {"kind": "unknown", **NO})})
shape("dialog over a page with its own form", f"""<form><label>Search word<input name=bg></label></form><div role=dialog aria-modal=true aria-label="Apply to DevOps Engineer" style="position:fixed;inset:40px;background:#fff"><form><label>City *<input name=c></label>{SEND}</form></div>""", {"c": ("City *", "yes")})
# ------------------------------------------------------------------ honeypots
POTS = {"beside": "position:absolute;left:9999px", "margin": "margin-left:-9999px", "scale": "transform:scale(0)", "shifted": "transform:translateX(-9999px)", "dot": "width:1px;height:1px;border:0;padding:0;opacity:.01", "clip": "position:absolute;clip-path:inset(50%)",
        "filter": "filter:opacity(0)", "fixed": "position:fixed;top:-300px", "indent": "position:absolute;text-indent:-9999px;height:0;overflow:hidden"}
shape("nine ways to hide a trap", "<form><label>City *<input name=c></label>" + "".join(f'<div style="{s}"><label>Website<input name=t_{k}{" style=width:1px;height:1px;border:0;padding:0" if k == "dot" else ""}></label></div>' for k, s in POTS.items()) + SEND + "</form>", {"c": ("City *", "yes")})
shape("traps on a page that runs right to left", f"""<form><label>City *<input name=c></label><div style="position:absolute;left:-9999px"><label>Website<input name=t1></label></div><div style="position:absolute;right:-9999px"><label>Website<input name=t2></label></div>{SEND}</form>""", {"c": ("City *", "yes")}, html="dir=rtl lang=ar")
shape("odd styles on honest boxes", f"""<form><div style="opacity:.4"><label>City *<input name=a></label></div><div style="transform:translateX(30px);overflow:hidden"><label>State *<input name=b></label></div><div style="margin-left:-6px;position:relative;z-index:0"><label>Country *<input name=d></label></div><div style="clip-path:inset(0)"><label>Company *<input name=e></label></div>{SEND}</form>""",
      {"a": ("City *", "yes"), "b": ("State *", "yes"), "d": ("Country *", "yes"), "e": ("Company *", "yes")})
shape("a trap that says so only to screen readers", f"""<form><label>City *<input name=c></label><div class=sr><label>Leave this empty<input name=t tabindex=-1 autocomplete=off></label></div><label>Fax<input name=f aria-describedby=d></label><span id=d class=sr>Do not fill this field if you are human</span>{SEND}</form>""",
      {"c": ("City *", "yes"), "f": ("Fax", "no", {"trap": True, **NO})}, css=".sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)}")
# ================================================================== second round
shape("the form is sent by a drawn button", """<form id=nl><label>Email<input name=x></label><button>Join</button></form><form id=main><label>Full name *<input name=n></label><label>Email *<input name=e></label><label>CV *<input type=file name=f></label></form><div class=cta onclick="1" style="cursor:pointer">Submit application</div>""",
      {"x": ("Email", "unknown", {"chosen": False}), "n": ("Full name *", "yes", {"chosen": True}), "e": ("Email *", "yes", {"chosen": True}), "f": ("CV *", "yes", {"chosen": True})})
shape("heading right above the form element", f"""<main><h1>Acme</h1><h2>References</h2><p>Two people we may call.</p><form><label>Name *<input name=n></label><label>Email *<input name=e></label>{SEND}</form></main>""",
      {"n": ("Name *", "yes", {"section": "References"}), "e": ("Email *", "yes", {"section": "References"})})
shape("a very wide table that scrolls sideways", f"""<form><div style="overflow-x:auto;width:600px"><table style="width:4000px"><tr><th>Skill</th><th>Years</th><th>Last used *</th></tr><tr><td>Linux</td><td><input name=a></td><td><input name=b></td></tr></table></div>{SEND}</form>""",
      {"a": ("Years - Linux", "no"), "b": ("Last used * - Linux", "yes")})
shape("choices in a cell, star in the next", f"""<form><table><tr><td>Can you travel?</td><td><input type=radio name=t value=y>Yes <input type=radio name=t value=n>No</td><td>*</td></tr><tr><td>Can you drive?</td><td><input type=radio name=d value=y>Yes <input type=radio name=d value=n>No</td><td></td></tr></table>{SEND}</form>""",
      {"t": ("Can you travel?", "yes"), "d": ("Can you drive?", "no")})
shape("the help text says required", f"""<form><label for=a>City</label><input id=a name=a aria-describedby=h><p id=h>This field is required</p><label for=b>State</label><input id=b name=b aria-describedby=h2><p id=h2>Where you pay tax</p>{SEND}</form>""", {"a": ("City", "yes"), "b": ("State", "unknown|no")})
shape("table turned into cards on a phone", f"""<form><table><thead><tr><th>City *</th><th>State</th></tr></thead><tbody><tr><td data-l="City *"><input name=a></td><td data-l="State"><input name=b></td></tr></tbody></table>{SEND}</form>""",
      {"a": ("City *", "yes"), "b": ("State", "no")}, css="thead{display:none}td{display:block}td::before{content:attr(data-l)}")
shape("name for readers, star for the eye", f"""<form><div><span>City *</span><input name=a aria-label=City></div><div><span>State</span><input name=b aria-label=State></div>{SEND}</form>""", {"a": ("City", "yes"), "b": ("State", "no")})
shape("the same with all boxes in one line", f"""<form><div style="display:flex"><span>City *</span><input name=a aria-label=City><span>State</span><input name=b aria-label=State><span>Country *</span><input name=c aria-label=Country></div>{SEND}</form>""", {"a": ("City", "yes"), "b": ("State", "no"), "c": ("Country", "yes")})
shape("two labels, one is the star", f"""<form><div class=g><label for=a>City</label><label for=a class=s>*</label><input id=a name=a><label for=b>State</label><span></span><input id=b name=b></div>{SEND}</form>""", {"a": ("City", "yes"), "b": ("State", "no")}, css=".g{display:grid;grid-template-columns:90px 20px 200px}")
shape("sections as rows of one table", f"""<form><table><tr><th colspan=2>Emergency contact</th></tr><tr><td>Name *</td><td><input name=en></td></tr><tr><td>Phone *</td><td><input name=ep></td></tr><tr><th colspan=2>Your details</th></tr><tr><td>Name *</td><td><input name=n></td></tr><tr><td>Phone *</td><td><input name=p></td></tr></table>{SEND}</form>""",
      {"en": ("Name *", "yes", {"section": "Emergency contact"}), "ep": ("Phone *", "yes", {"section": "Emergency contact"}), "n": ("Name *", "yes", {"section": "Your details"}), "p": ("Phone *", "yes", {"section": "Your details"})})
shape("definition list", f"""<form><h3>Spouse</h3><dl><dt>Name *</dt><dd><input name=a></dd><dt>City</dt><dd><input name=b></dd></dl><h3>You</h3><dl><dt>Name *</dt><dd><input name=c></dd></dl>{SEND}</form>""", {"a": ("Name *", "yes", {"section": "Spouse"}), "b": ("City", "no", {"section": "Spouse"}), "c": ("Name *", "yes", {"section": "You"})})
shape("the component is required, not the box in it", f"""<form><y-f need name=a t=City></y-f><y-f name=b t=State></y-f><label>Country *<input name=c></label>{SEND}</form>""", {"a": ("City", "yes"), "b": ("State", "no"), "c": ("Country *", "yes")},
      script=DEF + "D('y-f', e => { if (e.hasAttribute('need')) e.setAttribute('required', ''); return `<label for=q>${e.getAttribute('t')}</label><input id=q name=${e.getAttribute('name')}>`; });")
shape("rows without boxes of their own", f"""<form><div class=g><div class=c><div class=l>City *</div><input name=a></div><div class=c><div class=l>State</div><input name=b></div><div class=c>Country *<input name=d></div></div>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("State", "no"), "d": ("Country *", "yes")}, css=".g{display:grid;grid-template-columns:120px 200px}.c,.l{display:contents}")
shape("blocks drawn only when they come into view", f"""<form>{''.join(f'<div class=q><p>Fact {i}{" *" if i % 2 else ""}</p><input name=q{i}></div>' for i in range(40))}{SEND}</form>""", {f"q{i}": (f"Fact {i}{' *' if i % 2 else ''}", "yes" if i % 2 else "no") for i in range(40)}, css=".q{content-visibility:auto;contain-intrinsic-size:auto 200px;height:200px}")
shape("carousel at its second slide", f"""<form style="width:600px;overflow:hidden"><div style="display:flex;width:1200px;transform:translateX(-600px)"><div style="width:600px"><label>City *<input name=a></label></div><div style="width:600px"><label>State *<input name=b></label></div></div><button type=button>Next</button></form>""", {"b": ("State *", "yes")})
shape("repeated jobs without any wrapper", f"""<form><h3>Work history</h3>{'<hr>'.join(f'<p>Company *</p><input name=c{n}><p>Job title *</p><input name=t{n}><p>City</p><input name=i{n}>' for n in (1, 2, 3))}{SEND}</form>""",
      {f"{k}{n}": (q, "yes" if "*" in q else "no", {"entry": n}) for n in (1, 2, 3) for k, q in (("c", "Company *"), ("t", "Job title *"), ("i", "City"))})
shape("repeated jobs as rows of a table", f"""<form><h3>Work history</h3><table><tr><th>Company *</th><th>Job title *</th></tr>{''.join(f'<tr><td><input name=c{n}></td><td><input name=t{n}></td></tr>' for n in (1, 2))}</table>{SEND}</form>""", {f"{k}{n}": (q, "yes", {"entry": n}) for n in (1, 2) for k, q in (("c", "Company *"), ("t", "Job title *"))})
shape("a trap under a white sheet", f"""<form><label>City *<input name=a></label><div style="position:relative;height:40px"><label>Website<input name=t></label><div style="position:absolute;inset:0;background:#fff"></div></div><div style="position:relative"><label style="position:absolute;left:4px;top:2px;background:#fff" for=n>State *</label><input id=n name=n></div>{SEND}</form>""", {"a": ("City *", "yes"), "n": ("State *", "yes")})
shape("question on the bar that opens the answer", f"""<form><button type=button aria-expanded=true aria-controls=p1>Why do you want this job? *</button><div id=p1><textarea name=a></textarea></div><button type=button aria-expanded=true aria-controls=p2>Emergency contact</button><div id=p2><label>Name *<input name=b></label><label>City<input name=c></label></div>{SEND}</form>""",
      {"a": ("Why do you want this job? *", "yes"), "b": ("Name *", "yes", {"section": "Emergency contact"}), "c": ("City", "no", {"section": "Emergency contact"})})
shape("ticks under a heading", f"""<form><h4>Which days can you work? *</h4><label><input type=checkbox name=m>Monday</label><label><input type=checkbox name=t>Tuesday</label><h4>Anything else</h4><label>City<input name=c></label>{SEND}</form>""", {"m": ("Monday", "yes", {"group": "Which days can you work? *"}), "t": ("Tuesday", "yes", {"group": "Which days can you work? *"}), "c": ("City", "no")})
shape("ticks in a table of two questions", f"""<form><table><tr><td>Shifts *</td><td><input type=checkbox name=s value=1>Early <input type=checkbox name=s value=2>Late</td></tr><tr><td>Tools</td><td><input type=checkbox name=o value=1>Git <input type=checkbox name=o value=2>Helm</td></tr></table>{SEND}</form>""", {"s": ("Early", "yes", {"group": "Shifts *"}), "o": ("Git", "no", {"group": "Tools"})})
shape("other, please specify beside the list", f"""<form><div><label for=a>Highest degree *</label><select id=a name=a><option value="">Select<option>BSc<option>Other</select><input name=b placeholder="If other, please specify"></div><label>City *<input name=c></label>{SEND}</form>""", {"a": ("Highest degree *", "yes"), "b": ("If other, please specify", "no|unknown", {"parent": "Highest degree"}), "c": ("City *", "yes", {"parent": ""})})
shape("a slot at the end of the component", f"""<form><z-f>City *<input slot=i name=a></z-f><z-f>State<input slot=i name=b></z-f>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("State", "no")}, script=DEF + "D('z-f', e => `<div class=l><slot></slot></div><div><slot name=i></slot></div>`);")
shape("disabled group", f"""<form><fieldset disabled><legend>Bank details</legend><label>Bank *<input name=a></label><label>Branch *<input name=b></label></fieldset><label>City *<input name=c></label>{SEND}</form>""", {"a": ("Bank *", "yes", {"state": "waiting", **NO}), "b": ("Branch *", "yes", {"state": "waiting", **NO}), "c": ("City *", "yes")})
shape("star note beside the button", f"""<form><label>City *<input name=a></label><div class=foot><p>* We answer within a week.</p><button>Submit application</button><button type=button>Back</button></div></form>""", {"a": ("City *", "yes")})
shape("job facts between two parts of the page", f"""<main><h2>Education</h2><p>BSc or similar *</p><div class=apply><h2>Apply now</h2><div><p>Full name *</p><input name=n></div><div><p>Email *</p><input name=e></div>{SEND}</div><h2>Past projects</h2><p>We rebuilt a bank*.</p></main>""", {"n": ("Full name *", "yes", {"section": ""}), "e": ("Email *", "yes", {"section": ""})})
shape("a date in three lists with names for readers", f"""<form><p>Earliest start *</p><div><select name=d aria-label=Day>{''.join(f'<option>{i}</option>' for i in range(1, 32))}</select><select name=m aria-label=Month>{''.join(f'<option>{i}</option>' for i in range(1, 13))}</select><select name=y aria-label=Year><option>2031<option>2032</select></div><p>Notice period</p><div><select name=q><option value="">-<option>1<option>2</select> months</div>{SEND}</form>""",
      {"d": ("Earliest start *", "yes", {"roles": ["day", "month", "year"]}), "m": ("Earliest start *", "yes"), "y": ("Earliest start *", "yes"), "q": ("Notice period", "no", {"unit": "months"})})
shape("years and months as lists", f"""<form><p>Total work experience *</p><div><select name=y aria-label=Years>{''.join(f'<option>{i}</option>' for i in range(0, 31))}</select><select name=m aria-label=Months>{''.join(f'<option>{i}</option>' for i in range(0, 12))}</select></div>{SEND}</form>""", {"y": ("~experience", "yes", {"roles": [], "unit": "years"}), "m": ("~months beyond the full years", "yes", {"roles": [], "unit": "months"})})
shape("only the optional ones are named so, in german", f"""<form><div><label for=a>Vorname</label><input id=a name=a></div><div><label for=b>Telefon (freiwillig)</label><input id=b name=b></div>{SEND}</form>""", {"a": ("Vorname", "yes"), "b": ("Telefon (freiwillig)", "no")}, html="lang=de")
shape("text of the law under the last box", f"""<form><div><label for=a>City *</label><input id=a name=a></div><div><label for=b>Notes</label><textarea id=b name=b></textarea><p>We keep required data for six months. Optional data is deleted earlier*.</p></div>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("Notes", "no")})
shape("reference form in a frame of a dialog", f"""<div role=dialog aria-modal=true aria-label="Apply" style="position:fixed;inset:20px;background:#fff"><h2>Apply</h2><section aria-label="Nominee"><label>Name *<input name=a></label><label>City<input name=b></label></section><section aria-label="You"><label>Name *<input name=c></label><label>City<input name=d></label></section>{SEND}</div>""",
      {"a": ("Name *", "yes", {"section": "Nominee"}), "b": ("City", "no", {"section": "Nominee"}), "c": ("Name *", "yes", {"section": "You"}), "d": ("City", "no", {"section": "You"})})
next(a for a in SHAPES if a["id"] == "one form per question")["says"] = {"n": ("Full name *", "yes", {"chosen": True}), "e": ("Email *", "yes", {"chosen": True}), "f": ("CV *", "yes", {"chosen": True})}
# ================================================================== third round: against the repairs of the first two
G = lambda f: f'<div class=g>{f}</div>'  # noqa: E731
shape("stars in front, rows of two", f"""<form><table><tr><td>*</td><td>City</td><td><input name=a></td><td>*</td><td>State</td><td><input name=b></td></tr><tr><td></td><td>Company</td><td><input name=c></td><td>*</td><td>Job title</td><td><input name=d></td></tr></table>{SEND}</form>""",
      {"a": ("City", "yes"), "b": ("State", "yes"), "c": ("Company", "no"), "d": ("Job title", "yes")})
shape("a required widget after the last box", f"""<div class=app><h2>Apply</h2><div><p>City *</p><input name=c></div><div><p>Draw your signature *</p><canvas width=100 height=40></canvas></div>{SEND}</div><p>Salary* is negotiable</p>""",
      {"c": ("City *", "yes"), "?Draw your signature *": ("Draw your signature *", "yes", NO)})
shape("two questions of one word, once each", f"""<form><label>Name *<input name=n></label><label>Email *<input name=e></label><label>Confirm email *<input name=e2></label><label>Comments<input name=c1></label><label>Languages *<input name=l></label><label>Comments<input name=c2></label>{SEND}</form>""",
      {"n": ("Name *", "yes", {"entry": 0}), "e": ("Email *", "yes", {"entry": 0}), "e2": ("Confirm email *", "yes", {"entry": 0}), "c1": ("Comments", "no", {"entry": 0}), "l": ("Languages *", "yes", {"entry": 0}), "c2": ("Comments", "no", {"entry": 0})})
shape("years of experience as one box", f"""<form><div><label for=y>Years</label><input id=y name=y></div><div><label for=c>City *</label><input id=c name=c></div><div><p>Notice period *</p><input name=n><span>days</span></div>{SEND}</form>""",
      {"y": ("Years", "no"), "c": ("City *", "yes"), "n": ("Notice period *", "yes", {"unit": "days"})})
shape("floating label over a box with a picture", f"""<form><div style="position:relative"><input name=a id=a><label for=a style="position:absolute;left:3px;top:1px">City *</label></div><div style="position:relative"><input name=b id=b placeholder="State"><div style="position:absolute;right:0;top:0;width:12px;height:12px;background:#ccc"></div></div>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("State", "no")})
shape("ticks of two agreements", f"""<form><label>City *<input name=c></label><p>Please read our terms.</p><label><input type=checkbox name=t> I accept the terms *</label><label><input type=checkbox name=n> Send me job news</label>{SEND}</form>""",
      {"c": ("City *", "yes"), "t": ("I accept the terms *", "yes", {"group": None}), "n": ("Send me job news", "no", {"group": None})})
shape("optional and required both in words", f"""<form>{''.join(G(f'<label for={k}>{q}</label><input id={k} name={k}>') for k, q in (("a", "City - required"), ("b", "State - optional"), ("d", "Optional: a link to your work"), ("e", "Is a visa required"), ("f", "This field is optional. Fax")))}{SEND}</form>""",
      {"a": ("City - required", "yes"), "b": ("State - optional", "no"), "d": ("Optional: a link to your work", "no"), "e": ("Is a visa required", "no"), "f": ("This field is optional. Fax", "no")})
shape("empty message boxes named required", f"""<form><div><label for=a>City *</label><input id=a name=a><span class="required-error"></span></div><div><label for=b>State</label><input id=b name=b><span class="field-required-msg"></span><i class="icon-info"></i></div>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("State", "no")}, css="span{display:inline-block;min-width:8px;height:8px}")
shape("headings of the job, then a title over the form", f"""<div><h2>Your experience</h2><p>Five years with Linux.</p></div><div><h2>Apply for this job</h2><form><label>Name *<input name=n></label><label>Email *<input name=e></label>{SEND}</form></div>""", {"n": ("Name *", "yes", {"section": ""}), "e": ("Email *", "yes", {"section": ""})})
shape("shift lists with units", f"""<form><div><label for=a>Hours per week *</label><select id=a name=a><option value="">-<option>20<option>40</select></div><div><label for=b>Days per week</label><input id=b name=b></div>{SEND}</form>""", {"a": ("Hours per week *", "yes"), "b": ("Days per week", "no")})
shape("search form and a form without a button", """<form id=s role=search><input name=q placeholder="Search jobs"><button>Search</button></form><form id=app><label>Name *<input name=n></label><label>Email *<input name=e></label><a href="#" class=btn>Send application</a></form>""", {"n": ("Name *", "yes", {"chosen": True}), "e": ("Email *", "yes", {"chosen": True})})
shape("news form without a button beside the application", f"""<form id=news class=newsletter><label>Email<input name=x></label></form><form id=app><label>Name *<input name=n></label><label>Email *<input name=e></label>{SEND}</form>""", {"x": ("Email", "unknown", {"chosen": False}), "n": ("Name *", "yes", {"chosen": True}), "e": ("Email *", "yes", {"chosen": True})})
# ------------------------------------------------------------------ mixed
shape("numbered questions with dots", f"""<form><ol><li><p>What is your current city? *</p><input name=a></li><li><p>What is your current CTC?</p><input name=b><small>In lakhs</small></li><li><p>Can you join in 30 days? *</p><label><input type=radio name=r value=1> Yes</label><label><input type=radio name=r value=2> No</label></li></ol>{SEND}</form>""",
 {"a": ("What is your current city? *", "yes"), "b": ("What is your current CTC?", "no"), "r": ("Can you join in 30 days? *", "yes")})
shape("required badge as a pill", f"""<form><div><div class=h><span>City</span><span class=pill>Required</span></div><input name=a></div><div><div class=h><span>State</span><span class=pill>Optional</span></div><input name=b></div>{SEND}</form>""", {"a": ("~city", "yes"), "b": ("~state", "no")})
shape("arabic rtl table", f"""<form><table><tr><td>\u0627\u0644\u0645\u062f\u064a\u0646\u0629 *</td><td><input name=a></td></tr><tr><td>\u0627\u0644\u0647\u0627\u062a\u0641</td><td><input name=b></td></tr></table>{SEND}</form>""", {"a": ("\u0627\u0644\u0645\u062f\u064a\u0646\u0629 *", "yes"), "b": ("\u0627\u0644\u0647\u0627\u062a\u0641", "no")}, html="dir=rtl lang=ar")
shape("shadow root with outer label", f"""<form><div><p>City *</p><x-in></x-in></div><div><p>State</p><x-in></x-in></div>{SEND}</form>""", {"?City *": ("City *", "yes", NO), "?State": ("State", "no", NO)}, script=DEF + "let n=0; D('x-in', () => `<input id=k${n++}>`);")
SHAPES[-1]["says"] = {"k0": ("City *", "yes"), "k1": ("State", "no")}
shape("two column grid rows of labels then inputs", f"""<form><div style="display:grid;grid-template-columns:1fr 1fr"><label for=a>City *</label><label for=b>State</label><input id=a name=a><input id=b name=b></div>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("State", "no")})
shape("plain grid labels then inputs no for", f"""<form><div style="display:grid;grid-template-columns:200px 200px"><div>City *</div><div>State</div><div><input name=a></div><div><input name=b></div><div>Country *</div><div>Zip</div><div><input name=c></div><div><input name=d></div></div>{SEND}</form>""",
 {"a": ("City *", "yes"), "b": ("State", "no"), "c": ("Country *", "yes"), "d": ("Zip", "no")})
shape("labels under the boxes", f"""<form><div style="display:inline-block"><input name=a><br><small>First name *</small></div><div style="display:inline-block"><input name=b><br><small>Last name *</small></div>{SEND}</form>""", {"a": ("First name *", "yes"), "b": ("Last name *", "yes")})
shape("login beside application", f"""<form id=l><h3>Already registered?</h3><label>Email *<input name=le></label><label>Password *<input type=password name=lp></label><button>Sign in</button></form><form id=a><label>Full name *<input name=n></label><label>Email *<input name=e></label><label>CV *<input type=file name=f></label>{SEND}</form>""",
 {"n": ("Full name *", "yes", {"chosen": True}), "e": ("Email *", "yes", {"chosen": True}), "f": ("CV *", "yes", {"chosen": True}), "le": ("Email *", "yes|unknown|no", {"chosen": False}), "lp": ("Password *", "yes|unknown|no", {"chosen": False})})
shape("honeypot named website in a clipped box", f"""<form><label>City *<input name=c></label><div style="position:absolute;width:1px;height:1px;overflow:hidden"><label>Website<input name=website tabindex=-1 autocomplete=off></label></div>{SEND}</form>""", {"c": ("City *", "yes")})
shape("instruction then marks", f"""<form><p>Fields marked with an asterisk (*) are mandatory.</p><div><label for=a>City*</label><input id=a name=a></div><div><label for=b>Hobbies</label><input id=b name=b></div>{SEND}</form>""", {"a": ("City*", "yes"), "b": ("Hobbies", "no")})
shape("matrix of ratings", f"""<form><table><tr><th></th><th>None</th><th>Basic</th><th>Expert</th></tr>{''.join(f'<tr><td>{t} *</td>' + ''.join(f'<td><input type=radio name={k} value={v}></td>' for v in (0, 1, 2)) + '</tr>' for t, k in (("Linux", "l"), ("Docker", "d")))}</table>{SEND}</form>""", {"l": ("~linux", "yes"), "d": ("~docker", "yes")})
shape("question with a tooltip and counter", f"""<form><div><label for=a>Why us? *</label><button type=button aria-label="More information">?</button><textarea id=a name=a maxlength=500></textarea><span>0 / 500</span></div><div><label for=b>Links</label><input id=b name=b><span>Add another</span></div>{SEND}</form>""", {"a": ("Why us? *", "yes"), "b": ("Links", "no")})
shape("definition list, plain", f"""<form><dl><dt>City *</dt><dd><input name=a></dd><dt>State</dt><dd><input name=b></dd></dl>{SEND}</form>""", {"a": ("City *", "yes"), "b": ("State", "no")})
shape("wizard step two hidden by class", f"""<form><div class=step><label>City *<input name=a></label><button type=button>Next</button></div><div class="step off"><label>State *<input name=b></label>{SEND}</div></form>""", {"a": ("City *", "yes"), "b": ("State *", "yes", NO)}, css=".off{display:none}")
shape("footnote with a dagger and daggers as marks", f"""<form><div><label for=a>City \u2020</label><input id=a name=a></div><div><label for=b>State</label><input id=b name=b></div><p>\u2020 required field</p>{SEND}</form>""", {"a": ("City \u2020", "yes"), "b": ("State", "no")})
shape("dependent question inside its yes option", f"""<form><fieldset><legend>Do you have a visa? *</legend><label><input type=radio name=v value=1> Yes</label><div><label for=w>Which one?</label><input id=w name=w></div><label><input type=radio name=v value=0> No</label></fieldset>{SEND}</form>""", {"v": ("Do you have a visa? *", "yes"), "w": ("Which one?", "no|unknown")})
shape("legend visually hidden, bold text shown", f"""<form><fieldset><legend style="position:absolute;width:1px;height:1px;overflow:hidden">Gender</legend><b>Gender *</b><select name=g><option value="">Choose</option><option>Female</option><option>Male</option></select></fieldset>{SEND}</form>""", {"g": ("Gender *", "yes")})
shape("vietnamese and thai words", f"""<form><div><label for=a>Th\u00e0nh ph\u1ed1 (b\u1eaft bu\u1ed9c)</label><input id=a name=a></div><div><label for=b>T\u1ec9nh (kh\u00f4ng b\u1eaft bu\u1ed9c)</label><input id=b name=b></div>{SEND}</form>""", {"a": ("Th\u00e0nh ph\u1ed1 (b\u1eaft bu\u1ed9c)", "yes"), "b": ("T\u1ec9nh (kh\u00f4ng b\u1eaft bu\u1ed9c)", "no")})
shape("benefits with stars inside the form page", f"""<div><h2>Benefits</h2><ul><li>Bonus *</li><li>Free food *</li></ul><p>* after six months</p></div><form><label>City *<input name=c></label><label>Email *<input name=e></label>{SEND}</form><p>* We are an equal opportunity employer.</p>""", {"c": ("City *", "yes"), "e": ("Email *", "yes")})
shape("salary with currency before and period behind", f"""<form><div><label for=s>Expected salary *</label><div><span>EUR</span><input id=s name=s><span>per year</span></div></div><div><p>City</p><input name=c></div>{SEND}</form>""", {"s": ("Expected salary *", "yes"), "c": ("City", "no")})
G2 = lambda k, h: f"<div class=g>{h}<input id={k} name={k}></div>"
shape("pills in every form", "<form>" + G2("a", "<label for=a>City<span class=pill>Required</span></label>") + G2("b", "<label for=b>State <span class=pill>optional</span></label>") + G2("c", "<div>Country <span class=pill>Required</span></div>") + G2("d", "<div>Fax <span class=pill>Optional</span></div>")
  + G2("e", "<div>Is a visa <b>required</b></div>") + G2("f", "<div>Is a car <b>required</b>?</div>") + SEND + "</form>", {"a": ("~city", "yes"), "b": ("~state", "no"), "c": ("~country", "yes"), "d": ("~fax", "no"), "e": ("Is a visa required", "no"), "f": ("Is a car required?", "no")}, css=".pill{background:#eee;padding:1px 4px}")
shape("numbers and signs without a legend", "<form>" + G2("a", "<div>Employee #</div>") + G2("b", "<div>City *</div>") + G2("c", "<div>Tell us more!</div>") + SEND + "</form>", {"a": ("Employee #", "no"), "b": ("City *", "yes"), "c": ("Tell us more!", "no")})
shape("hash as a mark", "<form><p># mandatory fields</p>" + G2("a", "<div>City #</div>") + G2("b", "<div>State</div>") + SEND + "</form>", {"a": ("City #", "yes"), "b": ("State", "no")})

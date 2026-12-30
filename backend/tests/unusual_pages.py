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
  nr('sent', s); document.body.innerHTML = '<h2>Thank you! Your application has been submitted.</h2>'; };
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

"""Naukri's chat questions in the forms the site uses beyond one bubble per question. Built on the drawer of test_naukri_questions."""
from test_naukri_questions import drawer_page


def html(questions):
    """`before` bubbles precede the question, `after` bubbles follow it; `retry` is said when the first answer is refused."""
    page = drawer_page(questions)
    page = page.replace("const li = el('li', 'chatbot_ListItem botItem'); li.appendChild(el('div', 'msg', q.q));\n  document.getElementById('list').appendChild(li);",
                        "for (const m of [...(q.before || []), q.q, ...(q.after || [])]) { const li = el('li', 'chatbot_ListItem botItem'); li.appendChild(el('div', 'msg', m)); document.getElementById('list').appendChild(li); }")
    page = page.replace("const a = answer(); window.sent.push(a);",
                        "const a = answer(); window.sent.push(a); const Q = QUESTIONS[at]; if (Q.retry && !Q.done) { Q.done = 1; const u = el('li', 'chatbot_ListItem userItem'); u.appendChild(el('div', 'msg', a)); document.getElementById('list').appendChild(u);"
                        " setTimeout(() => { const li = el('li', 'chatbot_ListItem botItem'); li.appendChild(el('div', 'msg', Q.retry)); document.getElementById('list').appendChild(li); const t = document.querySelector('#input .textArea'); if (t) t.innerText = ''; enable(false); }, 200); return; }")
    assert "q.before" in page and "Q.retry" in page, "the drawer fixture changed"
    return page


def text(q, **k):
    return {"q": q, "type": "text", **k}


def pick(q, *options, kind="radio", **k):
    return {"q": q, "type": kind, "options": list(options), **k}


CASES = [
    {"id": "greeting-first", "ends": "applied", "answers": ["30", "Yes"],
     "questions": [text("What is your notice period (in days)?", before=["Hi Asha, thank you for showing interest.", "Kindly answer all the recruiter's questions to apply for the job."]),
                   pick("Are you willing to relocate?", "Yes", "No")]},
    {"id": "hint-bubble-after", "ends": "applied", "answers": ["30"], "questions": [text("What is your notice period (in days)?", after=["Please enter a number"])]},
    {"id": "skip-option", "ends": "stop", "asks": "driving licence", "answers": [], "questions": [pick("Do you hold a valid two-wheeler driving licence?", "Yes", "No", "Skip this question")]},
    {"id": "notice-ranges", "ends": "applied", "answers": ["1 Month"], "questions": [pick("What is your notice period?", "15 Days or less", "1 Month", "2 Months", "3 Months", "More than 3 Months", "Serving Notice Period")]},
    {"id": "ctc-lakhs", "ends": "applied", "answers": ["6"], "questions": [text("What is your expected CTC in Lakhs per annum?")]},
    {"id": "current-ctc-zero", "ends": "applied", "answers": ["0"], "questions": [text("What is your current CTC in Lacs per annum?")]},
    {"id": "city", "ends": "applied", "answers": ["Pune"], "questions": [text("What is your current location?")]},
    {"id": "total-experience", "ends": "applied", "answers": ["2"], "questions": [text("How many years of total experience do you have?")]},
    {"id": "unknown-skill", "ends": "stop", "asks": "Terraform", "answers": [], "questions": [text("How many years of experience do you have in Terraform?")]},
    {"id": "answer-refused-once", "ends": "stop", "asks": "notice period", "answers": ["30"], "questions": [text("What is your notice period (in days)?", retry="Please enter a valid answer")]},
    {"id": "walk-in", "ends": "stop", "asks": "face to face", "answers": [], "questions": [pick("Are you available for a face to face interview in Pune on Saturday?", "Yes", "No")]},
    {"id": "own-city", "ends": "applied", "answers": ["Yes"], "questions": [pick("Are you currently based in Pune?", "Yes", "No")]},
]

"""Item 21: a box that takes only an entry of the site's own list. The entry that is the applicant's fact is chosen, else he
is asked with the entries shown while the form stays open, and no other answer is lost. Invented people and places only."""
import json

import pytest

import career_apply_browser as cb
from reach_world import JOB, F, browser, isolated_form_environment, posting, world  # noqa: F401


def form(entries, label="Street Address", role="role=combobox aria-autocomplete=list aria-controls=lb aria-expanded=false", wait=300, need=3, second=""):
    """The list comes from a slow service and shows the entries that contain every typed word start; text that was not chosen is thrown away."""
    return posting(f"""<form id=f novalidate onsubmit="event.preventDefault();if(!f.dataset.pick)return;fetch('/send',{{method:'POST',body:new URLSearchParams(new FormData(f)).toString()}})
 .then(()=>{{document.body.innerHTML='<h2>Your application has been submitted.</h2>'}})">
<label for=nm>Full name *</label><input id=nm name=name required>
<div style="position:relative"><label for=ad>{label} *</label><input id=ad name=place {role} autocomplete=off required>
<ul id=lb role=listbox hidden style="position:absolute;top:100%;background:#fff"></ul></div>
<label for=em>Email *</label><input id=em type=email name=email required>{second}
<label for=cv>Resume *</label><input id=cv type=file name=resume required>
<button type=submit>Submit application</button></form>
<script>const all={json.dumps(entries)};let t;const plain=s=>s.toLowerCase().replace(/[^a-z0-9]+/g,' ').replace(/\\blane\\b/g,'ln').trim();
ad.oninput=()=>{{clearTimeout(t);delete f.dataset.pick;t=setTimeout(()=>{{const w=plain(ad.value).split(' ');
 const hit=ad.value.length<{need}?[]:all.filter(a=>w.every(x=>plain(a).split(' ').some(y=>y.startsWith(x))||a===ad.value));
 lb.innerHTML='';hit.forEach(a=>{{const li=document.createElement('li');li.setAttribute('role','option');li.textContent=a;li.style.cursor='pointer';
  li.onmousedown=e=>{{e.preventDefault();ad.value=a;f.dataset.pick=a;lb.hidden=true;ad.setAttribute('aria-expanded','false')}};lb.append(li)}});
 lb.hidden=!hit.length;ad.setAttribute('aria-expanded',String(!!hit.length))}},{wait})}};
ad.onblur=()=>setTimeout(()=>{{lb.hidden=true;if(!f.dataset.pick)ad.value=''}},150)</script>""")


def facts(F, value, label="Street Address", **more):  # noqa: F811
    import form_qa
    return dict(F, qa={**(F.get("qa") or {}), form_qa.answer_key(label): value}, **more)


class Owner:
    """Answers like the app does, and remembers what he was shown."""

    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def __call__(self, question, options=(), image=None):
        self.asked.append((question, list(options)))
        return self.reply(question, list(options)) if callable(self.reply) else self.reply


def run(world, page, facts, owner=None):  # noqa: F811
    return world({JOB: page, "https://careers.acme.com/send": "{}"}, facts=facts, ask_user=owner)


PUNE, DELHI = "12 Rose Ln, Pune, Maharashtra 411001, India", "12 Rose Ln, Delhi, India"


@pytest.mark.parametrize("wait", [300, 2200], ids=["quick", "slow"])
@pytest.mark.parametrize("typed", ["12 Rose Lane", "12 Rose Lane, Pune, Maharashtra"])
def test_the_entry_that_is_his_address_is_chosen(world, F, typed, wait):  # noqa: F811
    r = run(world, form([DELHI, PUNE, "12 Rose Ln, Mumbai, Maharashtra, India"], wait=wait), facts(F, typed), owner := Owner(""))
    assert r["status"] == "applied" and not owner.asked and "Pune" in r["sends"][0][2] and "Delhi" not in r["sends"][0][2], r


def test_a_plain_box_with_a_list_works_the_same(world, F):  # noqa: F811
    r = run(world, form([DELHI, PUNE], role=""), facts(F, "12 Rose Lane"))
    assert r["status"] == "applied" and "Pune" in r["sends"][0][2], r


@pytest.mark.parametrize("entries", [["14 Rose Ln, Pune, India", "12 Rose Ln, Delhi, India"], ["12 Rose Ln, Pune, India", "12 Rose Ln, Pune, Maharashtra, India"]],
                         ids=["none_is_his", "two_could_be_his"])
def test_no_single_entry_means_ask_with_the_entries_and_go_on(world, F, entries):  # noqa: F811
    owner = Owner(lambda q, o: o[-1] if o else "")
    r = run(world, form(entries), facts(F, "Rose Lane" if "14" in entries[0] else "12 Rose Lane"), owner)
    assert len(owner.asked) == 1 and set(owner.asked[0][1]) == set(entries), owner.asked
    assert r["status"] == "applied" and len(r["sends"]) == 1, r


def test_without_an_answer_only_this_box_is_open(world, F):  # noqa: F811
    r = run(world, form(["14 Rose Ln, Pune, India", "16 Rose Ln, Pune, India"]), facts(F, "Rose Lane"))
    assert r["status"] == "unresolved" and not r["submission_attempted"] and not r["sends"], r
    assert [m["label"][:14] for m in r["missing_fields"]] == ["Street Address"] and len(r["missing_fields"][0]["options"]) == 2, r
    assert r["filled"] >= 3, r  # the name, the mail address and the resume behind it were filled all the same


def test_a_list_that_stays_empty_leaves_only_this_box_open(world, F):  # noqa: F811
    r = run(world, form([], second="<label for=ct>City *</label><input id=ct name=city required>"), facts(F, "77 Unknown Road"))
    assert r["status"] == "unresolved" and not r["sends"] and "Street Address" in r["reason"] and [x[:14] for x in r["field_failures"]] == ["Street Address"], r
    assert r["filled"] >= 4, r


def test_the_street_alone_brings_up_the_list(world, F):  # noqa: F811
    page = form([PUNE, DELHI])
    r = run(world, page, facts(F, "Flat 3, 12 Rose Lane, Near Clock Tower, Pune 411001"), owner := Owner(lambda q, o: next(x for x in o if "Pune" in x)))
    assert r["status"] == "applied" and "Pune" in r["sends"][0][2] and len(owner.asked) <= 1, (r, owner.asked)


def test_a_school_with_its_short_name(world, F):  # noqa: F811
    r = run(world, form(["Riverdale Institute of Technology (RIT)", "Riverdale Institute of Technology, Delhi Campus", "Riverdale Institute of Arts"], label="School"),
            facts(dict(F, university="Riverdale Institute of Technology"), "Riverdale Institute of Technology", label="School"))
    assert r["status"] == "applied" and "%28RIT%29" in r["sends"][0][2], r


# ---------------------------------------------------------------- which entry is his fact, without a browser
HOME = {"city": "Pune", "state": "Maharashtra", "country": "India", "postal_code": "411001"}


@pytest.mark.parametrize("fact,entries,hit", [
    ("12 Rose Lane", [DELHI, PUNE], PUNE),
    ("12 Rose Lane", ["112 Rose Ln, Pune, India", "12 Rose Ln, Pune, India"], "12 Rose Ln, Pune, India"),
    ("12 Rose Lane", ["12 Rosewood Ln, Pune, India"], ""),
    ("12 Rose Lane", ["12 Rose Ln, Pune, India", "12 Rose Ln, Pune, Maharashtra, India"], ""),
    ("12 Rose Lane", ["12A Rose Ln, Pune, India"], ""),
    ("12 Rose Lane", ["12 Rose Ln, Pune, Texas, USA"], ""),
    ("12 Rose Lane", ["Rose Ln, Pune, India"], ""),
    ("12 Rose Lane", ["12 Rose Ln, Pune 411045, India"], ""),  # his postcode is another one
    ("Pune", ["Pune, Maharashtra, India", "Pune, Texas, USA"], "Pune, Maharashtra, India"),
    ("Beta Corp", ["Beta Corp", "Beta Corp Pune"], "Beta Corp"),
    ("Beta Corp", ["Beta Corporation of America"], ""),
    ("Riverdale Institute of Technology", ["Riverdale Institute of Technology (RIT)", "Riverdale Institute of Technology North"], "Riverdale Institute of Technology (RIT)"),
])
def test_which_entry_is_his_fact(fact, entries, hit):
    found = cb._own_entry(fact, entries, HOME, place="Beta" not in fact and "Riverdale" not in fact)
    assert (entries[found] if found is not None else "") == hit

"""Item 21, acceptance: a box that takes only an entry of the site's own list (street, city). The entry that is the owner's own is
chosen; when it is not certain he is asked with the entries; and one such box never throws away the rest of his answers.
Invented people, places and employer; the list comes from the local server, which also counts the applications."""
import json
from urllib.parse import parse_qs, urlsplit

import pytest

import form_qa
from accept_forms_world import COMPANY, JOB, PLACE, SITE, Owner, _site, browser, form, posting, profile, row, was_not_sent, was_sent, world  # noqa: F401

LIST = f"{SITE}/places"
PUNE, NAGPUR = "12 Thistle Ln, Pune, Maharashtra 411001, India", "12 Thistle Ln, Nagpur, Maharashtra 440001, India"
EAST, WEST = "12 Thistle Ln, East Side, Pune, India", "12 Thistle Ln, West Side, Pune, India"
STREET = "Street Address"
ROLE = "role=combobox aria-autocomplete=list aria-expanded=false aria-controls=entries"


def plain(text):
    return ["ln" if w == "lane" else w for w in "".join(c if c.isalnum() else " " for c in text.casefold()).split()]


def entry_form(world, entries, label=STREET, name="street", role=ROLE, wait=0.0, extra="", fails=False):  # noqa: F811
    """The site offers the entries that hold every typed word, from three letters on. Words that were not chosen from the list are
    removed when the box is left, and the form is refused without an entry."""
    def offer(request):
        typed = plain(parse_qs(urlsplit(request.url).query).get("q", [""])[0])
        return json.dumps([e for e in entries if typed and all(any(w.startswith(t) for w in plain(e)) for t in typed)])
    world.page(LIST, "oops" if fails else offer, status=500 if fails else 200, delay=wait)
    box = f'<div class=row style="position:relative"><label for=f_{name}>{label} *</label> <input id=f_{name} name={name} autocomplete=off {role}><ul id=entries role=listbox hidden style="position:absolute;background:#fff;border:1px solid"></ul></div>'
    script = f"""const box = document.getElementById('f_{name}'), list = document.getElementById('entries'); let picked = '', timer, round = 0;
      const shut = () => {{ list.hidden = true; list.innerHTML = ''; box.setAttribute('aria-expanded', 'false'); }};
      box.addEventListener('input', () => {{ if (box.value !== picked) picked = ''; clearTimeout(timer); const mine = ++round; if (box.value.length < 3) return shut();
        timer = setTimeout(() => fetch('/places?q=' + encodeURIComponent(box.value)).then(r => r.ok ? r.json() : []).then(found => {{ if (mine !== round || picked) return; shut();
          for (const t of found) {{ const li = document.createElement('li'); li.setAttribute('role', 'option'); li.textContent = t; li.onmousedown = e => e.preventDefault();
            li.onclick = () => {{ picked = t; box.value = t; shut(); }}; list.append(li); }}
          if (found.length) {{ list.hidden = false; box.setAttribute('aria-expanded', 'true'); }} }}), 150); }});
      box.addEventListener('blur', () => setTimeout(() => {{ if (box.value !== picked) box.value = ''; shut(); }}, 250));"""
    world.page(JOB, posting(form(extra=box + extra, script=script, before="if (!document.getElementById('f_%s').value) { say('%s: choose an entry of the list.'); return; }" % (name, label)))).takes()


def saved(question, answer):
    """He gave this answer in the app before."""
    form_qa.remember(question, answer, COMPANY, location=PLACE)


@pytest.mark.parametrize("role", [ROLE, ""], ids=["combobox", "plain_box"])
@pytest.mark.parametrize("wait", [0, 1.8], ids=["quick_list", "slow_list"])
def test_the_entry_with_his_street_and_city_is_chosen(world, role, wait):  # noqa: F811
    saved(STREET, "12 Thistle Lane")
    entry_form(world, [NAGPUR, PUNE], role=role, wait=wait)
    o = was_sent(world.go(), street=PUNE)
    assert not o.owner.about("Address"), o


def test_two_entries_that_could_be_his_are_shown_to_him_and_the_form_goes_on(world):  # noqa: F811
    saved(STREET, "12 Thistle Lane")
    entry_form(world, [EAST, WEST])
    o = was_sent(world.go(owner=Owner(("Address", lambda entries: next((e for e in entries if e == WEST), None)))), street=WEST)
    asked = o.owner.about("Address")
    assert len(asked) == 1 and {EAST, WEST} <= set(asked[0][1]), o


def test_an_address_he_types_during_the_run_is_matched_with_the_list(world):  # noqa: F811
    entry_form(world, [NAGPUR, PUNE])
    o = was_sent(world.go(owner=Owner(("Address", lambda entries: PUNE if entries else "12 Thistle Lane"))), street=PUNE)
    assert len(o.owner.about("Address")) <= 2, o


@pytest.mark.parametrize("entries", [[EAST, WEST], ["14 Thistle Ln, Pune, India"], []], ids=["two", "another_house", "none"])
def test_without_his_choice_nothing_is_sent_and_only_this_box_is_open(world, entries):  # noqa: F811
    saved(STREET, "12 Thistle Lane")
    entry_form(world, entries)
    o = was_not_sent(world.go())
    assert STREET in o.reason, o
    assert o.typed.get("name") and o.typed.get("email") and o.typed.get("resume"), f"the boxes around it were not filled\n{o}"
    assert [STREET in f["label"] for f in o.result.get("missing_fields") or []] == [True], f"the app cannot show him the one open box\n{o}"


def test_a_list_service_that_fails_leaves_only_this_box_open(world):  # noqa: F811
    saved(STREET, "12 Thistle Lane")
    entry_form(world, [PUNE], fails=True)
    o = was_not_sent(world.go())
    assert STREET in o.reason and o.typed.get("email"), o


def test_his_other_answers_are_kept_and_not_asked_again(world):  # noqa: F811
    more = row("Which on-call tool do you like most?", "tool") + row("Which badge colour do you want?", "badge")
    entry_form(world, [EAST, WEST], extra=more)
    replies = [("on-call tool", "Pagerbell"), ("badge colour", "Green")]
    first = was_not_sent(world.go(owner=Owner(*replies, ("Address", lambda entries: None if entries else "12 Thistle Lane"))))
    assert first.owner.about("on-call") and first.owner.about("badge"), first
    second = was_sent(world.go(again=first, owner=Owner(("Address", lambda entries: WEST if WEST in entries else "12 Thistle Lane"))), street=WEST, tool="Pagerbell", badge="Green")
    assert not second.owner.about("on-call|badge"), f"he is asked again what he answered already\n{second}"


@pytest.mark.parametrize("role", [ROLE, ""], ids=["combobox", "plain_box"])
def test_his_city_is_chosen_from_the_list(world, role):  # noqa: F811
    entry_form(world, ["Pune, Texas, United States", "Pune, Maharashtra, India"], label="City", name="city", role=role)
    o = was_sent(world.go(), city="Pune, Maharashtra, India")
    assert not o.owner.asked, o


def test_a_town_that_only_begins_like_his_city_is_never_chosen(world):  # noqa: F811
    entry_form(world, ["Punegaon, Assam, India", "Punewadi, Goa, India"], label="City", name="city")
    o = was_not_sent(world.go())
    assert "City" in o.reason, o


@pytest.mark.parametrize("entries,city", [(["Mumbai", "Pune"], "Pune"), (["Mumbai", "Nagpur"], None)], ids=["his_city", "not_his_city"])
def test_a_city_box_with_the_browsers_own_list(world, entries, city):  # noqa: F811
    """<datalist>: the page takes only one of its entries."""
    box = ('<div class=row><label for=f_city>City *</label> <input id=f_city name=city list=towns required><datalist id=towns>' + "".join(f"<option value='{e}'>" for e in entries) + "</datalist></div>")
    check = f"if (!{json.dumps(entries)}.includes(f.elements.city.value)) {{ say('City: choose an entry of the list.'); return; }}"
    world.page(JOB, posting(form(extra=box, before=check))).takes()
    o = world.go()
    was_sent(o, city=city) if city else was_not_sent(o)


def test_a_city_in_an_ordinary_list_box(world):  # noqa: F811
    box = "<div class=row><label for=f_city>City *</label> <select id=f_city name=city required><option value=''>Choose</option><option>Mumbai</option><option>Pune</option></select></div>"
    world.page(JOB, posting(form(extra=box))).takes()
    was_sent(world.go(), city="Pune")

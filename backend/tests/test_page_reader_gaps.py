"""Two gaps of the page reader: the name a component carries for the box in its shadow root, and what counts as a hint in a chat."""
import pytest

from test_page_reader import browser, by, page, read  # noqa: F401 - fixtures

FIELD = """<script>customElements.define('x-field', class extends HTMLElement { connectedCallback() {
  this.attachShadow({mode: 'open'}).innerHTML = this.dataset.inside || '<div><input aria-required=true></div>'; }});</script>"""


def test_a_component_names_the_box_in_its_shadow_root(page):
    fields = read(page, '<x-field label="First name"></x-field><x-field label="Email"></x-field><x-field aria-label="City"></x-field>' + FIELD)
    assert [d["question"] for d in fields] == ["First name", "Email", "City"] and all(d["need"] == "yes" for d in fields)
    assert by(fields, "First name")["peers"] == ["Email", "City"]


@pytest.mark.parametrize("inside,label,question", [
    ("<input aria-label='Last name'>", "Name", "Last name"),                       # its own name is nearer
    ("<label for=a>Father&#39;s name *</label><input id=a>", "Name", "Father's name *"),
    ("<label>Phone</label><input>", "Contact", "Phone"),                           # what a person reads inside the component
    ("<input placeholder='Type here'>", "Notice period", "Notice period"), ("<input placeholder='Taylor'>", "First name", "First name")])
def test_what_stands_inside_the_component_comes_first(page, inside, label, question):
    fields = read(page, f'<h3>About you</h3><x-field label="{label}" data-inside="{inside}"></x-field>' + FIELD)
    assert [d["question"] for d in fields] == [question]


def test_a_component_with_two_boxes_names_neither(page):
    fields = read(page, '<x-field label="First name" data-inside="<div><input><input></div>"></x-field>' + FIELD)
    assert len(fields) == 2 and all(d["question"] != "First name" for d in fields)
    assert all(d["question"] != "Select" for d in read(page, '<x-field label="Select"></x-field>' + FIELD))


def test_a_component_inside_a_component(page):
    fields = read(page, """<x-form label="Your details" data-inside=""></x-form><script>
      customElements.define('x-in', class extends HTMLElement { connectedCallback() { this.attachShadow({mode:'open'}).innerHTML = '<input>'; }});
      customElements.define('x-form', class extends HTMLElement { connectedCallback() { this.attachShadow({mode:'open'}).innerHTML = '<x-in label="First name"></x-in><x-in label="Last name"></x-in>'; }});</script>""")
    assert [d["question"] for d in fields] == ["First name", "Last name"]


def drawer(*said, field='<div class=textArea contenteditable=true data-placeholder="Type message here..."></div>', save='<div class=sendMsg tabindex=0>Save</div>'):
    rows = "".join(f'<li class="{who}Item"><div class={who}Msg>{t}</div></li>' for who, t in said)
    return f'<button>Apply</button><div class="chatbot_Drawer"><ul>{rows}</ul>{field}{save}</div>'


BOX = "What is your notice period?"


@pytest.mark.parametrize("save", ["<div class=sendMsg tabindex=0>Save</div>", "<div class=send><div class=sendMsg>Save</div></div>", "<button>Save</button>", "<div role=button>Save</div>", "<span class=btn-primary>Send</span>"])
@pytest.mark.parametrize("before,after,hint", [
    (["Kindly answer the questions"], [], ""), (["Hi Asha, thank you for your interest.", "Kindly answer the questions"], [], ""), ([], ["Only whole numbers"], "Only whole numbers"),
    (["Kindly answer the questions"], ["Only whole numbers", "In days"], "Only whole numbers | In days")])
def test_only_what_follows_the_question_explains_it(page, save, before, after, hint):
    d, = read(page, drawer(*[("bot", t) for t in before], ("bot", BOX), *[("bot", t) for t in after], save=save))
    assert (d["question"], d["hint"]) == (BOX, hint)


def test_an_answered_question_is_over(page):
    d, = read(page, drawer(("bot", "What is your expected CTC?"), ("user", "Is 9 lakh fine?"), ("bot", BOX)))
    assert (d["question"], d["hint"]) == (BOX, "")
    d, = read(page, drawer(("bot", "What is your current city?"), ("user", "Pune"), ("bot", "Notice period"), field="<input class=textArea>"))
    assert (d["question"], d["hint"]) == ("Notice period", "")


def test_the_choices_of_a_chat_question(page):
    radios = '<div><input type=radio id=Yes name=x value=Yes><label for=Yes>Yes</label><input type=radio id=No name=x value=No><label for=No>No</label></div>'
    d, = read(page, drawer(("bot", "Kindly answer the questions"), ("bot", "Are you willing to relocate?"), field=radios))
    assert (d["question"], d["hint"], [o["text"] for o in d["options"]]) == ("Are you willing to relocate?", "", ["Yes", "No"])


def test_the_words_on_a_button_are_no_hint_and_a_real_hint_stays(page):
    d, = read(page, "<form><div><label for=n>Notice period</label><input id=n><p>In days, please</p><button type=button>Clear</button></div></form>")
    assert d["question"] == "Notice period" and d["hint"] == "In days, please"
    d, = read(page, "<form><div><p>Only your official notice counts.</p><label for=n>Notice period</label><input id=n></div></form>")
    assert "official notice" in d["hint"]  # outside a chat the text above a label may still explain it

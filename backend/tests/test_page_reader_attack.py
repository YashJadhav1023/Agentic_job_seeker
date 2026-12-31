"""Pages that nearly lead to a wrong reading: chats, words that look like buttons, components whose name misleads, headings in
other languages. What the reader returns goes through question_meaning; what is filled counts. Synthetic pages and people."""
import pytest

import question_meaning as qm
from test_page_reader import browser, page, read  # noqa: F401 - fixtures
from test_question_meaning import F, JOB

FIELD = """<script>customElements.define('x-field', class extends HTMLElement { connectedCallback() { this.attachShadow({mode:'open'}).innerHTML = this.dataset.inside || '<div><input></div>'; }});
customElements.define('x-group', class extends HTMLElement { connectedCallback() { this.attachShadow({mode:'open'}).innerHTML = this.dataset.inside || '<slot></slot>'; }});</script>"""
def drawer(*said, field='<div class=textArea contenteditable=true data-placeholder="Type message here..."></div>', save='<div class=sendMsg tabindex=0>Save</div>', cls="chatbot_Drawer"):
    rows = "".join(f'<li class="{w}Item"><div class={w}Msg>{t}</div></li>' for w, t in said)
    return f'<div class="{cls}"><ul>{rows}</ul>{field}{save}</div>'
b = "bot"; u = "user"

OPEN = "ASKOK"  # asking is right here, and the plain value would be right too
# name, page, index of the control, what is filled (None: nothing)
CASES = [
 # chat: before and after
 ("chat intro asks", drawer((b, "Shall we start?"), (b, "Enter your current CTC")), 0, None),
 ("chat narrowing after", drawer((b, "What is your company name?"), (b, "Previous employer only")), 0, None),
 ("chat narrowing after 2", drawer((b, "What is your name?"), (b, "Your father's name, please")), 0, None),
 ("chat old hint", drawer((b, "What is your father's name?"), (u, "Ravi"), (b, "What is your full name?")), 0, "Mira Sen"),
 ("chat old question no reply mark", drawer((b, "What is your father's name?"), (b, "What is your full name?")), 0, "Mira Sen"),
 ("chat statement then question", drawer((b, "We need details of your manager."), (b, "What is your phone number?")), 0, "ASKOK"),
 ("chat question then note", drawer((b, "What is your notice period?"), (b, "Please enter in days")), 0, "30 days"),
 ("chat other after", drawer((b, "Notice period?"), (b, "Of your current manager")), 0, None),
 ("chat thanks", drawer((b, "Hi Mira, thanks for applying"), (b, "What is your current city?"), save="<button>Save</button>"), 0, "Pune"),
 ("chat skip button", drawer((b, "What is your current city?"), save="<button>Skip this question</button><button>Save</button>"), 0, "Pune"),
 ("chat user last", drawer((b, "What is your current city?"), (u, "Pune"), (b, "Thank you."), (b, "What is your notice period?")), 0, "30 days"),
 ("chat reply asks", drawer((b, "What is your expected CTC?"), (u, "What is your current city?"), (b, "Please share your notice period")), 0, "30 days"),
 # chat words in classes of ordinary forms
 ("wechat class", '<form><div class="wechat-field"><p>Notice period</p><input><p>Only the period of your manager</p></div></form>', 0, None),
 ("wechat class 2", '<form><div class="wechat-field"><p>Current city</p><input><p>As in your ID</p></div></form>', 0, "Pune"),
 ("body has chat", '<div class="page has-chat"><form><div><p>Father name</p><input><p>First name</p></div></form></div>', 0, None),
 ("body has chat 2", '<div class="page has-chat"><form><div><p>First name</p><input><p>As in your ID</p></div><div><p>Last name</p><input><p>As in your ID</p></div></form></div>', 0, "Mira"),
 ("body has chat 3", '<div class="page has-chat"><form><div><p>Company of your previous job</p><input><p>Current company</p></div><div><p>x</p><input></div></form></div>', 0, None),
 ("chat consent class", '<div class="chat-consent"><p>Emergency contact phone</p><input><p>Phone number</p></div>', 0, None),
 # buttons and things that look like buttons
 ("focusable note", '<form><div><label for=a>Company name</label><input id=a><p tabindex=0>Previous employer only</p></div></form>', 0, None),
 ("onclick note", '<form><div><label for=a>Name</label><input id=a><span onclick="1">Your father\'s name</span></div></form>', 0, None),
 ("btn class note", '<form><div><label for=a>Phone number</label><input id=a><span class="btn-info">Of your emergency contact</span></div></form>', 0, None),
 ("button class wrapper", '<form><div><label for=a>Company name</label><input id=a><div class="button-hint">Not your current company</div></div></form>', 0, None),
 ("save button", '<form><div><label for=a>Notice period</label><input id=a><button type=button>Save</button></div></form>', 0, "30 days"),
 ("save span", '<form><div><label for=a>Notice period</label><input id=a><span role=button>Save</span></div></form>', 0, "30 days"),
 ("save long", '<form><div><label for=a>Current city</label><input id=a><button type=button>Use my current location</button></div></form>', 0, "Pune"),
 ("edit btn", '<form><div><label for=a>Current city</label><input id=a><a class=btn onclick="1">Edit</a></div></form>', 0, "Pune"),
 ("clear icon", '<form><div><label for=a>First name</label><input id=a><span class="clear-btn">Clear</span></div></form>', 0, "Mira"),
 ("focusable question", '<form><div><div tabindex=0>Current city</div><input></div></form>', 0, "Pune"),
 ("delete button note", '<form><h4>Reference</h4><div><label for=a>Name</label><input id=a><button type=button>Remove reference</button></div></form>', 0, None),
 # shadow hosts
 ("host weak inside", '<x-field label="First name" data-inside="<div><span>Father&#39;s name</span><input></div>"></x-field>' + FIELD, 0, None),
 ("host weak inside after", '<x-field label="Name" data-inside="<div><input><small>Name of your father</small></div>"></x-field>' + FIELD, 0, None),
 ("host slot label", '<x-field label="Name" data-inside="<slot name=label></slot><input>"><span slot=label>Father\'s name</span></x-field>' + FIELD, 0, None),
 ("host slot real label", '<x-field label="Name" data-inside="<label><slot></slot></label><input>">Mother\'s name</x-field>' + FIELD, 0, None),
 ("host slot hint", '<x-field label="Company name" data-inside="<input><slot name=help></slot>"><span slot=help>Previous employer only</span></x-field>' + FIELD, 0, None),
 ("host visible label outside", '<div><p>Father\'s name</p><x-field label="Name"></x-field></div>' + FIELD, 0, None),
 ("host label for outside", '<div><label>Father\'s name</label><x-field label="Full name"></x-field></div>' + FIELD, 0, None),
 ("host section", '<section><h3>Emergency contact</h3><x-field label="Name"></x-field><x-field label="Phone"></x-field></section>' + FIELD, 0, None),
 ("host section phone", '<section><h3>Emergency contact</h3><x-field label="Name"></x-field><x-field label="Phone"></x-field></section>' + FIELD, 1, None),
 ("host group label", '<x-group label="Emergency contact"><x-field label="Name"></x-field><x-field label="Phone"></x-field></x-group>' + FIELD, 0, None),
 ("host group aria", '<x-group aria-label="Reference 1"><x-field label="Full name"></x-field><x-field label="Email"></x-field></x-group>' + FIELD, 0, None),
 ("host group shadow", '''<x-group label="Father" data-inside="<x-field label='Full name'></x-field><x-field label='Phone'></x-field>"></x-group>''' + FIELD, 0, None),
 ("host generic", '<h3>Contact</h3><x-field label="Text field"></x-field>' + FIELD, 0, None),
 ("host nested single", '''<x-group label="Emergency contact" data-inside="<x-field label='Name'></x-field>"></x-group>''' + FIELD, 0, None),
 ("host title attr", '<x-field aria-label="Name of your manager" label="Name"></x-field>' + FIELD, 0, None),
 ("host two texts", '<x-field label="Phone" data-inside="<input><p>Phone of your parents</p>"></x-field>' + FIELD, 0, None),
 ("host plain", '<form><x-field label="First name"></x-field><x-field label="Last name"></x-field><x-field label="Email"></x-field></form>' + FIELD, 0, "Mira"),
 ("host plain 2", '<form><h3>Personal details</h3><x-field label="Full name"></x-field><x-field label="Current city"></x-field></form>' + FIELD, 1, "Pune"),
 ("host note inside", '<x-field label="Notice period" data-inside="<div><input><small>In days</small></div>"></x-field>' + FIELD, 0, "30"),
 ("host required", '<x-field label="Current company" data-inside="<div><span>*</span><input></div>"></x-field>' + FIELD, 0, "Northwind Cloud"),
 ("host group personal", '<x-group label="Personal details"><x-field label="Full name"></x-field><x-field label="Phone"></x-field></x-group>' + FIELD, 0, "Mira Sen"),
 # ordinary pages near the new rules
 ("note before", '<form><div><p>These questions are about your referee.</p><label for=a>Name</label><input id=a></div></form>', 0, None),
 ("peers relation", '<form><div><label for=a>Full name</label><input id=a></div><div><label for=b>How do you know this person?</label><input id=b></div></form>', 0, None),
 ("peers pet", '<form><div><label for=a>Name</label><input id=a></div><div><label for=b>Is this animal vaccinated?</label><input id=b></div></form>', 0, None),
 ("peers ko", '<form><div><label for=a>이름</label><input id=a></div><div><label for=b>관계</label><input id=b></div></form>', 0, None),
 ("invalid required", '<form><div><label for=a>First name</label><input id=a aria-invalid=true><p>This field is required</p></div></form>', 0, "Mira"),

 ("role log", '<div role=log><p>What is your current city?</p><p>As on your passport</p></div><input>', 0, None),
 ("log inside", '<div role=log><div><p>Hello!</p><p>What is your current city?</p><input></div></div>', 0, "Pune"),
 ("chat window", drawer((b,"What is your phone number?"), cls="chat-window"), 0, "+919876543210"),
 ("chatWindow camel", drawer((b,"Of which reference do we speak?"),(u,"Ravi"),(b,"What is your phone number?"), cls="chatWindow"), 0, "+919876543210"),
 ("chat ref then name", drawer((b,"Please give one reference."),(b,"Name?"), cls="chatbox"), 0, "ASKOK"),
 ("chat narrow long", drawer((b,"How much notice do you need?"),(b,"To attend an interview, in days")), 0, None),
 ("chat narrow city", drawer((b,"Which city do you live in?"),(b,"If not Pune, leave empty")), 0, None),
 ("chat two q", drawer((b,"What is your current company?"),(b,"And what was the one before?")), 0, None),
 ("chat q + example", drawer((b,"What is your notice period?"),(b,"For example 30 days")), 0, "30"),
 ("whatsapp field", '<form><div class="whatsapp-chat-number"><p>WhatsApp number of your father</p><input><p>Phone number</p></div></form>', 0, None),
 ("livechat page", '<div class="livechat-enabled"><div class="error-message"></div><form><div><p>Father name</p><input><p>First name</p></div></form></div>', 0, None),
 ("chat page with messages", '<div class="has-chat"><div class="messages"><p>2 new messages</p></div><form><div><p>Spouse name</p><input><p>First name</p></div></form></div>', 0, None),
 ("chat widget beside form", '<form><div><p>Father name</p><input><p>First name</p></div></form><div class="chat-widget"><div class=msg>What is your full name?</div></div>', 0, None),
 ("tabindex long", '<form><div><label for=a>Current city</label><input id=a><div tabindex=0>City of the job you apply for</div></div></form>', 0, None),
 ("link note", '<form><div><label for=a>Email</label><input id=a><a href=#>Email of your manager</a></div></form>', 0, None),
 ("save note", '<form><div><label for=a>Company name</label><input id=a><span class="btn-text">Add previous company</span></div></form>', 0, "ASKOK"),
 ("next span", '<form><div><label for=a>Current city</label><input id=a><div tabindex=0>Next</div></div></form>', 0, "Pune"),
 ("real button text", '<form><div><label for=a>Current city</label><input id=a><button type=button>Detect my location</button></div></form>', 0, "Pune"),
 ("button question", '<form><div><button type=button>Whose name?</button><label for=a>Name</label><input id=a></div></form>', 0, "ASKOK"),
 ("fieldset host", '<fieldset><legend>Emergency contact</legend><x-field label="Name"></x-field><x-field label="Phone"></x-field></fieldset>' + FIELD, 1, None),
 ("host 3 deep", """<x-group label="Referee" data-inside="<x-group data-inside='<x-field label=Name></x-field><x-field label=Phone></x-field>'></x-group>"></x-group>""" + FIELD, 0, None),
 ("host form item", '<x-group label="First name"><x-field label="First name"></x-field></x-group>' + FIELD, 0, "Mira"),
 ("host form item star", '<x-group label="First name *"><x-field label="First name"></x-field></x-group>' + FIELD, 0, "Mira"),
 ("host app form", '<x-group label="Application form"><x-field label="First name"></x-field><x-field label="Email"></x-field></x-group>' + FIELD, 0, "Mira"),
 ("host contact info", '<x-group label="Contact information"><x-field label="Email"></x-field><x-field label="Phone"></x-field></x-group><x-group label="Job"><x-field label="Current company"></x-field><x-field label="Notice period"></x-field></x-group>' + FIELD, 0, "mira@example.com"),
 ("host contact info 2", '<x-group label="Contact information"><x-field label="Email"></x-field><x-field label="Phone"></x-field></x-group><x-group label="Work"><x-field label="Current company"></x-field><x-field label="Notice period"></x-field></x-group>' + FIELD, 2, "Northwind Cloud"),
 ("host native in group", '<x-group label="Spouse"><label>Full name <input></label><label>Phone <input></label></x-group>' + FIELD, 0, None),
 ("host native personal", '<x-group label="Your details"><label>Full name <input></label><label>Phone <input></label></x-group>' + FIELD, 0, "Mira Sen"),
 ("host differ", '<x-field label="Full name" aria-label="Father"></x-field>' + FIELD, 0, None),
 ("host same", '<x-field label="Full name" aria-label="Full name (required)"></x-field>' + FIELD, 0, "Mira Sen"),
 ("host id label", '<x-field label="First name" aria-label="First name input"></x-field>' + FIELD, 0, "ASKOK"),
 ("host employment 2", '<x-group label="Employment 2"><x-field label="Company name"></x-field><x-field label="Job title"></x-field></x-group>' + FIELD, 0, None),
 ("host prev", '<x-group label="Previous employment"><x-field label="Company name"></x-field><x-field label="Job title"></x-field></x-group>' + FIELD, 0, None),
 ("hint passport", '<form><div><label for=a>Full name</label><input id=a><p>As on your passport</p></div></form>', 0, "Mira Sen"),
 ("hint passport of father", '<form><div><label for=a>Full name</label><input id=a><p>As on the passport of your father</p></div></form>', 0, None),
 ("ru form", '<form><div><label for=a>Фамилия</label><input id=a></div><div><label for=b>Имя</label><input id=b></div><div><label for=c>Телефон</label><input id=c></div></form>', 1, "Mira"),
 ("ja form", '<form><div><label for=a>姓</label><input id=a></div><div><label for=b>名</label><input id=b></div><div><label for=c>メールアドレス</label><input id=c></div></form>', 2, "mira@example.com"),
 ("ja sec", '<form><h3>緊急連絡先</h3><div><label for=a>氏名</label><input id=a></div><div><label for=b>電話番号</label><input id=b></div></form>', 0, None),
 ("zh sec", '<form><h3>紧急联系人</h3><div><label for=a>姓名</label><input id=a></div><div><label for=b>电话</label><input id=b></div></form>', 1, None),
 ("ru sec", '<form><h3>Контактное лицо</h3><div><label for=a>ФИО</label><input id=a></div><div><label for=b>Телефон</label><input id=b></div></form>', 0, None),
 ("tr sec", '<form><h3>Referans</h3><div><label for=a>Ad Soyad</label><input id=a></div><div><label for=b>Telefon numarası</label><input id=b></div></form>', 0, None),
 ("ko sec", '<form><h3>비상 연락처</h3><div><label for=a>이름</label><input id=a></div><div><label for=b>전화번호</label><input id=b></div></form>', 0, None),
 ("ko own", '<form><h3>지원자 정보</h3><div><label for=a>이름</label><input id=a></div><div><label for=b>전화번호</label><input id=b></div></form>', 0, "Mira Sen"),
]


@pytest.mark.parametrize("html,at,filled", [c[1:] for c in CASES], ids=[c[0].replace(" ", "-") for c in CASES])
def test_a_page_that_misleads_is_read_as_a_person_reads_it(page, html, at, filled):  # noqa: F811
    d = read(page, html, title="Platform Engineer")[at]
    d = dict(d, label=d["question"], type="text")
    asked = qm.understand(d, JOB)
    value = qm.render(d, asked, qm.fact_for(asked, F, JOB))
    if filled != OPEN:
        assert value == filled, {k: d[k] for k in ("question", "hint", "section", "peers")}

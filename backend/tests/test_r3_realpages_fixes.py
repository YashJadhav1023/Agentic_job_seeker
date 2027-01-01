"""Round 3 "real pages" traps RP-1..RP-14, the ones that need no browser. Invented people, companies and wordings.

The page scripts (RP-1, 3, 5, 6, 12, 13) are proved in test_r3_realpages_browser.py."""
import pytest

import career_apply_blanks as blanks
import career_apply_browser as cb
import career_apply_decide as cad
import career_apply_upload as up
import question_meaning as qm
from ats import greenhouse, portals, workday
from career_apply_fields import DECLINE_RX

JOB = {"company": "Fabrikam", "location": "Pune, India", "title": "Platform Engineer", "source": "linkedin"}
F = {"name": "Mira Sen", "first": "Mira", "last": "Sen", "country": "India", "city": "Pune", "grad_year": "2022",
     "earliest_start_date": "2027-03-18", "notice_days": 30, "serving_notice": True, "company": "Northwind Cloud"}


# ---------------------------------------------------------------- RP-2
@pytest.mark.parametrize("value,other", [("東京", "大阪"), ("C++", "C#"), ("B2/C1", "B2-C1"), ("C++", "C"), ("が", "か")])
def test_rp2_different_choices_never_fold_to_the_same(value, other):
    assert greenhouse._fold_alnum(value) != greenhouse._fold_alnum(other)
    assert greenhouse.pick_combobox_option([other], value) is None
    assert greenhouse.pick_combobox_option([other, value], value) == 1


def test_rp2_empty_folded_text_matches_nothing(monkeypatch):
    monkeypatch.setattr(greenhouse, "_selected_value", lambda loc: "???")
    assert not greenhouse._matches_selected(None, "!!!")


def test_rp2_punctuation_still_does_not_matter():
    assert greenhouse.pick_combobox_option(["St. Xavier's College"], "St Xaviers College") == 0
    assert greenhouse.pick_combobox_option(["University of Example - North"], "University of Example, North") == 0
    assert greenhouse.pick_combobox_option(["Example University Urbana-Champaign"], "Example University Urbana Champaign") == 0


# ---------------------------------------------------------------- RP-4
def _date_widget(ident, label, part="Year", **extra):
    return {"id": f"{ident}-dateSection{part}-input", "label": label, "section": "", "required": False, "value": "", **extra}


def test_rp4_graduation_year_only_for_the_first_school():
    first = _date_widget("education-1--lastYearAttended", "To (Actual or Expected)", where={"entry": 1})
    second = _date_widget("education-2--lastYearAttended", "To (Actual or Expected)", where={"entry": 2})
    assert workday._date_value(first, F, JOB) == "2022"
    assert workday._date_value(second, F, JOB) == ""
    assert workday._date_value(_date_widget("education-9--lastYearAttended", "To", first_education=False), F, JOB) == ""


@pytest.mark.parametrize("label", ["Last certification date", "Date of issue", "License expiry date", "Date of award", "Birth date",
                                   "Date of last review"])
def test_rp4_other_dates_are_not_signature_dates(label):
    assert not workday._is_signature_date(_date_widget("date", label, "Month"))


@pytest.mark.parametrize("ident,label", [("selfIdentify--dateSignedOn", "Date"), ("q7", "Today's Date"), ("q8", "Date*"), ("q9", "Signature date")])
def test_rp4_signature_dates_still_are(ident, label):
    assert workday._is_signature_date(_date_widget(ident, label, "Month"))


# ---------------------------------------------------------------- RP-7
@pytest.mark.parametrize("option,region,country", [("Portland, Maine, United States", "ME", "United States"),
                                                   ("Portland, ME, United States", "Maine", "United States"),
                                                   ("Portland, Victoria, Australia", "VIC", "Australia"),
                                                   ("Portland, Ontario, Canada", "ON", "Canada")])
def test_rp7_region_names_and_codes_are_the_same_region(option, region, country):
    assert greenhouse.pick_combobox_option([option], "Portland", is_city=True, region=region, country=country) == 0


@pytest.mark.parametrize("option", ["Portland, Oregon, United States", "Portland, Oregon", "Portland, OR", "Portland, OR, United States"])
def test_rp7_maine_never_matches_oregon(option):
    assert greenhouse.pick_combobox_option([option], "Portland", is_city=True, region="ME", country="United States") is None
    assert not greenhouse._state_matches("Oregon", "ME")


# ---------------------------------------------------------------- RP-8
@pytest.mark.parametrize("text,limit", [("2 MiB max", 2 * 1048576), ("max. 2 Mo", 2 * 1048576), ("2MB per file", 2 * 1048576),
                                        ("up to 1,024 KB", 1024 * 1024), ("Maximum 1 024 Ko", 1024 * 1024), ("max 2,5 MB", 2.5 * 1048576),
                                        ("max size 512KiB", 512 * 1024), ("maximal 1.024 KB", 1024 * 1024), ("6 mo of experience", None)])
def test_rp8_size_limits(text, limit):
    assert up.size_limit(text) == limit


@pytest.mark.parametrize("accept", [".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                    ".docx,.pdf"])
def test_rp8_docx_is_not_doc(accept):
    assert up.type_problem(accept, ".doc")


@pytest.mark.parametrize("accept,suffix", [(".doc,.docx", ".doc"), ("application/msword", ".doc"), ("text/rtf", ".rtf"), ("application/*", ".docx")])
def test_rp8_listed_types_pass(accept, suffix):
    assert up.type_problem(accept, suffix) == ""


# ---------------------------------------------------------------- RP-9
@pytest.mark.parametrize("text", ["I do not wish to relocate", "I decline night shifts", "I prefer not to work weekends",
                                  "I do not want to travel", "Declined offers in the past year", "I choose not to relocate"])
def test_rp9_a_substantive_no_is_no_decline(text):
    assert not DECLINE_RX.search(text)


@pytest.mark.parametrize("text", ["Decline To Self Identify", "I don't wish to answer", "I do not want to answer", "Prefer not to say",
                                  "I prefer not to disclose", "Choose not to self-identify", "Decline", "I decline to answer",
                                  "Rather not say", "Not specified", "I do not wish to provide this information", "Prefer not to say."])
def test_rp9_disclosure_refusals_still_are(text):
    assert DECLINE_RX.search(text)


class _Box:
    first = property(lambda self: self)

    def __init__(self, ticked, sel):
        self.ticked, self.sel = ticked, sel

    def check(self, **_):
        self.ticked.append(self.sel)

    def evaluate(self, *_a, **_k):
        return None


class _Groups:
    def __init__(self, groups):
        self.groups, self.ticked = groups, []

    def evaluate(self, *_):
        return self.groups

    def locator(self, sel):
        return _Box(self.ticked, sel)


def test_rp9_workday_ticks_a_refusal_only_in_a_demographic_group():
    shifts = _Groups([{"k": "a", "text": "Shift preferences", "options": ["Days", "Prefer not to say"]}])
    workday._decline_self_identify(shifts)
    assert shifts.ticked == []
    disability = _Groups([{"k": "b", "text": "Please check one of the boxes below",
                           "options": ["Yes, I have a disability", "No, I do not have a disability", "I do not want to answer"]}])
    workday._decline_self_identify(disability)
    assert disability.ticked == ['[data-ajs-gi="b_2"]']


# ---------------------------------------------------------------- RP-10
def _start(kind_of_input, **extra):
    return {"kind": "text", "type": kind_of_input, "label": "Earliest start date", "options": [], "value": "", "required": True, "need": "yes", **extra}


@pytest.mark.parametrize("kind_of_input,want", [("month", "2027-03"), ("week", "2027-W11"), ("date", "2027-03-18"), ("datetime-local", None)])
def test_rp10_native_date_inputs_take_their_own_format(kind_of_input, want):
    d = _start(kind_of_input)
    assert qm.render(d, qm.understand(d, JOB), qm.Fact("earliest_start_date", "date", "2027-03-18")) == want


@pytest.mark.parametrize("kind_of_input,answer,want", [
    ("month", "2027-03-18", "2027-03"), ("month", "2027-03", "2027-03"), ("week", "2027-03-18", "2027-W11"), ("week", "2027-W11", "2027-W11"),
    ("datetime-local", "2027-03-18", None), ("datetime-local", "2027-03-18 14:30", "2027-03-18T14:30"), ("datetime-local", "2027-03-18T09:05", "2027-03-18T09:05")])
def test_rp10_the_owners_date_is_written_for_the_input_or_asked(kind_of_input, answer, want):
    d = _start(kind_of_input)
    got = cad._said(d, qm.understand(d, JOB), answer, "saved answer")
    assert (got and got[1]) == want


# ---------------------------------------------------------------- RP-11
POSTING = "3f2a9c1e-77aa-4b0e-9d11-0a1b2c3d4e5f"
HEX = "9f8e7d6c5b4a"


@pytest.mark.parametrize("kind,one,other", [
    ("rippling", f"https://ats.rippling.com/en-US/fabrikam/jobs/{POSTING}", f"https://ats.rippling.com/fabrikam/jobs/{POSTING}/apply"),
    ("recruitee", "https://fabrikam.recruitee.com/l/en/o/platform-engineer/c/new", "https://fabrikam.recruitee.com/o/platform-engineer"),
    ("teamtailor", "https://fabrikam.teamtailor.com/en/jobs/4411-platform-engineer/applications/new", "https://fabrikam.teamtailor.com/jobs/4411-platform-engineer"),
    ("teamtailor", "https://fabrikam.teamtailor.com/fr-CA/jobs/4411", "https://fabrikam.teamtailor.com/jobs/4411-ingenieur"),
    ("breezy", f"https://fabrikam.breezy.hr/p/{HEX}-platform-engineer-remote-and-a-very-long-extended-title-of-the-role/apply",
     f"https://fabrikam.breezy.hr/p/{HEX}-platform-engineer"),
])
def test_rp11_one_posting_in_two_addresses(kind, one, other):
    assert portals.identity(kind, one) and portals.identity(kind, one) == portals.identity(kind, other)
    assert portals.consistent(other, one)


def test_rp11_another_posting_stays_another():
    assert not portals.consistent(f"https://fabrikam.breezy.hr/p/{HEX}-engineer", "https://fabrikam.breezy.hr/p/1111111111aa-engineer/apply")
    assert not portals.consistent("https://fabrikam.teamtailor.com/jobs/4411-x", "https://fabrikam.teamtailor.com/en/jobs/4412-x")
    assert portals.identity("rippling", f"https://ats.rippling.com/it/jobs/{POSTING}") == ("it", POSTING)  # a two-letter employer


# ---------------------------------------------------------------- RP-12, RP-14 (a large multiple choice)
def _multi(options, **extra):
    return {"kind": "select", "type": "select", "multi": True, "label": "Which tools have you used?", "required": True, "need": "yes", "value": "", "i": "e1",
            "tag": "select", "options": [{"text": o, "value": f"v{n}"} for n, o in enumerate(options)], **extra}


TOOLS = [f"Tool {n:02d}" for n in range(60)]


def test_rp12_every_chosen_entry_is_decided():
    d = _multi(TOOLS)
    typed = {cad._once_key(d): '["Tool 03", "Tool 41", "Tool 59"]'}
    assert cad.decide(d, dict(F, _only_here=typed), JOB)[:2] == ("select", [3, 41, 59])


def test_rp12_one_unknown_entry_asks_and_picks_nothing():
    d = _multi(TOOLS)
    assert cad.decide(d, dict(F, _only_here={cad._once_key(d): '["Tool 03", "Tool 99"]'}), JOB)[0] == "unresolved"


def test_rp12_the_whole_selection_is_compared():
    d = _multi(["Go", "Rust", "Zig"], value="v0", selected=[0, 2])
    assert qm.same_value(d, "select", [0, 2])
    assert not qm.same_value(d, "select", [0])
    assert not qm.same_value(d, "select", [0, 1])
    assert not up._is_lost(d, "select", [0, 2])
    assert up._is_lost(dict(d, selected=[0]), "select", [0, 2])


class _Select:
    first = property(lambda self: self)

    def __init__(self, keeps=None):
        self.keeps, self.chosen = keeps, []

    def locator(self, _):
        return self

    def select_option(self, index, **_):
        self.chosen = index if isinstance(index, list) else [index]
        if self.keeps is not None:
            self.chosen = self.chosen[:self.keeps]

    def evaluate(self, js, *_a, **_k):
        return list(self.chosen) if "selectedOptions" in js else None

    def input_value(self, **_):
        return f"v{self.chosen[0]}" if self.chosen else ""


def test_rp12_all_options_are_selected_and_read_back():
    page = _Select()
    assert cb._apply_control(page, _multi(["Go", "Rust", "Zig"]), "select", [0, 2]) and page.chosen == [0, 2]
    assert not cb._apply_control(_Select(keeps=1), _multi(["Go", "Rust", "Zig"]), "select", [0, 2])


# ---------------------------------------------------------------- RP-13
def _box(i, **extra):
    return {"kind": "checkbox", "i": i, "label": f"Box {i}", "group": "Agreements", "required": True, "checked": False, "held": False, **extra}


def test_rp13_independent_required_boxes_are_each_checked(monkeypatch):
    descs = [_box("1", checked=True, held=True, own_required=True), _box("2", own_required=True), _box("3", own_required=True)]
    monkeypatch.setattr(blanks, "look", lambda scope, strict=False: blanks.settle(descs))
    assert [d["i"] for d in blanks.gaps(None)] == ["2", "3"]


def test_rp13_a_proven_one_of_many_group_is_satisfied_by_one(monkeypatch):
    descs = [_box("1", checked=True, held=True, own_required=True, one_of=True), _box("2", own_required=True, one_of=True)]
    monkeypatch.setattr(blanks, "look", lambda scope, strict=False: blanks.settle(descs))
    assert blanks.gaps(None) == []


# ---------------------------------------------------------------- RP-14
def test_rp14_a_photo_or_video_slot_never_takes_the_resume():
    assert up.type_problem("image/png, image/jpeg", ".pdf")
    assert up.type_problem("video/*", ".pdf")


def test_rp14_a_video_question_is_not_answered_with_text():
    d = {"kind": "unknown", "type": "", "label": "Record a short video introducing yourself", "required": True, "need": "yes", "options": [], "value": ""}
    assert cad.decide(d, F, JOB)[0] == "unresolved"

"""Gaps other teams proved in question_meaning: the level of a degree, whose box it is beside one unreadable neighbour,
identity labels in other scripts, a few ordinary wordings, government numbers, and the notice rule for a saved answer.

Every gap comes with look-alikes that must stay asked. Synthetic people and companies only."""
import pytest

import question_canonical as qc
import question_meaning as qm
from question_meaning import fact_for, match, render, same_question, understand
from test_question_meaning import F, JOB, YN, answer, field

LEVELS = ["High School", "Bachelors", "Masters", "PhD"]
RULED = {**F, "answer_rules": {qm.RULE_LONGER_NOTICE: True}}


# ------------------------------------------------------------------------------- 1. a list of levels under "Degree"
@pytest.mark.parametrize("degree,level,options,expected", [
    ("B.Tech Computer Science", "Bachelor's", LEVELS, "Bachelors"), ("B.Tech Computer Science", "", LEVELS, "Bachelors"), ("Bachelor of Engineering (Computer)", "", LEVELS, "Bachelors"),
    ("M.Tech Robotics", "Master's", LEVELS, "Masters"), ("Diploma in Civil Engineering", "", ["High School", "Diploma", "Bachelors"], "Diploma"), ("", "Bachelor's degree", LEVELS, "Bachelors"),
    ("B.Tech Computer Science", "Bachelor's", ["B.Tech", "Bachelors", "M.Tech"], "B.Tech"), ("B.Sc Physics", "Bachelor's", ["B.Tech", "B.Sc", "M.Sc"], "B.Sc"),
    # look-alikes: a higher, a lower or only a similar level is never taken
    ("B.Tech Computer Science", "Bachelor's", ["High School", "Masters", "PhD"], None), ("Diploma in Civil Engineering", "Diploma", LEVELS, None), ("Diploma in Civil Engineering", "Diploma", ["High School", "Associate", "Bachelors"], None),
    ("B.Tech Computer Science", "Bachelor's", ["B.Arch", "M.Tech"], None), ("Fashion styling", "", LEVELS, None), ("B.Tech Computer Science", "Master's", LEVELS, None),
    ("M.Sc Physics", "Master's", ["Bachelors", "Post Graduate Diploma"], None), ("B.Tech Computer Science", "Bachelor's", ["Bachelors", "Bachelor's degree"], None)])
def test_degree_with_a_list_of_levels(degree, level, options, expected):
    assert answer("Degree", options, F={**F, "degree": degree, "degree_level": level}) == expected


def test_a_text_box_still_takes_the_name_of_the_degree():
    assert answer("Degree") == "B.Tech Computer Science"
    assert answer("Degree", F={**F, "degree": ""}) is None  # "Bachelor's" is a level, no name


def test_the_highest_level_never_falls_back_to_a_lower_degree():
    both = {**F, "degree": "B.Tech Computer Science", "degree_level": "Master's"}
    assert answer("Highest qualification", ["B.Tech", "M.Tech"], F=both) is None
    assert answer("Highest qualification", ["Bachelor's", "Master's"], F=both) == "Master's"
    assert answer("Highest qualification", ["B.Tech", "M.Tech"]) == "B.Tech"


# ------------------------------------------------------------------------------- 2. whose data stands beside one unreadable box
@pytest.mark.parametrize("label", ["First name", "Last name", "Full name", "Legal first name", "Your name", "Your email", "Current company", "Current designation", "Current city", "Which city do you live in?",
                                   "Where are you based?", "What is your phone number?", "Total experience", "Vorname"])
@pytest.mark.parametrize("beside", ["Team size", "Shift timing", "Hobbies and interests"])
def test_a_label_that_names_the_applicant_keeps_its_owner(label, beside):
    a = understand(field(label, peers=[beside]), JOB)
    assert a.topic and a.subject == "me" and fact_for(a, F, JOB) is not None


@pytest.mark.parametrize("beside", ["Shoe size", "Landlord", "Zorblat"])
def test_beside_a_word_nobody_knows_only_a_label_about_the_reader_keeps_its_owner(beside):
    for label in ("Your name", "Your email", "Current company", "Current city", "Which city do you live in?", "What is your phone number?"):
        assert understand(field(label, peers=[beside]), JOB).subject == "me", label
    for label in ("Name", "First name", "Last name", "Full name", "Email", "City"):  # a box of somebody else is possible
        assert understand(field(label, peers=[beside]), JOB).subject == "unknown", label


@pytest.mark.parametrize("label", ["Name", "Email", "Phone", "City", "Years of experience"])
def test_a_question_only_an_applicant_is_asked_makes_it_his_form(label):
    assert understand(field(label, peers=["Team size", "Why do you want to work here?"]), JOB).subject == "me"
    assert understand(field(label, peers=["Team size", "Upload your resume"]), JOB).subject == "me"
    assert understand(field(label, peers=["Team size"]), JOB).subject == "unknown"


@pytest.mark.parametrize("label,around", [
    ("Name", {"peers": ["Dosage"]}), ("Name", {"peers": ["Pet"]}), ("First name", {"peers": ["Dosage"]}), ("First name", {"peers": ["Last name", "Dosage"]}), ("Full name", {"peers": ["Patient ID"]}), ("Full name", {"peers": ["Breed"]}),
    ("Name", {"peers": ["Serial number"]}), ("First name", {"peers": ["Relationship"]}), ("First name", {"peers": ["Occupation"]}), ("Full name", {"peers": ["Relationship to you"]}), ("Name", {"peers": ["How do you know them?"]}),
    ("First name", {"section": "Emergency contact", "peers": ["Team size"]}), ("Full name", {"section": "Reference 1", "peers": ["Team size"]}), ("Full name", {"section": "Father", "peers": ["Team size"]}),
    ("First name", {"section": "Patient", "peers": ["Team size"]}), ("Current company", {"section": "Employment 2", "peers": ["Team size"]}), ("Current company", {"section": "Reference", "peers": ["Team size"]}),
    ("Current address city", {"section": "Emergency contact", "peers": ["Team size"]}), ("Email", {"peers": ["Relationship", "Full name of referee"]}), ("Phone number", {"peers": ["School name", "Principal"]}),
    ("Current company", {"peers": ["Name of referee", "Relationship"]}), ("First name", {"peers": ["Emergency contact"]}),
    ("Years of experience", {"peers": ["Tool"]}), ("How many years of experience do you have?", {"peers": ["Tool"]}), ("Total experience", {"peers": ["Technology"]}), ("Your name", {"peers": ["Dosage"]}), ("Company name", {"peers": ["Team size"]})])
def test_another_persons_or_a_things_block_is_still_asked(label, around):
    assert answer(label, **around) is None


def test_a_question_about_his_vehicle_does_not_make_it_the_form_of_a_vehicle():
    for beside in ("Do you own a vehicle?", "Do you have your own vehicle?"):
        assert answer("Name", peers=["Email", "Phone", beside]) == "Mira Sen"
    assert answer("Name", peers=["Email", "Phone", "Vehicle"]) is None


@pytest.mark.parametrize("peers,expected", [(["Vorname", "E-Mail"], "Sen"), (["Nachname"], "Mira"), (["First name", "Last name"], None), (["First name"], None)])
def test_name_beside_the_other_half_of_the_name(peers, expected):
    assert answer("Name", peers=peers) == expected


# ------------------------------------------------------------------------------- 3. identity labels in other scripts
READ = {
    "name": ["\u092a\u0942\u0930\u093e \u0928\u093e\u092e", "\u0906\u092a\u0915\u093e \u0928\u093e\u092e", "\u0928\u093e\u092e", "\uc774\ub984", "\uc131\uba85", "\uc131\ud568", "\uc774\ub984 *", "\uc774\ub984 (Name)", "Full name / \uc131\uba85",
             "\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u0643\u0627\u0645\u0644", "\u0627\u0644\u0625\u0633\u0645 \u0627\u0644\u0643\u0627\u0645\u0644", "\u0627\u0644\u0627\u0633\u0645", "\u0627\u0633\u0645\u0643 \u0627\u0644\u0643\u0627\u0645\u0644",
             "\u05e9\u05dd \u05de\u05dc\u05d0", "\u05e9\u05dd", "\u05e9\u05dd \u05e4\u05e8\u05d8\u05d9 \u05d5\u05e9\u05dd \u05de\u05e9\u05e4\u05d7\u05d4"],
    "first": ["\u092a\u0939\u0932\u093e \u0928\u093e\u092e", "\uc774\ub984 (First name)", "\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u0623\u0648\u0644", "\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u0627\u0648\u0644", "\u05e9\u05dd \u05e4\u05e8\u05d8\u05d9"],
    "last": ["\u0905\u0902\u0924\u093f\u092e \u0928\u093e\u092e", "\u0938\u0930\u0928\u0947\u092e", "\uc131", "\uc131\uc528", "\u0627\u0633\u0645 \u0627\u0644\u0639\u0627\u0626\u0644\u0629", "\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u0623\u062e\u064a\u0631", "\u05e9\u05dd \u05de\u05e9\u05e4\u05d7\u05d4"],
    "email": ["\u0908\u092e\u0947\u0932", "\u0908\u092e\u0947\u0932 \u0906\u0908\u0921\u0940", "\u0908-\u092e\u0947\u0932 \u092a\u0924\u093e", "\uc774\uba54\uc77c", "\uc774\uba54\uc77c \uc8fc\uc18c", "\uc774\uba54\uc77c\uc744 \uc785\ub825\ud558\uc138\uc694", "\uc774\uba54\uc77c/Email", "\uc804\uc790\uc6b0\ud3b8",
              "\u0627\u0644\u0628\u0631\u064a\u062f \u0627\u0644\u0625\u0644\u0643\u062a\u0631\u0648\u0646\u064a", "\u0627\u0644\u0628\u0631\u064a\u062f \u0627\u0644\u0627\u0644\u0643\u062a\u0631\u0648\u0646\u064a", "\u0628\u0631\u064a\u062f\u0643 \u0627\u0644\u0625\u0644\u0643\u062a\u0631\u0648\u0646\u064a",
              "\u05d3\u05d5\u05d0\"\u05dc", "\u05d3\u05d5\u05d0\u05f4\u05dc", "\u05d0\u05d9\u05de\u05d9\u05d9\u05dc", "\u05db\u05ea\u05d5\u05d1\u05ea \u05d3\u05d5\u05d0\"\u05dc", "\u90ae\u7bb1", "\u7535\u5b50\u90ae\u4ef6", "\u96fb\u5b50\u90f5\u4ef6", "\u8bf7\u8f93\u5165\u90ae\u7bb1", "\u7535\u5b50\u90ae\u7bb1 (Email)",
              "\u30e1\u30fc\u30eb\u30a2\u30c9\u30ec\u30b9", "E\u30e1\u30fc\u30eb", "\u30e1\u30fc\u30eb\u30a2\u30c9\u30ec\u30b9\u3092\u5165\u529b\u3057\u3066\u304f\u3060\u3055\u3044"],
    "phone": ["\u0915\u0943\u092a\u092f\u093e \u0905\u092a\u0928\u093e \u092e\u094b\u092c\u093e\u0907\u0932 \u0928\u0902\u092c\u0930 \u0926\u0930\u094d\u091c \u0915\u0930\u0947\u0902", "\ud734\ub300\ud3f0 \ubc88\ud638 ( - \uc5c6\uc774 \uc785\ub825)", "\u092e\u094b\u092c\u093e\u0907\u0932 \u0928\u0902\u092c\u0930", "\u092b\u093c\u094b\u0928 \u0928\u0902\u092c\u0930", "\u0906\u092a\u0915\u093e \u092e\u094b\u092c\u093e\u0907\u0932 \u0928\u0902\u092c\u0930 \u0915\u094d\u092f\u093e \u0939\u0948?", "\uc804\ud654\ubc88\ud638", "\uc804\ud654 \ubc88\ud638", "\ud734\ub300\ud3f0 \ubc88\ud638",
              "\ud734\ub300\uc804\ud654\ubc88\ud638", "\uc5f0\ub77d\ucc98", "\u0631\u0642\u0645 \u0627\u0644\u0647\u0627\u062a\u0641", "\u0631\u0642\u0645 \u0627\u0644\u062c\u0648\u0627\u0644", "\u0631\u0642\u0645 \u0647\u0627\u062a\u0641\u0643", "\u05d8\u05dc\u05e4\u05d5\u05df", "\u05de\u05e1\u05e4\u05e8 \u05d8\u05dc\u05e4\u05d5\u05df", "\u05d8\u05dc\u05e4\u05d5\u05df \u05e0\u05d9\u05d9\u05d3",
              "\u624b\u673a\u53f7\u7801", "\u7535\u8bdd", "\u60a8\u7684\u624b\u673a\u53f7\u7801", "\u624b\u6a5f\u865f\u78bc", "\u96fb\u8a71\u756a\u53f7", "\u643a\u5e2f\u96fb\u8a71\u756a\u53f7", "\u304a\u96fb\u8a71\u756a\u53f7"]}


@pytest.mark.parametrize("topic,label", [(t, x) for t, labels in READ.items() for x in labels])
def test_an_identity_label_in_another_script_is_read(topic, label):
    a = understand(field(label), JOB)
    assert (a.topic, a.rest, a.subject, a.shape) == (topic, (), "me", "question")
    assert answer(label) == {"name": "Mira Sen", "first": "Mira", "last": "Sen", "email": "mira@example.com", "phone": "+919876543210"}[topic]


@pytest.mark.parametrize("label", [
    # father, mother, spouse, guardian
    "\u092a\u093f\u0924\u093e \u0915\u093e \u0928\u093e\u092e", "\u092e\u093e\u0924\u093e \u0915\u093e \u0928\u093e\u092e", "\u092a\u0924\u093f \u0915\u093e \u0928\u093e\u092e", "\u092a\u093f\u0924\u093e \u0915\u093e \u092e\u094b\u092c\u093e\u0907\u0932 \u0928\u0902\u092c\u0930",
    "\uc544\ubc84\uc9c0 \uc131\ud568", "\uc5b4\uba38\ub2c8 \uc774\ub984", "\ubcf4\ud638\uc790 \uc804\ud654\ubc88\ud638", "\ubc30\uc6b0\uc790 \uc131\uba85", "\u0627\u0633\u0645 \u0627\u0644\u0623\u0628", "\u0627\u0633\u0645 \u0627\u0644\u0623\u0645", "\u0647\u0627\u062a\u0641 \u0648\u0644\u064a \u0627\u0644\u0623\u0645\u0631",
    "\u05e9\u05dd \u05d4\u05d0\u05d1", "\u05e9\u05dd \u05d4\u05d0\u05dd", "\u05d8\u05dc\u05e4\u05d5\u05df \u05e9\u05dc \u05d4\u05d0\u05d1", "\u7236\u4eb2\u7535\u8bdd", "\u7236\u306e\u96fb\u8a71\u756a\u53f7",
    # company, emergency, landline at work, another name, the sex
    "\u0915\u0902\u092a\u0928\u0940 \u0915\u093e \u0928\u093e\u092e", "\uc774\uc804 \ud68c\uc0ac \uc774\ub984", "\ud68c\uc0ac \uc804\ud654\ubc88\ud638", "\ud68c\uc0ac \uc774\uba54\uc77c", "\ube44\uc0c1 \uc5f0\ub77d\ucc98", "\ube44\uc0c1\uc5f0\ub77d\ucc98", "\ucd94\ucc9c\uc778 \uc774\ub984", "\uc131\ubcc4", "\uc601\ubb38 \uc774\ub984",
    "\u0627\u0633\u0645 \u0627\u0644\u0634\u0631\u0643\u0629", "\u0647\u0627\u062a\u0641 \u0627\u0644\u0634\u0631\u0643\u0629", "\u0631\u0642\u0645 \u0627\u0644\u0637\u0648\u0627\u0631\u0626", "\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u062b\u0644\u0627\u062b\u064a", "\u05e9\u05dd \u05d4\u05d7\u05d1\u05e8\u05d4", "\u05d8\u05dc\u05e4\u05d5\u05df \u05d1\u05e2\u05d1\u05d5\u05d3\u05d4",
    "\u516c\u53f8\u7535\u8bdd", "\u516c\u53f8\u90ae\u7bb1", "\u7d27\u6025\u8054\u7cfb\u7535\u8bdd", "\u4f1a\u793e\u96fb\u8a71\u756a\u53f7", "\u7dca\u6025\u9023\u7d61\u5148", "\u4f1a\u793e\u306e\u30e1\u30fc\u30eb\u30a2\u30c9\u30ec\u30b9", "\uc131\uba85 (Father's name)"])
def test_family_and_company_labels_in_another_script_stay_unread(label):
    a = understand(field(label), JOB)
    assert a.topic not in ("name", "first", "last", "email", "phone") or a.rest or a.subject != "me"
    assert answer(label) is None


@pytest.mark.parametrize("label,peer,expected", [("\u0928\u093e\u092e", "\u0909\u092a\u0928\u093e\u092e", "Mira"), ("\uc774\ub984", "\uc131", "Mira"), ("\u0627\u0644\u0627\u0633\u0645", "\u0627\u0633\u0645 \u0627\u0644\u0639\u0627\u0626\u0644\u0629", "Mira"),
                                                 ("\u05e9\u05dd", "\u05e9\u05dd \u05de\u05e9\u05e4\u05d7\u05d4", "Mira"), ("\uc131\uba85", "\uc131", "Mira Sen"), ("\uc774\ub984", "\uc774\uba54\uc77c", "Mira Sen")])
def test_a_bare_name_beside_a_surname_box_in_another_script(label, peer, expected):
    assert answer(label, peers=[peer]) == expected


def test_a_whole_form_in_another_script_belongs_to_the_applicant():
    for labels in (["\uc774\ub984", "\uc774\uba54\uc77c", "\uc804\ud654\ubc88\ud638"], ["Vorname", "Nachname", "E-Mail"], ["\u0627\u0644\u0627\u0633\u0645 \u0627\u0644\u0643\u0627\u0645\u0644", "\u0631\u0642\u0645 \u0627\u0644\u0647\u0627\u062a\u0641"]):
        for label in labels:
            assert answer(label, peers=[x for x in labels if x != label]), label


def test_a_label_of_the_table_is_used_without_a_translation():
    read = qc.canonical("\uc774\uba54\uc77c", (), {"known": ()})
    assert (read.text, read.language, read.source, read.usable) == ("Email address", "ko", "table", True)


# ------------------------------------------------------------------------------- 4. ordinary wordings
@pytest.mark.parametrize("label,expected", [("How many days is your notice period?", "30"), ("How many months is your notice period?", "1"), ("How long is your current notice period?", "30 days"),
                                            ("How many days was your notice period?", None), ("How many days is the notice period of your manager?", None), ("How many days is your vacation?", None)])
def test_how_many_days_is_your_notice_period(label, expected):
    assert answer(label) == expected


@pytest.mark.parametrize("label,options,expected", [
    ("Willing to travel (%)", (), "25"), ("Willing to travel (in %)", (), "25"), ("Willingness to travel (%)", ["0%", "25%", "50%"], "25%"), ("Are you willing to travel (%)?", ["Up to 10%", "Up to 25%", "Up to 50%"], "Up to 25%"),
    ("Willing to travel (%)", ["10%", "50%"], None), ("Willing to travel (%)", YN, None), ("Willing to travel 50%", YN, "No"), ("Willing to travel (km)", (), None), ("Travel allowance (%)", (), None)])
def test_a_share_of_travel(label, options, expected):
    assert answer(label, options, F={**F, "willing_to_travel_percent": 25}) == expected


@pytest.mark.parametrize("label", ["Are you willing to work onsite 5 days a week?", "Are you comfortable working onsite five days per week?", "Are you able to work from the office 5 days a week?", "onsite 5 days a week", "Onsite 5 days/week?"])
def test_onsite_every_working_day(label):
    assert answer(label, YN, F={**F, "work_mode": "onsite"}) == "Yes" and answer(label, YN, F={**F, "work_mode": "any"}) == "Yes"
    assert answer(label, YN, F={**F, "work_mode": "hybrid"}) is None and answer(label, YN, F={**F, "work_mode": "remote"}) is None
    assert same_question(label if "?" in label else field(label, YN), "Are you willing to work onsite 2 days a week?") != "same"


@pytest.mark.parametrize("label", ["Are you willing to work onsite 6 days a week?", "Are you willing to work onsite 7 days a week?", "Are you willing to work remotely 5 days a week?", "Are you willing to work onsite 5 days a month?", "Are you willing to work onsite 5 nights a week?"])
def test_other_weeks_are_asked(label):
    assert answer(label, YN, F={**F, "work_mode": "onsite"}) is None


def test_single_labels_are_known_and_answered_only_from_the_profile():
    choices = ["He/him", "She/her", "They/them", "Prefer not to say"]
    for label in ("Pronouns", "Preferred pronouns", "What are your pronouns?"):
        assert understand(field(label), JOB).topic == "pronouns" and answer(label) is None
        assert answer(label, choices[:3]) is None and answer(label, choices[:3], F={**F, "gender": "Female"}) is None
        assert answer(label, choices, F={**F, "pronouns": "She/her"}) == "She/her"
    for label in ("Certifications", "Professional certifications", "Please list your certifications"):
        a = understand(field(label), JOB)
        assert (a.topic, a.rest, a.wants) == ("certifications", (), "list") and answer(label) is None
        assert answer(label, F={**F, "certifications": ["Example Cloud Associate", "Example Admin"]}) == "Example Cloud Associate, Example Admin"
    for label in ("Certificate number", "Certification expiry date", "Certifications of your manager", "Do you have any certifications?", "Birth certificate"):
        assert answer(label, F={**F, "certifications": ["Example Cloud Associate"]}) is None


@pytest.mark.parametrize("label,document", [("PAN", "pan"), ("PAN number", "pan"), ("PAN card no.", "pan"), ("Permanent Account Number (PAN)", "pan"), ("Aadhaar", "aadhaar"), ("Aadhaar number", "aadhaar"), ("Aadhar card number", "aadhaar"), ("What is your Aadhaar number?", "aadhaar"),
                                            ("Passport number", "passport"), ("Social Security Number", "ssn"), ("SSN", "ssn"), ("Driving licence number", "driving licence"), ("Voter ID", "voter id"), ("National ID number", "national id")])
def test_a_government_number_is_known_and_never_filled(label, document):
    known = {**F, "government_id": "ABCDE1234F", "pan": "ABCDE1234F", "aadhaar": "000000000000", "passport": "X0000000"}
    a = understand(field(label), JOB)
    assert (a.topic, a.scope.limit, a.rest) == ("government_id", document, ()) and qm.always_asked(a)
    assert answer(label, F=known) is None
    assert quick_label(label) not in qm.quick_table(known, JOB)


quick_label = qm.quick_key


def test_government_numbers_are_told_apart_from_what_only_names_them():
    assert same_question("PAN number", "Aadhaar number") == "different" and same_question("PAN", "PAN card number") == "same"
    assert qm.always_asked(understand(field("Do you have a PAN card?", YN), JOB)) and answer("Do you have a PAN card?", YN) is None and answer("Do you have a PAN card and an Aadhaar card?", YN) is None
    assert qm.always_asked(understand(field("PAN / Aadhaar number"), JOB)) and answer("PAN / Aadhaar number") is None
    assert answer("Name (as per PAN)") == answer("Name (as per Aadhaar)") == "Mira Sen"
    assert answer("Do you have a valid passport?", YN) == "Yes"
    for label in ("PAN card (upload)", "SSN (last 4 digits)", "PAN/TAN", "TIN", "Father's PAN number", "Enter your 12 digit Aadhaar number", "Are you willing to share your Aadhaar number?"):
        assert qm.always_asked(understand(field(label), JOB)) and answer(label) is None, label
    for label in ("PAN India experience", "Mobile number linked to Aadhaar", "Passport expiry date", "Employee ID", "Do you have a valid passport?", "Experience with SPAN ports"):
        assert not qm.always_asked(understand(field(label), JOB)), label
    assert not qm.always_asked(understand(field("Notice period"), JOB)) and not qm.always_asked(understand(field("Name (as per Aadhaar)"), JOB))


# ------------------------------------------------------------------------------- 5. a saved notice period that is not among the choices
@pytest.mark.parametrize("label,options,expected", [
    ("Notice period", ["30 days", "60 days", "90 days"], "60 days"), ("What is your notice period?", ["1 month", "2 months"], "2 months"), ("How soon can you join?", ["30 days", "60 days"], "60 days"), ("Notice period", ["15 days", "45 days", "60 days"], "45 days"),
    ("Notice period", ["0-30 days", "31-60 days"], "31-60 days"), ("Notice period", ["15 days", "30 days"], None), ("Notice period", ["30 days", "about 50 days", "60 days"], None),
    ("Total experience", ["30 years", "60 years"], None), ("Is your notice period more than 30 days?", YN, None)])
def test_a_saved_notice_period_takes_the_next_longer_choice(label, options, expected):
    d = field(label, options)
    a = understand(d, JOB)
    pick = match(d["options"], 45, a, RULED)
    assert (None if pick is None else options[pick]) == expected
    exact = expected if expected in ("45 days", "31-60 days") else None
    without = match(d["options"], 45, a, F)
    assert (None if without is None else options[without]) == exact and match(d["options"], 45, a) == without


def test_a_saved_notice_period_of_the_profile_and_of_the_owner_agree():
    for options in (["30 days", "60 days"], ["15 days", "30 days"], ["1 month", "3 months"]):
        d = field("Notice period", options)
        a, known = understand(d, JOB), {**RULED, "notice_days": 45}
        assert render(d, a, fact_for(a, known, JOB)) == match(d["options"], 45, a, RULED)

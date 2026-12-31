"""Wordings written after the rules, without looking at them: how far the rules carry. None may be wrong."""
from __future__ import annotations

from test_reuse_wordings import ASHA, ASK, FORMER, GAMMA, HAMBURG, JONAS, LONDON, PUNE, REMOTE, YN, rows, verdict

FRESH = (
    rows(ASHA, PUNE, YN, "No", """Is anyone in your family employed at Bluepeak Systems?
Do you have a family member who currently works for us?
Does your spouse or any close relative work at Bluepeak?
Are any of your family members employees of our company?
Were you ever employed by Bluepeak Systems?
Have you been an employee or contractor of our company in the past?
Did you previously work at Bluepeak?
Have you ever worked for our organization?
Are you a former employee of Bluepeak Systems?
Do you currently hold a second job?
Are you involved in any other business or paid activity?
Do you have any other employment besides your current job?
Are you a director of any other company?
Do you do any freelance work outside your main job?
Will you now or in future need the company to sponsor your visa?""")
    + rows(ASHA, PUNE, YN, "Yes", """Are you comfortable working from our Pune office three days per week?
Can you work onsite in Pune?
Are you willing to come to the office in Pune twice a week?
This is a hybrid role in Pune. Are you okay with that?
Are you fine with a hybrid setup, 3 days in the office?
Can you be available for an interview on a weekday?
Are you available to interview Monday to Friday?
Would you be able to attend interviews during working days?
Do you currently have any other offers?
Are you holding any offer from another company at the moment?
Do you have a job offer in hand?
Are you allowed to work in India?
Are you authorised to work in the country where this position is based?""")
    + rows(ASHA, LONDON, YN, "Yes", "Will you need sponsorship to work in the United Kingdom?")
    + rows(ASHA, FORMER, YN, "No", "Have you ever worked for Slate Storage?")
    + rows(ASHA, GAMMA, YN, "Yes", "Have you ever been employed by Gamma Works?")
    + rows(JONAS, HAMBURG, YN, "Yes", """Would you accept a fixed-term contract of 12 months?
Are you open to a temporary position?
Do you have any other paid employment?""")
    + rows(JONAS, HAMBURG, YN, "No", """Are you willing to work night shifts?
Are you subject to a non-compete clause?
Do you have any pending offers from other employers?""")
    + rows(ASHA, PUNE, (), "Asha", "First NameRequired") + rows(ASHA, PUNE, (), "asha.rao@example.com", "Email address (required)")
    + rows(ASHA, PUNE, YN, ASK, """Do you know any of our employees?
Is your spouse a government employee?
Have you ever applied to Bluepeak Systems before?
Have you ever worked with Bluepeak's products?
Have you worked for a client of Bluepeak Systems?
Have you ever been dismissed by an employer?
Would you give up your other paid work if we hire you?
Do you need permission from your employer for other paid work?
Are you a director of engineering?
Have you accepted an offer from another company?
Would you decline your other offers if we make you one?
Is a counter offer from your employer likely?
Are you willing to work from our Delhi office three days a week?
Are you willing to work from the office five days a week in Pune and travel to Delhi?
Are you unwilling to work from our Pune office?
Can you attend an interview on Tuesday?
Can you attend an interview on Monday at 10 am?
Are you available for a face to face interview in Pune on a weekday?
Are you available to start on a working day next week?
Are you willing to work night shifts?
Are you open to a 12 month contract?
Are you subject to a non-compete clause?
Would you sign a non-compete agreement?
Do you accept a bond of two years?""")
    + rows(ASHA, REMOTE, YN, ASK, """Are you willing to work from our office three days a week?
Are you authorised to work in the country where this position is based?""")
    + rows(ASHA, LONDON, YN, ASK, "Are you willing to work from our office three days a week?"))


def test_no_fresh_wording_is_answered_wrongly_and_most_are_answered():
    bad = [(row[2], row[1]["location"], row[4], got) for row in FRESH for name, got in [verdict(row)] if name == "wrong"]
    assert not bad
    asked = [row[2] for row in FRESH if verdict(row)[0] == "asked"]
    assert len(asked) <= 2, asked

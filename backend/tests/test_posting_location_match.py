"""The employer's own posting must not be rejected because it writes the same place differently (live 2026-12-30: NiCE
"India - Pune" vs LinkedIn "Pune City, Maharashtra, India"; LSEG "IND-BLR-..." with a second city listed apart)."""
import pytest

from hub import career_resolve as cr


@pytest.mark.parametrize("listing,published", [
    ("Pune City, Maharashtra, India", "India - Pune"),
    ("Pune, Maharashtra, India", "India - Pune"),
    ("Pune City, Maharashtra, India", "Pune, India"),
    ("MH, India", "India - Pune"),
    ("MH, India", "Pune"),
    ("Pune", "IN-Pune"),
    ("Bengaluru, Karnataka, India", "IND-BLR-Divyasree Technopolis"),
    ("Hyderabad, Telangana, India", "IND-BLR-Divyasree Technopolis; IND-Hyderabad-CapitaLand"),
    ("Bangalore Urban, Karnataka, India", "Bengaluru"),
    ("Bangalore, Karnataka, India", "India, Karnataka, Bengaluru"),
    ("Pune, Maharashtra, India", "Bangalore, Pune"),
    ("Gurgaon, Haryana, India", "Gurugram, HR, IN"),
    ("Pune, Maharashtra, India", "Hinjewadi, Pune, Maharashtra, India"),
    ("San Francisco, CA, US", "United States - California - San Francisco"),
    ("Berlin, Germany", "Germany \u2013 Berlin"),
    ("Pune Division, Maharashtra, India", "India"),
])
def test_same_place_written_differently_matches(listing, published):
    assert cr._locations_match(listing, published)
    assert cr._locations_match(published, listing)


@pytest.mark.parametrize("listing,published", [
    ("Mumbai, Maharashtra, India", "India - Pune"),
    ("Navi Mumbai, Maharashtra, India", "India - Mumbai"),
    ("KA, India", "India - Pune"),
    ("Hyderabad, Telangana, India", "IND-BLR-Divyasree Technopolis"),
    ("Pune, Maharashtra, India", "Bangalore, Hyderabad"),
    ("Hyderabad, Telangana, India", "Hyderabad, Pakistan"),
    ("Hyderabad, Telangana, India", "Pakistan - Hyderabad"),
    ("Kansas City, Missouri, US", "Kansas, US"),
    ("Delhi, NY, US", "New Delhi, India"),
    ("Salem, OR", "Salem, Tamil Nadu, India"),
    ("Berlin, Germany", "Germany - Munich"),
    ("Pune, Maharashtra, India", "United States - California - San Francisco"),
])
def test_different_places_still_do_not_match(listing, published):
    assert not cr._locations_match(listing, published)
    assert not cr._locations_match(published, listing)


@pytest.mark.parametrize("body,expected", [
    ({"location": {"name": "India - Pune"}}, "India - Pune"),
    ({"location": "IND-BLR-X", "additionalLocations": ["IND-Hyderabad-Y"]}, "IND-BLR-X; IND-Hyderabad-Y"),
    ({"location": "Pune", "secondaryLocations": [{"location": "Mumbai"}, {"location": "Pune"}]}, "Pune; Mumbai"),
    ({"categories": {"location": "Pune", "allLocations": ["Pune", "Chennai"]}}, "Pune; Chennai"),
    ({}, ""), ({"location": None, "categories": None}, ""),
])
def test_every_listed_location_is_read(body, expected):
    assert cr._published_locations(body) == expected


class _Reply:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


def test_the_nice_posting_is_accepted_and_another_city_is_not():
    url = "https://boards.eu.greenhouse.io/nice/jobs/5089963101?gh_jid=5089963101"
    body = {"id": 5089963101, "title": "DevOps Engineer, Actimize", "location": {"name": "India - Pune"}}
    job = {"company": "NiCE", "title": "DevOps Engineer, Actimize", "location": "Pune City, Maharashtra, India"}
    detail = {}
    assert cr.verify_explicit_route(job, url, http=lambda *a, **k: _Reply(body), detail=detail), detail
    detail = {}
    assert not cr.verify_explicit_route({**job, "location": "Chennai, Tamil Nadu, India"}, url,
                                        http=lambda *a, **k: _Reply(body), detail=detail)
    assert detail == {"why": "location_mismatch", "target": url, "listing": "Chennai, Tamil Nadu, India",
                      "employer": "India - Pune"}


@pytest.mark.parametrize("statuses,accepted", [([429, 200], True), ([503, 200], True), ([429, 429], False), ([404], False)])
def test_a_busy_employer_portal_gets_one_more_try(monkeypatch, statuses, accepted):
    monkeypatch.setattr("time.sleep", lambda _s: None)
    body = {"id": 5089963101, "title": "DevOps Engineer", "location": {"name": "Pune"}}
    left = list(statuses)

    def get(*_a, **_k):
        reply = _Reply(body)
        reply.status_code = left.pop(0)
        return reply

    detail = {}
    job = {"company": "NiCE", "title": "DevOps Engineer", "location": "Pune"}
    assert bool(cr.verify_explicit_route(job, "https://boards.eu.greenhouse.io/nice/jobs/5089963101", http=get,
                                         detail=detail)) is accepted
    assert not left
    assert detail.get("temporary", False) is (statuses[-1] == 429)

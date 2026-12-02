import pytest

from jsa.sources.sponsorship import NO_SPONSORSHIP, SPONSORS, UNCLEAR, classify


@pytest.mark.parametrize("text", [
    "We are unable to sponsor visas for this position.",
    "This role does not offer visa sponsorship.",
    "Candidates must be authorized to work in the US without the need for current or future visa sponsorship.",
    "Applicants must be a U.S. citizen.",
    "Requires an active Secret security clearance.",
    "We will not sponsor H-1B for this role.",
    "Sponsorship is not available.",
    "No visa sponsorship.",
    "Company cannot sponsor work visas.",
    "- Active Full Scope Poly Level clearance",
    "Candidates must be able to obtain and maintain a Secret clearance.",
    "TS/SCI required.",
    "Must be a U.S. person as defined by ITAR.",
])
def test_negative(text):
    assert classify(text)[0] == NO_SPONSORSHIP


@pytest.mark.parametrize("text", [
    "Visa sponsorship is available for this role.",
    "We will provide H-1B sponsorship for qualified candidates.",
    "We do sponsor visas.",
    "We're open to sponsoring.",
])
def test_positive(text):
    assert classify(text)[0] == SPONSORS


def test_unclear_and_negative_wins():
    assert classify("Great benefits and a fun team.")[0] == UNCLEAR
    # standard EEO boilerplate mentions citizenship but isn't a requirement
    assert classify("We don't discriminate on race, color, national origin, age, citizenship, or Veteran status.")[0] == UNCLEAR
    assert classify("Visa sponsorship is available for some roles, but we will not sponsor for this one.")[0] == NO_SPONSORSHIP

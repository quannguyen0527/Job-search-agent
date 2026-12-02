import urllib.robotparser

import httpx

from jsa.sources import careers

AMAZON = {"jobs": [
    {"title": "Software Dev Engineer I", "normalized_location": "Seattle, Washington, USA", "job_path": "/en/jobs/1/sde",
     "id_icims": "1", "description": "Build <b>things</b>", "basic_qualifications": "- Bachelor's degree",
     "preferred_qualifications": "", "university_job": True, "is_intern": False},
    {"title": "Software Development Engineer III", "normalized_location": "Seattle, Washington, USA",
     "job_path": "/en/jobs/2/sde3", "id_icims": "2", "description": "x", "basic_qualifications": "",
     "preferred_qualifications": "", "university_job": False, "is_intern": False},
]}


def test_parse_amazon():
    jobs = careers.parse_amazon(AMAZON)
    assert jobs[0]["url"] == "https://www.amazon.jobs/en/jobs/1/sde"
    assert "Bachelor's degree" in jobs[0]["description"] and "<b>" not in jobs[0]["description"]
    assert jobs[0]["university"] and not jobs[1]["university"]


def test_parse_workday_detail():
    info = {"title": "Associate Software Engineer", "location": "San Francisco, CA", "additionalLocations": ["New York, NY"],
            "externalUrl": "https://x.wd12.myworkdayjobs.com/job/1", "jobReqId": "JR1", "jobDescription": "<p>Hi</p>"}
    p = careers.parse_workday_detail("Acme", info)
    assert p["location"] == "San Francisco, CA; New York, NY" and p["description"] == "Hi" and p["external_id"] == "JR1"


def test_robots_disallow_is_respected():
    p = urllib.robotparser.RobotFileParser()
    p.parse(["User-agent: *", "Disallow: /jobs"])
    careers._robots["https://blocked.example"] = p
    with httpx.Client() as c:
        assert not careers.allowed(c, "https://blocked.example/jobs/search")
        assert careers.allowed(c, "https://blocked.example/about")

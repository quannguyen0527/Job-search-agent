from jsa.render import tex_escape
from jsa.sources import ats

GREENHOUSE = {"jobs": [
    {"id": 1, "title": "Software Engineer, New Grad", "location": {"name": "San Francisco, CA"},
     "absolute_url": "https://boards.greenhouse.io/x/jobs/1", "content": "&lt;p&gt;Build &amp;amp; ship&lt;/p&gt;"},
    {"id": 2, "title": "Senior Software Engineer", "location": {"name": "Remote - US"},
     "absolute_url": "https://boards.greenhouse.io/x/jobs/2", "content": ""},
]}
LEVER = [{"id": "abc", "text": "Backend Engineer (Early Career)", "categories": {"location": "London"},
          "hostedUrl": "https://jobs.lever.co/x/abc", "descriptionPlain": "Python",
          "lists": [{"text": "Requirements", "content": "<li>Go</li>"}], "additionalPlain": ""}]
ASHBY = {"jobs": [{"id": "u1", "title": "Software Engineer", "location": "New York, NY", "isRemote": False,
                   "jobUrl": "https://jobs.ashbyhq.com/x/u1", "descriptionPlain": "TypeScript", "isListed": True}]}


def test_parsers():
    gh = ats.parse_greenhouse("X", GREENHOUSE)
    assert gh[0]["description"] == "Build & ship" and gh[0]["source"] == "greenhouse"
    lv = ats.parse_lever("X", LEVER)
    assert "Go" in lv[0]["description"] and lv[0]["location"] == "London"
    ab = ats.parse_ashby("X", ASHBY)
    assert ab[0]["url"].endswith("u1")


def test_filters():
    gh = ats.parse_greenhouse("X", GREENHOUSE)
    assert ats.is_entry_level_swe(gh[0]) and not ats.is_entry_level_swe(gh[1])
    lv = ats.parse_lever("X", LEVER)[0]
    assert ats.is_entry_level_swe(lv) and not ats.is_us(lv)
    assert ats.is_us(gh[0]) and ats.is_us(ats.parse_ashby("X", ASHBY)[0])
    assert not ats.is_entry_level_swe({"title": "Software Engineering Intern"})
    assert ats.is_entry_level_swe({"title": "Software Engineering Intern"}, include_internships=True)
    assert ats.is_entry_level_swe({"title": "Software Engineer Intern (Summer 2027)"}, include_internships=True)
    assert not ats.is_entry_level_swe({"title": "Sales Intern"}, include_internships=True)
    for t in ["High School Internship, Software Engineering (Summer 2027)", "Electrical Engineering Co-Op",
              "Product Design (Mechanical Engineering) Co-Op", "IT Engineer Intern (Early Careers Summer 2027)"]:
        assert not ats.is_entry_level_swe({"title": t}, include_internships=True), t
    assert not ats.is_us({"location": "Toronto, ON, CA"})
    assert ats.is_us({"location": "San Francisco, CA, US; Remote, US"})
    assert ats.is_us({"location": "Bellevue, Washington; Vancouver, Canada"})
    assert ats.is_us({"location": "Menlo Park, CA"})
    assert not ats.is_entry_level_swe({"title": "Account Executive"})
    for t in ["Support Engineer I (NYC, Weekend Shift)", "Analyst, Early Career (Full Stack)",
              "AI Research Engineer, New PhD Graduate", "Deployment Strategist, New Grad"]:
        assert not ats.is_entry_level_swe({"title": t}), t
    for t in ["Software Engineer I, Backend (Streaming Infra)", "[2027] Software Engineer, Early Career",
              "Forward Deployed Software Engineer, New Grad - Commercial", "Software Engineer, New Grad (Dec 2026)"]:
        assert ats.is_entry_level_swe({"title": t}), t


def test_url_patterns_match():
    assert ats._URL_PATTERNS[0][1].search("https://job-boards.greenhouse.io/stripe/jobs/123456")
    assert ats._URL_PATTERNS[1][1].search("https://jobs.lever.co/palantir/0b0c2f7e-1111-2222-3333-444455556666")


def test_heading_tech_is_short():
    from jsa.render import heading_tech
    long = ["Go", "gRPC", "Kafka (KRaft mode in Docker)", "Python", "PostgreSQL", "Docker", "Kubernetes",
            "AWS EKS (stretch)", "go"]
    assert heading_tech(long) == ["Go", "gRPC", "Kafka", "Python", "PostgreSQL", "Docker"]


def test_government_roles_excluded():
    for t in ["Forward Deployed Software Engineer, Internship - US Government",
              "Forward Deployed Software Engineer, New Grad - Intel, US Government"]:
        assert not ats.is_entry_level_swe({"title": t}, include_internships=True), t
    assert ats.is_entry_level_swe({"title": "Software Engineer, Public Sector - New Grad"})


def test_bold_keywords():
    from jsa.render import _hb, strip_bold, tex_bold
    assert tex_bold("Built **REST APIs** & **C#**") == r"Built \textbf{REST APIs} \& \textbf{C\#}"
    assert _hb("**Go** <x>") == "<b>Go</b> &lt;x&gt;"
    assert strip_bold("a **b** c") == "a b c"


def test_tex_escape():
    assert tex_escape("C# & 100% _x_") == r"C\# \& 100\% \_x\_"

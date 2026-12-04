from jsa import llm, verify
from jsa import profile as prof
from jsa.agents import ats_reviewer

JOB = {"id": "x", "title": "Software Engineer, New Grad (Backend) - 2027", "company": "Northwind",
       "location": "Austin, TX"}
REQ = {"keywords": ["Python", "SQL", "PostgreSQL", "Flask", "MySQL", "Linux", "Kafka"]}


def base_cv():
    return {
        "education_ids": ["state-u"],
        "experience": [{"id": "campus-it-dev", "bullets": [
            {"text": "Built a Python Flask REST API on PostgreSQL to track 1,200 loaner laptops",
             "sources": ["exp:campus-it-dev"]}]}],
        "projects": [], "activities": [],
        "headline": "",
        "skills": {"languages": ["Java"], "frameworks": [], "tools": ["Git"], "concepts": []},
    }


def test_code_fixes_headline_and_skills_stay_honest():
    profile = prof.load()
    r = ats_reviewer.score_cv(base_cv(), profile, JOB, REQ)
    fixed = ats_reviewer.code_fixes(base_cv(), r, profile, JOB, REQ)
    assert fixed["headline"].startswith("Software Engineer, New Grad")
    assert "MySQL" in fixed["skills"]["tools"] and "SQL" in fixed["skills"]["languages"]
    assert "Kafka" not in str(fixed["skills"])  # not in the profile: never added
    assert verify.verify(fixed, profile, JOB["title"]) == []
    assert ats_reviewer.score_cv(fixed, profile, JOB, REQ)["score"] > r["score"]


def test_reviewer_revision_that_adds_unknown_tool_is_rejected():
    def liar(prompt):
        cv = base_cv()
        cv["experience"][0]["bullets"][0]["text"] = "Built a Python Flask REST API streaming events from Kafka"
        return {k: cv[k] for k in ("headline", "experience", "projects", "activities", "skills")} | {"changes": []}
    llm.register_fake("ats_reviewer", liar)
    profile = prof.load()
    req = {"keywords": REQ["keywords"] + ["pytest"]}  # in the profile's text, not a listed skill: needs a review round
    cv, r, log = ats_reviewer.improve(JOB, base_cv(), profile, req, target=100, max_rounds=1)
    assert "Kafka" not in str(cv)
    assert any("rejected" in line for line in log)
    assert r["score"] < 100 and "Kafka" in r["non_injectable"]


def test_improve_stops_at_target():
    profile = prof.load()
    cv, r, log = ats_reviewer.improve(JOB, base_cv(), profile, REQ, target=1)
    assert log == [f"Writer draft: {r['score']}/100"] and cv == base_cv()


def test_skill_in_wrong_category_is_flagged_and_place_skills_fixes_it():
    profile = prof.load()
    cv = base_cv()
    cv["skills"]["frameworks"] = ["PostgreSQL"]  # a tool in the profile
    assert any("belongs under tools" in p for p in verify.verify(cv, profile, JOB["title"]))
    placed = ats_reviewer.place_skills(cv, profile, REQ)
    assert "PostgreSQL" in placed["skills"]["tools"] and placed["skills"]["frameworks"] == []
    assert verify.verify(placed, profile, JOB["title"]) == []


def test_internships_only_education_hidden_on_full_time_cvs():
    from jsa.agents.cv_builder import fit_education
    profile = prof.load()
    profile["education"][0]["internships_only"] = True
    first = profile["education"][0]["id"]
    full_time = fit_education({"education_ids": []}, profile, {"title": "Software Engineer, New Grad"})
    intern = fit_education({"education_ids": [first]}, profile, {"title": "NVIDIA 2027 Internships: Software Engineering"})
    assert first not in full_time["education_ids"] and intern["education_ids"] == [first]


def test_implies_is_one_way():
    from jsa import profile as prof
    p = {"skills": {"known": {"concepts": ["Deep Learning"]}}, "projects": []}
    for c in prof.SKILL_CATEGORIES:
        p["skills"]["known"].setdefault(c, [])
    import jsa.db as db
    orig = db.list_projects
    db.list_projects = lambda *a, **k: []
    try:
        assert "machine learning" in prof.known_skills(p)
        p["skills"]["known"]["concepts"] = ["Machine Learning"]
        assert "deep learning" not in prof.known_skills(p)
    finally:
        db.list_projects = orig

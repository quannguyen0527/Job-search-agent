import copy

from jsa import db, verify
from jsa import profile as prof

GOOD = {
    "education_ids": ["state-u"],
    "experience": [{"id": "campus-it-dev", "bullets": [
        {"text": "Built a Flask REST API on PostgreSQL tracking 1,200 loaner laptops", "sources": ["exp:campus-it-dev"]}]}],
    "projects": [{"id": "study-rooms", "bullets": [
        {"text": "Designed REST endpoints and a MySQL schema", "sources": ["proj:study-rooms"]}]}],
    "activities": [],
    "skills": {"languages": ["Python", "Java"], "frameworks": ["Flask"], "tools": ["Git", "MySQL"]},
}


def check(cv):
    return verify.verify(cv, prof.load())


def test_good_cv_passes():
    assert check(GOOD) == []


def test_invented_number_fails():
    cv = copy.deepcopy(GOOD)
    cv["experience"][0]["bullets"][0]["text"] = "Built an API serving 50,000 users with 99.9% uptime"
    assert any("numbers" in p for p in check(cv))


def test_unknown_skill_fails():
    cv = copy.deepcopy(GOOD)
    cv["skills"]["tools"].append("Kubernetes")
    assert any("Kubernetes" in p for p in check(cv))


def test_skills_line_is_capped():
    p = prof.load()
    p["skills"]["known"]["tools"] = [f"Tool{i}" for i in range(10)]
    prof.save(p)
    cv = copy.deepcopy(GOOD)
    cv["skills"]["tools"] = [f"Tool{i}" for i in range(8)]
    assert any("most relevant" in x for x in check(cv))


def test_missing_or_unknown_source_fails():
    cv = copy.deepcopy(GOOD)
    cv["experience"][0]["bullets"].append({"text": "Led a team", "sources": []})
    cv["experience"][0]["bullets"].append({"text": "Did research", "sources": ["exp:nope"]})
    probs = check(cv)
    assert any("no source" in p for p in probs) and any("unknown source" in p for p in probs)


def test_unknown_entry_fails():
    cv = copy.deepcopy(GOOD)
    cv["experience"].append({"id": "google-intern", "bullets": []})
    assert any("google-intern" in p for p in check(cv))


def test_planned_project_rules():
    db.add_project("acme-telemetry", None, "Telemetry Service", {"tech": ["Go", "Kafka"]}, None)
    cv = copy.deepcopy(GOOD)
    cv["projects"].append({"id": "acme-telemetry", "bullets": [
        {"text": "Building a Go service that ingests events from Kafka", "sources": ["proj:acme-telemetry"]}]})
    assert check(cv) == []
    # claims results for an unbuilt project
    cv["projects"][1]["bullets"][0]["text"] = "Building a Go service that reduced latency by 40%"
    assert any("not built yet" in p for p in check(cv))
    # past tense for an unbuilt project
    cv["projects"][1]["bullets"][0]["text"] = "Built a Go service with Kafka"
    assert any("must start with" in p for p in check(cv))
    # planned project's tech can't go on the skills line
    cv["projects"][1]["bullets"][0]["text"] = "Building a Go service"
    cv["skills"]["languages"].append("Go")
    assert any("'Go'" in p for p in check(cv))


def test_built_project_tech_counts_as_skill():
    db.add_project("acme-telemetry", None, "Telemetry Service", {"tech": ["Go"]}, None)
    db.set_project_status("acme-telemetry", "built", "https://github.com/x/y")
    cv = copy.deepcopy(GOOD)
    cv["skills"]["languages"].append("Go")
    assert check(cv) == []


def test_max_three_projects():
    for i in range(3):
        db.add_project(f"p{i}", None, f"P{i}", {"tech": []}, None)
    cv = copy.deepcopy(GOOD)
    cv["projects"] += [{"id": f"p{i}", "bullets": []} for i in range(2)]
    assert not any("at most" in p for p in check(cv))   # 3 is allowed
    cv["projects"].append({"id": "p2", "bullets": []})
    assert any("at most 3" in p for p in check(cv))


def test_headline_hyphenated_title_words_count():
    title = "Software Engineer-Engine-New Grad 2027"
    assert verify.headline_problems("Software Engineer, New Grad", title, set()) == []
    assert verify.headline_problems("Senior Software Engineer", title, set())

import shutil
from pathlib import Path

import pytest

from jsa import db, llm

FIXTURES = Path(__file__).parent / "fixtures"


def fake_finder(prompt):
    return {"level_ok": True, "sponsorship": "sponsors", "sponsorship_evidence": "Visa sponsorship is available",
            "fit_score": 78, "reasons": ["Python + SQL backend match", "new-grad level"]}


def fake_researcher(prompt):
    return {
        "company_overview": "Could not find this company online; it appears to be fictional. Based on the posting only.",
        "products": ["Warehouse robot fleet management"], "tech_stack": ["Python", "Go", "Kafka", "PostgreSQL"],
        "engineering_culture": "Unknown beyond the posting: code review, on-call with mentoring.",
        "recent_news": [], "interview_process": "Not found.", "sponsorship_notes": "Posting says H-1B available.",
        "requirements": {"level": "new grad", "must_have": ["Python or Go", "SQL", "Git", "Linux"],
                         "nice_to_have": ["Kafka", "Docker", "Kubernetes", "AWS"],
                         "responsibilities": ["Build REST/gRPC services"],
                         "keywords": ["Python", "Go", "SQL", "PostgreSQL", "REST", "Kafka", "Docker", "Git", "Linux"]},
        "sources": [],
    }


def fake_planner(prompt):
    return {"projects": [{
        "slug": "fleet-telemetry", "name": "Fleet Telemetry Service", "pitch": "Simulated robot telemetry pipeline",
        "why_it_matches": "Covers Go, Kafka, PostgreSQL, Docker", "tech": ["Go", "Kafka", "PostgreSQL", "Docker"],
        "scope": "Ingest simulated events, store in Postgres, REST API", "milestones": ["Week 1: simulator", "Week 2: API"],
        "stretch_goals": ["Deploy to Kubernetes"],
        "resume_bullets_when_built": ["Built a Go service ingesting [N] events/sec from Kafka into PostgreSQL"]}]}


def fake_cv(prompt):
    pid = db.list_projects()[0]["id"]
    return {
        "education_ids": ["state-u"],
        "experience": [{"id": "campus-it-dev", "bullets": [
            {"text": "Built a Python Flask REST API on PostgreSQL to track 1,200 loaner laptops",
             "sources": ["exp:campus-it-dev"]},
            {"text": "Set up GitHub Actions CI running pytest on every pull request", "sources": ["exp:campus-it-dev"]}]}],
        "projects": [
            {"id": pid, "bullets": [{"text": "Building a Go service that ingests simulated robot telemetry from Kafka into PostgreSQL",
                                     "sources": [f"proj:{pid}"]}]},
            {"id": "study-rooms", "bullets": [{"text": "Designed REST endpoints and a MySQL schema for room bookings",
                                               "sources": ["proj:study-rooms"]}]}],
        "activities": [{"id": "acm", "bullets": [{"text": "Led 6 Git and Python workshops", "sources": ["act:acm"]}]}],
        "skills": {"languages": ["Python", "Java", "SQL"], "frameworks": ["Flask", "Spring Boot"],
                   "tools": ["Git", "Linux", "PostgreSQL", "GitHub Actions"]},
        "cover_letter": "Dear Northwind team,\n\nI'm applying for the new-grad backend role...",
        "learning_plan": [{"skill": "Go", "why": "core language", "how": "Tour of Go + the planned project", "est_hours": 20}],
        "keyword_coverage": {"matched": ["Python", "SQL", "PostgreSQL", "REST", "Git", "Linux"],
                             "missing": ["Go", "Kafka", "Docker"]},
    }


def fake_interview(prompt):
    return {"coding": [{"topic": "Graphs", "why": "scheduling", "practice": ["Course Schedule"]}],
            "system_design": {"prompt": "Design a robot telemetry ingest service", "approach": ["Kafka", "Postgres"],
                              "follow_ups": ["Backpressure?"], "note": ""},
            "behavioral": [{"question": "Tell me about a deadline", "story_id": "story:deadline", "talking_points": ["cut scope"]},
                           {"question": "Tell me about a conflict", "story_id": "story:made-up", "talking_points": []}],
            "questions_to_ask": ["How is on-call structured?"], "schedule": [{"day": 1, "focus": "Graphs"}]}


def fake_applier(prompt):
    return {"form_answers": [{"question": "Work authorization?", "answer": "F-1 OPT (STEM OPT eligible); will require H-1B sponsorship in the future"}],
            "follow_up_email": {"subject": "Following up", "body": "Hi, ..."}, "checklist": ["Proofread"]}


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("JSA_HOME", str(tmp_path))
    prof = tmp_path / "profile.yaml"
    shutil.copy(FIXTURES / "test_profile.yaml", prof)
    monkeypatch.setenv("JSA_PROFILE", str(prof))
    monkeypatch.setenv("JSA_BACKEND", "fake")
    for name, fn in {"finder": fake_finder, "researcher": fake_researcher, "project_planner": fake_planner,
                     "cv_builder": fake_cv, "interview_prep": fake_interview, "applier": fake_applier,
                     "ats_reviewer": lambda prompt: {}}.items():
        llm.register_fake(name, fn)
    yield tmp_path

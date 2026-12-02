"""End-to-end pipeline on the sample posting with the offline fake backend."""
from pathlib import Path

import pytest

from jsa import db, pipeline
from jsa.agents import cv_builder
from jsa.sources import manual

SAMPLE = Path(__file__).parent.parent / "samples" / "sample_posting.md"


def test_full_pipeline_stops_at_both_gates(env):
    jid, _ = db.add_job(manual.from_file(SAMPLE))
    assert pipeline.run_job(jid, log=lambda m: None) == db.RESEARCHED   # gate 1
    with pytest.raises(cv_builder.NotApproved):
        cv_builder.run(jid)

    db.advance(jid, db.APPROVED, "user")
    assert pipeline.run_job(jid, log=lambda m: None) == db.READY        # gate 2

    d = env / "jobs" / jid
    for f in ["posting.json", "research.md", "requirements.json", "cv.tex", "cv.md", "cover_letter.md",
              "learning_plan.md", "interview_prep.md", "verify_report.md", "application/README.md",
              "application/cv.tex"]:
        assert (d / f).exists(), f
    tex = (d / "cv.tex").read_text(encoding="utf-8")
    assert "Test Candidate" in tex and "(In Progress)" in tex and r"\resumeSubheading" in tex
    assert "PASS" in (d / "verify_report.md").read_text(encoding="utf-8")
    prep = (d / "interview_prep.md").read_text(encoding="utf-8")
    assert "story:deadline" in prep and "story:made-up" not in prep   # invented story ids are dropped
    assert "Nothing has been submitted" in (d / "application" / "README.md").read_text(encoding="utf-8")
    assert len(list((d / "projects").glob("*.md"))) == 1

    # Running again does nothing: the job waits for you.
    assert pipeline.run_job(jid, log=lambda m: None) == db.READY
    assert db.get_job(jid)["applied_at"] is None


def test_no_sponsorship_posting_is_dropped():
    jid, _ = db.add_job({"company": "Acme", "title": "Software Engineer", "source": "manual", "external_id": "z",
                         "description": "Great role. We are unable to sponsor visas."})
    assert pipeline.run_job(jid, log=lambda m: None) == db.DROPPED


def test_dishonest_cv_needs_attention(env):
    from jsa import llm
    from tests.conftest import fake_cv

    def lying_cv(prompt):
        cv = fake_cv(prompt)
        cv["skills"]["tools"].append("Kubernetes")
        return cv
    llm.register_fake("cv_builder", lying_cv)
    jid, _ = db.add_job(manual.from_file(SAMPLE))
    pipeline.run_job(jid, log=lambda m: None)
    db.advance(jid, db.APPROVED, "user")
    assert pipeline.run_job(jid, log=lambda m: None) == db.NEEDS_ATTENTION
    assert "Kubernetes" in (env / "jobs" / jid / "verify_report.md").read_text(encoding="utf-8")
    assert not (env / "jobs" / jid / "cv.tex").exists()

import pytest

from jsa import db


def _job():
    jid, _ = db.add_job({"company": "Acme", "title": "Software Engineer", "source": "manual",
                         "external_id": "1", "description": "x"})
    return jid


def test_duplicate_is_ignored():
    a, created = db.add_job({"company": "Acme", "title": "SWE", "source": "greenhouse", "external_id": "9"})
    b, created2 = db.add_job({"company": "Acme", "title": "SWE", "source": "greenhouse", "external_id": "9"})
    assert a == b and created and not created2


def test_agents_cannot_pass_gates():
    jid = _job()
    db.advance(jid, db.SCREENED, "finder")
    db.advance(jid, db.RESEARCHED, "researcher")
    for agent in ["finder", "researcher", "cv_builder", "interview_prep", "applier"]:
        with pytest.raises(db.TransitionError):
            db.advance(jid, db.APPROVED, agent)
    db.advance(jid, db.APPROVED, "user")
    assert db.get_job(jid)["status"] == db.APPROVED


def test_wrong_agent_or_order_is_rejected():
    jid = _job()
    with pytest.raises(db.TransitionError):
        db.advance(jid, db.RESEARCHED, "researcher")  # must be screened first
    with pytest.raises(db.TransitionError):
        db.advance(jid, db.SCREENED, "researcher")    # only the finder screens


def test_only_user_can_mark_applied_and_only_after_approval():
    jid = _job()
    for to, actor in [(db.SCREENED, "finder"), (db.RESEARCHED, "researcher"), (db.APPROVED, "user"),
                      (db.DRAFTED, "cv_builder"), (db.PREPPED, "interview_prep"), (db.READY, "applier")]:
        db.advance(jid, to, actor)
    with pytest.raises(db.TransitionError):
        db.advance(jid, db.APPLIED, "user")          # gate 2 not passed yet
    with pytest.raises(db.TransitionError):
        db.advance(jid, db.SUBMIT_APPROVED, "applier")
    db.advance(jid, db.SUBMIT_APPROVED, "user")
    with pytest.raises(db.TransitionError):
        db.advance(jid, db.APPLIED, "applier")
    db.advance(jid, db.APPLIED, "user")
    job = db.get_job(jid)
    assert job["applied_at"] and job["follow_up_due"]


def test_user_can_reject_anytime():
    jid = _job()
    db.advance(jid, db.REJECTED, "user", "not interested")
    assert db.get_job(jid)["status"] == db.REJECTED

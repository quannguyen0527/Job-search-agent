"""Orchestrator: moves each job through the agents by status. Stops at the two approval gates."""
from __future__ import annotations

from typing import Callable

from . import db
from .agents import applier, cv_builder, finder, interview_prep, researcher
from .llm import AgentError

# status a job must be in -> (agent name, function that advances it)
STAGES: list[tuple[str, str, Callable[[str], str]]] = [
    (db.FOUND, "Finder", finder.screen),
    (db.SCREENED, "Researcher", researcher.run),
    # GATE 1: researched -> approved happens only via `jsa approve`
    (db.APPROVED, "CV builder", cv_builder.run),
    (db.DRAFTED, "Applier", applier.run),
    (db.PREPPED, "Applier", applier.run),            # legacy jobs prepped before this change
    # GATE 2: ready_for_review -> submit_approved happens only via `jsa approve`
    # Interview prep waits until the company replies: `jsa reply <job>` (you, or the Gmail check)
    (db.INTERVIEWING, "Interview prep", interview_prep.run),
]
STAGE_BY_STATUS = {s: (name, fn) for s, name, fn in STAGES}


def run_job(job_id: str, log: Callable[[str], None] = print) -> str:
    """Run one job as far as it can go without you. Returns its final status."""
    while True:
        job = db.get_job(job_id)
        stage = STAGE_BY_STATUS.get(job["status"])
        if stage is None:
            return job["status"]
        name, fn = stage
        log(f"[{job['id']}] {name} working ({job['status']})...")
        try:
            new = fn(job["id"])
        except AgentError as e:
            log(f"[{job['id']}] {name} failed: {e}")
            return job["status"]
        log(f"[{job['id']}] {name} -> {new}")


def run_all(job_id: str | None = None, log: Callable[[str], None] = print) -> dict[str, str]:
    if job_id:
        jid = db.get_job(job_id)["id"]
        return {jid: run_job(jid, log)}
    results = {}
    for status in STAGE_BY_STATUS:
        for job in db.list_jobs(status):
            if job["id"] not in results:
                results[job["id"]] = run_job(job["id"], log)
    return results

"""SQLite state store. Agents hand work to each other only through job status changes here."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from . import config

# Pipeline order. Each agent moves a job from one status to the next.
FOUND = "found"
SCREENED = "screened"
DROPPED = "dropped"
RESEARCHED = "researched"          # GATE 1: waits for you
APPROVED = "approved"
REJECTED = "rejected"
DRAFTED = "drafted"
PREPPED = "prepped"                # legacy: older jobs prepped before applying
READY = "ready_for_review"         # GATE 2: waits for you
SUBMIT_APPROVED = "submit_approved"
APPLIED = "applied"
INTERVIEWING = "interviewing"      # the company replied: interview prep runs now
INTERVIEW_READY = "interview_ready"
OFFER = "offer"
CLOSED = "closed"
NEEDS_ATTENTION = "needs_attention"

# (from, to) -> who may make that move
TRANSITIONS: dict[tuple[str, str], set[str]] = {
    (FOUND, SCREENED): {"finder"},
    (FOUND, DROPPED): {"finder", "user"},
    (SCREENED, RESEARCHED): {"researcher"},
    (RESEARCHED, APPROVED): {"user"},
    (APPROVED, DRAFTED): {"cv_builder"},
    (APPROVED, NEEDS_ATTENTION): {"cv_builder"},
    (DRAFTED, READY): {"applier"},            # packet right after the CV; prep waits for a reply
    (PREPPED, READY): {"applier"},            # legacy
    (READY, SUBMIT_APPROVED): {"user"},
    (READY, APPROVED): {"user"},              # ask for a redraft
    (DRAFTED, APPROVED): {"user"},            # redraft (jsa tailor)
    (PREPPED, APPROVED): {"user"},
    (NEEDS_ATTENTION, APPROVED): {"user"},    # retry after fixing the profile
    (SUBMIT_APPROVED, APPLIED): {"user"},
    # A real reply from the company (you, or the Gmail check) unlocks interview prep.
    (APPLIED, INTERVIEWING): {"user", "inbox"},
    (SUBMIT_APPROVED, INTERVIEWING): {"user", "inbox"},
    (INTERVIEWING, INTERVIEW_READY): {"interview_prep"},
    (INTERVIEWING, OFFER): {"user"},
    (INTERVIEW_READY, OFFER): {"user"},
}
# The user may reject or close a job from any status.
USER_ANYTIME = {CLOSED, REJECTED}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT,
    url TEXT,
    source TEXT,
    external_id TEXT,
    description TEXT,
    status TEXT NOT NULL,
    sponsorship TEXT,
    fit_score REAL,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    applied_at TEXT,
    follow_up_due TEXT,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    job_id TEXT,
    name TEXT NOT NULL,
    status TEXT NOT NULL,          -- planned | in_progress | built
    repo_url TEXT,
    spec_path TEXT,
    data TEXT NOT NULL,            -- JSON: tech, scope, milestones, bullets
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sponsors (
    name TEXT PRIMARY KEY,
    approvals INTEGER NOT NULL,
    fiscal_year TEXT
);
"""


class TransitionError(Exception):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(path or config.db_path())
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def slugify(text: str, n: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:n].strip("-")


def make_job_id(company: str, title: str, external_id: str) -> str:
    h = hashlib.sha1(f"{company}|{title}|{external_id}".encode()).hexdigest()[:6]
    return f"{slugify(company, 20)}-{slugify(title, 30)}-{h}"


def add_job(posting: dict[str, Any], status: str = FOUND) -> tuple[str, bool]:
    """Insert a posting. Returns (job_id, created). Duplicates are ignored."""
    ext = str(posting.get("external_id") or posting.get("url") or posting["title"])
    jid = make_job_id(posting["company"], posting["title"], ext)
    ts = now()
    with connect() as c:
        existing = c.execute(
            "SELECT id FROM jobs WHERE id=? OR (source=? AND external_id=?)",
            (jid, posting.get("source"), ext),
        ).fetchone()
        if existing:
            return existing["id"], False
        c.execute(
            """INSERT INTO jobs (id, company, title, location, url, source, external_id,
               description, status, sponsorship, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (jid, posting["company"], posting["title"], posting.get("location"),
             posting.get("url"), posting.get("source"), ext, posting.get("description", ""),
             status, posting.get("sponsorship"), ts, ts),
        )
        c.execute(
            "INSERT INTO events (job_id, ts, from_status, to_status, actor, note) VALUES (?,?,?,?,?,?)",
            (jid, ts, None, status, "user" if posting.get("source") == "manual" else "finder", "added"),
        )
    return jid, True


def get_job(job_id: str) -> dict[str, Any]:
    job_id = job_id.strip()
    with connect() as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            rows = c.execute("SELECT * FROM jobs WHERE id LIKE ?", (job_id + "%",)).fetchall()
            if len(rows) != 1:
                raise KeyError(f"No unique job matching '{job_id}'")
            row = rows[0]
        return dict(row)


def list_jobs(status: str | None = None) -> list[dict[str, Any]]:
    with connect() as c:
        if status:
            rows = c.execute("SELECT * FROM jobs WHERE status=? ORDER BY created_at", (status,))
        else:
            rows = c.execute("SELECT * FROM jobs ORDER BY created_at")
        return [dict(r) for r in rows.fetchall()]


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = now()
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), job_id))


def advance(job_id: str, to_status: str, actor: str, note: str = "") -> None:
    """Move a job to a new status. Raises TransitionError if `actor` may not make this move.

    This is what enforces the approval gates: only actor="user" can approve a job or
    approve an application, and no agent can ever mark anything applied.
    """
    job = get_job(job_id)
    frm = job["status"]
    allowed = set(TRANSITIONS.get((frm, to_status), set()))
    if to_status in USER_ANYTIME:
        allowed.add("user")
    if actor not in allowed:
        raise TransitionError(f"{actor!r} may not move {job['id']} from {frm!r} to {to_status!r}")
    extra: dict[str, Any] = {}
    if to_status == APPLIED:
        extra["applied_at"] = now()
        extra["follow_up_due"] = (
            datetime.now(timezone.utc) + timedelta(days=config.FOLLOW_UP_DAYS)
        ).date().isoformat()
    update_job(job["id"], status=to_status, **extra)
    with connect() as c:
        c.execute(
            "INSERT INTO events (job_id, ts, from_status, to_status, actor, note) VALUES (?,?,?,?,?,?)",
            (job["id"], now(), frm, to_status, actor, note),
        )


def events(job_id: str) -> list[dict[str, Any]]:
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM events WHERE job_id=? ORDER BY id", (job_id,)).fetchall()]


# ---- planned / built projects (from the Project Planner) ----

def add_project(pid: str, job_id: str | None, name: str, data: dict[str, Any],
                spec_path: str | None, status: str = "planned") -> None:
    with connect() as c:
        existing = c.execute("SELECT status, repo_url FROM projects WHERE id=?", (pid,)).fetchone()
        if existing:  # never downgrade a project you already marked built
            status, repo = existing["status"], existing["repo_url"]
        else:
            repo = None
        c.execute(
            """INSERT OR REPLACE INTO projects (id, job_id, name, status, repo_url, spec_path, data, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (pid, job_id, name, status, repo, spec_path, json.dumps(data), now()),
        )


def list_projects(job_id: str | None = None) -> list[dict[str, Any]]:
    with connect() as c:
        q = "SELECT * FROM projects" + (" WHERE job_id=?" if job_id else "") + " ORDER BY created_at"
        rows = c.execute(q, (job_id,) if job_id else ()).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["data"] = json.loads(d["data"])
        out.append(d)
    return out


def set_project_status(pid: str, status: str, repo_url: str | None = None) -> None:
    if status not in {"planned", "in_progress", "built"}:
        raise ValueError("status must be planned, in_progress or built")
    with connect() as c:
        cur = c.execute("UPDATE projects SET status=?, repo_url=COALESCE(?, repo_url) WHERE id=?",
                        (status, repo_url, pid))
        if cur.rowcount == 0:
            raise KeyError(f"No project '{pid}'")


# ---- H-1B sponsor data ----

def save_sponsors(rows: dict[str, int], fiscal_year: str | None) -> None:
    with connect() as c:
        c.executemany(
            "INSERT OR REPLACE INTO sponsors (name, approvals, fiscal_year) VALUES (?,?,?)",
            [(k, v, fiscal_year) for k, v in rows.items()],
        )


def sponsors() -> dict[str, int]:
    with connect() as c:
        return {r["name"]: r["approvals"] for r in c.execute("SELECT * FROM sponsors").fetchall()}


def job_dir(job_id: str) -> Path:
    d = config.jobs_dir() / job_id
    d.mkdir(parents=True, exist_ok=True)
    return d

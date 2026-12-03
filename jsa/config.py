"""Paths, model choices and other settings. Everything is overridable by env vars."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_DIR = Path(__file__).resolve().parent


def home() -> Path:
    return Path(os.environ.get("JSA_HOME", PROJECT_ROOT))


def data_dir() -> Path:
    d = home() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def jobs_dir() -> Path:
    d = home() / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def db_path() -> Path:
    return data_dir() / "jsa.db"


def profile_path() -> Path:
    return Path(os.environ.get("JSA_PROFILE", data_dir() / "profile.yaml"))


def boards_path() -> Path:
    # company_boards.yaml ships with the project; a copy under JSA_HOME wins if present.
    p = data_dir() / "company_boards.yaml"
    return p if p.exists() else PROJECT_ROOT / "data" / "company_boards.yaml"


def backend() -> str:
    return os.environ.get("JSA_BACKEND", "sdk")


# One model per agent role (latest Claude models).
MODELS = {
    "finder": "claude-haiku-5-5",
    "researcher": "claude-sonnet-5-5",
    "project_planner": "claude-opus-5-5",
    "cv_builder": "claude-opus-5-5",
    "interview_prep": "claude-sonnet-5-5",
    "applier": "claude-haiku-5-5",
    "scorer": "claude-sonnet-5-5",
    "ats_reviewer": "claude-sonnet-5-5",
}

EFFORT = {
    "finder": "low",
    "researcher": "medium",
    "project_planner": "high",
    "cv_builder": "high",
    "interview_prep": "medium",
    "applier": "low",
    "scorer": "medium",
    "ats_reviewer": "medium",
}

ATS_TARGET = 85  # the ATS reviewer keeps revising a CV until its code-only ATS score reaches this

FOLLOW_UP_DAYS = 10

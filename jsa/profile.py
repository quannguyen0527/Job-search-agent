"""Your profile (data/profile.yaml): the only source of facts the CV builder may use."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from . import config, db

SECTIONS = {"edu": "education", "exp": "experience", "proj": "projects", "act": "activities", "story": "stories"}
SKILL_CATEGORIES = ["languages", "frameworks", "tools", "concepts"]
# Spellings postings use for a skill you list another way. Knowing one means knowing the others,
# so the CV can use the posting's exact wording (ATS search is literal).
ALIASES = [
    {"postgresql", "postgres"}, {"go", "golang"}, {"javascript", "js"}, {"typescript", "ts"},
    {"node.js", "node", "nodejs"}, {"kubernetes", "k8s"}, {"rest apis", "rest api", "rest", "restful apis"},
    {"c++", "c/c++"}, {"protobuf", "protocol buffers"}, {"aws", "amazon web services"},
    {"google app engine", "gcp", "google cloud"}, {"ci/cd", "continuous integration"},
    {"git", "version control"}, {"html/css", "html", "css"},
    {"object-oriented programming", "object oriented programming", "oop"},
    {"posix threads", "pthreads", "multithreading", "multi-threading"},
    {"benchmarks", "benchmarking", "benchmark"},
]
# One-way: knowing the key means knowing each broader term (deep learning is machine learning;
# the reverse doesn't hold, so these can't be ALIASES).
IMPLIES = {
    "deep learning": {"machine learning", "deep neural networks"},
    "cuda": {"parallel programming", "accelerated computing", "gpu computing"},
    "gpu programming": {"parallel programming", "accelerated computing", "accelerator programming"},
    "profiling": {"performance analysis"},
}
# A posting phrase that names two skills at once counts as known when you know both.
COMBINED = {("data structures", "algorithms"): {"data structures and algorithms", "data structures & algorithms",
                                                "dsa"}}


class ProfileMissing(Exception):
    pass


def load(path: Path | None = None) -> dict[str, Any]:
    p = path or config.profile_path()
    if not p.exists():
        raise ProfileMissing(f"No profile at {p}. Run `jsa intake` first.")
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    for key in ["education", "experience", "projects", "activities", "stories"]:
        data.setdefault(key, [])
    data.setdefault("skills", {})
    data["skills"].setdefault("known", {})
    data["skills"].setdefault("learning", [])
    for cat in SKILL_CATEGORIES:
        data["skills"]["known"].setdefault(cat, [])
    for proj in data["projects"]:
        proj.setdefault("status", "built")
        proj.setdefault("tech", [])
        proj.setdefault("bullets", [])
    return data


def save(data: dict[str, Any], path: Path | None = None) -> Path:
    p = path or config.profile_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return p


def all_projects(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Projects from your profile plus projects the Project Planner designed for you."""
    out = [dict(p, origin="profile") for p in profile["projects"]]
    seen = {p["id"] for p in out}
    for p in db.list_projects():
        if p["id"] in seen:
            continue
        d = p["data"]
        out.append({
            "id": p["id"], "name": p["name"], "status": p["status"], "repo_url": p["repo_url"],
            "tech": d.get("tech", []), "bullets": d.get("resume_bullets", []),
            "summary": d.get("pitch", ""), "origin": "planner", "job_id": p["job_id"],
        })
    return out


def source_index(profile: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Map 'exp:<id>', 'proj:<id>', ... to the profile item it points at."""
    idx: dict[str, dict[str, Any]] = {}
    for prefix, key in SECTIONS.items():
        items = all_projects(profile) if key == "projects" else profile[key]
        for item in items:
            idx[f"{prefix}:{item['id']}"] = item
    return idx


def known_skills(profile: dict[str, Any]) -> set[str]:
    """Skills you said you know, plus the tech of projects you have actually built."""
    skills = {s.lower() for cat in SKILL_CATEGORIES for s in profile["skills"]["known"].get(cat, [])}
    for p in all_projects(profile):
        if p.get("status") == "built":
            skills |= {t.lower() for t in p.get("tech", [])}
    for group in ALIASES:
        if skills & group:
            skills |= group
    for key, broader in IMPLIES.items():
        if key in skills:
            skills |= broader
    for parts, names in COMBINED.items():
        if all(p in skills for p in parts):
            skills |= names
    return skills


def item_text(item: dict[str, Any]) -> str:
    """All the text of a profile item, used to check that numbers in bullets are real."""
    parts: list[str] = []
    for v in item.values():
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, list):
            parts.extend(str(x) for x in v)
    return " ".join(parts)


def summary_for_prompt(profile: dict[str, Any]) -> str:
    """The profile as YAML plus planner projects, for agent prompts."""
    data = dict(profile)
    data["projects"] = all_projects(profile)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)

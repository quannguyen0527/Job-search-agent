"""CV builder: Project Planner -> tailored Jake's-template CV + cover letter + learning plan, gated by verify.py."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .. import ats_score, config, db, llm, quality, render, schemas, verify, writing
from .. import profile as prof
from . import posting_block, read_json, write_json

PLANNER = llm.AgentSpec(name="project_planner", system=llm.load_prompt("project_planner"),
                        schema=schemas.PLANNER, max_turns=2)
WRITER = llm.AgentSpec(name="cv_builder", system=llm.load_prompt("cv_builder"), schema=schemas.CV, max_turns=2)


class NotApproved(Exception):
    pass


def _context(job: dict[str, Any], out: Path) -> str:
    research = read_json(out / "research.json") if (out / "research.json").exists() else {}
    req = research.get("requirements", {})
    brief = {k: research.get(k) for k in ("company_overview", "products", "tech_stack", "engineering_culture")}
    return (f"{posting_block(job)}\n\nExtracted requirements:\n{json.dumps(req, indent=2)}\n\n"
            f"Company research summary:\n{json.dumps(brief, indent=2)}")


def project_md(p: dict[str, Any], job: dict[str, Any], pid: str) -> str:
    lines = [f"# {p['name']}", f"_Project id: `{pid}` · designed for {job['title']} at {job['company']}_", "",
             p["pitch"], "", "## Why it matches", p["why_it_matches"], "",
             "## Tech", ", ".join(p["tech"]), "", "## MVP scope", p["scope"], "", "## Milestones"]
    lines += [f"{i}. {m}" for i, m in enumerate(p["milestones"], 1)]
    lines += ["", "## Stretch goals"] + [f"- {s}" for s in p["stretch_goals"]]
    lines += ["", "## Resume bullets (use once built; fill in the [placeholders] with real measurements)"]
    lines += [f"- {b}" for b in p["resume_bullets_when_built"]]
    lines += ["", "When it's done:", "", f"    jsa project done {pid} --repo https://github.com/<you>/<repo>", "",
              "Then edit its bullets in `data/profile.yaml` (or re-run `jsa redraft`) so the CV can claim real results."]
    return "\n".join(lines) + "\n"


def plan_projects(job: dict[str, Any], out: Path, profile: dict[str, Any]) -> list[str]:
    res = llm.run_agent(PLANNER, f"Candidate profile (YAML):\n{prof.summary_for_prompt(profile)}\n\n"
                                 f"{_context(job, out)}\n\nDesign 1-2 projects.")
    write_json(out / "projects.json", res)
    pdir = out / "projects"
    pdir.mkdir(exist_ok=True)
    ids = []
    for p in res["projects"][:2]:
        pid = f"{db.slugify(job['company'], 12)}-{db.slugify(p['slug'], 30)}"
        path = pdir / f"{pid}.md"
        path.write_text(project_md(p, job, pid), encoding="utf-8")
        db.add_project(pid, job["id"], p["name"], {
            "pitch": p["pitch"], "tech": p["tech"], "scope": p["scope"], "milestones": p["milestones"],
            "resume_bullets": [], "resume_bullets_when_built": p["resume_bullets_when_built"],
        }, str(path))
        ids.append(pid)
    return ids


def write_cv(job: dict[str, Any], out: Path, profile: dict[str, Any], feedback: list[str] | None = None) -> dict:
    prompt = (f"Candidate profile (YAML). Project status matters: only `built` projects can claim results.\n"
              f"{prof.summary_for_prompt(profile)}\n\n{_context(job, out)}\n\nWrite the CV.")
    if feedback:
        prompt += ("\n\nYour previous draft was rejected by the honesty checker. Fix every problem:\n- "
                   + "\n- ".join(feedback))
    return llm.run_agent(WRITER, prompt)


def learning_md(job: dict[str, Any], cv: dict[str, Any], project_ids: list[str]) -> str:
    lines = [f"# Learning plan: {job['title']} @ {job['company']}", "",
             "Skills this job wants that aren't on your CV yet. Once you've learned one, run",
             "`jsa skill add \"<skill>\"` and the next draft can list it.", ""]
    for item in cv["learning_plan"]:
        lines += [f"## {item['skill']}  (~{item['est_hours']} h)", f"- Why: {item['why']}", f"- How: {item['how']}", ""]
    if project_ids:
        lines += ["## Projects to build for this job"] + [f"- `{p}`: see projects/{p}.md" for p in project_ids]
    cov = cv["keyword_coverage"]
    lines += ["", "## Keyword coverage", f"- Matched: {', '.join(cov['matched']) or 'none'}",
              f"- Missing: {', '.join(cov['missing']) or 'none'}"]
    return "\n".join(lines) + "\n"


def coverage_score(cv: dict[str, Any]) -> int:
    m, x = len(cv["keyword_coverage"]["matched"]), len(cv["keyword_coverage"]["missing"])
    return round(100 * m / (m + x)) if m + x else 0


INTERN_TITLE_RE = re.compile(r"\b(intern|interns|internships?|co-?op)\b", re.I)


def tidy(cv: dict[str, Any], profile: dict[str, Any], job: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    """Code-only cleanup of a draft: right education for the job, each skill in its profile category."""
    from .ats_reviewer import place_skills
    return place_skills(fit_education(cv, profile, job), profile, req)


def fit_education(cv: dict[str, Any], profile: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    """Education marked `internships_only` (e.g. a Master's you start next term) shows only on intern CVs."""
    if INTERN_TITLE_RE.search(job["title"]):
        return cv
    hidden = {e["id"] for e in profile["education"] if e.get("internships_only")}
    ids = cv.get("education_ids") or [e["id"] for e in profile["education"]]
    cv["education_ids"] = [i for i in ids if i not in hidden]
    return cv


def run(job_id: str, feedback: list[str] | None = None, replan: bool = False,
        ats_target: int | None = None) -> str:
    job = db.get_job(job_id)
    if job["status"] != db.APPROVED:
        raise NotApproved(f"{job['id']} is '{job['status']}'. Run `jsa approve {job['id']}` first.")
    out = db.job_dir(job["id"])
    profile = prof.load()

    existing = [p["id"] for p in db.list_projects(job["id"])]
    project_ids = existing if existing and not replan else plan_projects(job, out, profile)
    profile = prof.load()  # planner projects are now in the source index

    req = read_json(out / "requirements.json") if (out / "requirements.json").exists() else {}
    cv = tidy(write_cv(job, out, profile, feedback=feedback), profile, job, req)
    problems = verify.verify(cv, profile, job["title"])
    style = writing.hard_problems(writing.check(cv, ats_score.jd_keywords(req)))
    if problems or style:  # one retry; style problems alone never block the CV
        write_json(out / "cv_rejected_draft.json", cv)
        cv = tidy(write_cv(job, out, profile, feedback=(feedback or []) + problems + style), profile, job, req)
        problems = verify.verify(cv, profile, job["title"])
    if not problems:  # ATS reviewer: honest keyword fixes until the ATS score reaches the target
        from . import ats_reviewer
        cv, _, log = ats_reviewer.improve(job, cv, profile, req, target=ats_target)
        (out / "ats_review.md").write_text(ats_reviewer.to_markdown(
            log, ats_reviewer.score_cv(cv, profile, job, req), ats_target or config.ATS_TARGET), encoding="utf-8")
    write_json(out / "cv.json", cv)
    report = ["# Honesty check", ""] + ([f"- FAIL: {p}" for p in problems] or ["- PASS: every claim traces to your profile"])
    (out / "verify_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    if problems:
        db.advance(job["id"], db.NEEDS_ATTENTION, "cv_builder", f"{len(problems)} honesty problems; see verify_report.md")
        return db.NEEDS_ATTENTION

    ctx = render.build_context(cv, profile, job)
    tex = out / "cv.tex"
    tex.write_text(render.render_tex(ctx), encoding="utf-8")
    (out / "cv.md").write_text(render.render_md(ctx), encoding="utf-8")
    render.build_pdf(tex, ctx)
    (out / "cover_letter.md").write_text(cv["cover_letter"].strip() + "\n", encoding="utf-8")
    (out / "learning_plan.md").write_text(learning_md(job, cv, project_ids), encoding="utf-8")
    checks = quality.run(job["id"], profile)
    db.advance(job["id"], db.DRAFTED, "cv_builder", quality.summary(checks))
    return db.DRAFTED

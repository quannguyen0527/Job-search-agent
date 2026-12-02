"""`jsa intake`: interview you for the facts that go on a Jake's-template resume."""
from __future__ import annotations

from typing import Any

import typer
from rich.console import Console

from . import db
from . import profile as prof

console = Console()


def ask(label: str, default: str = "", required: bool = False) -> str:
    while True:
        val = typer.prompt(label, default=default, show_default=bool(default)).strip()
        if val or not required:
            return val
        console.print("[red]Required.[/red]")


def ask_list(label: str) -> list[str]:
    raw = ask(f"{label} (comma-separated)")
    return [x.strip() for x in raw.split(",") if x.strip()]


def ask_bullets(label: str = "Bullet") -> list[str]:
    console.print("  Enter bullets one per line, using real facts and numbers. Empty line to finish.")
    out = []
    while True:
        b = typer.prompt(f"  {label} {len(out) + 1}", default="", show_default=False).strip()
        if not b:
            return out
        out.append(b)


def more(what: str) -> bool:
    return typer.confirm(f"Add {what}?", default=False)


def _id(*parts: str) -> str:
    return db.slugify("-".join(p for p in parts if p), 30) or "item"


def run(existing: dict[str, Any] | None = None) -> dict[str, Any]:
    p: dict[str, Any] = existing or {}
    console.rule("[bold]Profile intake (Jake's resume template)")
    console.print("Only real facts. The CV builder can't use anything that isn't here. "
                  "You can edit data/profile.yaml later.\n")

    console.rule("Heading")
    p["name"] = ask("Full name", p.get("name", ""), required=True)
    p["email"] = ask("Email", p.get("email", ""), required=True)
    p["phone"] = ask("Phone (optional)", p.get("phone", ""))
    p["location"] = ask("City, State", p.get("location", ""))
    links = p.get("links") or {}
    p["links"] = {"linkedin": ask("LinkedIn URL", links.get("linkedin", "")),
                  "github": ask("GitHub URL", links.get("github", "")),
                  "website": ask("Portfolio/website URL (optional)", links.get("website", ""))}
    p["work_authorization"] = ask(
        "Work authorization for application forms (optional; blank = you answer it yourself)\n"
        "  (e.g. 'F-1 STEM OPT through 2029; will require H-1B sponsorship')",
        p.get("work_authorization", ""))

    console.rule("Education")
    edu = p.get("education") or []
    while not edu or more("another school"):
        school = ask("School", required=True)
        e = {"id": _id(school), "school": school, "location": ask("School location (City, ST)"),
             "degree": ask("Degree (e.g. Bachelor of Science in Computer Science)", required=True),
             "start": ask("Start (e.g. Aug. 2022)"), "end": ask("End / expected (e.g. May 2026)"),
             "gpa": ask("GPA (blank to omit)"), "coursework": ask_list("Relevant coursework")}
        edu.append(e)
    p["education"] = edu

    console.rule("Experience (internships, jobs, research, TA)")
    exp = p.get("experience") or []
    while more("an experience entry" if not exp else "another experience entry"):
        title, company = ask("Title", required=True), ask("Company / organization", required=True)
        exp.append({"id": _id(company, title), "title": title, "company": company,
                    "location": ask("Location"), "start": ask("Start (e.g. May 2025)"),
                    "end": ask("End (blank = Present)"), "bullets": ask_bullets()})
    p["experience"] = exp

    console.rule("Projects")
    console.print("Status: built (done, has a repo), in_progress, or planned (an idea you'll build).\n"
                  "The CV only claims results for built projects. The Project Planner will also\n"
                  "design new projects for each job.")
    projects = p.get("projects") or []
    while more("a project" if not projects else "another project"):
        name = ask("Project name", required=True)
        status = ask("Status [built/in_progress/planned]", "built")
        projects.append({"id": _id(name), "name": name, "status": status,
                         "tech": ask_list("Tech used"), "repo_url": ask("Repo URL (optional)"),
                         "dates": ask("Dates (e.g. Jan. 2025 -- Mar. 2025)"), "bullets": ask_bullets()})
    p["projects"] = projects

    console.rule("Technical skills: list everything you know")
    console.print("This is your full pool, not your CV. Each CV picks only the few that match that\n"
                  "job's description (at most 6 per category), so list them all here.")
    known = (p.get("skills") or {}).get("known") or {}
    p["skills"] = {"known": {
        "languages": ask_list("Languages") or known.get("languages", []),
        "frameworks": ask_list("Frameworks / libraries") or known.get("frameworks", []),
        "tools": ask_list("Developer tools / cloud / databases") or known.get("tools", []),
    }, "learning": ask_list("Skills you're learning right now") or (p.get("skills") or {}).get("learning", [])}

    console.rule("Leadership & activities")
    acts = p.get("activities") or []
    while more("an activity" if not acts else "another activity"):
        role, org = ask("Role", required=True), ask("Organization", required=True)
        acts.append({"id": _id(org, role), "role": role, "org": org,
                     "dates": ask("Dates"), "bullets": ask_bullets()})
    p["activities"] = acts

    console.rule("Behavioral stories (for interview prep)")
    console.print("Real situations: a conflict, a failure, a tight deadline, leading something, learning fast.")
    stories = p.get("stories") or []
    while more("a story" if not stories else "another story"):
        t = ask("Short title", required=True)
        stories.append({"id": _id(t), "title": t, "situation": ask("Situation"), "task": ask("Task"),
                        "action": ask("What you did"), "result": ask("Result")})
    p["stories"] = stories

    path = prof.save(p)
    console.print(f"\n[green]Saved {path}[/green]")
    return p

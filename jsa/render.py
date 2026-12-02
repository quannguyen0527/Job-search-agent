"""Turn a verified CV selection + your profile into Jake's-template LaTeX and Markdown."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import jinja2

from . import config
from . import profile as prof

_TEX_SPECIAL = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
    "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}
_TEX_RE = re.compile("|".join(re.escape(k) for k in _TEX_SPECIAL))
SKILL_LABELS = {"languages": "Languages", "frameworks": "Frameworks", "tools": "Developer Tools"}


def tex_escape(value: Any) -> str:
    return _TEX_RE.sub(lambda m: _TEX_SPECIAL[m.group(0)], "" if value is None else str(value))


def _env() -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(config.PACKAGE_DIR / "templates")),
        block_start_string="((*", block_end_string="*))",
        variable_start_string="(((", variable_end_string=")))",
        comment_start_string="((=", comment_end_string="=))",
        trim_blocks=True, lstrip_blocks=True, autoescape=False, undefined=jinja2.StrictUndefined,
    )
    env.filters["tex"] = tex_escape
    return env


def _dates(item: dict[str, Any]) -> str:
    if item.get("dates"):
        return str(item["dates"])
    start, end = item.get("start"), item.get("end")
    if start or end:
        return f"{start or ''} -- {end or 'Present'}".strip()
    return ""


MAX_HEADING_TECH = 6


def heading_tech(tech: list[str]) -> list[str]:
    """Short tech list for a project heading: drop stretch items and (details), keep the first few."""
    out = []
    for t in tech:
        if "stretch" in t.lower():
            continue
        t = re.sub(r"\s*\(.*?\)", "", t).strip()
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:MAX_HEADING_TECH]


def build_context(cv: dict[str, Any], profile: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    idx = prof.source_index(profile)
    links = profile.get("links") or {}
    contact = []
    if profile.get("phone"):
        contact.append({"label": profile["phone"], "url": None})
    if profile.get("email"):
        contact.append({"label": profile["email"], "url": f"mailto:{profile['email']}"})
    for key in ("linkedin", "github", "website"):
        if links.get(key):
            url = links[key] if str(links[key]).startswith("http") else f"https://{links[key]}"
            contact.append({"label": re.sub(r"^https?://(www\.)?", "", url).rstrip("/"), "url": url})

    education = []
    for eid in cv.get("education_ids") or [e["id"] for e in profile["education"]]:
        e = idx[f"edu:{eid}"]
        education.append({**e, "location": e.get("location", ""), "gpa": e.get("gpa"),
                          "coursework": cv.get("coursework", {}).get(eid, e.get("coursework", [])),
                          "dates": _dates(e)})

    experience = []
    for x in cv.get("experience", []):
        e = idx[f"exp:{x['id']}"]
        experience.append({"title": e["title"], "company": e["company"], "location": e.get("location", ""),
                           "dates": _dates(e), "bullets": [b["text"] for b in x["bullets"]]})

    projects = []
    for x in cv.get("projects", []):
        p = idx[f"proj:{x['id']}"]
        built = p.get("status") == "built"
        name = p["name"] + ("" if built else " (In Progress)")
        projects.append({"name": name, "tech": heading_tech(p.get("tech", [])),
                         "dates": _dates(p) if built else "",
                         "bullets": [b["text"] for b in x["bullets"]], "built": built,
                         "repo_url": p.get("repo_url")})

    activities = []
    for x in cv.get("activities", []):
        a = idx[f"act:{x['id']}"]
        activities.append({"role": a.get("role", ""), "org": a.get("org", ""), "dates": _dates(a),
                           "bullets": [b["text"] for b in x["bullets"]]})

    skills = [(SKILL_LABELS.get(k, k.title()), v) for k, v in (cv.get("skills") or {}).items() if v]
    return {"name": profile.get("name", ""), "contact": contact, "education": education,
            "experience": experience, "projects": projects, "activities": activities,
            "skills": skills, "job_title": job["title"], "company": job["company"]}


def render_tex(ctx: dict[str, Any]) -> str:
    return _env().get_template("jake.tex.j2").render(**ctx)


def render_md(ctx: dict[str, Any]) -> str:
    out = [f"# {ctx['name']}", " | ".join(c["label"] for c in ctx["contact"]), ""]
    if ctx["education"]:
        out.append("## Education")
        for e in ctx["education"]:
            gpa = f", GPA: {e['gpa']}" if e.get("gpa") else ""
            out.append(f"**{e['school']}** — {e['degree']}{gpa} ({e['dates']})")
            if e.get("coursework"):
                out.append(f"- Relevant Coursework: {', '.join(e['coursework'])}")
        out.append("")
    if ctx["experience"]:
        out.append("## Experience")
        for x in ctx["experience"]:
            out.append(f"**{x['title']}**, {x['company']} — {x['location']} ({x['dates']})")
            out += [f"- {b}" for b in x["bullets"]] + [""]
    if ctx["projects"]:
        out.append("## Projects")
        for p in ctx["projects"]:
            tech = f" | *{', '.join(p['tech'])}*" if p["tech"] else ""
            dates = f" ({p['dates']})" if p["dates"] else ""
            out.append(f"**{p['name']}**{tech}{dates}")
            out += [f"- {b}" for b in p["bullets"]] + [""]
    if ctx["skills"]:
        out.append("## Technical Skills")
        out += [f"- **{label}:** {', '.join(items)}" for label, items in ctx["skills"]]
        out.append("")
    if ctx["activities"]:
        out.append("## Honors & Activities")
        for a in ctx["activities"]:
            dates = f" ({a['dates']})" if a["dates"] else ""
            out.append(f"**{a['role']}**, {a['org']}{dates}")
            out += [f"- {b}" for b in a["bullets"]] + [""]
    return "\n".join(out).rstrip() + "\n"


def build_pdf(tex_path: Path) -> Path | None:
    """Compile with tectonic or pdflatex if one is installed; otherwise return None."""
    for exe, args in (("tectonic", ["--keep-logs"]), ("pdflatex", ["-interaction=nonstopmode"])):
        if shutil.which(exe):
            subprocess.run([exe, *args, tex_path.name], cwd=tex_path.parent,
                           capture_output=True, timeout=180)
            pdf = tex_path.with_suffix(".pdf")
            return pdf if pdf.exists() else None
    return None

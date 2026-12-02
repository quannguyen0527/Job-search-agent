"""Turn a verified CV selection + your profile into Jake's-template LaTeX and Markdown."""
from __future__ import annotations

import html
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
SKILL_LABELS = {"languages": "Languages", "frameworks": "Frameworks", "tools": "Developer Tools",
                "concepts": "Concepts"}


def tex_escape(value: Any) -> str:
    return _TEX_RE.sub(lambda m: _TEX_SPECIAL[m.group(0)], "" if value is None else str(value))


BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def strip_bold(text: str) -> str:
    return BOLD_RE.sub(lambda m: m.group(1), text or "")


def tex_bold(value: Any) -> str:
    """Escape for LaTeX, turning **keyword** into a bold LaTeX keyword."""
    parts = BOLD_RE.split("" if value is None else str(value))
    return "".join(chr(92) + "textbf{" + tex_escape(p) + "}" if i % 2 else tex_escape(p) for i, p in enumerate(parts))


def _env() -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(config.PACKAGE_DIR / "templates")),
        block_start_string="((*", block_end_string="*))",
        variable_start_string="(((", variable_end_string=")))",
        comment_start_string="((=", comment_end_string="=))",
        trim_blocks=True, lstrip_blocks=True, autoescape=False, undefined=jinja2.StrictUndefined,
    )
    env.filters["tex"] = tex_escape
    env.filters["texb"] = tex_bold
    return env


_MONTHS = {"jan": "Jan.", "feb": "Feb.", "mar": "Mar.", "apr": "Apr.", "may": "May", "jun": "June",
           "jul": "July", "aug": "Aug.", "sep": "Sep.", "oct": "Oct.", "nov": "Nov.", "dec": "Dec."}
_MONTH_RE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?=\s+(?:19|20)\d{2}\b)", re.I)


def one_date_style(text: str) -> str:
    """Write every month the same way ("April 2026" and "Aug 2024" -> "Apr. 2026", "Aug. 2024").

    Mixed date formats can make an ATS miscount your time in a role.
    """
    return _MONTH_RE.sub(lambda m: _MONTHS[m.group(1).lower()], text)


def _dates(item: dict[str, Any]) -> str:
    if item.get("dates"):
        return one_date_style(str(item["dates"]))
    start, end = item.get("start"), item.get("end")
    if start or end:
        return one_date_style(f"{start or ''} -- {end or 'Present'}".strip())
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
    return {"name": profile.get("name", ""), "headline": (cv.get("headline") or "").strip(), "contact": contact, "education": education,
            "experience": experience, "projects": projects, "activities": activities,
            "skills": skills, "job_title": job["title"], "company": job["company"]}


def render_tex(ctx: dict[str, Any]) -> str:
    return _env().get_template("jake.tex.j2").render(**ctx)


def render_md(ctx: dict[str, Any]) -> str:
    out = [f"# {ctx['name']}"] + ([ctx["headline"]] if ctx.get("headline") else []) + [
        " | ".join(c["label"] for c in ctx["contact"]), ""]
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


def _hb(value: Any) -> str:
    """HTML-escape, turning **keyword** into <b>keyword</b>."""
    parts = BOLD_RE.split("" if value is None else str(value))
    return "".join(f"<b>{_h(p)}</b>" if i % 2 else _h(p) for i, p in enumerate(parts))


def _h(value: Any) -> str:
    # LaTeX "--" is an en dash; print it as one in HTML too
    return html.escape("" if value is None else str(value)).replace(" -- ", " – ")


HTML_CSS = """
@page { size: letter; margin: 0.5in 0.55in; }
body { font-family: "Latin Modern Roman", "CMU Serif", "Computer Modern", Georgia, "Times New Roman", serif;
       font-size: 10.5pt; line-height: 1.22; color: #000; margin: 0; }
h1 { font-size: 24pt; font-variant: small-caps; font-weight: bold; text-align: center; margin: 0 0 2pt; }
.headline { text-align: center; font-size: 11pt; margin-bottom: 2pt; }
.contact { text-align: center; font-size: 9.5pt; margin-bottom: 6pt; }
.contact a { color: #000; }
h2 { font-size: 12.5pt; font-variant: small-caps; font-weight: normal; border-bottom: 0.6pt solid #000;
     margin: 9pt 0 4pt; padding-bottom: 1pt; }
.row { display: flex; justify-content: space-between; }
.row > span:last-child { white-space: nowrap; padding-left: 8pt; }
.entry { margin: 0 0 4pt 0.15in; }
.sub { font-style: italic; font-size: 9.5pt; }
ul { margin: 1pt 0 3pt 0.15in; padding-left: 0.18in; }
li { font-size: 9.5pt; margin: 0 0 1pt; }
.skills { margin-left: 0.15in; font-size: 9.5pt; }
"""


def render_html(ctx: dict[str, Any]) -> str:
    """Jake's-template look in HTML, for PDF printing when no LaTeX is installed."""
    contact = " | ".join(f'<a href="{_h(c["url"])}">{_h(c["label"])}</a>' if c["url"] else _h(c["label"])
                         for c in ctx["contact"])
    out = [f"<!doctype html><html><head><meta charset='utf-8'><title>{_h(ctx['name'])}</title>",
           f"<style>{HTML_CSS}</style></head><body>",
           f"<h1>{_h(ctx['name'])}</h1>"
           + (f"<div class='headline'>{_h(ctx['headline'])}</div>" if ctx.get("headline") else "")
           + f"<div class='contact'>{contact}</div>"]

    def bullets(items: list[str]) -> str:
        return ("<ul>" + "".join(f"<li>{_hb(b)}</li>" for b in items) + "</ul>") if items else ""

    if ctx["education"]:
        out.append("<h2>Education</h2>")
        for e in ctx["education"]:
            gpa = f", GPA: {_h(e['gpa'])}" if e.get("gpa") else ""
            cw = [f"<b>Relevant Coursework:</b> {_h(', '.join(e['coursework']))}"] if e.get("coursework") else []
            # One right-aligned item per entry (dates on the first line). Two stacked right-aligned
            # lines become their own text block, which ATS extractors read after the next section.
            out.append(f"<div class='entry'><div class='row'><span><b>{_h(e['school'])}</b> | "
                       f"<i>{_h(e['degree'])}{gpa}</i></span><span>{_h(e['dates'])}</span></div>"
                       + ("<ul>" + "".join(f"<li>{c}</li>" for c in cw) + "</ul>" if cw else "") + "</div>")
    if ctx["experience"]:
        out.append("<h2>Experience</h2>")
        for x in ctx["experience"]:
            loc = f", {_h(x['location'])}" if x.get("location") else ""
            out.append(f"<div class='entry'><div class='row'><b>{_h(x['title'])}</b><span>{_h(x['dates'])}</span></div>"
                       f"<div class='sub'>{_h(x['company'])}{loc}</div>"
                       f"{bullets(x['bullets'])}</div>")
    if ctx["projects"]:
        out.append("<h2>Projects</h2>")
        for p in ctx["projects"]:
            tech = f" | <i>{_h(', '.join(p['tech']))}</i>" if p["tech"] else ""
            out.append(f"<div class='entry'><div class='row'><span><b>{_h(p['name'])}</b>{tech}</span>"
                       f"<span>{_h(p['dates'])}</span></div>{bullets(p['bullets'])}</div>")
    if ctx["skills"]:
        out.append("<h2>Technical Skills</h2><div class='skills'>"
                   + "<br>".join(f"<b>{_h(label)}</b>: {_h(', '.join(items))}" for label, items in ctx["skills"])
                   + "</div>")
    if ctx["activities"]:
        out.append("<h2>Honors &amp; Activities</h2>")
        for a in ctx["activities"]:
            out.append(f"<div class='entry'><div class='row'><b>{_h(a['role'])}</b><span>{_h(a['dates'])}</span></div>"
                       f"<div class='sub'>{_h(a['org'])}</div>{bullets(a['bullets'])}</div>")
    out.append("</body></html>")
    return "\n".join(out)


BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def _browser() -> str | None:
    for name in ("msedge", "google-chrome", "chromium", "chrome"):
        if shutil.which(name):
            return shutil.which(name)
    return next((b for b in BROWSERS if Path(b).exists()), None)


def build_pdf(tex_path: Path, ctx: dict[str, Any] | None = None) -> Path | None:
    """cv.pdf from LaTeX (tectonic/pdflatex) if installed, else from HTML via headless Edge/Chrome."""
    pdf = tex_path.with_suffix(".pdf")
    for exe, args in (("tectonic", ["--keep-logs"]), ("pdflatex", ["-interaction=nonstopmode"])):
        if shutil.which(exe):
            subprocess.run([exe, *args, tex_path.name], cwd=tex_path.parent, capture_output=True, timeout=180)
            if pdf.exists():
                return pdf
    browser = _browser()
    if ctx is None or browser is None:
        return None
    html_path = tex_path.with_suffix(".html")
    html_path.write_text(render_html(ctx), encoding="utf-8")
    subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf.resolve()}", html_path.resolve().as_uri()],
                   capture_output=True, timeout=120)
    return pdf if pdf.exists() else None

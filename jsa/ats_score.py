"""ATS match score computed by plain code (no LLM), so the same CV always gets the same number.

Sub-scores (weights; a component that can't be scored is dropped and its weight shared out):
  keyword_match         40%  posting keywords (requirements.json) found on the CV
  skills_coverage       20%  posting keywords you already know (profile) that the CV shows
  title_match           15%  the posting's job title in the headline under your name
  section_completeness  15%  email + phone, and Education / Projects-or-Experience / Skills sections
  date_consistency      10%  share of dates written in one format

Keywords about the job rather than the candidate (the company's name, location, "internship",
"hybrid", "new grad", "0-2 years"...) are listed as "not scored": no CV should contain them.

Missing keywords are split into
  injectable      on your profile but not on this CV: safe to add
  non_injectable  nowhere in your profile: learning plan, never on the CV

Formulas adapted from Resume-Matcher `services/ats.py`
(https://github.com/srbhr/Resume-Matcher, Apache License 2.0).
"""
from __future__ import annotations

import re
from typing import Any

from . import profile as prof
from .render import strip_bold

WEIGHTS = {"keyword_match": 0.40, "skills_coverage": 0.20, "title_match": 0.15,
           "section_completeness": 0.15, "date_consistency": 0.10}
LOGISTICS_RE = re.compile(
    r"\b(intern(ship)?s?|new grad(uate)?|early career|entry[- ]level|hybrid|in[- ]person|on[- ]?site|remote|"
    r"travel|relocat\w*|summer|fall|spring|winter|20\d\d|\d+\s*-\s*\d+\s*years?|\d+\+?\s*years?|"
    r"bachelor'?s|master'?s|ph\.?d|bs/ms|degree|graduat\w*|salary|pay|benefits|inferred)\b", re.I)
_TITLE_NOISE_RE = re.compile(r"\([^)]*\)|\b20\d\d\b|\b(summer|fall|spring|winter)\b|\bBS/MS\b|\s-\s.*$", re.I)
_TITLE_STOP = {"a", "an", "and", "the", "of", "for", "in", "to", "at", "&", "i", "ii", "iii"}

_YEAR = r"(?:19|20)\d{2}"
_MONTH = (r"(?i:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?"
          r"|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
DATE_RE = re.compile(
    rf"(?P<iso>\b{_YEAR}[-/]\d{{1,2}}\b)"
    rf"|(?P<numeric>\b\d{{1,2}}[/.-]{_YEAR}\b)"
    rf"|(?P<month_abbrev>\b{_MONTH}\.\s+{_YEAR}\b)"
    rf"|(?P<month_name>\b{_MONTH},?\s+{_YEAR}\b)"
    rf"|(?P<season>\b(?i:fall|spring|summer|winter)\s+{_YEAR}\b)"
    rf"|(?P<year>\b{_YEAR}\b)"
)
# Spelled-out short months ("May", "June", "July") are the same style as "Aug."
_FULL_SHORT_MONTHS = {"may", "june", "july"}


def keyword_in_text(keyword: str, text: str) -> bool:
    """Whole-term, case-insensitive match: 'java' doesn't match 'javascript', 'C' doesn't match 'C++'."""
    kw = keyword.strip().lower()
    if not kw:
        return False
    return re.search(rf"(?<![\w+#]){re.escape(kw)}(?![\w+#])", text.lower()) is not None


def jd_keywords(req: dict[str, Any]) -> list[str]:
    """Posting keywords in the order the Researcher listed them, without duplicates."""
    seen, out = set(), []
    for k in req.get("keywords") or []:
        if isinstance(k, str) and k.strip() and k.strip().lower() not in seen:
            seen.add(k.strip().lower())
            out.append(k.strip())
    return out


def about_the_job(keyword: str, job: dict[str, Any] | None) -> bool:
    """Keywords that describe the job (company, place, level, logistics), not the candidate."""
    if LOGISTICS_RE.search(keyword):
        return True
    if not job:
        return False
    k = keyword.lower()
    company = (job.get("company") or "").lower()
    places = {p.strip().lower() for p in re.split(r"[;,]", job.get("location") or "") if p.strip()}
    title = clean_title(job.get("title") or "").lower()
    return bool(company and company in k) or k in places or k == title


def clean_title(title: str) -> str:
    """'2027 Summer Intern, BS/MS, Software Engineer, Multiverse' -> 'Intern, Software Engineer, Multiverse'."""
    t = _TITLE_NOISE_RE.sub("", title)
    return re.sub(r"\s*,\s*(,\s*)+", ", ", re.sub(r"\s{2,}", " ", t)).strip(" ,-")


def _title_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#]+", text.lower()) if w not in _TITLE_STOP}


def title_match(headline: str, job_title: str) -> float | None:
    """100 if the cleaned job title is in the headline, else up to 50 for shared words."""
    title = clean_title(job_title)
    want = _title_words(title)
    if not want:
        return None
    if keyword_in_text(title, headline):
        return 100.0
    return round(len(want & _title_words(headline)) / len(want) * 50, 1)


def headline_of(cv_md: str) -> str:
    lines = cv_md.splitlines()
    return lines[1].strip() if len(lines) > 2 and lines[0].startswith("# ") and "@" not in lines[1] else ""


def profile_text(profile: dict[str, Any]) -> str:
    """Your profile text, with only projects you have built: a planned project's tech isn't yours yet."""
    import yaml
    data = dict(profile)
    data["projects"] = [p for p in prof.all_projects(profile) if p.get("status") == "built"]
    return strip_bold(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def skills_line(cv_md: str) -> str:
    m = re.search(r"^## Technical Skills\s*$(.*?)(?=^## |\Z)", cv_md, re.M | re.S)
    return strip_bold(m.group(1)) if m else ""


def date_consistency(cv_md: str) -> float | None:
    counts: dict[str, int] = {}
    for m in re.finditer(r"\(([^()]*\b(?:19|20)\d{2}[^()]*)\)", cv_md):  # entry date ranges
        for d in DATE_RE.finditer(m.group(1)):
            style = d.lastgroup or ""
            if style == "season":  # "Fall 2024" is a term, not a date range
                continue
            if style == "month_name" and d.group(0).split()[0].lower() in _FULL_SHORT_MONTHS:
                style = "month_abbrev"
            counts[style] = counts.get(style, 0) + 1
    total = sum(counts.values())
    return round(max(counts.values()) / total * 100, 1) if total >= 2 else None


def section_completeness(cv_md: str) -> float:
    heads = [h.lower() for h in re.findall(r"^## (.+)$", cv_md, re.M)]
    head = cv_md.split("## ", 1)[0]
    checks = [
        bool(re.search(r"[\w.+-]+@[\w-]+\.\w+", head)),
        bool(re.search(r"\d{3}\D{0,2}\d{3}\D?\d{4}", head)),
        any(h.startswith("education") for h in heads),
        any(h.startswith(("experience", "projects")) for h in heads),
        any("skills" in h for h in heads),
    ]
    return round(sum(checks) / len(checks) * 100, 1)


def compute(cv_md: str, req: dict[str, Any], profile: dict[str, Any],
            job: dict[str, Any] | None = None) -> dict[str, Any]:
    text = strip_bold(cv_md)
    all_kws = jd_keywords(req)
    not_scored = [k for k in all_kws if about_the_job(k, job)]
    keywords = [k for k in all_kws if k not in not_scored]
    ptext = profile_text(profile)
    known = prof.known_skills(profile)

    matched = [k for k in keywords if keyword_in_text(k, text)]
    missing = [k for k in keywords if k not in matched]
    injectable = [k for k in missing if keyword_in_text(k, ptext) or k.lower() in known]
    non_injectable = [k for k in missing if k not in injectable]

    # Keywords that are skills you know: are they on this CV?
    skill_kws = [k for k in keywords if k.lower() in known]
    skills = skills_line(cv_md)
    shown = [k for k in skill_kws if keyword_in_text(k, skills) or keyword_in_text(k, text)]

    sub: dict[str, float | None] = {
        "keyword_match": round(len(matched) / len(keywords) * 100, 1) if keywords else None,
        "skills_coverage": round(len(shown) / len(skill_kws) * 100, 1) if skill_kws else None,
        "title_match": title_match(headline_of(cv_md), job["title"]) if job else None,
        "section_completeness": section_completeness(cv_md),
        "date_consistency": date_consistency(cv_md),
    }
    scored = {k: v for k, v in sub.items() if v is not None}
    weight = sum(WEIGHTS[k] for k in scored)
    overall = sum(v * WEIGHTS[k] for k, v in scored.items()) / weight if weight else 0.0

    tips = []
    if injectable:
        tips.append("On your profile but not on this CV, add where true: " + ", ".join(injectable[:8]) + ".")
    if non_injectable:
        tips.append("Not in your profile (learning plan only, never on the CV): " + ", ".join(non_injectable[:8]) + ".")
    if sub["date_consistency"] is not None and sub["date_consistency"] < 100:
        tips.append('Write every date in one format (e.g. "Aug. 2024 -- Dec. 2026").')
    if sub["section_completeness"] < 100:
        tips.append("Show email and phone, plus Education, Projects/Experience and Skills sections.")
    if sub["title_match"] is not None and sub["title_match"] < 100 and job:
        tips.append(f'Put the job title "{clean_title(job["title"])}" in the headline under your name.')
    return {"score": round(overall), "sub_scores": sub, "matched": matched, "injectable": injectable,
            "non_injectable": non_injectable, "not_scored": not_scored, "tips": tips}


def to_markdown(job: dict[str, Any], r: dict[str, Any]) -> str:
    s = r["sub_scores"]
    fmt = lambda v: "n/a" if v is None else f"{v:g}"  # noqa: E731
    lines = [f"# ATS keyword score: {r['score']}/100 ({job['title']} @ {job['company']})", "",
             "Computed by code from requirements.json, no AI, so it doesn't change between runs.", "",
             "| Part | Weight | Score |", "|---|---|---|"]
    lines += [f"| {k.replace('_', ' ')} | {int(WEIGHTS[k] * 100)}% | {fmt(s[k])} |" for k in WEIGHTS]
    lines += ["", f"- **Matched ({len(r['matched'])}):** {', '.join(r['matched']) or 'none'}",
              f"- **Injectable ({len(r['injectable'])}):** {', '.join(r['injectable']) or 'none'}",
              f"- **Not in profile ({len(r['non_injectable'])}):** {', '.join(r['non_injectable']) or 'none'}",
              f"- **Not scored, about the job itself ({len(r.get('not_scored', []))}):** "
              f"{', '.join(r.get('not_scored', [])) or 'none'}",
              "", "## Tips"] + [f"- {t}" for t in r["tips"] or ["Nothing to fix."]]
    return "\n".join(lines) + "\n"

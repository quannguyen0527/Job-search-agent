"""Honesty checker for CVs. Every claim must trace back to your profile.

Rules
1. Every bullet cites at least one source id (exp:, proj:, edu:, act:, story:) that exists.
2. Any number in a bullet (50%, 3x, 10k users...) must appear in the cited source's text.
3. A project that is not `built` may only be described as work in progress: bullets start
   with an in-progress verb and claim no results or numbers.
4. Every skill on the Skills line is one you listed as known or used in a built project.
5. At most 3 projects: the most relevant built ones, plus optionally one in-progress project.
7. The headline under your name is the posting's job title (cleaned) plus, optionally, skills
   you know. No years of experience, no seniority, nothing else.
6. A bullet names no tool, acronym or proper name that its cited sources and your known skills
   don't contain (so a redraft can't slip in a new technology). See writing.added_terms.
"""
from __future__ import annotations

import re
from typing import Any

from . import profile as prof
from .render import strip_bold as prof_strip_bold
from .writing import added_terms

IN_PROGRESS_VERBS = ("Building", "Designing", "Developing", "Implementing", "Prototyping", "Planning")
RESULT_WORDS = re.compile(
    r"\b(reduced|improved|increased|achieved|served|saved|boosted|cut|grew|delivered|launched|shipped|deployed to)\b",
    re.I,
)
NUMBER = re.compile(r"\d[\d,.]*\s*(?:%|x\b|k\b|m\b|ms\b|s\b)?", re.I)
# A claimed metric: "40%", "3x", "10k", "500+", "200 ms", "1,000 users", or any 2+ digit number.
METRIC = re.compile(r"(?<![A-Za-z])(\d+(\.\d+)?\s*(%|x\b|k\b|\+|ms\b)|\d[\d,]{1,})", re.I)
MAX_SKILLS_PER_CATEGORY = 6
MAX_SKILLS = {"concepts": 10}  # concepts are short words; other categories keep 6
MAX_PROJECTS = 3
SECTION_PREFIX = {"experience": "exp", "projects": "proj", "activities": "act"}


def _numbers(text: str) -> set[str]:
    return {re.sub(r"[,\s]", "", n.group(0)).lower() for n in NUMBER.finditer(text)}


HEADLINE_JOINERS = {"|", "·", "-", "&", "and", "/", ","}


def headline_problems(headline: str, job_title: str, known: set[str]) -> list[str]:
    if not headline.strip():
        return []
    title_words = {w.lower() for w in re.findall(r"[\w+#./-]+", job_title)}
    # "Software Engineer-Engine-New Grad": each hyphenated piece is a title word too
    title_words |= {p for w in list(title_words) for p in w.split("-") if p}
    parts = [p.strip() for p in re.split(r"\s*[|·]\s*", headline) if p.strip()]
    bad = []
    for i, part in enumerate(parts):
        if part.lower() in known:
            continue
        words = re.findall(r"[\w+#./-]+", part)
        def in_title(w: str) -> bool:  # "Intern" for a title that says "Internships"
            w = w.lower()
            return w in title_words or w in HEADLINE_JOINERS or (
                len(w) >= 4 and any(t.startswith(w) for t in title_words))
        extra = [w for w in words if not in_title(w)]
        if extra:
            bad.append(part)
    if re.search(r"\d+\+?\s*(years?|yrs?)", headline, re.I) or bad:
        return [f"headline may only be the posting's job title plus skills you know; fix: {', '.join(bad) or headline}"]
    return []


def verify(cv: dict[str, Any], profile: dict[str, Any], job_title: str = "") -> list[str]:
    problems: list[str] = []
    idx = prof.source_index(profile)
    known = prof.known_skills(profile)

    for eid in cv.get("education_ids", []):
        if f"edu:{eid}" not in idx:
            problems.append(f"education '{eid}' is not in your profile")

    if len(cv.get("projects", [])) > MAX_PROJECTS:
        problems.append(f"{len(cv['projects'])} projects selected; use at most {MAX_PROJECTS}")

    for section, prefix in SECTION_PREFIX.items():
        for entry in cv.get(section, []):
            key = f"{prefix}:{entry.get('id')}"
            item = idx.get(key)
            if item is None:
                problems.append(f"{section} entry '{entry.get('id')}' is not in your profile")
                continue
            unbuilt = section == "projects" and item.get("status") != "built"
            for b in entry.get("bullets", []):
                text = prof_strip_bold(b.get("text", ""))
                srcs = b.get("sources") or []
                short = text[:60]
                if not srcs:
                    problems.append(f"bullet has no source: '{short}'")
                    continue
                missing = [s for s in srcs if s not in idx]
                if missing:
                    problems.append(f"bullet cites unknown source {missing}: '{short}'")
                    continue
                if key not in srcs:
                    problems.append(f"bullet under {key} does not cite {key}: '{short}'")
                src_text = " ".join(prof.item_text(idx[s]) for s in srcs)
                extra = _numbers(text) - _numbers(src_text)
                if extra and not unbuilt:
                    problems.append(f"numbers {sorted(extra)} are not in your profile: '{short}'")
                new_terms = added_terms(text, src_text, known)
                if new_terms:
                    problems.append(f"names {new_terms}, which the cited sources and your skills don't mention: '{short}'")
                if unbuilt:
                    if not text.startswith(IN_PROGRESS_VERBS):
                        problems.append(
                            f"project '{item['name']}' is not built yet; bullet must start with one of "
                            f"{', '.join(IN_PROGRESS_VERBS)}: '{short}'")
                    if METRIC.search(text) or RESULT_WORDS.search(text):
                        problems.append(
                            f"project '{item['name']}' is not built yet; bullet claims results/numbers: '{short}'")

    problems += headline_problems(cv.get("headline") or "", job_title, known)

    home = {s.lower(): c for c in prof.SKILL_CATEGORIES for s in profile["skills"]["known"].get(c) or []}
    for cat, items in (cv.get("skills") or {}).items():
        limit = MAX_SKILLS.get(cat, MAX_SKILLS_PER_CATEGORY)
        if len(items) > limit:
            problems.append(f"{len(items)} {cat} listed; keep the {limit} most relevant to this job")
        for s in items:
            if s.lower() not in known:
                problems.append(f"skill '{s}' ({cat}) is not one you know yet; it belongs in the learning plan")
            elif home.get(s.lower(), cat) != cat:
                problems.append(f"skill '{s}' is listed under {cat}; it belongs under {home[s.lower()]}")
    return problems

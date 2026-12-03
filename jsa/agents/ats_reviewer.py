"""ATS reviewer: runs after the CV writer and raises the code-only ATS score toward a target (85).

Two steps, both gated by verify.py (a change that fails the honesty check is thrown away):
1. Code fixes, no AI: put the cleaned job title in the headline, and put posting keywords you
   already know on the Skills line (replacing skills the posting doesn't ask for).
2. Review rounds (Sonnet): the reviewer gets the CV, the posting keywords still missing that your
   profile supports ("injectable"), and the text of each profile entry. It rewrites bullets to use
   those exact words where the cited sources back them. A round is kept only if it passes
   verify.py and raises the score.

It stops at the target, when no injectable keyword is left, or after `max_rounds`. Keywords that
aren't in your profile are never added; if they cap the score below the target, ats_review.md says
so and lists them as a learning plan.
"""
from __future__ import annotations

import copy
import json
from typing import Any

from .. import ats_score, config, llm, render, schemas, verify, writing
from .. import profile as prof

REVIEWER = llm.AgentSpec(name="ats_reviewer", system=llm.load_prompt("ats_reviewer"),
                         schema=schemas.ATS_REVIEW, max_turns=2)
CATEGORIES = ("languages", "frameworks", "tools", "concepts")


def score_cv(cv: dict[str, Any], profile: dict[str, Any], job: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    md = render.render_md(render.build_context(cv, profile, job))
    return ats_score.compute(md, req, profile, job)


def best_possible(r: dict[str, Any]) -> int:
    """Keyword-match ceiling if every injectable keyword made it onto the CV."""
    total = len(r["matched"]) + len(r["injectable"]) + len(r["non_injectable"])
    return round(100 * (len(r["matched"]) + len(r["injectable"])) / total) if total else 100


def _profile_spelling(profile: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """lower-case skill -> (category, spelling in your profile)."""
    out: dict[str, tuple[str, str]] = {}
    for cat in CATEGORIES:
        for s in profile["skills"]["known"].get(cat) or []:
            out.setdefault(s.lower(), (cat, s))
    return out


def code_fixes(cv: dict[str, Any], r: dict[str, Any], profile: dict[str, Any], job: dict[str, Any],
               req: dict[str, Any]) -> dict[str, Any]:
    """Headline with the exact job title; known posting keywords on the Skills line. No AI."""
    cv = copy.deepcopy(cv)
    known = prof.known_skills(profile)
    # Headline: cleaned job title, then the skills already there that you know.
    if (r["sub_scores"].get("title_match") or 0) < 100:
        title = ats_score.clean_title(job["title"])
        old = [p.strip() for p in (cv.get("headline") or "").replace("·", "|").split("|")]
        keep = [p for p in old if p and p.lower() in known][:3]
        cv["headline"] = " | ".join([title, *keep])
    # Skills line: add injectable keywords that are skills you listed.
    wanted = {k.lower() for k in ats_score.jd_keywords(req)}
    spelled = _profile_spelling(profile)
    skills = cv.setdefault("skills", {c: [] for c in CATEGORIES})
    for k in r["injectable"]:
        if k.lower() in spelled:
            cat, name = spelled[k.lower()]
        elif k.lower() in known:  # known under another spelling ("OOP"): use the posting's
            sib = [s for g in prof.ALIASES if k.lower() in g for s in g if s in spelled]
            cat, name = (spelled[sib[0]][0] if sib else "concepts"), k
        else:
            continue
        items = skills.setdefault(cat, [])
        if any(s.lower() == k.lower() for s in items):
            continue
        if len(items) >= verify.MAX_SKILLS.get(cat, verify.MAX_SKILLS_PER_CATEGORY):
            spare = [s for s in items if s.lower() not in wanted]
            if not spare:
                continue
            items.remove(spare[-1])
        items.append(name)
    return cv


def place_skills(cv: dict[str, Any], profile: dict[str, Any], req: dict[str, Any]) -> dict[str, Any]:
    """Move each skill to its category in your profile, then trim to the limits (posting keywords first)."""
    cv = copy.deepcopy(cv)
    spelled = _profile_spelling(profile)
    wanted = {k.lower() for k in ats_score.jd_keywords(req)}
    placed: dict[str, list[str]] = {c: [] for c in CATEGORIES}
    for cat in CATEGORIES:
        for s in (cv.get("skills") or {}).get(cat) or []:
            home = spelled.get(s.lower(), (cat, s))[0]
            if s.lower() not in {x.lower() for x in placed[home]}:
                placed[home].append(s)
    for cat, items in placed.items():
        limit = verify.MAX_SKILLS.get(cat, verify.MAX_SKILLS_PER_CATEGORY)
        items.sort(key=lambda s: s.lower() not in wanted)  # stable: posting keywords first
        placed[cat] = items[:limit]
    cv["skills"] = placed
    return cv


def _entries_text(cv: dict[str, Any], profile: dict[str, Any]) -> str:
    idx = prof.source_index(profile)
    keys = {s for sec in ("experience", "projects", "activities") for e in cv.get(sec) or []
            for b in e.get("bullets") or [] for s in b.get("sources") or []}
    return "\n".join(f"- {k} (status: {idx[k].get('status', 'n/a')}): {prof.item_text(idx[k])}"
                     for k in sorted(keys) if k in idx)


def review_prompt(cv: dict[str, Any], r: dict[str, Any], profile: dict[str, Any], job: dict[str, Any],
                  problems: list[str]) -> str:
    known = sorted(prof.known_skills(profile))
    part = {k: cv.get(k) for k in ("headline", "experience", "projects", "activities", "skills")}
    prompt = (f"Job: {job['title']} @ {job['company']}\n\n"
              f"ATS score now: {r['score']}/100 (target {config.ATS_TARGET}). Sub-scores: {json.dumps(r['sub_scores'])}\n"
              f"Posting keywords already on the CV: {', '.join(r['matched'])}\n"
              f"Posting keywords to add (your profile supports them): {', '.join(r['injectable'])}\n"
              f"Posting keywords NOT in the profile (never add these): {', '.join(r['non_injectable'])}\n\n"
              f"Skills the candidate knows: {', '.join(known)}\n\n"
              f"Profile entries the bullets cite (the only facts you may use):\n{_entries_text(cv, profile)}\n\n"
              f"Current CV sections (JSON):\n{json.dumps(part, indent=1, ensure_ascii=False)}")
    if problems:
        prompt += "\n\nYour previous revision was rejected. Fix these problems:\n- " + "\n- ".join(problems)
    return prompt + "\n\nReturn the revised sections."


def to_markdown(log: list[str], r: dict[str, Any], target: int) -> str:
    lines = [f"# ATS review: {r['score']}/100 (target {target})", ""] + [f"- {x}" for x in log]
    if r["score"] < target:
        lines += ["", f"Best honest keyword match with your profile: {best_possible(r)}%.",
                  "Missing keywords that aren't in your profile (learn them, then `jsa skill add`): "
                  + (", ".join(r["non_injectable"]) or "none")]
    return "\n".join(lines) + "\n"


def improve(job: dict[str, Any], cv: dict[str, Any], profile: dict[str, Any], req: dict[str, Any],
            target: int | None = None, max_rounds: int = 3) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Return (cv, ats result, log). Only honest, verified changes that raise the score are kept."""
    target = config.ATS_TARGET if target is None else target
    r = score_cv(cv, profile, job, req)
    log = [f"Writer draft: {r['score']}/100"]
    if r["score"] >= target:
        return cv, r, log

    fixed = code_fixes(cv, r, profile, job, req)
    if not verify.verify(fixed, profile, job["title"]):
        r2 = score_cv(fixed, profile, job, req)
        if r2["score"] > r["score"]:
            cv, r = fixed, r2
            log.append(f"Code fixes (headline, Skills line): {r['score']}/100")

    problems: list[str] = []
    jd = ats_score.jd_keywords(req)
    for i in range(1, max_rounds + 1):
        if r["score"] >= target or not r["injectable"]:
            break
        res = llm.run_agent(REVIEWER, review_prompt(cv, r, profile, job, problems))
        cand = copy.deepcopy(cv)
        for k in ("headline", "experience", "projects", "activities", "skills"):
            if k in res:
                cand[k] = res[k]
        cand = place_skills(cand, profile, req)
        problems = verify.verify(cand, profile, job["title"])
        problems += writing.hard_problems(writing.check(cand, jd))
        if problems:
            log.append(f"Review {i}: rejected ({len(problems)} honesty/style problems)")
            continue
        r2 = score_cv(cand, profile, job, req)
        if r2["score"] > r["score"]:
            cv, r = cand, r2
            log.append(f"Review {i}: {r['score']}/100")
        else:
            log.append(f"Review {i}: no gain ({r2['score']}/100), kept the previous version")
            problems = [f"that revision scored {r2['score']}, not higher than {r['score']}; "
                        f"use more of the keywords to add: {', '.join(r['injectable'])}"]
    if r["score"] < target:
        log.append(f"Stopped below target: {len(r['injectable'])} injectable keyword(s) left, "
                   f"{len(r['non_injectable'])} not in your profile")
    return cv, r, log

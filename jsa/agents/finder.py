"""Finder: discovers postings on official ATS boards, then screens each one for level, fit and sponsorship."""
from __future__ import annotations

from typing import Any

import yaml

from .. import config, db, llm, schemas
from .. import profile as prof
from ..sources import ats, careers, h1b, sponsorship
from . import posting_block, write_json

SPEC = llm.AgentSpec(name="finder", system=llm.load_prompt("finder"), schema=schemas.FINDER, max_turns=2)
MIN_FIT = 25


def load_companies() -> list[dict[str, Any]]:
    data = yaml.safe_load(config.boards_path().read_text(encoding="utf-8")) or {}
    companies = data.get("companies", [])
    ranked = []
    for c in companies:
        c = dict(c)
        c["h1b_approvals"] = h1b.approvals_for(c["name"], c.get("aliases"))
        ranked.append(c)
    # With imported H-1B data, search the biggest sponsors first and skip companies with none.
    if any(c["h1b_approvals"] is not None for c in ranked):
        ranked = [c for c in ranked if c["h1b_approvals"]]
        ranked.sort(key=lambda c: c["h1b_approvals"], reverse=True)
    return ranked


def load_career_sites() -> list[dict[str, Any]]:
    data = yaml.safe_load(config.boards_path().read_text(encoding="utf-8")) or {}
    return [dict(s) for s in data.get("career_sites", []) or []]


def discover(n_companies: int | None = None, limit_per_company: int = 5, dry_run: bool = False,
             only: list[str] | None = None, career_sites: bool = True) -> dict[str, Any]:
    companies = load_companies()
    sites = load_career_sites() if career_sites else []
    if only:
        wanted = {o.lower() for o in only}
        companies = [c for c in companies if c["name"].lower() in wanted or c["slug"] in wanted]
        sites = [s for s in sites if s["name"].lower() in wanted]
    if n_companies:
        companies = companies[:n_companies]
    try:
        prefs = prof.load().get("job_preferences") or {}
    except prof.ProfileMissing:
        prefs = {}
    interns = bool(prefs.get("include_internships"))
    postings, errors = ats.search(companies, limit_per_company, interns)
    if sites:  # companies' own career sites (Amazon, Workday companies, ...)
        more, more_errors = careers.search(sites, interns, limit_per_company)
        postings += more
        errors += more_errors
    kept, dropped, added = [], [], []
    for p in postings:
        label, evidence = sponsorship.classify(p["description"])
        p["sponsorship"] = label
        if label == sponsorship.NO_SPONSORSHIP:
            dropped.append({**p, "evidence": evidence})
            continue
        kept.append(p)
        if not dry_run:
            jid, created = db.add_job(p)
            if created:
                added.append(jid)
    return {"companies": [c["name"] for c in companies] + [s["name"] for s in sites], "kept": kept, "dropped": dropped,
            "added": added, "errors": errors}


def screen(job_id: str) -> str:
    """found -> screened (or dropped). Returns the new status."""
    job = db.get_job(job_id)
    out_dir = db.job_dir(job["id"])
    write_json(out_dir / "posting.json", {k: job[k] for k in
                                          ("company", "title", "location", "url", "source", "description")})
    label, evidence = sponsorship.classify(job["description"] or "")
    if label == sponsorship.NO_SPONSORSHIP:
        db.update_job(job["id"], sponsorship=label, notes=f"No sponsorship: {evidence}")
        db.advance(job["id"], db.DROPPED, "finder", f"posting says no sponsorship: {evidence}")
        return db.DROPPED

    profile = prof.load()
    prompt = (f"Candidate profile (YAML):\n{prof.summary_for_prompt(profile)}\n\n"
              f"Keyword pre-check for sponsorship wording: {label}"
              + (f' (matched: "{evidence}")' if evidence else " (no sponsorship wording found)")
              + f"\n\n{posting_block(job)}")
    res = llm.run_agent(SPEC, prompt)
    write_json(out_dir / "screen.json", res)
    final_label = label if label == sponsorship.SPONSORS else res["sponsorship"]
    db.update_job(job["id"], sponsorship=final_label, fit_score=res["fit_score"],
                  notes="; ".join(res.get("reasons", [])))
    if final_label == sponsorship.NO_SPONSORSHIP:
        db.advance(job["id"], db.DROPPED, "finder", f"no sponsorship: {res.get('sponsorship_evidence')}")
        return db.DROPPED
    if not res["level_ok"] or res["fit_score"] < MIN_FIT:
        db.advance(job["id"], db.DROPPED, "finder",
                   f"level_ok={res['level_ok']} fit={res['fit_score']}: {'; '.join(res.get('reasons', []))}")
        return db.DROPPED
    db.advance(job["id"], db.SCREENED, "finder", f"fit={res['fit_score']} sponsorship={final_label}")
    return db.SCREENED

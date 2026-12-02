"""Code-only checks on a finished CV (no LLM): ATS keyword score, PDF parse check, writing check.

Writes into jobs/<id>/: ats_score.md, ats_check.md, writing.md and quality.json.
"""
from __future__ import annotations

import json
from typing import Any

from . import ats_check, ats_score, db, writing
from . import profile as prof
from .agents import read_json, write_json


def run(job_id: str, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    job = db.get_job(job_id)
    out = db.job_dir(job["id"])
    profile = profile or prof.load()
    cv_md = (out / "cv.md").read_text(encoding="utf-8")
    cv = read_json(out / "cv.json")
    req = read_json(out / "requirements.json") if (out / "requirements.json").exists() else {}
    kws = ats_score.jd_keywords(req)

    score = ats_score.compute(cv_md, req, profile, job)
    (out / "ats_score.md").write_text(ats_score.to_markdown(job, score), encoding="utf-8")

    findings = writing.check(cv, kws)
    wscore = writing.score(cv, findings)
    (out / "writing.md").write_text(writing.to_markdown(findings, wscore), encoding="utf-8")

    parse = None
    if (out / "cv.pdf").exists():
        parse = ats_check.run(out / "cv.pdf", cv_md)
        (out / "ats_check.md").write_text(ats_check.to_markdown(parse), encoding="utf-8")

    result = {"ats_score": score, "writing": {"score": wscore, "findings": findings},
              "parse": None if parse is None else {k: parse[k] for k in ("score", "pages", "checks", "roundtrip")}}
    write_json(out / "quality.json", result)
    return result


def summary(r: dict[str, Any]) -> str:
    parse = r["parse"]["score"] if r["parse"] else "n/a"
    return (f"ATS keywords {r['ats_score']['score']}/100 · PDF parse {parse}/100 · "
            f"writing {r['writing']['score']}/100")


def feedback(r: dict[str, Any]) -> list[str]:
    """Fixes for the CV writer from the code checks (only ones it can make honestly)."""
    out = []
    if r["ats_score"]["injectable"]:
        out.append("These posting keywords are in the profile but not on the CV; work them in where the "
                   "profile supports them: " + ", ".join(r["ats_score"]["injectable"]))
    out += writing.hard_problems(r["writing"]["findings"])
    soft = [f"{f['detail']}: '{f['text'][:50]}'" for f in r["writing"]["findings"] if f["severity"] == "soft"]
    if soft:
        out.append("Writing polish: " + "; ".join(soft[:6]))
    return out


def load(job_id: str) -> dict[str, Any] | None:
    p = db.job_dir(db.get_job(job_id)["id"]) / "quality.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

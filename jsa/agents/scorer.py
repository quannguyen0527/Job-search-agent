"""Scorer: grades a finished CV against its posting (0-100), so you can see how well it matches."""
from __future__ import annotations

from typing import Any

from .. import db, llm, schemas
from . import posting_block, write_json

SPEC = llm.AgentSpec(name="scorer", system=llm.load_prompt("scorer"), schema=schemas.SCORE, max_turns=2)


def to_markdown(job: dict[str, Any], r: dict[str, Any]) -> str:
    icon = {"full": "✅", "partial": "🟡", "none": "❌"}
    lines = [f"# Match score: {r['score']}/100 ({job['title']} @ {job['company']})", "",
             f"_Adjustment: {r['adjustment_reason']}_", "", "| Requirement | Weight | Met | Evidence on CV |",
             "|---|---|---|---|"]
    for q in r["requirements"]:
        lines.append(f"| {q['requirement']} | {q['weight']} | {icon.get(q['met'], q['met'])} | {q['evidence']} |")
    lines += ["", "## Top fixes"]
    lines += [f"{i}. {f['fix']} {'(wording, fixable now)' if f['fixable_now'] else '(needs new experience)'}"
              for i, f in enumerate(r["top_fixes"], 1)]
    return "\n".join(lines) + "\n"


def run(job_id: str) -> dict[str, Any]:
    job = db.get_job(job_id)
    out = db.job_dir(job["id"])
    cv_md = (out / "cv.md").read_text(encoding="utf-8")
    res = llm.run_agent(SPEC, f"{posting_block(job)}\n\nCandidate CV:\n{cv_md}")
    write_json(out / "score.json", res)
    (out / "score.md").write_text(to_markdown(job, res), encoding="utf-8")
    db.update_job(job["id"], fit_score=res["score"])
    return res

"""Researcher: company + role research with web search, and structured job requirements."""
from __future__ import annotations

from typing import Any

from .. import db, llm, schemas
from . import posting_block, write_json

SPEC = llm.AgentSpec(name="researcher", system=llm.load_prompt("researcher"), schema=schemas.RESEARCHER,
                     tools=llm.READ_ONLY_WEB_TOOLS, max_turns=16)


def to_markdown(job: dict[str, Any], r: dict[str, Any]) -> str:
    req = r["requirements"]
    lines = [f"# {job['company']}: {job['title']}", "", "## Company", r["company_overview"], ""]
    if r["products"]:
        lines += ["**Products:** " + ", ".join(r["products"]), ""]
    if r["tech_stack"]:
        lines += ["**Tech stack:** " + ", ".join(r["tech_stack"]), ""]
    lines += ["## Engineering culture", r["engineering_culture"], "", "## Recent news"]
    lines += [f"- {n['date']}: {n['headline']} ({n['url']})" for n in r["recent_news"]] or ["- none found"]
    lines += ["", "## Interview process", r["interview_process"], "",
              "## Sponsorship", r["sponsorship_notes"], "",
              f"## Role requirements (level: {req['level']})", "**Must have**"]
    lines += [f"- {x}" for x in req["must_have"]]
    lines += ["", "**Nice to have**"] + [f"- {x}" for x in req["nice_to_have"]]
    lines += ["", "**Responsibilities**"] + [f"- {x}" for x in req["responsibilities"]]
    lines += ["", "**ATS keywords:** " + ", ".join(req["keywords"]), "", "## Sources"]
    lines += [f"- {u}" for u in r["sources"]] or ["- none"]
    return "\n".join(lines) + "\n"


def run(job_id: str) -> str:
    job = db.get_job(job_id)
    out = db.job_dir(job["id"])
    res = llm.run_agent(SPEC, f"Research this company and role.\n\n{posting_block(job)}")
    write_json(out / "research.json", res)
    write_json(out / "requirements.json", res["requirements"])
    (out / "research.md").write_text(to_markdown(job, res), encoding="utf-8")
    db.advance(job["id"], db.RESEARCHED, "researcher", "research.md written; waiting for your approval")
    return db.RESEARCHED

"""Applier: assembles the application packet and tracks it. It cannot submit or send anything.

The agent has no tools at all (tools=[]): no browser, no email, no file writes, no shell.
Python code here only copies files into jobs/<id>/application/. Moving a job to
`submit_approved` or `applied` is reserved for you (db.advance rejects any agent).
"""
from __future__ import annotations

import shutil
from typing import Any

from .. import db, llm, schemas
from .. import profile as prof
from . import read_json, write_json

SPEC = llm.AgentSpec(name="applier", system=llm.load_prompt("applier"), schema=schemas.APPLIER, max_turns=2)
COMMON_QUESTIONS = [
    "Why do you want to work at {company}?",
    "Tell us about a project you're proud of.",
    "Are you legally authorized to work in the United States? Will you now or in the future require visa sponsorship?",
    "Anything else you'd like us to know?",
]


def packet_readme(job: dict[str, Any], res: dict[str, Any], has_pdf: bool) -> str:
    lines = [f"# Application packet: {job['title']} @ {job['company']}", "",
             "**Nothing has been submitted or sent.** You review this and submit it yourself.", "",
             f"- Apply here: {job.get('url') or '(no URL on file)'}",
             f"- Resume: {'cv.pdf' if has_pdf else 'cv.tex (compile it in Overleaf or with tectonic)'} · cv.md",
             "- Cover letter: cover_letter.md", "", "## Before you submit"]
    lines += [f"- [ ] {c}" for c in res["checklist"]]
    lines += ["", "## Draft answers to common questions"]
    for qa in res["form_answers"]:
        lines += [f"**{qa['question']}**", "", qa["answer"], ""]
    fu = res["follow_up_email"]
    lines += ["## Follow-up email draft (send it yourself ~10 days after applying)", "",
              f"Subject: {fu['subject']}", "", fu["body"], "", "## After you submit", "",
              f"    jsa mark {job['id']} applied", ""]
    return "\n".join(lines)


def run(job_id: str) -> str:
    job = db.get_job(job_id)
    out = db.job_dir(job["id"])
    app_dir = out / "application"
    app_dir.mkdir(exist_ok=True)
    for name in ("cv.pdf", "cv.tex", "cv.md", "cover_letter.md"):
        if (out / name).exists():
            shutil.copy2(out / name, app_dir / name)

    profile = prof.load()
    cv_md = (out / "cv.md").read_text(encoding="utf-8")
    questions = [q.format(company=job["company"]) for q in COMMON_QUESTIONS]
    prompt = (f"work_authorization: {profile.get('work_authorization') or '(missing)'}\n\n"
              f"Job: {job['title']} at {job['company']}\n\nFinal CV:\n{cv_md}\n\n"
              f"Cover letter:\n{(out / 'cover_letter.md').read_text(encoding='utf-8')}\n\n"
              f"Questions to answer:\n- " + "\n- ".join(questions))
    res = llm.run_agent(SPEC, prompt)
    write_json(app_dir / "drafts.json", res)
    (app_dir / "README.md").write_text(packet_readme(job, res, (app_dir / "cv.pdf").exists()), encoding="utf-8")
    db.advance(job["id"], db.READY, "applier", "packet ready; waiting for your review")
    return db.READY

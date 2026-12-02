"""Company replies -> interview prep.

`jsa` itself can't read Gmail (your Gmail is connected to Claude, not to this program). Two ways in:
- You: `jsa reply <job> --file email.txt` (or `--note "recruiter call Friday"`).
- Claude, using your Gmail connector read-only: `jsa applied-companies` lists what to look for, and
  for each real reply Claude runs `jsa reply <job> --file <saved email> --by inbox`.

Only a real human/next-step reply counts: interview invite, recruiter call, online assessment,
"next steps". Automatic "we received your application" and rejections don't trigger prep.
"""
from __future__ import annotations

import re
from typing import Any

from . import db

WAITING = {db.SUBMIT_APPROVED, db.APPLIED}

AUTO_ACK = re.compile(r"(we('ve| have)? received your application|thank you for (applying|your application)|"
                      r"application (has been )?received|this is an automated)", re.I)
REJECTION = re.compile(r"(not (to )?move forward|decided to (pursue|move forward with) other|"
                       r"will not be moving forward|position has been filled|unfortunately)", re.I)
NEXT_STEP = re.compile(r"(interview|phone screen|recruiter (call|chat|screen)|schedule (a|some) time|"
                       r"online assessment|coding (challenge|assessment)|hackerrank|codesignal|codility|"
                       r"next steps?|availability|calendly|goodtime|onsite|virtual onsite)", re.I)


def classify(text: str) -> str:
    """'next_step', 'rejection', 'auto_ack' or 'other'. A next step wins over boilerplate."""
    if NEXT_STEP.search(text) and not REJECTION.search(text):
        return "next_step"
    if REJECTION.search(text):
        return "rejection"
    if AUTO_ACK.search(text):
        return "auto_ack"
    return "other"


def waiting_jobs() -> list[dict[str, Any]]:
    return [j for j in db.list_jobs() if j["status"] in WAITING]


def record_reply(job_id: str, text: str, actor: str = "user", force: bool = False) -> str:
    """Save the reply and, if it's a real next step, move the job to interviewing.

    Returns the classification. Rejections are noted (you close the job); auto-acks change nothing.
    """
    job = db.get_job(job_id)
    kind = "next_step" if force else classify(text)
    out = db.job_dir(job["id"])
    with (out / "replies.md").open("a", encoding="utf-8") as f:
        f.write(f"\n---\n## {db.now()}  ({kind}, via {actor})\n\n{text.strip()}\n")
    if kind == "next_step":
        (out / "reply.md").write_text(text.strip() + "\n", encoding="utf-8")
        db.advance(job["id"], db.INTERVIEWING, actor, "company replied with a next step")
    elif kind == "rejection":   # recorded only; you close it yourself with `jsa mark <job> closed`
        db.update_job(job["id"], notes=f"Company reply looks like a rejection ({db.now()[:10]}); see replies.md")
    return kind

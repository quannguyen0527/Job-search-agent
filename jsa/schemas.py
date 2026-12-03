"""JSON schemas for each agent's structured output."""
from __future__ import annotations


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props),
            "additionalProperties": False}


STR = {"type": "string"}
STRS = {"type": "array", "items": STR}
BULLET = _obj({"text": STR, "sources": STRS})
ENTRY = _obj({"id": STR, "bullets": {"type": "array", "items": BULLET}})

FINDER = _obj({
    "level_ok": {"type": "boolean"},
    "sponsorship": {"type": "string", "enum": ["sponsors", "no_sponsorship", "unclear"]},
    "sponsorship_evidence": STR,
    "fit_score": {"type": "integer"},
    "reasons": STRS,
})

RESEARCHER = _obj({
    "company_overview": STR,
    "products": STRS,
    "tech_stack": STRS,
    "engineering_culture": STR,
    "recent_news": {"type": "array", "items": _obj({"headline": STR, "date": STR, "url": STR})},
    "interview_process": STR,
    "sponsorship_notes": STR,
    "requirements": _obj({
        "level": STR, "must_have": STRS, "nice_to_have": STRS,
        "responsibilities": STRS, "keywords": STRS,
    }),
    "sources": STRS,
})

PLANNER = _obj({
    "projects": {"type": "array", "items": _obj({
        "slug": STR, "name": STR, "pitch": STR, "why_it_matches": STR, "tech": STRS,
        "scope": STR, "milestones": STRS, "stretch_goals": STRS,
        "resume_bullets_when_built": STRS,
    })},
})

CV = _obj({
    "education_ids": STRS,
    "experience": {"type": "array", "items": ENTRY},
    "projects": {"type": "array", "items": ENTRY},
    "activities": {"type": "array", "items": ENTRY},
    "headline": STR,
    "skills": _obj({"languages": STRS, "frameworks": STRS, "tools": STRS, "concepts": STRS}),
    "cover_letter": STR,
    "learning_plan": {"type": "array", "items": _obj({
        "skill": STR, "why": STR, "how": STR, "est_hours": {"type": "integer"}})},
    "keyword_coverage": _obj({"matched": STRS, "missing": STRS}),
})

ATS_REVIEW = _obj({
    "headline": STR,
    "experience": {"type": "array", "items": ENTRY},
    "projects": {"type": "array", "items": ENTRY},
    "activities": {"type": "array", "items": ENTRY},
    "skills": _obj({"languages": STRS, "frameworks": STRS, "tools": STRS, "concepts": STRS}),
    "changes": STRS,
})

INTERVIEW = _obj({
    "coding": {"type": "array", "items": _obj({"topic": STR, "why": STR, "practice": STRS})},
    "system_design": _obj({"prompt": STR, "approach": STRS, "follow_ups": STRS, "note": STR}),
    "behavioral": {"type": "array", "items": _obj({
        "question": STR, "story_id": {"type": ["string", "null"]}, "talking_points": STRS})},
    "questions_to_ask": STRS,
    "schedule": {"type": "array", "items": _obj({"day": {"type": "integer"}, "focus": STR})},
})

SCORE = _obj({
    "score": {"type": "integer"},
    "adjustment_reason": STR,
    "requirements": {"type": "array", "items": _obj({
        "requirement": STR, "weight": {"type": "integer"},
        "met": {"type": "string", "enum": ["full", "partial", "none"]}, "evidence": STR})},
    "top_fixes": {"type": "array", "items": _obj({"fix": STR, "fixable_now": {"type": "boolean"}})},
})

APPLIER = _obj({
    "form_answers": {"type": "array", "items": _obj({"question": STR, "answer": STR})},
    "follow_up_email": _obj({"subject": STR, "body": STR}),
    "checklist": STRS,
})

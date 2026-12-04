"""Writing-quality rules and the rewrite fact check. No LLM.

check(cv, jd_keywords) -> findings for every bullet:
  hard: weak opener ("Responsible for", "Helped", "Worked on"...), em dash
  soft: AI-sounding words ("Spearheaded", "Leveraged", "cutting-edge"...), first person,
        bullet over 35 words, 3+ bullets in one entry starting with the same verb
A posting keyword is never flagged as an AI phrase (if the job says "scalable", you may say it).

added_terms(bullet, source_text, known) -> tools/acronyms/names the bullet mentions that neither
its cited profile entries nor your known skills contain. verify.py uses it so a redraft can't
slip in a new technology.

Rules and the fact-token idea are adapted from Resume-Matcher `services/writing_quality.py`
(https://github.com/srbhr/Resume-Matcher, Apache License 2.0).
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Iterator

from .render import strip_bold

WEAK_OPENERS = ("responsible for", "helped with", "helped to", "helped", "assisted with", "assisted in",
                "assisted", "involved in", "participated in", "worked on", "tasked with", "duties included",
                "in charge of")
_WEAK_RE = re.compile(r"^\W*(?:" + "|".join(re.escape(o) for o in WEAK_OPENERS) + r")\b", re.I)
EM_DASH_RE = re.compile(r"—|(?<![\w-])-{2,3}(?![\w-])")
_FIRST_PERSON_RE = re.compile(r"\bI\b|\b(?i:me|my|mine|myself)\b")
AI_PHRASES = (
    "spearheaded", "orchestrated", "championed", "synergized", "leveraged", "revolutionized", "pioneered",
    "catalyzed", "operationalized", "architected", "envisioned", "effectuated", "endeavored", "facilitated",
    "utilized", "synergy", "synergies", "paradigm", "best-in-class", "world-class", "cutting-edge",
    "bleeding-edge", "game-changer", "game-changing", "disruptive", "holistic", "robust", "actionable",
    "impactful", "proactive", "proactively", "deliverables", "bandwidth", "deep dive", "move the needle",
    "low-hanging fruit", "value-add", "in order to", "for the purpose of", "on a daily basis",
    "on a regular basis", "in a timely manner", "due to the fact that", "seamless", "seamlessly",
)
LONG_BULLET_WORDS = 35
REPEATED_OPENER_LIMIT = 3
HARD, SOFT = 40, 10
SECTIONS = ("experience", "projects", "activities")


def bullets(cv: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """(path, plain text) for every bullet, e.g. ('projects/raft-kv/2', 'Built ...')."""
    for section in SECTIONS:
        for entry in cv.get(section) or []:
            for i, b in enumerate(entry.get("bullets") or [], 1):
                yield f"{section}/{entry.get('id')}/{i}", strip_bold(b.get("text", ""))


def _has(phrase: str, text: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(phrase)}(?![\w-])", text, re.I) is not None


def check(cv: dict[str, Any], jd_keywords: Iterable[str] = ()) -> list[dict[str, str]]:
    allowed = {k.lower() for k in jd_keywords}
    phrases = [p for p in AI_PHRASES if p not in allowed]
    findings: list[dict[str, str]] = []
    openers: dict[str, dict[str, list[str]]] = {}

    def add(path: str, rule: str, severity: str, text: str, detail: str = "") -> None:
        findings.append({"path": path, "rule": rule, "severity": severity, "text": text[:90], "detail": detail})

    for path, text in bullets(cv):
        m = _WEAK_RE.search(text)
        if m:
            add(path, "weak_opener", "hard", text, f'starts with "{m.group(0).strip()}"; start with what you did')
        if EM_DASH_RE.search(text):
            add(path, "em_dash", "hard", text, "uses an em dash; use a comma or a new sentence")
        if _FIRST_PERSON_RE.search(text):
            add(path, "first_person", "soft", text, "uses I/my")
        hits = [p for p in phrases if _has(p, text)]
        if hits:
            add(path, "ai_phrase", "soft", text, "sounds AI-written: " + ", ".join(hits))
        if len(text.split()) > LONG_BULLET_WORDS:
            add(path, "long_bullet", "soft", text, f"{len(text.split())} words; keep under {LONG_BULLET_WORDS}")
        first = re.match(r"\W*([A-Za-z]+)", text)
        if first:
            entry = path.rsplit("/", 1)[0]
            openers.setdefault(entry, {}).setdefault(first.group(1).lower(), []).append(path)
    texts = dict(bullets(cv))
    for by_word in openers.values():
        for word, paths in by_word.items():
            if len(paths) >= REPEATED_OPENER_LIMIT:
                for p in paths[1:]:
                    add(p, "repeated_opener", "soft", texts[p], f'{len(paths)} bullets start with "{word}"')
    return findings


def score(cv: dict[str, Any], findings: list[dict[str, str]]) -> int | None:
    paths = [p for p, _ in bullets(cv)]
    if not paths:
        return None
    pen = dict.fromkeys(paths, 0)
    for f in findings:
        if f["path"] in pen:
            pen[f["path"]] += HARD if f["severity"] == "hard" else SOFT
    return round(sum(max(0, 100 - v) for v in pen.values()) / len(paths))


def hard_problems(findings: list[dict[str, str]]) -> list[str]:
    """Hard findings phrased as fixes for the CV writer's retry prompt."""
    return [f"{f['detail']}: '{f['text'][:60]}'" for f in findings if f["severity"] == "hard"]


def to_markdown(findings: list[dict[str, str]], s: int | None) -> str:
    lines = [f"# Writing check: {s if s is not None else 'n/a'}/100", "",
             "Rules run by code (no AI). Hard problems cost 40 points per bullet, soft ones 10.", ""]
    if not findings:
        lines.append("No problems found.")
    else:
        lines += ["| Bullet | Rule | Level | Detail |", "|---|---|---|---|"]
        lines += [f"| {f['path']} | {f['rule']} | {f['severity']} | {f['detail']} |" for f in findings]
    return "\n".join(lines) + "\n"


# ---- Fact check: no new tools or names in a bullet ----
_WORD_RE = re.compile(r"[^\W_][\w+#./&-]*")
_SENTENCE_START_RE = re.compile(r"(?:^|[.!?;:]\s+|\n)\W*$")
# Common words that are capitalized or upper-case on CVs but name no tool/employer.
NEUTRAL = {"api", "apis", "ui", "ux", "id", "ids", "it", "ok", "us", "u.s", "ci", "cd", "ai", "ml", "os",
           "cs", "ta", "faq", "pr", "prs", "qa", "gpa", "mvp", "rpc", "crud", "json", "http", "https",
           "sql", "nosql", "e2e", "p95", "p99", "24/7", "1:1", "hpc", "cpu", "gpu", "cpus", "gpus", "ram"}


def _is_fact(tok: str, sentence_start: bool) -> bool:
    if len(tok) < 2:
        return False
    tool_like = bool(re.search(r"[\d+#]|\w\.\w", tok))
    acronym = sum(c.isupper() for c in tok) >= 2 and any(c.isalpha() for c in tok)
    capitalized = tok[0].isupper() and not sentence_start
    return tool_like or acronym or capitalized


def fact_tokens(text: str) -> set[str]:
    """Tool-like tokens (C++, Node.js, S3), acronyms (AWS, gRPC) and mid-sentence capitalized names.

    Compounds are split: "Node.js/Express" gives node.js and express; "JWT-secured" gives jwt.
    """
    out: set[str] = set()
    for m in _WORD_RE.finditer(text):
        start = bool(_SENTENCE_START_RE.search(text[: m.start()]))
        for i, part in enumerate(p for p in re.split(r"[/]|-(?=[A-Za-z])", m.group(0).rstrip(".-/,")) if p):
            if _is_fact(part, start and i == 0):
                out.add(part.lower())
    return out


def _words(text: str) -> set[str]:
    out: set[str] = set()
    for m in _WORD_RE.finditer(text):
        w = m.group(0).rstrip(".-/,").lower()
        out.add(w)
        out |= {p for p in re.split(r"[/]|-(?=[a-z])", w) if p}
    return out


def added_terms(bullet: str, source_text: str, known: Iterable[str], extra_ok: Iterable[str] = ()) -> list[str]:
    """Fact tokens in the bullet that its sources and your known skills don't contain."""
    allowed = _words(source_text)
    for term in [*known, *extra_ok]:
        allowed |= _words(term) | {term.lower()}
    def ok(t: str) -> bool:
        singular = t[:-1] if t.endswith("s") else t  # "RPCs", "APIs", "LLMs"
        return (t in allowed or t in NEUTRAL or singular in allowed or singular in NEUTRAL
                or bool(re.fullmatch(r"[\d.,%x+]+", t)))

    return sorted(t for t in fact_tokens(strip_bold(bullet)) if not ok(t))

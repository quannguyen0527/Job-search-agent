"""ATS parse check: read cv.pdf back the way an applicant tracking system's text extractor does.

No LLM. Uses pdfminer (the extractor many ATS parsers are built on) and reports whether the
text is readable, in order, and has the contact details and section headings a parser looks for.

The checks, thresholds and penalty scoring are adapted from Resume-Matcher's
`services/ats_parse` (https://github.com/srbhr/Resume-Matcher, Apache License 2.0).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .render import strip_bold

MIN_TEXT_CHARACTERS = 50
MAX_PAGES = 1  # a new-grad resume should fit on one page
EMAIL_RE = re.compile(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{5,}\d")
_DATE_PART = re.compile(r"(?:19|20)\d{2}|0?[1-9]|1[0-2]")
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
GARBLED_RE = re.compile(r"\(cid:\d+\)|�|[-]")
SECTIONS = ("education", "experience", "projects", "skills")
HEADING_SYNONYMS = {
    "education": ("education", "academic background"),
    "experience": ("experience", "work experience", "employment", "work history"),
    "projects": ("projects", "personal projects", "selected projects"),
    "skills": ("skills", "technical skills", "technologies"),
}
PENALTY = {"high": 30, "medium": 12, "low": 4}


@dataclass
class Box:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str


@dataclass
class Page:
    width: float
    height: float
    boxes: list[Box]
    images: int = 0


@dataclass
class Doc:
    text: str
    pages: list[Page] = field(default_factory=list)

    @property
    def images(self) -> int:
        return sum(p.images for p in self.pages)


def extract(pdf: Path) -> Doc:
    from pdfminer.high_level import extract_pages, extract_text
    from pdfminer.layout import LAParams, LTFigure, LTImage, LTTextContainer

    def count_images(item: Any) -> int:
        n = 0
        for child in getattr(item, "_objs", []):
            if isinstance(child, LTImage):
                n += 1
            elif isinstance(child, LTFigure):
                n += count_images(child) or 1
        return n

    pages = []
    for lt in extract_pages(str(pdf), laparams=LAParams()):
        boxes = [Box(b.x0, b.y0, b.x1, b.y1, b.get_text().strip())
                 for b in lt if isinstance(b, LTTextContainer) and b.get_text().strip()]
        pages.append(Page(lt.width, lt.height, boxes, count_images(lt)))
    return Doc(extract_text(str(pdf), laparams=LAParams()), pages)


def _visible(text: str) -> int:
    return sum(1 for c in text if not c.isspace())


def _check(cid: str, severity: str, status: str, detail: str, **params: Any) -> dict[str, Any]:
    return {"id": cid, "severity": severity, "status": status, "detail": detail, **params}


def has_phone(text: str) -> bool:
    for m in PHONE_RE.finditer(text):
        groups = re.findall(r"\d+", m.group())
        if sum(len(g) for g in groups) >= 7 and not all(_DATE_PART.fullmatch(g) for g in groups):
            return True
    return False


def _union(intervals: list[tuple[float, float]]) -> float:
    total, end = 0.0, float("-inf")
    for lo, hi in sorted(intervals):
        if hi > end:
            total += hi - max(lo, end)
            end = hi
    return total


def has_columns(page: Page) -> bool:
    """A vertical gutter with real text on both sides over 5%+ of the page height.

    Right-aligned dates beside entry titles (narrow boxes flush to one edge) don't count.
    """
    if page.height <= 0 or len(page.boxes) < 4:
        return False
    for step in range(25, 76, 2):
        gutter = page.width * step / 100
        blocked = sorted((b.y0, b.y1) for b in page.boxes if b.x0 < gutter < b.x1)
        free, cursor = [], 0.0
        for lo, hi in blocked:
            if lo > cursor:
                free.append((cursor, lo))
            cursor = max(cursor, hi)
        if cursor < page.height:
            free.append((cursor, page.height))
        for lo, hi in free:
            left = [(max(b.y0, lo), min(b.y1, hi)) for b in page.boxes if b.x1 <= gutter and b.y1 > lo and b.y0 < hi]
            right = [b for b in page.boxes if b.x0 >= gutter and b.y1 > lo and b.y0 < hi]
            if min(len(left), len(right)) < 3:
                continue
            edge = max(b.x1 for b in right)
            flush = sum(1 for b in right if edge - b.x1 <= 2.0)
            if flush >= 0.8 * len(right) and max(b.x1 - b.x0 for b in right) < 0.3 * page.width:
                continue  # a band of right-aligned dates, not a column
            if min(_union(left), _union([(max(b.y0, lo), min(b.y1, hi)) for b in right])) / page.height >= 0.05:
                return True
    return False


def _heading_positions(text: str) -> dict[str, int]:
    """Line index of each section heading in the extracted text."""
    found: dict[str, int] = {}
    for i, raw in enumerate(text.splitlines()):
        line = raw.strip(" :•|").lower()
        if not line or len(line.split()) > 6:
            continue
        for kind, names in HEADING_SYNONYMS.items():
            if kind not in found and any(line == n or line.startswith(n + " ") or line.startswith(n + " &")
                                         for n in names):
                found[kind] = i
    return found


def _order_problems(text: str, expected: list[tuple[str, str]]) -> list[str]:
    """Lines (e.g. an entry's dates) that the extractor put under a different section heading."""
    heads = sorted((pos, kind) for kind, pos in _heading_positions(text).items())
    lines = [ln.strip() for ln in text.splitlines()]

    def section_at(i: int) -> str | None:
        cur = None
        for pos, kind in heads:
            if pos <= i:
                cur = kind
        return cur

    out = []
    for snippet, kind in expected:
        hits = [i for i, ln in enumerate(lines) if snippet and snippet in ln]
        if hits and all(section_at(i) not in (kind, None) for i in hits):
            out.append(f"'{snippet}' ({kind}) is read under '{section_at(hits[0])}'")
    return out


def _expected_lines(cv_md: str) -> list[tuple[str, str]]:
    """(dates text, section) pairs from cv.md, to check reading order against."""
    out, section = [], None
    for line in cv_md.splitlines():
        if line.startswith("## "):
            low = line[3:].lower()
            section = next((k for k, names in HEADING_SYNONYMS.items() if any(low.startswith(n) for n in names)), None)
            continue
        m = re.search(r"\(([^()]*\b(?:19|20)\d{2}[^()]*)\)\s*$", line)
        if m and section:
            start = re.search(r"[A-Z][a-z]{2,}\.?\s+(?:19|20)\d{2}|(?:19|20)\d{2}", m.group(1))
            if start:
                out.append((start.group(0), section))
    return out


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#]+", strip_bold(text).lower())


def run(pdf: Path, cv_md: str | None = None) -> dict[str, Any]:
    doc = extract(pdf)
    text = doc.text
    checks: list[dict[str, Any]] = []

    chars = _visible(text)
    checks.append(_check("text_layer", "high", "pass" if chars >= MIN_TEXT_CHARACTERS else "fail",
                         f"{chars} readable characters", characters=chars))

    garbled = GARBLED_RE.findall(text)
    ratio = len(garbled) / max(1, chars)
    checks.append(_check("garbled_glyphs", "high", "fail" if ratio > 0.05 else "warn" if garbled else "pass",
                         f"{len(garbled)} characters the extractor can't read (e.g. dashes or symbols "
                         "rendered as '�')" if garbled else "no unreadable characters", count=len(garbled)))

    cols = [i + 1 for i, p in enumerate(doc.pages) if has_columns(p)]
    checks.append(_check("multi_column", "medium", "fail" if cols else "pass",
                         f"two-column layout on page(s) {cols}" if cols else "single column", pages=cols))

    checks.append(_check("images", "low", "warn" if doc.images else "pass",
                         f"{doc.images} image(s); ATS can't read text in images" if doc.images else "no images",
                         count=doc.images))

    n = len(doc.pages)
    checks.append(_check("page_count", "low", "warn" if n > MAX_PAGES else "pass", f"{n} page(s)", pages=n))

    email = EMAIL_RE.search(text)
    phone = has_phone(text)
    pos = round(email.start() / max(1, len(text)), 2) if email else None
    status = "fail" if not email else "warn" if not phone or (pos or 0) > 0.25 else "pass"
    checks.append(_check("contact_info", "high", status,
                         f"email {'found' if email else 'MISSING'}, phone {'found' if phone else 'missing'}"
                         + (f", email at {int(pos * 100)}% of the text" if pos is not None else ""),
                         email=bool(email), phone=phone))

    heads = _heading_positions(text)
    needed = [s for s in SECTIONS if s != "experience"] if "experience" not in heads else list(SECTIONS)
    missing = [s for s in needed if s not in heads]
    checks.append(_check("section_headings", "medium", "pass" if not missing else "warn" if len(missing) == 1 else "fail",
                         "found " + ", ".join(heads) + (f"; missing {', '.join(missing)}" if missing else ""),
                         found=list(heads), missing=missing))

    years = len(YEAR_RE.findall(text))
    checks.append(_check("dates", "low", "pass" if years else "warn", f"{years} dated entries", years=years))

    roundtrip = None
    if cv_md:
        order = _order_problems(text, _expected_lines(cv_md))
        checks.append(_check("reading_order", "medium", "warn" if order else "pass",
                             "; ".join(order) if order else "entry dates are read in their own sections",
                             misplaced=order))
        want = _tokens(cv_md)
        got = set(_tokens(text))
        recall = round(sum(1 for t in want if t in got) / max(1, len(want)), 3)
        roundtrip = {"content_recall": recall}
        checks.append(_check("content_recall", "high" if recall < 0.8 else "medium",
                             "pass" if recall >= 0.97 else "warn" if recall >= 0.8 else "fail",
                             f"{recall:.0%} of the CV's words come back out of the PDF", recall=recall))

    score = 100.0
    for c in checks:
        if c["status"] != "pass":
            score -= PENALTY[c["severity"]] / (1 if c["status"] == "fail" else 2)
    return {"score": max(0, min(100, round(score))), "pages": n, "checks": checks, "roundtrip": roundtrip,
            "text_preview": text[:1500]}


def to_markdown(r: dict[str, Any]) -> str:
    icon = {"pass": "✅", "warn": "🟡", "fail": "❌"}
    lines = [f"# ATS parse check: {r['score']}/100", "",
             "How an applicant tracking system's text extractor (pdfminer) reads cv.pdf. No AI involved.", "",
             "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {c['id']} | {icon[c['status']]} | {c['detail']} |" for c in r["checks"]]
    lines += ["", "## What the ATS reads (first 1500 characters)", "", "```", r["text_preview"], "```"]
    return "\n".join(lines) + "\n"

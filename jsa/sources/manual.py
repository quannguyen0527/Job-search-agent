"""`jsa add`: a posting from an ATS URL (via its official API) or a local text/Markdown file."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import httpx

from . import ats


def from_file(path: Path) -> dict[str, Any]:
    """Read a posting file. Optional header lines: `Company:`, `Title:`, `Location:`, `URL:`."""
    text = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body_lines = []
    for line in text.splitlines():
        m = re.match(r"^\s*\**(company|title|location|url)\**\s*:\s*(.+)$", line, re.I)
        if m and m.group(1).lower() not in meta:
            meta[m.group(1).lower()] = m.group(2).strip().strip("*").strip()
        else:
            body_lines.append(line)
    if "company" not in meta or "title" not in meta:
        raise ValueError("Posting file needs 'Company:' and 'Title:' lines at the top")
    return {"company": meta["company"], "title": meta["title"], "location": meta.get("location", ""),
            "url": meta.get("url"), "source": "manual", "external_id": str(path.resolve()),
            "description": "\n".join(body_lines).strip()}


def from_url(url: str, company: str | None = None, title: str | None = None) -> dict[str, Any]:
    posting = ats.fetch_by_url(url)
    if posting:
        if company:
            posting["company"] = company
        return posting
    # Not a known ATS: fetch the single page you gave us and strip the HTML.
    r = httpx.get(url, timeout=ats.TIMEOUT, headers={"User-Agent": ats.USER_AGENT}, follow_redirects=True)
    r.raise_for_status()
    text = ats.clean_html(re.sub(r"(?is)<(script|style|nav|header|footer).*?</\1>", "", r.text))
    page_title = re.search(r"(?is)<title>(.*?)</title>", r.text)
    if not company or not title:
        raise ValueError("Not a Greenhouse/Lever/Ashby URL. Pass --company and --title too"
                         + (f" (page title: {page_title.group(1).strip()})" if page_title else ""))
    return {"company": company, "title": title, "location": "", "url": url, "source": "manual",
            "external_id": url, "description": text[:20000]}

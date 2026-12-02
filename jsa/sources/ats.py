"""Official public job-board APIs (no HTML scraping).

Greenhouse: https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true
Lever:      https://api.lever.co/v0/postings/{slug}?mode=json
Ashby:      https://api.ashbyhq.com/posting-api/job-board/{slug}
"""
from __future__ import annotations

import html
import re
import time
from typing import Any, Iterable

import httpx

USER_AGENT = "job-search-agent/0.1 (personal job search tool)"
TIMEOUT = 20.0
DELAY_SECONDS = 1.0  # be polite between companies

ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
}

ROLE_RE = re.compile(r"\b(software|swe|backend|back-end|frontend|front-end|full[- ]?stack|developer|"
                     r"engineer|engineering|platform|infrastructure|mobile|ios|android|data engineer|ml engineer)\b", re.I)
JUNIOR_RE = re.compile(r"\b(new grad|new graduate|graduate|entry[- ]level|junior|early career|university|"
                       r"associate|engineer i\b|swe i\b|level i\b|l3\b|ic1\b|ic2\b|202[5-9])", re.I)
SENIOR_RE = re.compile(r"\b(senior|sr\.?|staff|principal|lead|manager|director|head of|architect|"
                       r"ii\b|iii\b|iv\b|l5|l6|"
                       # not software engineering roles
                       r"support|analyst|phd|research scientist|strategist|recruit\w*|sales|account|"
                       r"solutions|customer|technician|designer|product manager|product design|"
                       r"high school|electrical|mechanical|hardware|it engineer|"
                       # government / defense work usually needs US citizenship or a clearance
                       r"us government|u\.s\. government|government|federal|defense|intel|cleared)\b", re.I)
NON_US_RE = re.compile(r"\b(toronto|vancouver|montreal|ontario|canada|london|dublin|france|paris|berlin|"
                       r"amsterdam|bangalore|bengaluru|india|singapore|tokyo|sydney|mexico|brazil|"
                       r"taiwan|denmark|aarhus|poland|israel|uk|united kingdom|germany)\b", re.I)
INTERN_RE = re.compile(r"\b(intern|interns|internship|co-?op)\b", re.I)
US_STATES = ["Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware",
             "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky",
             "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri",
             "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York",
             "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island",
             "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington",
             "West Virginia", "Wisconsin", "Wyoming", "District of Columbia", "San Francisco", "Seattle",
             "Bay Area", "NYC", "Los Angeles", "Chicago", "Boston", "Austin"]
US_STATE_ABBR = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS",
                 "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY",
                 "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
                 "WI", "WY", "DC"]
US_STATE_RE = re.compile(r"\b(" + "|".join(US_STATES) + r")\b")


def clean_html(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<li[^>]*>", "- ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def parse_greenhouse(company: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for j in data.get("jobs", []):
        out.append({
            "company": company, "title": j.get("title", "").strip(),
            "location": (j.get("location") or {}).get("name", ""),
            "url": j.get("absolute_url"), "source": "greenhouse", "external_id": str(j.get("id")),
            "description": clean_html(j.get("content", "")),
        })
    return out


def parse_lever(company: str, data: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for j in data:
        cats = j.get("categories") or {}
        parts = [j.get("descriptionPlain") or clean_html(j.get("description", ""))]
        for lst in j.get("lists", []) or []:
            parts.append(f"{lst.get('text', '')}\n{clean_html(lst.get('content', ''))}")
        parts.append(j.get("additionalPlain") or clean_html(j.get("additional", "")))
        out.append({
            "company": company, "title": j.get("text", "").strip(),
            "location": cats.get("location", "") or ", ".join(cats.get("allLocations", []) or []),
            "url": j.get("hostedUrl"), "source": "lever", "external_id": str(j.get("id")),
            "description": "\n\n".join(p for p in parts if p).strip(),
        })
    return out


def parse_ashby(company: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        loc = j.get("location") or ""
        if j.get("isRemote") and "remote" not in loc.lower():
            loc = f"{loc} (Remote)".strip()
        out.append({
            "company": company, "title": j.get("title", "").strip(), "location": loc,
            "url": j.get("jobUrl") or j.get("applyUrl"), "source": "ashby",
            "external_id": str(j.get("id") or j.get("jobUrl")),
            "description": j.get("descriptionPlain") or clean_html(j.get("descriptionHtml", "")),
        })
    return out


PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby}


def fetch_board(company: str, ats: str, slug: str, client: httpx.Client | None = None) -> list[dict[str, Any]]:
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
    try:
        r = client.get(ENDPOINTS[ats].format(slug=slug))
        r.raise_for_status()
        return PARSERS[ats](company, r.json())
    finally:
        if own:
            client.close()


def is_entry_level_swe(p: dict[str, Any], include_internships: bool = False) -> bool:
    title = p["title"]
    if not ROLE_RE.search(title) or SENIOR_RE.search(title):
        return False
    if INTERN_RE.search(title):
        return include_internships
    # Accept explicit junior titles, or plain "Software Engineer" with no level marker.
    return bool(JUNIOR_RE.search(title)) or bool(re.fullmatch(r"(software|backend|frontend|full[- ]?stack)?\s*"
                                                              r"(software )?(engineer|developer)( \(.+\))?",
                                                              title.strip(), re.I))


def is_us(p: dict[str, Any]) -> bool:
    loc = (p.get("location") or "").strip()
    if not loc:
        return True
    if re.search(r"\b(US|USA|U\.S\.A?\.?|United States|America)\b", loc) or US_STATE_RE.search(loc):
        return True
    if NON_US_RE.search(loc):   # e.g. "Toronto, ON, CA": ", CA" here means Canada
        return False
    if re.search(r",\s*(" + "|".join(US_STATE_ABBR) + r")\b", loc):
        return True
    # "Remote" alone counts as US; "Remote - Canada" doesn't.
    return bool(re.fullmatch(r"\(?remote\)?", loc, re.I))


def search(companies: Iterable[dict[str, Any]], limit_per_company: int = 5,
           include_internships: bool = False) -> tuple[list[dict[str, Any]], list[str]]:
    """Fetch boards for each company and keep entry-level US SWE roles. Returns (postings, errors)."""
    results: list[dict[str, Any]] = []
    errors: list[str] = []
    with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        for i, c in enumerate(companies):
            if i:
                time.sleep(DELAY_SECONDS)
            try:
                jobs = fetch_board(c["name"], c["ats"], c["slug"], client)
            except (httpx.HTTPError, ValueError) as e:
                errors.append(f"{c['name']} ({c['ats']}/{c['slug']}): {e.__class__.__name__}")
                continue
            keep = [j for j in jobs if is_entry_level_swe(j, include_internships) and is_us(j)]
            results.extend(keep[:limit_per_company])
    return results, errors


_URL_PATTERNS = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)\.greenhouse\.io/(?P<slug>[\w-]+)/jobs/(?P<id>\d+)")),
    ("lever", re.compile(r"jobs\.lever\.co/(?P<slug>[\w.-]+)/(?P<id>[0-9a-f-]{36})")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/(?P<slug>[\w.%-]+)/(?P<id>[0-9a-f-]{36})")),
]


def fetch_by_url(url: str) -> dict[str, Any] | None:
    """Resolve a single ATS posting URL through the official API. None if not an ATS URL."""
    for ats, pat in _URL_PATTERNS:
        m = pat.search(url)
        if not m:
            continue
        slug, jid = m.group("slug"), m.group("id")
        with httpx.Client(timeout=TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
            if ats == "greenhouse":
                r = client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{jid}")
                r.raise_for_status()
                return parse_greenhouse(slug, {"jobs": [r.json()]})[0]
            if ats == "lever":
                r = client.get(f"https://api.lever.co/v0/postings/{slug}/{jid}")
                r.raise_for_status()
                return parse_lever(slug, [r.json()])[0]
            jobs = fetch_board(slug, "ashby", slug, client)
            for j in jobs:
                if jid in (j["url"] or "") or j["external_id"] == jid:
                    return j
            raise ValueError("posting not found on the Ashby board")
    return None

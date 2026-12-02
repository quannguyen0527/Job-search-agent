"""Companies' own career sites (for big employers that don't use Greenhouse/Lever/Ashby).

These sites have no official public API. We read only the JSON their own career pages load,
only where the site's robots.txt allows it (checked on every run), slowly (1 request/second),
and only to list postings. Google and Netflix disallow this in robots.txt, so they aren't
supported; add their jobs by hand with `jsa add <url>`.

Supported types (configure in data/company_boards.yaml under `career_sites:`):
- amazon:  amazon.jobs search JSON
- workday: any Workday career site (host, tenant, site), e.g. Salesforce
"""
from __future__ import annotations

import time
import urllib.robotparser
from typing import Any
from urllib.parse import urlparse

import httpx

from . import ats

DELAY = 1.0
WORKDAY_DELAY = 3.0   # Workday rate-limits quickly; go slower there
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


class Disallowed(Exception):
    pass


def _request(client: httpx.Client, method: str, url: str, **kw: Any) -> httpx.Response:
    """GET/POST that backs off politely when the site says 429 Too Many Requests."""
    for attempt in range(4):
        r = client.request(method, url, **kw)
        if r.status_code != 429:
            return r
        wait = r.headers.get("Retry-After", "")
        time.sleep(min(int(wait), 60) if wait.isdigit() else 5 * (attempt + 1))
    return r


def allowed(client: httpx.Client, url: str) -> bool:
    """True if the site's robots.txt lets us fetch this URL. Unknown/unreachable -> not allowed."""
    host = "{0.scheme}://{0.netloc}".format(urlparse(url))
    if host not in _robots:
        try:
            r = _request(client, "GET", host + "/robots.txt")
            if r.status_code == 404:
                _robots[host] = None          # no robots.txt: nothing is disallowed
            elif r.status_code == 200:
                p = urllib.robotparser.RobotFileParser()
                p.parse(r.text.splitlines())
                _robots[host] = p
            else:
                raise httpx.HTTPError(f"robots.txt returned {r.status_code}")
        except httpx.HTTPError:
            _robots[host] = urllib.robotparser.RobotFileParser()
            _robots[host].disallow_all = True  # be conservative when we can't read the rules
    p = _robots[host]
    return True if p is None else p.can_fetch(ats.USER_AGENT, url)


def _check(client: httpx.Client, url: str) -> None:
    if not allowed(client, url):
        raise Disallowed(f"robots.txt disallows {url}")


# ---- Amazon ----
AMAZON_SEARCH = "https://www.amazon.jobs/en/search.json"
AMAZON_QUERIES = ["software development engineer", "software engineer new grad", "software development engineer intern"]


def parse_amazon(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for j in data.get("jobs", []):
        desc = "\n\n".join(x for x in [
            ats.clean_html(j.get("description") or ""),
            "Basic qualifications:\n" + ats.clean_html(j.get("basic_qualifications") or ""),
            "Preferred qualifications:\n" + ats.clean_html(j.get("preferred_qualifications") or ""),
        ] if x.strip())
        out.append({
            "company": "Amazon", "title": (j.get("title") or "").strip(), "location": j.get("normalized_location") or j.get("location") or "",
            "url": "https://www.amazon.jobs" + (j.get("job_path") or ""), "source": "amazon",
            "external_id": str(j.get("id_icims") or j.get("id")), "description": desc,
            "university": bool(j.get("university_job")), "intern": bool(j.get("is_intern")),
        })
    return out


def fetch_amazon(client: httpx.Client, limit: int = 50) -> list[dict[str, Any]]:
    _check(client, AMAZON_SEARCH)
    seen: dict[str, dict[str, Any]] = {}
    for q in AMAZON_QUERIES:
        r = _request(client, "GET", AMAZON_SEARCH, params={"base_query": q, "normalized_country_code[]": "USA",
                                              "category[]": "software-development", "result_limit": limit,
                                              "offset": 0, "sort": "recent"})
        r.raise_for_status()
        for p in parse_amazon(r.json()):
            seen.setdefault(p["external_id"], p)
        time.sleep(DELAY)
    return list(seen.values())


# ---- Workday ----
WORKDAY_QUERIES = ["software engineer new grad", "software engineer university", "software engineer intern",
                   "associate software engineer"]


def parse_workday_detail(company: str, info: dict[str, Any]) -> dict[str, Any]:
    loc = info.get("location") or ""
    extra = info.get("additionalLocations") or []
    return {"company": company, "title": (info.get("title") or "").strip(),
            "location": "; ".join([loc, *extra]) if extra else loc,
            "url": info.get("externalUrl"), "source": "workday",
            "external_id": str(info.get("jobReqId") or info.get("id")),
            "description": ats.clean_html(info.get("jobDescription") or "")}


def fetch_workday(client: httpx.Client, company: str, host: str, tenant: str, site: str,
                  include_internships: bool = False, max_details: int = 15) -> list[dict[str, Any]]:
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    _check(client, base + "/jobs")
    candidates: dict[str, dict[str, Any]] = {}
    for q in WORKDAY_QUERIES:
        r = _request(client, "POST", base + "/jobs", json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q})
        r.raise_for_status()
        for p in r.json().get("jobPostings", []):
            if p.get("externalPath") and ats.is_entry_level_swe({"title": p.get("title", "")}, include_internships):
                candidates.setdefault(p["externalPath"], p)
        time.sleep(WORKDAY_DELAY)
    out = []
    for path in list(candidates)[:max_details]:
        r = _request(client, "GET", base + path)
        if r.status_code == 200:
            out.append(parse_workday_detail(company, r.json().get("jobPostingInfo", {})))
        time.sleep(WORKDAY_DELAY)
    return out


def search(sites: list[dict[str, Any]], include_internships: bool = False,
           limit_per_company: int = 10) -> tuple[list[dict[str, Any]], list[str]]:
    """Fetch every configured career site; keep entry-level US SWE roles. Returns (postings, errors)."""
    results, errors = [], []
    with httpx.Client(timeout=30, headers={"User-Agent": ats.USER_AGENT}, follow_redirects=True) as client:
        for s in sites:
            try:
                if s["type"] == "amazon":
                    jobs = fetch_amazon(client)
                    keep = [j for j in jobs if (j["intern"] and include_internships)
                            or (j["university"] and not j["intern"])
                            or ats.is_entry_level_swe(j, include_internships)]
                    keep = [j for j in keep if ats.is_us(j) and not ats.SENIOR_RE.search(j["title"])]
                elif s["type"] == "workday":
                    jobs = fetch_workday(client, s["name"], s["host"], s["tenant"], s["site"], include_internships)
                    keep = [j for j in jobs if ats.is_us(j)]
                else:
                    errors.append(f"{s['name']}: unknown career site type {s['type']!r}")
                    continue
            except Disallowed as e:
                errors.append(f"{s['name']}: skipped, {e}")
                continue
            except (httpx.HTTPError, ValueError, KeyError) as e:
                errors.append(f"{s['name']}: {e.__class__.__name__}")
                continue
            keep.sort(key=lambda j: bool(j.get("intern")) or bool(ats.INTERN_RE.search(j["title"])))  # full-time first
            for j in keep:
                j.pop("university", None)
                j.pop("intern", None)
            results.extend(keep[:limit_per_company])
    return results, errors

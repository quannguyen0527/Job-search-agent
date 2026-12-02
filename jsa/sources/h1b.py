"""Import the USCIS H-1B Employer Data Hub CSV to rank companies by real sponsorship history.

Download it yourself (free, public) from
https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub
then run:  jsa import-h1b path/to/file.csv
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from .. import db

SUFFIXES = re.compile(r"\b(inc|incorporated|llc|l\.l\.c|corp|corporation|co|company|ltd|limited|lp|plc|"
                      r"technologies|technology|holdings|usa|us|the)\b\.?", re.I)


def normalize(name: str) -> str:
    n = SUFFIXES.sub(" ", name.lower().replace(",", " ").replace("&", " and "))
    return re.sub(r"[^a-z0-9]+", " ", n).strip()


def _col(header: list[str], *needles: str) -> str | None:
    for h in header:
        hl = h.lower()
        if all(n in hl for n in needles):
            return h
    return None


def load_csv(path: Path) -> tuple[dict[str, int], str | None]:
    """Return ({normalized employer: initial+continuing approvals}, fiscal year)."""
    with path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        sample = f.read(4096)
        f.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t")
        reader = csv.DictReader(f, dialect=dialect)
        header = reader.fieldnames or []
        name_col = _col(header, "employer") or _col(header, "petitioner")
        approval_cols = [h for h in header if "approval" in h.lower()]
        year_col = _col(header, "fiscal") or _col(header, "year")
        if not name_col or not approval_cols:
            raise ValueError(f"Unrecognised columns: {header}")
        totals: dict[str, int] = {}
        year = None
        for row in reader:
            name = normalize(row.get(name_col) or "")
            if not name:
                continue
            n = 0
            for c in approval_cols:
                try:
                    n += int(str(row.get(c) or "0").replace(",", ""))
                except ValueError:
                    pass
            totals[name] = totals.get(name, 0) + n
            year = year or (row.get(year_col) if year_col else None)
    return totals, year


def import_csv(path: Path) -> int:
    totals, year = load_csv(path)
    db.save_sponsors(totals, year)
    return len(totals)


def approvals_for(company: str, aliases: list[str] | None = None) -> int | None:
    """Approvals for a company from imported data, or None if no data was imported."""
    data = db.sponsors()
    if not data:
        return None
    best = 0
    for name in [company, *(aliases or [])]:
        key = normalize(name)
        if key in data:
            best = max(best, data[key])
        else:
            best = max([best, *(v for k, v in data.items() if k.startswith(key + " "))])
    return best

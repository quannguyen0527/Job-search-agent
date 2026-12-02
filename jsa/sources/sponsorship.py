"""Does this posting sponsor visas? Rules first; the Finder's model only sees the unclear ones."""
from __future__ import annotations

import re

SPONSORS = "sponsors"
NO_SPONSORSHIP = "no_sponsorship"
UNCLEAR = "unclear"

NEGATIVE = [
    r"(will|can|do|does|are|is)\s*not\s+(be\s+able\s+to\s+)?(provide\s+|offer\s+)?(visa\s+|immigration\s+|work\s+)?sponsor",
    r"(unable|not able)\s+to\s+(provide\s+|offer\s+)?(visa\s+|immigration\s+)?sponsor",
    r"no\s+(visa\s+|immigration\s+|h-?1b\s+)?sponsorship",
    r"(won't|cannot|can't|don't|doesn't)\s+(provide\s+|offer\s+)?(visa\s+|immigration\s+)?sponsor",
    r"without\s+(the\s+need\s+for\s+)?(current\s+or\s+future\s+)?(visa\s+|employer\s+)?sponsorship",
    r"not\s+(eligible|available)\s+for\s+(visa\s+)?sponsorship",
    r"sponsorship\s+(is\s+)?not\s+(available|offered|provided)",
    r"must\s+be\s+(a\s+)?u\.?s\.?\s+citizen",
    r"(active|current)\s+(secret|top secret|ts/sci)\s+(security\s+)?clearance",
    r"(require|requires|requiring)\s+(an?\s+)?(active\s+)?security\s+clearance",
    r"\b(ts/sci|top secret|full[- ]scope poly|polygraph)\b",
    r"(active|current|obtain|maintain|hold)\s+(an?\s+)?[\w /-]{0,30}\bclearance",
    r"must\s+be\s+(a\s+)?u\.?s\.?\s+person",
    r"u\.?s\.?\s+citizenship\s+(is\s+)?required",
]
POSITIVE = [
    r"(visa|h-?1b|immigration)\s+sponsorship\s+(is\s+)?(available|offered|provided)",
    r"(we|will|can|do)\s+(will\s+)?(provide|offer)\s+(visa\s+|h-?1b\s+|immigration\s+)?sponsorship",
    r"(we|company)\s+(will|can|do)\s+sponsor",
    r"sponsor(ship)?\s+(is\s+)?available\s+for",
    r"open\s+to\s+sponsor",
    r"support\s+(visa|h-?1b|immigration)",
]
_NEG = [re.compile(p, re.I) for p in NEGATIVE]
_POS = [re.compile(p, re.I) for p in POSITIVE]


def classify(text: str) -> tuple[str, str]:
    """Return (label, evidence). Negative wording wins over positive wording."""
    for rx in _NEG:
        m = rx.search(text or "")
        if m:
            return NO_SPONSORSHIP, _snippet(text, m)
    for rx in _POS:
        m = rx.search(text or "")
        if m:
            return SPONSORS, _snippet(text, m)
    return UNCLEAR, ""


def _snippet(text: str, m: re.Match[str], pad: int = 60) -> str:
    s, e = max(0, m.start() - pad), min(len(text), m.end() + pad)
    return " ".join(text[s:e].split())

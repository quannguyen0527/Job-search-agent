"""The five agents. Each reads a job from the DB, does one job, writes files, and advances status."""
import json
from pathlib import Path
from typing import Any


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def posting_block(job: dict[str, Any], max_chars: int = 12000) -> str:
    return (f"Company: {job['company']}\nTitle: {job['title']}\nLocation: {job.get('location') or 'n/a'}\n"
            f"URL: {job.get('url') or 'n/a'}\n\nJob description:\n{(job.get('description') or '')[:max_chars]}")

"""The gate for Track E3: about 200 human-confirmed cases before a precedent model can be judged (plan 9.3)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = ["NotEnoughResolved", "load_resolved"]


class NotEnoughResolved(RuntimeError):
    pass


def load_resolved(path: str | Path, *, minimum: int = 200) -> list[dict[str, Any]]:
    """Read JSONL cases with a human verdict, cause and `human_confirmed: true`.

    Raises rather than silently using teacher verdicts or benchmark truth as if a person had resolved them.
    """
    p = Path(path)
    rows = [json.loads(line) for line in p.read_text().splitlines() if line.strip()] if p.is_file() else []
    resolved = [r for r in rows if r.get("human_confirmed") is True and r.get("human_verdict") and r.get("human_cause")]
    if len(resolved) < minimum:
        raise NotEnoughResolved(f"{len(resolved)} human-confirmed resolved cases in {p} ({len(rows) - len(resolved)} rows are not "
                                f"human-confirmed); E3 needs at least {minimum} (plan 9.3)")  # fmt: skip
    return resolved

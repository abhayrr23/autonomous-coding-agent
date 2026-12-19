"""Append-only JSON Lines trace of each run, so you can see what the agent did."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Union


class Tracer:
    """Writes one JSON object per line."""

    def __init__(self, path: Union[str, Path]) -> None:
        self.path: Optional[Path] = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def event(self, kind: str, **data: Any) -> None:
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": kind, **data}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")


class NullTracer:
    """Used when tracing is switched off."""

    path: Optional[Path] = None

    def event(self, kind: str, **data: Any) -> None:
        return None


TraceSink = Union[Tracer, NullTracer]


def make_tracer(enabled: bool, path: Path) -> TraceSink:
    return Tracer(path) if enabled else NullTracer()

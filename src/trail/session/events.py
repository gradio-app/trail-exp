from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .errors import CorruptArtifact

SEED = "seed"
SET = "set"
COMPLETE = "complete"

KNOWN_KINDS = frozenset({SEED, SET, COMPLETE})


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_event(
    index: int, kind: str, path: str | None, value: Any, ts: str | None = None
) -> dict[str, Any]:
    if kind not in KNOWN_KINDS:
        raise ValueError(f"unknown event kind: {kind!r}")
    return {
        "index": index,
        "kind": kind,
        "path": path,
        "value": value,
        "ts": ts or now_iso(),
    }


def append_event(events_path: Path, event: dict[str, Any]) -> None:
    """Append one event line and fsync before returning."""
    line = json.dumps(event, separators=(",", ":")) + "\n"
    with open(events_path, "a", encoding="utf-8") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())


def read_events(events_path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    last_index = -1
    with open(events_path, "r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as e:
                raise CorruptArtifact(
                    f"events.jsonl line {line_no}: malformed JSON ({e.msg})"
                ) from e
            idx = event.get("index")
            if not isinstance(idx, int) or idx != last_index + 1:
                raise CorruptArtifact(
                    f"events.jsonl line {line_no}: non-monotonic index "
                    f"(got {idx!r}, expected {last_index + 1})"
                )
            if event.get("kind") not in KNOWN_KINDS:
                raise CorruptArtifact(
                    f"events.jsonl line {line_no}: unknown kind {event.get('kind')!r}"
                )
            events.append(event)
            last_index = idx
    if not events:
        raise CorruptArtifact("events.jsonl is empty; a seed event is required")
    if events[0]["kind"] != SEED:
        raise CorruptArtifact("events.jsonl: first event must be a seed")
    return events


def apply_event(state: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    """Apply ``event`` to ``state`` and return the resulting state.

    The seed event replaces state wholesale. The set event mutates ``state``
    in place at the given dotted path. The complete event has no effect on
    state.
    """
    kind = event["kind"]
    if kind == SEED:
        return dict(event.get("value") or {})
    if kind == COMPLETE:
        return state
    if kind == SET:
        path = event.get("path") or ""
        _set_at(state, path, event.get("value"))
        return state
    raise ValueError(f"unknown event kind: {kind!r}")


def replay(events: list[dict[str, Any]]) -> dict[str, Any]:
    state: dict[str, Any] = {}
    for event in events:
        state = apply_event(state, event)
    return state


def _set_at(state: dict[str, Any], path: str, value: Any) -> None:
    if not path:
        raise ValueError("set event requires a non-empty path")
    segments = path.split(".")
    current: Any = state
    for seg in segments[:-1]:
        current = current[int(seg)] if seg.isdigit() else current[seg]
    last = segments[-1]
    if last.isdigit():
        current[int(last)] = value
    else:
        current[last] = value

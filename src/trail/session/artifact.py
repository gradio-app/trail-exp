from __future__ import annotations

import dataclasses
import json
import logging
import os
from pathlib import Path
from typing import Any

from ..schema import export
from .errors import CorruptArtifact, WorkingDirError
from .events import (
    SEED,
    append_event,
    apply_event,
    make_event,
    read_events,
    replay,
)
from .manifest import Manifest, dump_manifest, load_manifest
from .readme import render_readme

logger = logging.getLogger(__name__)


@dataclasses.dataclass
class ArtifactLoad:
    events: list[dict[str, Any]]
    state: dict[str, Any]
    manifest: Manifest
    schema_json: dict[str, Any]


class Artifact:
    """Reads, writes, and bootstraps a session's on-disk working directory.

    The working directory IS the artifact: schema.json, state.json,
    events.jsonl, manifest.toml, README.md (and optional agent_trace.jsonl).
    Every persisted write goes through this class and is fsync'd before
    being acknowledged to the caller.
    """

    def __init__(self, working_dir: Path) -> None:
        self.dir = working_dir
        self.schema_path = working_dir / "schema.json"
        self.state_path = working_dir / "state.json"
        self.events_path = working_dir / "events.jsonl"
        self.manifest_path = working_dir / "manifest.toml"
        self.readme_path = working_dir / "README.md"
        self.trace_path = working_dir / "agent_trace.jsonl"

    def exists(self) -> bool:
        return self.manifest_path.exists()

    def bootstrap(
        self,
        schema_cls: type,
        seed_state: dict[str, Any],
        manifest: Manifest,
    ) -> dict[str, Any]:
        """Write a fresh artifact and return the seed event as recorded."""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise WorkingDirError(f"cannot create working dir {self.dir}: {e}") from e
        if not os.access(self.dir, os.W_OK):
            raise WorkingDirError(f"working dir {self.dir} is not writable")

        self._atomic_write_text(
            self.schema_path, json.dumps(export(schema_cls), indent=2) + "\n"
        )

        seed_event = make_event(0, SEED, None, seed_state)
        self.events_path.write_text("", encoding="utf-8")
        append_event(self.events_path, seed_event)

        self._atomic_write_text(
            self.state_path, json.dumps(seed_state, indent=2) + "\n"
        )
        self._atomic_write_text(self.manifest_path, dump_manifest(manifest))
        self._atomic_write_text(
            self.readme_path, render_readme(schema_cls, manifest)
        )
        return seed_event

    def load(self) -> ArtifactLoad:
        if not self.dir.is_dir():
            raise WorkingDirError(f"working dir {self.dir} is not a directory")
        for required, name in (
            (self.schema_path, "schema.json"),
            (self.events_path, "events.jsonl"),
            (self.manifest_path, "manifest.toml"),
        ):
            if not required.exists():
                raise CorruptArtifact(f"missing required file: {name}")

        manifest = load_manifest(self.manifest_path)
        try:
            schema_json = json.loads(self.schema_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise CorruptArtifact(f"schema.json: malformed JSON ({e.msg})") from e

        events = read_events(self.events_path)
        replayed = replay(events)

        if self.state_path.exists():
            try:
                snapshot = json.loads(self.state_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                raise CorruptArtifact(f"state.json: malformed JSON ({e.msg})") from e
            if snapshot != replayed:
                logger.warning(
                    "state.json disagrees with events.jsonl replay; "
                    "regenerating state.json from events (events are authoritative)"
                )
                self._atomic_write_text(
                    self.state_path, json.dumps(replayed, indent=2) + "\n"
                )
        else:
            self._atomic_write_text(
                self.state_path, json.dumps(replayed, indent=2) + "\n"
            )

        return ArtifactLoad(
            events=events,
            state=replayed,
            manifest=manifest,
            schema_json=schema_json,
        )

    def append_event_and_snapshot(
        self,
        event: dict[str, Any],
        new_state: dict[str, Any],
        manifest: Manifest,
    ) -> None:
        """Append an event, regenerate state.json, refresh manifest. Durable.

        Order: events.jsonl first (source of truth), then state.json, then
        manifest. A crash between the event write and the snapshot rewrite
        leaves an artifact that the load path will reconcile via replay.
        """
        append_event(self.events_path, event)
        self._atomic_write_text(
            self.state_path, json.dumps(new_state, indent=2) + "\n"
        )
        self._atomic_write_text(self.manifest_path, dump_manifest(manifest))

    def write_readme(self, schema_cls: type, manifest: Manifest) -> None:
        self._atomic_write_text(
            self.readme_path, render_readme(schema_cls, manifest)
        )

    def append_trace_event(self, trace_event: dict[str, Any]) -> None:
        line = json.dumps(trace_event, separators=(",", ":")) + "\n"
        with open(self.trace_path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())

    def _atomic_write_text(self, path: Path, content: str) -> None:
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        try:
            os.write(fd, content.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, path)


def apply_set_event(
    state: dict[str, Any], event: dict[str, Any]
) -> dict[str, Any]:
    """Re-export for symmetry with ``apply_event``; mutates state in place."""
    return apply_event(state, event)

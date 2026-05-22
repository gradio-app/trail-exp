from __future__ import annotations

import copy
import threading
import uuid
from pathlib import Path
from typing import Any

from .. import __version__ as SDK_VERSION
from ..schema import (
    Schema,
    find_completion_blockers,
    schema_hash,
    validate_field,
)
from ..schema.validation import FieldValidation
from .artifact import Artifact
from .completion import CompletionHandle
from .errors import (
    SchemaHashMismatch,
    SeedMismatch,
    SessionAlreadyCompleted,
)
from .events import COMPLETE, SET, apply_event, make_event, now_iso
from .manifest import COMPLETED, FORMAT_VERSION, IN_PROGRESS, Manifest
from .state import normalize_seed


class LabelingSession:
    """A single labeling/grading/auditing session.

    Construct with a :class:`Schema` subclass and optional seed data. The
    constructor either bootstraps a fresh working directory or resumes an
    existing one. ``start()`` brings up a local HTTP server; ``read()``,
    ``diff()``, ``complete()``, ``artifact()`` and ``append_trace()`` form
    the rest of the lifecycle surface.
    """

    def __init__(
        self,
        schema: type,
        data: Any = None,
        working_dir: Path | str | None = None,
        author: str | None = None,
        session_id: str | None = None,
    ) -> None:
        if not (isinstance(schema, type) and issubclass(schema, Schema)):
            raise TypeError("schema must be a Schema subclass")
        self._schema_cls = schema
        self._schema_hash = schema_hash(schema)
        seed = normalize_seed(schema, data)

        if session_id is None:
            session_id = uuid.uuid4().hex
        if working_dir is None:
            wd = Path.cwd() / "trail" / session_id
        else:
            wd = Path(working_dir)

        self._artifact = Artifact(wd)
        self._completion = CompletionHandle()
        self._lock = threading.RLock()
        self._server: Any = None

        if self._artifact.exists():
            self._resume(seed)
        else:
            self._bootstrap(session_id, seed, author)

        if self._manifest.completion_status == COMPLETED:
            self._completion.set()

    @property
    def session_id(self) -> str:
        return self._manifest.session_id

    @property
    def working_dir(self) -> Path:
        return self._artifact.dir

    @property
    def is_completed(self) -> bool:
        return self._manifest.completion_status == COMPLETED

    @property
    def schema(self) -> type:
        return self._schema_cls

    def read(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._state)

    def diff(self, since: str | None = None) -> tuple[list[dict[str, Any]], str]:
        with self._lock:
            start = _parse_cursor(since, total=len(self._events))
            changes = list(self._events[start:])
            return changes, str(len(self._events))

    def complete(self) -> CompletionHandle:
        return self._completion

    def artifact(self) -> Artifact:
        return self._artifact

    def append_trace(self, event: dict[str, Any]) -> None:
        if not isinstance(event, dict):
            raise TypeError("trace event must be a dict (JSON object)")
        self._artifact.append_trace_event(event)

    def start(self, open_browser: bool = True, tunnel: bool = False) -> str:
        if tunnel:
            raise NotImplementedError(
                "tunnel=True is owned by local-server-runtime / hub-integration "
                "and is not yet implemented"
            )
        with self._lock:
            if self._server is not None:
                return self._server.url
            from .server import start_session_server

            self._server = start_session_server(self, open_browser=open_browser)
            return self._server.url

    def stop(self) -> None:
        with self._lock:
            if self._server is not None:
                self._server.stop()
                self._server = None

    def push_to_hub(
        self,
        repo_id: str,
        path: str = "",
        token: str | None = None,
        commit_message: str | None = None,
        **hub_kwargs: Any,
    ) -> Any:
        from .hub import push_to_hub as _push

        return _push(
            self,
            repo_id=repo_id,
            path=path,
            token=token,
            commit_message=commit_message,
            **hub_kwargs,
        )

    @classmethod
    def from_hub(
        cls,
        repo_id: str,
        *,
        schema: type,
        path: str = "",
        revision: str | None = None,
        token: str | None = None,
        working_dir: Path | str | None = None,
    ) -> "LabelingSession":
        from .hub import from_hub as _from

        return _from(
            cls,
            repo_id=repo_id,
            schema=schema,
            path=path,
            revision=revision,
            token=token,
            working_dir=working_dir,
        )

    def _submit_change(
        self, path: str, value: Any
    ) -> tuple[bool, str | None]:
        """Persist a single field write.

        Per [[schema-definition]] and [[session-lifecycle]] the write is
        always persisted, even if it fails validation; the validity is
        reported to the caller so the UI can surface it inline.
        """
        with self._lock:
            if self.is_completed:
                raise SessionAlreadyCompleted(
                    "session is completed; further edits are not accepted"
                )
            # Top-level paths beginning with an underscore are reserved for
            # UI/overlay state that lives outside the declared schema (e.g.
            # `_ui_annotations` carrying span/edit overlays from the frontend).
            # They are persisted verbatim and skipped by schema validation.
            if path.startswith("_"):
                result = FieldValidation(valid=True)
            else:
                result = validate_field(self._schema_cls, path, value)
            event = make_event(len(self._events), SET, path, value)
            apply_event(self._state, event)
            self._manifest.updated_at = event["ts"]
            self._artifact.append_event_and_snapshot(
                event, self._state, self._manifest
            )
            self._events.append(event)
            return result.valid, result.message

    def _submit_complete(self) -> tuple[bool, list[dict[str, Any]]]:
        with self._lock:
            if self.is_completed:
                return True, []
            blockers = find_completion_blockers(self._schema_cls, self._state)
            if blockers:
                return False, [
                    {"path": b.path, "reason": b.reason, "message": b.message}
                    for b in blockers
                ]
            event = make_event(len(self._events), COMPLETE, None, None)
            self._manifest.updated_at = event["ts"]
            self._manifest.completion_status = COMPLETED
            self._manifest.completed_at = event["ts"]
            self._artifact.append_event_and_snapshot(
                event, self._state, self._manifest
            )
            self._events.append(event)
            self._artifact.write_readme(self._schema_cls, self._manifest)
            self._completion.set()
            return True, []

    def _bootstrap(
        self, session_id: str, seed: dict[str, Any], author: str | None
    ) -> None:
        now = now_iso()
        self._manifest = Manifest(
            session_id=session_id,
            schema_hash=self._schema_hash,
            sdk_version=SDK_VERSION,
            format_version=FORMAT_VERSION,
            created_at=now,
            updated_at=now,
            completion_status=IN_PROGRESS,
            author=author,
        )
        seed_event = self._artifact.bootstrap(
            self._schema_cls, seed, self._manifest
        )
        self._state = dict(seed)
        self._events = [seed_event]

    def _resume(self, seed: dict[str, Any]) -> None:
        load = self._artifact.load()
        if load.manifest.schema_hash != self._schema_hash:
            raise SchemaHashMismatch(
                f"persisted schema_hash={load.manifest.schema_hash!r} does not "
                f"match supplied schema (hash={self._schema_hash!r})"
            )
        persisted_seed = load.events[0].get("value") or {}
        if persisted_seed != seed:
            raise SeedMismatch(
                "persisted seed differs from the supplied seed data"
            )
        self._manifest = load.manifest
        self._state = load.state
        self._events = load.events


def _parse_cursor(cursor: str | None, total: int) -> int:
    if cursor is None:
        return 0
    try:
        n = int(cursor)
    except (TypeError, ValueError) as e:
        raise ValueError(f"invalid cursor {cursor!r}") from e
    if n < 0 or n > total:
        raise ValueError(f"cursor {cursor!r} out of range [0, {total}]")
    return n

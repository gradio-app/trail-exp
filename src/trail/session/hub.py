"""Hub publish / load.

Implements [[hub-integration]]: a session's working directory IS the artifact,
and a Dataset repo on the Hub holds it byte-for-byte. ``push_to_hub`` uploads
the working directory; ``from_hub`` downloads it and hands a session back
through the existing resume path in [[session-lifecycle]].
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .artifact import Artifact
from .errors import CorruptArtifact, WorkingDirError

if TYPE_CHECKING:
    from .lifecycle import LabelingSession


REPO_TYPE = "dataset"


def push_to_hub(
    session: "LabelingSession",
    repo_id: str,
    path: str = "",
    token: str | None = None,
    commit_message: str | None = None,
    **hub_kwargs: Any,
) -> Any:
    """Upload the session's working directory to a Hub Dataset repo.

    Snapshots the directory under the session lock so the uploaded artifact
    is a consistent state (matches [[hub-integration]] mid-write edge case),
    then releases the lock and uploads the snapshot. Returns whatever the
    underlying Hub client returns from ``upload_folder``.
    """
    from huggingface_hub import HfApi

    if not isinstance(repo_id, str) or "/" not in repo_id:
        raise ValueError(
            f"repo_id must look like 'user/repo' or 'org/repo'; got {repo_id!r}"
        )

    normalized_path = _normalize_subfolder(path)
    if commit_message is None:
        commit_message = f"Update session {session.session_id}"

    api = HfApi(token=token)
    api.create_repo(
        repo_id=repo_id,
        repo_type=REPO_TYPE,
        exist_ok=True,
        token=token,
    )

    with tempfile.TemporaryDirectory(prefix="trail-push-") as tmp:
        snapshot_dir = Path(tmp) / "snapshot"
        with session._lock:
            shutil.copytree(session.working_dir, snapshot_dir)
        return api.upload_folder(
            folder_path=str(snapshot_dir),
            path_in_repo=normalized_path,
            repo_id=repo_id,
            repo_type=REPO_TYPE,
            commit_message=commit_message,
            token=token,
            **hub_kwargs,
        )


def from_hub(
    session_cls: type["LabelingSession"],
    repo_id: str,
    *,
    schema: type,
    path: str = "",
    revision: str | None = None,
    token: str | None = None,
    working_dir: Path | str | None = None,
) -> "LabelingSession":
    """Download a Hub-hosted artifact and resume it as a ``LabelingSession``.

    The spec's public ``from_hub`` signature is
    ``(repo_id, path='', revision=None, token=None, working_dir=None)``; we
    additionally require ``schema`` because the existing resume path needs
    the Python class (per [[schema-definition]] requirement 9: JSON Schema
    export is one-way). The schema's hash must match the persisted artifact;
    a mismatch surfaces via [[session-lifecycle]]'s resume check.
    """
    from huggingface_hub import snapshot_download

    if not isinstance(repo_id, str) or "/" not in repo_id:
        raise ValueError(
            f"repo_id must look like 'user/repo' or 'org/repo'; got {repo_id!r}"
        )

    normalized_path = _normalize_subfolder(path)
    target_dir = (
        Path(working_dir)
        if working_dir is not None
        else _default_working_dir(repo_id, normalized_path, revision)
    )
    target_dir.mkdir(parents=True, exist_ok=True)

    artifact_root = target_dir / normalized_path if normalized_path else target_dir
    existing = Artifact(artifact_root)
    if existing.exists():
        # Spec: "A `from_hub` where the local `working_dir` already exists
        # and contains a different artifact errors; it does not overwrite."
        raise WorkingDirError(
            f"working_dir {target_dir} already contains an artifact at "
            f"{artifact_root}; pass an empty directory or load it directly "
            f"with LabelingSession(schema, working_dir=...)"
        )

    allow_patterns: list[str] | None = None
    if normalized_path:
        allow_patterns = [f"{normalized_path}/*", f"{normalized_path}/**"]

    snapshot_download(
        repo_id=repo_id,
        repo_type=REPO_TYPE,
        revision=revision,
        token=token,
        local_dir=str(target_dir),
        allow_patterns=allow_patterns,
    )

    downloaded = Artifact(artifact_root)
    if not downloaded.exists():
        raise CorruptArtifact(
            f"no artifact found at {repo_id}"
            + (f"/{normalized_path}" if normalized_path else "")
        )

    load = downloaded.load()
    seed = load.events[0].get("value") or {}
    return session_cls(schema=schema, data=seed, working_dir=artifact_root)


def _normalize_subfolder(path: str) -> str:
    if not path:
        return ""
    return path.strip("/")


_REPO_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _default_working_dir(
    repo_id: str, path: str, revision: str | None
) -> Path:
    """Default cache location for ``from_hub`` when no working_dir is given.

    The default working-dir location is an open question across several
    specs; until it's resolved we use a stable per-(repo, path, revision)
    subdir of ``~/.cache/trail/hub``.
    """
    parts = [_REPO_SAFE.sub("_", repo_id)]
    if path:
        parts.append(_REPO_SAFE.sub("_", path))
    if revision:
        parts.append(_REPO_SAFE.sub("_", revision))
    return Path.home() / ".cache" / "trail" / "hub" / "_".join(parts)

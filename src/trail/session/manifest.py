from __future__ import annotations

import dataclasses
import tomllib
from pathlib import Path

from .errors import CorruptArtifact, FormatVersionMismatch

FORMAT_VERSION = "1"

IN_PROGRESS = "in_progress"
COMPLETED = "completed"


@dataclasses.dataclass
class Manifest:
    session_id: str
    schema_hash: str
    sdk_version: str
    format_version: str
    created_at: str
    updated_at: str
    completion_status: str
    completed_at: str | None = None
    author: str | None = None


def dump_manifest(m: Manifest) -> str:
    lines = [
        f"session_id = {_toml_str(m.session_id)}",
        f"schema_hash = {_toml_str(m.schema_hash)}",
        f"sdk_version = {_toml_str(m.sdk_version)}",
        f"format_version = {_toml_str(m.format_version)}",
        f"created_at = {_toml_str(m.created_at)}",
        f"updated_at = {_toml_str(m.updated_at)}",
        f"completion_status = {_toml_str(m.completion_status)}",
    ]
    if m.completed_at is not None:
        lines.append(f"completed_at = {_toml_str(m.completed_at)}")
    if m.author is not None:
        lines.append(f"author = {_toml_str(m.author)}")
    return "\n".join(lines) + "\n"


def load_manifest(path: Path) -> Manifest:
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise CorruptArtifact(f"manifest.toml: malformed TOML ({e})") from e
    required = (
        "session_id",
        "schema_hash",
        "sdk_version",
        "format_version",
        "created_at",
        "updated_at",
        "completion_status",
    )
    missing = [k for k in required if k not in data]
    if missing:
        raise CorruptArtifact(
            f"manifest.toml missing required field(s): {', '.join(missing)}"
        )
    if data["format_version"] != FORMAT_VERSION:
        raise FormatVersionMismatch(
            f"manifest.toml format_version={data['format_version']!r}; "
            f"this SDK supports {FORMAT_VERSION!r}"
        )
    if data["completion_status"] not in (IN_PROGRESS, COMPLETED):
        raise CorruptArtifact(
            f"manifest.toml completion_status={data['completion_status']!r} "
            f"is not one of ('{IN_PROGRESS}', '{COMPLETED}')"
        )
    return Manifest(
        session_id=data["session_id"],
        schema_hash=data["schema_hash"],
        sdk_version=data["sdk_version"],
        format_version=data["format_version"],
        created_at=data["created_at"],
        updated_at=data["updated_at"],
        completion_status=data["completion_status"],
        completed_at=data.get("completed_at"),
        author=data.get("author"),
    )


def _toml_str(s: str) -> str:
    escaped = s.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'

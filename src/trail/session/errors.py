from __future__ import annotations


class SessionError(Exception):
    """Base for session-lifecycle errors."""


class WorkingDirError(SessionError):
    """The working directory cannot be used as supplied."""


class CorruptArtifact(SessionError):
    """A required artifact file is missing or malformed."""


class SchemaHashMismatch(SessionError):
    """The persisted schema hash does not match the supplied schema."""


class SeedMismatch(SessionError):
    """The persisted seed data does not match the supplied seed."""


class FormatVersionMismatch(SessionError):
    """The artifact's format_version is not supported by this SDK version."""


class SessionAlreadyCompleted(SessionError):
    """An edit was attempted on a completed session."""

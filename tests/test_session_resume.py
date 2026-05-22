from __future__ import annotations

from typing import Annotated

import pytest

from trail import (
    CorruptArtifact,
    FormatVersionMismatch,
    LabelingSession,
    Schema,
    SchemaHashMismatch,
    SeedMismatch,
    Slider,
)


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


class Reordered(Schema):
    score: Annotated[int, Slider(min=0, max=10)]
    summary: str


def test_resume_keeps_session_id(tmp_path):
    s1 = LabelingSession(Review, working_dir=tmp_path)
    sid = s1.session_id
    del s1
    s2 = LabelingSession(Review, working_dir=tmp_path)
    assert s2.session_id == sid


def test_schema_hash_mismatch(tmp_path):
    LabelingSession(Review, working_dir=tmp_path)
    with pytest.raises(SchemaHashMismatch):
        LabelingSession(Reordered, working_dir=tmp_path)


def test_seed_mismatch(tmp_path):
    LabelingSession(Review, working_dir=tmp_path, data={"summary": "first"})
    with pytest.raises(SeedMismatch):
        LabelingSession(Review, working_dir=tmp_path, data={"summary": "second"})


def test_resume_with_missing_required_file(tmp_path):
    LabelingSession(Review, working_dir=tmp_path)
    (tmp_path / "manifest.toml").unlink()
    # If manifest is gone, the artifact.exists() check returns False — we
    # treat it as a fresh dir. But events.jsonl + schema.json are still
    # there. Bootstrapping into a non-empty dir overwrites them safely.
    # Therefore the more interesting case is removing events.jsonl while
    # manifest remains, which forces a load() with missing required files.
    LabelingSession(Review, working_dir=tmp_path)  # re-bootstrap succeeds

    LabelingSession(Review, working_dir=tmp_path)
    (tmp_path / "events.jsonl").unlink()
    with pytest.raises(CorruptArtifact):
        LabelingSession(Review, working_dir=tmp_path)


def test_format_version_mismatch(tmp_path):
    LabelingSession(Review, working_dir=tmp_path)
    manifest = (tmp_path / "manifest.toml").read_text()
    manifest = manifest.replace('format_version = "1"', 'format_version = "99"')
    (tmp_path / "manifest.toml").write_text(manifest)
    with pytest.raises(FormatVersionMismatch):
        LabelingSession(Review, working_dir=tmp_path)

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Annotated
from unittest.mock import patch

import pytest

from trail import LabelingSession, Schema, Slider
from trail.session.errors import CorruptArtifact, WorkingDirError


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


class _FakeHfApi:
    """Captures upload_folder / create_repo calls instead of hitting the Hub."""

    instances: list["_FakeHfApi"] = []

    def __init__(self, token=None):
        self.token = token
        self.created: list[dict] = []
        self.uploaded: list[dict] = []
        _FakeHfApi.instances.append(self)

    def create_repo(self, repo_id, repo_type, exist_ok, token=None):
        self.created.append(
            {"repo_id": repo_id, "repo_type": repo_type, "token": token}
        )
        return f"https://huggingface.co/datasets/{repo_id}"

    def upload_folder(
        self,
        folder_path,
        path_in_repo,
        repo_id,
        repo_type,
        commit_message,
        token=None,
        **extra,
    ):
        files = sorted(
            p.relative_to(folder_path).as_posix()
            for p in Path(folder_path).rglob("*")
            if p.is_file()
        )
        self.uploaded.append(
            {
                "repo_id": repo_id,
                "path_in_repo": path_in_repo,
                "repo_type": repo_type,
                "commit_message": commit_message,
                "token": token,
                "extra": extra,
                "files": files,
            }
        )
        return {"oid": "deadbeef", "url": f"{repo_id}@deadbeef"}


@pytest.fixture(autouse=True)
def _reset_fake_api():
    _FakeHfApi.instances.clear()
    yield
    _FakeHfApi.instances.clear()


def _make_session(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "hello")
    s._submit_change("score", 5)
    return s


def test_push_to_hub_uploads_artifact(tmp_path):
    s = _make_session(tmp_path)
    with patch("huggingface_hub.HfApi", _FakeHfApi):
        result = s.push_to_hub("user/review-runs")
    assert result == {"oid": "deadbeef", "url": "user/review-runs@deadbeef"}
    api = _FakeHfApi.instances[0]
    assert api.created == [
        {"repo_id": "user/review-runs", "repo_type": "dataset", "token": None}
    ]
    [upload] = api.uploaded
    assert upload["repo_id"] == "user/review-runs"
    assert upload["repo_type"] == "dataset"
    assert upload["path_in_repo"] == ""
    assert upload["commit_message"] == f"Update session {s.session_id}"
    for required in ("schema.json", "state.json", "events.jsonl", "manifest.toml", "README.md"):
        assert required in upload["files"]


def test_push_to_hub_subfolder(tmp_path):
    s = _make_session(tmp_path)
    with patch("huggingface_hub.HfApi", _FakeHfApi):
        s.push_to_hub(
            "user/review-runs",
            path="2026-05-18/run-a/",
            commit_message="snapshot",
            token="tok-abc",
        )
    api = _FakeHfApi.instances[0]
    [upload] = api.uploaded
    assert upload["path_in_repo"] == "2026-05-18/run-a"
    assert upload["commit_message"] == "snapshot"
    assert upload["token"] == "tok-abc"


def test_push_to_hub_accepts_extra_hub_kwargs(tmp_path):
    s = _make_session(tmp_path)
    with patch("huggingface_hub.HfApi", _FakeHfApi):
        s.push_to_hub("user/review-runs", create_pr=False)
    [upload] = _FakeHfApi.instances[0].uploaded
    assert upload["extra"] == {"create_pr": False}


def test_push_to_hub_rejects_bad_repo_id(tmp_path):
    s = _make_session(tmp_path)
    with pytest.raises(ValueError):
        s.push_to_hub("not-a-repo-id")


def test_push_to_hub_snapshot_is_consistent(tmp_path):
    """The folder uploaded must be a snapshot taken under the session lock —
    later edits to the live working_dir must not change what was uploaded."""
    s = _make_session(tmp_path)
    captured = {}

    class _RecordingApi(_FakeHfApi):
        def upload_folder(self, folder_path, **kwargs):
            captured["state"] = json.loads(
                (Path(folder_path) / "state.json").read_text()
            )
            return super().upload_folder(folder_path=folder_path, **kwargs)

    with patch("huggingface_hub.HfApi", _RecordingApi):
        s.push_to_hub("user/review-runs")
    assert captured["state"] == {"summary": "hello", "score": 5}


def _fake_snapshot_download(source_dir: Path):
    """Build a snapshot_download replacement that copies from source_dir."""

    def _impl(repo_id, repo_type, revision, token, local_dir, allow_patterns=None):
        local = Path(local_dir)
        local.mkdir(parents=True, exist_ok=True)
        for entry in source_dir.iterdir():
            target = local / entry.name
            if entry.is_dir():
                shutil.copytree(entry, target, dirs_exist_ok=True)
            else:
                shutil.copy2(entry, target)
        return str(local)

    return _impl


def test_from_hub_round_trip(tmp_path):
    src = tmp_path / "source"
    s = LabelingSession(Review, working_dir=src)
    s._submit_change("summary", "round-trip")
    s._submit_change("score", 7)

    dest = tmp_path / "from-hub"
    with patch(
        "huggingface_hub.snapshot_download", _fake_snapshot_download(src)
    ):
        s2 = LabelingSession.from_hub(
            "user/review-runs", schema=Review, working_dir=dest
        )
    assert s2.session_id == s.session_id
    assert s2.read() == {"summary": "round-trip", "score": 7}
    for required in (
        "schema.json",
        "state.json",
        "events.jsonl",
        "manifest.toml",
    ):
        assert (dest / required).exists()


def test_from_hub_rejects_bad_repo_id(tmp_path):
    with pytest.raises(ValueError):
        LabelingSession.from_hub(
            "no-slash", schema=Review, working_dir=tmp_path
        )


def test_from_hub_refuses_to_overwrite_existing(tmp_path):
    dest = tmp_path / "dest"
    LabelingSession(Review, working_dir=dest)  # seeds an artifact at dest
    with patch(
        "huggingface_hub.snapshot_download",
        _fake_snapshot_download(tmp_path),  # never reached
    ):
        with pytest.raises(WorkingDirError):
            LabelingSession.from_hub(
                "user/review-runs", schema=Review, working_dir=dest
            )


def test_from_hub_missing_artifact_errors(tmp_path):
    empty = tmp_path / "empty-source"
    empty.mkdir()
    (empty / "unrelated.txt").write_text("nothing to see")

    dest = tmp_path / "dest"
    with patch(
        "huggingface_hub.snapshot_download", _fake_snapshot_download(empty)
    ):
        with pytest.raises(CorruptArtifact):
            LabelingSession.from_hub(
                "user/review-runs", schema=Review, working_dir=dest
            )


def test_from_hub_subfolder_returns_session_at_subdir(tmp_path):
    """When the artifact lives at a subfolder in the repo, the resumed
    session's working_dir is the subfolder inside the local target dir."""
    repo_mirror = tmp_path / "repo"
    artifact_subdir = repo_mirror / "runs" / "a"
    src = LabelingSession(Review, working_dir=artifact_subdir)
    src._submit_change("summary", "subfolder")
    src._submit_change("score", 3)

    dest = tmp_path / "dest"

    def _subfolder_download(
        repo_id, repo_type, revision, token, local_dir, allow_patterns=None
    ):
        local = Path(local_dir)
        local.mkdir(parents=True, exist_ok=True)
        shutil.copytree(repo_mirror, local, dirs_exist_ok=True)
        return str(local)

    with patch("huggingface_hub.snapshot_download", _subfolder_download):
        s2 = LabelingSession.from_hub(
            "user/review-runs",
            schema=Review,
            path="runs/a",
            working_dir=dest,
        )
    assert s2.working_dir == dest / "runs" / "a"
    assert s2.read() == {"summary": "subfolder", "score": 3}

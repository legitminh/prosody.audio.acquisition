import json

import pytest

from scripts.artifacts import (
    ClipArtifact,
    artifact_for_hit,
    audio_files,
    discover_artifacts,
    query_slug,
    snippet_id,
)


def test_query_slug_replaces_spaces_and_unsafe_characters():
    assert query_slug("  some   people  ") == "some_people"
    assert query_slug("what/now?") == "what_now"


def test_query_slug_rejects_empty_query():
    with pytest.raises(ValueError):
        query_slug(" / ")


def test_snippet_id_includes_time_to_avoid_video_collisions():
    assert snippet_id("abc-123_X", 12.3456) == "abc-123_X_12346"


def test_artifact_paths_and_discovery(tmp_path):
    artifact = artifact_for_hit(
        tmp_path,
        "some people",
        {"video_id": "abc", "match_start": 12.5},
    )
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"wav")
    artifact.write_metadata({"video_id": "abc"})

    assert artifact.directory == tmp_path / "some_people" / "abc_12500"
    assert artifact.transcript_path.name == "transcript.txt"
    assert artifact.alignment_path.name == "alignment.TextGrid"
    assert json.loads(artifact.metadata_path.read_text()) == {"video_id": "abc"}
    assert discover_artifacts(tmp_path / "some_people") == [artifact]
    assert audio_files(tmp_path / "some_people") == [artifact.audio_path]


def test_audio_files_keeps_flat_layout_compatibility(tmp_path):
    old = tmp_path / "0.wav"
    old.write_bytes(b"")
    assert audio_files(tmp_path) == [old]

"""Filesystem contract for one downloaded speech snippet."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Iterable


AUDIO_NAME = "audio.wav"
TRANSCRIPT_NAME = "transcript.txt"
ALIGNMENT_NAME = "alignment.TextGrid"
METADATA_NAME = "metadata.json"


def query_slug(query: str) -> str:
    """Return a safe, stable directory name for a Filmot query."""
    slug = re.sub(r"\s+", "_", query.strip())
    slug = re.sub(r"[^\w.-]", "_", slug, flags=re.UNICODE)
    slug = re.sub(r"_+", "_", slug).strip("._")
    if not slug:
        raise ValueError("query must contain at least one filename-safe character")
    return slug


def snippet_id(video_id: str, match_start: float) -> str:
    """Identify a hit without colliding with another hit in the same video."""
    if not video_id or "/" in video_id or video_id in {".", ".."}:
        raise ValueError(f"invalid video id: {video_id!r}")
    return f"{video_id}_{round(float(match_start) * 1000)}"


@dataclass(frozen=True)
class ClipArtifact:
    directory: Path

    @property
    def audio_path(self) -> Path:
        return self.directory / AUDIO_NAME

    @property
    def transcript_path(self) -> Path:
        return self.directory / TRANSCRIPT_NAME

    @property
    def alignment_path(self) -> Path:
        return self.directory / ALIGNMENT_NAME

    @property
    def metadata_path(self) -> Path:
        return self.directory / METADATA_NAME

    def read_metadata(self) -> dict[str, Any]:
        if not self.metadata_path.is_file():
            return {}
        return json.loads(self.metadata_path.read_text(encoding="utf-8"))

    def write_metadata(self, metadata: dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        self.metadata_path.write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def artifact_for_hit(data_root: Path, query: str, hit: dict[str, Any]) -> ClipArtifact:
    directory = (
        Path(data_root)
        / query_slug(query)
        / snippet_id(str(hit["video_id"]), float(hit["match_start"]))
    )
    return ClipArtifact(directory)


def discover_artifacts(root: Path) -> list[ClipArtifact]:
    """Find immediate child directories that contain an artifact audio file."""
    root = Path(root)
    if not root.is_dir():
        return []
    return [
        ClipArtifact(path)
        for path in sorted(root.iterdir())
        if path.is_dir() and (path / AUDIO_NAME).is_file()
    ]


def audio_files(root: Path) -> list[Path]:
    """Return artifact audio, with flat WAV support for legacy utilities/tests."""
    artifacts = [artifact.audio_path for artifact in discover_artifacts(root)]
    if artifacts:
        return artifacts
    return sorted(Path(root).glob("*.wav"))


def complete_artifacts(root: Path) -> list[ClipArtifact]:
    return [
        artifact
        for artifact in discover_artifacts(root)
        if artifact.transcript_path.is_file()
        and artifact.transcript_path.read_text(encoding="utf-8").strip()
    ]


def artifact_directories(paths: Iterable[Path]) -> set[Path]:
    """Return atomic item directories represented by artifact audio paths."""
    return {
        path.parent
        for path in map(Path, paths)
        if path.name == AUDIO_NAME and (path.parent / METADATA_NAME).exists()
    }

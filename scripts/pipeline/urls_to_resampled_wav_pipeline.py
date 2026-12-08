"""Legacy URL list -> audio-only artifact directories."""

from pathlib import Path

from scripts.artifacts import ClipArtifact
from scripts.concurrent_lines_download import (
    SEPARATORS,
    concurrent_artifact_download,
    separate_by_separators,
)


def urls_to_resampled_wav_pipeline(
    source_txt: Path,
    data_root: Path,
    *,
    query: str | None = None,
) -> list[ClipArtifact]:
    """
    Import old embed-URL lists into the artifact layout.

    URL lists contain no transcript information, so these artifacts stop at
    audio.wav and cannot be aligned until transcript.txt is supplied.
    """
    query = query or source_txt.stem
    hits = []
    for line in source_txt.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        _, video_id, start, end = separate_by_separators(line.strip(), SEPARATORS)
        hits.append({
            "video_id": video_id,
            "match_start": float(start),
            "start": float(start),
            "end": float(end),
        })
    return [
        clip.artifact
        for clip in concurrent_artifact_download(query, hits, data_root)
    ]

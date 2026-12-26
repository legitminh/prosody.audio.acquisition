"""Filmot query -> durable audio/transcript artifact directories."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from scripts.artifacts import ClipArtifact, query_slug
from scripts.concurrent_lines_download import concurrent_artifact_download
from scripts.log import error
from scripts.transcription import choose_transcript, target_word_indices
from scripts.url_sourcing import search_filmot_with_transcripts


def query_to_resampled_wav_pipeline(
    query: str,
    data_root: Path = Path("data"),
    num_videos: int = 10,
    *,
    out_txt: Path | None = None,
    clip_duration: int = 16,
    lead_in: float = 3,
    transcript_selector: Callable[..., tuple[str, str]] = choose_transcript,
) -> list[ClipArtifact]:
    """
    Search Filmot, download/resample each hit, and create its transcript.
    Each clip starts lead_in seconds before the match and lasts clip_duration
    seconds.

    Results live under data_root/<query_slug>/<snippet_id> with audio.wav,
    transcript.txt and metadata.json. A failed download or transcript is
    reported and omitted from the return value while its partial directory is
    retained for diagnosis/resume.
    """
    result = search_filmot_with_transcripts(
        query,
        n=num_videos,
        clip_duration=clip_duration,
        lead_in=lead_in,
    )
    hits = result["videos"]

    if out_txt is not None:
        out_txt.parent.mkdir(parents=True, exist_ok=True)
        out_txt.write_text(
            "".join(f"{hit['url']}\n" for hit in hits),
            encoding="utf-8",
        )

    query_dir = Path(data_root) / query_slug(query)
    query_dir.mkdir(parents=True, exist_ok=True)
    downloaded = concurrent_artifact_download(query, hits, Path(data_root))
    completed: list[ClipArtifact] = []

    for clip in downloaded:
        hit = clip.hit
        artifact = clip.artifact
        provenance = {
            key: hit.get(key)
            for key in (
                "video_id",
                "title",
                "channel",
                "match_start",
                "start",
                "end",
                "url",
                "watch_url",
                "text",
            )
        }
        provenance["query"] = query
        existing_metadata = artifact.read_metadata()
        metadata = {**existing_metadata, **provenance}
        metadata.pop("error", None)

        if (
            artifact.transcript_path.is_file()
            and artifact.transcript_path.read_text(encoding="utf-8").strip()
        ):
            metadata["status"] = (
                existing_metadata.get("status", "transcribed")
                if artifact.alignment_path.is_file()
                else "transcribed"
            )
            metadata["target_word_indices"] = target_word_indices(
                artifact.transcript_path.read_text(encoding="utf-8"), query
            )
            artifact.write_metadata(metadata)
            completed.append(artifact)
            continue

        metadata["status"] = "downloaded"
        artifact.write_metadata(metadata)

        try:
            transcript, source = transcript_selector(
                audio_path=artifact.audio_path,
                query=query,
                clip_start=float(hit["start"]),
                clip_end=float(hit["end"]),
                tracks=hit.get("subtitle_tracks", []),
            )
        except Exception as exc:
            metadata.update({"status": "transcription_failed", "error": str(exc)})
            artifact.write_metadata(metadata)
            error(f"transcription failed for {artifact.directory.name}: {exc}")
            continue

        artifact.transcript_path.write_text(transcript.strip() + "\n", encoding="utf-8")
        metadata.update({
            "status": "transcribed",
            "transcript_source": source,
            "target_word_indices": target_word_indices(transcript, query),
        })
        artifact.write_metadata(metadata)
        completed.append(artifact)

    return completed

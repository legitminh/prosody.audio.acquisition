"""
Concurrent download of YouTube video segments based on a list of lines.
Each line contains a YouTube embed URL with start and end times.
The downloaded segments are saved to the output directory and then resampled.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tqdm import tqdm

from scripts.download_segment import download_youtube_segment
from scripts.artifacts import ClipArtifact, artifact_for_hit
from scripts.log import error, warn
from scripts.resample import resample


SEPARATORS = [
    "https://www.youtube.com/embed/",
    "?start=",
    "&end="
]


@dataclass(frozen=True)
class DownloadedClip:
    artifact: ClipArtifact
    hit: dict[str, Any]

def separate_by_separators(line, sep):
    for i, v in enumerate(sep):
        index = line.find(v)
        yield line[:index]
        line = line[index+len(v):]
    yield line

def concurrent_lines_download(lines, resampled_out: Path) -> list[Path]:
    """
    Download every non-blank line as <index>.wav in resampled_out, then resample
    only the clips downloaded by this call. A failed clip is reported and skipped.
    Returns the paths of the clips that made it through.
    """
    resampled_out.mkdir(parents=True, exist_ok=True)
    lines = [line.strip() for line in lines if line.strip()]

    downloaded = []
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {}
        for i, line in enumerate(lines):
            _, code, start, end = separate_by_separators(line, SEPARATORS)
            output = resampled_out / str(i)
            future = executor.submit(
                download_youtube_segment,
                video_url=f"https://www.youtube.com/watch?v={code}",
                start_time=int(start),
                end_time=int(end),
                output=str(output),
            )
            futures[future] = output.with_suffix(".wav")

        for future in tqdm(as_completed(futures), total=len(futures), desc="Download", unit="clip"):
            try:
                for message in future.result():
                    warn(message)
                downloaded.append(futures[future])
            except Exception as e:
                error(f"download failed for {futures[future].name}: {e}")

    resampled = []
    for path in tqdm(sorted(downloaded), desc="Resample", unit="clip"):
        try:
            resample(path, resampled_out)
            resampled.append(path)
        except Exception as e:
            # never leave a clip in the folder that is not 16 kHz mono
            path.unlink(missing_ok=True)
            error(f"resample failed for {path.name}: {e}")
    return resampled


def concurrent_artifact_download(
    query: str,
    hits: list[dict[str, Any]],
    data_root: Path,
) -> list[DownloadedClip]:
    """
    Download Filmot hits into atomic item directories and normalize each file
    to 16 kHz mono. Existing audio is reused so interrupted runs can resume.
    """
    completed: list[DownloadedClip] = []
    pending: dict[Any, DownloadedClip] = {}

    with ThreadPoolExecutor(max_workers=4) as executor:
        for hit in hits:
            artifact = artifact_for_hit(data_root, query, hit)
            artifact.directory.mkdir(parents=True, exist_ok=True)
            clip = DownloadedClip(artifact, hit)

            if artifact.audio_path.is_file():
                metadata = artifact.read_metadata()
                if (metadata.get("start"), metadata.get("end")) in {
                    (None, None),
                    (hit["start"], hit["end"]),
                }:
                    completed.append(clip)
                    continue
                # The clip window changed: the audio and everything derived from it is stale.
                for path in (artifact.audio_path, artifact.transcript_path, artifact.alignment_path):
                    path.unlink(missing_ok=True)

            output_without_suffix = artifact.audio_path.with_suffix("")
            future = executor.submit(
                download_youtube_segment,
                video_url=f"https://www.youtube.com/watch?v={hit['video_id']}",
                start_time=float(hit["start"]),
                end_time=float(hit["end"]),
                output=str(output_without_suffix),
            )
            pending[future] = clip

        for future in tqdm(
            as_completed(pending),
            total=len(pending),
            desc="Download",
            unit="clip",
        ):
            clip = pending[future]
            try:
                for message in future.result():
                    warn(message)
                resample(clip.artifact.audio_path, clip.artifact.audio_path)
                completed.append(clip)
            except Exception as exc:
                clip.artifact.audio_path.unlink(missing_ok=True)
                # Record why the folder has no audio; a re-run retries it.
                hit = clip.hit
                clip.artifact.write_metadata({
                    **clip.artifact.read_metadata(),
                    **{key: hit.get(key) for key in ("video_id", "match_start", "start", "end", "url")},
                    "query": query,
                    "status": "download_failed",
                    "error": str(exc),
                })
                error(f"download failed for {clip.artifact.directory.name}: {exc}")

    return sorted(completed, key=lambda clip: clip.artifact.directory.name)

"""MFA alignment for snippet artifact directories."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from praatio import textgrid

from scripts.artifacts import ClipArtifact, complete_artifacts
from scripts.log import error


DEFAULT_MODEL = "MontrealCorpusTools/english_mfa"
DEFAULT_CONDA_ENV = "aligner"
# MFA's defaults (10/40) drop clips whose transcript runs past the 16 s audio,
# e.g. caption cues that straddle the clip boundary.
BEAM = 100
RETRY_BEAM = 400


@dataclass(frozen=True)
class TimeSpan:
    start: float
    end: float


@dataclass(frozen=True)
class AlignmentResult:
    audio_path: Path
    textgrid_path: Path
    spans: tuple[TimeSpan, ...]


def find_phrase_spans(textgrid_path: Path, focus_text: str) -> list[TimeSpan]:
    target_words = focus_text.casefold().split()
    if not target_words:
        raise ValueError("focus_text must contain at least one word")

    grid = textgrid.openTextgrid(str(textgrid_path), includeEmptyIntervals=False)
    if "words" not in grid.tierNames:
        raise ValueError(f"{textgrid_path} has no 'words' tier; found {grid.tierNames}")
    word_tier = grid.getTier("words")
    if not isinstance(word_tier, textgrid.IntervalTier):
        raise ValueError(f"The 'words' tier in {textgrid_path} is not an interval tier")

    words = word_tier.entries
    size = len(target_words)
    spans: list[TimeSpan] = []
    for index in range(len(words) - size + 1):
        window = words[index:index + size]
        if [interval.label.casefold() for interval in window] == target_words:
            spans.append(TimeSpan(window[0].start, window[-1].end)) # type: ignore
    return spans


def _run_mfa(
    corpus_dir: Path,
    output_dir: Path,
    *,
    model: str,
    conda_env: str,
) -> None:
    conda = shutil.which("conda")
    if conda is None:
        raise RuntimeError(
            f"Could not find conda; MFA is expected in the {conda_env!r} environment"
        )
    command = [
        conda,
        "run",
        "--no-capture-output",
        "-n",
        conda_env,
        "mfa",
        "align_hf",
        str(corpus_dir),
        model,
        str(output_dir),
        "--use_g2p",
        "--single_speaker",
        "--fine_tune",
        "--beam",
        str(BEAM),
        "--retry_beam",
        str(RETRY_BEAM),
        "--clean",
        "--overwrite",
    ]
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"MFA alignment failed with exit code {error.returncode}") from error


def mfa_pipeline(
    items_dir: Path,
    focus_text: str,
    *,
    model: str = DEFAULT_MODEL,
    conda_env: str = DEFAULT_CONDA_ENV,
) -> list[AlignmentResult]:
    """
    Align all complete snippet artifacts beneath items_dir.

    A temporary MFA corpus is built from each item's audio.wav and
    transcript.txt. Final TextGrids are copied back as alignment.TextGrid.
    MFA skips utterances it cannot align; those items are reported, marked
    "alignment_failed" in their metadata and left out of the results.
    """
    if not focus_text.split():
        raise ValueError("focus_text must contain at least one word")
    artifacts = complete_artifacts(items_dir)
    if not artifacts:
        raise ValueError(f"No audio.wav/transcript.txt artifact pairs found in {items_dir}")

    results_by_directory: dict[Path, AlignmentResult] = {}
    pending: list[ClipArtifact] = []
    for artifact in artifacts:
        inputs_modified = max(
            artifact.audio_path.stat().st_mtime_ns,
            artifact.transcript_path.stat().st_mtime_ns,
        )
        if (
            artifact.alignment_path.is_file()
            and artifact.alignment_path.stat().st_mtime_ns >= inputs_modified
        ):
            spans = tuple(find_phrase_spans(artifact.alignment_path, focus_text))
            results_by_directory[artifact.directory] = AlignmentResult(
                artifact.audio_path,
                artifact.alignment_path,
                spans,
            )
        else:
            pending.append(artifact)

    if not pending:
        return [
        results_by_directory[artifact.directory]
        for artifact in artifacts
        if artifact.directory in results_by_directory
    ]

    with tempfile.TemporaryDirectory(prefix="prosody-mfa-") as temporary:
        temporary_root = Path(temporary)
        corpus_dir = temporary_root / "corpus"
        output_dir = temporary_root / "aligned"
        corpus_dir.mkdir()
        output_dir.mkdir()
        by_stem: dict[str, ClipArtifact] = {}

        for index, artifact in enumerate(pending):
            # MFA can interpret underscores and other separators in source
            # filenames as speaker/corpus structure. Neutral temporary IDs
            # provide an unambiguous round trip back to each artifact.
            stem = f"item{index:06d}"
            by_stem[stem] = artifact
            audio_link = corpus_dir / f"{stem}.wav"
            try:
                os.symlink(artifact.audio_path.resolve(), audio_link)
            except OSError:
                shutil.copy2(artifact.audio_path, audio_link)
            shutil.copy2(artifact.transcript_path, corpus_dir / f"{stem}.lab")

        _run_mfa(corpus_dir, output_dir, model=model, conda_env=conda_env)
        for stem, artifact in by_stem.items():
            candidates = list(output_dir.rglob(f"{stem}.TextGrid"))
            metadata = artifact.read_metadata()
            if len(candidates) != 1:
                message = f"MFA created {len(candidates)} TextGrids; expected exactly one"
                metadata.update({"status": "alignment_failed", "error": message})
                metadata.pop("target_spans", None)
                artifact.write_metadata(metadata)
                error(f"alignment failed for {artifact.directory.name}: {message}")
                continue
            shutil.copy2(candidates[0], artifact.alignment_path)
            spans = tuple(find_phrase_spans(artifact.alignment_path, focus_text))

            metadata.pop("error", None)
            metadata.update({
                "status": "aligned" if spans else "aligned_target_missing",
                "alignment_model": model,
                "target_spans": [
                    {"start": span.start, "end": span.end}
                    for span in spans
                ],
            })
            artifact.write_metadata(metadata)
            results_by_directory[artifact.directory] = AlignmentResult(
                artifact.audio_path,
                artifact.alignment_path,
                spans,
            )

    return [
        results_by_directory[artifact.directory]
        for artifact in artifacts
        if artifact.directory in results_by_directory
    ]

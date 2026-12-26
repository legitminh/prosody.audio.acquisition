"""
Score the meaning of each focus-text occurrence in snippet artifact transcripts.

The scoring technique is pluggable: semantic_pipeline accepts any
SemanticExtractor, such as OllamaExtractor or a future linear probe.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, Sequence

from tqdm import tqdm

from scripts.artifacts import ClipArtifact, complete_artifacts
from scripts.log import error
from scripts.transcription import target_word_indices


SCORES_KEY = "semantic_scores"


@dataclass(frozen=True)
class TargetContext:
    """One occurrence of the focus text and the transcript window around it."""

    artifact: ClipArtifact
    focus_text: str
    # [start, end) of the occurrence in transcript.split().
    word_start: int
    word_end: int
    # The transcript with every other occurrence, and everything beyond it, cut away.
    context: str
    # Index in transcript.split() of the first word of context.
    context_start: int = 0

    @property
    def context_words(self) -> list[str]:
        return self.context.split()

    @property
    def focus_in_context(self) -> tuple[int, int]:
        """[start, end) of the occurrence in context_words."""
        return self.word_start - self.context_start, self.word_end - self.context_start


@dataclass(frozen=True)
class SemanticScore:
    # None when the extractor could not produce a score for this target.
    score: float | None
    # Extra per-target output worth keeping, such as a raw model response.
    details: dict[str, Any] = field(default_factory=dict)


class SemanticExtractor(Protocol):
    """
    A scoring technique. name keys its results in metadata.json, so results
    from different techniques or models sit side by side.
    """

    name: str

    def __call__(self, targets: Sequence[TargetContext]) -> list[SemanticScore]:
        """Return exactly one score per target, in order."""
        ...


def context_bounds(spans: Sequence[dict[str, int]], index: int, size: int) -> tuple[int, int]:
    """
    [start, end) word window strictly between the neighbouring occurrences of
    spans[index], so the window holds exactly one occurrence of the focus text.
    """
    start = spans[index - 1]["end"] if index > 0 else 0
    end = spans[index + 1]["start"] if index + 1 < len(spans) else size
    return start, end


def trim_to_target(words: Sequence[str], spans: Sequence[dict[str, int]], index: int) -> str:
    start, end = context_bounds(spans, index, len(words))
    return " ".join(words[start:end])


def target_contexts(artifact: ClipArtifact, focus_text: str) -> list[TargetContext]:
    """
    Build one context per focus-text occurrence. Word indices come from
    metadata.json and are recomputed (and saved) when missing.
    """
    transcript = artifact.transcript_path.read_text(encoding="utf-8")
    metadata = artifact.read_metadata()
    spans = metadata.get("target_word_indices")
    if spans is None:
        spans = target_word_indices(transcript, focus_text)
        metadata["target_word_indices"] = spans
        artifact.write_metadata(metadata)
    words = transcript.split()
    return [
        TargetContext(
            artifact=artifact,
            focus_text=focus_text,
            word_start=span["start"],
            word_end=span["end"],
            context=trim_to_target(words, spans, index),
            context_start=context_bounds(spans, index, len(words))[0],
        )
        for index, span in enumerate(spans)
    ]


def semantic_pipeline(
    items_dir: Path,
    focus_text: str,
    extractor: SemanticExtractor,
    *,
    overwrite: bool = False,
) -> dict[Path, list[SemanticScore]]:
    """
    Score every focus-text occurrence in the artifacts beneath items_dir.

    Scores are written to metadata.json under semantic_scores[extractor.name],
    one entry per occurrence in transcript order. Artifacts that already have
    scores from this extractor are skipped unless overwrite is set. Returns
    the new scores by artifact directory.
    """
    if not focus_text.split():
        raise ValueError("focus_text must contain at least one word")
    artifacts = complete_artifacts(items_dir)
    if not artifacts:
        raise ValueError(f"No audio.wav/transcript.txt artifact pairs found in {items_dir}")

    results: dict[Path, list[SemanticScore]] = {}
    for artifact in tqdm(artifacts, desc="Semantics", unit="clip"):
        if not overwrite and extractor.name in artifact.read_metadata().get(SCORES_KEY, {}):
            continue
        targets = target_contexts(artifact, focus_text)
        try:
            scores = extractor(targets)
            if len(scores) != len(targets):
                raise RuntimeError(f"extractor returned {len(scores)} scores for {len(targets)} targets")
        except Exception as exc:
            error(f"semantic extraction failed for {artifact.directory.name}: {exc}")
            continue

        metadata = artifact.read_metadata()
        metadata.setdefault(SCORES_KEY, {})[extractor.name] = [
            {
                "start": target.word_start,
                "end": target.word_end,
                "score": score.score,
                **score.details,
            }
            for target, score in zip(targets, scores)
        ]
        artifact.write_metadata(metadata)
        results[artifact.directory] = scores
    return results


def main() -> None:
    from scripts.semantics.ollama_extractor import DEFAULT_QUESTION, OllamaExtractor

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("items_dir", type=Path, help="folder of artifact folders, e.g. data/some_people")
    parser.add_argument("focus_text")
    parser.add_argument("--model", required=True, help="Ollama model, e.g. qwen3:8b")
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    parser.add_argument("--host", default="http://localhost:11434")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    extractor = OllamaExtractor(args.model, question=args.question, host=args.host)
    results = semantic_pipeline(args.items_dir, args.focus_text, extractor, overwrite=args.overwrite)
    scored = sum(score.score is not None for scores in results.values() for score in scores)
    print(f"Scored {scored} occurrences in {len(results)} clips with {extractor.name}")


if __name__ == "__main__":
    main()

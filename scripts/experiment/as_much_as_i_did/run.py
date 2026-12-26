"""
"as much as I did" experiment: download clips, transcribe and align them, ask
Ollama models to rate the degree of subject difference, and export a sheet
for checking the ratings by hand.

    uv run python -m scripts.experiment.as_much_as_i_did.run
    uv run python -m scripts.experiment.as_much_as_i_did.run --lead-in 5 --clip-duration 20
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
import re

from scripts.artifacts import complete_artifacts, query_slug
from scripts.log import error
from scripts.mfa.mfa_pipeline import mfa_pipeline
from scripts.pipeline.query_to_resampled_wav_pipeline import query_to_resampled_wav_pipeline
from scripts.semantics.ollama_extractor import OllamaExtractor
from scripts.semantics.semantic_pipeline import (
    SCORES_KEY,
    TargetContext,
    semantic_pipeline,
    target_contexts,
)
from scripts.transcription import normalized_words


QUERY = "much as i did"
FOCUS_WORD = "i"
PROMPT_PATH = Path(__file__).with_name("prompt.txt")
RATINGS_NAME = "ratings.csv"
DEFAULT_MODELS = ("qwen3:8b", "gemma4:latest")


def mark_focus(target: TargetContext) -> str:
    """The context with the subject of the occurrence wrapped as \\focus[...]."""
    words = target.context_words
    start, end = target.focus_in_context
    for index in range(start, end):
        if FOCUS_WORD in normalized_words(words[index]):
            words[index] = f"\\focus[{words[index]}]"
            break
    return " ".join(words)


def build_prompt(target: TargetContext) -> str:
    return PROMPT_PATH.read_text(encoding="utf-8").replace("{context}", mark_focus(target))


def extractor_name(model: str) -> str:
    return f"as_much_as_i_did:ollama:{model}"


def explanation(response: str) -> str:
    match = re.search(r"explanation:\s*(.+)", response, re.IGNORECASE)
    return match.group(1).strip() if match else response.strip()


def export_ratings(items_dir: Path, models: list[str]) -> Path:
    """
    One row per occurrence, with human_rating/notes columns to fill in. Values
    already entered in an existing sheet are carried over.
    """
    path = items_dir / RATINGS_NAME
    entered: dict[tuple[str, str], dict[str, str]] = {}
    if path.is_file():
        with path.open(encoding="utf-8", newline="") as file:
            for old in csv.DictReader(file):
                entered[(old.get("clip", ""), old.get("word_start", ""))] = old
    rows = []
    for artifact in complete_artifacts(items_dir):
        metadata = artifact.read_metadata()
        scores = metadata.get(SCORES_KEY, {})
        for index, target in enumerate(target_contexts(artifact, QUERY)):
            row = {
                "clip": artifact.directory.name,
                "watch_url": metadata.get("watch_url", ""),
                "transcript_source": metadata.get("transcript_source", ""),
                "word_start": target.word_start,
                "context": mark_focus(target),
            }
            for model in models:
                entries = scores.get(extractor_name(model), [])
                entry = entries[index] if index < len(entries) else {}
                row[f"{model} rating"] = entry.get("score", "")
                row[f"{model} explanation"] = explanation(entry.get("response", ""))
            old = entered.get((row["clip"], str(row["word_start"])), {})
            row["human_rating"] = old.get("human_rating", "")
            row["notes"] = old.get("notes", "")
            rows.append(row)

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]) if rows else ["clip"])
        writer.writeheader()
        writer.writerows(rows)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--num-videos", type=int, default=20)
    parser.add_argument("--clip-duration", type=int, default=16, help="clip length in seconds")
    parser.add_argument("--lead-in", type=float, default=8, help="seconds of audio before the match")
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS))
    parser.add_argument("--skip-download", action="store_true", help="only rate the clips already on disk")
    parser.add_argument("--skip-alignment", action="store_true")
    parser.add_argument("--timeout", type=float, default=300, help="seconds to wait for each model answer")
    parser.add_argument("--overwrite", action="store_true", help="re-rate clips that already have ratings")
    args = parser.parse_args()

    items_dir = args.data_root / query_slug(QUERY)
    if not args.skip_download:
        query_to_resampled_wav_pipeline(
            QUERY,
            data_root=args.data_root,
            num_videos=args.num_videos,
            clip_duration=args.clip_duration,
            lead_in=args.lead_in,
        )
    if not args.skip_alignment:
        try:
            mfa_pipeline(items_dir, QUERY)
        except Exception as exc:  # ratings only need transcripts
            error(f"alignment skipped: {exc}")

    for model in args.models:
        extractor = OllamaExtractor(
            model,
            prompt_builder=build_prompt,
            name=extractor_name(model),
            timeout=args.timeout,
        )
        semantic_pipeline(items_dir, QUERY, extractor, overwrite=args.overwrite)

    path = export_ratings(items_dir, args.models)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()

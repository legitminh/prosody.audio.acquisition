"""
"as much as I did" experiment: download clips, transcribe and align them, ask
Ollama models whether the subject changes, and export a sheet for checking the
labels by hand. Labels are saved in each clip folder as subject_difference.json.

    uv run python -m scripts.experiment.as_much_as_i_did.run
    uv run python -m scripts.experiment.as_much_as_i_did.run --lead-in 5 --clip-duration 20
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re
from typing import Any

from tqdm import tqdm

from scripts.artifacts import ClipArtifact, complete_artifacts, query_slug
from scripts.log import error
from scripts.mfa.mfa_pipeline import mfa_pipeline
from scripts.pipeline.query_to_resampled_wav_pipeline import query_to_resampled_wav_pipeline
from scripts.semantics.ollama_extractor import OllamaExtractor, build_prompt
from scripts.semantics.semantic_pipeline import target_contexts


QUERY = "much as i did"
PROMPT_PATH = Path(__file__).with_name("prompt.txt")
LABELS_NAME = "subject_difference.json"
SHEET_NAME = "subject_difference.csv"
LABELS = ("same", "overlap", "different", "unclear")
DEFAULT_MODELS = ("qwen3:8b", "gemma4:latest")
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


def parse_response(response: str) -> dict[str, str | None]:
    """Read the reply format in prompt.txt. label is None if it is missing or not in LABELS."""
    answer = _THINK_BLOCK.sub("", response)

    def value(key: str) -> str | None:
        match = re.search(rf"^[ \t*]*{key}[ \t*]*:[ \t*]*(.+)$", answer, re.IGNORECASE | re.MULTILINE)
        return match.group(1).strip(" \t\r*") if match else None

    label = (value("label") or "").lower().rstrip(".")
    return {
        "label": label if label in LABELS else None,
        "compared_subject": value("compared_subject"),
        "explanation": value("explanation"),
    }


def read_labels(artifact: ClipArtifact) -> dict[str, list[dict[str, Any]]]:
    """Return {model: [one entry per occurrence]} from the clip folder."""
    path = artifact.directory / LABELS_NAME
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def write_labels(artifact: ClipArtifact, labels: dict[str, list[dict[str, Any]]]) -> None:
    (artifact.directory / LABELS_NAME).write_text(
        json.dumps(labels, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )


def label_clips(items_dir: Path, extractor: OllamaExtractor, *, overwrite: bool = False) -> None:
    """
    Label every occurrence in every clip and save it beside the clip's audio.
    Clips are skipped if this model already answered the exact same prompts, so
    editing prompt.txt or a transcript relabels what it affects.
    """
    artifacts = complete_artifacts(items_dir)
    if not artifacts:
        raise ValueError(f"No audio.wav/transcript.txt artifact pairs found in {items_dir}")
    for artifact in tqdm(artifacts, desc=extractor.model, unit="clip"):
        targets = target_contexts(artifact, QUERY)
        prompts = [build_prompt(target, extractor.question) for target in targets]
        labels = read_labels(artifact)
        done = labels.get(extractor.model)
        if not overwrite and done is not None and [entry["prompt"] for entry in done] == prompts:
            continue
        try:
            answers = extractor(targets)
        except Exception as exc:
            error(f"labelling failed for {artifact.directory.name}: {exc}")
            # Don't let labels from an earlier prompt pass for this run's.
            if labels.pop(extractor.model, None) is not None:
                write_labels(artifact, labels)
            continue
        labels[extractor.model] = [
            {
                "start": target.word_start,
                "end": target.word_end,
                **parse_response(answer.details["response"]),
                **answer.details,
            }
            for target, answer in zip(targets, answers)
        ]
        write_labels(artifact, labels)


def export_sheet(items_dir: Path, models: list[str]) -> Path:
    """
    One row per occurrence, with human_label/notes columns to fill in. Values
    already entered in an existing sheet are carried over.
    """
    path = items_dir / SHEET_NAME
    entered: dict[tuple[str, str], dict[str, str]] = {}
    if path.is_file():
        with path.open(encoding="utf-8", newline="") as file:
            for old in csv.DictReader(file):
                entered[(old.get("clip", ""), old.get("word_start", ""))] = old
    rows = []
    for artifact in complete_artifacts(items_dir):
        metadata = artifact.read_metadata()
        labels = read_labels(artifact)
        for target in target_contexts(artifact, QUERY):
            row = {
                "clip": artifact.directory.name,
                "watch_url": metadata.get("watch_url", ""),
                "transcript_source": metadata.get("transcript_source", ""),
                "word_start": target.word_start,
                "transcript": target.marked_transcript,
            }
            for model in models:
                entry = next(
                    (entry for entry in labels.get(model, []) if entry["start"] == target.word_start), {},
                )
                for key in ("label", "compared_subject", "explanation"):
                    row[f"{model} {key}"] = entry.get(key) or ""
            old = entered.get((row["clip"], str(row["word_start"])), {})
            row["human_label"] = old.get("human_label", "")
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
    parser.add_argument("--skip-download", action="store_true", help="only label the clips already on disk")
    parser.add_argument("--skip-alignment", action="store_true")
    parser.add_argument("--timeout", type=float, default=300, help="seconds to wait for each model answer")
    parser.add_argument("--overwrite", action="store_true", help="relabel clips even if the prompt is unchanged")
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
        except Exception as exc:  # labels only need transcripts
            error(f"alignment skipped: {exc}")

    question = PROMPT_PATH.read_text(encoding="utf-8").strip()
    for model in args.models:
        extractor = OllamaExtractor(model, question=question, timeout=args.timeout)
        label_clips(items_dir, extractor, overwrite=args.overwrite)

    path = export_sheet(items_dir, args.models)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()

# /// script
# requires-python = "==3.12.*"
# dependencies = [
#     "emphases==0.0.2",
#     "ninja",
#     "scipy",
#     "setuptools",
#     "six",
#     "torbi==1.4.1",
#     "torch==2.11.*",
#     "torchaudio==2.11.*",
#     "tqdm",
# ]
# ///
"""
Score the prominence of every word in each aligned clip with the emphases
package (Morrison et al. 2024) and save it in the clip folder as emphases.json.

    uv run --script scripts/experiment/as_much_as_i_did/score_prominence.py

emphases needs an older torch than this project, so the block above gives this
script its own environment. Run it with --script, not -m.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import emphases
import pypar
from scipy.io import wavfile
import torch
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from scripts.artifacts import ClipArtifact, discover_artifacts  # noqa: E402


SCORES_NAME = "emphases.json"


def score_words(artifact: ClipArtifact) -> list[dict[str, object]]:
    alignment = pypar.Alignment(str(artifact.alignment_path))
    # emphases' own loader needs torchcodec; the clips are 16-bit mono WAV.
    sample_rate, samples = wavfile.read(artifact.audio_path)
    if samples.dtype != "int16" or samples.ndim != 1:
        raise ValueError(f"expected 16-bit mono audio, got {samples.dtype} {samples.shape}")
    audio = torch.tensor(samples / 32768, dtype=torch.float32)[None]
    scores = emphases.from_alignment_and_audio(alignment, audio, sample_rate)[0].tolist()
    if len(scores) != len(alignment):
        raise RuntimeError(f"{len(scores)} scores for {len(alignment)} words")
    return [
        {"word": str(word), "start": word.start(), "end": word.end(), "prominence": score}
        for word, score in zip(alignment, scores)
        if str(word) not in ("", pypar.SILENCE)  # MFA writes pauses as empty words
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--items-dir", type=Path, default=Path("data/much_as_i_did"))
    parser.add_argument("--overwrite", action="store_true", help="rescore clips that already have scores")
    args = parser.parse_args()

    aligned = [a for a in discover_artifacts(args.items_dir) if a.alignment_path.is_file()]
    if not aligned:
        raise SystemExit(f"No aligned clips found in {args.items_dir}")
    scored = 0
    for artifact in tqdm(aligned, desc="emphases", unit="clip"):
        path = artifact.directory / SCORES_NAME
        # Rescore if the clip was re-aligned after it was scored.
        if not args.overwrite and path.is_file() and path.stat().st_mtime >= artifact.alignment_path.stat().st_mtime:
            continue
        try:
            words = score_words(artifact)
        except Exception as exc:
            print(f"scoring failed for {artifact.directory.name}: {exc}", file=sys.stderr)
            path.unlink(missing_ok=True)
            continue
        path.write_text(json.dumps({"words": words}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        scored += 1
    print(f"Scored {scored} of {len(aligned)} aligned clips")


if __name__ == "__main__":
    main()

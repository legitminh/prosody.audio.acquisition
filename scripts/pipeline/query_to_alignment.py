"""
End-to-end Filmot query -> audio, transcript and MFA TextGrid artifacts.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from scripts.artifacts import query_slug
from scripts.mfa.mfa_pipeline import AlignmentResult, mfa_pipeline
from scripts.pipeline.query_to_resampled_wav_pipeline import (
    query_to_resampled_wav_pipeline,
)


def query_to_alignment(
    query: str,
    *,
    num_videos: int = 10,
    data_root: Path = Path("data"),
    clip_duration: int = 16,
    lead_in: float = 3,
) -> list[AlignmentResult]:
    artifacts = query_to_resampled_wav_pipeline(
        query,
        data_root=data_root,
        num_videos=num_videos,
        clip_duration=clip_duration,
        lead_in=lead_in,
    )
    if not artifacts:
        return []
    return mfa_pipeline(Path(data_root) / query_slug(query), query)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--num-videos", type=int, default=10)
    parser.add_argument("--data-root", type=Path, default=Path("data"))
    parser.add_argument("--clip-duration", type=int, default=16, help="clip length in seconds")
    parser.add_argument("--lead-in", type=float, default=3, help="seconds of audio before the match")
    args = parser.parse_args()

    results = query_to_alignment(
        args.query,
        num_videos=args.num_videos,
        data_root=args.data_root,
        clip_duration=args.clip_duration,
        lead_in=args.lead_in,
    )
    found = sum(bool(result.spans) for result in results)
    print(f"Aligned {len(results)} clips for {args.query!r}; the phrase was found in {found}")


if __name__ == "__main__":
    main()

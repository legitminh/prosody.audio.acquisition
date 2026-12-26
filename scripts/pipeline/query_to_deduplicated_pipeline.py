"""
uv run -m scripts.pipeline.query_to_deduplicated_pipeline
"""
from pathlib import Path

from scripts.deduplication.remove_duplicates_from_panako_out import remove_duplicates_from_panako_out
from scripts.deduplication.panako_find_duplicates import panako_find_duplicates
from scripts.pipeline.query_to_resampled_wav_pipeline import query_to_resampled_wav_pipeline
from scripts.artifacts import audio_files, query_slug


def query_to_deduplicated_pipeline(
    query: str,
    num_videos: int,
    data_root: Path = Path("data"),
) -> None:
    query_to_resampled_wav_pipeline(query, data_root=data_root, num_videos=num_videos)
    out = Path(data_root) / query_slug(query)
    result = panako_find_duplicates(out)
    removed = remove_duplicates_from_panako_out(result)
    result.unlink()
    kept = len(audio_files(out))
    print(f"Kept {kept} clips, removed {len(removed)} duplicates in {out}")

if __name__ == "__main__":
    query = "I am going to"
    num_videos = 100
    query_to_deduplicated_pipeline(query, num_videos)

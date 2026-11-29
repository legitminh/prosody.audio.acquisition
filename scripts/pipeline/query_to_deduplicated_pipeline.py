"""
uv run -m scripts.pipeline.query_to_deduplicated_pipeline
"""
from pathlib import Path

from scripts.remove_duplicates_from_panako_out import remove_duplicates_from_panako_out
from scripts.panako_find_duplicates import panako_find_duplicates
from scripts.pipeline.query_to_resampled_wav_pipeline import query_to_resampled_wav_pipeline


def query_to_deduplicated_pipeline(query: str, num_videos, out: Path) -> None:
    query_to_resampled_wav_pipeline(query, None, out, num_videos=num_videos)
    result = panako_find_duplicates(out)
    removed = remove_duplicates_from_panako_out(result)
    result.unlink()
    kept = sum(1 for _ in out.glob("*.wav"))
    print(f"Kept {kept} clips, removed {len(removed)} duplicates in {out}")

if __name__ == "__main__":
    query = "I am going to"
    num_videos = 100
    out = Path("16KHz/wav/i_am_going_to")
    query_to_deduplicated_pipeline(query, num_videos, out)

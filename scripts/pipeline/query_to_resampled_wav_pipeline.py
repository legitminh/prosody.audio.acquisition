from pathlib import Path

from scripts.url_sourcing import search_filmot
import scripts.concurrent_lines_download as concurrent_lines_download

def query_to_resampled_wav_pipeline(query: str, out_txt: Path | None, resampled_out: Path, num_videos: int = 10) -> None:
    """
    Pipeline to convert a query to resampled WAV files.
    1. Search for videos on Filmot based on the query.
    2. Download the video segments using concurrent_lines_download.
    3. Resample the downloaded segments.
    """
    dict_line = search_filmot(query, n=num_videos)
    lines = list(i["url"] for i in dict_line["videos"])
    # save the list into out_txt for debug
    if out_txt is not None:
        with out_txt.open("w") as f:
            for line in lines:
                f.write(line + "\n")
    concurrent_lines_download.concurrent_lines_download(lines, resampled_out)

    
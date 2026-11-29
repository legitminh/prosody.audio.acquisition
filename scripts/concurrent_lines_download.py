"""
Concurrent download of YouTube video segments based on a list of lines.
Each line contains a YouTube embed URL with start and end times.
The downloaded segments are saved to the output directory and then resampled.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from tqdm import tqdm

from scripts.download_segment import download_youtube_segment
from scripts.log import error, warn
from scripts.resample import resample


SEPARATORS = [
    "https://www.youtube.com/embed/",
    "?start=",
    "&end="
]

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

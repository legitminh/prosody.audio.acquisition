"""
Various methods to download a segment from a YouTube video.
"""

def download_youtube_segment_library(video_url, start_time, end_time, output):
    import yt_dlp.utils
    import yt_dlp
    """
    Downloads a specific segment of a YouTube video.
    
    :param video_url: Full URL of the YouTube video.
    :param start_time: Start time of the segment in seconds (int/float) or "HH:MM:SS" format.
    :param end_time: End time of the segment in seconds (int/float) or "HH:MM:SS" format.
    :param output: The path to the output file (excluding extension).
    """
    
    # Configure yt-dlp options to download only the requested segment
    ydl_opts = {
        'format': 'bestvideo+bestaudio/best',
        'merge_output_format': 'wav',
        'outtmpl': f'{output}.%(ext)s',
        # download_ranges expects a list of dicts with start_time and end_time
        'download_ranges': lambda info, ctx: [{
            'start_time': start_time,
            'end_time': end_time,
            'title': info.get('title', 'segment')
        }],
        # Required parameter for download_ranges to work seamlessly
        'force_keyframes_at_cuts': True, 
    }

    try:
        print(f"Initializing download for segment: {start_time} to {end_time}...")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl: # type: ignore[arg-type]
            ydl.download([video_url])
        print("Download completed successfully!")
    except Exception as e:
        print(f"An error occurred: {e}")

def download_youtube_segment_cli(video_url, start_time, end_time, output) -> list[str]:
    """
    yt-dlp -x --audio-format wav --download-sections "*150-160" -o "my_audio_clip.%(ext)s" "https://www.youtube.com/watch?v=yLhX3goJgPs"

    Runs quietly and returns yt-dlp's warnings, with the video id stripped so
    the same warning from different videos reads the same.
    Raises RuntimeError with yt-dlp's errors if the download fails.
    """
    import re
    import subprocess
    import sys
    from pathlib import Path

    Path(output).parent.mkdir(parents=True, exist_ok=True)
    process = subprocess.run(
        [
            # the project's pinned yt-dlp, not whichever one is on PATH
            sys.executable, "-m", "yt_dlp",
            "--quiet",
            "--no-progress",
            # a re-run replaces old clips instead of skipping them
            "--force-overwrites",
            # cut exactly at start/end instead of the nearest keyframes
            "--force-keyframes-at-cuts",
            "-x",
            "--audio-format",
            "wav",
            "--download-sections",
            f"*{start_time}-{end_time}",
            "-o",
            str(f"{output}.%(ext)s"),
            video_url,
        ],
        capture_output=True,
        text=True,
    )
    lines = process.stderr.splitlines()
    if process.returncode != 0:
        errors = [line for line in lines if line.startswith("ERROR")] or lines[-1:]
        raise RuntimeError(f"{video_url}: " + " ".join(errors))
    return [
        re.sub(r"(\[youtube\]) [\w-]{11}:", r"\1", line)
        for line in lines
        if line.startswith("WARNING")
    ]

def download_youtube_segment(video_url, start_time, end_time, output) -> list[str]:
    """
    Download youtube segment from startime to endtime and save it at output.
    Returns the downloader's warnings.
    """
    return download_youtube_segment_cli(video_url, start_time, end_time, output)
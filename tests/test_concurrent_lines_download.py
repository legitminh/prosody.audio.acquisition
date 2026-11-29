"""
Step 2 of the pipeline: clip URLs -> downloaded wavs -> resampled in place.
yt-dlp and sox are faked, so these run offline.
"""
import threading
from pathlib import Path

import pytest

import scripts.concurrent_lines_download as cld
from scripts.concurrent_lines_download import SEPARATORS, separate_by_separators


def test_parses_embed_url():
    line = "https://www.youtube.com/embed/dQw4w9WgXcQ?start=39&end=55"

    assert list(separate_by_separators(line, SEPARATORS)) == ["", "dQw4w9WgXcQ", "39", "55"]


def test_parses_video_ids_with_dashes_and_underscores():
    line = "https://www.youtube.com/embed/a-b_C1?start=0&end=16"

    _, code, start, end = separate_by_separators(line, SEPARATORS)

    assert (code, start, end) == ("a-b_C1", "0", "16")


@pytest.fixture
def fake_tools(monkeypatch):
    """
    Replace yt-dlp with a stub that writes an empty <output>.wav, and sox with a recorder.
    """
    downloads, resampled = [], []
    lock = threading.Lock()

    def download(video_url, start_time, end_time, output):
        Path(f"{output}.wav").write_bytes(b"")
        with lock:
            downloads.append((video_url, start_time, end_time, Path(output).name))

    monkeypatch.setattr(cld, "download_youtube_segment", download)
    monkeypatch.setattr(cld, "resample", lambda file, out: resampled.append((Path(file).name, Path(out))))
    return downloads, resampled


def test_downloads_each_line_by_index_then_resamples_in_place(tmp_path, fake_tools):
    downloads, resampled = fake_tools
    out = tmp_path / "16KHz" / "q"
    lines = [
        "https://www.youtube.com/embed/aaa?start=0&end=16\n",
        "https://www.youtube.com/embed/bbb?start=100&end=116\n",
    ]

    cld.concurrent_lines_download(lines, out)

    assert sorted(downloads) == [
        ("https://www.youtube.com/watch?v=aaa", 0, 16, "0"),
        ("https://www.youtube.com/watch?v=bbb", 100, 116, "1"),
    ]
    assert sorted(resampled) == [("0.wav", out), ("1.wav", out)]


def test_failed_download_is_raised(tmp_path, monkeypatch):
    def boom(**kwargs):
        raise RuntimeError("yt-dlp failed")

    monkeypatch.setattr(cld, "download_youtube_segment", boom)

    with pytest.raises(RuntimeError):
        cld.concurrent_lines_download(["https://www.youtube.com/embed/x?start=0&end=1"], tmp_path)


@pytest.mark.xfail(strict=True, reason=(
    "BUG: every *.wav already in the folder is resampled again, so re-running a query into "
    "the same folder applies another -3 dB to old clips."
))
def test_does_not_resample_files_from_earlier_runs(tmp_path, fake_tools):
    _, resampled = fake_tools
    (tmp_path / "old.wav").write_bytes(b"")

    cld.concurrent_lines_download(["https://www.youtube.com/embed/aaa?start=0&end=16"], tmp_path)

    assert [name for name, _ in resampled] == ["0.wav"]


@pytest.mark.xfail(strict=True, raises=ValueError, reason=(
    "BUG: a blank line (e.g. a trailing empty line in urls/*.txt) crashes the parser."
))
def test_ignores_blank_lines(tmp_path, fake_tools):
    cld.concurrent_lines_download(["https://www.youtube.com/embed/aaa?start=0&end=16\n", "\n"], tmp_path)

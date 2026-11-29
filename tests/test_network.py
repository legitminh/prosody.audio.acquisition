"""
Live checks against Filmot and YouTube. Skipped by default; run with:
    uv run pytest -m network
Uses one Filmot request and downloads one short clip.
"""
import os
import shutil
import wave

import pytest
from dotenv import load_dotenv

from scripts.concurrent_lines_download import concurrent_lines_download
from scripts.url_sourcing import search_filmot

load_dotenv()

pytestmark = [
    pytest.mark.network,
    pytest.mark.skipif(not os.getenv("FILMOTAPI_KEY"), reason="FILMOTAPI_KEY not set"),
]


def test_filmot_returns_a_clip():
    result = search_filmot("i am going to", 1)

    assert result["count"] == 1
    clip = result["videos"][0]
    assert clip["url"].startswith("https://www.youtube.com/embed/")
    assert clip["end"] - clip["start"] == 16


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("sox")), reason="ffmpeg or sox missing")
def test_query_to_resampled_wav(tmp_path):
    url = search_filmot("i am going to", 1)["videos"][0]["url"]

    concurrent_lines_download([url], tmp_path)

    with wave.open(str(tmp_path / "0.wav")) as w:
        assert (w.getframerate(), w.getnchannels()) == (16000, 1)
        assert w.getnframes() / w.getframerate() == pytest.approx(16, abs=0.1)

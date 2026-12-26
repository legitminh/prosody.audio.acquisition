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
    Put a video code in `fail` to make its download raise.
    """
    downloads, resampled, fail = [], [], set()
    lock = threading.Lock()

    def download(video_url, start_time, end_time, output):
        if video_url.rsplit("=", 1)[1] in fail:
            raise RuntimeError("ERROR: Video unavailable")
        Path(f"{output}.wav").write_bytes(b"")
        with lock:
            downloads.append((video_url, start_time, end_time, Path(output).name))
        return ["WARNING: [youtube] n challenge solving failed"]

    monkeypatch.setattr(cld, "download_youtube_segment", download)
    monkeypatch.setattr(cld, "resample", lambda file, out: resampled.append((Path(file).name, Path(out))))
    return downloads, resampled, fail


def test_downloads_each_line_by_index_then_resamples_in_place(tmp_path, fake_tools):
    downloads, resampled, _ = fake_tools
    out = tmp_path / "16KHz" / "q"
    lines = [
        "https://www.youtube.com/embed/aaa?start=0&end=16\n",
        "https://www.youtube.com/embed/bbb?start=100&end=116\n",
    ]

    clips = cld.concurrent_lines_download(lines, out)

    assert sorted(downloads) == [
        ("https://www.youtube.com/watch?v=aaa", 0, 16, "0"),
        ("https://www.youtube.com/watch?v=bbb", 100, 116, "1"),
    ]
    assert resampled == [("0.wav", out), ("1.wav", out)]
    assert clips == [out / "0.wav", out / "1.wav"]


def test_failed_download_is_reported_and_the_rest_continue(tmp_path, fake_tools, capsys):
    _, resampled, fail = fake_tools
    fail.add("bad")

    clips = cld.concurrent_lines_download([
        "https://www.youtube.com/embed/bad?start=0&end=16",
        "https://www.youtube.com/embed/good?start=0&end=16",
    ], tmp_path)

    assert clips == [tmp_path / "1.wav"]
    assert resampled == [("1.wav", tmp_path)]
    assert "ERROR: download failed for 0.wav" in capsys.readouterr().err


def test_failed_resample_removes_the_clip(tmp_path, fake_tools, monkeypatch, capsys):
    def boom(file, out):
        raise RuntimeError("sox failed")

    monkeypatch.setattr(cld, "resample", boom)

    clips = cld.concurrent_lines_download(["https://www.youtube.com/embed/aaa?start=0&end=16"], tmp_path)

    assert clips == []
    assert not (tmp_path / "0.wav").exists()
    assert "ERROR: resample failed for 0.wav" in capsys.readouterr().err


def test_repeated_warning_is_printed_once(tmp_path, fake_tools, capsys, monkeypatch):
    monkeypatch.setattr("scripts.log._seen", set())

    cld.concurrent_lines_download([
        "https://www.youtube.com/embed/aaa?start=0&end=16",
        "https://www.youtube.com/embed/bbb?start=0&end=16",
    ], tmp_path)

    assert capsys.readouterr().err.count("n challenge solving failed") == 1


def test_does_not_resample_files_from_earlier_runs(tmp_path, fake_tools):
    _, resampled, _ = fake_tools
    (tmp_path / "old.wav").write_bytes(b"")

    cld.concurrent_lines_download(["https://www.youtube.com/embed/aaa?start=0&end=16"], tmp_path)

    assert [name for name, _ in resampled] == ["0.wav"]


def test_ignores_blank_lines(tmp_path, fake_tools):
    downloads, _, _ = fake_tools

    cld.concurrent_lines_download(["\n", "https://www.youtube.com/embed/aaa?start=0&end=16\n", "  \n"], tmp_path)

    assert [name for *_, name in downloads] == ["0"]


def test_artifact_download_uses_stable_item_folder_and_audio_name(tmp_path, fake_tools):
    downloads, resampled, _ = fake_tools
    hits = [{
        "video_id": "abc_X-123",
        "match_start": 42.25,
        "start": 39,
        "end": 55,
    }]

    clips = cld.concurrent_artifact_download("some people", hits, tmp_path / "data")

    artifact = clips[0].artifact
    assert artifact.directory == tmp_path / "data" / "some_people" / "abc_X-123_42250"
    assert artifact.audio_path.name == "audio.wav"
    assert downloads == [
        ("https://www.youtube.com/watch?v=abc_X-123", 39.0, 55.0, "audio")
    ]
    assert resampled == [("audio.wav", artifact.audio_path)]


def test_failed_artifact_download_records_why_in_metadata(tmp_path, fake_tools):
    _, _, fail = fake_tools
    fail.add("bad")
    hits = [
        {"video_id": "bad", "match_start": 10, "start": 7, "end": 23, "url": "u"},
        {"video_id": "good", "match_start": 10, "start": 7, "end": 23, "url": "u"},
    ]

    clips = cld.concurrent_artifact_download("some people", hits, tmp_path / "data")

    assert [clip.hit["video_id"] for clip in clips] == ["good"]
    failed = cld.artifact_for_hit(tmp_path / "data", "some people", hits[0])
    assert not failed.audio_path.exists()
    metadata = failed.read_metadata()
    assert metadata["status"] == "download_failed"
    assert metadata["error"] == "ERROR: Video unavailable"
    assert metadata["video_id"] == "bad"
    assert metadata["query"] == "some people"


def test_artifact_download_reuses_audio_with_the_same_clip_window(tmp_path, fake_tools):
    downloads, _, _ = fake_tools
    hit = {"video_id": "abc", "match_start": 10, "start": 7, "end": 23}
    artifact = cld.artifact_for_hit(tmp_path, "some people", hit)
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"old")
    artifact.write_metadata({"start": 7, "end": 23})

    cld.concurrent_artifact_download("some people", [hit], tmp_path)

    assert downloads == []
    assert artifact.audio_path.read_bytes() == b"old"


def test_artifact_download_redownloads_when_the_clip_window_changes(tmp_path, fake_tools):
    downloads, _, _ = fake_tools
    hit = {"video_id": "abc", "match_start": 10, "start": 2, "end": 18}
    artifact = cld.artifact_for_hit(tmp_path, "some people", hit)
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"old")
    artifact.transcript_path.write_text("stale\n")
    artifact.alignment_path.write_text("stale\n")
    artifact.write_metadata({"start": 7, "end": 23})

    cld.concurrent_artifact_download("some people", [hit], tmp_path)

    assert downloads == [("https://www.youtube.com/watch?v=abc", 2.0, 18.0, "audio")]
    assert not artifact.transcript_path.exists()
    assert not artifact.alignment_path.exists()

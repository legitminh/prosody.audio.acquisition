"""Pipeline composition tests; external services are faked."""

import json
from pathlib import Path

import scripts.pipeline.query_to_alignment as alignment_pipeline
import scripts.pipeline.query_to_deduplicated_pipeline as dedup_pipeline
import scripts.pipeline.query_to_resampled_wav_pipeline as query_pipeline
import scripts.pipeline.urls_to_resampled_wav_pipeline as urls_pipeline
from scripts.artifacts import ClipArtifact
from scripts.concurrent_lines_download import DownloadedClip
from scripts.mfa.mfa_pipeline import AlignmentResult, TimeSpan


HITS = [
    {
        "video_id": "aaa",
        "match_start": 3.5,
        "start": 0,
        "end": 16,
        "url": "https://www.youtube.com/embed/aaa?start=0&end=16",
        "watch_url": "https://www.youtube.com/watch?v=aaa&t=0s",
        "title": "A",
        "channel": "C",
        "text": "some people",
        "subtitle_tracks": [],
    },
    {
        "video_id": "bbb",
        "match_start": 8.0,
        "start": 5,
        "end": 21,
        "url": "https://www.youtube.com/embed/bbb?start=5&end=21",
        "watch_url": "https://www.youtube.com/watch?v=bbb&t=5s",
        "title": "B",
        "channel": "C",
        "text": "some people",
        "subtitle_tracks": [],
    },
]


def fake_acquisition(monkeypatch):
    seen = {}

    def search(query, n, **kwargs):
        seen["search"] = (query, n)
        seen["search_kwargs"] = kwargs
        return {"query": query, "count": len(HITS), "videos": HITS}

    def download(query, hits, data_root):
        seen["download"] = (query, hits, data_root)
        clips = []
        for hit in hits:
            artifact = ClipArtifact(
                data_root / "some_people" / f"{hit['video_id']}_{round(hit['match_start'] * 1000)}"
            )
            artifact.directory.mkdir(parents=True, exist_ok=True)
            artifact.audio_path.write_bytes(b"wav")
            clips.append(DownloadedClip(artifact, hit))
        return clips

    monkeypatch.setattr(query_pipeline, "search_filmot_with_transcripts", search)
    monkeypatch.setattr(query_pipeline, "concurrent_artifact_download", download)
    return seen


def test_query_pipeline_creates_one_atomic_artifact_per_hit(tmp_path, monkeypatch):
    seen = fake_acquisition(monkeypatch)
    urls = tmp_path / "urls.txt"

    artifacts = query_pipeline.query_to_resampled_wav_pipeline(
        "some people",
        data_root=tmp_path / "data",
        num_videos=2,
        out_txt=urls,
        transcript_selector=lambda **kwargs: ("full some people transcript", "test"),
    )

    assert seen["search"] == ("some people", 2)
    assert len(artifacts) == 2
    assert artifacts[0].directory.parent == tmp_path / "data" / "some_people"
    assert artifacts[0].audio_path.read_bytes() == b"wav"
    assert artifacts[0].transcript_path.read_text() == "full some people transcript\n"
    metadata = json.loads(artifacts[0].metadata_path.read_text())
    assert metadata["transcript_source"] == "test"
    assert metadata["status"] == "transcribed"
    assert metadata["target_word_indices"] == [{"start": 1, "end": 3}]
    assert urls.read_text().splitlines() == [hit["url"] for hit in HITS]


def test_failed_transcript_retains_audio_and_failure_metadata(tmp_path, monkeypatch):
    fake_acquisition(monkeypatch)

    def fail(**kwargs):
        raise ValueError("target missing")

    artifacts = query_pipeline.query_to_resampled_wav_pipeline(
        "some people",
        data_root=tmp_path,
        num_videos=2,
        transcript_selector=fail,
    )

    assert artifacts == []
    item = next((tmp_path / "some_people").iterdir())
    assert (item / "audio.wav").exists()
    assert not (item / "transcript.txt").exists()
    assert json.loads((item / "metadata.json").read_text())["status"] == "transcription_failed"


def test_query_pipeline_reuses_existing_transcript_on_resume(tmp_path, monkeypatch):
    fake_acquisition(monkeypatch)
    root = tmp_path / "data"
    first = query_pipeline.query_to_resampled_wav_pipeline(
        "some people",
        data_root=root,
        num_videos=2,
        transcript_selector=lambda **kwargs: ("some people already done", "test"),
    )

    def should_not_run(**kwargs):
        raise AssertionError("existing transcripts should not be regenerated")

    resumed = query_pipeline.query_to_resampled_wav_pipeline(
        "some people",
        data_root=root,
        num_videos=2,
        transcript_selector=should_not_run,
    )

    assert resumed == first
    assert all(
        artifact.transcript_path.read_text() == "some people already done\n"
        and artifact.read_metadata()["target_word_indices"] == [{"start": 0, "end": 2}]
        for artifact in resumed
    )


def test_query_to_alignment_composes_acquisition_and_mfa(tmp_path, monkeypatch):
    calls = []
    artifact = ClipArtifact(tmp_path / "data" / "some_people" / "abc_1000")

    monkeypatch.setattr(
        alignment_pipeline,
        "query_to_resampled_wav_pipeline",
        lambda query, data_root, num_videos, **kwargs: calls.append(("download", query, data_root, num_videos)) or [artifact],
    )
    expected = [AlignmentResult(artifact.audio_path, artifact.alignment_path, (TimeSpan(1, 2),))]
    monkeypatch.setattr(
        alignment_pipeline,
        "mfa_pipeline",
        lambda items_dir, focus_text: calls.append(("mfa", items_dir, focus_text)) or expected,
    )

    result = alignment_pipeline.query_to_alignment(
        "some people", num_videos=3, data_root=tmp_path / "data"
    )

    assert result == expected
    assert calls == [
        ("download", "some people", tmp_path / "data", 3),
        ("mfa", tmp_path / "data" / "some_people", "some people"),
    ]


def test_urls_pipeline_imports_into_item_directories(tmp_path, monkeypatch):
    source = tmp_path / "old.txt"
    source.write_text("https://www.youtube.com/embed/aaa?start=0&end=16\n")
    seen = {}

    def download(query, hits, root):
        seen.update(query=query, hits=hits, root=root)
        return []

    monkeypatch.setattr(urls_pipeline, "concurrent_artifact_download", download)
    assert urls_pipeline.urls_to_resampled_wav_pipeline(source, tmp_path / "data") == []
    assert seen["query"] == "old"
    assert seen["hits"][0]["video_id"] == "aaa"


def test_dedup_pipeline_runs_steps_in_order_and_cleans_up(tmp_path, monkeypatch, capsys):
    calls = []
    query_dir = tmp_path / "data" / "some_people"
    item = ClipArtifact(query_dir / "a_1000")
    item.directory.mkdir(parents=True)
    item.audio_path.write_bytes(b"")
    result_file = query_dir / "dedup_results.csv"

    monkeypatch.setattr(
        dedup_pipeline,
        "query_to_resampled_wav_pipeline",
        lambda query, data_root, num_videos: calls.append(("download", query, data_root, num_videos)) or [item],
    )

    def find(directory):
        calls.append(("panako", directory))
        result_file.write_text("")
        return result_file

    monkeypatch.setattr(dedup_pipeline, "panako_find_duplicates", find)
    monkeypatch.setattr(
        dedup_pipeline,
        "remove_duplicates_from_panako_out",
        lambda path: calls.append(("remove", path)) or [],
    )

    dedup_pipeline.query_to_deduplicated_pipeline("some people", 2, tmp_path / "data")

    assert calls == [
        ("download", "some people", tmp_path / "data", 2),
        ("panako", query_dir),
        ("remove", result_file),
    ]
    assert not result_file.exists()
    assert "Kept 1 clips, removed 0 duplicates" in capsys.readouterr().out

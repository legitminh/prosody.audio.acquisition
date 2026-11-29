"""
How the pipeline functions chain the steps together. Every step is faked.
"""
import runpy

import pytest

import scripts.olaf_find_duplicates as olaf_find_duplicates
import scripts.pipeline.query_to_deduplicated_pipeline as dedup_pipeline
import scripts.pipeline.query_to_resampled_wav_pipeline as query_pipeline
import scripts.pipeline.urls_to_resampled_wav_pipeline as urls_pipeline


URLS = [
    "https://www.youtube.com/embed/aaa?start=0&end=16",
    "https://www.youtube.com/embed/bbb?start=5&end=21",
]


@pytest.fixture
def fake_search_and_download(monkeypatch):
    seen = {}

    def search(query, n):
        seen["search"] = (query, n)
        return {"videos": [{"url": u} for u in URLS]}

    def download(lines, resampled_out):
        seen["download"] = (list(lines), resampled_out)

    monkeypatch.setattr(query_pipeline, "search_filmot", search)
    monkeypatch.setattr(query_pipeline.concurrent_lines_download, "concurrent_lines_download", download)
    return seen


def test_query_pipeline_searches_saves_urls_and_downloads(tmp_path, fake_search_and_download):
    out_txt = tmp_path / "urls.txt"
    out = tmp_path / "16KHz"

    query_pipeline.query_to_resampled_wav_pipeline("i am going to", out_txt, out, num_videos=2)

    assert fake_search_and_download["search"] == ("i am going to", 2)
    assert fake_search_and_download["download"] == (URLS, out)
    assert out_txt.read_text().splitlines() == URLS


def test_query_pipeline_without_url_file(tmp_path, fake_search_and_download):
    query_pipeline.query_to_resampled_wav_pipeline("q", None, tmp_path, num_videos=2)

    assert fake_search_and_download["download"] == (URLS, tmp_path)


def test_urls_pipeline_reads_lines_from_file(tmp_path, monkeypatch):
    source = tmp_path / "urls.txt"
    source.write_text("\n".join(URLS) + "\n")
    seen = {}
    monkeypatch.setattr(
        urls_pipeline.concurrent_lines_download, "concurrent_lines_download",
        lambda lines, out: seen.update(lines=[line.strip() for line in lines], out=out),
    )

    urls_pipeline.urls_to_resampled_wav_pipeline(source, tmp_path / "unused", tmp_path / "16KHz")

    assert seen == {"lines": URLS, "out": tmp_path / "16KHz"}


def test_dedup_pipeline_runs_steps_in_order(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(dedup_pipeline, "query_to_resampled_wav_pipeline",
                        lambda query, out_txt, out, num_videos: calls.append(("download", query, out_txt, out, num_videos)))
    monkeypatch.setattr(dedup_pipeline, "olaf_find_duplicates", lambda d: calls.append(("olaf", d)))
    monkeypatch.setattr(dedup_pipeline, "remove_duplicates_from_olaf_out", lambda p: calls.append(("remove", p)))

    dedup_pipeline.query_to_deduplicated_pipeline("i am going to", 100, tmp_path)

    assert calls == [
        ("download", "i am going to", None, tmp_path, 100),
        ("olaf", tmp_path),
        ("remove", tmp_path / "dedup_results.json"),
    ]


def test_olaf_find_duplicates_writes_json_next_to_wavs(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(olaf_find_duplicates, "load_dotenv", lambda: None)
    monkeypatch.setenv("FIYOU_PATH", str(tmp_path))
    monkeypatch.setattr(olaf_find_duplicates.subprocess, "run",
                        lambda args, stdout, check: seen.update(args=args, file=stdout.name))

    olaf_find_duplicates.olaf_find_duplicates(tmp_path)

    assert seen["args"] == ["olaf", "dedup", "--format", "json", str(tmp_path)]
    assert seen["file"] == str(tmp_path / "dedup_results.json")


@pytest.mark.xfail(strict=True, raises=ValueError, reason=(
    "BUG: olaf_find_duplicates demands FIYOU_PATH although only the commented-out Panako code used it, "
    "and .env_example does not list it."
))
def test_olaf_find_duplicates_does_not_need_fiyou_path(tmp_path, monkeypatch):
    monkeypatch.setattr(olaf_find_duplicates, "load_dotenv", lambda: None)
    monkeypatch.delenv("FIYOU_PATH", raising=False)
    monkeypatch.setattr(olaf_find_duplicates.subprocess, "run", lambda *a, **k: None)

    olaf_find_duplicates.olaf_find_duplicates(tmp_path)


@pytest.mark.xfail(strict=True, raises=TypeError, reason=(
    "BUG: scripts/main.py passes out=... to query_to_resampled_wav_pipeline, which has no such parameter."
))
def test_main_entry_point_runs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # main.py creates wav/ and 16KHz/wav/ in the cwd

    def fake(query, out_txt, resampled_out, num_videos=10):
        pass

    monkeypatch.setattr(query_pipeline, "query_to_resampled_wav_pipeline", fake)

    runpy.run_module("scripts.main", run_name="__main__")

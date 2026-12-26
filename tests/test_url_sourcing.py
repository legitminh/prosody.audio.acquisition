"""
Step 1 of the pipeline: query -> Filmot -> list of YouTube clip URLs.
The Filmot HTTP API is faked, so these run offline.
"""
import json

import pytest
import requests

import scripts.url_sourcing as url_sourcing
from scripts.url_sourcing import (
    fetch_filmot_subtitles,
    search_filmot,
    search_filmot_complete,
    search_filmot_with_transcripts,
)


class FakeResponse:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


@pytest.fixture
def fake_filmot(monkeypatch):
    """
    Serve canned pages from Session.get and record every request's params.
    Set `pages` on the returned object before calling the search.
    """
    class Fake:
        pages: list = []
        calls: list = []
        videos: list = []

    def get(self, url, headers=None, params=None, timeout=None):
        Fake.calls.append({"url": url, "headers": headers, "params": dict(params)})
        if url.endswith("/getvideos"):
            requested = params["id"].split(",")
            return FakeResponse([video for video in Fake.videos if video["id"] in requested])
        index = params["page"] - 1
        return FakeResponse(Fake.pages[index] if index < len(Fake.pages) else [])

    Fake.pages = []
    Fake.calls = []
    Fake.videos = []
    monkeypatch.setattr(requests.Session, "get", get)
    return Fake


def video(video_id, start=10.0, text="i am going to", **extra):
    return {
        "id": video_id,
        "title": f"title {video_id}",
        "channelname": "chan",
        "hits": [{"start": start, "lines": [{"start": start, "text": text}]}],
        **extra,
    }


def test_builds_embed_url_with_three_second_lead_in(fake_filmot):
    fake_filmot.pages = [[video("abc", start=42.7)]]

    result = search_filmot_complete("i am going to", 1, api_key="k")

    clip = result["videos"][0]
    assert clip["start"] == 39  # floor(42.7 - 3)
    assert clip["end"] == 39 + 16
    assert clip["url"] == "https://www.youtube.com/embed/abc?start=39&end=55"
    assert clip["watch_url"] == "https://www.youtube.com/watch?v=abc&t=39s"
    assert clip["text"] == "i am going to"
    assert result["count"] == 1


def test_start_never_negative(fake_filmot):
    fake_filmot.pages = [[video("abc", start=1.2)]]

    clip = search_filmot_complete("q", 1, api_key="k")["videos"][0]

    assert clip["start"] == 0
    assert clip["end"] == 16


def test_custom_clip_duration(fake_filmot):
    fake_filmot.pages = [[video("abc", start=20)]]

    clip = search_filmot_complete("q", 1, api_key="k", clip_duration=5)["videos"][0]

    assert clip["end"] - clip["start"] == 5


def test_custom_lead_in(fake_filmot):
    fake_filmot.pages = [[video("abc", start=20)]]

    clip = search_filmot_complete("q", 1, api_key="k", lead_in=8)["videos"][0]

    assert (clip["start"], clip["end"]) == (12, 28)


def test_sends_exact_phrase_and_api_key(fake_filmot):
    fake_filmot.pages = [[video("abc")]]

    search_filmot_complete("some people", 1, api_key="secret", lang="en")

    call = fake_filmot.calls[0]
    assert call["headers"] == {"X-API-Key": "secret"}
    assert call["params"]["query"] == '"some people"'
    assert call["params"]["lang"] == "en"
    assert "startDate" not in call["params"]
    assert "endDate" not in call["params"]


def test_passes_upload_date_filter(fake_filmot):
    fake_filmot.pages = [[video("abc")]]

    result = search_filmot_complete("q", 1, api_key="k", start_date="2020-01-01", end_date="2021-12-31")

    params = fake_filmot.calls[0]["params"]
    assert params["startDate"] == "2020-01-01"
    assert params["endDate"] == "2021-12-31"
    assert result["start_date"] == "2020-01-01"
    assert result["end_date"] == "2021-12-31"


def test_one_clip_per_video(fake_filmot):
    fake_filmot.pages = [[video("a"), video("a", start=99), video("b")]]

    result = search_filmot_complete("q", 3, api_key="k")

    assert [v["video_id"] for v in result["videos"]] == ["a", "b"]


def test_skips_videos_without_usable_hits(fake_filmot):
    fake_filmot.pages = [[
        {"id": "nohits", "hits": []},
        {"id": None, "hits": [{"start": 1}]},
        {"id": "notime", "hits": [{"lines": []}]},
        video("good"),
    ]]

    result = search_filmot_complete("q", 4, api_key="k")

    assert [v["video_id"] for v in result["videos"]] == ["good"]


def test_hits_may_arrive_as_json_string(fake_filmot):
    hits = json.dumps([{"start": 30, "lines": [{"start": 30, "text": "hello"}]}])
    fake_filmot.pages = [[{"id": "abc", "title": "t", "channelname": "c", "hits": hits}]]

    clip = search_filmot_complete("q", 1, api_key="k")["videos"][0]

    assert clip["match_start"] == 30.0
    assert clip["text"] == "hello"


def test_falls_back_to_line_start_and_context_snippet(fake_filmot):
    fake_filmot.pages = [[
        {"id": "a", "hits": [{"lines": [{"start": 12, "text": "from line"}]}]},
        {"id": "b", "hits": [{"start": 12, "ctx_before": "well", "token": "i am going to", "ctx_after": "go"}]},
    ]]

    a, b = search_filmot_complete("q", 2, api_key="k")["videos"]

    assert a["match_start"] == 12.0
    assert b["text"] == "well i am going to go"


@pytest.mark.parametrize("wrapper", ["result", "videos", "items"])
def test_accepts_dict_wrapped_responses(fake_filmot, wrapper):
    fake_filmot.pages = [{wrapper: [video("abc")]}]

    assert search_filmot_complete("q", 1, api_key="k")["count"] == 1


def test_pages_until_enough_videos(fake_filmot):
    # page_size == n == 2, so a full page of duplicates forces a second request
    fake_filmot.pages = [[video("a"), video("a")], [video("b"), video("c")]]

    result = search_filmot_complete("q", 2, api_key="k")

    assert [v["video_id"] for v in result["videos"]] == ["a", "b"]
    assert [c["params"]["page"] for c in fake_filmot.calls] == [1, 2]


def test_stops_when_results_run_out(fake_filmot):
    fake_filmot.pages = [[video("a")]]

    result = search_filmot_complete("q", 10, api_key="k")

    assert result["count"] == 1
    assert len(fake_filmot.calls) == 1


@pytest.mark.parametrize("kwargs", [
    {"n": 0},
    {"n": 1, "clip_duration": 0},
    {"n": 1, "lead_in": -1},
    {"n": 1, "start_date": "2021-13-01"},
    {"n": 1, "start_date": "2022-01-01", "end_date": "2021-01-01"},
])
def test_rejects_bad_arguments(fake_filmot, kwargs):
    with pytest.raises(ValueError):
        search_filmot_complete("q", api_key="k", **kwargs)
    assert fake_filmot.calls == []


def test_rejects_unexpected_response(fake_filmot):
    fake_filmot.pages = ["not json we know"]

    with pytest.raises(ValueError):
        search_filmot_complete("q", 1, api_key="k")


def test_search_filmot_reads_key_from_env(fake_filmot, monkeypatch):
    monkeypatch.setattr(url_sourcing, "load_dotenv", lambda: None)
    monkeypatch.setenv("FILMOTAPI_KEY", "from-env")
    fake_filmot.pages = [[video("abc")]]

    search_filmot("q", 1)

    assert fake_filmot.calls[0]["headers"] == {"X-API-Key": "from-env"}


def test_search_filmot_requires_key(monkeypatch):
    monkeypatch.setattr(url_sourcing, "load_dotenv", lambda: None)
    monkeypatch.delenv("FILMOTAPI_KEY", raising=False)

    with pytest.raises(ValueError):
        search_filmot("q", 1)


def test_fetches_full_subtitles_in_batches_of_ten(fake_filmot):
    fake_filmot.videos = [
        {
            "id": str(index),
            "subtitles": [{"lang": "en", "isauto": 1, "transcript": [{"s": 0, "t": "hi"}]}],
        }
        for index in range(11)
    ]

    tracks = fetch_filmot_subtitles(
        [str(index) for index in range(11)], api_key="k"
    )

    assert len(tracks) == 11
    calls = [call for call in fake_filmot.calls if call["url"].endswith("/getvideos")]
    assert [len(call["params"]["id"].split(",")) for call in calls] == [10, 1]
    assert all(call["params"]["columns"] == "subtitles" for call in calls)


def test_search_with_transcripts_attaches_tracks(fake_filmot, monkeypatch):
    fake_filmot.pages = [[video("abc")]]
    fake_filmot.videos = [{
        "id": "abc",
        "subtitles": [{"lang": "en", "isauto": 0, "transcript": []}],
    }]
    monkeypatch.setattr(url_sourcing, "load_dotenv", lambda: None)
    monkeypatch.setenv("FILMOTAPI_KEY", "k")

    result = search_filmot_with_transcripts("q", 1)

    assert result["videos"][0]["subtitle_tracks"][0]["isauto"] == 0

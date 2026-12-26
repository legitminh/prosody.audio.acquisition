from pathlib import Path

import pytest

from scripts.transcription import (
    choose_transcript,
    contains_phrase,
    phrase_word_spans,
    transcript_for_interval,
)


AUTO_TRACK = {
    "lang": "en",
    "isauto": 1,
    "transcript": [
        {"s": 0.0, "t": "before the clip"},
        {"s": 4.0, "t": "some people are here"},
        {"s": 8.0, "t": "after the target"},
        {"s": 20.0, "t": "outside"},
    ],
}


def test_extracts_only_cues_overlapping_clip():
    assert transcript_for_interval(AUTO_TRACK, 3.0, 10.0) == (
        "before the clip some people are here after the target"
    )


def test_phrase_matching_normalizes_case_and_punctuation():
    assert contains_phrase("Well, SOME people!", "some people")
    assert not contains_phrase("some other people", "some people")


def test_phrase_word_spans_index_whitespace_tokens():
    assert phrase_word_spans("I know, Some people! say some people", "some people") == [(2, 4), (5, 7)]
    assert phrase_word_spans("some other people", "some people") == []


def test_manual_caption_with_target_wins_without_running_whisper(tmp_path):
    manual = {**AUTO_TRACK, "isauto": 0}

    def never(*args):
        raise AssertionError("Whisper should not run for a usable manual transcript")

    text, source = choose_transcript(
        audio_path=tmp_path / "audio.wav",
        query="some people",
        clip_start=3,
        clip_end=10,
        tracks=[manual],
        whisper=never,
    )

    assert "some people" in text
    assert source == "filmot_manual"


def test_whisper_wins_over_automatic_captions(tmp_path):
    text, source = choose_transcript(
        audio_path=tmp_path / "audio.wav",
        query="some people",
        clip_start=3,
        clip_end=10,
        tracks=[AUTO_TRACK],
        whisper=lambda audio, query: "Whisper says some people clearly",
    )
    assert text == "Whisper says some people clearly"
    assert source == "whisper_large_v3"


def test_automatic_caption_falls_back_when_whisper_misses_target(tmp_path):
    text, source = choose_transcript(
        audio_path=tmp_path / "audio.wav",
        query="some people",
        clip_start=3,
        clip_end=10,
        tracks=[AUTO_TRACK],
        whisper=lambda audio, query: "Whisper heard different words",
    )
    assert "some people" in text
    assert source == "filmot_auto_whisper_missed_target"


def test_rejects_candidates_without_target(tmp_path):
    with pytest.raises(ValueError, match="no transcript candidate"):
        choose_transcript(
            audio_path=tmp_path / "audio.wav",
            query="missing phrase",
            clip_start=3,
            clip_end=10,
            tracks=[AUTO_TRACK],
            whisper=lambda audio, query: "different words",
        )

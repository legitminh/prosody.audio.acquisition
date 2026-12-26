"""Choose the highest-quality unattended transcript available for a clip."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Callable


WHISPER_MODEL = "mlx-community/whisper-large-v3-mlx"


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalized_words(text: str) -> list[str]:
    return re.findall(r"[\w']+", text.casefold())


def contains_phrase(text: str, phrase: str) -> bool:
    words = normalized_words(text)
    target = normalized_words(phrase)
    if not target:
        raise ValueError("phrase must contain at least one word")
    size = len(target)
    return any(words[index:index + size] == target for index in range(len(words) - size + 1))


def phrase_word_spans(text: str, phrase: str) -> list[tuple[int, int]]:
    """
    Return [start, end) indices into text.split() for each non-overlapping
    occurrence of phrase, matched the same way as contains_phrase.
    """
    target = normalized_words(phrase)
    if not target:
        raise ValueError("phrase must contain at least one word")
    # One entry per normalized word, remembering which whitespace token it came from.
    words: list[tuple[str, int]] = [
        (word, token_index)
        for token_index, token in enumerate(text.split())
        for word in normalized_words(token)
    ]
    size = len(target)
    spans: list[tuple[int, int]] = []
    index = 0
    while index <= len(words) - size:
        if [word for word, _ in words[index:index + size]] == target:
            spans.append((words[index][1], words[index + size - 1][1] + 1))
            index += size
        else:
            index += 1
    return spans


def target_word_indices(transcript: str, phrase: str) -> list[dict[str, int]]:
    """Word positions of phrase in transcript.split(); end is exclusive."""
    return [
        {"start": start, "end": end}
        for start, end in phrase_word_spans(transcript, phrase)
    ]


def track_is_manual(track: dict[str, Any]) -> bool:
    value = track.get("isauto", track.get("is_auto", True))
    return value in (0, False, "0", "false", "False")


def transcript_for_interval(
    track: dict[str, Any],
    start: float,
    end: float,
) -> str:
    """Join Filmot cues whose time spans overlap the downloaded interval."""
    cues = track.get("transcript") or []
    selected: list[str] = []
    for index, cue in enumerate(cues):
        cue_start = float(cue.get("s", cue.get("start", 0)))
        next_start = (
            float(cues[index + 1].get("s", cues[index + 1].get("start", end)))
            if index + 1 < len(cues)
            else float("inf")
        )
        if cue_start < end and next_start > start:
            text = normalize_text(str(cue.get("t", cue.get("text", ""))))
            if text:
                selected.append(text)
    return normalize_text(" ".join(selected))


def transcribe_with_whisper(
    audio_path: Path,
    query: str,
    *,
    model: str = WHISPER_MODEL,
) -> str:
    """Run the maximum-accuracy MLX Whisper model lazily on Apple Silicon."""
    try:
        import mlx_whisper
    except ImportError as error:
        raise RuntimeError(
            "mlx-whisper is required for local transcription; run `uv sync` on Apple Silicon"
        ) from error

    result = mlx_whisper.transcribe(
        str(audio_path),
        path_or_hf_repo=model,
        language="en",
        task="transcribe",
        initial_prompt=f"The recording contains the phrase: {query}",
        condition_on_previous_text=False,
        temperature=(0.0, 0.2, 0.4, 0.6),
        hallucination_silence_threshold=1.0,
        verbose=None,
    )
    return normalize_text(str(result.get("text", "")))


def choose_transcript(
    *,
    audio_path: Path,
    query: str,
    clip_start: float,
    clip_end: float,
    tracks: list[dict[str, Any]],
    whisper: Callable[[Path, str], str] = transcribe_with_whisper,
) -> tuple[str, str]:
    """
    Prefer human captions. Otherwise use Whisper large-v3, falling back to
    Filmot automatic captions only when they preserve the known target.
    """
    candidates = [
        (track, transcript_for_interval(track, clip_start, clip_end))
        for track in tracks
    ]
    manual = [text for track, text in candidates if track_is_manual(track) and text]
    if manual:
        with_target = next((text for text in manual if contains_phrase(text, query)), None)
        if with_target:
            return with_target, "filmot_manual"

    whisper_error: Exception | None = None
    try:
        text = whisper(audio_path, query)
        if text and contains_phrase(text, query):
            return text, "whisper_large_v3"
    except Exception as error:  # the caption fallback remains usable offline
        whisper_error = error

    automatic = [text for track, text in candidates if not track_is_manual(track) and text]
    with_target = next((text for text in automatic if contains_phrase(text, query)), None)
    if with_target:
        source = "filmot_auto_whisper_failed" if whisper_error else "filmot_auto_whisper_missed_target"
        return with_target, source

    if whisper_error:
        raise RuntimeError(f"Whisper failed and no usable Filmot transcript was available: {whisper_error}")
    raise ValueError(f"no transcript candidate contains target phrase {query!r}")

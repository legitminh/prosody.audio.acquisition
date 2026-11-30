from pathlib import Path

import pytest
from praatio import textgrid

from scripts.mfa.mfa_pipeline import TimeSpan, find_phrase_spans


def write_word_grid(
    path: Path,
    entries: list[tuple[float, float, str]],
) -> None:
    end = entries[-1][1]

    grid = textgrid.Textgrid()
    grid.addTier(
        textgrid.IntervalTier(
            "words",
            entries, # type: ignore
            minT=0,
            maxT=end,
        )
    )
    grid.save(
        str(path),
        format="long_textgrid",
        includeBlankSpaces=True,
    )


def test_finds_multiword_phrase(tmp_path):
    path = tmp_path / "sample.TextGrid"
    write_word_grid(path, [
        (0.0, 0.25, "before"),
        (0.25, 0.50, "some"),
        (0.50, 0.75, "people"),
        (0.75, 1.00, "after"),
    ])

    spans = find_phrase_spans(path, "Some People")

    assert spans == [TimeSpan(start=0.25, end=0.75)]


def test_returns_empty_list_when_phrase_is_missing(tmp_path):
    path = tmp_path / "sample.TextGrid"
    write_word_grid(path, [
        (0.0, 0.25, "some"),
        (0.25, 0.50, "other"),
        (0.50, 0.75, "people"),
    ])

    assert find_phrase_spans(path, "some people") == []


def test_returns_every_occurrence(tmp_path):
    path = tmp_path / "sample.TextGrid"
    write_word_grid(path, [
        (0.0, 0.25, "some"),
        (0.25, 0.50, "people"),
        (0.50, 0.75, "and"),
        (0.75, 1.00, "some"),
        (1.00, 1.25, "people"),
    ])

    assert find_phrase_spans(path, "some people") == [
        TimeSpan(start=0.0, end=0.50),
        TimeSpan(start=0.75, end=1.25),
    ]

def test_rejects_empty_focus_text(tmp_path):
    path = tmp_path / "sample.TextGrid"
    write_word_grid(path, [(0.0, 0.25, "hello")])

    with pytest.raises(ValueError, match="at least one word"):
        find_phrase_spans(path, "")
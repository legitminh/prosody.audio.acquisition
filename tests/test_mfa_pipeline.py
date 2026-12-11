from pathlib import Path

import pytest
from praatio import textgrid

import scripts.mfa.mfa_pipeline as mfa
from scripts.artifacts import ClipArtifact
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


def test_pipeline_stages_artifact_and_copies_alignment_back(tmp_path, monkeypatch):
    artifact = ClipArtifact(tmp_path / "some_people" / "video_1000")
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"wav")
    artifact.transcript_path.write_text("before some people after\n", encoding="utf-8")
    artifact.write_metadata({"status": "transcribed"})

    def fake_run(corpus_dir, output_dir, *, model, conda_env):
        assert model == "test-model"
        assert conda_env == "test-env"
        wavs = list(corpus_dir.glob("*.wav"))
        labs = list(corpus_dir.glob("*.lab"))
        assert len(wavs) == len(labs) == 1
        assert labs[0].read_text() == "before some people after\n"
        nested_output = output_dir / "speaker"
        nested_output.mkdir()
        write_word_grid(nested_output / f"{wavs[0].stem}.TextGrid", [
            (0.0, 0.2, "before"),
            (0.2, 0.5, "some"),
            (0.5, 0.9, "people"),
            (0.9, 1.1, "after"),
        ])

    monkeypatch.setattr(mfa, "_run_mfa", fake_run)

    results = mfa.mfa_pipeline(
        artifact.directory.parent,
        "some people",
        model="test-model",
        conda_env="test-env",
    )

    assert results == [mfa.AlignmentResult(
        artifact.audio_path,
        artifact.alignment_path,
        (TimeSpan(0.2, 0.9),),
    )]
    assert artifact.alignment_path.is_file()
    assert artifact.read_metadata() == {
        "alignment_model": "test-model",
        "status": "aligned",
        "target_spans": [{"end": 0.9, "start": 0.2}],
    }


def test_pipeline_reuses_current_alignment(tmp_path, monkeypatch):
    artifact = ClipArtifact(tmp_path / "some_people" / "video_1000")
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"wav")
    artifact.transcript_path.write_text("some people\n", encoding="utf-8")
    write_word_grid(artifact.alignment_path, [
        (0.0, 0.3, "some"),
        (0.3, 0.7, "people"),
    ])
    monkeypatch.setattr(
        mfa,
        "_run_mfa",
        lambda *args, **kwargs: pytest.fail("current alignment should be reused"),
    )

    results = mfa.mfa_pipeline(artifact.directory.parent, "some people")

    assert results == [mfa.AlignmentResult(
        artifact.audio_path,
        artifact.alignment_path,
        (TimeSpan(0.0, 0.7),),
    )]


def test_pipeline_keeps_alignments_when_mfa_skips_an_item(tmp_path, monkeypatch):
    skipped = ClipArtifact(tmp_path / "some_people" / "a_1000")
    aligned = ClipArtifact(tmp_path / "some_people" / "b_1000")
    for artifact in (skipped, aligned):
        artifact.directory.mkdir(parents=True)
        artifact.audio_path.write_bytes(b"wav")
        artifact.transcript_path.write_text("some people\n", encoding="utf-8")
        artifact.write_metadata({"status": "transcribed"})

    def fake_run(corpus_dir, output_dir, *, model, conda_env):
        # MFA skips the first utterance (sorted first, like item000000).
        stems = sorted(path.stem for path in corpus_dir.glob("*.wav"))
        write_word_grid(output_dir / f"{stems[1]}.TextGrid", [
            (0.0, 0.3, "some"),
            (0.3, 0.7, "people"),
        ])

    monkeypatch.setattr(mfa, "_run_mfa", fake_run)

    results = mfa.mfa_pipeline(tmp_path / "some_people", "some people")

    assert results == [mfa.AlignmentResult(
        aligned.audio_path,
        aligned.alignment_path,
        (TimeSpan(0.0, 0.7),),
    )]
    assert aligned.alignment_path.is_file()
    assert aligned.read_metadata()["status"] == "aligned"
    assert not skipped.alignment_path.exists()
    assert skipped.read_metadata()["status"] == "alignment_failed"
    assert "expected exactly one" in skipped.read_metadata()["error"]

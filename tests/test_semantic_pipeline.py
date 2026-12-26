import pytest

import scripts.semantics.ollama_extractor as ollama
from scripts.artifacts import ClipArtifact
from scripts.semantics.ollama_extractor import (
    DEFAULT_QUESTION,
    FOCUS_NOTE,
    OllamaExtractor,
    parse_score,
)
from scripts.semantics.semantic_pipeline import (
    SemanticScore,
    semantic_pipeline,
    target_contexts,
)


SENTENCE = "i know some people say that some people are mean to some people who are sad"


def make_artifact(root, name, transcript, metadata=None):
    artifact = ClipArtifact(root / name)
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"wav")
    artifact.transcript_path.write_text(transcript + "\n", encoding="utf-8")
    artifact.write_metadata(metadata or {"status": "aligned"})
    return artifact


class RecordingExtractor:
    name = "fake"

    def __init__(self):
        self.calls = []

    def __call__(self, targets):
        self.calls.append(targets)
        return [SemanticScore(0.5, {"seen": target.marked_transcript}) for target in targets]


def test_each_target_marks_only_its_own_occurrence_in_the_full_transcript(tmp_path):
    artifact = make_artifact(tmp_path, "a_1000", SENTENCE)

    marked = [target.marked_transcript for target in target_contexts(artifact, "some people")]

    assert marked == [
        "i know \\focus[some people] say that some people are mean to some people who are sad",
        "i know some people say that \\focus[some people] are mean to some people who are sad",
        "i know some people say that some people are mean to \\focus[some people] who are sad",
    ]


def test_missing_word_indices_are_computed_and_saved(tmp_path):
    artifact = make_artifact(tmp_path, "a_1000", "Well, Some People! do that")

    targets = target_contexts(artifact, "some people")

    assert [(target.word_start, target.word_end) for target in targets] == [(1, 3)]
    assert artifact.read_metadata()["target_word_indices"] == [{"start": 1, "end": 3}]


def test_existing_word_indices_are_used(tmp_path):
    artifact = make_artifact(
        tmp_path, "a_1000", "a b c d",
        {"target_word_indices": [{"start": 1, "end": 2}]},
    )

    [target] = target_contexts(artifact, "some people")

    assert (target.word_start, target.word_end, target.marked_transcript) == (1, 2, "a \\focus[b] c d")


def test_pipeline_writes_scores_per_occurrence_under_extractor_name(tmp_path):
    artifact = make_artifact(tmp_path, "a_1000", "x some people y some people z")
    extractor = RecordingExtractor()

    results = semantic_pipeline(tmp_path, "some people", extractor)

    assert results == {artifact.directory: [
        SemanticScore(0.5, {"seen": "x \\focus[some people] y some people z"}),
        SemanticScore(0.5, {"seen": "x some people y \\focus[some people] z"}),
    ]}
    assert artifact.read_metadata()["semantic_scores"] == {"fake": [
        {"start": 1, "end": 3, "score": 0.5, "seen": "x \\focus[some people] y some people z"},
        {"start": 4, "end": 6, "score": 0.5, "seen": "x some people y \\focus[some people] z"},
    ]}
    assert artifact.read_metadata()["status"] == "aligned"


def test_pipeline_skips_already_scored_artifacts_unless_overwriting(tmp_path):
    make_artifact(tmp_path, "a_1000", "some people", {"semantic_scores": {"fake": []}})
    extractor = RecordingExtractor()

    assert semantic_pipeline(tmp_path, "some people", extractor) == {}
    assert extractor.calls == []

    semantic_pipeline(tmp_path, "some people", extractor, overwrite=True)
    assert len(extractor.calls) == 1


def test_pipeline_reports_extractor_failure_and_continues(tmp_path, capsys):
    make_artifact(tmp_path, "a_1000", "some people")
    good = make_artifact(tmp_path, "b_1000", "some people")

    class FlakyExtractor(RecordingExtractor):
        def __call__(self, targets):
            if targets[0].artifact.directory.name == "a_1000":
                raise RuntimeError("model offline")
            return super().__call__(targets)

    results = semantic_pipeline(tmp_path, "some people", FlakyExtractor())

    assert list(results) == [good.directory]
    assert "semantic extraction failed for a_1000: model offline" in capsys.readouterr().err


def test_failed_overwrite_removes_stale_scores(tmp_path):
    artifact = make_artifact(tmp_path, "a_1000", "some people", {
        "semantic_scores": {"fake": [{"score": 1}], "other": [{"score": 0}]},
    })

    class BrokenExtractor(RecordingExtractor):
        def __call__(self, targets):
            raise RuntimeError("timed out")

    semantic_pipeline(tmp_path, "some people", BrokenExtractor(), overwrite=True)

    assert artifact.read_metadata()["semantic_scores"] == {"other": [{"score": 0}]}


def test_pipeline_rejects_missing_artifacts(tmp_path):
    with pytest.raises(ValueError, match="No audio.wav/transcript.txt"):
        semantic_pipeline(tmp_path, "some people", RecordingExtractor())


@pytest.mark.parametrize(("response", "score"), [
    ("1", 1.0),
    ("0", 0.0),
    ("0.75", 0.75),
    (".5", 0.5),
    ("Answer: 0.3 because...", 0.3),
    ("<think>maybe 1, maybe 0</think>\n0.6", 0.6),
    ("I am not sure", None),
    ("2", None),
])
def test_parse_score(response, score):
    assert parse_score(response) == score


def test_ollama_extractor_prompts_once_per_target(tmp_path, monkeypatch):
    make_artifact(tmp_path, "a_1000", "x some people y some people z")
    requests_seen = []

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"response": "0.9"}

    def fake_post(url, json, timeout):
        requests_seen.append((url, json))
        return FakeResponse()

    monkeypatch.setattr(ollama.requests, "post", fake_post)
    extractor = OllamaExtractor("tiny", host="http://ollama:1/")

    semantic_pipeline(tmp_path, "some people", extractor)

    assert extractor.name == "ollama:tiny"
    assert [url for url, _ in requests_seen] == ["http://ollama:1/api/generate"] * 2
    assert [body["prompt"] for _, body in requests_seen] == [
        f"transcript [ x \\focus[some people] y some people z ]\n{FOCUS_NOTE}\n{DEFAULT_QUESTION}",
        f"transcript [ x some people y \\focus[some people] z ]\n{FOCUS_NOTE}\n{DEFAULT_QUESTION}",
    ]
    assert "\\focus[...] marks the focus phrase" in FOCUS_NOTE
    assert requests_seen[0][1]["options"] == {"temperature": 0}


def test_ollama_extractor_question_can_be_overridden(tmp_path, monkeypatch):
    make_artifact(tmp_path, "a_1000", "some people")
    prompts = []

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"response": "1"}

    monkeypatch.setattr(ollama.requests, "post", lambda url, json, timeout: prompts.append(json["prompt"]) or FakeResponse())

    semantic_pipeline(tmp_path, "some people", OllamaExtractor("tiny", question="Rate it."))

    assert prompts == [f"transcript [ \\focus[some people] ]\n{FOCUS_NOTE}\nRate it."]

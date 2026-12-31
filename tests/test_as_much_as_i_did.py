import csv

import pytest

import scripts.experiment.as_much_as_i_did.run as experiment
from scripts.artifacts import ClipArtifact
from scripts.semantics.ollama_extractor import OllamaExtractor


def make_artifact(root, transcript, metadata):
    artifact = ClipArtifact(root / "vid_1000")
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"wav")
    artifact.transcript_path.write_text(transcript + "\n", encoding="utf-8")
    artifact.write_metadata(metadata)
    return artifact


def test_prompt_file_uses_the_focus_marker_for_the_whole_phrase():
    prompt = experiment.PROMPT_PATH.read_text(encoding="utf-8")

    assert "He ran as \\focus[much as I did]." in prompt
    assert "{" not in prompt


REPLY = "compared_subject: he\nlabel: different\nexplanation: he is not I"


def fake_extractor(monkeypatch, reply=REPLY, question="Label it."):
    extractor = OllamaExtractor("m", question=question)
    prompts = []

    def generate(prompt):
        prompts.append(prompt)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(extractor, "generate", generate)
    return extractor, prompts


@pytest.mark.parametrize(("response", "label"), [
    (REPLY, "different"),
    ("<think>label: same</think>\nlabel: Overlap.", "overlap"),
    ("**label:** unclear", "unclear"),
    ("label: 0.5", None),
    ("I am not sure", None),
])
def test_parse_response_label(response, label):
    assert experiment.parse_response(response)["label"] == label


def test_labels_go_to_the_clip_folder_and_not_metadata(tmp_path, monkeypatch):
    metadata = {"target_word_indices": [{"start": 3, "end": 7}], "semantic_scores": {"old": []}}
    artifact = make_artifact(tmp_path, "he did as much as I did", metadata)
    extractor, _ = fake_extractor(monkeypatch)

    experiment.label_clips(tmp_path, extractor)

    [entry] = experiment.read_labels(artifact)["m"]
    assert (artifact.directory / "subject_difference.json").is_file()
    assert (entry["start"], entry["end"]) == (3, 7)
    assert (entry["label"], entry["compared_subject"]) == ("different", "he")
    assert entry["response"] == REPLY
    assert artifact.read_metadata() == metadata


def test_clips_are_relabelled_only_when_the_prompt_changes_or_overwriting(tmp_path, monkeypatch):
    make_artifact(tmp_path, "he did as much as I did", {})
    extractor, prompts = fake_extractor(monkeypatch)

    experiment.label_clips(tmp_path, extractor)
    experiment.label_clips(tmp_path, extractor)
    assert len(prompts) == 1
    experiment.label_clips(tmp_path, extractor, overwrite=True)
    assert len(prompts) == 2
    extractor.question = "Label it differently."
    experiment.label_clips(tmp_path, extractor)
    assert len(prompts) == 3


def test_failed_relabel_removes_only_that_models_stale_labels(tmp_path, monkeypatch):
    artifact = make_artifact(tmp_path, "he did as much as I did", {})
    experiment.write_labels(artifact, {"m": [{"prompt": "old"}], "other": []})
    extractor, _ = fake_extractor(monkeypatch, RuntimeError("timed out"))

    experiment.label_clips(tmp_path, extractor)

    assert experiment.read_labels(artifact) == {"other": []}


def test_sheet_has_labels_and_keeps_human_entries(tmp_path, monkeypatch):
    make_artifact(tmp_path, "he did as much as I did", {"watch_url": "https://youtu.be/x"})
    extractor, _ = fake_extractor(monkeypatch)
    experiment.label_clips(tmp_path, extractor)

    path = experiment.export_sheet(tmp_path, ["m"])
    [row] = list(csv.DictReader(path.open(encoding="utf-8")))
    assert row["transcript"] == "he did as \\focus[much as I did]"
    assert (row["m label"], row["m compared_subject"], row["human_label"]) == ("different", "he", "")

    row["human_label"], row["notes"] = "different", "clear contrast"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    experiment.export_sheet(tmp_path, ["m"])
    [row] = list(csv.DictReader(path.open(encoding="utf-8")))
    assert (row["human_label"], row["notes"]) == ("different", "clear contrast")

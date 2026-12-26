import csv

import scripts.experiment.as_much_as_i_did.run as experiment
from scripts.artifacts import ClipArtifact
from scripts.semantics.semantic_pipeline import target_contexts


def make_artifact(root, transcript, metadata):
    artifact = ClipArtifact(root / "vid_1000")
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"wav")
    artifact.transcript_path.write_text(transcript + "\n", encoding="utf-8")
    artifact.write_metadata(metadata)
    return artifact


def test_prompt_marks_the_focus_subject_of_this_occurrence(tmp_path):
    artifact = make_artifact(
        tmp_path,
        "I ate as much as I did. He ran as much as I did, I think",
        {},
    )

    second = target_contexts(artifact, experiment.QUERY)[1]
    prompt = experiment.build_prompt(second)

    assert experiment.mark_focus(second) == "He ran as much as \\focus[I] did, I think"
    assert prompt.startswith("transcript [ He ran as much as \\focus[I] did, I think ]")
    assert "{context}" not in prompt


def test_export_writes_one_row_per_occurrence_with_blank_human_rating(tmp_path):
    model = "m"
    make_artifact(tmp_path, "he did as much as I did", {
        "watch_url": "https://youtu.be/x",
        "semantic_scores": {experiment.extractor_name(model): [
            {"start": 2, "end": 6, "score": 1.0,
             "response": "rating: 1\nexplanation: I differ from he"},
        ]},
    })

    path = experiment.export_ratings(tmp_path, [model])

    [row] = list(csv.DictReader(path.open(encoding="utf-8")))
    assert row["clip"] == "vid_1000"
    assert row["context"] == "he did as much as \\focus[I] did"
    assert row["m rating"] == "1.0"
    assert row["m explanation"] == "I differ from he"
    assert row["human_rating"] == ""


def test_export_keeps_entered_human_ratings(tmp_path):
    make_artifact(tmp_path, "he did as much as I did", {})
    path = experiment.export_ratings(tmp_path, ["m"])
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    rows[0]["human_rating"], rows[0]["notes"] = "0.9", "clear contrast"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    experiment.export_ratings(tmp_path, ["m"])

    [row] = list(csv.DictReader(path.open(encoding="utf-8")))
    assert (row["human_rating"], row["notes"]) == ("0.9", "clear contrast")

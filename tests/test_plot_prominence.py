import json

import pytest

import scripts.experiment.as_much_as_i_did.plot_prominence as plotting
from scripts.artifacts import ClipArtifact
from scripts.experiment.as_much_as_i_did.run import write_labels


def words(text, scores, duration=0.1):
    return [
        {"word": word, "start": i * duration, "end": (i + 1) * duration, "prominence": score}
        for i, (word, score) in enumerate(zip(text.split(), scores))
    ]


def make_clip(root, name, labels, scored):
    artifact = ClipArtifact(root / name)
    artifact.directory.mkdir(parents=True)
    artifact.audio_path.write_bytes(b"wav")
    write_labels(artifact, {"m": [{"label": label} for label in labels]})
    (artifact.directory / plotting.SCORES_NAME).write_text(json.dumps({"words": scored}))


def test_collect_pairs_each_label_with_its_own_occurrence(tmp_path):
    text = "he did much as I did and much as i did"
    make_clip(tmp_path, "a", ["different", "same"], words(text, [0, 0, .1, .2, .9, .4, 0, .1, .2, .3, .5]))

    assert plotting.collect(tmp_path, "m", "i") == {
        "same": [0.3], "overlap": [], "different": [0.9], "unclear": [],
    }
    assert plotting.collect(tmp_path, "m", "i-did")["different"] == [pytest.approx(0.5)]


def test_collect_skips_what_it_cannot_pair_or_trust(tmp_path, capsys):
    phrase = "much as i did"
    make_clip(tmp_path, "mismatch", ["same", "same"], words(phrase, [.1] * 4))
    make_clip(tmp_path, "nolabel", [None], words(phrase, [.1] * 4))
    make_clip(tmp_path, "short", ["same"], words(phrase, [.1] * 4, duration=0.01))

    assert not any(plotting.collect(tmp_path, "m", "i", min_word_duration=0.03).values())
    err = capsys.readouterr().err
    assert all(name in err for name in ("mismatch", "nolabel", "short"))
    assert plotting.collect(tmp_path, "m", "i")["same"] == [.1]


def test_phrase_is_found_across_a_pause():
    scored = words("much as i did", [.1, .2, .3, .4])
    scored.insert(2, {"word": "", "start": 0.2, "end": 0.2, "prominence": .9})

    [phrase] = plotting.phrase_words(scored)

    assert phrase["i"]["prominence"] == .3


def test_confidence_interval():
    # t(0.975, df=2) = 4.3027; standard error of 1, 2, 3 = 0.57735
    assert plotting.confidence_interval([1, 2, 3]) == pytest.approx(2.4841, abs=1e-4)
    assert plotting.confidence_interval([1]) != plotting.confidence_interval([1])


def test_plot_handles_empty_and_single_value_categories(tmp_path):
    path = tmp_path / "out.png"
    plotting.plot({"same": [.1, .2], "overlap": [], "different": [.3], "unclear": []}, "i", "m", path)
    assert path.stat().st_size > 0

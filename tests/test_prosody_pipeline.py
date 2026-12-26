import json
import wave

import numpy as np
import pytest
from praatio import textgrid

from scripts.artifacts import ClipArtifact
from scripts.prosody.contrast_labeller import ContrastLabeller
from scripts.prosody.parselmouth_extractor import ParselmouthExtractor, is_nucleus
from scripts.prosody.prosody_pipeline import (
    ANALYSIS_NAME,
    LABELLERS,
    PhoneFeatures,
    ProminenceLabels,
    ProsodyFeatures,
    prosody_pipeline,
    syllable_nuclei,
)


RATE = 16000


def write_tone(path, segments):
    """segments: (seconds, hz, amplitude); hz 0 is silence."""
    chunks = []
    for seconds, hz, amplitude in segments:
        t = np.arange(int(seconds * RATE)) / RATE
        chunks.append(amplitude * np.sin(2 * np.pi * hz * t) if hz else np.zeros_like(t))
    samples = (np.concatenate(chunks) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())


def make_artifact(root, name="a_1000", metadata=None):
    """'ba ba' then a pause, then 'ba': the last vowel is higher in pitch."""
    artifact = ClipArtifact(root / name)
    artifact.directory.mkdir(parents=True)
    write_tone(artifact.audio_path, [(0.4, 200, 0.5), (0.4, 200, 0.5), (0.3, 0, 0), (0.4, 300, 0.5)])
    words = [(0.0, 0.4, "ba"), (0.4, 0.8, "ba"), (1.1, 1.5, "ba")]
    phones = [
        (0.0, 0.1, "b"), (0.1, 0.4, "ɑ"),
        (0.4, 0.5, "b"), (0.5, 0.8, "ɑ"),
        (1.1, 1.2, "b"), (1.2, 1.5, "ɑ"),
    ]
    grid = textgrid.Textgrid()
    grid.addTier(textgrid.IntervalTier("words", words, 0, 1.5))
    grid.addTier(textgrid.IntervalTier("phones", phones, 0, 1.5))
    grid.save(str(artifact.alignment_path), format="long_textgrid", includeBlankSpaces=True)
    artifact.write_metadata(metadata or {"target_spans": [{"start": 1.1, "end": 1.5}]})
    return artifact


def phone(label, *, duration=0.1, f0=None, db=60.0, word_index=0, pause_before=0.0):
    return PhoneFeatures(
        label=label, start=0.0, end=duration, duration=duration,
        word_index=word_index, word="w", focus_index=None, is_nucleus=is_nucleus(label),
        pause_before=pause_before, pause_after=0.0, voiced_fraction=1.0,
        f0_mean_hz=None, f0_mean_st=f0, f0_min_st=f0, f0_max_st=f0,
        f0_start_st=f0, f0_end_st=f0, f0_slope_st_per_s=0.0,
        intensity_mean_db=db, intensity_max_db=db,
    )


class FakeExtractor:
    name = "fake-features"

    def __init__(self):
        self.calls = 0

    def __call__(self, artifact):
        self.calls += 1
        return ProsodyFeatures(speaker={}, phones=[phone("b"), phone("ɑ")])


class FakeLabeller:
    def __init__(self, name="fake-labels", labels=(0.2, 0.8)):
        self.name = name
        self.labels = list(labels)
        self.calls = 0

    def __call__(self, artifact, features):
        self.calls += 1
        return ProminenceLabels(self.labels, {"source": self.name})


def test_nuclei_are_vowels_and_syllabic_consonants():
    assert [is_nucleus(label) for label in ["ɑ", "ej", "ɚ", "n̩", "t", "ɹ", "spn", ""]] == [
        True, True, True, True, False, False, False, False,
    ]


def test_extractor_measures_pitch_pauses_words_and_focus(tmp_path):
    features = ParselmouthExtractor()(make_artifact(tmp_path))

    assert [p.label for p in features.phones] == ["b", "ɑ", "b", "ɑ", "b", "ɑ"]
    assert [p.word_index for p in features.phones] == [0, 0, 1, 1, 2, 2]
    assert [p.focus_index for p in features.phones] == [None, None, None, None, 0, 0]
    assert [p.pause_before for p in features.phones] == [0.0, 0.0, 0.0, 0.0, pytest.approx(0.3), 0.0]
    assert features.speaker["f0_median_hz"] == pytest.approx(200, rel=0.02)
    assert features.phones[1].f0_mean_hz == pytest.approx(200, rel=0.02)
    # 300 Hz is 12 * log2(300 / 200) semitones above the 200 Hz median.
    assert features.phones[5].f0_mean_st == pytest.approx(7.02, abs=0.2)
    assert features.phones[5].f0_slope_st_per_s == pytest.approx(0, abs=1)


def test_features_round_trip_through_json(tmp_path):
    features = ParselmouthExtractor()(make_artifact(tmp_path))

    assert ProsodyFeatures.from_dict(json.loads(json.dumps(features.to_dict()))) == features


def test_pipeline_writes_features_and_labels_per_phone(tmp_path):
    make_artifact(tmp_path)

    prosody_pipeline(tmp_path, FakeExtractor(), FakeLabeller())

    analysis = json.loads((tmp_path / "a_1000" / ANALYSIS_NAME).read_text())
    assert analysis["extractor"] == "fake-features"
    assert [p["label"] for p in analysis["features"]["phones"]] == ["b", "ɑ"]
    assert analysis["prominence"] == {"fake-labels": {"phones": [0.2, 0.8], "source": "fake-labels"}}


def test_reruns_reuse_features_and_add_new_labellers_alongside(tmp_path):
    make_artifact(tmp_path)
    extractor, first = FakeExtractor(), FakeLabeller()
    prosody_pipeline(tmp_path, extractor, first)

    second = FakeLabeller("other", [0.0, 1.0])
    assert prosody_pipeline(tmp_path, extractor, first) == {}
    prosody_pipeline(tmp_path, extractor, second)

    analysis = json.loads((tmp_path / "a_1000" / ANALYSIS_NAME).read_text())
    assert (extractor.calls, first.calls, second.calls) == (1, 1, 1)
    assert analysis["prominence"] == {
        "fake-labels": {"phones": [0.2, 0.8], "source": "fake-labels"},
        "other": {"phones": [0.0, 1.0], "source": "other"},
    }


def test_several_labellers_run_in_one_pass(tmp_path):
    make_artifact(tmp_path)

    prosody_pipeline(tmp_path, FakeExtractor(), [FakeLabeller(), FakeLabeller("other", [0.0, 1.0])])

    analysis = json.loads((tmp_path / "a_1000" / ANALYSIS_NAME).read_text())
    assert sorted(analysis["prominence"]) == ["fake-labels", "other"]


def test_command_line_labellers_build_by_name():
    assert sorted(LABELLERS) == ["contrast", "wavelet"]
    assert [LABELLERS[name]().name for name in sorted(LABELLERS)] == ["contrast-en-v1", "wavelet"]


def test_new_features_discard_labels_made_from_old_ones(tmp_path):
    make_artifact(tmp_path)
    prosody_pipeline(tmp_path, FakeExtractor(), FakeLabeller())

    prosody_pipeline(tmp_path, FakeExtractor(), overwrite=True)

    assert json.loads((tmp_path / "a_1000" / ANALYSIS_NAME).read_text())["prominence"] == {}


def test_failed_labelling_removes_stale_labels(tmp_path):
    make_artifact(tmp_path)
    prosody_pipeline(tmp_path, FakeExtractor(), FakeLabeller())

    prosody_pipeline(tmp_path, FakeExtractor(), FakeLabeller(labels=[0.5]), overwrite=True)

    assert json.loads((tmp_path / "a_1000" / ANALYSIS_NAME).read_text())["prominence"] == {}


def test_unaligned_artifacts_are_skipped(tmp_path):
    make_artifact(tmp_path)
    unaligned = tmp_path / "b_2000"
    unaligned.mkdir()
    (unaligned / "audio.wav").write_bytes(b"wav")

    results = prosody_pipeline(tmp_path, FakeExtractor())

    assert list(results) == [tmp_path / "a_1000"]


def test_consonants_belong_to_the_nearest_vowel_in_their_word_preferring_the_next():
    phones = [
        phone("s", word_index=0), phone("ɪ", word_index=0), phone("t", word_index=0),
        phone("ɑ", word_index=0), phone("k", word_index=0), phone("s", word_index=1),
    ]

    assert syllable_nuclei(phones) == [1, 1, 3, 3, 3, None]


def test_contrast_labeller_ranks_the_long_high_loud_vowel_most_prominent():
    phones = [
        phone("t", word_index=0), phone("ə", duration=0.06, f0=0.0, word_index=0),
        phone("t", word_index=1), phone("ɑ", duration=0.20, f0=4.0, db=66.0, word_index=1),
        phone("t", word_index=2), phone("ə", duration=0.06, f0=0.0, word_index=2),
        phone("s", word_index=3),
    ]

    labels = ContrastLabeller()(None, ProsodyFeatures(speaker={}, phones=phones)).phones

    assert labels[3] == max(labels[i] for i in (1, 3, 5))
    assert labels[1] < 0.5 < labels[3]
    assert all(0 <= label <= 1 for label in labels if label is not None)
    # Consonants share their word's nucleus score; a word with no vowel has none.
    assert labels[2] == labels[3]
    assert labels[6] is None

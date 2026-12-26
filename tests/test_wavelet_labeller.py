import numpy as np
import pytest

from scripts.prosody.parselmouth_extractor import ParselmouthExtractor
from scripts.prosody.prosody_pipeline import PhoneFeatures, ProsodyFeatures
from scripts.prosody.wavelet_labeller import (
    ClipMax,
    FixedScale,
    WaveletLabeller,
    WordProminence,
    load_config,
    spread_over_word,
    spread_to_peak_syllable,
    word_prominences,
)
from tests.test_prosody_pipeline import make_artifact, phone


def placed(label, start, end, word_index):
    return PhoneFeatures(**{**phone(label, word_index=word_index).__dict__, "start": start, "end": end})


# "banana" (ba-NA-na) then "a".
PHONES = [
    placed("b", 0.0, 0.1, 0), placed("ə", 0.1, 0.2, 0),
    placed("n", 0.2, 0.3, 0), placed("æ", 0.3, 0.5, 0),
    placed("n", 0.5, 0.6, 0), placed("ə", 0.6, 0.7, 0),
    placed("ə", 0.8, 0.9, 1),
]
WORDS = [
    WordProminence("banana", 0.0, 0.7, 1.2, peak_time=0.4, boundary=0.0),
    WordProminence("a", 0.8, 0.9, 0.3, peak_time=0.85, boundary=0.0),
]


def test_config_overrides_merge_into_the_toolkit_defaults():
    config = load_config({"f0": {"max_f0": 300}, "feature_combination": {"weights": {"duration": 1.0}}})

    assert config["f0"]["max_f0"] == 300
    assert config["f0"]["min_f0"] == 50
    assert config["feature_combination"]["weights"] == {"f0": 1.0, "energy": 1.0, "duration": 1.0}


def test_normalisers_map_raw_values_into_the_unit_interval():
    raw = np.array([-0.2, 0.75, 3.0])

    assert FixedScale(1.5)(raw).tolist() == [0.0, 0.5, 1.0]
    assert ClipMax()(raw).tolist() == pytest.approx([-0.2 / 3, 0.25, 1.0])
    assert ClipMax()(np.zeros(2)).tolist() == [0.0, 0.0]


def test_spread_over_word_gives_every_phone_its_word_score():
    assert spread_over_word(PHONES, WORDS, [0.8, 0.2]) == [0.8] * 6 + [0.2]


def test_spread_to_peak_syllable_keeps_only_the_syllable_holding_the_peak():
    # The peak at 0.4 s sits in "æ", so ba.NA.na gives the score to "n æ".
    assert spread_to_peak_syllable(PHONES, WORDS, [0.8, 0.2]) == [0.0, 0.0, 0.8, 0.8, 0.0, 0.0, 0.2]


def test_word_prominences_returns_one_entry_per_aligned_word(tmp_path):
    artifact = make_artifact(tmp_path)

    words = word_prominences(artifact.audio_path, artifact.alignment_path, load_config())

    assert [(w.label, w.start, w.end) for w in words] == [("ba", 0.0, 0.4), ("ba", 0.4, 0.8), ("ba", 1.1, 1.5)]
    assert all(np.isfinite(w.prominence) for w in words)


def test_labeller_uses_the_speaker_range_with_an_even_ceiling(tmp_path):
    artifact = make_artifact(tmp_path)
    features = ParselmouthExtractor()(artifact)
    # 3 * 208.65 truncates to an odd bin count, which crashes the toolkit's tracker.
    features = ProsodyFeatures(features.speaker, features.phones, {"pitch_floor_hz": 72.4, "pitch_ceiling_hz": 208.65})

    labels = WaveletLabeller()(artifact, features)

    assert labels.details["f0_range_hz"] == [72.4, 210]
    assert len(labels.phones) == len(features.phones)
    assert all(label is not None and 0 <= label <= 1 for label in labels.phones)
    assert [w["label"] for w in labels.details["words"]] == ["ba", "ba", "ba"]

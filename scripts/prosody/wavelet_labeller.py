"""
Prominence labelling with the Wavelet Prosody Toolkit (Suni et al. 2017).

The toolkit sums standardised f0, energy and duration signals, takes their
continuous wavelet transform, and follows lines of maximum amplitude (LOMA)
across scales. A word's prominence is the strongest LOMA peak inside it.
This is the toolkit's prosody_labeller.analysis() without its plotting and
.prom file output.

Two steps are swappable:
- spread, which maps word prominence onto phones (spread_over_word,
  spread_to_peak_syllable, or any function with the same signature);
- normalise, which maps the toolkit's unbounded word values into [0, 1]
  (FixedScale, ClipMax, or any function from an array to an array).
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
import os
from pathlib import Path
from typing import Any, Callable

os.environ.setdefault("MPLBACKEND", "Agg")  # the toolkit imports pylab

import numpy as np
import yaml
import wavelet_prosody_toolkit
from wavelet_prosody_toolkit.prosody_tools import (
    cwt_utils,
    duration_processing,
    energy_processing,
    f0_processing,
    lab,
    loma,
    misc,
    smooth_and_interp,
)

from scripts.artifacts import ClipArtifact
from scripts.prosody.prosody_pipeline import (
    PhoneFeatures,
    ProminenceLabels,
    ProsodyFeatures,
    syllable_nuclei,
)


# The toolkit analyses every signal at 200 frames per second.
FRAME_RATE = 200
DEFAULT_CONFIG_PATH = Path(wavelet_prosody_toolkit.__file__).parent / "configs" / "default.yaml"


@dataclass(frozen=True)
class WordProminence:
    label: str
    start: float
    end: float
    # The toolkit's raw LOMA strength; 0 when no peak falls inside the word.
    prominence: float
    # Where the strongest peak sits, which locates the prominent syllable.
    peak_time: float
    boundary: float


def _merge(base: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in updates.items():
        merged[key] = _merge(merged[key], value) if isinstance(value, dict) and isinstance(merged.get(key), dict) else value
    return merged


def load_config(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """The toolkit's default.yaml with overrides merged in, key by key."""
    config = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
    return _merge(config, overrides or {})


def word_prominences(audio_path: Path, textgrid_path: Path, config: dict[str, Any]) -> list[WordProminence]:
    """Run the toolkit's analysis on one clip and return one entry per word."""
    sample_rate, signal = misc.read_wav(str(audio_path))

    energy_cfg = config["energy"]
    energy = energy_processing.extract_energy(
        signal, sample_rate, energy_cfg["band_min"], energy_cfg["band_max"], energy_cfg["calculation_method"]
    )
    energy = np.cbrt(energy + 1)
    if energy_cfg["smooth_energy"]:
        energy = smooth_and_interp.peak_smooth(energy, 30, 3)
        energy = smooth_and_interp.smooth(energy, 10)

    f0_cfg = config["f0"]
    raw_pitch = f0_processing.extract_f0(
        signal, sample_rate,
        f0_min=f0_cfg["min_f0"], f0_max=f0_cfg["max_f0"],
        voicing=f0_cfg["voicing_threshold"], configuration=f0_cfg["pitch_tracker"],
    )
    pitch = f0_processing.process(raw_pitch)

    tiers = lab.read_textgrid(str(textgrid_path))
    if not tiers:
        raise ValueError(f"could not read {textgrid_path}")
    duration_cfg = config["duration"]
    if duration_cfg["acoustic_estimation"]:
        rate = smooth_and_interp.smooth(duration_processing.get_rate(energy), 30)
    else:
        missing = [t for t in duration_cfg["duration_tiers"] if t.lower() not in tiers]
        if missing:
            raise ValueError(f"{textgrid_path} has no {missing} tier(s); found {sorted(tiers)}")
        rate = duration_processing.get_duration_signal(
            [tiers[t.lower()] for t in duration_cfg["duration_tiers"]],
            weights=duration_cfg["weights"],
            linear=duration_cfg["linear"],
            sil_symbols=duration_cfg["silence_symbols"],
            bump=duration_cfg["bump"],
        )
    if duration_cfg["delta_duration"]:
        rate = np.diff(rate)

    length = min(len(pitch), len(energy), len(rate))
    pitch, energy, rate = pitch[:length], energy[:length], rate[:length]
    combination = config["feature_combination"]
    weights = combination["weights"]
    if combination["type"] == "product":
        params = (
            misc.normalize_minmax(pitch) ** weights["f0"]
            * misc.normalize_minmax(energy) ** weights["energy"]
            * misc.normalize_minmax(rate) ** weights["duration"]
        )
    else:
        params = (
            misc.normalize_std(pitch) * weights["f0"]
            + misc.normalize_std(energy) * weights["energy"]
            + misc.normalize_std(rate) * weights["duration"]
        )
    if combination["detrend"]:
        params = smooth_and_interp.remove_bias(params, 800)
    params = misc.normalize_std(params)

    wavelet_cfg = config["wavelet"]
    cwt, _, freqs = cwt_utils.cwt_analysis(
        params,
        mother_name=wavelet_cfg["mother_wavelet"],
        period=wavelet_cfg["period"],
        num_scales=wavelet_cfg["num_scales"],
        scale_distance=wavelet_cfg["scale_distance"],
        apply_coi=False,
    )
    cwt = np.real(cwt)

    tier = config["labels"]["annotation_tier"].lower()
    if tier not in tiers:
        raise ValueError(f"{textgrid_path} has no {tier!r} tier; found {sorted(tiers)}")
    labels = tiers[tier]
    if not labels:
        raise ValueError(f"{textgrid_path} has no labelled {tier!r} intervals")

    # The toolkit's own scale width per wavelet frequency.
    scales = (1.0 / freqs * FRAME_RATE) * 0.5
    unit_scale = misc.get_best_scale2(scales, labels)
    distance = wavelet_cfg["scale_distance"]
    loma_cfg = config["loma"]
    pos_loma = loma.get_loma(
        cwt, scales,
        unit_scale + int(loma_cfg["prom_start"] / distance),
        unit_scale + int(loma_cfg["prom_end"] / distance),
    )
    neg_loma = loma.get_loma(
        -cwt, scales,
        unit_scale + int(loma_cfg["boundary_start"] / distance),
        unit_scale + int(loma_cfg["boundary_end"] / distance),
    )
    peaks = loma.get_prominences(pos_loma, labels)
    boundaries = loma.get_boundaries(peaks, neg_loma, labels)

    return [
        WordProminence(
            label=label,
            start=round(start / FRAME_RATE, 4),
            end=round(end / FRAME_RATE, 4),
            prominence=round(float(peak[1]), 4),
            peak_time=round(float(peak[0]) / FRAME_RATE, 4),
            boundary=round(float(boundary[1]), 4),
        )
        for (start, end, label), peak, boundary in zip(labels, peaks, boundaries)
    ]


# --- normalise: raw word prominences -> [0, 1] ------------------------------

@dataclass(frozen=True)
class FixedScale:
    """
    value / scale, clipped to [0, 1]. The same scale for every clip keeps
    scores comparable across clips; the toolkit standardises each clip's
    combined signal, so raw values already share a rough scale. The default
    is about the 97th percentile of raw word values in data/much_as_i_did
    (1,604 words; median 0.51, maximum 2.47).
    """

    scale: float = 1.5

    def __call__(self, raw: np.ndarray) -> np.ndarray:
        return np.clip(raw / self.scale, 0.0, 1.0)


@dataclass(frozen=True)
class ClipMax:
    """value / the clip's largest value: 1 is always the clip's most prominent word."""

    def __call__(self, raw: np.ndarray) -> np.ndarray:
        top = raw.max(initial=0.0)
        return raw / top if top > 0 else np.zeros_like(raw)


# --- spread: word prominence -> phones --------------------------------------

def _word_of(phone: PhoneFeatures, words: list[WordProminence]) -> int | None:
    middle = (phone.start + phone.end) / 2
    return next((i for i, word in enumerate(words) if word.start <= middle < word.end), None)


def spread_over_word(phones: list[PhoneFeatures], words: list[WordProminence], scores: list[float]) -> list[float | None]:
    """Every phone gets its word's prominence."""
    owners = [_word_of(phone, words) for phone in phones]
    return [None if w is None else scores[w] for w in owners]


def spread_to_peak_syllable(
    phones: list[PhoneFeatures], words: list[WordProminence], scores: list[float]
) -> list[float | None]:
    """
    The syllable holding the word's LOMA peak gets the word's prominence and
    the word's other syllables get 0. A word without a nucleus falls back to
    spread_over_word.
    """
    owners = [_word_of(phone, words) for phone in phones]
    nuclei = syllable_nuclei(phones)
    peak_nucleus: dict[int, int] = {}
    for w, word in enumerate(words):
        candidates = [i for i, phone in enumerate(phones) if owners[i] == w and phone.is_nucleus]
        if candidates:
            peak_nucleus[w] = min(
                candidates,
                key=lambda i: 0.0 if phones[i].start <= word.peak_time < phones[i].end
                else min(abs(phones[i].start - word.peak_time), abs(phones[i].end - word.peak_time)),
            )
    labels: list[float | None] = []
    for i, w in enumerate(owners):
        if w is None:
            labels.append(None)
        elif w not in peak_nucleus or nuclei[i] is None:
            labels.append(scores[w])
        else:
            labels.append(scores[w] if nuclei[i] == peak_nucleus[w] else 0.0)
    return labels


Spread = Callable[[list[PhoneFeatures], list[WordProminence], list[float]], list[float | None]]


class WaveletLabeller:
    def __init__(
        self,
        *,
        config: dict[str, Any] | None = None,
        spread: Spread = spread_over_word,
        normalise: Callable[[np.ndarray], np.ndarray] = FixedScale(),
        speaker_f0_range: bool = True,
        name: str = "wavelet",
    ) -> None:
        """
        config overrides keys of the toolkit's default.yaml. speaker_f0_range
        replaces its fixed 50-400 Hz pitch search with the range the feature
        extractor found for this speaker, when the features record one.
        """
        self.config = load_config(config)
        self.spread = spread
        self.normalise = normalise
        self.speaker_f0_range = speaker_f0_range
        self.name = name

    def __call__(self, artifact: ClipArtifact, features: ProsodyFeatures) -> ProminenceLabels:
        config = self.config
        floor = features.details.get("pitch_floor_hz")
        ceiling = features.details.get("pitch_ceiling_hz")
        if self.speaker_f0_range and floor and ceiling:
            # The toolkit's pitch tracker crashes when 3 * max_f0 truncates to
            # an odd bin count, so round the ceiling up to an even integer.
            ceiling = 2 * math.ceil(ceiling / 2)
            config = _merge(config, {"f0": {"min_f0": floor, "max_f0": ceiling}})

        words = word_prominences(artifact.audio_path, artifact.alignment_path, config)
        raw = np.array([word.prominence for word in words], dtype=float)
        scores = [round(float(s), 4) for s in self.normalise(raw)]
        return ProminenceLabels(
            self.spread(features.phones, words, scores),
            {
                "words": [
                    {"label": w.label, "start": w.start, "end": w.end, "raw": w.prominence,
                     "score": s, "peak_time": w.peak_time, "boundary": w.boundary}
                    for w, s in zip(words, scores)
                ],
                "f0_range_hz": [config["f0"]["min_f0"], config["f0"]["max_f0"]],
            },
        )

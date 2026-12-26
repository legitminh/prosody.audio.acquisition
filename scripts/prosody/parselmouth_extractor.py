"""Per-phone prosodic features measured with Praat, through parselmouth."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import parselmouth
from praatio import textgrid

from scripts.artifacts import ClipArtifact
from scripts.prosody.prosody_pipeline import PhoneFeatures, ProsodyFeatures


# IPA vowel letters used by MFA's english_mfa phone set.
VOWELS = frozenset("aeiouyæɑɒɐəɚɛɜɝɞɤɨɪɯɵɶʉʊʌʏɔøœ")
SYLLABIC = "̩"
# Praat's widest sensible pitch search for adult speech; narrowed per clip.
FIRST_PASS_FLOOR = 60.0
FIRST_PASS_CEILING = 700.0
TIME_STEP = 0.01


def is_nucleus(label: str) -> bool:
    return bool(label) and (label[0] in VOWELS or SYLLABIC in label)


def _interval_tier(grid: textgrid.Textgrid, name: str, path: Path) -> list[Any]:
    if name not in grid.tierNames:
        raise ValueError(f"{path} has no {name!r} tier; found {grid.tierNames}")
    return list(grid.getTier(name).entries)


def _semitones(hz: np.ndarray, reference: float) -> np.ndarray:
    return 12 * np.log2(hz / reference)


def _optional(value: float) -> float | None:
    return None if np.isnan(value) else round(float(value), 4)


def _pitch(sound: parselmouth.Sound) -> tuple[parselmouth.Pitch, float, float]:
    """
    Two-pass pitch tracking (Hirst 2011): a wide first pass finds the
    speaker's quartiles, which set the floor and ceiling of the second.
    """
    first = sound.to_pitch_ac(time_step=TIME_STEP, pitch_floor=FIRST_PASS_FLOOR, pitch_ceiling=FIRST_PASS_CEILING)
    voiced = first.selected_array["frequency"]
    voiced = voiced[voiced > 0]
    if voiced.size < 10:
        return first, FIRST_PASS_FLOOR, FIRST_PASS_CEILING
    q1, q3 = np.percentile(voiced, [25, 75])
    floor, ceiling = max(0.75 * q1, 40.0), max(1.5 * q3, 0.75 * q1 + 50)
    second = sound.to_pitch_ac(time_step=TIME_STEP, pitch_floor=floor, pitch_ceiling=ceiling)
    return second, floor, ceiling


class ParselmouthExtractor:
    """Measure pitch, intensity, duration and pauses for every MFA phone."""

    name = "parselmouth"

    def __call__(self, artifact: ClipArtifact) -> ProsodyFeatures:
        grid = textgrid.openTextgrid(str(artifact.alignment_path), includeEmptyIntervals=False)
        words = _interval_tier(grid, "words", artifact.alignment_path)
        phones = _interval_tier(grid, "phones", artifact.alignment_path)
        focus_spans = artifact.read_metadata().get("target_spans", [])

        sound = parselmouth.Sound(str(artifact.audio_path)).convert_to_mono()
        pitch, floor, ceiling = _pitch(sound)
        f0_times = pitch.xs()
        f0 = pitch.selected_array["frequency"]
        voiced_f0 = f0[f0 > 0]
        median_hz = float(np.median(voiced_f0)) if voiced_f0.size else float("nan")
        intensity = sound.to_intensity(minimum_pitch=floor, time_step=TIME_STEP)
        db_times = intensity.xs()
        db = intensity.values[0]

        features: list[PhoneFeatures] = []
        for index, phone in enumerate(phones):
            middle = (phone.start + phone.end) / 2
            word_index = next(
                (i for i, word in enumerate(words) if word.start <= middle < word.end), None
            )
            focus_index = next(
                (i for i, span in enumerate(focus_spans) if span["start"] <= middle < span["end"]), None
            )
            in_phone = (f0_times >= phone.start) & (f0_times < phone.end)
            frames = f0[in_phone]
            voiced = frames > 0
            hz = frames[voiced]
            st = _semitones(hz, median_hz) if hz.size else np.array([])
            if st.size >= 2:
                slope = float(np.polyfit(f0_times[in_phone][voiced], st, 1)[0])
            else:
                slope = float("nan")
            levels = db[(db_times >= phone.start) & (db_times < phone.end)]

            previous_end = phones[index - 1].end if index else 0.0
            next_start = phones[index + 1].start if index + 1 < len(phones) else phone.end
            features.append(PhoneFeatures(
                label=phone.label,
                start=phone.start,
                end=phone.end,
                duration=round(phone.end - phone.start, 4),
                word_index=word_index,
                word=words[word_index].label if word_index is not None else None,
                focus_index=focus_index,
                is_nucleus=is_nucleus(phone.label),
                # The first phone's lead-in silence is clip padding, not a pause.
                pause_before=round(phone.start - previous_end, 4) if index else 0.0,
                pause_after=round(next_start - phone.end, 4),
                voiced_fraction=round(float(voiced.mean()), 4) if frames.size else 0.0,
                f0_mean_hz=_optional(hz.mean()) if hz.size else None,
                f0_mean_st=_optional(st.mean()) if st.size else None,
                f0_min_st=_optional(st.min()) if st.size else None,
                f0_max_st=_optional(st.max()) if st.size else None,
                f0_start_st=_optional(st[0]) if st.size else None,
                f0_end_st=_optional(st[-1]) if st.size else None,
                f0_slope_st_per_s=_optional(slope),
                intensity_mean_db=_optional(levels.mean()) if levels.size else None,
                intensity_max_db=_optional(levels.max()) if levels.size else None,
            ))

        return ProsodyFeatures(
            speaker={
                "f0_median_hz": _optional(median_hz),
                "f0_p5_st": _optional(np.percentile(_semitones(voiced_f0, median_hz), 5)) if voiced_f0.size else None,
                "f0_p95_st": _optional(np.percentile(_semitones(voiced_f0, median_hz), 95)) if voiced_f0.size else None,
                "intensity_median_db": _optional(np.median(db)) if db.size else None,
            },
            phones=features,
            details={"pitch_floor_hz": round(floor, 2), "pitch_ceiling_hz": round(ceiling, 2), "time_step_s": TIME_STEP},
        )

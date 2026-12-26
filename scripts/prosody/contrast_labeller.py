"""
Baseline prominence labelling for English by acoustic contrast.

Like ProsoProm, each syllable nucleus is compared with its neighbours: a
nucleus is prominent when it is longer, higher and louder than the nuclei
around it, or carries a large pitch movement. Unlike ProsoProm (tuned on
French, where prominence sits phrase-finally), the contrast window is
symmetric and duration is first normalised per vowel, because English
lexical stress lands anywhere in a word and English vowels differ in
intrinsic length.

The weights are hand-set, not fitted. Treat the scores as a ranking within a
clip until they are calibrated against human prominence judgements.
"""

from __future__ import annotations

import math
from statistics import median

from scripts.artifacts import ClipArtifact
from scripts.prosody.prosody_pipeline import (
    PhoneFeatures,
    ProminenceLabels,
    ProsodyFeatures,
    syllable_nuclei,
)


# Neighbouring nuclei on each side to compare against.
WINDOW = 2
# A pause this long ends a prosodic phrase; contrast doesn't cross it.
PHRASE_PAUSE = 0.25
# Per log2 of relative duration, per semitone, per semitone, per dB.
WEIGHTS = {"duration": 1.5, "pitch": 0.35, "movement": 0.2, "intensity": 0.25}
BIAS = -1.0


def _contrast(value: float | None, neighbours: list[float | None]) -> float:
    others = [v for v in neighbours if v is not None]
    if value is None or not others:
        return 0.0
    return value - sum(others) / len(others)


class ContrastLabeller:
    name = "contrast-en-v1"

    def __init__(self, weights: dict[str, float] | None = None, bias: float = BIAS) -> None:
        self.weights = {**WEIGHTS, **(weights or {})}
        self.bias = bias

    def __call__(self, artifact: ClipArtifact, features: ProsodyFeatures) -> ProminenceLabels:
        phones = features.phones
        nuclei = [i for i, phone in enumerate(phones) if phone.is_nucleus]
        typical = self._typical_durations([phones[i] for i in nuclei])

        # Split nuclei into phrases at long pauses.
        phrases: list[list[int]] = [[]]
        for i in nuclei:
            if phrases[-1] and any(p.pause_before >= PHRASE_PAUSE for p in phones[phrases[-1][-1] + 1:i + 1]):
                phrases.append([])
            phrases[-1].append(i)

        scores: dict[int, float] = {}
        for phrase in phrases:
            for position, i in enumerate(phrase):
                around = phrase[max(0, position - WINDOW):position] + phrase[position + 1:position + 1 + WINDOW]
                phone = phones[i]
                movement = (
                    None if phone.f0_max_st is None or phone.f0_min_st is None
                    else phone.f0_max_st - phone.f0_min_st
                )
                logit = self.bias + (
                    self.weights["duration"] * _contrast(
                        self._relative_duration(phone, typical),
                        [self._relative_duration(phones[j], typical) for j in around],
                    )
                    + self.weights["pitch"] * _contrast(phone.f0_max_st, [phones[j].f0_max_st for j in around])
                    + self.weights["movement"] * (movement or 0.0)
                    + self.weights["intensity"] * _contrast(
                        phone.intensity_max_db, [phones[j].intensity_max_db for j in around]
                    )
                )
                scores[i] = round(1 / (1 + math.exp(-logit)), 4)

        # Every other phone takes its nucleus's score.
        return ProminenceLabels([None if n is None else scores[n] for n in syllable_nuclei(phones)])

    @staticmethod
    def _typical_durations(nuclei: list[PhoneFeatures]) -> dict[str, float]:
        by_label: dict[str, list[float]] = {}
        for phone in nuclei:
            by_label.setdefault(phone.label, []).append(phone.duration)
        overall = median(p.duration for p in nuclei) if nuclei else 0.0
        # One token says nothing about the vowel's typical length.
        return {
            label: median(durations) if len(durations) >= 2 else overall
            for label, durations in by_label.items()
        }

    @staticmethod
    def _relative_duration(phone: PhoneFeatures, typical: dict[str, float]) -> float | None:
        reference = typical.get(phone.label)
        if not reference or phone.duration <= 0:
            return None
        return math.log2(phone.duration / reference)

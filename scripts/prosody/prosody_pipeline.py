"""
Write prosody_analysis.json into each aligned snippet artifact.

The pipeline has two pluggable sections:
1. A FeatureExtractor measures raw per-phone prosody (pitch, duration, pause,
   intensity, ...) from audio.wav and alignment.TextGrid.
2. A ProminenceLabeller turns those features into a prominence level in
   [0, 1] for every phone, 1 being maximally prominent.

ParselmouthExtractor is the first extractor. LABELLERS lists the labellers
the command line can pick by name.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any, Callable, Protocol

from tqdm import tqdm

from scripts.artifacts import ClipArtifact, discover_artifacts
from scripts.log import error


ANALYSIS_NAME = "prosody_analysis.json"


@dataclass(frozen=True)
class PhoneFeatures:
    """Raw prosodic measurements of one aligned phone. None means unmeasurable."""

    label: str
    start: float
    end: float
    duration: float
    # Index into the TextGrid words tier, and that word's label.
    word_index: int | None
    word: str | None
    # Occurrence index in metadata target_spans when the phone is inside one.
    focus_index: int | None
    # Vowel or syllabic consonant, i.e. a syllable nucleus.
    is_nucleus: bool
    # Silence between the previous/next phone and this one, in seconds.
    pause_before: float
    pause_after: float
    voiced_fraction: float
    f0_mean_hz: float | None
    # Relative pitch: semitones above the clip's median f0.
    f0_mean_st: float | None
    f0_min_st: float | None
    f0_max_st: float | None
    f0_start_st: float | None
    f0_end_st: float | None
    # Pitch movement: least-squares slope over voiced frames.
    f0_slope_st_per_s: float | None
    intensity_mean_db: float | None
    intensity_max_db: float | None


@dataclass(frozen=True)
class ProsodyFeatures:
    # Clip-wide reference values, such as the median f0 relative pitch uses.
    speaker: dict[str, Any]
    phones: list[PhoneFeatures]
    # Extra settings worth keeping, such as the pitch range searched.
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProsodyFeatures:
        return cls(
            speaker=data["speaker"],
            phones=[PhoneFeatures(**phone) for phone in data["phones"]],
            details=data.get("details", {}),
        )


@dataclass(frozen=True)
class ProminenceLabels:
    # One prominence in [0, 1] per phone, in features.phones order; None where
    # the labeller could not decide.
    phones: list[float | None]
    # Extra output worth keeping, such as raw word-level scores.
    details: dict[str, Any] = field(default_factory=dict)


class FeatureExtractor(Protocol):
    """A measuring technique. name keys the features in prosody_analysis.json."""

    name: str

    def __call__(self, artifact: ClipArtifact) -> ProsodyFeatures: ...


class ProminenceLabeller(Protocol):
    """
    A labelling technique. name keys its labels, so labels from different
    techniques sit side by side.
    """

    name: str

    def __call__(self, artifact: ClipArtifact, features: ProsodyFeatures) -> ProminenceLabels:
        """
        Label every phone in features. artifact gives access to the audio and
        alignment for labellers that analyse the signal themselves.
        """
        ...


def syllable_nuclei(phones: list[PhoneFeatures]) -> list[int | None]:
    """
    Map each phone to the index of its syllable nucleus: itself for a
    nucleus, else the nearest nucleus in the same word, or None when the word
    has none. A consonant midway between two nuclei opens the later syllable
    (maximal onset). A stand-in for syllabification, which MFA doesn't
    provide.
    """
    nuclei = [i for i, phone in enumerate(phones) if phone.is_nucleus]
    owners: list[int | None] = []
    for i, phone in enumerate(phones):
        same_word = [
            j for j in nuclei
            if phone.word_index is not None and phones[j].word_index == phone.word_index
        ]
        owners.append(i if phone.is_nucleus else min(same_word, key=lambda j: (abs(j - i), j < i), default=None))
    return owners


def read_analysis(artifact: ClipArtifact) -> dict[str, Any]:
    path = artifact.directory / ANALYSIS_NAME
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_analysis(artifact: ClipArtifact, analysis: dict[str, Any]) -> None:
    (artifact.directory / ANALYSIS_NAME).write_text(
        json.dumps(analysis, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def prosody_pipeline(
    items_dir: Path,
    extractor: FeatureExtractor,
    labellers: ProminenceLabeller | list[ProminenceLabeller] | None = None,
    *,
    overwrite: bool = False,
) -> dict[Path, dict[str, Any]]:
    """
    Extract features and label prominence for the aligned artifacts beneath
    items_dir, writing <artifact>/prosody_analysis.json.

    labellers may be one labeller or several, run in order. Features from the
    same extractor are reused, and labels from the same labeller are kept,
    unless overwrite is set. New features discard every earlier label, since
    labels describe the features they were made from.
    Returns the analyses written this run by artifact directory.
    """
    if labellers is None:
        labellers = []
    elif not isinstance(labellers, list):
        labellers = [labellers]
    artifacts = [a for a in discover_artifacts(items_dir) if a.alignment_path.is_file()]
    if not artifacts:
        raise ValueError(f"No audio.wav/alignment.TextGrid artifact pairs found in {items_dir}")

    results: dict[Path, dict[str, Any]] = {}
    for artifact in tqdm(artifacts, desc="Prosody", unit="clip"):
        analysis = read_analysis(artifact)
        changed = False

        if overwrite or analysis.get("extractor") != extractor.name:
            try:
                features = extractor(artifact)
            except Exception as exc:
                error(f"prosody feature extraction failed for {artifact.directory.name}: {exc}")
                continue
            analysis = {"extractor": extractor.name, "features": features.to_dict(), "prominence": {}}
            changed = True

        features = ProsodyFeatures.from_dict(analysis["features"])
        for labeller in labellers:
            if not overwrite and labeller.name in analysis["prominence"]:
                continue
            try:
                labels = labeller(artifact, features)
                if len(labels.phones) != len(features.phones):
                    raise RuntimeError(f"labeller returned {len(labels.phones)} labels for {len(features.phones)} phones")
            except Exception as exc:
                error(f"prominence labelling failed for {artifact.directory.name} with {labeller.name}: {exc}")
                # Don't let labels from an earlier run pass for this run's.
                changed |= analysis["prominence"].pop(labeller.name, None) is not None
            else:
                analysis["prominence"][labeller.name] = {"phones": labels.phones, **labels.details}
                changed = True

        if changed:
            write_analysis(artifact, analysis)
            results[artifact.directory] = analysis
    return results


def _contrast() -> ProminenceLabeller:
    from scripts.prosody.contrast_labeller import ContrastLabeller
    return ContrastLabeller()


def _wavelet() -> ProminenceLabeller:
    from scripts.prosody.wavelet_labeller import WaveletLabeller
    return WaveletLabeller()


# Command-line names for labellers, imported only when picked.
LABELLERS: dict[str, Callable[[], ProminenceLabeller]] = {
    "contrast": _contrast,
    "wavelet": _wavelet,
}


def main() -> None:
    from scripts.prosody.parselmouth_extractor import ParselmouthExtractor

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("items_dir", type=Path, help="folder of artifact folders, e.g. data/some_people")
    parser.add_argument(
        "--labeller", action="append", choices=sorted(LABELLERS),
        help="labeller to run; repeat for several (default: wavelet)",
    )
    parser.add_argument("--no-label", action="store_true", help="extract features only")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    names = [] if args.no_label else args.labeller or ["wavelet"]
    labellers = [LABELLERS[name]() for name in names]
    results = prosody_pipeline(args.items_dir, ParselmouthExtractor(), labellers, overwrite=args.overwrite)
    print(f"Wrote {ANALYSIS_NAME} for {len(results)} clips in {args.items_dir}")


if __name__ == "__main__":
    main()

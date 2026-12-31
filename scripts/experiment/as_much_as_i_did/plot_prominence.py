"""
Bar graph of prominence (emphases.json) for each subject category
(subject_difference.json): mean, 95% confidence interval, every occurrence as a
dot, and the number of occurrences.

    uv run python -m scripts.experiment.as_much_as_i_did.plot_prominence
    uv run python -m scripts.experiment.as_much_as_i_did.plot_prominence --measure i-did
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import stats

from scripts.artifacts import discover_artifacts, query_slug
from scripts.experiment.as_much_as_i_did.run import LABELS, QUERY, read_labels
from scripts.log import error


SCORES_NAME = "emphases.json"
PHRASE = QUERY.split()
MEASURES = {
    "i": 'Prominence of "I"',
    "did": 'Prominence of "did"',
    "much": 'Prominence of "much"',
    "i-did": 'Prominence of "I" minus "did"',
}
BAR, INK, MUTED, GRID = "#84b9f3", "#191919", "#666666", "#e4e4e4"


def phrase_words(words: list[dict]) -> list[dict[str, dict]]:
    """Return {"much": word, "as": ..., "i": ..., "did": ...} per occurrence, in order."""
    words = [word for word in words if word["word"]]  # pauses can fall inside the phrase
    spoken = [word["word"].lower() for word in words]
    return [
        dict(zip(PHRASE, words[i:i + len(PHRASE)]))
        for i in range(len(words) - len(PHRASE) + 1)
        if spoken[i:i + len(PHRASE)] == PHRASE
    ]


def measure_value(phrase: dict[str, dict], measure: str) -> float:
    if measure == "i-did":
        return phrase["i"]["prominence"] - phrase["did"]["prominence"]
    return phrase[measure]["prominence"]


def collect(
    items_dir: Path, model: str, measure: str, min_word_duration: float = 0,
) -> dict[str, list[float]]:
    """Return the measure for every labelled and scored occurrence, by category."""
    values: dict[str, list[float]] = {label: [] for label in LABELS}
    for artifact in discover_artifacts(items_dir):
        entries = read_labels(artifact).get(model)
        path = artifact.directory / SCORES_NAME
        if not entries or not path.is_file():
            continue
        phrases = phrase_words(json.loads(path.read_text(encoding="utf-8"))["words"])
        # Transcript and TextGrid split words differently, so pair by order.
        if len(phrases) != len(entries):
            error(f"skipped {artifact.directory.name}: {len(entries)} labels but {len(phrases)} scored phrases")
            continue
        for entry, phrase in zip(entries, phrases):
            shortest = min(word["end"] - word["start"] for word in phrase.values())
            if entry["label"] is None or shortest < min_word_duration:
                error(f"skipped {artifact.directory.name}: "
                      + ("no valid label" if entry["label"] is None else f"{shortest * 1000:.0f} ms word"))
                continue
            values[entry["label"]].append(measure_value(phrase, measure))
    return values


def confidence_interval(values: list[float]) -> float:
    """Half-width of the 95% t interval of the mean; nan below two values."""
    if len(values) < 2:
        return float("nan")
    return float(stats.t.ppf(0.975, len(values) - 1) * stats.sem(values))


def plot(values: dict[str, list[float]], measure: str, model: str, path: Path) -> None:
    figure, axes = plt.subplots(figsize=(7, 4.8), dpi=200)
    jitter = np.random.default_rng(0)
    for x, scores in enumerate(values.values()):
        if not scores:
            continue
        mean, half = float(np.mean(scores)), confidence_interval(scores)
        axes.bar(x, mean, width=0.4, color=BAR, zorder=2)
        axes.scatter(x + jitter.uniform(-0.13, 0.13, len(scores)), scores, s=16,
                     color=MUTED, alpha=0.5, linewidths=0, zorder=3, clip_on=False)
        if half == half:
            axes.errorbar(x, mean, yerr=half, color=INK, linewidth=1.5, capsize=5, zorder=4)
        axes.annotate(f"{mean:.3f}", (x + 0.2, mean), xytext=(5, 0), textcoords="offset points",
                      va="center", color=INK, fontsize=10)
    axes.axhline(0, color=MUTED, linewidth=0.8, zorder=2)
    axes.set_xlim(-0.5, len(values) - 0.3)
    axes.set_xticks(range(len(values)), [f"{label}\nn = {len(scores)}" for label, scores in values.items()],
                    fontsize=11, color=INK)
    axes.set_xlabel('Subject compared with "I"', color=MUTED)
    axes.set_ylabel("emphases score", color=MUTED)
    axes.tick_params(length=0, labelcolor=INK)
    axes.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
    axes.set_axisbelow(True)
    axes.spines[:].set_visible(False)
    figure.suptitle(f'{MEASURES[measure]} in "much as I did"', x=0.02, ha="left", fontsize=14, color=INK)
    figure.text(0.02, 0.905, f"Bars: mean. Error bars: 95% CI. Dots: single occurrences. Labels: {model}",
                fontsize=9, color=MUTED)
    figure.tight_layout(rect=(0, 0, 1, 0.92))
    figure.savefig(path, facecolor="white")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--items-dir", type=Path, default=Path("data") / query_slug(QUERY))
    parser.add_argument("--model", default="qwen3:8b", help="whose subject labels to use")
    parser.add_argument("--measure", choices=MEASURES, default="i")
    parser.add_argument("--min-word-duration", type=float, default=0, metavar="SECONDS",
                        help="skip phrases with a word shorter than this, which suggests a bad alignment")
    parser.add_argument("--output", type=Path, help="default: <items-dir>/prominence_<measure>.png")
    args = parser.parse_args()

    values = collect(args.items_dir, args.model, args.measure, args.min_word_duration)
    if not any(values.values()):
        raise SystemExit("Nothing to plot: run run.py for labels and score_prominence.py for scores first")
    for label, scores in values.items():
        mean = f"{np.mean(scores):.3f} ± {confidence_interval(scores):.3f}" if scores else "-"
        print(f"{label:10} n={len(scores):<5} {mean}")
    path = args.output or args.items_dir / f"prominence_{args.measure}.png"
    plot(values, args.measure, args.model, path)
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()

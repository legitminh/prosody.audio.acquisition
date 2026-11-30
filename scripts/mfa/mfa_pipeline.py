from pathlib import Path

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess

from praatio import textgrid
from praatio.utilities.constants import Interval, Point


DEFAULT_MODEL = "MontrealCorpusTools/english_mfa"
DEFAULT_CONDA_ENV = "aligner"

@dataclass(frozen=True)
class TimeSpan:
    start: float
    end: float

@dataclass(frozen=True)
class AlignmentResult:
    audio_path: Path
    textgrid_path: Path
    spans: tuple[TimeSpan, ...]


def find_phrase_spans(
    textgrid_path: Path,
    focus_text: str,
) -> list[TimeSpan]:
    if not focus_text:
        raise ValueError("focus_text must contain at least one word")
    grid = textgrid.openTextgrid(
        str(textgrid_path),
        includeEmptyIntervals=False,
    )
    words = grid.getTier("words").entries

    target_words = focus_text.casefold().split()
    spans: list[TimeSpan] = []

    window_size = len(target_words)

    for index in range(len(words) - window_size + 1):
        window = words[index:index + window_size]
        window_labels = [interval.label.casefold() for interval in window]

        if window_labels == target_words:
            start_time : int = -1
            end_time : int = -1
            
            if isinstance(window[0], Interval):
                start_time = window[0].start
            else:
                start_time = window[0].time

            if isinstance(window[-1], Interval):
                end_time = window[-1].end
            else:
                end_time = window[-1].time

            spans.append(TimeSpan(start_time, end=end_time))

    return spans

def validate_mfa_corpus(corpus_dir: Path) -> list[Path]:
    if not corpus_dir.is_dir():
        raise ValueError(f"Corpus directory does not exist: {corpus_dir}")

    audio_files = sorted(corpus_dir.rglob("*.wav"))

    if not audio_files:
        raise ValueError(f"No WAV files found in {corpus_dir}")

    problems: list[str] = []

    for audio_path in audio_files:
        transcript_path = audio_path.with_suffix(".lab")

        if not transcript_path.is_file():
            problems.append(
                f"missing transcript for {audio_path}: "
                f"expected {transcript_path}"
            )
            continue

        if not transcript_path.read_text(encoding="utf-8").strip():
            problems.append(f"empty transcript: {transcript_path}")

    if problems:
        formatted = "\n".join(f"- {problem}" for problem in problems)
        raise ValueError(f"Invalid MFA corpus:\n{formatted}")

    return audio_files


def mfa_pipeline(
    corpus_dir: Path,
    focus_text: str,
    output_dir: Path,
    *,
    model: str = DEFAULT_MODEL,
    conda_env: str = DEFAULT_CONDA_ENV,
) -> list[AlignmentResult]:
    """
    Align a corpus and locate every occurrence of focus_text.

    Each WAV in corpus_dir must have a same-named .lab file containing
    the complete transcript of that WAV.

    MFA TextGrids are written to output_dir. The returned results identify
    the target spans found in each recording.
    """
    corpus_dir = corpus_dir.expanduser().resolve()
    output_dir = output_dir.expanduser().resolve()

    if corpus_dir == output_dir:
        raise ValueError("output_dir must be different from corpus_dir")

    # Validate before launching the expensive external process.
    audio_files = validate_mfa_corpus(corpus_dir)

    # Validate this separately because an all-whitespace target is invalid.
    if not focus_text.split():
        raise ValueError("focus_text must contain at least one word")

    conda_executable = shutil.which("conda")

    if conda_executable is None:
        raise RuntimeError(
            "Could not find conda. MFA is expected in the "
            f"{conda_env!r} Conda environment."
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    command = [
        conda_executable,
        "run",
        "--no-capture-output",
        "-n",
        conda_env,
        "mfa",
        "align_hf",
        str(corpus_dir),
        model,
        str(output_dir),
        "--use_g2p",
        "--single_speaker",
        "--fine_tune",
        "--overwrite",
    ]

    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            f"MFA alignment failed with exit code {error.returncode}"
        ) from error

    results: list[AlignmentResult] = []

    for audio_path in audio_files:
        relative_textgrid = (
            audio_path
            .relative_to(corpus_dir)
            .with_suffix(".TextGrid")
        )
        textgrid_path = output_dir / relative_textgrid

        if not textgrid_path.is_file():
            raise RuntimeError(
                f"MFA did not create the expected TextGrid: {textgrid_path}"
            )

        spans = tuple(
            find_phrase_spans(textgrid_path, focus_text)
        )

        results.append(
            AlignmentResult(
                audio_path=audio_path,
                textgrid_path=textgrid_path,
                spans=spans,
            )
        )

    return results

if __name__ == "__main__":
    corpus_dir = Path("16KHz/wav/i_am_going_to")
    focus_text = "i am going to"
    output_dir = Path("aligned/i_am_going_to_mfa")
    results = mfa_pipeline(corpus_dir, focus_text, output_dir)
    for result in results:
        print(f"{result.audio_path}: {len(result.spans)} occurrences of {focus_text!r}")
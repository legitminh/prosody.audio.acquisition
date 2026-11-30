from pathlib import Path

from dataclasses import dataclass
from pathlib import Path

from praatio import textgrid
from praatio.utilities.constants import Interval, Point

@dataclass(frozen=True)
class TimeSpan:
    start: float
    end: float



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

def mfa_pipeline(dir: Path, focus_text: str, output: Path) -> None:
    """
    a pipe section

    input
        Path to folder of wav files
        string of the focus text
        output : Path

    artifact
        write Pratt TextGrid files of the focus text's start and end to the output
    
    output
        Path to folder of TextGrid files
    """
    
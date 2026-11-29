"""
Print warnings and errors above any active tqdm progress bar.
"""
import sys

from tqdm import tqdm

_seen: set[str] = set()


def warn(message: str) -> None:
    """
    Print a warning once; repeats of the same text are dropped.
    """
    if message in _seen:
        return
    _seen.add(message)
    tqdm.write(message, file=sys.stderr)


def error(message: str) -> None:
    tqdm.write(f"ERROR: {message}", file=sys.stderr)

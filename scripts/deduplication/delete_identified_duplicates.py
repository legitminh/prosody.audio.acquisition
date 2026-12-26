from pathlib import Path
import shutil

from scripts.log import warn
from scripts.deduplication.removal import Removal
from scripts.artifacts import AUDIO_NAME, METADATA_NAME


def delete_identified_duplicates(removals: list[Removal]) -> list[Path]:
    """
    Delete the `removed` file of every Removal from identify_duplicates_from_*_out.

    Refuses to run if a file is both removed and kept somewhere, and skips a
    removal whose kept file is missing, so a clip is never deleted along with
    every copy of it.
    Returns a sorted list of the deleted file paths.
    """
    to_remove = {removal.removed for removal in removals}
    both = sorted(to_remove & {removal.kept for removal in removals})
    if both:
        raise ValueError(f"files are marked both removed and kept: {', '.join(map(str, both))}")

    deleted = set()
    for removal in removals:
        if not removal.kept.is_file():
            warn(f"not deleting {removal.removed.name}: the file it duplicates, {removal.kept.name}, is missing")
            continue
        if removal.removed.is_file():
            if (
                removal.removed.name == AUDIO_NAME
                and (removal.removed.parent / METADATA_NAME).is_file()
            ):
                shutil.rmtree(removal.removed.parent)
            else:
                removal.removed.unlink()
            deleted.add(removal.removed)

    return sorted(deleted)

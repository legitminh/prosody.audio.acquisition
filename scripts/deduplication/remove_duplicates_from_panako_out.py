from pathlib import Path

from scripts.deduplication.delete_identified_duplicates import delete_identified_duplicates
from scripts.deduplication.identify_duplicates_from_panako_out import identify_duplicates_from_panako_out


def remove_duplicates_from_panako_out(result_path: Path, fake_remove = False) -> list[Path]:
    """
    Read Panako's query output and remove duplicate WAV files, including
    sped-up, slowed-down and byte-identical copies.
    With fake_remove, nothing is deleted and the files that would be are returned.

    Only files in the same folder as result_path are ever deleted.
    Returns a sorted list of removed file paths.
    """
    removals = identify_duplicates_from_panako_out(result_path)
    if fake_remove:
        return sorted(removal.removed for removal in removals)
    return delete_identified_duplicates(removals)

if __name__ == "__main__":
    from scripts.constants import PANAKO_DEDUPLICATION_RESULT_FILE_NAME
    panako_out_path = Path("16KHz/wav/object") / PANAKO_DEDUPLICATION_RESULT_FILE_NAME
    remove_duplicates_from_panako_out(panako_out_path, fake_remove=True)

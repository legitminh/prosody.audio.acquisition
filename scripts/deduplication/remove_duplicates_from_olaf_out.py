
from pathlib import Path

from scripts.deduplication.delete_identified_duplicates import delete_identified_duplicates
from scripts.deduplication.identify_duplicates_from_olaf_out import identify_duplicates_from_olaf_out


def remove_duplicates_from_olaf_out(json_path: Path, fake_remove = False) -> list[Path]:
    """
    Read Olaf's deduplication output and remove duplicate WAV files.
    With fake_remove, nothing is deleted and the files that would be are returned.

    Only files in the same folder as json_path are ever deleted.
    Returns a sorted list of removed file paths.
    """
    removals = identify_duplicates_from_olaf_out(json_path)
    if fake_remove:
        return sorted(removal.removed for removal in removals)
    return delete_identified_duplicates(removals)

if __name__ == "__main__":
    from pathlib import Path
    olaf_out_path = Path("16KHz/wav/object/dedup_results.json")
    remove_duplicates_from_olaf_out(olaf_out_path)

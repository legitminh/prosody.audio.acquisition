import json
from pathlib import Path

from scripts.deduplication.removal import Removal, point_to_kept

from scripts.constants import DEDUPLICATION_THRESHOLD
from scripts.artifacts import audio_files


def identify_duplicates_from_olaf_out(json_path: Path) -> list[Removal]:
    """
    Read Olaf's deduplication output and decide which WAV files are duplicates.
    Nothing is deleted; pass the result to delete_identified_duplicates.

    Assumes all WAV files have the same duration.
    Only files in the same folder as json_path are ever marked for removal.
    Returns one Removal per duplicate, in the order they were found.

    by: ChatGPT
    """
    # Parse concatenated JSON objects.
    content = json_path.read_text(encoding="utf-8")
    decoder = json.JSONDecoder()
    records = []

    index = 0

    while index < len(content):
        if content[index].isspace():
            index += 1
            continue

        record, index = decoder.raw_decode(content, index)
        records.append(record)

    folder = json_path.parent.resolve()
    allowed = {path.resolve() for path in audio_files(folder)}
    removed = set()
    removals = []

    # Process matching audio files.
    for record in records:
        query = Path(record["query_path"]).resolve()
        duration = record["query_duration_seconds"]

        if query in removed or not query.is_file():
            continue

        if duration <= 0:
            continue

        for match in record["matches"]:
            reference = Path(match["path"]).resolve()

            if reference == query:
                continue

            if reference in removed or not reference.is_file():
                continue

            if reference not in allowed or query not in allowed:
                continue

            matched_duration = min(
                match["query_stop"] - match["query_start"],
                match["reference_stop"] - match["reference_start"]
            )

            similarity = matched_duration / duration

            if similarity >= DEDUPLICATION_THRESHOLD:
                removed.add(reference)
                removals.append(Removal(reference, query))

    return point_to_kept(removals)

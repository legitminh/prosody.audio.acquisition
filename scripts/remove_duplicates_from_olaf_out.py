
import json
from pathlib import Path


def remove_duplicates_from_olaf_out(json_path: Path) -> list[Path]:
    """
    Read Olaf's deduplication output and remove duplicate WAV files.

    Assumes all WAV files have the same duration.
    Only files in the same folder as json_path are ever deleted.
    Returns a list of removed file paths.

    by: ChatGPT
    """
    SIMILARITY_THRESHOLD = 0.5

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
    removed = set()

    # Process matching audio files.
    for record in records:
        query = Path(record["query_path"])
        duration = record["query_duration_seconds"]

        if query in removed or not query.is_file():
            continue

        if duration <= 0:
            continue

        for match in record["matches"]:
            reference = Path(match["path"])

            if reference == query:
                continue

            if reference in removed or not reference.is_file():
                continue

            if reference.parent.resolve() != folder:
                continue

            matched_duration = min(
                match["query_stop"] - match["query_start"],
                match["reference_stop"] - match["reference_start"]
            )

            similarity = matched_duration / duration

            if similarity >= SIMILARITY_THRESHOLD:
                reference.unlink()
                removed.add(reference)

    return sorted(removed)

if __name__ == "__main__":
    from pathlib import Path
    olaf_out_path = Path("16KHz/wav/object/dedup_results.json")
    remove_duplicates_from_olaf_out(olaf_out_path)
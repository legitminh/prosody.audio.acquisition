import hashlib
import wave
from pathlib import Path

from scripts.log import warn
from scripts.deduplication.removal import Removal, point_to_kept
from scripts.constants import DEDUPLICATION_THRESHOLD
from scripts.artifacts import audio_files
# Columns of a `panako query` result row, separated by ";":
# index; total; query path; query start; query stop; match path; match id;
# match start; match stop; match score; time factor; frequency factor; seconds with match
QUERY_PATH, QUERY_START, QUERY_STOP = 2, 3, 4
MATCH_PATH, MATCH_START, MATCH_STOP = 5, 7, 8
COLUMNS = 13


def read_panako_rows(result_path: Path) -> list[list[str]]:
    """
    The match rows of `panako query` output, skipping its banner, header and
    the rows of queries that matched nothing (match path "null").
    """
    rows = []
    for line in result_path.read_text(encoding="utf-8").splitlines():
        fields = [field.strip() for field in line.split(";")]
        if len(fields) != COLUMNS or not fields[0].isdigit():
            continue
        if fields[MATCH_PATH] == "null":
            continue
        rows.append(fields)
    # Panako answers queries in parallel; put them back in input (file) order
    return sorted(rows, key=lambda fields: int(fields[0]))


def duration_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def identify_duplicates_from_panako_out(result_path: Path) -> list[Removal]:
    """
    Read Panako's query output and decide which WAV files are duplicates.
    Nothing is deleted; pass the result to delete_identified_duplicates.

    A match counts when it spans at least SIMILARITY_THRESHOLD of the query
    clip; the query is kept and the matched clip is removed. Queries are
    handled in file order, so the first clip of each group survives. Panako reports
    sped-up or slowed-down copies too, so those are removed like exact ones.

    Panako identifies audio by a hash of the file, so byte-identical files are
    stored once and can't match each other. Those are found here by hashing.

    Only files in the same folder as result_path are ever marked for removal.
    Returns one Removal per duplicate, in the order they were found.
    """
    folder = result_path.parent.resolve()
    allowed = {path.resolve() for path in audio_files(folder)}
    removed = set()
    removals = []

    # Byte-identical copies: keep the first by name. Panako may report any of
    # them as the match, so each removed copy stands for the one that was kept.
    first_by_hash = {}
    kept_twin = {}
    for path in sorted(allowed):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in first_by_hash:
            removed.add(path)
            removals.append(Removal(path, first_by_hash[digest]))
            kept_twin[path] = first_by_hash[digest]
        else:
            first_by_hash[digest] = path

    durations = {}
    for row in read_panako_rows(result_path):
        query = Path(row[QUERY_PATH]).resolve()
        query = kept_twin.get(query, query)
        reference = Path(row[MATCH_PATH]).resolve()
        reference = kept_twin.get(reference, reference)

        if query in removed or not query.is_file():
            continue

        if reference == query:
            continue

        if reference in removed or not reference.is_file():
            continue

        if reference not in allowed or query not in allowed:
            continue

        if query not in durations:
            try:
                durations[query] = duration_seconds(query)
            except (wave.Error, EOFError) as e:
                warn(f"could not read the duration of {query.name}: {e}")
                durations[query] = 0.0
        duration = durations[query]

        if duration <= 0:
            continue

        matched_duration = min(
            float(row[QUERY_STOP]) - float(row[QUERY_START]),
            float(row[MATCH_STOP]) - float(row[MATCH_START]),
        )

        if matched_duration / duration >= DEDUPLICATION_THRESHOLD:
            removed.add(reference)
            removals.append(Removal(reference, query))

    return point_to_kept(removals)

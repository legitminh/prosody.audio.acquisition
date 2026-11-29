from pathlib import Path
from typing import NamedTuple


class Removal(NamedTuple):
    """
    One duplicate to delete: `removed` is a copy of `kept`, which stays.
    """
    removed: Path
    kept: Path


def point_to_kept(removals: list[Removal]) -> list[Removal]:
    """
    Make every `kept` a file that really is kept.

    Files are judged one at a time, so a clip can remove a duplicate and later
    be removed itself (A removes B, then C removes A). Each such removal is
    re-pointed along the chain to the file that survives (B is kept as C).
    """
    kept_for = {removal.removed: removal.kept for removal in removals}
    settled = []
    for removal in removals:
        kept, seen = removal.kept, {removal.removed}
        while kept in kept_for:
            if kept in seen:
                raise ValueError(f"removals form a cycle through {kept}")
            seen.add(kept)
            kept = kept_for[kept]
        settled.append(Removal(removal.removed, kept))
    return settled

from typing import Final

DEDUPLICATION_RESULT_FILE_NAME: Final = "dedup_results.json"

PANAKO_DEDUPLICATION_RESULT_FILE_NAME: Final = "dedup_results.csv"

# Treat clips as duplicates when at least half of the shorter query is matched.
# This deliberately tolerates lead-in/out differences and speed-altered uploads.
DEDUPLICATION_THRESHOLD: Final = 0.5

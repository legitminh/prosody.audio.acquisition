import json
import shutil
import subprocess
from pathlib import Path

import pytest


requires_sox = pytest.mark.skipif(shutil.which("sox") is None, reason="sox not installed")
requires_olaf = pytest.mark.skipif(shutil.which("olaf") is None, reason="olaf not installed")


def make_noise_wav(path: Path, seconds: int = 20, rate: int = 16000, channels: int = 1, kind: str = "whitenoise") -> Path:
    """
    Write a random noise wav with sox. Every call gives different content,
    so two calls never fingerprint as duplicates but a copy of one does.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["sox", "-n", "-r", str(rate), "-c", str(channels), str(path),
         "synth", str(seconds), kind, "tremolo", "3", "90"],
        check=True,
    )
    return path


def olaf_record(query_path: Path, duration: float, matches: list[dict]) -> dict:
    """
    One record shaped like `olaf dedup --format json` output.
    """
    return {
        "query_index": 1,
        "total_queries": 1,
        "query_path": str(query_path),
        "query_offset": 0.0,
        "query_fingerprints": 100,
        "query_duration_seconds": duration,
        "fingerprints_per_second": 5.0,
        "search_time_seconds": 0.01,
        "realtime_factor": 2000.0,
        "matches": matches,
    }


def olaf_match(path: Path, query_span: tuple[float, float], reference_span: tuple[float, float] | None = None) -> dict:
    reference_span = reference_span or query_span
    return {
        "match_count": 50,
        "query_start": query_span[0],
        "query_stop": query_span[1],
        "path": str(path),
        "match_identifier": 1,
        "reference_start": reference_span[0],
        "reference_stop": reference_span[1],
    }


def write_olaf_output(path: Path, records: list[dict]) -> Path:
    """
    Olaf writes pretty-printed JSON objects one after another, not a JSON array.
    """
    path.write_text("\n".join(json.dumps(r, indent=2) for r in records) + "\n", encoding="utf-8")
    return path

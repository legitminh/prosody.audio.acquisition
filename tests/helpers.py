import json
import math
import random
import shutil
import struct
import subprocess
import wave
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


requires_panako = pytest.mark.skipif(
    shutil.which("panako") is None or not Path("~/.panako/panako.jar").expanduser().is_file(),
    reason="panako not installed",
)


def make_melody_wav(path: Path, seed: int, seconds: int = 20, rate: int = 16000) -> Path:
    """
    Write a random melody of short tones. Panako fingerprints pitched content,
    so noise from make_noise_wav doesn't work for it. Each seed is a different tune.
    """
    rnd = random.Random(seed)
    frames = bytearray()
    while len(frames) < seconds * rate * 2:
        freq = 220 * 2 ** (rnd.randint(0, 36) / 12)
        n = int(rate * rnd.uniform(0.12, 0.4))
        for i in range(n):
            envelope = min(1, i / 200, (n - i) / 200)
            sample = 0.5 * envelope * (math.sin(2 * math.pi * freq * i / rate) + 0.4 * math.sin(4 * math.pi * freq * i / rate))
            sample += rnd.uniform(-0.02, 0.02)
            frames += struct.pack("<h", int(sample * 20000))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


def change_speed(source: Path, path: Path, factor: float) -> Path:
    """
    Play source `factor` times faster, like a re-upload at another playback
    speed: tempo and pitch both change. Output stays 16 kHz.
    """
    subprocess.run(["sox", str(source), "-r", "16000", str(path), "speed", str(factor)], check=True)
    return path


PANAKO_HEADER = (
    "Processing 1 queries on 1 seperate threads.\n"
    "Index; Total ; Query path;Query start (s);Query stop (s); Match path;Match id; Match start (s); "
    "Match stop (s); Match score; Time factor (%); Frequency factor(%); Seconds with match (%)\n"
)


def panako_row(query_path: Path | None, query_span: tuple[float, float], match_path: Path | None,
               match_span: tuple[float, float] | None = None, index: int = 1, time_factor: float = 1.0) -> str:
    """
    One row shaped like `panako query` output. match_path None is a query without a match.
    """
    if match_path is None:
        return f"{index} ; 1 ; {query_path} ; 0.000 ; 0.000 ; null ; null ; -1.000 ; -1.000 ; -1 ; -1.000 % ; -1.000 %; 0.00"
    match_span = match_span or query_span
    return (
        f"{index} ; 1 ; {query_path} ; {query_span[0]:.3f} ; {query_span[1]:.3f} ; {match_path} ; 123 ; "
        f"{match_span[0]:.3f} ; {match_span[1]:.3f} ; 100 ; {time_factor:.3f} % ; {time_factor:.3f} %; 1.00"
    )


def write_panako_output(path: Path, rows: list[str]) -> Path:
    path.write_text(PANAKO_HEADER + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def write_silence_wav(path: Path, seconds: float, rate: int = 16000) -> Path:
    """
    A valid wav of the given length, for tests that only need a duration.
    The file name is written into the samples so no two files are byte-identical.
    """
    with wave.open(str(path), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(path.name.encode().ljust(int(seconds * rate) * 2, b"\0"))
    return path

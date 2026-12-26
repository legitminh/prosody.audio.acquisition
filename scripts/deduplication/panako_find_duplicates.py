"""
Setup (Panako 2.1, https://github.com/JorenSix/Panako)
    Install Java 17+, ffmpeg and lmdb
        `brew install openjdk ffmpeg lmdb`
    Clone, build and install Panako into ~/.panako
        `git clone --depth 1 https://github.com/JorenSix/Panako.git && cd Panako`
        `./gradlew shadowJar && ./gradlew install`
    Install the launcher into path so this script can invoke via subprocess
        `sudo cp resources/defaults/panako /usr/local/bin`

Unlike Olaf, the PANAKO strategy matches audio that was sped up or slowed
down (time and frequency factors of 0.8-1.2), so re-uploads at a different
playback speed are still found.
"""
import os
import subprocess
from pathlib import Path

from tqdm import tqdm

from scripts.constants import PANAKO_DEDUPLICATION_RESULT_FILE_NAME
from scripts.log import warn
from scripts.artifacts import audio_files

# Passed to every panako call as KEY=VALUE overrides of ~/.panako/config.properties.
# STRATEGY=PANAKO is the speed-change tolerant algorithm; the config file may say OLAF.
PANAKO_CONFIG: dict[str, str] = {
    "STRATEGY": "PANAKO",
    "AVAILABLE_PROCESSORS": "4",
}

# Where lmdbjava looks for the native lmdb library when JAVA_TOOL_OPTIONS doesn't say.
LMDB_LIBRARY_PATHS = ["/opt/homebrew/opt/lmdb/lib", "/usr/local/opt/lmdb/lib"]

PANAKO_LOG = Path("~/.panako/log/panako_stderr.log").expanduser()


def panako_env() -> dict[str, str]:
    """
    The panako launcher needs the lmdb native library on java.library.path.
    """
    env = dict(os.environ)
    options = env.get("JAVA_TOOL_OPTIONS", "")
    if "java.library.path" not in options:
        library = os.getenv("LMDB_LIBRARY_PATH") or next(
            (path for path in LMDB_LIBRARY_PATHS if Path(path).is_dir()), None
        )
        if library is not None:
            env["JAVA_TOOL_OPTIONS"] = f"{options} -Djava.library.path={library}".strip()
    return env


def panako(command: str, *args: str, bar: tqdm | None = None, output=None) -> None:
    """
    Run one panako command. Its stdout lines go to `output` when given; each
    line that starts with a new index advances `bar`.
    The launcher sends Java's stderr to PANAKO_LOG, so failures point there.
    """
    overrides = [f"{key}={value}" for key, value in PANAKO_CONFIG.items()]
    process = subprocess.Popen(
        ["panako", command, *overrides, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env=panako_env(),
    )
    assert process.stdout is not None
    seen = set()
    for line in process.stdout:
        if output is not None:
            output.write(line)
        index = line.split(";", 1)[0].strip()
        if bar is not None and index.isdigit() and index not in seen:
            seen.add(index)
            bar.update()
    process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"panako {command} failed with exit code {process.returncode}, see {PANAKO_LOG}")


def panako_find_duplicates(dir: Path) -> Path:
    """
    Fingerprint every clip in dir with Panako and query each one against the
    others, writing Panako's query output to dir/PANAKO_DEDUPLICATION_RESULT_FILE_NAME.
    Panako's database is cleared before (so clips from other folders can't match)
    and after (so no fingerprints are left behind).
    Returns the path of the result file.
    """
    result = dir / PANAKO_DEDUPLICATION_RESULT_FILE_NAME
    wavs = [str(path.resolve()) for path in audio_files(dir)]
    if not wavs:
        result.write_text("")
        return result

    panako("clear")
    try:
        with tqdm(total=len(wavs), desc="Fingerprint", unit="clip") as bar:
            panako("store", *wavs, bar=bar)
        with result.open("w") as output, tqdm(total=len(wavs), desc="Dedup", unit="clip") as bar:
            panako("query", *wavs, bar=bar, output=output)
    finally:
        try:
            panako("clear")
        except RuntimeError as e:
            warn(f"could not clear the Panako database: {e}")

    return result

if __name__ == "__main__":
    dir = Path("16KHz/wav/object")
    panako_find_duplicates(dir)

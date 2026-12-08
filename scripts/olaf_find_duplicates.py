"""
Setup
    Use Olaf, clone Olaf from
        `git clone https://github.com/JorenSix/Olaf`
    cd into the repo
        `cd Olaf`
    Install zig programming language v0.16.0
        `uv tool install ziglang==0.16.0` (this is the version Olaf is built with, use uv)
    Build Olaf and install into path so this script can invoke via subprocess
        `uvx --from ziglang==0.16.0 python-zig build -Doptimize=ReleaseFast` (instead of build via system zig)
    Install built binary into path
        `sudo make install`
"""
import subprocess
import tempfile

from pathlib import Path

from tqdm import tqdm

from scripts.constants import DEDUPLICATION_RESULT_FILE_NAME
from scripts.log import warn
from scripts.artifacts import audio_files


def olaf_find_duplicates(dir: Path) -> Path:
    """
    Fingerprint every clip in dir and write Olaf's matches to dir/RESULT_NAME.
    Olaf's index is cleared first so clips from other folders can't match.
    Returns the path of the result file.
    """
    result = dir / DEDUPLICATION_RESULT_FILE_NAME
    total = len(audio_files(dir))
    if total == 0:
        # olaf exits with an error on a folder without audio
        result.write_text("")
        return result

    subprocess.run(["olaf", "clear", "-f"], check=True, capture_output=True)

    # stderr goes to a file: a pipe left unread would block olaf on large folders
    with result.open("w") as output, tempfile.TemporaryFile("w+") as stderr, \
            tqdm(total=total, desc="Dedup", unit="clip") as bar:
        process = subprocess.Popen(
            ["olaf", "dedup", "--format", "json", str(dir)],
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
        )
        assert process.stdout is not None
        for line in process.stdout:
            output.write(line)
            # one "query_index" line per clip queried
            if line.lstrip().startswith('"query_index"'):
                bar.update()
        process.wait()

        stderr.seek(0)
        # olaf reports each stored file as a JSON line; anything else is worth showing
        messages = [line.strip() for line in stderr if line.strip() and not line.startswith("{")]
        if process.returncode != 0:
            raise RuntimeError(f"olaf dedup failed on {dir}: {' '.join(messages)}")
        for message in messages:
            warn(f"olaf: {message}")

    return result

if __name__ == "__main__":
    dir = Path("16KHz/wav/object")
    olaf_find_duplicates(dir)

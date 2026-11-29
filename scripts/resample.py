from pathlib import Path
import os
import subprocess
import tempfile

from scripts.log import warn


def resample(file_path: Path, out: Path) -> None:
    """
    resample wav file to 16KHz, mono, and -3dB gain using sox.
    """
    file_path = Path(file_path)
    out = Path(out)

    if out.resolve() == file_path.resolve():
        destination = file_path
    elif out.is_dir() or not out.suffix:
        out.mkdir(parents=True, exist_ok=True)
        destination = out / file_path.name
    else:
        destination = out

    destination.parent.mkdir(parents=True, exist_ok=True)

    if destination.resolve() == file_path.resolve():
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{file_path.name}.",
            suffix=file_path.suffix,
            dir=file_path.parent,
        )
        os.close(fd)
        output_path = Path(temp_name)
    else:
        output_path = destination

    try:
        process = subprocess.run(
            [
                "sox",
                str(file_path),
                str(output_path),
                "channels",
                "1",
                "rate",
                "-v",
                "16k",
                "gain",
                "-3",
            ],
            capture_output=True,
            text=True,
        )
        if process.returncode != 0:
            raise RuntimeError(f"sox failed on {file_path.name}: {process.stderr.strip()}")
        for line in process.stderr.splitlines():
            warn(f"{file_path.name}: {line}")

        if output_path != destination:
            os.replace(output_path, destination)
    finally:
        if output_path != destination:
            output_path.unlink(missing_ok=True)


if __name__ == "__main__":
    for i in Path("wav", "muchasidid.txt").glob("*.wav"):
        resample(i, Path("16KHz/wav"))
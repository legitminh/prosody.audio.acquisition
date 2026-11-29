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
import os
from typing import Final
from dotenv import load_dotenv
from pathlib import Path

RESULT_NAME: Final = "dedup_results.json"

def olaf_find_duplicates(dir: Path):
    """
    remove duplicates from dir
    """
    #get duplicates
    
    load_dotenv()
    FIYOU_PATH = os.getenv("FIYOU_PATH")
    if FIYOU_PATH is None:
        raise ValueError("FIYOU_PATH is not set in the environment variables.")
    FIYOU_PATH = Path(FIYOU_PATH)

    with (dir / RESULT_NAME).open("w") as output:
        subprocess.run(
            ["olaf", "dedup", "--format", "json", str(dir)],
            stdout=output,
            check=True
        )


    # subprocess.run(["bash",
    #                 str(FIYOU_PATH / "script/panako-get-duplicates.sh"),
    #                 dir,
    #                 dir / PANAKO_RESULT_NAME
    #                 ], check=True)
                    
    # subprocess.run(["python3", 
    #                 str(FIYOU_PATH / "script/panako_duplicate_check.py"), 
    #                 dir / PANAKO_RESULT_NAME,
    #                 # dir / RESULT_NAME,
    #                 # str(SIMILARITY_THRESHOLD)
    #                 ], check=True)

if __name__ == "__main__":
    dir = Path("16KHz/wav/object")
    olaf_find_duplicates(dir)
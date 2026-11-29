# Running the pipeline

The pipeline turns a phrase into a folder of 16 kHz mono WAV clips where the phrase is spoken, with repeated clips removed.

```
query ──► Filmot search ──► YouTube clip URLs ──► yt-dlp download ──► sox resample ──► olaf dedup ──► delete duplicates
         url_sourcing.py                     concurrent_lines_download.py         olaf_find_duplicates.py  remove_duplicates_from_olaf_out.py
```

| Step | Module | What it does |
|---|---|---|
| 1. Search | `scripts/url_sourcing.py` | Asks the Filmot subtitle search API for `n` distinct videos whose subtitles contain the exact phrase. For each video it takes the first hit and builds an embed URL that starts 3 s before the phrase and runs 16 s: `https://www.youtube.com/embed/<id>?start=S&end=S+16`. |
| 2. Download | `scripts/concurrent_lines_download.py`, `scripts/download_segment.py` | Downloads each clip's audio with the project's yt-dlp (`python -m yt_dlp`), 4 at a time, as `0.wav`, `1.wav`, … in the output folder. Cuts are exact and existing files are overwritten. A failed clip is reported and skipped. |
| 3. Resample | `scripts/resample.py` | Converts the clips downloaded in this run, in place, to mono, 16 kHz, −3 dB using `sox`. A clip that fails is deleted and reported. |
| 4. Find duplicates | `scripts/olaf_find_duplicates.py` | Clears Olaf's index (`olaf clear -f`), then runs `olaf dedup --format json <folder>` and writes the result to `<folder>/dedup_results.json`. |
| 5. Remove duplicates | `scripts/remove_duplicates_from_olaf_out.py` | Reads that JSON. When a matched span covers at least 50% of a clip's duration, it keeps the clip that was queried and deletes the matched one. A group of copies ends up as one file. Only files in the output folder are ever deleted. The full pipeline then deletes `dedup_results.json`. |

Pipelines that chain these steps live in `scripts/pipeline/`:

- `query_to_deduplicated_pipeline.py` runs steps 1–5 (the full pipeline).
- `query_to_resampled_wav_pipeline.py` runs steps 1–3 and can save the URL list to a text file.
- `urls_to_resampled_wav_pipeline.py` runs steps 2–3 on an existing URL list such as `urls/object.txt`.

## One-time setup

1. Install Python 3.12+ and [uv](https://docs.astral.sh/uv/), then install the dependencies from the repo root:
   ```sh
   uv sync
   ```
2. Install the command-line tools:
   ```sh
   brew install sox ffmpeg   # yt-dlp comes from the Python dependencies
   ```
3. Build and install Olaf, following the notes at the top of `scripts/olaf_find_duplicates.py`:
   ```sh
   git clone https://github.com/JorenSix/Olaf && cd Olaf
   uv tool install ziglang==0.16.0
   uvx --from ziglang==0.16.0 python-zig build -Doptimize=ReleaseFast
   sudo make install
   olaf --help   # check that it is on PATH
   ```
4. Create `.env` in the repo root:
   ```sh
   cp .env_example .env
   ```
   Then fill in:
   ```
   FILMOTAPI_KEY=<your Filmot API key>
   ```
5. Optional: install [deno](https://deno.com) (`brew install deno`). Without a JavaScript runtime, yt-dlp prints an "n challenge solving failed" warning and may miss some formats. Downloads still work.

## Run the full pipeline (query → deduplicated clips)

Run these from the repo root so the `scripts.` imports resolve.

Edit the values in the `__main__` block of `scripts/pipeline/query_to_deduplicated_pipeline.py`, then run:

```sh
uv run python -m scripts.pipeline.query_to_deduplicated_pipeline
```

Or pass the values without editing the file:

```sh
uv run python -c '
from pathlib import Path
from scripts.pipeline.query_to_deduplicated_pipeline import query_to_deduplicated_pipeline
query_to_deduplicated_pipeline("I am going to", 100, Path("16KHz/wav/i_am_going_to"))
'
```

The terminal shows one progress bar per step, and nothing else except warnings and errors:

```
Search: 100%|██████████| 100/100 [00:09<00:00, 10.9video/s]
Download: 100%|██████████| 100/100 [02:41<00:00, 1.61s/clip]
Resample: 100%|██████████| 98/98 [00:01<00:00, 80.8clip/s]
Dedup: 100%|██████████| 98/98 [00:02<00:00, 41.3clip/s]
Kept 83 clips, removed 15 duplicates in 16KHz/wav/i_am_going_to
```

Each distinct warning is printed once, even if it repeats for every clip. Failed clips are printed as `ERROR: download failed for 7.wav: ...`, and the run carries on without them.

When the run finishes, the output folder holds only the unique clips.

Olaf's index (`~/.olaf/db`) is cleared at the start of every dedup step. It only holds fingerprints for deduplication, so your WAV files are not affected.

## Run only part of the pipeline

Search and download without deduplicating, saving the URLs:

```sh
uv run python -c '
from pathlib import Path
from scripts.pipeline.query_to_resampled_wav_pipeline import query_to_resampled_wav_pipeline
query_to_resampled_wav_pipeline("some people", Path("urls/somepeople.txt"), Path("16KHz/wav/somepeople"), num_videos=20)
'
```

Download from an existing URL list. The second argument is unused:

```sh
uv run python -c '
from pathlib import Path
from scripts.pipeline.urls_to_resampled_wav_pipeline import urls_to_resampled_wav_pipeline
urls_to_resampled_wav_pipeline(Path("urls/object.txt"), Path("wav/object"), Path("16KHz/wav/object"))
'
```

Deduplicate a folder that is already downloaded. This leaves `dedup_results.json` in the folder for inspection:

```sh
uv run python -c '
from pathlib import Path
from scripts.olaf_find_duplicates import olaf_find_duplicates, RESULT_NAME
from scripts.remove_duplicates_from_olaf_out import remove_duplicates_from_olaf_out
d = Path("16KHz/wav/object")
olaf_find_duplicates(d)
remove_duplicates_from_olaf_out(d / RESULT_NAME)
'
```

`uv run python -m scripts.main` runs the download-only pipeline for the query `object`.

## Things to know

- **Re-running into the same folder** overwrites clips `0.wav`…`N-1.wav`. Higher-numbered clips from an earlier, larger run are left as they are.
- **Blank lines in URL files are skipped.** Clips are numbered by their position among the non-blank lines.
- **Duplicate threshold.** A clip counts as a duplicate only when the match covers at least 50% of the queried clip (`SIMILARITY_THRESHOLD` in `remove_duplicates_from_olaf_out.py`). Short shared audio, such as an intro jingle, is kept.

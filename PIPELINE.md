# Running the pipeline

The pipeline turns a phrase into a folder of 16 kHz mono WAV clips where the phrase is spoken, with repeated clips removed.

```
query ──► Filmot search ──► YouTube clip URLs ──► yt-dlp download ──► sox resample ──► olaf dedup ──► delete duplicates
         url_sourcing.py                     concurrent_lines_download.py         olaf_find_duplicates.py  remove_duplicates_from_olaf_out.py
```

| Step | Module | What it does |
|---|---|---|
| 1. Search | `scripts/url_sourcing.py` | Asks the Filmot subtitle search API for `n` distinct videos whose subtitles contain the exact phrase. For each video it takes the first hit and builds an embed URL that starts 3 s before the phrase and runs 16 s: `https://www.youtube.com/embed/<id>?start=S&end=S+16`. |
| 2. Download | `scripts/concurrent_lines_download.py`, `scripts/download_segment.py` | Downloads each clip's audio with `yt-dlp -x --audio-format wav --download-sections "*S-E"`, 4 at a time, as `0.wav`, `1.wav`, … in the output folder. |
| 3. Resample | `scripts/resample.py` | Converts every `*.wav` in the folder in place to mono, 16 kHz, −3 dB using `sox`. |
| 4. Find duplicates | `scripts/olaf_find_duplicates.py` | Runs `olaf dedup --format json <folder>` and writes the result to `<folder>/dedup_results.json`. |
| 5. Remove duplicates | `scripts/remove_duplicates_from_olaf_out.py` | Reads that JSON. When a matched span covers at least 50% of a clip's duration, it keeps the clip that was queried and deletes the matched one. A group of copies ends up as one file. |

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
   brew install sox ffmpeg yt-dlp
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
   FIYOU_PATH=.
   ```
   `FIYOU_PATH` is not used any more, but `olaf_find_duplicates` refuses to run without it. Any value works.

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

The output folder then holds the unique clips plus `dedup_results.json`. The script prints a `Removed N.wav (matches M.wav, 97.0%)` line for every deleted clip.

### Before each run: clear Olaf's index

Olaf keeps one index for every folder (`~/.olaf/db`). Clips from earlier runs stay in it, so a new run can match them and **delete files in other query folders**. Until the code limits deletions to the output folder, clear the index before each run:

```sh
olaf clear -f
```

The index only holds fingerprints for deduplication; your WAV files are not affected.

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

Deduplicate a folder that is already downloaded:

```sh
olaf clear -f
uv run python -c '
from pathlib import Path
from scripts.olaf_find_duplicates import olaf_find_duplicates, RESULT_NAME
from scripts.remove_duplicates_from_olaf_out import remove_duplicates_from_olaf_out
d = Path("16KHz/wav/object")
olaf_find_duplicates(d)
remove_duplicates_from_olaf_out(d / RESULT_NAME)
'
```

`uv run python -m scripts.main` is currently broken. It passes an `out=` argument that `query_to_resampled_wav_pipeline` doesn't accept.

## Things to know

- **Use a new output folder for each query.** Clips are named by position (`0.wav`, `1.wav`, …). On a re-run, `yt-dlp` skips names that already exist, and step 3 resamples every WAV in the folder again, so old clips lose another 3 dB each time.
- **URL files must not contain blank lines.** A blank line, including one at the end of the file, crashes the downloader with `ValueError: invalid literal for int()`.
- **One failed download stops the run.** That error is raised after the other downloads finish, and none of the downloaded clips get resampled.
- **Clips are longer than 16 s.** yt-dlp cuts on keyframes, so clips usually come out at 18–24 s.
- **Duplicate threshold.** A clip counts as a duplicate only when the match covers at least 50% of the queried clip (`SIMILARITY_THRESHOLD` in `remove_duplicates_from_olaf_out.py`). Short shared audio, such as an intro jingle, is kept.

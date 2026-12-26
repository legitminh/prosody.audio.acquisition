# Running the pipeline

The pipeline turns a phrase into a folder of 16 kHz mono WAV clips where the phrase is spoken, with repeated clips removed.

```
query ──► Filmot search ──► YouTube clip URLs ──► yt-dlp download ──► sox resample ──► Panako dedup ──► delete duplicates
         url_sourcing.py                     concurrent_lines_download.py         panako_find_duplicates.py  remove_duplicates_from_panako_out.py
```

Duplicates are found with **Panako 2.1** using its `PANAKO` strategy. It still matches a clip when a re-upload was sped up or slowed down, by up to ±20% in tempo and pitch. The older Olaf step (`olaf_find_duplicates.py`, `remove_duplicates_from_olaf_out.py`) is still in the repo but not used by the pipeline.

| Step | Module | What it does |
|---|---|---|
| 1. Search | `scripts/url_sourcing.py` | Asks the Filmot subtitle search API for `n` distinct videos whose subtitles contain the exact phrase. For each video it takes the first hit and builds an embed URL that starts 3 s before the phrase and runs 16 s: `https://www.youtube.com/embed/<id>?start=S&end=S+16`. |
| 2. Download | `scripts/concurrent_lines_download.py`, `scripts/download_segment.py` | Downloads each clip's audio with the project's yt-dlp (`python -m yt_dlp`), 4 at a time, as `0.wav`, `1.wav`, … in the output folder. Cuts are exact and existing files are overwritten. A failed clip is reported and skipped. |
| 3. Resample | `scripts/resample.py` | Converts the clips downloaded in this run, in place, to mono, 16 kHz, −3 dB using `sox`. A clip that fails is deleted and reported. |
| 4. Find duplicates | `scripts/deduplication/panako_find_duplicates.py` | Clears Panako's database (`panako clear`), runs `panako store` on every clip and then `panako query` on every clip, all with `STRATEGY=PANAKO`. Writes the query output to `<folder>/dedup_results.csv`, then clears the database again. |
| 5. Remove duplicates | `scripts/deduplication/remove_duplicates_from_panako_out.py` = `identify_duplicates_from_panako_out.py` then `delete_identified_duplicates.py` | **Identify** returns a list of `Removal(removed, kept)` pairs without touching any file, and **delete** removes each `removed` file. Identify marks byte-identical copies first; Panako stores identical files only once, so it can't match them against each other. Then it reads the CSV in file order: when a match spans at least 50% of a clip's duration, it keeps the clip that was queried and deletes the matched one. The first clip of each group survives. Only files in the output folder are ever deleted. The full pipeline then deletes `dedup_results.csv`. |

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
3. Install **Panako 2.1**, the deduplication engine the pipeline uses ([github.com/JorenSix/Panako](https://github.com/JorenSix/Panako)):
   ```sh
   brew install openjdk lmdb          # Java 17+ and the LMDB library Panako stores fingerprints in
   git clone --depth 1 https://github.com/JorenSix/Panako.git && cd Panako
   ./gradlew shadowJar                # build the jar
   ./gradlew install                  # copy it and a default config to ~/.panako
   sudo cp resources/defaults/panako /usr/local/bin
   panako configuration | head        # check that it runs
   ```
   - **LMDB library path.** Java has to find the LMDB library. The pipeline adds `-Djava.library.path=/opt/homebrew/opt/lmdb/lib` (or `/usr/local/opt/lmdb/lib`) to `JAVA_TOOL_OPTIONS` automatically. If your LMDB is somewhere else, set `LMDB_LIBRARY_PATH=/path/to/lmdb/lib` in your environment. To run `panako` by hand, export the same `JAVA_TOOL_OPTIONS`.
   - **Strategy.** You don't need to edit `~/.panako/config.properties`. The pipeline always passes `STRATEGY=PANAKO`, even if the file says `STRATEGY=OLAF`.
   - **Errors.** The `panako` launcher writes Java's errors to `~/.panako/log/panako_stderr.log`. If the pipeline says `panako ... failed`, look there.

   *(Optional)* Olaf is only needed for the old Olaf scripts. Install it following the notes at the top of `scripts/deduplication/olaf_find_duplicates.py`.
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
Fingerprint: 100%|██████████| 98/98 [00:15<00:00, 6.5clip/s]
Dedup: 100%|██████████| 98/98 [00:10<00:00, 9.1clip/s]
Kept 83 clips, removed 15 duplicates in 16KHz/wav/i_am_going_to
```

Each distinct warning is printed once, even if it repeats for every clip. Failed clips are printed as `ERROR: download failed for 7.wav: ...`, and the run carries on without them.

When the run finishes, the output folder holds only the unique clips.

Panako's database (`~/.panako/dbs/panako_db` and `panako_cache`) is cleared before and after every dedup step, so nothing from one run can match the next. It only holds fingerprints, so your WAV files are not affected. Don't run two pipelines at the same time, because they share that database.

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

Deduplicate a folder that is already downloaded and resampled. This leaves `dedup_results.csv` in the folder for inspection:

```sh
uv run python -c '
from pathlib import Path
from scripts.deduplication.panako_find_duplicates import panako_find_duplicates
from scripts.deduplication.remove_duplicates_from_panako_out import remove_duplicates_from_panako_out
remove_duplicates_from_panako_out(panako_find_duplicates(Path("16KHz/wav/object")))
'
```

To see what would be removed without deleting anything, call identify on its own:

```sh
uv run python -c '
from pathlib import Path
from scripts.deduplication.identify_duplicates_from_panako_out import identify_duplicates_from_panako_out
for r in identify_duplicates_from_panako_out(Path("16KHz/wav/object/dedup_results.csv")):
    print(r.removed.name, "duplicates", r.kept.name)
'
```

`remove_duplicates_from_panako_out(path, fake_remove=True)` also deletes nothing and returns the files it would delete. `kept` is always a file that survives. If a clip removed a duplicate and was later removed itself, its duplicates are re-pointed to the clip that survives.

The Olaf equivalent is `remove_duplicates_from_olaf_out(olaf_find_duplicates(d))`, from the two Olaf modules. It writes `dedup_results.json`.

`uv run python -m scripts.main` runs the download-only pipeline for the query `object`.

## Things to know

- **Re-running into the same folder** overwrites clips `0.wav`…`N-1.wav`. Higher-numbered clips from an earlier, larger run are left as they are.
- **Blank lines in URL files are skipped.** Clips are numbered by their position among the non-blank lines.
- **Duplicate threshold.** A clip counts as a duplicate only when the match covers at least 50% of the queried clip (`SIMILARITY_THRESHOLD` in `identify_duplicates_from_panako_out.py`). Short shared audio, such as an intro jingle, is kept.
- **Speed range.** Panako's defaults match time and pitch factors between 0.8 and 1.2 (`PANAKO_MIN/MAX_TIME_FACTOR`, `PANAKO_MIN/MAX_FREQ_FACTOR`). To widen the range, add those keys to `PANAKO_CONFIG` in `panako_find_duplicates.py`.
- **Panako needs pitched audio.** It fingerprints a constant-Q spectrum between 110 Hz and 7 kHz. Speech and music work, but near-silent clips produce few or no fingerprints and are never matched.

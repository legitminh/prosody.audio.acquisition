# Testing

The tests live in `tests/` and use pytest (a dev dependency in `pyproject.toml`).

## Quick start

From the repo root:

```sh
uv sync                    # installs pytest along with everything else
uv run pytest              # offline tests, about 20 seconds (mostly Panako's JVM start-ups)
```

Expected result:

```
154 passed, 2 deselected
```

**deselected** means the two network tests, which are off by default.

## Test groups

| File | Covers | Needs |
|---|---|---|
| `test_url_sourcing.py` | Filmot search: URL and clip-window math, exact-phrase query, date filter, one clip per video, skipping bad hits, response shapes, pagination, argument validation, API key loading | nothing (HTTP is faked) |
| `test_concurrent_lines_download.py` | Parsing embed URLs, concurrent download → `N.wav` → resample, failed clips skipped and reported, repeated warnings printed once, only this run's clips resampled, blank lines skipped | nothing (yt-dlp and sox are faked) |
| `test_delete_identified_duplicates.py` | The shared `Removal(removed, kept)` type: re-pointing chains to the surviving file and rejecting cycles. The deleter: deletes only `removed` files, refuses a file marked both removed and kept, and skips a removal whose kept file is missing | nothing |
| `test_remove_duplicates_panako.py` | Panako identify and remove. Identify returns `Removal` pairs and deletes nothing, re-points chains, `fake_remove` works. Reading Panako's query output: header and no-match rows skipped, speed-changed matches removed, byte-identical copies removed by hash, first clip of each group survives whatever order the threads answer in, 50% threshold boundary, nothing deleted outside the folder, unreadable clips skipped with a warning | nothing (hand-written Panako output) |
| `test_panako_integration.py` | Real Panako with `STRATEGY=PANAKO`: finds copies played 10% faster or slower, ignores unrelated clips, leaves the database empty afterwards, clears it between folders, reports failures with the log path. Full dedup pipeline with only search and download faked: exact, sped-up and slowed-down copies collapse to one clip each | `panako` (with `~/.panako/panako.jar`), `sox` |
| `test_remove_duplicates.py` | Olaf identify and remove (same identify, chain and `fake_remove` checks as Panako). Reading Olaf's JSON: keep one clip per duplicate group, 50% threshold boundary, short overlaps kept, self matches and missing files ignored, nothing deleted outside the folder | nothing (hand-written Olaf output) |
| `test_pipelines.py` | How each pipeline chains the steps, deleting `dedup_results.json` at the end, the summary line, empty folders, `scripts/main.py` | nothing (all steps faked) |
| `test_semantic_pipeline.py` | Trimming each transcript to one focus-text occurrence, computing missing `target_word_indices`, writing scores per extractor, skipping already-scored clips, extractor failures, parsing the model's score, the Ollama request | nothing (Ollama is faked) |
| `test_prosody_pipeline.py` | Real parselmouth features on synthetic tones (relative pitch, slope, pauses, word and focus mapping, JSON round trip), writing `prosody_analysis.json`, reusing features and keeping labels per labeller, several labellers in one pass, the `--labeller` names, discarding labels when features change, labeller failures, assigning consonants to syllable nuclei, the contrast labeller's ranking | nothing |
| `test_wavelet_labeller.py` | Merging config overrides into the toolkit defaults, the two normalisers, both word-to-phone spreads, the real toolkit analysis on a synthetic clip, the speaker pitch range and the odd-ceiling crash workaround | the `third_party/wavelet_prosody_toolkit` submodule |
| `test_integration.py` | Real `sox` resampling (rate, channels, in-place overwrite). Real `olaf dedup` plus the Olaf remover on synthetic noise clips, with the index cleared between folders | `sox`, `olaf` |
| `test_network.py` | One live Filmot search, plus a real download and resample of one clip (checks it is exactly 16 s) | `FILMOTAPI_KEY` in `.env`, internet, `ffmpeg`, `sox` |

Integration tests are skipped automatically when `sox`, `olaf` or `panako` is not installed. They never touch your real databases:
- **Olaf tests** point `$HOME` at a temp folder, so Olaf builds a throwaway index.
- **Panako tests** use the `panako_db` fixture, which passes temp `PANAKO_LMDB_FOLDER` and `PANAKO_CACHE_FOLDER` overrides.

## Useful commands

```sh
uv run pytest -v                          # list each test
uv run pytest -rxXs                       # show reasons for skips and xfails
uv run pytest tests/test_remove_duplicates.py
uv run pytest -k threshold                # tests whose name matches
uv run pytest -m "not integration"        # pure-Python tests only
uv run pytest -m integration              # only the sox/olaf/panako tests
uv run pytest tests/test_panako_integration.py
uv run pytest -m network                  # live Filmot + YouTube (uses 2 Filmot requests, about 15 s)
```

## Writing new tests

- Shared helpers are in `tests/helpers.py`:
  - `make_noise_wav` writes a random noise clip with sox, which is good for Olaf. Copy one clip to make a duplicate.
  - `make_melody_wav(path, seed)` writes a random tune. Panako needs pitched audio and doesn't fingerprint noise. `change_speed(src, dst, 1.1)` makes a sped-up re-upload.
  - `write_silence_wav` writes a placeholder clip of a given length for remover unit tests. No two of these files are byte-identical.
  - `panako_row` and `write_panako_output` build `panako query` output.
  - `olaf_record`, `olaf_match` and `write_olaf_output` build Olaf-style JSON.
- Use the `olaf_home` fixture (in `tests/conftest.py`) for any test that runs `olaf`, and the `panako_db` fixture (in `tests/test_panako_integration.py`) for any test that runs `panako`.
- Fake network and subprocess calls with `monkeypatch.setattr` on the module that uses them. For example, patch `scripts.pipeline.query_to_resampled_wav_pipeline.search_filmot`, not `scripts.url_sourcing.search_filmot`.
- `load_dotenv()` finds the real `.env` by walking up from the source file. In offline tests, patch it out (`monkeypatch.setattr(module, "load_dotenv", lambda: None)`) so your real keys don't leak in.
- Warnings go through `scripts/log.py`, which prints each distinct message only once per process. If a test checks warning output, reset `scripts.log._seen` with monkeypatch.
- Mark a test for a known, unfixed bug with `@pytest.mark.xfail(strict=True, reason="BUG: ...")`. Once the bug is fixed the test passes, and the strict marker turns that into a failure as a reminder to delete the marker.

# Testing

The tests live in `tests/` and use pytest (a dev dependency in `pyproject.toml`).

## Quick start

From the repo root:

```sh
uv sync                    # installs pytest along with everything else
uv run pytest              # offline tests, about 1 second
```

Expected result:

```
53 passed, 2 deselected
```

**deselected** means the two network tests, which are off by default.

## Test groups

| File | Covers | Needs |
|---|---|---|
| `test_url_sourcing.py` | Filmot search: URL and clip-window math, exact-phrase query, date filter, one clip per video, skipping bad hits, response shapes, pagination, argument validation, API key loading | nothing (HTTP is faked) |
| `test_concurrent_lines_download.py` | Parsing embed URLs, concurrent download → `N.wav` → resample, failed clips skipped and reported, repeated warnings printed once, only this run's clips resampled, blank lines skipped | nothing (yt-dlp and sox are faked) |
| `test_remove_duplicates.py` | Reading Olaf's JSON: keep one clip per duplicate group, 50% threshold boundary, short overlaps kept, self matches and missing files ignored, nothing deleted outside the folder | nothing (hand-written Olaf output) |
| `test_pipelines.py` | How each pipeline chains the steps, deleting `dedup_results.json` at the end, the summary line, empty folders, `scripts/main.py` | nothing (all steps faked) |
| `test_integration.py` | Real `sox` resampling (rate, channels, in-place overwrite). Real `olaf dedup` on synthetic noise clips, with the index cleared between folders. The full dedup pipeline with only search and download faked | `sox`, `olaf` |
| `test_network.py` | One live Filmot search, plus a real download and resample of one clip (checks it is exactly 16 s) | `FILMOTAPI_KEY` in `.env`, internet, `ffmpeg`, `sox` |

Integration tests are skipped automatically when `sox` or `olaf` is not on `PATH`. They point `$HOME` at a temp folder, so Olaf builds a throwaway index and your `~/.olaf` database is never touched.

## Useful commands

```sh
uv run pytest -v                          # list each test
uv run pytest -rxXs                       # show reasons for skips and xfails
uv run pytest tests/test_remove_duplicates.py
uv run pytest -k threshold                # tests whose name matches
uv run pytest -m "not integration"        # pure-Python tests only
uv run pytest -m integration              # only the sox/olaf tests
uv run pytest -m network                  # live Filmot + YouTube (uses 2 Filmot requests, about 15 s)
```

## Writing new tests

- Shared helpers are in `tests/helpers.py`:
  - `make_noise_wav` writes a random noise clip with sox. Copy one clip to make a duplicate.
  - `olaf_record`, `olaf_match` and `write_olaf_output` build Olaf-style JSON.
- Use the `olaf_home` fixture (in `tests/conftest.py`) for any test that runs `olaf`.
- Fake network and subprocess calls with `monkeypatch.setattr` on the module that uses them. For example, patch `scripts.pipeline.query_to_resampled_wav_pipeline.search_filmot`, not `scripts.url_sourcing.search_filmot`.
- `load_dotenv()` finds the real `.env` by walking up from the source file. In offline tests, patch it out (`monkeypatch.setattr(module, "load_dotenv", lambda: None)`) so your real keys don't leak in.
- Warnings go through `scripts/log.py`, which prints each distinct message only once per process. If a test checks warning output, reset `scripts.log._seen` with monkeypatch.
- Mark a test for a known, unfixed bug with `@pytest.mark.xfail(strict=True, reason="BUG: ...")`. Once the bug is fixed the test passes, and the strict marker turns that into a failure as a reminder to delete the marker.

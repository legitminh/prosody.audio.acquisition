# Testing

The tests live in `tests/` and use pytest (a dev dependency in `pyproject.toml`).

## Quick start

From the repo root:

```sh
uv sync                    # installs pytest along with everything else
uv run pytest              # offline tests, about 1 second
```

Expected result today:

```
45 passed, 2 deselected, 5 xfailed
```

- **deselected:** the two network tests, which are off by default.
- **xfailed:** tests for known bugs (see below). They are expected to fail until the bug is fixed.

## Test groups

| File | Covers | Needs |
|---|---|---|
| `test_url_sourcing.py` | Filmot search: URL and clip-window math, exact-phrase query, date filter, one clip per video, skipping bad hits, response shapes, pagination, argument validation, API key loading | nothing (HTTP is faked) |
| `test_concurrent_lines_download.py` | Parsing embed URLs, concurrent download → `N.wav` → resample, error propagation | nothing (yt-dlp and sox are faked) |
| `test_remove_duplicates.py` | Reading Olaf's JSON: keep one clip per duplicate group, 50% threshold boundary, short overlaps kept, self matches and missing files ignored | nothing (hand-written Olaf output) |
| `test_pipelines.py` | How each pipeline chains the steps, the Olaf command line, `scripts/main.py` | nothing (all steps faked) |
| `test_integration.py` | Real `sox` resampling (rate, channels, in-place overwrite). Real `olaf dedup` on synthetic noise clips. The full dedup pipeline with only search and download faked | `sox`, `olaf` |
| `test_network.py` | One live Filmot search, plus a real download and resample of one clip | `FILMOTAPI_KEY` in `.env`, internet, `yt-dlp`, `sox` |

Integration tests are skipped automatically when `sox` or `olaf` is not on `PATH`. They point `$HOME` at a temp folder, so Olaf builds a throwaway index and your `~/.olaf` database is never touched.

## Useful commands

```sh
uv run pytest -v                          # list each test
uv run pytest -rxXs                       # show reasons for skips and xfails
uv run pytest tests/test_remove_duplicates.py
uv run pytest -k threshold                # tests whose name matches
uv run pytest -m "not integration"        # pure-Python tests only
uv run pytest -m integration              # only the sox/olaf tests
uv run pytest -m network                  # live Filmot + YouTube (uses 2 Filmot requests, about 45 s)
uv run pytest --runxfail                  # run the known-bug tests as normal tests
```

## Known bugs (xfail tests)

Each is marked `@pytest.mark.xfail(strict=True, ...)`. When a bug is fixed, its test starts passing, and the strict marker turns that into a failure (`XPASS(strict)`). Then delete the marker.

| Test | Bug |
|---|---|
| `test_integration.py::test_dedup_pipeline_never_deletes_outside_its_folder` | Olaf's index is shared by every folder, so deduping one query can **delete clips in other query folders**. Workaround: `olaf clear -f` before each run. |
| `test_concurrent_lines_download.py::test_does_not_resample_files_from_earlier_runs` | Every `*.wav` in the output folder is resampled again on each run, so old clips lose another 3 dB each time. |
| `test_concurrent_lines_download.py::test_ignores_blank_lines` | A blank line in a URL list crashes the parser. |
| `test_pipelines.py::test_olaf_find_duplicates_does_not_need_fiyou_path` | `FIYOU_PATH` is required but not used. |
| `test_pipelines.py::test_main_entry_point_runs` | `scripts/main.py` calls the pipeline with an `out=` argument it doesn't accept. |

## Writing new tests

- Shared helpers are in `tests/helpers.py`:
  - `make_noise_wav` writes a random noise clip with sox. Copy one clip to make a duplicate.
  - `olaf_record`, `olaf_match` and `write_olaf_output` build Olaf-style JSON.
- Use the `olaf_home` fixture (in `tests/conftest.py`) for any test that runs `olaf`.
- Fake network and subprocess calls with `monkeypatch.setattr` on the module that uses them. For example, patch `scripts.pipeline.query_to_resampled_wav_pipeline.search_filmot`, not `scripts.url_sourcing.search_filmot`.
- `load_dotenv()` finds the real `.env` by walking up from the source file. In offline tests, patch it out (`monkeypatch.setattr(module, "load_dotenv", lambda: None)`) so your real keys don't leak in.

# Prosody audio acquisition

This project turns an exact Filmot phrase query into short, resampled YouTube
audio clips, verified transcripts, and Montreal Forced Aligner TextGrids.

## Setup

Install the Python environment with uv:

```bash
uv sync
```

Put the Filmot key in `.env`:

```dotenv
FILMOTAPI_KEY=your-key
```

### MFA
see [[docs/MFA_SETUP.md]]

MFA remains in the Conda environment named `aligner`. You do not need to run
`conda activate aligner`; the pipeline invokes it with `conda run -n aligner`.

## Run the full pipeline

```bash
uv run python -m main "some people" --num-videos 10
```
`--num-videos` is optional, default: 10
`--lead-in` (default 3) and `--clip-duration` (default 16) set how many seconds
of audio come before the match and how long each clip is. Changing them
re-downloads and re-transcribes existing clips whose window differs.
You can replace "some people" with your choice of query.

The output contract is:

```text
data/
└── some_people/
    └── VIDEO_ID_MATCH_START_MS/
        ├── audio.wav
        ├── transcript.txt
        ├── metadata.json
        └── alignment.TextGrid
```

`metadata.json` records the Filmot/YouTube provenance, transcript source,
processing status, MFA model, the aligned start/end spans of the query, and
`target_word_indices`: the `[start, end)` positions of each query occurrence in
the whitespace-split `transcript.txt`.
Stable item IDs make reruns resumable instead of creating duplicate clips.

## Semantic extraction

After alignment, score what each occurrence of the phrase means:

```bash
uv run python -m scripts.semantics.semantic_pipeline data/some_people "some people" --model qwen3:8b
```

Each occurrence is scored separately. The model sees the whole transcript with
only that occurrence marked, so for the middle one of `i know some people say
that some people are mean to some people who are sad` it reads `i know some
people say that \focus[some people] are mean to some people who are sad`. The
prompt is `transcript [ <marked transcript> ]`, then a line explaining that
`\focus[...]` marks the focus phrase, then the question; change the question
with `--question`.

Scores go to `metadata.json` under `semantic_scores.<extractor name>`, one entry
per occurrence with its word indices, the score (`null` if the answer had no
number in [0, 1]), the prompt and the raw response. Already-scored clips are
skipped; pass `--overwrite` to rescore.

The technique is pluggable. `semantic_pipeline(items_dir, focus_text, extractor)`
accepts any object with a `name` and a `__call__(targets) -> list[SemanticScore]`
(see `SemanticExtractor` in `scripts/semantics/semantic_pipeline.py`).
`OllamaExtractor` is one implementation; a linear probe would be another.

## Transcript quality policy

The pipeline accepts a human-authored Filmot subtitle track when it contains
the target phrase. Otherwise it transcribes locally with Whisper large-v3,
using the query as context. Filmot automatic captions are only a fallback if
Whisper fails or omits the known phrase. Candidates that do not contain the
query are retained as failed artifacts for diagnosis and are not sent to MFA.

The Whisper model is downloaded from Hugging Face on its first use and cached.
No transcription API credit is used.

## Test

```bash
uv run pytest -q
```

Network tests are opt-in:

```bash
uv run pytest -q -m network
```

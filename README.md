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
processing status, MFA model, and the aligned start/end spans of the query.
Stable item IDs make reruns resumable instead of creating duplicate clips.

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

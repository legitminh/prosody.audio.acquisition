# "as much as I did": subject difference

Is the subject of "as much as **I** did" the same as the subject it is compared
against?

| Label | Meaning | Example |
|---|---|---|
| `same` | I compared with I | *I don't enjoy it as \focus[much as I did]* |
| `overlap` | a group that includes I | *We trained as \focus[much as I did]* |
| `different` | someone else | *He did as \focus[much as I did]* |
| `unclear` | the transcript doesn't show it | *\focus[much as I did] on Monday* |

The labels are categories, not points on a 0-1 scale, so the analysis can test
whether `overlap` falls between the other two instead of assuming it.

The compared subject is the one whose verb the phrase modifies, not always the
first one: *I hope **you** enjoyed it as much as I did* is `different`.

## Files

- `prompt.txt`: the question, labels and examples. The full transcript goes
  before it, with the occurrence being labelled marked as
  `\focus[much as I did]`, plus a line saying what `\focus` means.
- `run.py`: searches Filmot for `much as i did`, downloads and transcribes the
  clips, aligns them with MFA, labels each occurrence with each model, and
  exports a sheet for checking the labels.
- `score_prominence.py`: scores every word of each aligned clip with
  [emphases](https://github.com/interactiveaudiolab/emphases) and saves
  `emphases.json` in the clip folder. It has its own environment, because
  emphases needs an older torch than this project.
- `plot_prominence.py`: bar graph of prominence for each label, with 95%
  confidence intervals and counts.

## Output

Each clip folder gets a `subject_difference.json` beside its `audio.wav`:

```json
{
  "qwen3:8b": [
    {
      "start": 5, "end": 9,
      "label": "different",
      "compared_subject": "you",
      "explanation": "...",
      "prompt": "...", "response": "..."
    }
  ]
}
```

There is one entry per occurrence. `start` and `end` are its word positions in
the transcript. `label` is `null` if the model's answer had no valid label.
`metadata.json` is not used for labels; `semantic_scores` there holds ratings
from the older 0-1 prompt.

## Run

```bash
uv run python -m scripts.experiment.as_much_as_i_did.run                     # 20 clips, 8 s lead-in, 16 s long
uv run python -m scripts.experiment.as_much_as_i_did.run --lead-in 5 --clip-duration 20
uv run python -m scripts.experiment.as_much_as_i_did.run --skip-download --skip-alignment --models llama3.1:8b
```

Clips are skipped if the model already answered the same prompt, so editing
`prompt.txt` relabels everything on the next run. `--overwrite` forces it.

The lead-in defaults to 8 s rather than the pipeline's 3 s, so the compared
subject is more likely to be in the clip. Changing the clip window re-downloads
and re-transcribes clips whose stored window differs.

## Prominence graph

After `run.py` has labelled and aligned the clips:

```bash
uv run --script scripts/experiment/as_much_as_i_did/score_prominence.py
uv run python -m scripts.experiment.as_much_as_i_did.plot_prominence
```

This writes `data/much_as_i_did/prominence_i.png`. `--measure` picks `i`
(default), `did`, `much` or `i-did` ("I" minus "did"), and `--model` picks whose
labels to use. Clips without a valid label or a matching scored phrase are
skipped with a message. `--min-word-duration 0.03` also skips phrases with a
word under 30 ms, which usually means a bad alignment.

## Checking the model

`data/much_as_i_did/subject_difference.csv` has one row per occurrence: the
clip, a YouTube link, the marked transcript, each model's label, compared
subject and explanation, and empty `human_label` and `notes` columns. Label from
the transcript without listening, so the prominence can't sway you. Rerunning
rewrites the sheet but keeps `human_label` and `notes` (matched by clip and word
position).

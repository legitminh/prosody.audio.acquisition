# "as much as I did": degree of subject difference

Does the subject of "as much as **I** did" differ from the subject it is
compared against?

- *He did as \focus[much as I did]* → 1, I differ from he
- *We trained as \focus[much as I did]* → 0.5, I am part of we
- *I don't enjoy it as \focus[much as I did]* → 0, same subject, only the time differs

## Files

- `prompt.txt`: the question and examples. The pipeline puts the full
  transcript before it, with the occurrence being rated marked as
  `\focus[much as I did]`, plus a line saying what `\focus` means. Edit it
  freely; rerun with `--overwrite` to re-rate.
- `run.py`: searches Filmot for `much as i did`, downloads and transcribes the
  clips, aligns them with MFA, rates each occurrence with each model, and
  writes `data/much_as_i_did/ratings.csv`.

## Run

```bash
uv run python -m scripts.experiment.as_much_as_i_did.run                     # 20 clips, 8 s lead-in, 16 s long
uv run python -m scripts.experiment.as_much_as_i_did.run --lead-in 5 --clip-duration 20
uv run python -m scripts.experiment.as_much_as_i_did.run --skip-download --models llama3.1:8b
uv run python -m scripts.experiment.as_much_as_i_did.run --skip-download --overwrite   # after editing prompt.txt
```

The lead-in defaults to 8 s rather than the pipeline's 3 s, so the main-clause
subject is more likely to be in the clip. Changing the clip window re-downloads
and re-transcribes clips whose stored window differs.

## Checking the model

`ratings.csv` has one row per occurrence: the clip, a YouTube link, the marked
transcript the model saw, each model's rating and explanation, and empty `human_rating`
and `notes` columns. Fill in `human_rating` (0 to 1) and compare. Each clip's
`metadata.json` also keeps the full prompt and raw response under
`semantic_scores["as_much_as_i_did:ollama:<model>"]`.

Re-running `run.py` rewrites `ratings.csv` but keeps the `human_rating` and
`notes` you entered (matched by clip and word position).

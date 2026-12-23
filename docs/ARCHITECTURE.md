# Architecture

Four parts that only talk through files and one small database. Each can be tested alone and replaced without touching the others.

```
stepclock/              the repository
  stepclock/            the Python package
    ingest/   cut.py  probe.py  blur.py
    features/ extract.py  weights.py  bench.py          -> data/feat/v0001.vitl.npy   (float16)
    steps/    model.py  decode.py  dtw.py  period.py
    metrics/  edges.py  timing.py  bootstrap.py  ranges.py
    app/      api.py  work.py  db.py  export.py  pdf.py  launch.py  static/
    exam.py  repeats.py  sheet.py  demo.py  synthetic.py  licences.py  cli.py
  configs/jobs/         the step sheets
  splits/               who is in the exam, from phase 4 on
  scripts/  hooks/  tests/  docs/
data/                   never in git: incoming/  raw/  proxy/  feat/  labels/  runs/  scout/
```

## Decisions, and why

**Seconds, not frame numbers.** Phones change their frame rate while they film. All times come from the time stamps in the file. Every video is read at a constant 15 pictures a second, and one row of features covers two of them.

**The slow part runs once.** Features take minutes for each hour of video. Everything after them takes seconds, so an engineer can correct and learn again while sitting there.

**Parts of 320 seconds.** A crash then costs one part. 320 seconds hold a whole number of windows, so the parts put side by side equal the uncut video. A part is only a start time: the video is not written a second time.

**A fixed version of the video model.** The code comes from one commit of Meta's repository. The official loader looks for the weights on a test server, so the program loads a file that you download yourself.

**Matching looks for all repeats together.** Subsequence matching on its own prefers matches that are too short. Here a stretch that looks alike lowers the score, one that does not raises it, and the best set of matches is found in one pass. See `find` in `steps/dtw.py`.

**A doubt in seconds.** A softmax score answers "which step is it?" The question is "how far off could this edge be?" The forward and backward passes give a chance for each moment of the edge, and its spread is the doubt. Whether it points at the real errors still has to be shown on real labels.

**SQLite and plain JavaScript.** One user on one laptop needs no database server and no build step.

**`tiny`, a stand-in.** Colours and motion on an 8 by 8 grid. It makes the tests fast and lets the program run without the 5 GB download. Its name is in every feature file and in every exam report, so its results cannot be mistaken for those of the real model.

## The tables

| Table | Holds |
|---|---|
| `video` | file, fingerprint, frame rate, seconds, camera, factory code, worker code, consent number, delete-after date |
| `job` | step sheet with its version, and who approved the times |
| `repeat` | video, job, version, kind (normal, odd, unfinished), use (learn, tune, exam, work), first or second labelling, made by a person or a model |
| `edge` | repeat, step, second, doubt, who, when, which run. **Rows are never changed**, a database rule refuses it |
| `run` | model or exam, the labels it used, its scores, the git commit |

An edge with step 0 is the start of a repeat. Any other step number means that this step ends here. The next one begins at the same moment.

## The API

It binds to 127.0.0.1 and refuses requests under any other name.

| Call | Does |
|---|---|
| `POST /videos` | Adds a file from the data folder, checks for a consent number, makes the features |
| `PUT /jobs/{id}` | Saves the step sheet as a new version |
| `POST /jobs/{id}/learn` | Trains on the approved repeats and times the rest |
| `GET /videos/{id}/repeats` | Repeats, steps, times, doubts. With `blind=true`, only what people labelled |
| `POST /videos/{id}/repeats` | Adds a labelled repeat |
| `PATCH /edges/{id}` | Adds a correction and keeps the old value |
| `PATCH /repeats/{id}` | Approves a repeat, or marks it odd |
| `POST /repeats/{id}/revise` | Splits a pending guess at a supplied second or dismisses it when `at` is explicitly null |
| `GET /jobs/{id}/summary` | The reviewed counts and per-step statistics shown beside the video |
| `GET /jobs/{id}/sheet.xlsx` | Standard times with live formulas, every repeat, and how they were made |
| `GET /jobs/{id}/sheet.pdf` | Printable summary of the same approved repeats, with default rating and allowance |
| `GET /jobs/{id}/clip/{edge}` | The two seconds around one edge |

## Different from the first plan

- Repeats hold no start and end of their own. Both are edges, so there is one place to correct them.
- `cut.py` does not write 5-minute copies, for the reason above.
- `work.py` was added. The command line and the web page both use it, so they cannot drift apart.
- `stepclock blur` runs before registration. The operator checks its output and passes the reviewed file to `add`. This keeps the original out of the proxy, feature and clip paths. Direct imports bypass blur.

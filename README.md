# Stepclock

Stepclock times each step of a repeated job from video. You label a few repeats of a job. The program finds the other repeats, splits them into steps, times every step, says how sure it is, and writes a standard-time sheet for an engineer to check and approve. It runs on one laptop, and no video leaves it.

**Limits first.** So far it has only been tested on made-up data. It has not seen a real factory video, the trained weights of the video model, or a graphics card. Face blur is planned and **not built yet**, so film nobody but yourself until it is.

## Where it stands

| | Status |
|---|---|
| **Built** | Reading video, features, step model, matching, doubt for each edge, scores, the exam, labelling and review page, API, Excel sheet |
| **Tested on made-up data** | All of the above, from a drawn video to the Excel sheet, with a small stand-in for the video model |
| **Tested on Windows** | All tests and the setup script, on a GitHub computer without a graphics card |
| **Tested with random weights only** | The code that runs V-JEPA 2.1 ViT-B and ViT-L. Shapes and row counts are right, on a CPU |
| **Not tried yet** | The trained weights, any GPU, any real job, any real worker. So there is no accuracy number for real work |
| **Not built yet** | Face blur, PDF export, shared layers and edge detector (phase 3), factory split (phase 4), check for skipped steps and fixed-camera study (phase 5), Docker and public labels (phase 6) |

The labelling page was tested by a script that presses its keys against the real server. Nobody has judged its look or feel yet.

## Try it without a graphics card

You need Python 3.12 or 3.13 and ffmpeg.

```
pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
pip install --no-deps -e .
stepclock demo
stepclock app --data data-demo --encoder tiny
```

`demo` draws a video of a block that is moved, lifted and painted 40 times, where the true times are known. It then runs everything: features, labels, exam and Excel sheet. That takes about a minute.

**On a Windows laptop with an NVIDIA card:** see [docs/WINDOWS.md](docs/WINDOWS.md). One script sets everything up and measures your GPU.

## How it works

```mermaid
flowchart LR
  V[Video] --> I[ingest<br>small copy, parts, time stamps]
  I --> F[features<br>frozen video model,<br>7.5 rows a second]
  F --> S[steps<br>step model or matching,<br>order rules, doubt]
  L[A few labelled repeats] --> S
  S --> A[app<br>review page]
  A --> X[Excel sheet<br>draft until approved]
  A -- corrections --> L
```

| Part | Does |
|---|---|
| `stepclock/ingest` | Reads time stamps, makes a small copy for viewing, contact sheets and clips |
| `stepclock/features` | Runs the frozen V-JEPA 2.1 model once and saves its numbers. Measures GPU speed |
| `stepclock/steps` | Learns a job from a few repeats, or matches it without training. Gives a doubt in seconds |
| `stepclock/metrics` | Errors in seconds, standard time, repeats needed, range over factories |
| `stepclock/app` | Page for labelling and review, API, database, Excel sheet |
| `stepclock/exam.py` | Three methods against fixed limits: pass, one more weekend, or stop |
| `configs/jobs` | The step sheets. Each says what you *see* when a step ends |

More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The plan is in [docs/ROADMAP.md](docs/ROADMAP.md), and [docs/BUILD_LOG.md](docs/BUILD_LOG.md) explains every step in plain words.

## Use it on a job

```
stepclock scout data/raw/*.mp4                 # contact sheets, to look for a job that repeats
stepclock job configs/jobs/your_job.yaml       # what the steps are and where each one ends
stepclock add raw/video.mp4 --consent C-001 --camera fixed --factory f1 --worker w1
stepclock features                             # slow, once for each video
stepclock app                                  # label repeats at http://127.0.0.1:8321
stepclock exam your_job                        # opens once
stepclock learn your_job                       # times the rest of the video
stepclock sheet your_job
```

In PowerShell, `*` is not expanded for programs, so use `stepclock scout (Get-ChildItem data\raw\*.mp4)`.

## Rules that are built in

- **It times the job, not the person.** No names, no ranking, no speed for one worker. A sheet from one person says so and warns against using it as a target.
- **An engineer decides.** The program never guesses the rating, and every sheet is a draft until a person approves it. A later correction makes it a draft again.
- **Corrections add, they do not replace.** The old value of an edge always stays.
- **The exam is honest.** Exam labels must be made before a model runs, and the exam opens once.
- **Consent comes first.** No video goes in without a consent number, and `stepclock forget C-001` deletes everything that belongs to it.
- **It stays on the laptop.** The server only answers the same computer, and nothing is uploaded.

## Tests

```
pytest
node --test tests/test_labels.mjs
```

## Credit and rights

The video model is [V-JEPA 2.1](https://github.com/facebookresearch/vjepa2) by Meta. Its code is MIT. It is downloaded when you need it and is not part of this repository. Which terms cover its weights is not stated there. The step model follows [MS-TCN](https://arxiv.org/abs/1903.01945).

There is no licence file yet, so all rights stay with the author, Rameshwor Poudel.

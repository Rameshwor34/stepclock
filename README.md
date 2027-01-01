# Stepclock

[![Open the Stepclock website](docs/assets/website-badge.svg)](https://rameshwor34.github.io/stepclock/)

**[Website](https://rameshwor34.github.io/stepclock/)** and [guide](https://rameshwor34.github.io/stepclock/guide.html)

Stepclock times each step of a repeated job from video. You label a few repeats of a job. The program finds the other repeats, splits them into steps, times every step, points at the edges it is least sure about, and writes a standard-time sheet for an engineer to check and approve. It runs on one laptop, and no video leaves it.

**Limits first.** No real factory job has been timed. In one test on nine unseen people in a laboratory, edges inside a repeat were 2.5 s off in the median and a plain average 15.5 s, but four of nine steps had a mean time more than 10% off, one of them 50%. See [the numbers](docs/EVIDENCE.md#13-labels-that-other-people-made). All other accuracy numbers come from made-up data. The doubt that the program gives each edge is only good for sorting: on made-up jobs it had to be 2 to 4 times larger to hold 90% of the errors. Trained ViT-L extracted features from public factory footage on an RTX 5060 laptop. No human-verified accuracy claim follows from that check. Face blur can miss people, so a person has to watch every copy. Keep testing with yourself or synthetic footage until you have consent and a review process.

## Where it stands

| | Status |
|---|---|
| **Built** | Reading video, features, step model, matching, a model for long repeats, doubt for each edge, scores, the exam, labelling and review page, API, Excel and PDF sheets, local face blur |
| **Tested on made-up data** | The timing workflow from a drawn video to the Excel and PDF sheets, with a small stand-in for the video model |
| **Tested on Windows** | All Python tests, the page with its server, the setup script and the installer, on a GitHub computer without a graphics card |
| **Tested with random weights only** | V-JEPA 2.1 ViT-B on CPU and an RTX 5060 Laptop GPU |
| **Trained ViT-L** | A 180.03-second public clip yielded 1,350 rows of 1,024 finite numbers. See [Windows setup](docs/WINDOWS.md) |
| **Tested on people in a laboratory** | Nine people who put a wooden box together, timed from the labels of others. Better than a plain average at the edges, not good enough for step times |
| **Not tried yet** | A blind human-labelled factory exam or workshop pilot |
| **Terms of the video model** | Meta publishes none for V-JEPA 2.1, the default. `--encoder vitl2` uses the older V-JEPA 2, which is under the MIT licence. It has not been compared on real work |
| **Experimental** | Shared layers, edge refinement, factory evaluation and questions about skipped steps. No validation on factory mistakes yet |
| **Started** | A Windows app: an installer, a window of its own, choosing a video on the page and sending one from a phone. Tested by programs, not yet by people |
| **Not built yet** | Real fixed-camera pilot, public label release and field benchmark |

A browser test exercises Review on a temporary local study. First-time usability with an independent engineer remains open.

## Try it without a graphics card

You need Python 3.12, 3.13 or 3.14 and ffmpeg.

```
pip install --no-deps torch==2.16.0 torchvision==0.29.2 --index-url https://download.pytorch.org/whl/cpu
pip install --no-deps --require-hashes -r requirements.lock
pip install --no-deps -e .
stepclock demo
stepclock app --data data-demo --encoder tiny
```

`demo` draws a video of a block that is moved, lifted and painted 40 times, where the true times are known. It then runs everything: features, labels, exam and Excel sheet. That takes a few minutes.

**On a Windows laptop with an NVIDIA card:** see [docs/WINDOWS.md](docs/WINDOWS.md). One script sets everything up and measures your GPU. After that, double-click `Stepclock.cmd`.

### Run the generated study with Docker

On Linux or Docker Desktop with WSL 2, run `docker compose up --build` and open [Stepclock](http://127.0.0.1:8321) when the demo finishes. The first build downloads CPU dependencies. The server runs as an unprivileged user and listens on localhost through Compose. It generates a synthetic study in a named volume and reuses it on restart. `docker compose down` stops the service and preserves that volume. No host videos or weights are mounted. Use native Python for GPU studies.

## Research commands

- `stepclock curve --jobs 5 --rounds 150 --plot curve.svg` compares seven methods at four label counts. See the [synthetic results](docs/BUILD_LOG.md#16-learn-across-jobs-and-check-how-much-each-label-buys).
- `stepclock split` and `stepclock benchmark` use the [whole-factory protocol](splits/README.md).
- Review shows approved normal repeats, sample sizes, timing statistics and approval status for the whole job. When a path skipping a required step scores clearly better, Review asks you to check it. This has no effect on approval until a person acts. The threshold has only been tested on synthetic inputs.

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
| `stepclock/exam.py` | Three methods against fixed limits: passed, not yet, or not suitable |
| `stepclock/languages` | One file for each language, with the texts that a native speaker has checked kept apart |
| `configs/jobs` | The step sheets. Each says what you *see* when a step ends |

The [website](https://rameshwor34.github.io/stepclock/) shows the same steps with a drawn video that you can time yourself. More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The plan is in [docs/ROADMAP.md](docs/ROADMAP.md), and [docs/BUILD_LOG.md](docs/BUILD_LOG.md) explains every step in plain words.

## Blur before import

Get consent first. Keep originals outside the study folder. On the page, open **Add a video** and choose the file. The program blurs a copy and deletes the copy that shows faces. The command line does the same. It needs the [YuNet 2023mar model](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), which `stepclock detector` gets and checks.

```powershell
stepclock detector
stepclock blur D:\recordings\video.mp4
```

Stepclock checks the model's SHA-256 against the OpenCV Zoo file pointer before use. It looks for faces in every frame and writes a silent copy to `data/raw/video.blurred.mp4`. The original stays where it was. Existing copies are never overwritten.

**Cover what the blur missed.** Faces from the side are often missed. Note the seconds, then hide the whole picture or a part of it (left, top, width and height in percent):

```powershell
stepclock cover video.blurred.mp4 --from 37 --to 41 --area 0,0,15,30
```

It checks first and changes nothing until you add `--go`. What is covered cannot be brought back. Labels and times stay, and everything made from the old pictures is made again.

When a newer version of Stepclock finds more faces, `stepclock blur-again` lists the copies that an older one made, and `--go` blurs them again. Labels and times stay.

**Check the copy before importing it.** Watch the output, checking at least one frame each second and all entrances, turns and occlusions. The detection count cannot tell you how many faces were missed. Discard unsafe copies. Only **Add a video** on the page blurs by itself. The commands `add` and `scout` do not, so only pass reviewed footage to them. Keep track of originals, unregistered copies, contact sheets and exports separately because `forget` cannot remove them.

## Use it on a job

Start `stepclock app --open`. It opens the page with a key that belongs to this start, so other programs and accounts on the computer cannot open your study. On the first start it offers a made-up video and leads you through the first steps, and **Help** explains the words. Choose **New job**, give each step a visible end cue and save. Use **Add a video** below the player to copy a video in, watch the blurred copy and register it. Open **This computer** there to see what is still missing. The command-line workflow below also accepts YAML step sheets.

```
stepclock scout data/raw/*.mp4                 # contact sheets, to look for a job that repeats
stepclock job configs/jobs/your_job.yaml       # what the steps are and where each one ends
stepclock add raw/video.blurred.mp4 --consent C-001 --camera fixed --factory f1 --worker w1
stepclock features                             # slow, once for each video
stepclock app                                  # prints the address of the page, to label
stepclock ready your_job                       # what is missing before the exam
stepclock exam your_job                        # opens once
stepclock learn your_job                       # times the rest of the video
stepclock sheet your_job
stepclock sheet your_job --out data/runs/study.pdf
```

In PowerShell, `*` is not expanded for programs, so use `stepclock scout (Get-ChildItem data\raw\*.mp4)`.

In Review, **Rating and allowance** asks for what only an engineer can judge: the pace of each step, the allowance, which steps a machine paces, how often an optional step happens, how many pieces one repeat finishes, and what adds value. The sheets then give standard minutes for a piece and pieces per hour. Nobody can approve a sheet before that. **PDF sheet** is the printable summary. **Excel sheet** shows every repeat and lets you try other values, which stay in that file.

**Languages.** The page, the Excel sheets, the PDF and all messages come in English, German, Spanish, Turkish, Bengali, Nepali and Hindi. Choose one at the top of the page, or add `--language de` to `stepclock sheet` and `stepclock line`. The four translations were made by a machine and **no native speaker has checked them yet**. The program says so itself. The command line speaks the language of your computer, or the one you name: `stepclock --in de ready your_job`. Its help and these documents are in English only.

`stepclock line cut press:2 pack --takt 60 --out line.xlsx` puts several jobs side by side as the stations of one line. It names the slowest, says which stations fit the takt, and says so when the range of a time is too wide to tell. A station can do two jobs, `B=cut@70+trim@30`, and `--demand 900 --shift 480 --breaks 30` works out the takt. On the page, **Results** does the same, and lets you try a step at another station.

**Results** also puts two studies side by side, such as before and after a change, two shifts, or video and stopwatch. It says whether the change is larger than its uncertainty. A machine, the other hand or a second person can be a lane beside a job, and the chart shows who waits for whom.

**With others.** `stepclock pack study.zip` puts the whole study into one checked file, and `stepclock unpack study.zip D:\study` opens it on another computer. For the second labelling, `stepclock task your_job 1 --out task.zip` gives another person the video and the steps without your labels, and `stepclock take-answers` brings theirs back. `stepclock tables` writes every entry as CSV, so your data never depends on this program. **Results** has the same as buttons.

`stepclock sheet your_job --out times.csv` writes the times for planning and ERP programs, also as `.json`, and as `.html` for people who use a screen reader. Your own Excel form can be filled in too. [docs/FILES.md](docs/FILES.md) lists every name.

Use **N** to select a pending edge. If a prediction spans two repeats, pause at their boundary and press **S**. Check every edge of both new proposals before accepting. The split places provisional edges in proportion to the original guess. Press **D** to dismiss a false detection. The original prediction remains in the database. Use **X** for a genuine odd repeat so it stays visible in the exclusions.

- `stepclock scan data-scout/raw/example.blurred.mp4 --data data-scout` checks the feature clock, estimates the motion period and lists unverified matches outside the labelling database. Open the generated HTML locally to loop candidate windows or step through the video. Keep the relative paths intact. Cached features, JSON and the viewer stay under `data-scout/scout` and need separate cleanup.
- `stepclock cameras your_job 1 2` trains on one camera at a time and measures the change in median error on the other view. Supply a head camera ID then a fixed camera ID. Both must be synchronised views of the same participant and site. Use matching hand-labelled learn and later tune repeats. This experiment never trains on exam labels or saves model weights.

- `stepclock paper --made-up` shows the tables and figures of the planned paper, drawn from random numbers and marked as such. With the two saved files of a real factory study it makes the real ones.

## The first real test

[docs/FIRST_TEST.md](docs/FIRST_TEST.md) says in simple words what a person has to do, and which open clips to use. The page counts along and keeps the exam locked until everything is there.

## Field study and data handling

- Read [Before you film people at work](docs/WORKERS.md): what the program is for, what it keeps, a notice for workers and what to settle first.
- [What still has to be proven](docs/EVIDENCE.md) says how each open question will be tested, before anybody knows the result.
- Follow the [one-page pilot checklist](docs/PILOT.md). Use `stepclock pilot your_job 1 data/watch.csv` for a paired stopwatch comparison.
- `stepclock retention` lists the earlier of the agreed deletion date and 30 days from registration. `--days 14 --who RP` sets another limit. Without it the command makes no changes. Check originals and exports separately. Deleting a registered video makes affected sheets drafts again.
- `stepclock labels your_job --dataset Voxel51/Egocentric_10K_subset` prepares a local JSON file under the study's runs folder. It includes the current step sheet, public clip names, split, label source, seconds, reasons and both rounds where available. Use the exact dataset identifier as the consent field when registering public clips. Check free text, data terms and permissions before sharing. This command never publishes a file.
- `stepclock selection --noise 2.25` compares simulated label requests. This experiment is separate from the review queue.

## If the file with your labels breaks

All labels are in `data/labels/stepclock.sqlite`. Each start of the page puts a copy into `data/labels/backup`, if something changed, and keeps the ten newest. To go back, close Stepclock, keep the broken file under another name, copy the newest file from `backup` to `data/labels` and name it `stepclock.sqlite`. The copies are on the same disk, so also keep one on an encrypted drive.

## Rules that are built in

- **It times the job, not the person.** No names, no ranking, no speed for one worker. A sheet from one person says so and warns against using it as a target.
- **It says what it does not know.** Each standard time comes with a range. It holds the constant error that the program made in the exam. If no exam tested the program that made the times, the sheet says "not tested" and gives no range.
- **An engineer decides.** The program never guesses the rating, and every sheet is a draft until a person approves it. A later correction makes it a draft again, and the earlier approval stays on record with its date and its sheet.
- **Corrections add, they do not replace.** The old value of an edge always stays. You can remove a whole label that you made by mistake, but none that belongs to an opened exam.
- **The exam is honest.** Exam labels must be made before a model runs, and the exam opens once. The command line can be told to go on anyway, and then the report says so.
- **People are told first.** No video goes in without the number of a consent or a notice, and `stepclock forget C-001` removes its registered videos with their labels, features, contact sheets and every model that learned from them. It reaches only the data folder. `stepclock about C-001` prints everything the study holds under that number, for a worker who asks.
- **It stays on the laptop.** The server only answers the same computer, and nothing is uploaded. The one exception is off until you switch it on: a phone on the same Wi-Fi may send a video to the laptop. See [SECURITY.md](SECURITY.md).

## Tests

```
pytest
npm ci --prefix tests/page
node --test tests/test_labels.mjs tests/test_sender.mjs tests/page/*.test.mjs
```

The page is also tested in a real browser: `pip install playwright`, `playwright install chromium`, then `pytest tests/test_browser.py`. With `STEPCLOCK_BROWSER=msedge` it uses the Edge of Windows. Without a browser these tests are skipped.

## Credit and rights

The video model is [V-JEPA 2.1](https://github.com/facebookresearch/vjepa2) by Meta. Its code is MIT. It is downloaded when you need it and is not part of this repository. Which terms cover its weights is not stated there. The older V-JEPA 2, `--encoder vitl2`, comes [from Meta on Hugging Face](https://huggingface.co/facebook/vjepa2-vitl-fpc64-256) under the MIT licence. `stepclock parts` lists every package and model inside with its terms, and what is still open before a sale. The step model follows [MS-TCN](https://arxiv.org/abs/1903.01945).

Stepclock belongs to Rameshwor Poudel. It is under the [PolyForm Noncommercial License 1.0.0](LICENSE.md): research, teaching, private use and other noncommercial use are free. A company that wants to use it for its business needs a paid licence. Ask with [an issue](https://github.com/Rameshwor34/stepclock/issues) and leave out anything confidential.

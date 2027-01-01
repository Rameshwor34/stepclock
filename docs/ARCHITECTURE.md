# Architecture

Four parts that only talk through files and one small database. Each can be tested alone and replaced without touching the others.

```
stepclock/              the repository
  stepclock/            the Python package
    ingest/   cut.py  probe.py  program.py  blur.py  pictures.py  prepare.py  camera.py  download.py
    features/ extract.py  weights.py  bench.py          -> data/feat/v0001.vitl.npy   (float16)
    steps/    model.py  decode.py  dtw.py  familiar.py  period.py  skips.py  transfer.py
    metrics/  edges.py  timing.py  bootstrap.py  ranges.py  ordered.py  curve.py
    app/      api.py  routes.py  bodies.py  work.py  arrivals.py  sheets.py  again.py  db.py  schema.py  export.py  results.py  pdf.py
              readable.py  guard.py  phone.py  house.py  pin.py  diary.py  trouble.py  commit.py
              opening.py  launch.py  window.py  desktop.py  static/
    a study   sheet.py  practice.py  times.py  recordings.py  line.py  repeats.py  labels.py  footage.py  ready.py  exam.py  pilot.py  cameras.py  scout.py
    factories factories.py  two_people.py  selection.py  paper.py  paper_figures.py
    the rest  cli.py  place.py  ask.py  demo.py  synthetic.py  licences.py  parts.py  words.py  languages/  fonts/
  packaging/windows/    the installer
  configs/jobs/         the step sheets
  splits/               who is in the exam, from phase 4 on
  scripts/  hooks/  tests/  docs/
data/                   never in git: incoming/  raw/  proxy/  feat/  labels/  runs/  scout/
```

## Decisions, and why

**Seconds, not frame numbers.** Phones change their frame rate while they film. All times come from the time stamps in the file. Every video is read at a constant 15 pictures a second, and one row of features covers two of them.

**The clock starts at the first picture.** A phone may start the sound before the picture. The copy that people look at and the features both count from the first picture, so a label means the same moment in both.

**A damaged video is refused.** Where pictures are missing, a decoder shows the last good one, and the program would time a picture that stands still. So a file that ends early, or lost more than one picture in a hundred, does not enter the study.

**A guess has to look like the job.** A step model puts some step on every moment, so it also "finds" the job in a video of another one. Each guess is lined up with the labelled repeats. One that is no closer to them than halfway to chance is marked, and a video where most guesses are like that gets none. See `steps/familiar.py`. Tried on made-up jobs only.

**One copy, made right once.** A part of the time, a part of the picture, the clock of the camera, half pictures and HDR all go into the one copy that the study keeps. Labels, features and the player then mean the same picture and the same second, and nothing has to be turned right again later. See `ingest/prepare.py`.

**A face stays hidden for half a second.** The search for faces looks at single pictures and misses one now and then. A face found in one picture is therefore also hidden half a second before and after, and on the way between two places. The search runs in several threads beside reading and writing. See `carried` in `ingest/blur.py`.

**Long work stands in a queue.** Copies, blurring and features run beside each other, but only one video at a time gets its features. A waiting one can be taken first, and everything can be stopped. Finished parts stay.

**Two ranges.** Ten more repeats of one person say nothing about another person. So a sheet says how sure the times are for the people filmed, and beside it for any worker, where each person counts once.

**The slow part runs once.** Features take minutes for each hour of video. Everything after them takes seconds, so an engineer can correct and learn again while sitting there.

**Parts of 320 seconds.** A crash then costs one part. 320 seconds hold a whole number of windows, so the parts put side by side equal the uncut video. A part is only a start time: the video is not written a second time.

**A fixed version of the video model.** The code comes from one commit of Meta's repository. The official loader looks for the weights on a test server, so the program loads a file. The page or the setup script gets it from Meta and checks it.

**Matching looks for all repeats together.** Subsequence matching on its own prefers matches that are too short. Here a stretch that looks alike lowers the score, one that does not raises it, and the best set of matches is found in one pass. See `find` in `steps/dtw.py`.

**Long repeats are another problem.** In a job of ten minutes, people differ by minutes and not by tenths of a second, and two steps can look alike. `steps/long.py` centres each video on itself, sees minutes at once, and lets the order and the usual lengths of the steps decide together with the pictures. It is offered from one minute for each repeat. See `best_order`, which finds all repeats of a video in one pass.

**The exam gives nothing away before it opens.** Its labels are not read, and its pictures are cut off while the methods learn and while one is picked. The same footage in another file counts as the same: `footage.py` compares what the pictures show, and the ready list names such a clip. How alike two copies are was measured with `tiny` only, not with the real model.

**The tuning repeats do two jobs.** They say when the step model has learned enough, and they pick the method. That favours the step model a little when the two are close. It does not touch the exam, which judges only the one that was picked.

**A doubt in seconds.** A softmax score answers "which step is it?" The question is "how far off could this edge be?" The forward and backward passes give a chance for each moment of the edge, and its spread is the doubt. Whether it points at the real errors still has to be shown on real labels.

**Slow repeats that come in runs.** The usual 95% range takes each repeat as new information. If slow ones follow slow ones, it is too narrow: in 4,000 made-up studies with a moderate link between neighbours, it held the truth 80 times in 100. The range is therefore made wider by what the neighbours have in common, and held it 92 times in 100 with 40 repeats. With 10 repeats the link is hard to see, and it was 87. See `like_before` in `metrics/timing.py`.

**Copies know who blurred them.** Each blurred copy carries the number of the blur that made it. When the blur gets better, `stepclock blur-again` finds the older ones. A new copy keeps every time stamp, so labels, approval and exam stay, and the viewing copy and the features are made again.

**The rating belongs to the study.** It used to live only in the Excel file, so every export lost it. Each entry is now a row with a name and a date, and older rows stay. New steps need new ratings. A sheet without one says that 1.00 and 12% are placeholders, and nobody can approve it.

**Optional steps count for their share.** A box that is changed in every fifth repeat adds a fifth of its time. How often it happens is itself a guess from the video, so repeats without the step count as 0 seconds in the range. If an engineer states how often, the sheet uses that number instead.

**Two video models.** `vitl` is V-JEPA 2.1. `vitl2` is V-JEPA 2, whose terms are clear. Hugging Face names its parts differently, so `weights.py` renames them. With the same random numbers inside, Meta's code and the code of Hugging Face gave exactly the same output. Features of one model never mix with those of the other, because the name of the model is in every file.

**One place adds up.** `times.py` turns repeats, rating and allowance into standard times. The page, Excel, the PDF, the page for screen readers and the files for other programs all ask it, so they cannot differ. `recordings.py` says what a careful reader would ask about the videos behind the numbers.

**Formulas with their results.** Excel shows a formula only after it has worked it out, and a preview or a planning program never does. So each formula is stored with the result that Stepclock had (`app/results.py`), and a test lets a second program work every one of them out again.

**A sheet that notices changes.** The line "Approved by" is a formula. When somebody types another rating into the file, it turns into a warning, because those are not the times that were approved. The mark at the foot of each page stands for the exact labels, steps and ratings, and `stepclock find` tells which state it was.

**What was moved on paper stays on paper.** Trying a step at another station changes only the numbers of the line. The study keeps what was measured, and the sheet says that nobody timed the step there.

**The window comes first.** PyTorch takes many seconds to load. `opening.py` loads nothing slow, shows the window with the step it is at, and only then loads the program next to it.

**The paper is built, not written.** `stepclock paper` makes every table and figure from two saved files. It computes the numbers again and stops if they differ from what the study wrote down. The same files give the same bytes. Results that do not say where they come from count as made-up, and then every file says so in its name and its text.

**English is the key.** `say()` in `words.py` marks a text and keeps its numbers apart. The text is translated at the last moment, when a page, a sheet or a PDF goes out, so the database and the saved exam stay English and one study can be read in several languages. A test puts a made-up language in front of everything, where each letter is a dot. A letter that is left over is a text somebody forgot.

**A translation says who checked it.** Each file in `languages/` keeps two lists, `machine` and `checked`. As long as one text is still in `machine`, the page, the sheets and the PDF say that no native speaker has checked it.

**Fonts for the PDF.** The fonts of a PDF know Latin letters only. Noto Sans for Bengali and Devanagari comes along, because letters of these scripts change their shape and place next to each other. The PDF says so when it has no shape for a letter.

**SQLite and plain JavaScript.** One user on one laptop needs no database server and no build step.

**`tiny`, a stand-in.** Colours and motion on an 8 by 8 grid. It makes the tests fast and lets the program run without the 5 GB download. Its name is in every feature file and in every exam report, so its results cannot be mistaken for those of the real model.

**Some orders ask back.** When only a person can know, the server answers with a question (code 409) and a name for it. The page shows it with Yes and No, and sends the order again with that name. See `ask.py`.

**The address of a study is remembered.** `place.py` keeps one small file for each person with the last study and the folder that the window opens. A command that is started somewhere else uses the last study and says so, and none begins an empty study without being asked.

**A diary without names.** `diary.py` writes what the program did, with versions and errors. An error is kept as its kind, its place in the code and our own sentence before the names were put into it, so no path, code or name of a person gets in. The report for a question is made of the same lines, and a person sends it, not the program.

**A PIN for two decisions.** A study can ask for a PIN before a time is approved and before the exam opens. It separates the person who labels from the one who approves. It is not a protection against somebody who can open the files.

**A study travels as one file.** `share.py` packs the database, the copies and the results with a checksum for each file, and opens such a file only in an empty folder. Features are left out, because every computer can make them again. A task for a second person holds one video and the steps, and no label of the first. Tables as CSV belong to everybody who wants to leave.

**The first look needs no download.** Until the video model is there, `look_first` uses `tiny`. The page says so all the time, and the exam stays shut, because it opens only once.

**No program may wait for ever.** `program.py` gives every ffmpeg call a limit that grows with the file. Where pictures stream, only the waiting for the next picture counts.

## The tables

The file carries the number of its layout. `schema.py` holds the steps from each layout to the next. An older study is copied into `labels/backup` first, and then all steps happen or none. A study of a newer program is refused. `tests/studies` holds one study of each older layout.

| Table | Holds |
|---|---|
| `video` | file, fingerprint, frame rate, seconds, camera, factory code, worker code, consent number, delete-after date, and facts such as holes in the recording |
| `job` | step sheet with its version, and whether it is hidden from the list |
| `approval` | who approved which version, when, and the numbers of that day. A later change adds a row that says why the approval ended. **Rows are never changed** |
| `log` | every other decision: a repeat accepted or removed, a corrected consent number, a deleted video, a changed setting. **Rows are never changed** |
| `setting`, `shows`, `number` | settings of the study, which videos show which job, and the highest number given out |
| `repeat` | video, job, version, kind (normal, odd, unfinished), use (learn, tune, exam, work), first or second labelling, made by a person or a model, pauses inside it, and whether it is one of the first pieces after a change |
| `edge` | repeat, step, second, doubt, who, when, which run. **Rows are never changed**, a database rule refuses it |
| `practice` | rating, allowance and the other entries of an engineer, who and when. **Rows are never changed** |
| `line` | a saved line: its stations, people and takt, who saved and who approved it, and what its times were made of then. A new version is a new row |
| `stopwatch` | times that somebody took by hand. They never mix with the ones from video |
| `run` | model or exam, the labels it used, its scores, the git commit |

An edge with step 0 is the start of a repeat. Any other step number means that this step ends here. The next one begins at the same moment.

## The API

It binds to 127.0.0.1, refuses requests under any other name, and refuses changes that another web page sends. All but `GET /about` need the key of this start, which `launch.py` makes and the page keeps in a cookie that scripts cannot read. `api.py` holds these guards, `routes.py` the calls, and `bodies.py` what each call accepts. If the study has a PIN, approving and the exam answer with code 403 until the header `x-pin` carries it.

| Call | Does |
|---|---|
| `GET /about` | Name and version, so that a second start finds the first |
| `GET /computer` | What this computer has and what is missing |
| `POST /computer/{what}` | Gets the weights, the face detector or ffmpeg, blurs old copies again, or copies the study to another folder |
| `GET /computer/{what}` | How far that is |
| `PUT /folder` | Copies the study to another folder and opens it there from the next start on |
| `POST /newer` | Asks GitHub for the newest version. Only when somebody presses the button |
| `GET /report.txt` | Versions, settings and errors for a question, without names |
| `PUT /pin` | Sets, changes or removes the PIN |
| `GET /words` | The languages, and whether a native speaker has checked them |
| `GET /words/{language}` | All texts of one language |
| `GET /files` | Videos that are here and not in the study yet |
| `POST /files` | Copies a video in, keeps the part, the area and the clock that were asked for, and blurs faces |
| `POST /files/join` | One copy from the files that a camera cut its recording into |
| `GET /files/{name}` | Plays such a copy, to look for missed faces |
| `GET /files/{name}/seen` | Where faces are hidden, once a second, and what a person has to look for |
| `POST /files/{name}/checked` | Keeps who looked through the copy |
| `DELETE /files/{name}` | Deletes such a copy, or stops the work on it |
| `GET /study` | Version, folder, and which videos have to be deleted soon |
| `PUT /study/keep_days` | How many days a video may stay |
| `POST /tour` | Draws a short made-up video with its job, to try everything |
| `POST /look-first` | Tries everything with the small built-in model, or goes back to the real one |
| `POST /study/pack` | Packs the whole study into one file with checksums |
| `GET /study.zip` | Fetches that file once |
| `POST /study/unpack` | Opens a packed study or a task in an empty folder |
| `GET /tables.zip` | Every entry of the study as CSV, with a description |
| `GET /settings` | Name of the firm, paper, and whether a logo and a form are there |
| `PUT /settings` | Changes name and paper |
| `PUT /settings/{what}` | Keeps the logo or the Excel form of the firm. An empty file removes it |
| `GET /videos` | All videos of the study |
| `POST /videos` | Adds a file from the data folder, checks for a consent number, makes the features. Asks first when faces may show, the picture is small or the code looks like a name |
| `GET /videos/{id}` | One video and whether its features are ready |
| `PATCH /videos/{id}` | Corrects the consent number, the codes, the camera or the deletion date |
| `PUT /videos/{id}/beside` | Names a second camera of the same workplace, and how much later it began |
| `POST /videos/{id}/work/{what}` | Stops the long work on a video, takes it before the others, or begins again |
| `POST /videos/{id}/spent` | Counts the time in which a person works on a job |
| `GET /videos/{id}/score` | How well somebody labelled the made-up video |
| `DELETE /videos/{id}` | Deletes one video with everything that came from it |
| `GET /videos/{id}/likely` | Where the next repeat may start. Refused for a video with exam labels |
| `POST /videos/{id}/accept-rest` | Accepts guesses unseen, after a sample was checked |
| `GET /videos/{id}/file` | The small copy for the player |
| `GET /videos/{id}/repeats` | Repeats, steps, times, doubts. With `blind=true`, only what people labelled |
| `POST /videos/{id}/repeats` | Adds a labelled repeat |
| `GET /videos/{id}/look-again` | Where two people are far apart, without their answers |
| `GET /edges/{id}/history` | Every earlier value of this edge |
| `PATCH /edges/{id}` | Adds a correction and keeps the old value |
| `PATCH /repeats/{id}` | Approves a repeat, or marks it odd |
| `PUT /repeats/{id}/pauses` | Seconds inside a repeat in which nobody worked |
| `DELETE /repeats/{id}` | Takes a label out of every count. Refused for labels of an opened exam |
| `POST /repeats/{id}/restore` | Brings it back |
| `POST /repeats/{id}/edges` | Adds the end of a step that was missed |
| `POST /repeats/{id}/join` | Makes one guess of this one and the next |
| `POST /repeats/{id}/revise` | Splits a pending guess at a supplied second or dismisses it when `at` is explicitly null |
| `GET /jobs` | The step sheets |
| `PUT /jobs/{id}` | Saves the step sheet as a new version |
| `PATCH /jobs/{id}` | Better words for the same steps. The labels stay |
| `DELETE /jobs/{id}` | Takes the job off the list. Its labels stay |
| `GET /jobs/{id}/videos` | Which videos show this job |
| `GET /jobs/{id}/learn` | How far the learning is |
| `DELETE /jobs/{id}/learn` | Stops it. Nothing is changed then |
| `POST /jobs/{id}/learn` | Trains on the approved repeats and times the rest, with the method that the exam tested |
| `GET /jobs/{id}/spent` | Minutes of a person on this job, beside the length of its repeats |
| `GET /jobs/{id}/task.zip` | One video and the steps for a second person, without any label |
| `GET /jobs/{id}/answers.json` | The labels of the second person, to send back |
| `POST /answers` | Takes them in, when the video and the steps are the same |
| `GET /jobs/{id}/ready` | What is missing before the exam |
| `GET /jobs/{id}/exam` | The report of the last exam |
| `POST /jobs/{id}/exam` | Opens the exam. Once, and only when nothing is missing |
| `GET /jobs/{id}/practice` | Rating, allowance and the rest, and who entered them |
| `PUT /jobs/{id}/practice` | Enters them. The sheet is a draft again |
| `POST /jobs/{id}/approve` | An engineer approves the times. Refused without a rating |
| `POST /jobs/{id}/check` | A second person has looked at the approved sheet |
| `GET /jobs/{id}/approvals` | Every approval and what ended it |
| `GET /jobs/{id}/approvals/{number}.{kind}` | The sheet as it was approved, as pdf or xlsx |
| `GET /jobs/{id}/summary` | The reviewed counts and per-step statistics shown beside the video |
| `GET /jobs/{id}/sheet.xlsx` | Standard times with live formulas, their ranges, every repeat, the errors in the exam, and how they were made |
| `GET /jobs/{id}/sheet.pdf` | Printable summary of the same approved repeats, with the same rating and allowance |
| `GET /jobs/{id}/sheet.html` | The same sheet for a screen reader |
| `GET /jobs/{id}/preview.pdf` | The PDF as it would be now, shown inside the page |
| `GET /jobs/{id}/form.xlsx` | The Excel form of the firm, filled in |
| `GET /jobs/{id}/times.{kind}` | The times as csv or json, see [FILES.md](FILES.md) |
| `PUT /jobs/{id}/needs` | How many repeats the first test asks for, with lower bounds |
| `PUT /jobs/{id}/pictures` | Whether the PDF shows a picture of each end cue |
| `GET /jobs/{id}/lanes` | What runs at the same time as this job |
| `GET /jobs/{id}/stopwatch` | The stopwatch studies of this job |
| `POST /jobs/{id}/stopwatch` | Brings one in |
| `GET /compare` | Two studies side by side, with the range of the difference |
| `GET /find/{mark}` | Which state of the study a printed sheet stands for |
| `GET /lines` | The saved lines |
| `POST /lines/try` | The numbers of a line that nobody has saved yet |
| `PUT /lines/{name}` | Saves a line as a new version |
| `POST /lines/{name}/approve` | Approves it. Any change in its times ends that |
| `GET /lines/{name}.{kind}` | The line as xlsx or pdf |
| `GET /jobs/{id}/clip/{edge}` | The two seconds around one edge |
| `GET /phone` | Is a phone allowed to send a video now? |
| `POST /phone` | Allows it. Only then a second server listens in the local network |
| `DELETE /phone` | Turns it off |
| `GET /phone/qr.svg` | The picture for the camera of the phone |

A phone never reaches these calls. The second server is off until you allow it, takes a video and nothing else, and does not know the study. See [SECURITY.md](../SECURITY.md).

## Different from the first plan

- Repeats hold no start and end of their own. Both are edges, so there is one place to correct them.
- `cut.py` does not write 5-minute copies, for the reason above.
- `work.py` was added. The command line and the web page both use it, so they cannot drift apart.
- `stepclock blur` runs before registration. The operator checks its output and passes the reviewed file to `add`. This keeps the original out of the proxy, feature and clip paths. Direct imports bypass blur.

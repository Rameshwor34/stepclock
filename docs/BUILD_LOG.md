# Build log

One entry for each step: what it is, why it is needed, how it works. Read them in order.
Newer steps are at the bottom.

## 1. The project folder and its rules

**What.** The folder structure, the list of packages, and two safety rules: what git must ignore, and a hook that keeps other names out of the commits.

**Why.** Video shows real people, and model weights are 5 GB. Neither belongs in a public repository, where a file stays in the history even after you delete it. It is much easier to block this on day one than to clean it up later.

**How it works.** `.gitignore` names the folders and file types that git should not see. `hooks/commit-msg` is a small shell script. Git runs it on every commit message and stops the commit if it finds a co-author line.

**Word to know: package.** A folder with an `__init__.py`, so that Python code elsewhere can write `from stepclock.sheet import load`.

## 2. The step sheet

**What.** A short text file for each job. It lists the steps and says what you *see* when each one ends. `stepclock/sheet.py` reads it and refuses a bad one.

**Why.** Two people only time a step the same way if they agree on its end. "Starts to fold" is a feeling. "Hand lets go of the shirt" is an event. The model can never be sharper than this definition.

**How it works.** The file is YAML, a format that people can write by hand. The loader checks that steps are numbered 1, 2, 3, that each has a visible end, and that there is a version number. When the definition changes, the version changes, so old and new labels never get mixed.

**Word to know: validation.** Checking input at the door, so the rest of the program can trust it.

## 3. Reading video

**What.** `ingest/probe.py` reads what a file is: length, frame rate, size and a fingerprint. `ingest/cut.py` plans the parts, makes a small copy for viewing, a contact sheet for a quick look, and short clips around one moment.

**Why.** Factory video comes in H.265, which not every browser plays, and an hour takes over 1.6 GB. Phones also change their frame rate while they film. If you count frames and divide by 30, every time after such a change is wrong.

**How it works.** Every picture in a video carries a time stamp. We keep those and store seconds, never frame numbers. ffmpeg does the heavy work as a separate program. A test makes a video that drops from 30 to 10 frames a second halfway and checks that the copy keeps the same clock to within 2 thousandths of a second.

**Word to know: hash (SHA-256).** A fingerprint of a file. The same file always gives the same 64 characters, so we notice if someone adds a video twice.

## 4. Features: turning pictures into numbers

**What.** `features/extract.py` runs a large video model, V-JEPA 2.1, over the video once. Out come 7.5 rows of 1,024 numbers for each second. `features/bench.py` measures how fast your GPU does it.

**Why.** Raw pixels are too much and say too little: one second is 3 million numbers, and a shadow changes most of them. The large model was trained by Meta on a huge amount of video. It already knows about hands, objects and motion. We use it as it is ("frozen") and only train a small model on top.

**How it works.** The video is read as 15 pictures a second. A window of 16 pictures, about one second, goes into the model. Then the window moves by 8 pictures, so windows overlap by half. From each we keep only the middle, because at the rim the model cannot see what comes next. Only one window is in memory at a time, so a two-hour video needs no more RAM than a short one.

**Found on the way.** The official loader checks that our fixed version is the newest on GitHub. It works today and would have failed on the day Meta updates its code. The program now skips that check and keeps the fixed version.

**Also here: `tiny`.** A stand-in that only looks at colours and motion on an 8 by 8 grid. It lets you run the whole program before the 5 GB download, and it is an opponent that the real model has to beat.

**Word to know: embedding, or feature vector.** A row of numbers that describes a moment. Moments that look alike get rows that are alike.

## 5. The step model: learning a job from a few labels

**What.** `steps/model.py` is a small neural network that says, for each moment, how likely each step is. `steps/decode.py` turns those chances into one clean order of steps and gives each edge a doubt in seconds.

**Why.** Nobody will label 1,000 repeats of every job. The big model already describes each moment well, so a small network with about 200,000 numbers can learn the rest from 10 repeats.

**How it works.** The network is a stack of 8 layers. Each layer looks twice as far in time as the one before, so together one moment sees about 68 seconds on both sides. Its raw answer flickers. So we count in your labels how often one step follows another, and the Viterbi method finds the single best path that respects those counts. To get the doubt, we add up *all* paths and look at how widely they spread the moment of an edge.

**Checked how.** On tiny problems a test tries every possible path by brute force. The fast method must give the same path and the same doubt.

**Word to know: dynamic programming.** Solving a big problem by solving small ones once and remembering the answers. Viterbi, the doubt and the matching in step 6 all do it.

## 6. Matching: timing without training

**What.** `steps/dtw.py` lines up a labelled repeat with a new one and carries your edges across. It also finds every repeat in a long video. `steps/period.py` guesses the length of a repeat with no labels at all.

**Why.** With only one or three labels, a method with nothing to train may beat a neural network. If you do not try the simple method, you never know whether the complicated one was worth it.

**How it works.** Dynamic time warping compares every moment of one repeat with every moment of the other. It then finds the cheapest way through that table, where time may stretch or shrink.

**Found on the way.** The plain search for repeats started every match more than a second too late, because a shorter match is always a cheaper one. The fix: a stretch that looks alike now *lowers* the score, so a match grows to its natural length. All matches in a video are also chosen together and no longer one by one. On made-up data with 3 labels it then found all 20 unseen repeats in every trial.

**Word to know: bias.** An error that always points the same way. More data never removes it, so you have to look for it.

## 7. The scores: how wrong is it, in seconds?

**What.** `metrics/edges.py` compares found times with yours. `metrics/timing.py` computes the standard time and how many repeats you need. `metrics/bootstrap.py` says how much a result could change with other factories.

**Why.** Papers often report an overlap score. An engineer cannot use "F1 = 0.87". They can use "the edges are off by 0.3 seconds, and always late at step 2".

**How it works.** Found repeats are paired with true ones, best overlap first, and each is used once. So missed and invented repeats show up. Errors keep their sign, because always being late and sometimes being late need different fixes. The range counts whole factories and not repeats, because 200 repeats by one worker are still one worker. The first version of it was too narrow. Step 19 tells how it was fixed.

**Word to know: confidence interval.** The range that would hold the true average in 95 of 100 studies like this one. With a spread of 15%, 10 repeats give the average to within 9.3%, and 35 repeats to within 5%.

## 8. The database: labels you can trust later

**What.** `app/db.py` keeps videos, step sheets, repeats, edges and model runs in one SQLite file on your laptop.

**Why.** In March you will ask: who set this edge, when, and was a model involved? If a correction replaces the old value, nobody can answer. The history also is training data and an honest count of how much work the program saves.

**How it works.** A correction adds a row, and the newest row counts. The database itself refuses to change an old one. It also marks exam labels that were made after a model had already run, and it opens an exam once. One command deletes everything of one consent number: rows, video, small copy and features.

**Word to know: append-only.** Data that is only ever added to. Banks keep their books the same way.

## 9. The exam: passed, not yet, or not suitable

**What.** `exam.py` runs three methods on repeats that none of them has seen, and checks the result against limits that were fixed before.

**Why.** It is easy to fool yourself. If you try ten settings and keep the one with the best exam score, you have trained on the exam. And a score means little without an opponent.

**How it works.** The learning repeats teach all methods. The tuning repeats pick the best one. Only then is the exam read, once, and the worst row decides. The opponent is the plain average: it gives each step its usual share of the time. It is even told where every repeat starts and ends, so beating it takes real skill.

**Word to know: data leak.** When something about the test slips into the training. The score looks great, and the program fails at the first customer.

## 10. The page and the server

**What.** `app/api.py` is a small web server on your own laptop. `app/static/` is the page: a video, one key for each step, a table of what you labelled, and a review mode that shows the most doubtful edge first.

**Why.** Labelling is most of the work in this project. A key press that takes one second less, saved 2,000 times, is half an hour.

**How it works.** The page asks the server for data and sends labels back. Such a set of addresses is called an API. The rules of labelling live in `labels.mjs`, apart from the buttons, so they can be tested without a screen. The labelling page never shows a model's guess, because then you would copy its small mistakes into the exam.

**Safety.** The server only answers your own computer, and only reads files inside the data folder.

**Word to know: API.** A list of requests that a program answers, such as "give me the repeats of video 1".

## 11. The Excel sheet

**What.** `app/export.py` writes three pages: standard times, every single repeat, and how the numbers came about.

**Why.** This is what the engineer uses. They will only trust a time that they can follow back to the repeats it came from.

**How it works.** The first page holds formulas and not finished numbers. If the engineer types another rating, the standard time changes in front of them. A step turns amber when there are too few repeats for a reliable mean. The sheet says DRAFT until a person approves it. A test opens it in LibreOffice and compares the results with a calculation by hand.

**Word to know: standard time.** Observed time x rating x (1 + allowance). The rating says how fast the filmed person worked compared with normal. The allowance adds time for rest.

## 12. The whole thing in one run

**What.** `stepclock demo` draws a video of a block, 40 repeats long, and sends it through every part. `cli.py` holds all commands.

**Why.** Parts that work alone can still fail together. And you should be able to see the program work before you spend a weekend on labels.

**How it works.** We draw the video, so we know the true times and can check the answer. On this easy job it finds 20 of 20 unseen repeats, with edges off by 0.06 seconds. **That proves that the code works. It says nothing about real factories.**

**Word to know: end-to-end test.** One test that goes the whole way a user goes.

## 13. Ready for the laptop, and tested on each change

**What.** `scripts/setup_windows.ps1` sets everything up on Windows and measures the GPU. `.github/workflows/tests.yml` runs all tests on Linux and Windows after every push.

**Why.** "It works on my machine" is not enough. The biggest open question of phase 0 is how fast your own graphics card is, and all time plans depend on it.

**How it works.** GitHub starts a fresh computer for each push, installs the program and runs the tests. The Windows one uses the same script as your laptop, only without the graphics card.

**Word to know: continuous integration (CI).** Tests that run by themselves after every change, so you learn about a break on the same day.

## 14. Review footage before import and print the study

The blur command runs YuNet locally, expands each detected face box and smooths a low-resolution copy of that region. A five-frame clip made from the scikit-image astronaut sample had one visible face detected throughout. That checks the integration only. Test coverage includes variable frame times, failed detection and overwrite protection.

The PDF and Excel exports read the same reviewed repeats and approval record. Both exclude odd and unfinished repeats, including when all the repeats are excluded. The PDF shows default rating and allowance and the Excel file lets an engineer edit them.

## 15. Check feature extraction on the laptop GPU

On an RTX 5060 Laptop GPU with PyTorch 2.16.0+cu132, four seconds of the drawn video gave 30 feature rows with both models. ViT-B returned 768 values per row and ViT-L returned 1,024. Every value was finite. This checks decoding, half-precision inference and saving features with random weights. It gives no accuracy estimate.

## 16. Learn across jobs and check how much each label buys

Run `stepclock curve --jobs 5 --rounds 150 --plot curve.svg`. Five synthetic jobs train a temporal network by aligning neighbouring repeats without labels. Labelled transitions from these same jobs teach a second network to adjust internal boundaries within a two-second window. Both networks freeze before testing on five other synthetic jobs. The job-specific classifier sees only the selected support block. Matching reuses distances between repeats across leave-one-out fits.

![Mean and range of internal boundary errors on synthetic jobs](label-curve.svg)

Each point averages five within-job medians. Each bar spans the smallest to largest job median. The plain average receives the true start and end times. The other methods find repeats. This plot measures matched internal edges only, so it cannot establish repeat detection accuracy. The shared layers did worse than the step model here. Neither experimental model replaces the default.

## 17. Choose the next label in a simulation

The two strategies start with three labels. One asks for a random remaining repeat and the other asks for the prediction with the highest sum of boundary doubts. A simulated annotator supplies the corresponding true repeat. The first passing count uses the Phase 1 limits on a separate synthetic block. This is an exploratory curve with repeated evaluation, separate from the one-time exam.

With five synthetic jobs and 100 training rounds, both passed at three labels on all jobs at noise 1.25. At noise 2.25, the random strategy took 3, 5, 3, more than 10, and 3 labels. Highest doubt took 3, 6, 3, 6 and 3. Counting a failure as 11, that saves 0.8 labels per job. The target was two. This experiment stays out of the labelling workflow.

## 18. The website

**What.** Two pages in `docs/`: a first page that shows how a study goes, and a guide from install to first study. `scripts/site_data.py` makes every number of the study shown there.

**Why.** A README tells people what the program does. A page can let them do it: mark five steps yourself, and you know what an edge is and why nobody hits it exactly.

**How it works.** GitHub Pages serves the files in `docs/` as they are, so there is no build step. The picture is drawn in the browser with the same positions as `stepclock/demo.py`. The numbers come from matching on that drawn video with three marked repeats. A test checks that all links lead somewhere, that nothing is loaded from another server, and that the times still belong to the demo.

**Found on the way.** With one marked repeat, matching found 21 of the 39 others. With three it found all 37. The end of step 3 came about 0.22 seconds early almost every time, so the mean of that step is too short. The median error of 0.05 seconds hides this completely. That is the bias from step 6 of this log, seen in practice.

**Word to know: static site.** Pages that are finished files. No program runs on the server, so there is little that can break.

## 19. An honest range over factories

**What.** The benchmark says how far its result could move with other factories. That range is now about 1.6 times wider with 5 factories, and correct.

**Why.** The old version was called a 95% range. We tested it on thousands of made-up studies where the true value is known. With 5 factories it held the truth only about 83 times in 100. A reader would have trusted the result too much.

**How it works.** The old way drew 5 factories at random, with repeats, and averaged them again and again. But 5 factories cannot show how different a sixth one may be. The new way measures how far the factories differ and widens the range by Student's t, a factor that is large when there are few of them. Errors are never negative and a few jobs are much worse than the rest. So we work on their logarithms and report the typical job.

**Checked how.** One test compares it with a calculation by hand. Another runs 3,000 made-up studies with 5 factories and counts how often the range holds the truth. It must be close to 95 in 100. With a single factory the program now gives no range. The old one gave a range of zero width, which looked like certainty.

**Word to know: coverage.** How often a range really holds the truth. A 95% range with 83% coverage is wrong, however good it looks.

## 20. A lock on the exam

**What.** The page counts what the first test still needs: learning, tuning, exam and second labelling. The exam button stays locked until the list is complete. `stepclock ready` prints the same list.

**Why.** The exam opens once. Before this, one early command could use it up with half the labels. And a person had to remember an order with four rules in it.

**How it works.** `ready.py` looks at the labels and asks simple questions. Are there 20 exam repeats? Were they labelled before a model had timed that clip? Do your two labellings agree within 0.3 seconds? The first "no" is the next thing to do. When two labellings disagree, the steps are described badly. **Change steps** then saves a new version of the sheet, and the old labels stop counting.

**Also changed.** You now choose first or second labelling before any times are loaded. A second person used to see the first person's times for a moment, and that is enough to lean towards them.

**Word to know: blind labelling.** You label without seeing any earlier answer, from a person or a program. Otherwise you measure agreement and not truth.

## 21. An error that the exam could not see

**What.** The exam report now shows how wrong the mean time of each step is, and warns at the top when a step is more than 10% off.

**Why.** We made a set of times where the end of one step was always 0.7 seconds late. The repeat time error said 0%. The median edge error said 0.00 seconds. Still, one step was 12% too long and the next 17% too short, and those means are what an engineer reads in the sheet.

**How it works.** The whole repeat stays right, because one step gains what its neighbour loses. A median over all edges ignores one bad edge in five. So the program compares the mean time of every step with yours. It also adds up the seconds that were booked on the wrong step, as a share of all time. The five limits of the test stay as they were.

**Word to know: aggregate.** One number for many. It is easy to read, and it can hide exactly what you need to know.

## 22. The website, checked against common standards

**What.** The README now has a plain **Website** link under the badge. The site was tried in a real browser, and what fell short was fixed.

**Why.** A page can look finished and still shut people out. Some listen to it, some use only a keyboard, some have a slow connection.

**Found and fixed.** Four things. The running clock was marked as live text, so a program that reads the page aloud would have spoken it without a pause. The names of the steps still to come were too faint. Yellow and grey text lost contrast where it crossed a line of the mat. And the guide did not know `stepclock ready` yet, so a new test now compares its commands with the program and the README.

**Also added.** A picture and a proper title when someone shares either page, an icon for phones, a note for browsers without JavaScript, and a fixed place for the drawing so that the page does not jump while it loads. The whole first page is about 115 kB, and most of that is the typeface.

**Checked how.** An HTML checker and an accessibility checker find nothing on the three pages. Contrast is at least 4.5 to 1 for all text, except in the few pixels where two thick lines cross. The buttons were pressed by script, and on the published site by hand.

**Word to know: contrast ratio.** How much lighter one colour is than the other, from 1 to 21. The usual limit for text is 4.5.

## 23. A door that other web pages could open

**What.** The program now refuses every change that does not come from its own page.

**Why.** The page runs on your computer at `127.0.0.1`. Any other page open in the same browser can send requests there. Most are stopped by the browser, because they carry data. Opening the exam carries none, so a stranger's page could have used up your one-time exam. Nobody did this. We found it by reading the code with that question in mind, and a test showed that it worked.

**How it works.** A browser names the page that sends a change. If that is not our own address, the answer is "no" and nothing happens. The page can also no longer be shown inside another page, and it may load nothing from the internet.

**Word to know: cross-site request forgery.** Another site makes your browser press a button for you.

## 24. Ranges that a new factory can trust

**What.** Three things for the factory study: a split with 10 calibration factories, a range around each edge that was tested on them, and a new opponent called labelled means.

**Why.** The model says "0.12 seconds of doubt" for an edge. Nobody had checked that. On made-up jobs, 90% of the edges needed 2 to 4 times the doubt. With ordinary, well-behaved errors 1.6 would be enough, so the model is too sure of itself.

**How it works.** In each calibration factory the program finds the smallest multiplier that has 90% of the edges inside, and then takes the largest of the ten. If a new factory resembles them, this is enough in at least 10 of 11 cases. The exam then counts in how many factories it really was. It refuses to start when the calibration came from other code or settings.

**The opponent to fear.** Whoever labels ten repeats can simply average them. That needs no video and no model. The table shows this beside the program, whoever wins.

**Word to know: calibration.** Checking a stated certainty against what really happened, and correcting it.

## 25. Checks that run by themselves

**What.** GitHub now also checks types, common security mistakes, the share of code that the tests run, and the page as a whole. A weekly job asks whether a package we use has a known weakness. New files say how to report a bug and what changed in each version.

**Why.** Tests only find what someone thought of. The first measurement showed it: the program that opens the factory exam was half untested, and that is code that may run only once.

**How it works.** The type check reads the code without running it and finds a number where a text is expected. The page test starts the real server and presses the real buttons in a stand-in for a browser. All packages behind our packages are now fixed to one version, except those of torch, which depend on the graphics card.

**Found on the way.** One package has a known weakness without a repair. It needs a function that we never call, so it is on a short list of exceptions with the reason next to it. And a test run was thrown away because a newer one started while a package server hung. Each commit now gets its own answer.

**Word to know: coverage of tests.** The share of the code that the tests run at least once. High coverage does not prove that the code is right. Low coverage proves that nobody looked.

## 26. A program that starts with a double click

**What.** The first step from a set of commands to an app for Windows. `Stepclock.cmd` starts the program and opens the page. On the page you choose a video, and the program makes a blurred copy.

**Why.** An engineer in a factory does not open a terminal. Before this, a new video needed two commands and the right folder.

**How it works.** The video goes from the browser to a file on the same computer. Every picture is searched for faces. The blurred copy gets its name only when it is complete, and the copy with faces is deleted in every case, also after a crash. You watch the result before you add it, because the program misses some faces. A second double click finds the running program and only opens the page.

**Also smaller.** Meta's file holds two models and the leftovers of their training. We use one model, in half precision. That is 0.6 GB in place of 5.15 GB, which an installer can carry.

**Not done yet.** An installer, a window of its own, and any test on a computer that never had Python.

**Word to know: half precision.** Numbers with 16 bits in place of 32. They take half the space and are exact enough here.

## 27. A website that keeps up with the program

**What.** The guide on the website now shows the double-click start, how to add a video on the page, and the small weights file. New tests compare the website with the README and the program, and press its buttons.

**Why.** The program changed twice in one day, and the guide was behind both times. Nobody notices that by reading, because an old guide still looks fine.

**How it works.** The tests take the install lines from the README and the button names from the page, and the website must show the same. Another test plays the marking game in a stand-in for a browser, with a clock that the test moves, and checks that a late mark is called late. One more calculates the contrast of the text colours in light and in dark.

**Not covered.** Tests see only what they compare. If the program does something new under an old name, a person still has to update the guide. The stand-in also has no layout.

**Word to know: drift.** Two texts that said the same and slowly stop doing so, because only one of them is changed.

## 28. Downloads that survive a bad connection

**What.** Clips, the face detector and the video model go on where the connection broke.

**Why.** On the first laptop the connection dropped again and again, and each time the program threw away what it had. A file of 90 MB could fail forever.

**How it works.** The program asks for the rest of the file and not for all of it. It counts only attempts that brought nothing. So a line that breaks every minute still gets there, and a dead line is given up after eight tries. The checksum at the end shows whether the pieces fit together.

**Word to know: range request.** Asking a server for a file from a certain byte on.

## 29. A pilot that has to prove something

**What.** The comparison with the stopwatch now asks whether agreement within 5% is proven.

**Why.** The old rule was "the two means differ by less than 5%". We tried it on made-up pilots. A tool that is really 5% wrong passed half of them.

**How it works.** The program calculates how large the true difference could be, as a range. The whole range must lie within 5%. A tool that is 5% wrong then passes 1 time in 20. A tool that is right passes about 85 of 100 pilots with 40 cycles, and only 41 with 20. That is why the checklist now asks for 40.

**Word to know: equivalence test.** "We found no difference" is weak, because a small study never finds one. This test turns the question round and asks for proof that the difference is small.

## 30. An installer for Windows

**What.** One small file that puts Stepclock on a Windows computer without an administrator. The first start gets the rest.

**Why.** Nobody in a factory installs Python, PyTorch and ffmpeg by hand.

**How it works.** PyTorch for NVIDIA cards is larger than the 2 GB that GitHub allows for one file. So the installer brings only our program and a helper called uv. At the first start, uv gets a private Python and the PyTorch that fits the computer. An uninstall removes the program and leaves videos and labels.

**Checked how.** On every change GitHub takes a fresh Windows computer, installs, runs the made-up study, opens the page and uninstalls. That computer has no graphics card, so the NVIDIA part has only been tried with the setup script.

**Not done yet.** The file is not signed, so Windows will warn. The Microsoft Store signs for free, and that comes later.

**Word to know: code signing.** A seal that says who made a program and that nobody changed it since.

## 31. A phone as the camera

**What.** Film with a phone and send the video straight to the laptop. No cable, no cloud.

**Why.** Factories film with phones. Copying files by cable is where people give up.

**How it works.** You allow it with a click, and the page shows a picture. The phone's camera reads the address and a secret code from it. A second server, which knows nothing about the study, takes the video in pieces of 4 MB. When the Wi-Fi drops, the phone asks how much arrived and goes on from there. The laptop blurs faces as with any other video.

**Found on the way.** The first version of that small server had a hole: with the right words in the address, it would have given out any file of the laptop. We found it by reading our own code again before anything was published. A test now tries exactly that.

**Limits.** The phone warns once, because the laptop makes its own certificate. It has not been tried with a real phone yet.

**Word to know: QR code.** A picture that holds a text, here the address and the code.

## 32. Two people and one truth

**What.** In the factory study two people label the exam. The average of both counts as the truth.

**Why.** One person's clicks are an opinion. If the program is measured against one person, nobody can say who is wrong.

**How it works.** Neither person sees the other's times or a guess of the model. Where they are more than half a second apart, the page tells both to look again, and gives only the place and not the answers. Every first answer stays stored. How much people differ is always measured on those first answers, because after a second look they agree better than they really do. If they differ too much, the step sheet is unclear. It may be fixed once. After that the job leaves the study.

**Word to know: ground truth.** What a measurement is compared with. It is only as good as the way it was made.

## 33. Five tests in a fixed order

**What.** The factory exam answers five questions, one after the other, and stops at the first no.

**Why.** Ask twenty questions, and one yes will come by luck. So the questions and their order are written down before the exam.

**How it works.** The first asks whether 10 labelled repeats are enough to book less than 5% of the time on the wrong step. The second asks whether the program beats a plain average. Then come 5, 3 and 1 labels. Because it stops at the first no, each question may use the usual 5% risk. We tried it with 1,500 made-up studies of a tool that sits exactly on the limit. About 1 in 20 passed, as it should be. The report also leaves out each factory once, to show whether a single one decides the result.

**Found on the way.** A loop overwrote the name of the chosen method, so the tests would have judged the wrong one. A test that runs the whole study found it.

**Word to know: fixed-sequence test.** Several questions in an order that was set before. After the first no, the rest is not asked.

## 34. A window of its own

**What.** On Windows, a double click opens Stepclock like any other program. No browser tab and no black window.

**Why.** People close browser tabs without thinking, and a black window looks like something is broken.

**How it works.** It is the same page as before, drawn by WebView2, a part of Windows. The page has no more rights than in a browser. Closing the window stops the program. While an exam, a video or a download still runs, it asks first. If the start fails, a small message says why.

**Checked how.** GitHub's Windows computer starts it, takes a picture of the window, closes it, and checks that nothing goes on unseen.

**Word to know: WebView.** A piece of a browser inside another program.

## 35. The error of the program in every standard time

**What.** Each standard time now says how far it may be from the truth: "3.50 seconds, within 0.11". On the page, in Excel and in the PDF.

**Why.** An engineer plans a line with these times. A time without its error looks exact, and that is worse than no time. The sheet did name one expected error, but it was wrong. It took the worst single edge and used it for all steps. A step has two edges: if the start comes half a second late and the end half a second early, the step is a whole second short.

**How it works.** Two kinds of error behave differently. What differs from repeat to repeat gets smaller with more repeats, and the spread between the repeats already contains it. What is always the same stays, however many repeats you time. Only the exam can show that part, because only there a person knows the truth. So the range is the constant error of this step in the exam, plus the ordinary range of a mean, which also holds how well 20 exam repeats can know that constant error. Times that a person labelled carry no error of the program.

**When it stays silent.** Without an exam the error is unknown, and unknown is not zero. The sheet then says "not tested". It says the same when the exam tested another method or another video model than the one that made the times.

**Checked how.** On 2,000 made-up studies for each of five cases, the true time lay in the range at least 94 times in 100. Without the constant error it held in fewer than 30 of 100 when the program was always 0.3 seconds off. The formulas in Excel are calculated by a second program, and must give the same numbers.

**Not in the range.** Other people, another camera or another day. The rating. And the person who made the labels: if you always click late, nobody sees it here.

**Found on the way.** The page always trained the step model, even after an exam that had picked matching. The times then came from a method that nobody had tested.

**Word to know: systematic error.** An error that always points the same way. Repeating the measurement does not help against it.

## 36. A test that cleans up after itself

**What.** The page tests stop their server properly on Windows.

**Why.** They passed on GitHub and failed on the first real laptop, while deleting their folder.

**How it works.** In a private Python on Windows, `python.exe` only starts the real one. The test stopped the first, and the second lived on and kept the folder open. Now the server ends by itself when the test closes its input. A small stand-in for that `python.exe` shows the fault on any computer, and GitHub now runs the page tests on Windows too.

**Word to know: child process.** A program that was started by another program. Stopping the parent does not always stop the child.

## 37. Texts that are checked like code

**What.** We compared the claims in the README and on the website with the program. Several were old. The guide still asked for 20 cycles with the stopwatch, and the program wants 40. The page about the parts of the program left out more than a third of them. "The old value always stays" was not true for a deleted label.

**Why.** A reader who finds one wrong sentence stops believing the others.

**How it works.** The main claims now have tests. They read the text, ask the code, and fail when the two differ. Where the program was at fault, the program changed: a label that belongs to an opened exam can no longer be deleted.

**Not covered.** Only claims with a number, a name or a key. Whether a sentence is clear still needs a person.

**Word to know: single source of truth.** One place that is right, and everything else is compared with it.

## 38. What happens between two repeats?

**What.** Four rules for the pause between two labelled repeats, compared on six kinds of made-up jobs. The numbers and the plan for a real test are in [PAUSES.md](PAUSES.md).

**Why.** On the first real clips, the last step ended almost a second late. The model had never been told what a pause looks like, so it stretched the last step into it.

**What we saw.** The old rule breaks once pauses are longer than half a repeat. A repair from the laptop moves the limit to the shortest repeat, and breaks there. One very short label is enough. A rule without such a limit held in all six cases: call only the second beside each repeat background, because that is all the label really says.

**Not decided.** Made-up pauses are clean, and real ones are not. The choice needs labels by a person on jobs that are not in any exam. The plan with its limits is written down before those labels exist.

**Found on the way.** When the program found a repeat in a long pause between two exam repeats, the exam left it out without a word. The report now names it.

**Word to know: threshold effect.** A rule with a sharp limit can work well on one side and fail right behind it. Tests on one side never show that.

## 39. The strict reviewer

**What.** We read the whole program as someone would who wants to reject it, and wrote down every way in which a result could be wrong without anyone noticing. Each suspicion became a test before anything was repaired. More than 30 of these tests failed.

**Why.** A tool for measuring has to be harder on itself than its users will be.

**What we found.** Four kinds of fault, one example each:

- *Time.* If the sound of a video starts before its picture, labels and features used two different clocks.
- *Exam.* The methods never saw the exam's labels, but its pictures helped to set the centre of all features. They are cut off now.
- *Counting.* A second click saved the same repeat twice, and it counted twice in the standard time.
- *Statistics.* Slow repeats often follow slow ones. The usual range does not know this, and was too narrow.

**What we could not check.** Whether two clips show the same footage is decided by a limit that we measured on made-up videos. Real clips may need another one.

**Word to know: data leakage.** Something from the test reaches the learning, by a way nobody thought of. The result then looks better than it is.

## 40. Blurring again

**What.** Every blurred copy now carries the number of the blur that made it. One command, or one click, finds the older copies and blurs them again.

**Why.** The first blur missed large faces close to the camera. Copies that were already in a study kept showing them.

**How it works.** Labels are seconds, and the new copy has the same time stamps, so no label moves. The program checks that before it swaps the files. Everything made from the old pictures is made again: the viewing copy, the features and the contact sheets. The file itself is changed last. If the computer stops halfway, the old number is still in it, and the copy stays on the list.

**Word to know: provenance.** The record of where something came from and what was done to it.

## 41. The first ten seconds

**What.** A double click shows the window at once. It says what it is loading, and then turns into the page. On the very first start, the page opens the list of what is still missing, and a download shows how far it is.

**Why.** PyTorch takes many seconds to load. A program that shows nothing for that long looks broken, and people click again.

**How it works.** The part that opens the window loads nothing slow, and a test checks that. The program loads next to it. If that fails, the window closes and a message says why. If you close the window while it loads, nothing starts behind your back.

**Not covered.** The very first download of Python and PyTorch still shows in the black window of the installer, because without Python there is no program that could draw anything better. The new window was tested with a stand-in. GitHub's Windows computer will open the real one after the next push.

**Word to know: perceived speed.** How fast something feels. Knowing what happens makes the same wait shorter.

## 42. The paper as a program

**What.** One command makes all tables and figures of the planned paper from the saved results.

**Why.** Numbers that are copied by hand get mixed up, and nobody can check them later. A reader with the two files can now make every figure again and compare it.

**How it works.** The program computes each number again from the results of each job. If one differs from what the study wrote down, it stops. To try it today, it draws the results of 25 factories at random. Such files carry "MADE-UP" in their name and in their text, and so does any result that does not say where its videos come from.

**Word to know: reproducible.** Someone else gets the same result from the same data. It does not mean that the result is true, only that it can be checked.

## 43. A pause is not a step

**What.** The program now also learns from the longer pauses between two labelled repeats, for example when a worker fetches new parts.

**Why.** In a rehearsal on two public clips, the last step often seemed to end seconds too late. Each time a pause followed. Longer pauses had been left out of the training, so the program had hardly seen any and counted them as the last step.

**How it works.** A pause counts as "none of the steps" if it is shorter than the shortest labelled repeat. In a longer one, somebody may have left a repeat unlabelled, so it still teaches nothing.

**Not proven yet.** An AI read the times for that rehearsal from pictures, and no person has checked them. The same two clips showed the problem and tested the cure. Only the exam, with labels from a person, can say how well it works.

**Word to know: background.** The time that belongs to none of the steps.

## 44. A face too large to be seen

**What.** The program now also blurs a face that fills the picture.

**Why.** The face detector was made for faces up to about 300 pixels. Each picture went in at full size. We enlarged one free portrait and counted, at two brightnesses and three angles. In a 4K picture, faces of 900 pixels were found 2 times in 6, and faces of 1,200 pixels never. That is a person who leans over a phone. The page would have said "faces in 0 pictures".

**How it works.** The detector looks twice: at the full picture for small faces, and at a copy of 640 pixels for large ones. Both answers are blurred. In the same count, every face from 30 to 1,600 pixels was found. In 4K, looking takes about 15% longer.

**Limits.** One portrait, seen from the front. Faces under 20 pixels, from the side, behind a mask or in fast motion were not counted. A person still has to watch every copy.

**Word to know: scale.** How large a thing is in the picture. A detector knows only the scales it has practised.

## 45. A second copy of the labels

**What.** Each start of the page puts a copy of all labels into `labels/backup`, if something changed. The ten newest stay.

**Why.** All labels were in one file and nowhere else. A blind label cannot be made a second time by the same person, so a damaged file could have ended a study.

**How it works.** The program first checks the file. If it is damaged, it stops, names the newest good copy and deletes none. `stepclock forget` also deletes the old copies, because consent counts for them too, and the space of deleted rows is now overwritten.

**Limits.** The copies are on the same disk. A broken or stolen laptop takes them along, so copy the folder to an encrypted drive as well.

**Word to know: backup.** A copy that you can go back to.

## 46. What only an engineer can judge

**What.** The page now asks for the rating and the allowance of each step, and keeps them. It also asks which steps a machine paces, how often an optional step happens, how many pieces one repeat finishes, and what adds value. The sheets answer with standard minutes for a piece and pieces per hour.

**Why.** A planner cannot use a mean in seconds. The rating used to live only in the Excel file, so the next export lost it, and nobody could see who had chosen it.

**A fault found on the way.** An optional step was added in full, as if it happened every time. If a box is changed once in five repeats and that takes 15 seconds, the program booked 15 seconds on every repeat. Work study books 3. It was wrong since the first Excel sheet, and only jobs with an optional step were affected.

**How it works.** Standard time = mean x how often in one repeat x rating x (1 + allowance). Where a step is missing, that repeat counts as 0 seconds, so the range also holds the doubt about how often it happens. The formulas in Excel were computed by another program and give the same numbers.

**Word to know: takt.** The time that may pass between two finished pieces if the customer is to get enough. `stepclock line` compares the stations of a line with it.

## 47. Knowing what is inside

**What.** One command lists every package, model and program that Stepclock is made of, with its licence. It writes a file in the CycloneDX format, which other programs can read, and a text with all licences.

**Why.** A company asks for this before it installs anything, and the EU will require it from makers of software. It also protects the author: some parts may not be sold with a closed program.

**What it found.** The package that writes the blurred video says BSD, but it brings a video encoder along that is under the GPL. And Meta does not say which terms cover the default video model. So there is now a second model, V-JEPA 2, which Meta offers under the MIT licence.

**Checked how.** The file passes the official check of the format. For the second model, both programs that can run it were filled with the same random numbers and gave exactly the same output. Nobody has loaded the trained file here yet, or compared the two models on real work.

**Word to know: SBOM.** A software bill of materials, the list of ingredients of a program.

## 48. People before cameras

**What.** A page for employers says what the program is for, what it keeps, what to settle first, and gives a notice for the workers.

**Why.** Video of people at work is personal data, also with blurred faces. A worker often cannot freely say no, so a signed consent alone may not be enough. The page asks for the number of the consent or of the notice.

**Word to know: purpose.** What data was collected for. Using it for something else, such as judging a person, is a new purpose and needs a new answer to every question.

## 49. What the blur cannot see

**What.** A person who finds a missed face can now cover it. `stepclock cover` takes the seconds and the area.

**Why.** We looked at nine blurred clips, one picture for each second. In two of them, faces of coworkers were still there, mostly from the side. The detector does see something near most of these faces, but it is as unsure about them as about many hands and boxes. A lower limit would find more faces and also blur the hands that the program has to time.

**How it works.** It uses the way of section 40: a new copy with the same time stamps, a check of the clock, and the file itself changed last. A newer blur starts from the covered copy, so what is covered stays covered. An area outside the picture or the video is refused, because a typing error must not look like a covered face.

**Limits.** The program does not know what it missed. Someone still has to watch every copy.

**Word to know: false alarm.** The program sees something that is not there. Fewer misses usually cost more false alarms.

## 50. How many repeats are enough

**What.** The number of repeats needed is higher when only a few were timed.

**Why.** The rule for large samples acts as if the spread were known. Three repeats hardly show it. On 20,000 made-up jobs that truly need 23 repeats, the old number was too low 63 times in 100 after 3 repeats, and 56 times after 10. Now it is 19 and 34 times.

**Limits.** It is still an estimate, so look at it again when more repeats are in.

**Word to know: Student's t.** A factor that makes a range wider when few measurements stand behind it.

## 51. No GPL library inside the program

**What.** The blur no longer uses the package `av`. Pictures come from the ffmpeg program and go back to it.

**Why.** The package says BSD, but it brings the encoder x264 along, which is under the GPL. Linking to it could reach the whole program when it is sold. Starting a separate program that the user installed is a much weaker tie. Whether it is enough is a question for a lawyer.

**How it works.** Raw pictures in a pipe carry no time, and a time study is worthless without it. On the way in, ffmpeg writes each time next to its picture. On the way out, the pictures go into a Matroska stream, in which every picture has its own time and length. Any damage stops the blur, because a missing picture would make the one before it stand still.

**What went wrong.** The first version lost how long the last picture stays, and the features came out one row short. Then ffmpeg stated a length of 0.6 seconds for a video of 3.35, because pictures were stored out of order. They are stored in order now.

**A test that failed 2 times in 120.** The page shows the table first and the progress line after it. The test read the line too early. The page itself checks that an answer still belongs to the newest question.

**Word to know: container.** The file around the pictures. It says when each one is shown.

## 52. The number that matters was outside the picture

**What.** The review table starts with the standard time and its range.

**Why.** On a screen of 1366 pixels, a common laptop, the table ended before these two columns. The row for the whole repeat looked empty. No test saw it, because jsdom knows no layout. The check in Edge now asks whether both columns can be seen.

**Word to know: viewport.** The part of a page that the screen shows.

## 53. Other languages

**What.** The page, the Excel sheets, the PDF and every message can speak German, Spanish, Turkish and Bengali. A list at the top of the page changes the language at once.

**Why these four.** They follow the likely buyers. Germany has the largest industry in the EU, and works councils there read such sheets too. Spanish opens the factories of Mexico and Spain. Turkey and Bangladesh sew clothes for the world, and garment factories pay and plan by standard minutes. That is a judgement and not a survey.

**How it works.** Each text stands in the code in English and is looked up in a file at the last moment. Numbers are kept apart from the words, so a translation may put them elsewhere, and German gets its decimal comma. The database stays English.

**How nothing is left out.** Reading 549 texts by eye is no proof. So the tests use a made-up language in which every letter is a dot. A letter that is still there was forgotten. The test found several texts that reading had missed, one of them on the labelling page.

**What it does not prove.** A test can see that a text is translated, not that it is right. A machine wrote all four, and no native speaker has read them. The program says that on the page, in each Excel sheet and at the foot of the PDF, until someone has. We did look at the page in Edge in all four, wide and narrow. No word is cut off.

**Faults found on the way.** In the German PDF the note at the foot took two lines, and the first lay on top of the line above. It showed only by eye. A line that is too long is now drawn smaller. Bengali looked right at first sight, but the signs around the letters stood in the wrong places and part of a word hung too high. It showed only in a picture of the page. The PDF now uses a program that shapes letters, and a test watches it.

**Word to know: localisation.** Fitting a program to a place: its language, its numbers and the words its people use at work.

## 54. Learning that never ended

**What.** No program that Stepclock starts shares its input any more. The container gets the languages and the fonts.

**Why.** The new page test pressed Learn on Windows and waited for ever. Stepclock asks `git` which version of the code it is. `git` got the same input as Stepclock, and a thread was reading from it. On Windows the second program then stops until the first one has finished reading. A double click has no such input, but a start from another program can have one.

**How we found it.** Waiting longer did not help, so it was not slow. A list of what each thread was doing showed `git` at once.

**A second one, also found by GitHub.** Chocolatey installs a small program that starts the real ffmpeg. When Stepclock stopped early, it stopped only the small one and then waited for the other for ever. Now it closes the pipe between them, and that ends both. A test puts a program in between.

**The missing window.** The installer check also failed, because no window opened. We first blamed the test computer, and that was wrong. The package that draws the window was in the list for developers but not in the list that the installer uses. So everybody who used the installer got the browser. A test now compares the two lists.

**Word to know: deadlock.** Two parts wait for each other, and neither can go on.

## 55. A key for the page

**What.** Each start makes a random key. The address that Stepclock opens carries it, and the server refuses everything without it.

**Why.** The page listens on this computer only, but a computer has more than one program and often more than one account. All of them can reach `127.0.0.1`.

**How it works.** The first visit turns the key into a cookie that no script can read, and the key leaves the address. A second start reads the key from the data folder. Whoever may read that folder can read the study anyway.

**What the laptop found.** Stepclock's own window hands a link with a new window over to the normal browser. That browser has no key, so nobody could watch a blurred copy before adding it. The copy now plays inside the page.

**Word to know: loopback.** The address with which a computer talks to itself. It keeps other computers out, not other people at the same one.

## 56. What an upload that broke off left behind

**What.** The phone receiver tells "arriving" and "being blurred" apart. Only the second one is work that keeps it on.

**Why.** The page promises to close the door after 30 minutes. A phone that went out of reach halfway kept it open for days, because its video counted as being blurred.

**Also.** A silent transfer frees its name after a minute. Two videos can arrive at once, and what they announced counts as taken space. Twenty wrong codes close the receiver.

## 57. Who the range speaks for

**What.** With two or more people filmed, the sheet shows a second range, for any worker.

**Why.** Twenty repeats of one person are not twenty pieces of news about everybody. In 1,500 made-up studies with two people who differ by 10%, the old range held the mean of all workers about half of the time. The new one holds it 95 times in 100.

**How it works.** Each person counts once, with Student's t for the number of people. For two people t is 12.7, so the range is very wide. That is no fault of the method. It says that two people are too few.

**Word to know: independent.** One value tells you nothing about the next one. Repeats of the same person are not independent.

## 58. "This is not that job"

**What.** Learning compares each guess with the labelled repeats before it adds it.

**Why.** The step model has to choose a step for every moment. A model that knew one made-up job found 19 repeats in the video of another.

**How it works.** Both stretches are lined up as in matching. The limit lies halfway between a usual pair of repeats and any two moments. If most guesses in a video lie beyond it, nothing is added there, unless a person labelled the job in that video.

**Limits.** Tried on made-up jobs. There it marked none of 420 true repeats, and nearly all false ones unless the noise was very strong. How it does with real video has to be seen.

**Word to know: false positive.** Something found that is not there.

## 59. A real browser in the tests

**What.** The page is tested in Chromium on every push, beside the quick tests in jsdom.

**Why.** jsdom has no focus, no layout and no video. A person without a mouse pressed Enter on "Dismiss guess", and the page accepted the guess instead. No test could see it.

**How it works.** Playwright opens a small made-up study, walks through the page with the Tab key and presses buttons. After a click with the mouse, Space and Enter still belong to the video, as the labels on the buttons say.

**Word to know: focus.** The one place on a page that gets what you type.

## 60. A study that can grow old

**What.** The file of a study now says which layout it has, and `app/schema.py` holds the steps from each layout to the next.

**Why.** New functions need new tables. Without a number, an old study would fail somewhere in the middle, and an older program could spoil a newer study.

**How it works.** SQLite keeps a number for this, `user_version`. An older study is copied first. Then all steps run inside one transaction, so either everything happens or nothing. A study from a newer program is refused before a single byte changes. `tests/studies` holds a study from each older version, written by that very version, and a test opens them all.

**Word to know: migration.** Moving data from an old layout to a new one without losing any.

## 61. Who decided what, and when

**What.** Approvals have their own table with a date and the numbers of that day. A second table records every other decision.

**Why.** An approval used to be one name that the next change wiped out. Nobody could say later what had been approved, or why it ended.

**How it works.** Nothing in these tables is ever changed, and a database rule refuses it. A later correction adds a row that says why the approval ended. The Excel file and the PDF of an approval are kept as they were. If a video is deleted, they go too, because they hold its times. One line stays: the day, the consent number and how many files went.

**Limits.** Initials are typed, and the account name of the computer stands beside them. That is a record and no signature.

**Word to know: audit trail.** A list of who did what and when, which nobody can quietly change.

## 62. The page in parts

**What.** The script of the page is split by topic, and the video got a bar, a line of the whole recording, zoom and borders that can be pulled.

**Why.** One script of 750 lines did everything. In a one-hour recording there was no way to jump, and a mistake in an accepted repeat could only be mended by deleting it.

**How it works.** `core.mjs` talks to the server and asks questions, `watch.mjs` has the video, `label.mjs`, `review.mjs`, `jobs.mjs` and `files.mjs` have one topic each, and `app.mjs` joins them. The strip is built once and then only moved, which costs an old laptop far less than building it sixty times a second.

**Word to know: module.** A file that says which of its parts others may use.

## 63. One place that adds up

**What.** `times.py` works out the standard times. The page, Excel, the PDF and the files for other programs all ask it.

**Why.** Each of them used to do a part of the sum. With ratings for single videos, a median in place of the mean, and work that comes once in fifty pieces, five versions of the same sum would soon differ.

**How it works.** A study is a list of repeats with their person and video, and what the engineer entered. The functions in this file know no database and no page, so a test can check them with numbers worked out by hand. The Excel file still holds live formulas. A test lets LibreOffice calculate them again and compares each cell with `times.py`.

**Word to know: single source of truth.** One place where a fact is kept or worked out, and everybody else asks there.

## 64. A step that is sometimes slow

**What.** The range gets wider when a few repeats of a step take much longer than the rest.

**Why.** Student's t expects times that lie evenly around their mean. Work is not like that: mostly normal, now and then a part that jams. In made-up studies of that kind the old range held the truth clearly less often than it said.

**How it works.** The program measures how lopsided the times are and corrects the range for it (`uneven` in `metrics/timing.py`). Neighbours in time are compared inside one video only, because the last repeat of Monday says nothing about the first of Tuesday.

**Limits.** With very few repeats nobody can see how lopsided a step is. The sheet therefore says how many repeats it takes.

**Word to know: skewed.** Lopsided. The long tail lies on one side.

## 65. Before and after

**What.** Two studies side by side, with the change of each step and its range.

**Why.** "The new fixture saves 0.8 seconds" is worth nothing when each mean can be off by a second.

**How it works.** Welch's version of the t-test takes two groups of different size and spread. The page says in one sentence whether the change of the whole repeat is larger than its uncertainty. A study can be another version of the job, one shift, or times from a stopwatch.

**Word to know: Welch.** The name of the person who worked out how to compare two means when the groups are not alike.

## 66. A line that says when it does not know

**What.** Stations with several jobs, a takt from the demand, faults and rejects, and steps that you move on paper.

**Why.** Real stations share work, and planners start from "900 good pieces a shift". They also ask what happens if one step goes to the next station.

**How it works.** The slowest station sets the pace, but which one is slowest can be uncertain itself. So the program draws the time of every station four thousand times within its range and looks at the pieces per hour each time. A moved step keeps its measured time, and the sheet says that nobody timed it there. A step that has to come after another one cannot be moved in front of it.

**Limits.** Stock between the stations is not in it. With a buffer, a short stop at one station does not reach the next.

**Word to know: takt.** The seconds that may pass between two pieces if the customer is to get enough.

## 67. A video with a name in Bengali

**What.** A video whose name has letters such as বাক্স can be brought in on Windows, and the button for the Excel form of the firm says why it gives no file.

**Why.** Trying the program on a real Windows laptop showed both. `ffprobe` answers in UTF-8. Python on Windows expected the older code of that computer, stopped in the middle of the name, and the video was refused with a strange message. The button was a plain link. When the program refuses a link, the browser saves nothing and says nothing.

**How it works.** The answer of `ffprobe` is read as UTF-8 on every system. The button first asks for the file, and then either saves it or shows the reason. The page tests also knew only the account name and the parts of one computer. Now they pass on any.

**Word to know: encoding.** The table that turns bytes into letters. Two programs that use different tables read different words.

## 68. An exam that fits the job

**What.** The limits of the exam now look at the length of the repeat and of the shortest step. A step whose mean time is wrong lowers the result. Fewer repeats are allowed, and then the report says how little they prove.

**Why.** One set of numbers for all jobs was unfair both ways. A job with repeats of two minutes could never open the exam, because fifteen of them take longer than 30 minutes. And a job with steps of one second could pass with edges that are half a second off.

**How it works.** `allowed` and `decide` in `exam.py` hold the rules. Five repeats for tuning are few, and one odd repeat could pick the method. So the learning repeats help: they are cut into three parts, and each method learns without one part and is asked for it. The model that was tested is kept, and the sheet says whether it made the times or was trained again. The report also says when the labels of the exam were made, because the program cannot see whether somebody helped.

**Limits.** A person can still change the numbers. The study writes down who did it and when.

**Word to know: cross-validation.** Each part of the data takes a turn as the test while the rest teaches.

## 69. Three networks in place of one

**What.** The step model is now three small networks that learn the same labels from different starting numbers. Their mean decides. How far they are apart is part of the doubt.

**Why.** Learning twice moved single edges by up to 0.3 seconds, and the user saw one answer that looked certain.

**How it works.** An edge used to lie on a row of the features, and rows are 0.13 seconds apart. The chances of the rows around it say where in between it lies. A model that sees 68 seconds to each side is blind in a repeat of five minutes, so long repeats get more layers. Pauses that a person marked inside a repeat become a class of their own. On made-up jobs three networks were a little better than one. Real jobs have to show the rest.

**Word to know: ensemble.** Several models that answer together. Their mistakes differ, so the mean is steadier.

## 70. Matching that admits what it does not know

**What.** Matching gives a doubt for each edge, leaves out an optional step that was not done, and lists what is much shorter or longer than usual for a person to check.

**Why.** It moved one example along the video and was silent about everything else. A slow repeat simply vanished.

**How it works.** The edges are also carried over from up to six other examples. Where these disagree, the doubt is large. The usual distance is taken from twenty repeats, so eighty labels cost no more than twenty.

## 71. Pictures for the video model

**What.** `--encoder vitl+fit`, `vitl+areas` and `vitl+384` show the picture in another way: with its true shape, with four areas kept apart, or in the size that the model was trained with. `scripts/views.py` compares them on your own labels.

**Why.** All three may help and all three cost something. A guess is no reason to change what everybody gets, so the usual way stays until somebody has measured it.

**How it works.** Each file of features now names the weights that made it, and features of two kinds are never mixed in one study. The features that `scripts/views.py` makes lie in the folder `views`, and they go when their video is deleted. A graphics card that is too small gets fewer pieces at a time, and the page says how long the work takes on this computer. Apple and Intel chips are used when PyTorch knows them. Nobody has tried those on a real machine yet.

**Word to know: out of memory.** The card cannot hold what it was given. Half as much at a time takes a little longer and works.

## 72. A stopwatch comparison for each step

**What.** `stepclock pilot` prints a table, writes a PDF, compares single steps, and takes a limit that is written down before the readings.

**Why.** A tool can be right for the whole repeat and wrong for each step. And forty cycles in a row are not forty separate proofs when slow ones come together.

**How it works.** The range grows by the same rule as in the standard times when one error resembles the one before. If the limit was changed after an earlier result, the output says so.

## 73. When something goes wrong at a customer

**What.** The program keeps a diary, explains the ten most common errors, and writes a report that a person can send with a question. ffmpeg is stopped when it hangs.

**Why.** The last line of a technical error helps the person who wrote the program. Somebody who wants to time a job needs the cause and the next step.

**How it works.** Our own sentences are kept apart from the names inside them, for the translations. The diary uses that: it writes the sentence with its empty places, so a path or a worker's code cannot get in by accident. A test puts names into a study, breaks things on purpose and looks for the names in the report.

**Word to know: watchdog.** A small part that does nothing but look at the clock. It counts only the time that ffmpeg is waited for, because the video model may think as long as it likes.

## 74. Which study is this?

**What.** A command finds the last study from any folder. The study can lie on another disk, and it can ask for a PIN before two decisions.

**Why.** `stepclock` in the wrong folder made a new empty study without a word. It looked as if all labels were lost.

**How it works.** One small file for each person remembers two addresses. A move copies every file, compares the sizes and only then changes the address. The old folder stays. The PIN is stored as a hash that is slow to compute, so trying all numbers takes long, but it does not lock the files.

## 75. Strict where something begins, patient with what exists

**What.** New step sheets are checked for unknown words, equal names, lengths, names that Windows keeps for itself, and a last step without a sure end.

**Why.** `may_skp` was ignored silently, and an optional step became a required one. The standard time was then wrong without a sign.

**How it works.** The rules sit in `new()`, which the page and the YAML file both use. A sheet that is already in a study is read by the older `parse()`, because a new rule must never lock somebody out of last year's work.

## 76. An installer for a firm

**What.** The first start is a Python program now, not a PowerShell script. A complete package brings Python and all wheels along. The folder can be chosen, a silent installation is written down, and uninstalling asks about the studies.

**Why.** Many firms forbid PowerShell scripts, close the internet or look into the traffic. A buyer there would have seen a red line and nothing else. And videos of workers stayed on a laptop that somebody passed on.

**How it works.** `uv.exe` gets a Python, and that Python runs `first_start.py`. It can be tested on any system with programs that only write down what they were asked. The large package is cut into parts, because GitHub allows 2 GB for one file. GitHub installs it with a proxy that leads nowhere, so a hidden download fails the test.

**Limits.** No real firm network has seen it yet, and there is no paid certificate, so Windows warns.

## 77. Every file has a checksum

**What.** `requirements.lock` holds a checksum for each file of each package. The Docker image, uv and the actions are fixed in the same way, and a release carries a signed record of its origin.

**Why.** A version number says which file you want. It does not say that you got it.

**How it works.** `scripts/lock.py` writes the list with uv. `--no-deps` keeps pip from adding anything that is not on it, and a test follows the needs of every package to see that nothing is missing. PyTorch keeps its files on its own address, so its checksums are written on a computer that may reach it.

**Word to know: supply chain.** Everybody whose work ends up in yours. An attack on one of them is an attack on you.

## 78. Tests that look for what nobody thought of

**What.** Hypothesis makes up step sheets, repeats and broken transfers. axe looks at the page for faults that shut out people with a screen reader. A study with 2,000 repeats has to answer in time. `scripts/mutate.py` puts mistakes into the program and counts how many the tests notice.

**Why.** All tests so far came from faults that somebody had already found.

**How it works.** axe found a table that nobody could move with the keyboard, on its first run. The mutation test changes one sign or number at a time in the modules that make the times. Coverage says that a line ran. Only this says that a wrong line would be seen.

**Word to know: mutation test.** A test of the tests.

## 79. One copy, made right once

**What.** A part of the time, a part of the picture, the clock, half pictures, HDR and odd sizes are settled when a video comes in. The study keeps one copy with all of it done.

**Why.** Slow motion from a phone gave times that were wrong by a factor of eight, with no sign of it. A second worker behind the bench went into the study because nothing could cut the picture.

**How it works.** `ingest/prepare.py` turns the wishes into filters for ffmpeg, in a fixed order. Labels are seconds of the finished copy, so nobody has to calculate back later. What was done stands in the study and on the sheet.

**Limits.** Only some phones write down how fast they really filmed. The page therefore also asks the person.

## 80. Faces between the pictures

**What.** A face stays hidden for half a second before and after it was found. A person then looks at one picture for each second, with the hidden places drawn in.

**Why.** The search looks at single pictures. One miss was enough to show a worker for a moment, and "watch the copy" was only a sentence.

**How it works.** The pictures wait in a queue until the half second after them has been searched. The search uses several threads, reading and writing run beside it.

**Limits.** How many faces are missed is still not measured. `scripts/blur_check.py` prepares it: it takes pictures, lets a person mark the faces without showing what the program found, and counts.

**Word to know: blind.** Whoever marks must not see the answer of the program, or they will agree with it too often.

## 81. Long work that can be stopped

**What.** A new video is in the study at once. Its small copy and its features follow in the background. Everything long has a Stop button, and a waiting video can go first.

**Why.** Adding a long video froze the page for minutes, and a wrong one could only be stopped by closing the program.

**How it works.** One thread works through a queue. Each long loop asks between two pictures or two rounds whether somebody pressed Stop. Finished parts of the features stay, and a stopped learning leaves nothing behind.

## 82. A study that can travel

**What.** One command packs a study, another opens it elsewhere. A second person gets a task and sends back answers. Everything can leave as CSV.

**Why.** Two people should label the exam apart, and that meant sharing one laptop. A firm also asks what happens to its data when it stops using a program.

**How it works.** `share.py` writes a zip file with a list of SHA-256 sums. Opening it checks each name and each sum, and refuses a folder that is not empty. Answers carry the fingerprint of the video and the steps, so labels never land on another film.

**Limits.** There is no server for a team. Two people who work at the same time send files to each other.

## 83. A first look without the large model

**What.** Somebody can try every button within minutes. The model of 5 GB can follow later.

**Why.** Nobody waits for a large download to find out whether a program suits them.

**How it works.** `tiny` stands in, and the page says so until the real model is chosen. Its features carry its name, so they are made again afterwards. The exam is shut meanwhile, because it counts once.

**Limits.** With the small model the guesses are worse. It shows the way of working and nothing about accuracy.

## 84. Counting my own minutes

**What.** The page counts how long a person works on a job.

**Why.** "It saves time" is a claim. Now each study brings its own number.

**How it works.** Every 15 seconds the page asks itself whether somebody pressed a key or moved the mouse in the last minute. The minutes stand beside the length of the counted repeats, because nobody with a stopwatch is faster than the work itself.

**Limits.** Thinking without a key for more than a minute is counted as a break.

## 85. Pages that say no

**What.** The website has a page with known limits and with cases in which a stopwatch is better, and one that looks at other tools.

**Why.** Somebody who buys the wrong tool is lost for good. Somebody who reads an honest page comes back when the job fits.

**How it works.** Other tools are described with what their makers write themselves, with the day and a link. A list says what they can do and Stepclock cannot.

**Limits.** Nobody has used the tools side by side. Pages of others change, so the list has to be read again.

## 86. Pictures that make themselves

**What.** One command takes all pictures of the program, prints the guide as a PDF and writes the example files.

**Why.** Pictures in manuals grow old the day after they were taken. Nobody notices until a reader looks for a button that has moved.

**How it works.** `scripts/site_pictures.py` opens a copy of the made-up study in a real browser and presses the same buttons each time. Tests check that every picture is used, that its size is right, and that the PDF has each part of the guide.

**What it found.** The first picture showed a fault: the report of the exam pushed the page to the side. It scrolls in its own box now.

## 87. Writing down a test before its result

**What.** A page lists twelve things that nobody has shown yet, how each will be tested, and when it counts as passed.

**Why.** Whoever sees the result first finds a reason why it is good enough.

**How it works.** The limits stand there with empty results. Two scripts prepare what a computer can do: a long night with hours of video, and public clips that must give the same numbers on another computer.

## 88. Nepali and Hindi

**What.** The page, the sheets, the PDF, every message and the first page of the website speak Nepali and Hindi too.

**Why.** Stepclock is made in Nepal. The people who are filmed there, and their supervisors, should be able to read what it says about their work.

**How it works.** Two more files in `stepclock/languages`. The tests compare each gap in each of the 1,335 texts with the English one, so no number can get lost. The fonts for the PDF were there already.

**Limits.** A machine wrote both, and the program says so on each page and sheet. Whoever reads them every day will find words that nobody uses in a workshop.

## 89. A film that a script makes, and a second look at the matching

**What.** `scripts/film.py` records the program for a minute and a half with the made-up study, and writes subtitles beside it. The search for repeats is now compared with a slow and plain version of its own rule.

**Why.** A film ages like a picture. And wrong lines put into the matching on purpose were not all noticed by the tests.

**How it works.** The browser is photographed ten times a second, and ffmpeg joins the pictures. For the matching, eight small random recordings go through both versions, and the answers have to be the same. An example with one step taken out is checked row by row.

**Limits.** It shows the drawn video, not real work.

## 90. A folder that belongs to somebody else

**What.** The installer takes a folder for the studies only if it is new, empty, or was a folder of Stepclock before.

**Why.** The first start empties the folder `env` in there, and removing the program deletes `env`, `python`, `cache` and `ffmpeg`. A person who chose a folder with their own work could have lost some of it.

**How it works.** The installer looks into the folder before it goes on, also in a silent installation, which then stops. It leaves a small file, `stepclock-folder.txt`, so that a later installation knows the folder again. The automatic test offers it a folder with a strange `env` and checks that nothing changed.

## 91. One word, two meanings

**What.** The key Shift and the shift at work are two texts now.

**Why.** The Nepali page was opened on a real computer, and its keyboard hint named the shift at work. The German sheets had the opposite mistake: they printed the name of the key where the shift belongs.

**How it works.** Every English text is translated once, so two meanings need two texts. The one for the sheet is called "Work shift". A test compares both in each language.

**Limits.** Other short words may hide the same mistake. Only a native speaker who uses the page will find them.

## 92. Two faults that only the real installer showed

**What.** The first start on Windows no longer waits five minutes for nothing, and a folder with Bengali letters no longer ends the made-up study with an error.

**Why.** The automatic test installs into a folder with letters of another script. The made-up study did all its work there and then failed at its last sentence, which names the folder. The log also showed the wait.

**How it works.** uv runs the first start and keeps its cache locked meanwhile. The first start asked uv to empty that cache, so it waited for itself until uv gave up. Now it deletes the folder on its own. Letters that an output cannot show are written as codes, such as `\u09b8`.

**Limits.** In a file that Windows writes with old letters, such a name is hard to read. It is right in the window and in all files that Stepclock writes.

## 93. Faces and steps that other people marked

**What.** `scripts/blur_public.py` counts how many faces the blur misses in public pictures, and `scripts/public_labels.py` runs the whole test on 17 people who put a wooden box together. The website shows the film and says what a licence costs and what support there is.

**Why.** All numbers so far came from drawn videos and from the person who wrote the program. Boxes and times from strangers cannot be bent to fit.

**How it works.** In 2,686 pictures people had drawn 4,757 faces. The usual search leaves 494 of them visible, the harder one 211. A face cut off by the edge is missed most often. For the wooden box, the people who teach and the people who test are never the same, and the plan stood in EVIDENCE.md before any result.

All 1,335 texts were read once more in the six other languages. About 380 changed. Most had two words for one thing, a few were wrong: two languages sent people to a tab that has another name. The page for the phone is now tested in a browser with the screen of a phone, with a file as an iPhone and an Android phone write it, and with parts of it getting lost on the way.

**Limits.** The languages are still a machine's. The phone in the test is a browser on a computer. Pictures from a photo site are no workshop, and the test with the box has not run yet, because it needs the large video model and a night.

## 94. The complete package refused one of its own files

**What.** The installer for computers without internet gets ready again at the first start.

**Why.** GitHub tries that installer once a week or when somebody asks. The first try since the checksums came in stopped at `proxy-tools`. That package comes only as source, so its wheel is built together with the installer, and the list knew only the checksum of the source.

**How it works.** pip compares the source with the list first. Then `add_built.py` adds the checksum of the new wheel to the list inside the package. The list of the project stays as it is, and a file that somebody swaps later is still refused.

**Limits.** The package for NVIDIA cards is built the same way, but nobody has tried it.

## 95. A second copy on the disk, and a question for the wrong computer

**What.** The installer for computers without internet clears its temporary copies like the other one. And Stepclock asks this computer directly whether it is open already, never through a proxy.

**Why.** After entry 94 the try on GitHub came one step further and found the copies. Before the next try I looked for everything else that could fail without internet. The test closes the internet with a proxy that does not exist, and `urlopen` sends even a question to 127.0.0.1 to a proxy when one is set in the environment. In a firm with a real proxy a second start did not find the first one, and the request carried the key of the page.

**How it works.** `opening.py` has its own way to ask, with an empty list of proxies. A test starts a small proxy and checks that nobody asks it anything.

**Limits.** No firm with a real proxy has tried it.

## 96. The darkened videos filled the disk

**What.** `scripts/public_labels.py` deletes each darkened video as soon as its features are made.

**Why.** The first try with six people left 14 GB behind, because noise cannot be compressed. All 17 people would have needed about 80 GB. Nothing said so, and the disk of the test computer was nearly full.

**How it works.** The darkened video is made from the real one again if another model asks for it. The features, and so the numbers, are the same.

**Limits.** One darkened video still has to fit, so keep 6 GB free.

## 97. A method for long repeats

**What.** A third method, for jobs whose repeats last a minute or more: `steps/long.py`. The exam offers it beside matching and the step model, and the tuning repeats pick one.

**Why.** The first test on real people failed. Five people taught the building of a wooden box, and nine others were timed. Edges were 19.35 s off in the median, and the plain average 15.52 s. Matching had won the choice, and it copies the edges of a single person. The step model had never seen a moment before or after a repeat, and it was trained on all videos centred together, so it also learned clothes and hands.

**How it works.** Each video is centred on itself. Four rows become one. The networks say how likely each step is, and `best_order` finds the best set of whole repeats, where a step loses points for an unusual length. A test compares it with trying every possibility. On people 1 to 8, who do not belong to the test, edges inside a repeat were about 3 s off for a new person, and the plain average 9 s.

**What did not help.** Placing each edge once more by the pictures alone made it slightly worse. How much the usual lengths count hardly matters between 6 and 50, so it is 6.

**What is still worse than the plain average.** The mean time of a step. Over all repeats, 1.6% of the time was booked on the wrong step with one camera and 5.8% with the other, where the plain average has 0.9% and 1.1%. Three of nine steps had a mean more than 10% off with the second camera. The plain average is told when each repeat starts and ends, and the program is not.

**Limits.** All of that is one job in a laboratory. The networks have to have seen some moments without work. Otherwise the start and the end rest on a guess. The first numbers of the people who test were known by then, so their second run is a weaker proof than a first one.

**Also changed.** The darkened videos of the public test are 384 rows high, which is all that a model looks at. With their noise, the full size took up to 8 GB each and filled the disk.

## 98. The first result on people

**What.** The result of the public test with 17 people stands in [EVIDENCE.md](EVIDENCE.md#13-labels-that-other-people-made), on the website and in the readme. The page of known limits says what follows from it.

**Why.** The pages still said that accuracy was only tested on made-up data. That had become wrong, in the good and in the bad sense.

**Result.** In the main test the edges inside a repeat were 2.5 s off in the median, the methods of the first run 22.6 s and the plain average 15.5 s. Four of nine steps had a mean time more than 10% off, and the last one was 50% too short. Such a job would not pass the exam of the program.

**Limits.** It was the second look at the same people. The older video model is not done yet.

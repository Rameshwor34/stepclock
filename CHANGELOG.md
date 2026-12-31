# Changelog

What changed for someone who uses Stepclock. The [build log](docs/BUILD_LOG.md) explains why.

## 0.2.0, not released yet

### New
- **Every decision has a name and a date.** An approval is kept with its day, its numbers and its sheet, also after a later correction ends it. The study also records who accepted, removed or changed a repeat.
- Studies of older versions are copied and brought to the new layout when they open. A study of a newer version is refused with a clear sentence.
- **Results** on the page. It compares two studies and says how sure the change is, draws work that runs at the same time, balances a line, and keeps the name, logo and form of your firm.
- Times from a stopwatch can be brought in and stand beside the ones from video.
- Rating and allowance know more: each video can be rated apart, the allowance can be shown in its parts, walking and waiting have their own kinds, work that comes once in many pieces is added, and pieces can be metres or any number above 0.
- You choose how sure the ranges are, how exact the mean has to be, and whether the mean, the median or a trimmed mean counts. Times can also be shown in minutes, hundredths of a minute or TMU.
- The sheets name what a careful reader would ask: all repeats from one day, a person who is new to the job, work that got slower, and times that lie far from the rest.
- Pauses inside a repeat can be marked, and the first pieces after a change are listed apart.
- Shift, tool, light, batch and experience can be noted for each video.
- The Excel file has more columns, charts, a combination table, notes on every heading, and results that show without Excel. Its approval line turns into a warning when somebody changes a blue cell.
- The PDF shows every repeat with a curve for each step, pictures of the end cues if you want them, your logo, and Letter paper where it is usual. **Look at the sheet** shows it before you approve.
- A mark on every sheet leads back to the exact state of the study: `stepclock find`.
- A second person can sign that they checked a sheet.
- Times as CSV and JSON for other programs, a sheet for screen readers, and your own Excel form filled in. See [docs/FILES.md](docs/FILES.md).
- A line can have mixed stations, a takt from the demand, faults and rejects, steps tried at other stations, a saved and approved version, and a PDF.
- Letters that the fonts of Stepclock lack come from the fonts of the computer.
- First steps with a made-up video, a Help window, and a filter for long lists.
- **This video** on the page: correct what was typed, or delete one video with everything that came from it. The page says at the top which videos have to be deleted soon. `stepclock retention --days` sets another limit than 30 days, and `stepclock about C-001` prints everything held under a consent number.
- The page asks first when a video was not blurred, when a worker code looks like a name, when the picture is small or slow, and when a step lasts less than a tenth of a second.
- **Bringing a video in** knows much more. Keep only a part of the time, or pull a rectangle around the workplace. Slow motion, HDR, odd sizes and the half pictures of old cameras are put right. A camera with a wrong clock can be corrected, and files that a camera cut into parts can be joined. It also takes .webm, .mts, .3gp, .wmv and ten other kinds.
- **Record with a webcam** on the page, or from a camera in your network with `stepclock record`. Only pictures, no sound.
- **Look through it** shows a blurred copy one second at a time with the hidden places, lists what else could give somebody away, and keeps who looked and when. A copy that nobody looked through asks before it is added.
- A face that was found stays hidden for half a second before and after, so it no longer shows for a moment when the search misses it. **Search harder** finds more in dark pictures. Older copies are named under This computer.
- The kind of ground for filming and its day can be kept for each video and stand on the sheet, with the picture rate, what was done to the recording, and the version of ffmpeg.
- A second camera of the same workplace can run beside the first while you label.
- A new video is in the study at once, and its small copy is made in the background. Blurring, features and learning have a **Stop** button, and a waiting video can go first.
- The small copies have 720 lines when the disk has room.
- New pages: [Filming so that the times are right](docs/FILMING.md), and [a form for the impact assessment](docs/IMPACT.md).
- Holes in a recording are found and shown, and no repeat across one counts.
- A bar to move through the video, a line with all its repeats, zoom, full screen, and speeds up to 16. Arrow keys move by one picture of that very video.
- Edges of accepted repeats can be corrected on the page or pulled on the strip, with their earlier values beside them. A missed step can be added, two halves can be joined, and Backspace opens the repeat that was saved last.
- The exam fits the job: a short step needs exact edges, long repeats may use more labelled video, and a step whose mean time is more than 10% off lowers the result. The results are called passed, not yet and not suitable. Its table has a sixth row.
- Fewer repeats can be asked for when the work comes a few times a day. The report says what that costs.
- The report of the exam says when and in how many sittings its labels were made, and warns when its file was changed. `stepclock exam` asks for the name of the job first.
- The sheet says whether the model that was tested made the times, or one that was trained again.
- Marked pauses inside a repeat are learned. The question "Was it skipped?" also comes for the first and the last step, and `stepclock skips` shows how often it was right.
- Matching says how sure each edge is, leaves out optional steps that were not done, and lists what is much shorter or longer than usual.
- A model is used again while the labels stay the same. After ten corrections the page offers to learn again.
- The page says how long the features take on this computer. Too little graphics memory no longer stops them. Apple and Intel chips are used if PyTorch supports them; nobody has tried those yet.
- `stepclock pilot` compares single steps, prints a table and writes a PDF. The limit can be set before the readings.
- **Next likely start** jumps to where a repeat may begin. It stays off for videos with exam labels.
- After a sample of 20 was checked, the other guesses of a video can be accepted together. The sheet says so.
- Better words for the same steps keep all labels. Jobs can be copied and taken off the list.
- Several videos at once, by choosing or dropping them, with a bar for copying and for blurring.
- The page remembers the video, the moment and an unfinished repeat.
- Each start opens the page with its own key. Other programs and other accounts on the computer cannot open your study any more. Use the address that `stepclock app` prints, or let it open the page.
- With two or more people filmed, each time also gets a range for any worker, judged by how far the people differ. With two people it is very wide, because two say little about a third.
- **Learn** says when a video seems to show another job and adds nothing there. A single guess that does not look like your repeats is marked for review.
- The page shows the fingerprint of the certificate, so you can check that the phone talks to your laptop.
- The page counts what the first exam still needs and keeps the exam locked until then. `stepclock ready` prints the same list.
- The exam report says how wrong the mean time of each step is, and warns when one is more than 10% off.
- `stepclock split` also takes 23 to 28 factories, and `stepclock benchmark --part calibrate` finds error ranges that hold in new factories.
- The benchmark shows labelled means: what you would get by averaging your own labels, without any video.
- Choose a video on the page. The program copies it, blurs faces and shows you the copy before you add it.
- On Windows, `Stepclock.cmd` starts the program with a double click, in a window of its own. Closing it stops the program, and it asks first while something runs. Elsewhere, `stepclock app --open` shows the page in the browser.
- **This computer** on the page lists what is still missing, such as the weights.
- `stepclock slim` makes the 5 GB weights file about 0.6 GB. `stepclock detector` gets the face detector and checks it.
- A phone on the same Wi-Fi can send a video to the laptop, after you allow it. It goes on by itself when the connection drops.
- Downloads of clips, the face detector and the model go on where the connection broke. The page can get the model with one click.
- An installer for Windows that needs no administrator. It is built and tried on GitHub, and not offered for download yet.
- Two people can label the exam of the factory study. The average counts as the truth, and the page shows each of them where to look again.
- `stepclock benchmark --part exam` runs the five tests of the paper in their fixed order and stops at the first failure.
- Each standard time comes with a range, on the page, in Excel and in the PDF. It holds the spread between the repeats and the constant error that the program made in the exam. Where no exam tested the program, it says "not tested".
- A new Excel sheet shows how far the program was off in each repeat of the exam.
- The exam report says how well the error of each step is known, and names repeats that were found in a pause nobody labelled.
- `stepclock blur-again`, and a button under **This computer**, find copies that an older version blurred and blur them again. All labels stay.
- The window appears at once and says what the program is loading. On the first start, the page opens the list of what is missing, and downloads show a bar.
- `stepclock paper` makes every table and figure of the planned paper from the saved results of the factory study.
- The ready list names exam clips that show the same footage as a clip for learning.
- Closing the program no longer stops the features for good. The next start goes on with them.
- Each start of the page keeps a copy of your labels in `labels/backup`, the ten newest. `stepclock forget` reaches them too.
- **Rating and allowance** on the page: a rating and an allowance for each step, steps that a machine paces, how often an optional step happens, pieces per repeat, and what adds value. The sheets show who entered them, standard minutes per piece and pieces per hour.
- `stepclock line` compares several jobs as the stations of one line against the takt, with a chart in Excel.
- `--encoder vitl2` uses V-JEPA 2, a video model with clear terms.
- `stepclock parts` lists every package and model inside with its licence, and what is open before a sale.
- [Before you film people at work](docs/WORKERS.md), with a notice for workers.
- `stepclock cover` hides a face that the blur missed: you name the seconds and the area. All labels and times stay.
- **Change steps** saves a new version of a step sheet.
- A website with a playable demo and a guide.
- The page, the Excel sheets, the PDF and all messages in German, Spanish, Turkish and Bengali. A machine translated them, and the program says so until a native speaker has checked them.
- Step names in Bengali, Nepali or Hindi print correctly in the PDF.
- **This computer** shows how much space the study uses and what an hour of video needs, gets ffmpeg with one click, copies the study to another folder, looks for a newer version when you ask, and saves a report without names for a question.
- A PIN can be asked before a time is approved and before the exam opens.
- On Windows, the program warns when the disk with the study is not encrypted.
- Ten common errors come with their cause and what to do next. `data/logs/diary.txt` keeps what happened, without names or paths.
- `stepclock list` shows jobs, videos and runs. `--json` gives the lists to other programs, `--version` says which build it is, and `--in de` answers in another language.
- An installer that needs no PowerShell, takes the proxy and the certificates of Windows, lets you choose the folder, and can run silently. A second one brings everything along for computers without internet. See [docs/WINDOWS.md](docs/WINDOWS.md#in-a-firm).
- Uninstalling asks whether the studies should go too.
- Every package is checked against a checksum before it is installed. A release comes with checksums, the list of parts and a signed record of its origin.
- One command installs Stepclock on a Mac or on Linux.

### Changed
- Stepclock runs with Python 3.12, 3.13 and 3.14, and says so if another one tries.
- A step sheet with an unknown word such as `may_skp` is refused, with the word it may have meant. So are two steps with the same name, names that Windows keeps for itself, very long names, and an optional last step. Sheets that are saved already stay as they are.
- A command that is started in another folder uses the last study and says so. It no longer begins an empty one.
- `stepclock --help` lists the commands in three groups, and each shows only the options that change something.
- Days are written with the month as a word, in the language of the sheet.
- Learning asks which videos show the job and leaves the others alone.
- The doubt of an edge shows as low, middle or high. The number behind it was two to four times too small on made-up jobs.
- `stepclock sheet` does not replace a file without `--force`.
- Labels of an opened exam cannot be moved or marked odd any more.
- Nobody can approve a sheet before someone has entered the rating and the allowance.

### Repaired
- Initials such as `=1+1` could become a formula in the Excel file of a line. All typed text is now kept as text, also when it begins with `+`, `-` or `@`.
- ffmpeg could wait for ever on a damaged file, and an error did not say which file or why.
- Tables that are wider than the screen can be moved with the keyboard.
- Downloads work behind a firewall that looks into the traffic, if Windows trusts its certificate.
- "1 repeats" is now "1 repeat", also in German and Spanish.
- Parts of features that no video needs any more are deleted at the start, and a study is closed properly, so that Windows can move its files.
- A video whose name has letters such as বাক্স could not be brought in on Windows.
- The button for your own Excel form says why it gives no file.
- The range of a step that is sometimes much slower was too narrow. It also compared the last repeat of one video with the first of the next.
- Two labellings by hand that differ in one direction now widen the range.
- Learning could wait for ever on Windows when another program had started Stepclock.
- Blurring could wait for ever when ffmpeg came from Chocolatey.
- The installer left out the package for Stepclock's own window, so the browser opened instead.
- Faces of more than about 700 pixels, as in a close 4K video, could stay unblurred. **Blur such videos again and check them.**
- An optional step was added to the standard time as if it happened in every repeat. It now counts for its share.
- Blurring uses the separate ffmpeg program only. The package `av`, which brought a video encoder under the GPL along, is gone.
- The review table shows the standard time and its range first. On a small laptop they were outside the picture.
- Stepclock has a licence: PolyForm Noncommercial 1.0.0. Noncommercial use is free, companies need a paid licence.
- **Repeats needed** was too low when only a few repeats were timed. With 3 repeats it was too low 63 times in 100, and is now 19 times.
- The 95% range over factories held the truth only about 83 times in 100 with 5 factories. It now does so about 95 times.
- Another web page in the same browser could have opened the one-time exam. Such requests are refused.
- A second person could see the first person's times for a moment before the second labelling.
- The Excel sheet gave one expected error for all steps, taken from the worst edge. A step has two edges, so its error could be twice as large. Each step now has its own.
- Labels of an opened exam can no longer be deleted.
- The page tests left their server running on Windows and failed.
- In a video whose sound starts before its picture, labels were shifted against what the program saw, by up to half a second in our test.
- A video that was only half copied, or has a hole, was timed as if it were whole. It is refused now.
- A second click could save a repeat twice, and an edge could lie outside the video. Both are refused.
- New labels could take over the numbers of deleted ones, and then a new exam counted as opened.
- The exam's pictures, though not its labels, had a small influence on what the methods learned.
- An exam edge that was moved after a model ran is now marked, like a label that was made then.
- Your own noise is measured on your first answers. Moving the second labels onto the first ones no longer makes you look steady.
- A crash during the exam no longer uses it up, as long as no result was shown.
- Two orders to learn at the same time mixed their guesses. The second is refused.
- A job with one step is timed by matching. The step model took all its repeats for a single one.
- `stepclock forget` left contact sheets and models behind that came from the deleted videos.
- A mistake in a step sheet gets a plain answer.

- The phone receiver stayed on for ever when an upload broke off. It turns itself off after 30 minutes now, and the same video can be sent again after a minute.
- Without blurring, a video kept its sound, place and title. All of that is left out now.
- With some versions of ffmpeg, a damaged video could be blurred down to its first pictures without an error. It is refused now.
- Space and Enter press the button that has the focus. In Review, Enter on any button accepted the repeat before. No key works behind an open window any more.
- A sheet without a normal repeat could be approved. Untouched placeholders counted as a rating. An odd repeat with missing steps could be made a normal one.
- Large studies are much faster. 2,000 repeats took 44 seconds to add up.

### Different results
- `stepclock learn` and the button on the page now use the method that the exam tested. Before, they always used the step model.
- `stepclock benchmark --part calibrate` now needs `--method`, so that the method is fixed before the exam. The exam of the paper study needs the labels of two people.
- The program also learns from longer pauses between two labelled repeats, so the end of the last step can move.
- `stepclock pilot` asks for proof that the program and the stopwatch agree within 5%, with 40 timed cycles in place of 20. Before, a tool that was 5% wrong passed half the time.
- With the small weights file, features made on a processor can differ in the last digits. On a graphics card they stay the same.
- The range of a standard time gets wider when slow repeats come in runs. Repeats that do not influence each other widen it by about 7%.
- Ranges over factories are wider than in 0.1.0, about 1.6 times with 5 factories. For errors, the table shows the typical job and not the plain mean.

## 0.1.0, 22 December 2026

The first public version: video to features, labelling page, step model and matching, one-time exam, Excel and PDF sheets, Windows setup and a Docker demo.

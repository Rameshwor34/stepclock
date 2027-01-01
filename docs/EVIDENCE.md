# What still has to be proven, and how

Nothing here has been shown yet on real work. This page says how each proof goes, before anybody knows the result. The result is written into the last column, good or bad. No limit is changed afterwards.

| Nr | Question | Who does it | It holds when | Result |
|---|---|---|---|---|
| 1 | Does it time a real job? | One person labels 35 repeats of a public clip and opens the exam once | The exam says "passed" by the [limits](ROADMAP.md#the-limits-of-the-test) | open |
| 2 | Do the times agree with a stopwatch? | A person with a stopwatch beside the camera, 40 cycles in one workshop | `stepclock pilot` proves a difference below 5% | open |
| 3 | Can somebody use it who did not build it? | Three people, one after the other | Each one gets to a sheet without help, or each stop is written down | open |
| 4 | How long does a study take? | The first two people of number 3 | Minutes are counted by the page and beside them with a stopwatch study of the same job | open |
| 5 | How far apart are two people? | A second person labels 20 repeats | Median difference of an edge at most 0.3 s | open |
| 6 | Does the phone page work? | One Android phone and one iPhone | A video of three minutes arrives whole on both | open |
| 7 | Does the installer work with an NVIDIA card? | A fresh account on a laptop with such a card | The program starts and names the card, with no command typed | open |
| 8 | What does the older video model cost? | The laptop, on the labels of number 1 | No limit. Both numbers are written down | open |
| 9 | Does a fixed camera work as well? | A phone on a stand over a table, 35 repeats of your own work | The exam says "passed" | open |
| 10 | What do light and gloves do? | The same table work, ten repeats for each condition | No limit. The error of each condition is written down | open |
| 11 | Does it get through a long shift? | The laptop at night, three hours of video | It finishes, and memory at the end is at most a tenth above the first hour | open |
| 12 | How many faces does the blur miss? | One person marks faces in 300 pictures without seeing what the program found | No limit. The share with its range is written down | open for a workshop. On public pictures [10%, or 4% with a harder search](#12-the-blur) |
| 13 | Does it time people it has never seen, by labels of others? | The laptop at night, on a public data set with 17 people | In the main test an edge is less far off than with the plain average. All other numbers are written down | [reached in the second run, not in the first](#13-labels-that-other-people-made). Step times are not good enough yet |

`python scripts/public_check.py` fetches three public clips, runs everything on them and compares with saved numbers. That shows that another computer gets the same, not that the times are right.

## 1. The first exam

[The first test, in simple words](FIRST_TEST.md) has every step. About three and a half hours of labelling, on two days.

## 2. The stopwatch

[The pilot checklist](PILOT.md) has every step. Half a day in a workshop, a phone and a stand. Give the [notice](WORKERS.md#a-notice-you-can-adapt) some days before.

## 3 and 4. Three people who did not build it

Say this, and nothing more: "Please time this job with this program. Say aloud what you think. I may not help you." Give them the address of the website and a video that is blurred already.

Write a line each time they stop for more than ten seconds, go back, or ask something:

| Minute | Where on the page | What they said or did | How they went on |
|---|---|---|---|
| | | | |

Stop after 90 minutes. Then ask three questions: What was hardest? What did you expect that did not happen? Would you trust the number, and why? The page shows the counted minutes in Review. Change nothing between the three people, or their stops cannot be compared.

## 5. Two people

Press **Task for a second person** under **Results** and send the file to them. They open it on their computer, choose **second labelling** and the split **exam**, and label 20 repeats. They send back **My answers**. Do not talk about the edges before both are done.

## 6. Two phones

Open **Add a video → Send a video from a phone**. On each phone: scan the code, compare the fingerprint, go on past the warning, send a clip of three minutes, and let the screen go dark halfway. Write down the phone, its system, the browser, the words of the warning, and whether the clip arrived whole.

## 7. The installer

Make a new account in Windows, sign in, start the installer there and press **Next** until the program opens. Write down each window, how long each part took, and what **This computer** says about the graphics card.

## 8. The older video model

After number 1, on the same laptop:

```
stepclock weights --encoder vitl2
python scripts/views.py your_job --data data vitl vitl2
```

It reads the labels for learning and tuning only and never touches the exam.

## 9 and 10. Your own table work

Take a job of about 20 seconds that you can do for an hour, such as putting ten screws, a nut and a label into a bag. Phone on a stand, sideways, both hands in the picture. Film 45 repeats in good light for number 9. Then film ten repeats for each of these, without moving the camera: one lamp only, a window behind the hands, thin gloves the colour of your skin, dark work gloves, one hand often hidden by a box, a second person who walks by. Enter the condition under **Light** or **Remark** of the video. `stepclock compare` puts the times of two conditions side by side.

## 11. A long night

```
python scripts/long_night.py D:\clips --hours 3
```

Give it a folder with videos, and it goes through them again and again. It writes time, memory and free disk for each video into a table.

## 12. The blur

`scripts/blur_check.py` takes the pictures, makes a page to mark them on, and counts. That is the number for your workshop, and nobody has it yet.

`scripts/blur_public.py` counts on pictures in which other people drew a box around each face: 2,686 pictures and 4,757 faces from the validation part of [Open Images](https://storage.googleapis.com/openimages/web/index.html). Measured on 31 December 2026 with version 3 of the blur. With the usual search:

| Faces | Marked | Still visible | Share | Between |
|---|---|---|---|---|
| all | 4757 | 494 | 10.4% | 9.5 to 11.3% |
| in full view | 2943 | 224 | 7.6% | 6.7 to 8.6% |
| partly behind something | 1566 | 189 | 12.1% | 10.5 to 13.8% |
| cut off by the edge | 248 | 81 | 32.7% | 27.1 to 38.7% |
| face below 5% of the picture's height | 448 | 123 | 27.5% | 23.5 to 31.8% |
| face 5 to 10% | 956 | 136 | 14.2% | 12.2 to 16.6% |
| face 10 to 20% | 1321 | 82 | 6.2% | 5.0 to 7.6% |
| face 20 to 40% | 1258 | 73 | 5.8% | 4.6 to 7.2% |
| face larger than 40% | 774 | 80 | 10.3% | 8.4 to 12.7% |

With **Search harder**:

| Faces | Marked | Still visible | Share | Between |
|---|---|---|---|---|
| all | 4757 | 211 | 4.4% | 3.9 to 5.1% |
| in full view | 2943 | 97 | 3.3% | 2.7 to 4.0% |
| partly behind something | 1566 | 79 | 5.0% | 4.1 to 6.2% |
| cut off by the edge | 248 | 35 | 14.1% | 10.3 to 19.0% |
| face below 5% of the picture's height | 448 | 57 | 12.7% | 10.0 to 16.1% |
| face 5 to 10% | 956 | 66 | 6.9% | 5.5 to 8.7% |
| face 10 to 20% | 1321 | 34 | 2.6% | 1.8 to 3.6% |
| face 20 to 40% | 1258 | 29 | 2.3% | 1.6 to 3.3% |
| face larger than 40% | 774 | 25 | 3.2% | 2.2 to 4.7% |

These are single pictures from a photo site. None shows a factory. In a video the program also hides a face for half a second before and after it was found, which single pictures cannot show. The people who drew the boxes made mistakes too.

## 13. Labels that other people made

```
python scripts/public_labels.py night
```

It fetches videos of [17 people who put a wooden box together](https://zenodo.org/records/4047982) in nine steps, with gloves and without, before two fixed cameras. The makers of the data set wrote down when each step starts and ends. That is about 14 GB and 13 hours of video, so it takes a night or more. The videos never become part of a study.

This plan was written before anybody saw a result:

- By their number in the data set, people 1 to 5 teach the program, 6 to 8 choose the method, and all others test it. Nobody is in two groups.
- A step ends where the data set says so. The gap before a step belongs to that step.
- A repeat with a missing step or steps in another order is left out, and its name is printed.
- The main test uses the first camera with and without gloves. Four more tests follow: the other camera, learned on one camera and tested on the other, learned without gloves and tested with them, and learned in good light and tested in pictures that were made darker.
- `docs/public-labels.json` keeps every number, good or bad, for each video model.

**What happened after the first look.** The first run, with matching and the step model, did not reach the limit: in the main test the edges were 19.35 s off in the median and the plain average 15.52 s. The program then got a method for long repeats. It was made and tuned on people 1 to 8 only, each time on people that it had not learned from. This was written down before the people who test were asked again. Their numbers from the first run were known by then, so the second run is a weaker proof than a first one. `public-labels.json` keeps both: `first_methods` is what the first run would choose. In the second run the darkened videos are made smaller, because the large ones filled the disk.

**Result with the default video model.** Seconds are the median error of the edges inside a repeat, so both methods are compared on the same edges. (The 19.35 s above also counts the start and the end. Inside a repeat it was 22.6 s.) The plain average is told when each repeat starts and ends.

| Test | Found, first methods | Found, now | First methods | Now | Plain average | Steps with a mean more than 10% off, now |
|---|---|---|---|---|---|---|
| The main test | 16 of 17, 7 false | 16 of 17, none false | 22.6 s | 2.5 s | 15.5 s | 4 of 9 |
| The other camera | 10 of 18, 3 false | 18 of 18, none false | 20.3 s | 3.5 s | 13.9 s | 5 of 9 |
| Learned on one camera, tested on the other | 0 of 18 | 4 of 18, none false | – | 2.7 s | 15.9 s | 6 of 9 |
| Learned without gloves, tested with them | 6 of 8, 7 false | the same | 22.4 s | 22.4 s | 10.2 s | 8 of 9 |
| Tested in darkened pictures | 6 of 17, none false | 16 of 17, none false | 14.3 s | 2.9 s | 15.5 s | 5 of 9 |

- The limit was reached in the main test. That does not make the step times usable: the last three steps were 24%, 43% and 50% too short on average, and the time of a whole repeat was 70 s off in the median. Most edges are close, but the worst tenth are 56 s off or more.
- Why is not known. With people 1 to 5 teaching, the last steps of people 6 to 8 came out about right. Nobody looked at the videos or the single edges of the people who test, because a method that was mended on them could not be tested on them again. A further change needs other people for its test.
- With gloves only three repeats taught the program. The method for long repeats needs four, so matching was used.

It cannot replace number 1. Each person builds the box once or twice and takes minutes, not seconds, and it happened in a laboratory.

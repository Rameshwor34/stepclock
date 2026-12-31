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
| 12 | How many faces does the blur miss? | One person marks faces in 300 pictures without seeing what the program found | No limit. The share with its range is written down | open |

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

`scripts/blur_check.py` takes the pictures, makes a page to mark them on, and counts.

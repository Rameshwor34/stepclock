# Whole-factory evaluation

Use a dedicated study folder for this experiment. Register videos with stable factory codes. Keep workers, workstations and cameras in their own factories. Check identities before assigning codes. The program partitions by factory code and cannot recognize a person or detect a renamed site.

There are two plans. The number of factories decides which one you get.

| Factories | Groups | For |
|---|---|---|
| 18 | 10 learn, 3 tune, 5 exam | The first plan. The learning factories train layers that all jobs share |
| 23 to 28 | 3 tune, 10 calibrate, the rest exam | The paper study. The calibration factories set how wide the error ranges must be |

1. Choose the factories. Run `stepclock split` followed by their codes separated by spaces. The order makes no difference. The program sorts by the SHA-256 of a fixed prefix and the code, then cuts the list. It refuses to replace a file.
2. Review and commit `splits/factories.json` before training. Use anonymous codes. No real split ships with this repository.
3. For each learning factory, add features and approved learn/work labels. For every other factory, supply exactly ten normal hand-labelled learn repeats in one video and independent hand labels in one video: marked **tune** for tuning and calibration, marked **exam** for the exam. In the paper study two people label the exam, one as first and one as second labelling, each with their own initials. When using the same video, put evaluation after learning. Different videos can compare a new worker or camera. Use distinct job codes for separate comparisons. Include odd repeats with reasons.
4. Run `stepclock benchmark --part tune` with the same encoder used for features. Freeze settings, commit and tag the code before blind exam labelling. Keep the database.
5. In the paper study, run `stepclock benchmark --part calibrate --method "step model"`, with the method that did best on the tuning factories. The exam tests only that one. In each calibration factory it finds the smallest range that has 90% of the found edges inside, and keeps the largest of the ten. For the step model the range is a multiplier of its doubt. Matching gives no doubt, so it gets one width in seconds.
6. Run `stepclock benchmark --part exam` once. In the paper study it refuses to start without a calibration from the same commit, encoder, rounds and split. It records the opening before prediction, even if evaluation later fails. An ordinary job exam and a factory exam cannot reuse the same exam labels. Do not run Learn on held-out jobs before labelling.
7. In the paper study the exam refuses to open while the two people still have to look again. The page lists those places under **Look again**: more than 0.5 seconds apart, or seen by only one of them. After both looked, the average counts. If their first answers differ by more than 0.3 seconds in the median, make the end cues clearer with **Change steps**, and both label again. If that does not help either, the job leaves the study and the report says so.
8. The exam then runs five tests and stops at the first failure: with 10 labels, less than 5% of the time on the wrong step. With 10 labels, inner edges closer than the plain average. Then the first question again with 5, 3 and 1 labels. Each uses a one-sided 95% t limit over whole factories. The first question also asks for at least 90% of all repeats found, no job under 50%, and at most 5 false ones for every 100 real ones. A job with an error of exactly zero counts as 0.01%. With fewer than 10 exam factories, the report shows the numbers and makes no claim.
9. Inspect the printed table and local JSON in `data/runs`. The first number is the time booked on the wrong step. The report also includes per-job errors, edge bias, missed and invented steps per 100 repeats, F1 at three overlap thresholds, exclusions, camera direction, worker changes, repeat labelling differences, and in how many factories the ranges hold. The table shows the typical job (geometric mean) with a 95% t interval over whole factories. One factory gives no interval. If any job has an error of exactly zero, it shows the plain mean instead. Unmeasurable job errors make the corresponding aggregate unavailable.

Two opponents need care. **Labelled means** never look at the video: they are the mean step times of the labelled repeats. Whoever labels ten repeats has those already, so the program has to beat them. The **plain average** is told where each repeat starts and ends, so it cannot show that anything was found.

The commands check the current local database and Git checkout. Keep the original split, labels, settings and frozen revision together. A fresh database cannot know about exams in another database.

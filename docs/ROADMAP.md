# Roadmap

Each phase ends in something that can be shown, and has a limit that decides whether to go on.

| Phase | Goal | State |
|---|---|---|
| 0. Get ready | The laptop turns video into features. Three candidate jobs | Trained ViT-L extraction checked on public footage. Three suitable jobs still need verification |
| 1. The test | 10 labelled repeats, 20 unseen ones, one worker: pass or stop | Code ready and rehearsed on made-up clips. Labels are open |
| 2. A real tool | An engineer goes from video to Excel sheet without help | Page, API and sheet work on made-up data. PDF and pre-import face blur are built. Field checks and a first user are open |
| 3. New jobs, few labels | The error with 1, 3, 5 and 10 labels on five jobs | Seven methods compared on five synthetic jobs. Real jobs and label selection remain open |
| 4. New workers and factories | 25 factories for the paper, an exam opened once | Fixed splits for 18 or for 23 to 28 factories, labels by two people, five ordered tests and factory intervals exercised on synthetic data. Real splits remain open |
| 5. Fixed camera, first pilot | One real study in one workshop | Skip questions in Review. Camera tests and pilot remain open |
| 6. Public release | Code, labels, score table | Compose demo and score command built. Public labels and field results remain open |

## The limits of the test

The worst row decides.

| On 20 unseen repeats | Pass | One more weekend | Stop |
|---|---|---|---|
| Repeats found | 18 or more, at most 1 false | 16 or 17 | 15 or fewer |
| Error in the time of one repeat | 5% or less | 5 to 8% | over 8% |
| Step edge, median error | 0.5 s or less | 0.5 to 0.8 s | over 0.8 s |
| Against the plain average | a quarter better | better | no better |
| Video that had to be labelled | 30 min or less | 30 to 45 min | more |

If two labellings by the same person differ by more than 0.3 seconds in the median, the steps are defined badly. Then fix the step sheet, not the model.

The plain average is told where every exam repeat starts and ends. The other methods have to find that. So this row is stricter than it looks.

The report also shows the error in the mean time of each step. The five rows cannot see a step that is always too long while its neighbour is too short, so a warning comes first when a step is more than 10% off.

## The first test, day by day

[The first test, in simple words](FIRST_TEST.md) says who does what.

1. Pick the job. Watch 20 repeats. Write the step sheet, label 3 repeats, then improve the sheet and raise its version.
2. Label 10 repeats to learn from and 5 to tune with.
3. Label 20 exam repeats from a later part of the shift, **before any model has run on this job**.
4. A day later, label 10 of them again with "second labelling" chosen. Then open the exam. `stepclock ready` says what is missing.

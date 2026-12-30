# The pause between two repeats

A person labels the repeats. Nobody says what happens in the pause between them. Before the step model learns, the program has to decide: is a pause background, or is it unknown?

- If it is **unknown**, the model never sees what follows the last step. It then lets that step run on into the pause.
- If it is **background**, a repeat that nobody labelled may hide in it. The model then learns to overlook such repeats.

## Four rules

| Rule | A pause is background |
|---|---|
| `half` | up to half of the usual repeat. This was the rule until December 2026 |
| `shortest` | when it is shorter than the shortest labelled repeat |
| `all` | always |
| `near` | only in the second beside each repeat. The rest stays unknown |

`near` uses just what the label says for sure: the repeat ended here, so the moment after it is not the last step.

## On made-up jobs

Six made-up jobs for each row, two trainings for each job and rule, 10 labelled repeats, 12 repeats to score. The numbers are how far the end of the last step is off, in seconds. Run it again with `python scripts/pause_rules.py --seeds 2`. That takes about 20 minutes on four processor cores.

| Made-up jobs with | `half` | `shortest` | `all` | `near` |
|---|---|---|---|---|
| Short pauses, 0.3 of a repeat | 0.16 | 0.15 | 0.15 | 0.14 |
| Pauses of about 0.7 of a repeat | 2.90 | 0.18 | 0.13 | 0.11 |
| Pauses of about 1.5 repeats | 8.15 | 5.67 | 0.14 | 0.11 |
| A pause that looks like the last step | 3.67 | 0.36 | 0.24 | 0.25 |
| One labelled repeat that is very short | 2.55 | 1.16 | 0.12 | 0.11 |
| Quick repeats that nobody labelled | 0.25 | 0.19 | 0.19 | 0.17 |

**What this shows.** `half` breaks as soon as pauses get longer than half a repeat. `shortest` repairs that, and breaks at the next limit: with pauses longer than a repeat it missed 51 of 100 repeats, and a single short label moves its limit for the whole job. `all` and `near` have no such limit.

**What it does not show.** The pauses here are clean: the person stands still, or nearly. In a real workshop someone fetches a box or talks. The danger of `all`, hidden repeats, did little harm with two of them and may do more with many. So `near` is the candidate, and nothing is decided.

The error in the time of a whole repeat never rose clearly in these jobs. The largest rise was 0.08 points, between 0.10 lower and 0.26 higher. The same training with another starting number moves it by 0.1 to 0.2 points, and by 1 point where most repeats are missed.

## On two real clips

On clips 10 and 11 of worker 2, `shortest` brought the end of the last step from 0.95 and 0.92 seconds late to 0.23 and 0.07. The error in the time of a repeat went from 1.8% to 2.2% and 2.3%. This is a lead and no proof: an AI read the labels, the same two clips showed the fault and tested the repair, and each number comes from one training.

## The test that can decide

It uses learning and tuning labels only. **Exam labels are never read**, and `scripts/pause_rules.py` does not even ask for them. A rule that was chosen on the exam would make the exam worthless.

**First, for free: is the rise luck?** Train each rule 5 times on clips 10 and 11, with other starting numbers. If the rise is smaller than what the starting number does alone, it says nothing. This can only calm us or warn us. It decides nothing, because those clips are used up.

**Then the real one.** Written down before the first label:

1. **Jobs.** One job from each of the 7 other workers of the public clips. Worker 2 is left out, because the first exam uses that job.
2. **Labels.** A person labels 10 repeats for learning and 10 later ones for tuning in each job. No labels from a program.
3. **Training.** Rules `half`, `shortest` and `near`, 5 trainings each. The 5 are averaged first, so each job counts once.
4. **Main question.** Is the end of the last step closer than with `half`? The whole 95% range of the difference over the jobs has to be below zero.
5. **Guard.** The error in the time of a repeat may not get worse by more than 0.5 points. The whole 95% range has to stay below that.
6. **Choice.** A rule that fails one of the two is out. If both pass, take `near`, because one odd label cannot move its limit. If none passes, keep what is there and say so.

```
python scripts/pause_rules.py --jobs job_1 job_2 job_3 job_4 job_5 job_6 job_7 --seeds 5
```

If the jobs differ by 0.5 points among themselves, 7 of them show the difference to within 0.46 points. That is just enough for the guard. All 7 workers belong to one factory, so the three tuning factories of the paper have to confirm the choice before the freeze.

# The first test, in simple words

One question: **can Stepclock time repeats of a real job that it has never seen?** You label some repeats by hand. The program learns from a few of them and is then tested once on the others.

## What a person has to do

Labels must come from a person. A program that checks its own guesses proves nothing.

| When | What | About how long |
|---|---|---|
| Before | Watch one clip. Is it a good job? See the four questions below | 10 minutes |
| Day 1 | Write the steps. Label 3 repeats for practice, then improve the steps with **Change steps** | 1 hour |
| Day 1 | Label 10 repeats **for learning** and 5 **for tuning** | 1 hour |
| Day 1 or 2 | Label 20 repeats **for the exam**, from later clips | 1 hour |
| A day later | Choose **second labelling** and label 10 of the exam repeats again | 30 minutes |
| Then | Press **Open the exam, once** and read the first line: pass, one more weekend, or stop | 5 minutes |

The times are estimates for repeats of about 15 seconds.

## Is it a good job?

1. Does the same work come back at least 8 times in 3 minutes?
2. Can you name 4 to 7 steps, each 1.5 seconds or longer?
3. Does every step end with something you can *see*, such as a hand letting go?
4. Are both hands in the picture most of the time?

Four times yes: take it. Otherwise look at another worker.

## Three rules that protect the test

- **Do not press Learn before the 20 exam repeats are labelled.** After that you would have seen the program's guesses, and your labels would lean towards them.
- **Do not open the scan page of a clip that you use for the exam.** It shows guesses too.
- **Do not guess an unusual repeat.** Someone talks or drops an item: press **O** for odd. It stays on the list and does not count.

The page keeps count under **First test** and says what comes next. The exam button stays locked until everything is there, because the exam opens only once.

## Keys

**S** the repeat starts. **1** to **9** this step ends now. **Space** play or pause. **Arrow keys** one picture back or forward, with **Shift** one second. **Backspace** takes the last mark back.

## Prepare the video

This part needs no judgement, so it can be done for you. The [open data set](https://huggingface.co/datasets/Voxel51/Egocentric_10K_subset) holds about 50 clips of 3 minutes for each of 8 workers in one factory. They need no account. Clips of one worker follow each other in number. For worker 2:

```powershell
.venv\Scripts\activate
python scripts/scout_public.py 2 --clips 10 11 12 13 14 15 --data data
```

Watch the blurred copies for missed faces. Then add each one and make its features:

```powershell
foreach ($n in 10..15) {
  stepclock add "raw/factory051_worker002_000$n.blurred.mp4" --consent Voxel51/Egocentric_10K_subset --camera head --factory f051 --worker w002
}
stepclock features
stepclock app
```

`stepclock ready your_job` prints the same list as the page.

## What the result means

**Pass** means that Stepclock can time this one job by this one worker. It does not say anything about other jobs, other people or other factories. Those are the next tests.

**One more weekend** or **stop** is a result too. The report says which row failed, whether a step time is wrong and which edges are always early or late.

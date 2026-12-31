# Fixed-camera pilot checklist

## Before filming

- Choose one repeated job and write down what counts as its start. Agree on one visible end cue per step.
- Read [Before you film people at work](WORKERS.md) and give the notice first.
- Obtain permission from the workshop and each participant separately. Explain the purpose, who will see the study, how to stop, and the local storage and deletion dates. Keep signed paperwork separately and use only a consent code in Stepclock.
- Mount a phone horizontally. Use 1080p at 30 fps. Include both hands, the full bench and a ruler in the first frame. Keep the stand still. Avoid bystanders, identifying details and audio.

## Record and review

1. Film at least 41 repeats. Independently time 40 consecutive cycles with a stopwatch, from one start to the next. Write down which cycle each observation belongs to before watching predictions. Record interruptions separately.
2. Run `stepclock blur` before import. Review the result locally, including a frame every second and all entrances. Discard unsafe copies. Register only the checked copy and set the agreed deletion date.
3. Label, train and review. Record minutes spent from the first video to the completed study. Ask the person filmed to review questionable repeats before sharing. Have an engineer enter the rating and the allowance, then verify and approve the times.
4. After approval, match the stopwatch notes to the repeat IDs in the **Every repeat** sheet. The repeat ID is the cycle's start. Keep the original readings intact. Save a CSV under the study folder.

```csv
repeat,seconds
17,12.84
18,13.26
```

Run `stepclock pilot your_job 1 data/watch.csv`, replacing 1 with the registered video ID. The command compares the same cycles. Positive bias means video is longer. It rejects duplicates, gaps longer than half a repeat and pairs lacking an approved normal next repeat. The numeric target is at least 40 pairs with `proven_within_5_pct`: the whole range of what the true difference may be lies within 5%. A small difference of the means alone proves nothing, because a tool that is 5% wrong shows less than 5% in half of all pilots. Record any exclusions and why.

## Follow up

Ask the owner which measurement they doubt and replay it. Two weeks later record one decision the study informed or why it went unused. Run `stepclock retention` to check deadlines. Track originals, unregistered copies, exported reports and model artifacts separately. Confirm deletion with the participant and document the date privately.

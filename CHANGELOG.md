# Changelog

What changed for someone who uses Stepclock. The [build log](docs/BUILD_LOG.md) explains why.

## 0.2.0, not released yet

### New
- The page counts what the first exam still needs and keeps the exam locked until then. `stepclock ready` prints the same list.
- The exam report says how wrong the mean time of each step is, and warns when one is more than 10% off.
- `stepclock split` also takes 23 to 28 factories, and `stepclock benchmark --part calibrate` finds error ranges that hold in new factories.
- The benchmark shows labelled means: what you would get by averaging your own labels, without any video.
- **Change steps** saves a new version of a step sheet.
- A website with a playable demo.

### Repaired
- The 95% range over factories held the truth only about 83 times in 100 with 5 factories. It now does so about 95 times.
- Another web page in the same browser could have opened the one-time exam. Such requests are refused.
- A second person could see the first person's times for a moment before the second labelling.

### Different results
- Ranges over factories are wider than in 0.1.0, about 1.6 times with 5 factories. For errors, the table shows the typical job and not the plain mean.

## 0.1.0, 22 December 2026

The first public version: video to features, labelling page, step model and matching, one-time exam, Excel and PDF sheets, Windows setup and a Docker demo.

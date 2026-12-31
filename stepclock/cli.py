"""The `stepclock` command. Run `stepclock --help` for the list."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from .words import day


def _work(a):
    from .app.work import Work
    return Work(a.data, encoder=a.encoder, weights=_weights(a), dev=_dev(a.dev), batch=a.batch)


def _weights(a):
    from .features.weights import find
    return a.weights or find(a.encoder)


def _dev(wanted):
    from .features.bench import device
    return device(wanted)


def _encoder(name: str) -> str:
    from .features.extract import view_of
    try:
        view_of(name)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    return name


def doctor(a):
    from .features.bench import doctor
    rows = doctor(_weights(a))
    for name, ok, text in rows:
        print(f"{'ok  ' if ok else 'MISS'}  {name:8} {text}")
    return 0 if all(ok for _, ok, _ in rows) else 1


def get_weights(a):
    from .features.weights import FROM, get
    last = [-1]

    def tell(done, total):
        now = 100 * done // total if total else 0
        if now != last[0]:
            last[0] = now
            print(f"\r{done / 1e9:.2f} of {(total or 0) / 1e9:.2f} GB", end="", flush=True)
    print(f"{FROM.get(a.encoder, 'From Meta')}. If the line drops, it goes on where it stopped.")
    print(f"\n{get(a.encoder, tell)} is ready")


def slim(a):
    from .features.weights import full_name, slim
    full = Path(a.weights or full_name(a.encoder))
    out = slim(full, a.encoder)
    print(f"{out}: {out.stat().st_size / 1e9:.2f} GB. The program uses this one from now on.")
    print(f"{full} is not needed any more. You may delete it.")


def bench(a):
    import torch

    from .features.bench import bench
    from .features.extract import network
    dev, results = _dev(a.dev), []
    if dev == "cpu":
        print("No GPU is used. These numbers say nothing about your graphics card.")
    for name in a.models:
        for size in a.batch_sizes:
            try:
                r = bench(network(name), name, size, a.rounds, dev)
            except torch.cuda.OutOfMemoryError:
                print(f"{name:5} batch {size:2}  does not fit into the memory of the GPU")
                torch.cuda.empty_cache()
                continue
            results.append(r)
            memory = f"{r['peak_gb']:.2f} GB" if r["peak_gb"] is not None else "not measured"
            print(f"{name:5} batch {size:2}  {r['seconds_per_clip']:.4f} s a clip   "
                  f"{r['minutes_per_hour_of_video']:.1f} minutes for one hour of video   "
                  f"peak memory {memory}")
    out = Path(a.data) / "runs" / "bench.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    gpu = torch.cuda.get_device_name(0) if dev != "cpu" else None
    out.write_text(json.dumps({"gpu": gpu, "torch": torch.__version__, "results": results},
                              indent=2))
    print(f"Written to {out}")


def blur(a):
    from .ingest.blur import blur_video
    out = Path(a.data) / "raw" / (Path(a.file).stem + ".blurred.mp4")
    frames, hits = blur_video(a.file, out, a.detector)
    print(f"{out}: detected faces in {hits} of {frames} frames.")
    print("Faces can be missed. Check at least one frame per second before adding the copy.")
    print("The original file is unchanged.")


def blur_again(a):
    from .app.again import all_again, old_copies
    work = _work(a)
    old = old_copies(work)
    if not old:
        print("No copy here was blurred by an older version.")
        return
    if not a.go:
        print("An older version blurred these. It missed more faces, so do not share them:")
        for f in old:
            print(f"  {f.name}")
        print("`stepclock blur-again --go` blurs them again. All labels and times stay.")
        return
    for name, pictures, faces in all_again(work, lambda n, of: print(f"{n} of {of}", flush=True)):
        print(f"{name}: the old copy still showed faces in {faces} of {pictures} pictures.")
    for v, why in work.errors.items():
        print(f"Video {v} has no features yet: {why}")
    print("Faces can still be missed. Check each copy again before you share it.")
    print("Pictures outside this data folder, such as contact sheets, are not changed.")


def cover(a):
    from .app.again import blur_again
    from .ingest.blur import check_areas
    from .ingest.probe import frame_times
    try:
        x, y, w, h = (float(n) / 100 for n in a.area.split(","))
    except ValueError:
        raise ValueError("--area takes four numbers in percent of the picture: left,top,width,"
                         "height. The whole picture is 0,0,100,100") from None
    work, area = _work(a), [(a.start, a.end, (x, y, w, h))]
    file = work.raw / a.file
    if Path(a.file).name != a.file or not a.file.endswith(".blurred.mp4") or not file.is_file():
        raise ValueError(f"no blurred copy with the name {a.file} in {work.raw}")
    times = frame_times(file)
    check_areas(area, times[-1] - times[0])
    print(f"{file.name}: cover {a.area} from {a.start} to {a.end} s. The numbers are left, top, "
          "width and height in percent")
    if not a.go:
        print("Nothing has changed yet. Add --go to do it. What is covered cannot be brought back.")
        return
    blur_again(work, file, area)
    for v, why in work.errors.items():
        print(f"Video {v} has no features yet: {why}")
    print("Covered. All labels and times stay. Watch these seconds and the ones around them.")


def get_detector(a):
    from .ingest.blur import fetch_detector
    print(fetch_detector(a.out))


def scan(a):
    from .scout import scan as inspect_clips
    from .scout import viewer
    folder = Path(a.data) / "scout"
    print("Unverified motion matches only. Check the clip before defining a job.")
    results = inspect_clips(a.files, folder, a.encoder, _weights(a),
                            _dev(a.dev), a.batch)
    for clip, result in zip(a.files, results, strict=True):
        out = folder / f"{result['sha256'][:24]}.{a.encoder}.json"
        out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        viewer(result, clip, out.with_suffix(".html"))
        print(f"Review locally: {out.with_suffix('.html')}")
        print(f"{result['file']}  {result['rows']} x {result['width']}  "
              f"period {result['period_s']} s  {result['windows']} matches  {out}", flush=True)


def scout(a):
    from .ingest.cut import contact_sheet
    folder = Path(a.data) / "scout"
    folder.mkdir(parents=True, exist_ok=True)
    for f in map(Path, a.files):
        contact_sheet(f, folder / f"{f.stem}.jpg", every=a.every)
        print(folder / f"{f.stem}.jpg")


def job(a):
    from .sheet import load
    sheet = load(a.file)
    _work(a).store.save_job(sheet)
    print(f"{sheet.job}, version {sheet.version}, {len(sheet.steps)} steps")


def rate(a):
    import yaml
    work = _work(a)
    if a.file:
        with open(a.file, encoding="utf-8") as f:
            work.rate(a.job, yaml.safe_load(f), a.who)
    p = work.practice(a.job)
    print(f"# {p.said}.\n" + yaml.safe_dump(p.to_fill_in(work.store.job(a.job)), sort_keys=False,
                                            allow_unicode=True), end="")


def add(a):
    work = _work(a)
    given = {"consent": a.consent, "camera": a.camera, "factory": a.factory, "worker": a.worker,
             "delete_after": a.delete_after}
    asked = work.doubts(a.path, **given)
    if asked and not (a.sure and a.who):
        for _, text in asked:
            print(text)
        print("Nothing was added. If yes, run it again with --sure --who and your initials.")
        return 1
    facts = {"agreed": ", ".join(n for n, _ in asked), "agreed_by": a.who} if asked else {}
    id_ = work.add(a.path, **given, facts=facts)
    print(f"added as video {id_}")


def features(a):
    work = _work(a)
    if a.again and not a.videos:
        raise ValueError("with --again, name the videos")
    for v in a.videos or [v["id"] for v in work.store.videos()]:
        if a.again:
            work.feature_file(v).unlink(missing_ok=True)
        print(work.make_features(v, tell=print))


def learn(a):
    r = _work(a).learn(a.job, a.method, a.rounds)
    print(f"run {r['run']}: learned from {r['learned_from']} repeats, found {r['repeats_found']}")


def exam(a):
    work = _work(a)
    work.store.job(a.job)
    if not a.sure:
        print("The exam opens once for these repeats, and nobody can take it back.")
        if input("Type the name of the job to open it: ").strip() != a.job:
            print("the exam stays closed")
            return 1
    print(work.exam(a.job, a.rounds, a.allow_seen, a.anyway))
    return 0


def ready(a):
    from .ready import change_needs, needs
    work = _work(a)
    given = {k: getattr(a, k) for k in ("learn", "tune", "exam", "second")}
    if any(v is not None for v in given.values()):
        change_needs(work, a.job, needs(work, a.job) | {
            k: v for k, v in given.items() if v is not None}, a.who)
    r = work.ready(a.job)
    print(f"{r['job']}, version {r['version']}")
    for row in r["rows"]:
        print(f"{'ok  ' if row['ok'] else 'open'}  {row['name']}: {row['tell']}")
    for video, start, end in r["again"]:
        print(f"      Second labelling: video {video}, from {start // 60}:{start % 60:02d} "
              f"to {end // 60}:{end % 60:02d}")
    print(f"Next: {r['next']}")
    return 0 if r["ready"] else 1


def skips(a):
    from .steps.skips import MARGIN, better_margin
    work = _work(a)
    if a.use is not None:
        if not 0 < a.use < 1000:
            raise ValueError("write a number above 0")
        work.store.change_setting("skip_margin", a.use, a.who)
    answers = work.store.skip_answers()
    print(f"The program asks when the order without a step fits better by more than "
          f"{work.store.setting('skip_margin', MARGIN):.1f}.")
    print(f"{len(answers)} of these questions were answered. In {sum(s for _, s in answers)} of "
          "them the step was really skipped.")
    better = better_margin(answers)
    if better:
        print(f"With {better[0]:.1f}, {better[1]} questions would have been for nothing instead of "
              f"{better[2]}. To use it: stepclock skips --use {better[0]:.1f} --who YOU")
    elif len(answers) < 20:
        print("From 20 answers on, this command looks for a better number.")


def retire_exam(a):
    print(f"{_work(a).store.retire_exam(a.job)} known exam repeats now belong to learn")


def sheet(a):
    out, work = _new_file(a.out or f"{a.job}.xlsx", a.force), _work(a)
    kind = out.suffix.lower()
    if a.form:
        work.fill_form(a.job, a.form).save(out)
    elif kind == ".pdf":
        out.write_bytes(work.pdf(a.job, a.language))
    elif kind == ".csv":
        out.write_text(work.as_csv(a.job), encoding="utf-8-sig", newline="")
    elif kind == ".json":
        out.write_text(json.dumps(work.as_data(a.job), ensure_ascii=False, indent=1),
                       encoding="utf-8")
    elif kind == ".html":
        out.write_text(work.readable(a.job, a.language), encoding="utf-8")
    else:
        work.workbook(a.job, a.language).save(out)
    work.store.note("export", a.job, None, new={"file": str(out.resolve()),
                                                "mark": work.mark(a.job)})
    print(out)


def find(a):
    found = _work(a).find(a.mark)
    print("\n".join(found) or f"no state of this study has the mark {a.mark}")
    return 0 if found else 1


def compare(a):
    c = _work(a).compare(a.before, a.after)
    def number(x, form=".2f"):
        return "-" if x is None else format(x, form)
    print(f"{'step':30} {'before':>8} {'after':>8} {'change':>8} {'± s':>6}")
    for r in [*c["steps"], {"name": "whole repeat", **c["whole"]}]:
        print(f"{r['name'][:30]:30} {number(r['before']):>8} {number(r['after']):>8} "
              f"{number(r['difference'], '+.2f'):>8} {number(r['range']):>6}")
    print("The change is larger than its uncertainty." if c["certain"] else
          "The change may be chance. More repeats would tell.")


def stopwatch(a):
    work = _work(a)
    if a.file:
        work.add_stopwatch(a.job, a.name or Path(a.file).stem,
                           Path(a.file).read_text(encoding="utf-8-sig"), a.who)
    for w in work.stopwatches(a.job):
        print(f"{a.job}~{w['name']}: {len(w['times'])} repeats, by {w['who']}")


def line(a):
    from .line import book, lines, of_content, save, tell
    work, stations = _work(a), []
    saved = next((r for r in lines(work) if r["name"] == a.name), None)
    for text in a.stations:
        label, _, rest = text.rpartition("=")
        jobs, _, people = rest.partition(":")
        try:
            stations.append({"label": label, "people": float(people or 1), "jobs": [
                {"job": job, "share": float(share or 100) / 100}
                for job, _, share in (j.partition("@") for j in jobs.split("+"))]})
        except ValueError:
            raise ValueError(f"write {jobs}:2 if two people do this job side by side, and "
                             "cut@70+trim@30 for two jobs at one station") from None
    content = {"stations": stations, "takt": a.takt, "demand": a.demand, "shift": a.shift,
               "breaks": a.breaks, "available": a.available / 100, "good": a.good / 100
               } if stations else saved and saved["content"]
    if not content:
        raise ValueError("name the stations, or a line that was saved before")
    b = of_content(work, content) | {"name": a.name, "approved_by": saved and not stations
                                     and saved["approved_by"]}
    print(tell(b))
    if a.name and stations and a.who:
        save(work, a.name, content, a.who)
        print(f"saved as {a.name}")
    if a.out:
        out = _new_file(a.out, a.force)
        if out.suffix.lower() == ".pdf":
            from .app.pdf import line_report
            from .app.sheets import usual_paper
            out.write_bytes(line_report(b, a.language,
                                        work.store.setting("paper") or usual_paper(),
                                        work.store.setting("company")))
        else:
            book(b, a.language).save(out)
        print(out)


def cameras(a):
    from .cameras import camera_gap
    from .factories import clean
    report = camera_gap(_work(a), a.job, a.head, a.fixed, a.rounds)
    print(json.dumps(clean(report), indent=2, allow_nan=False))


def pilot(a):
    from .pilot import compare_watch, pdf, set_limit, table
    store = _work(a).store
    if a.limit is not None:
        set_limit(store, a.limit, a.who)
        print(f"From now on the limit is {a.limit:g}%. The day is written down.")
        if a.csv is None:
            return
    if a.csv is None:
        raise ValueError("name the CSV file with the readings")
    out = _new_file(a.out, a.force) if a.out else None
    result = compare_watch(store, a.job, a.video, a.csv)
    print(json.dumps(result, indent=2) if a.json else table(result))
    if out:
        out.write_bytes(pdf(result, store.job(a.job).job))
        print(out)


def retention(a):
    print("Video | Consent | Review by | Status")
    store = _work(a).store
    if a.days:
        store.change_setting("keep_days", a.days, a.who)
    for item in store.retention():
        print("{video} | {consent} | {deadline} | {status}".format(**item))
    print(f"A video is due after {store.setting('keep_days', 30)} days, or on the agreed date if "
          "that comes first.")
    for gone in store.notes("deleted"):
        print(f"Deleted on {day(gone['made'])}: {gone['item']}, {gone['new']['videos']} videos, "
              f"{gone['new']['files']} files" + (f", by {gone['who']}" if gone["who"] else ""))
    print("No files changed. Check original footage and exported copies separately.")


def forget(a):
    work = _work(a)
    videos = [v for v in work.store.videos()
              if v["consent"] == a.consent and a.video in (None, v["id"])]
    if not videos:
        print(f"no video has the consent number {a.consent}"
              + (f" and the number {a.video}" if a.video else ""))
        return 1
    print(f"This deletes {len(videos)} videos with all their files, labels and times. It cannot "
          "be undone.")
    for v in videos:
        print(f"  video {v['id']}: {v['path']}, {(v['seconds'] or 0) / 60:.0f} minutes, "
              f"{len(work.store.numbers_of(v['id']))} repeats")
    if exports := work.store.notes("export"):
        print("These sheets were saved or downloaded. Stepclock cannot reach them:")
        for e in exports:
            print(f"  {day(e['made'])}  {e['new']['file']}")
    if input("Type the consent number to go on: ").strip() != a.consent:
        print("nothing was deleted")
        return 1
    gone = work.store.forget(a.consent, work.files_of, a.who, a.video)
    print(f"deleted {gone['videos']} videos and {gone['files']} files")
    print("The study keeps one line about it: `stepclock retention` shows it.")
    return 0


def held(a):
    """For a worker who asks what is stored."""
    work = _work(a)
    text = work.held(a.consent)
    print(text)
    if a.out:
        _new_file(a.out, a.force).write_text(text + "\n", encoding="utf-8")


def _new_file(path, force) -> Path:
    """A sheet that somebody approved or changed by hand must not go without a word."""
    path = Path(path)
    if path.exists() and not force:
        raise ValueError(f"{path} is there already. Name another file, or add --force")
    return path


def app(a):
    if a.window:                        # the window comes first, everything slow after it
        from .app.opening import in_window
        in_window(lambda: _work(a), a.port, a.data)
        return
    from .app.launch import start
    start(_work(a), a.port, a.open)


def list_parts(a):
    from . import parts
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "stepclock.cdx.json").write_text(json.dumps(parts.cyclonedx(), indent=1),
                                            encoding="utf-8")
    (out / "THIRD_PARTY.txt").write_text(parts.notices(), encoding="utf-8")
    print(f"{out / 'stepclock.cdx.json'} and {out / 'THIRD_PARTY.txt'}")
    found = parts.to_settle(a.encoder)
    print(f"{len(found)} things to settle before you sell:" if found else
          "Nothing here is known to stop a sale. A lawyer still has to look.")
    for text in found:
        print("-", text)
    return 1 if found and a.sale else 0


def demo(a):
    from .demo import demo
    demo(a.data, Path(__file__).parent / "made_up_box.yaml")


def curve(a):
    from .exam import learning_curve
    from .sheet import parse
    from .synthetic import made_up_features
    print("Made-up jobs. Median error on the edges between steps, in seconds.")
    from .steps.transfer import Transfer
    if a.jobs < 1 or a.rounds < 1:
        raise ValueError("jobs and rounds must be positive")
    training = [made_up_features(repeats=16, seed=i, noise=a.noise) for i in range(5)]
    shared = Transfer.train(training, rounds=a.rounds, dev=_dev(a.dev))
    rows = []
    for seed in range(a.jobs):
        x, t = made_up_features(repeats=32, steps=5, noise=a.noise, seed=100 + seed)
        s = parse({"job": "made_up", "version": 1, "repeat_starts": "x",
                   "steps": [{"id": k, "name": str(k), "ends": "x"} for k in range(1, 6)]})
        rows.append(learning_curve(x, t[:10], t[12:], s, rounds=a.rounds, dev=_dev(a.dev),
                                   transfer=shared))
    if a.plot:
        from .metrics.curve import chart
        Path(a.plot).write_text(chart(rows), encoding="utf-8")
    names = [n for n in rows[0][0] if n != "labels"]
    print("| Labelled repeats | " + " | ".join(names) + " |")
    print("|---|" + "---|" * len(names))
    for i, one in enumerate(rows[0]):
        cells = []
        for n in names:
            v = sorted(r[i][n] for r in rows)
            cells.append(f"{sum(v) / len(v):.2f} ({v[0]:.2f} to {v[-1]:.2f})")
        print(f"| {one['labels']} | " + " | ".join(cells) + " |")


def labels(a):
    from .labels import package
    work = _work(a)
    data = package(work.store, a.job, a.dataset)
    out = work.runs / f"{a.job}.v{data['sheet']['version']}.labels.json"
    with out.open("x", encoding="utf-8") as f:
        print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), file=f)
    print(f"Review the sheet, exclusion reasons and dataset permissions before sharing {out}")


def selection(a):
    from .selection import experiment
    experiment(a.jobs, a.rounds, _dev(a.dev), a.noise)


def factory_split(a):
    from .factories import split
    result = split(a.factories)
    with Path(a.out).open("x", encoding="utf-8") as f:
        print(json.dumps(result, indent=2), file=f)
    print(f"Commit {a.out} before training on these factories.")


def tell_five(t) -> str:
    """The five tests as a table, with a plain sentence under it."""
    out = [f"\nThe five tests, in order, for {t['method']}. They stop at the first failure.",
           "| Labels | Question | 95% limit | Has to be below | Repeats found, % | Verdict |",
           "|---|---|---|---|---|---|"]
    for r in t["tests"]:
        limit = f"{r['limit']:.2f}" if r.get("limit") is not None else ""
        found = f"{r['finding']['found_pct']:.0f}" if "finding" in r else ""
        out.append(f"| {r['labels']} | {r['question']} | {limit} | {r['below']:g} | {found} | "
                   f"{r['verdict']} |")
    if not t["claim"]:
        out.append(f"Only {t['factories']} factories. Report the numbers and make no claim.")
    elif t["fewest_labels"]:
        out.append(f"For the typical job, {t['fewest_labels']} labelled repeats are enough.")
    else:
        out.append("Ten labelled repeats are not shown to be enough.")
    return "\n".join(out)


def benchmark(a):
    from .app.work import git_commit
    from .factories import clean, evaluate, load_split
    groups = load_split(a.split)
    commit = git_commit()
    if not commit or commit.endswith("+"):
        raise ValueError("commit the split and all code before running this benchmark")
    subprocess.run(["git", "ls-files", "--error-unmatch", "--", a.split], check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    if a.part == "exam" and not subprocess.check_output(
            ["git", "tag", "--points-at", "HEAD"], text=True, stdin=subprocess.DEVNULL).strip():
        raise ValueError("tag the frozen commit before opening the factory exam")
    work = _work(a)
    out = work.runs / f"factories-{a.part}-{commit}.json"
    ranges = work.runs / f"factories-calibrate-{commit}.json"
    calibration = json.loads(ranges.read_text(encoding="utf-8")) if ranges.exists() else None
    result = evaluate(work, groups, a.part, a.rounds, commit, calibration=calibration,
                      method=a.method)
    out.write_text(json.dumps(clean(result), indent=2, allow_nan=False), encoding="utf-8")
    print("The typical job, and the 95% range over whole factories.")
    print("| Labels | Method | Time on the wrong step, % | Repeat error, % | Median edge, s "
          "| Repeats found, % | Ranges hold |")
    print("|---|---|---|---|---|---|---|")
    for record in result["summary"]:
        cells = [str(record["labels"]), record["method"]]
        for key in ("misbooked_pct", "repeat_error_pct", "edge_median"):
            v = record[key]
            if v is None:
                cells.append("n/a")
            elif v["factories"] == 1:
                cells.append(f"{v['mean']:.2f} (one factory, no range)")
            else:
                cells.append(f"{v['mean']:.2f} ({v['low']:.2f} to {v['high']:.2f})")
        found, hold = record["found_pct"], record["ranges_hold"]
        cells += ["given" if found is None else f"{found:.0f}",
                  "n/a" if hold is None else f"{hold} of {record['jobs']}"]
        print("| " + " | ".join(cells) + " |")
    for r in result.get("ranges", []):
        unit = "multiplier of the doubt" if r["kind"] == "doubt" else "seconds, one fixed width"
        size = "no range, nothing was found in one factory" if r["size"] is None else (
            f"{r['size']:.2f} ({unit})")
        print(f"Range with {r['labels']} labels, {r['method']}: {size}")
    if result.get("five_tests"):
        print(tell_five(result["five_tests"]))
    for r in result.get("left_out", []):
        print(f"Left the study: {r['factory']}/{r['job']}, {r['reason']} ({r['median']:.2f} s).")
    print(out)


def paper(a):
    from .factories import clean
    from .paper import build, made_up_results
    out = Path(a.out)
    if a.made_up:
        saved = []
        out.mkdir(parents=True, exist_ok=True)
        for part, result in made_up_results().items():
            saved.append(out / f"MADE-UP-factories-{part}.json")
            saved[-1].write_text(json.dumps(clean(result), allow_nan=False), encoding="utf-8")
        a.calibration, a.exam = saved
    if not a.exam or not a.calibration:
        raise ValueError("give the saved files of the exam and of the calibration, or --made-up")
    files = build(a.exam, a.calibration, out)
    if files[0].name.startswith("MADE-UP"):
        print("These results are made-up, or do not say where they come from. Every file says so.")
    print(f"{len(files)} files in {out}. Start with {files[-1].name}")


def parser():
    p = argparse.ArgumentParser(prog="stepclock", description="Times each step of a repeated job.")
    sub = p.add_subparsers(dest="command", required=True)

    def in_language(c):
        from .words import languages
        c.add_argument("--language", default="en", choices=languages(),
                       help="of the file. All but English are machine translations so far")

    def command(f, name, text, data="data"):
        c = sub.add_parser(name, help=text, description=text)
        c.set_defaults(run=f)
        c.add_argument("--data", default=data, help="the data folder")
        c.add_argument("--encoder", default="vitl", type=_encoder,
                       metavar="{vitl,vitl2,vitb,tiny}",
                       help="vitl2 is the older model, which Meta offers under the MIT licence. "
                            "tiny is a stand-in that needs no weights. +fit, +areas or +384 behind "
                            "the name shows the picture in another way, for tests")
        c.add_argument("--weights", help="the weight file, if it lies outside the folder weights")
        c.add_argument("--dev", help="cuda, mps, xpu or cpu, chosen for you if left out")
        c.add_argument("--rounds", type=int, default=300, help="training rounds")
        if name != "bench":
            c.add_argument("--batch", type=int, default=8, help="windows at a time on the GPU")
        return c

    c = sub.add_parser("split", help="Draw the split of 18, or of 23 to 28, factories once")
    c.set_defaults(run=factory_split)
    c.add_argument("factories", nargs="+")
    c.add_argument("--out", default="splits/factories.json")
    c = command(benchmark, "benchmark", "Compare methods across held-out factories")
    c.add_argument("--split", default="splits/factories.json")
    c.add_argument("--method", choices=["matching", "average of matches", "step model"],
                   help="with calibrate: the method that did best on the tuning factories")
    c.add_argument("--part", choices=["tune", "calibrate", "exam"], default="tune")
    c = sub.add_parser("paper", help="Every table and figure of the paper from the saved results")
    c.set_defaults(run=paper)
    c.add_argument("exam", nargs="?", help="data/runs/factories-exam-<commit>.json")
    c.add_argument("calibration", nargs="?", help="data/runs/factories-calibrate-<commit>.json")
    c.add_argument("--out", default="data/paper")
    c.add_argument("--made-up", action="store_true", help="try it on results drawn at random")
    command(doctor, "doctor", "Check Python, GPU, ffmpeg, disk and weights")
    command(get_weights, "weights", "Get the video model from Meta, 5.2 GB, and keep 0.6 GB")
    command(slim, "slim", "Keep only the part of the weights file that is used")
    c = command(bench, "bench", "Measure how fast this computer makes features")
    c.set_defaults(rounds=10)
    c.add_argument("--models", nargs="+", default=["vitb", "vitl"],
                   choices=["vitb", "vitl", "tiny"])
    c.add_argument("--batch", dest="batch_sizes", type=int, nargs="+", default=[1, 8])
    c = command(list_parts, "parts", "List every package and model inside, with its terms")
    c.add_argument("--out", default="data/runs", help="folder for the two files")
    c.add_argument("--sale", action="store_true", help="fail while something is open")
    command(demo, "demo", "Run everything on a made-up video, without a GPU", data="data-demo")
    c = sub.add_parser("blur", help="Blur faces before import and strip sound and metadata")
    c.set_defaults(run=blur)
    c.add_argument("file", help="original video outside the data folder")
    c.add_argument("--data", default="data")
    c.add_argument("--detector", default="weights/yunet.onnx", help="local YuNet ONNX model")
    c = command(blur_again, "blur-again", "Find copies that an older version blurred")
    c.add_argument("--go", action="store_true", help="blur them again. All labels stay")
    c = command(cover, "cover", "Cover a face that the blur missed. All labels stay")
    c.add_argument("file", help="name of the blurred copy, such as video.blurred.mp4")
    c.add_argument("--from", dest="start", type=float, required=True, help="first second")
    c.add_argument("--to", dest="end", type=float, required=True, help="last second")
    c.add_argument("--area", default="0,0,100,100",
                   help="left,top,width,height in percent. Left out: the whole picture")
    c.add_argument("--go", action="store_true", help="do it. Without this, it only checks")
    c = sub.add_parser("detector", help="Get the face detector that blurring needs, 0.2 MB")
    c.set_defaults(run=get_detector)
    c.add_argument("--out", default="weights/yunet.onnx")
    c = command(scout, "scout", "One contact sheet for each clip, to look for a good job")
    c.add_argument("files", nargs="+")
    c.add_argument("--every", type=float, default=2.0, help="seconds between two pictures")
    c = command(scan, "scan", "Check feature coverage and find unlabelled motion cycles")
    c.add_argument("files", nargs="+")
    c = command(job, "job", "Save a step sheet")
    c.add_argument("file")
    c = command(rate, "rate", "Show or enter the rating and the allowance of each step")
    c.add_argument("job")
    c.add_argument("file", nargs="?", help="what this command shows, saved and changed by you")
    c.add_argument("--who", default="", help="your initials")
    c = command(add, "add", "Add a video that lies in the data folder")
    c.add_argument("path", help="for example raw/video.mp4")
    c.add_argument("--consent", required=True, help="consent number, or the public data set")
    c.add_argument("--camera", required=True, choices=["head", "fixed"])
    c.add_argument("--factory", required=True, help="a code")
    c.add_argument("--worker", required=True, help="a code, never a name")
    c.add_argument("--delete-after", help="the agreed date, such as 2027-06-30")
    c.add_argument("--sure", action="store_true", help="yes to every question about this video")
    c.add_argument("--who", default="", help="your initials, with --sure")
    c = command(features, "features", "Turn videos into features. Safe to stop and start again")
    c.add_argument("videos", nargs="*", type=int)
    c.add_argument("--again", action="store_true", help="make them again, also if they are there")
    c = command(app, "app", "Open the page for labelling and review")
    c.add_argument("--port", type=int, default=8321)
    c.add_argument("--open", action="store_true", help="also open it in the browser")
    c.add_argument("--window", action="store_true",
                   help="in a window of its own, on Windows. Closing it stops the program")
    c = command(learn, "learn", "Train on your labels and time the rest of the videos")
    c.add_argument("job")
    c.add_argument("--method", choices=["step model", "matching"],
                   help="if left out: what the exam tested, or the step model before an exam")
    c = command(exam, "exam", "Open the exam once: passed, not yet, or not suitable")
    c.add_argument("job")
    c.add_argument("--sure", action="store_true", help="do not ask for the name of the job")
    c.add_argument("--allow-seen", action="store_true",
                   help="accept exam labels that were made after a model had run")
    c.add_argument("--anyway", action="store_true",
                   help="open it although the ready list is not complete")
    c = command(ready, "ready", "What is still missing before the exam")
    c.add_argument("job")
    for name, words in (("learn", "to learn from"), ("tune", "for tuning"), ("exam", "for the "
                        "exam"), ("second", "labelled a second time")):
        c.add_argument(f"--{name}", type=int, help=f"ask for this many repeats {words}")
    c.add_argument("--who", default="", help="your initials, to change these numbers")
    c = command(skips, "skips", "Was a step skipped? How often that question was right")
    c.add_argument("--use", type=float, help="ask only when the order without the step fits "
                   "better by more than this")
    c.add_argument("--who", default="", help="your initials, to change it")
    command(retire_exam, "retire-exam", "Move known exam repeats to learn").add_argument("job")
    c = command(line, "line", "Compare several jobs as the stations of one line")
    c.add_argument("stations", nargs="*", help="job, or job:2 for two people side by side, or "
                   "name=cut@70+trim@30:1.5 for a station with a name and two jobs")
    c.add_argument("--takt", type=float, help="seconds that may pass between two pieces")
    c.add_argument("--demand", type=float, help="good pieces needed in a shift, in place of --takt")
    c.add_argument("--shift", type=float, help="minutes of a shift")
    c.add_argument("--breaks", type=float, default=0, help="minutes of breaks in it")
    c.add_argument("--available", type=float, default=100, help="percent of the time without "
                   "faults")
    c.add_argument("--good", type=float, default=100, help="percent of pieces without rejects")
    c.add_argument("--name", help="show this saved line, or save the stations with --who")
    c.add_argument("--who", default="", help="your initials, to save the line")
    c.add_argument("--out", help="an Excel file with a chart, or a PDF")
    c.add_argument("--force", action="store_true", help="replace a file of this name")
    in_language(c)
    c = command(find, "find", "Tell which state of the study a printed sheet stands for")
    c.add_argument("mark", help="the letters at the foot of the sheet, such as 1A2B3-C4D5E")
    c = command(compare, "compare", "Two studies side by side, with the range of the difference")
    for name in ("before", "after"):
        c.add_argument(name, help="job, job@1 for version 1, job~name for a stopwatch study, or "
                       "job#shift=early for the videos of one shift")
    c = command(stopwatch, "stopwatch", "Bring in times that were taken with a stopwatch")
    c.add_argument("job")
    c.add_argument("file", nargs="?", help="a CSV with a row for each repeat and a column with "
                   "seconds for each step")
    c.add_argument("--name")
    c.add_argument("--who", default="", help="your initials")
    c = command(sheet, "sheet", "Write the sheet as .xlsx, .pdf, .html, .csv or .json")
    c.add_argument("job")
    c.add_argument("--out")
    c.add_argument("--form", help="an Excel form of your firm, with marks such as {mean_1}")
    c.add_argument("--force", action="store_true", help="replace a file of this name")
    in_language(c)
    c = command(retention, "retention", "List deletion dates, and what was deleted before")
    c.add_argument("--days", type=int, choices=range(1, 3651), metavar="1 to 3650",
                   help="keep videos this long, in place of 30 days")
    c.add_argument("--who", default="", help="your initials, with --days")
    c = command(held, "about", "Everything the study holds under one consent number")
    c.add_argument("consent")
    c.add_argument("--out", help="also write it to this file, to hand it over")
    c.add_argument("--force", action="store_true", help="replace a file of this name")
    c = command(pilot, "pilot", "Compare a reviewed video to independent stopwatch readings")
    c.add_argument("job")
    c.add_argument("video", type=int)
    c.add_argument("csv", nargs="?", help="repeat,seconds with repeat IDs from the Excel file. A "
                   "third column, step, compares single steps")
    c.add_argument("--limit", type=float, help="percent that the times may differ, 5 if never "
                   "set. Set it before you load the readings")
    c.add_argument("--out", help="write the result as a PDF")
    c.add_argument("--json", action="store_true", help="all numbers, for another program")
    c.add_argument("--force", action="store_true", help="replace the PDF if it is there")
    c.add_argument("--who", default="", help="your initials, to set the limit")
    c = command(cameras, "cameras", "Compare two synchronised views using development labels")
    c.add_argument("job")
    c.add_argument("head", type=int)
    c.add_argument("fixed", type=int)
    c = command(forget, "forget", "Remove videos and labels for one consent number")
    c.add_argument("consent")
    c.add_argument("--video", type=int, help="only this one")
    c.add_argument("--who", help="your initials, for the record of the deletion")
    c = command(labels, "labels", "Prepare a local public-dataset annotation package")
    c.add_argument("job")
    c.add_argument("--dataset", required=True)
    c = command(selection, "selection", "Compare random and high-doubt labelling in simulation")
    c.add_argument("--noise", type=float, default=1.25)
    c.add_argument("--jobs", type=int, default=5)
    c.set_defaults(rounds=100)
    c = command(curve, "curve", "What each label buys, on made-up jobs")
    c.set_defaults(rounds=150)
    c.add_argument("--jobs", type=int, default=5)
    c.add_argument("--plot", help="save a chart as SVG")
    c.add_argument("--noise", type=float, default=1.0)
    return p


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    try:
        return a.run(a) or 0
    except (ValueError, KeyError, OSError, RuntimeError) as e:
        print(f"stepclock: {e.args[0] if isinstance(e, KeyError) else e}", file=sys.stderr)
    except subprocess.CalledProcessError as e:
        print(f"stepclock: {Path(e.cmd[0]).name} failed", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

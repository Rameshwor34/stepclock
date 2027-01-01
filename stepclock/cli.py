"""The `stepclock` command. Run `stepclock --help` for the list."""
import argparse
import io
import json
import os
import subprocess
import sys
from pathlib import Path

from . import place
from .app.trouble import explain
from .words import Listed, Said, day, iso, known, of_computer, say, tell

LANGUAGE = "en"         # of what a command prints. main() sets it
OPEN: list = []         # the studies that this command opened, so that main() can close them


def put(*texts, **where):
    """Print our own sentences in the language of the person."""
    print(*(str(tell(t, LANGUAGE)) for t in texts), **where)


def _as_json(a, data) -> bool:
    if a.json:
        print(json.dumps(data, ensure_ascii=False, indent=1, default=str))
    return a.json


# These may begin a study in the present folder. All others need one that is there.
BEGIN = {"app", "add", "job", "demo", "features", "scan", "scout", "blur", "record",
         "bench", "parts"}


def _folder(a) -> Path:
    a.data = str(place.study(a.data, a.command in BEGIN, lambda t: put(t, file=sys.stderr)))
    return Path(a.data)


def _work(a):
    from .app.work import Work
    work = Work(_folder(a), encoder=a.encoder, weights=_weights(a), dev=_dev(a.dev), batch=a.batch)
    OPEN.append(work.store)
    place.remember(work.root)
    return work


def _weights(a):
    from .features.weights import find
    here = find(a.encoder)
    beside = Path(a.data or ".").resolve().parent / here       # next to the study, from anywhere
    return a.weights or (beside if beside.exists() and not here.exists() else here)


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
    if not _as_json(a, [{"name": n, "ok": bool(ok), "tell": t} for n, ok, t in rows]):
        for name, ok, text in rows:
            put(f"{'ok  ' if ok else 'MISS'} ", f"{name:8}", text)
    return 0 if all(ok for _, ok, _ in rows) else 1


def get_weights(a):
    from .features.weights import FROM, TERMS, base, get
    last = [-1]

    def tell(done, total):
        now = 100 * done // total if total else 0
        if now != last[0]:
            last[0] = now
            print(f"\r{done / 1e9:.2f} of {(total or 0) / 1e9:.2f} GB", end="", flush=True)
    print(f"{FROM.get(a.encoder, 'From Meta')}. If the line drops, it goes on where it stopped.")
    print(TERMS.get(base(a.encoder), ""))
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


def _plan(a):
    """What has to happen to the recording, see ingest/prepare.py."""
    from .ingest.prepare import Plan, from_text
    return Plan(not getattr(a, "no_blur", False), a.more, a.start, a.end,
                from_text(a.area) if a.area else None, a.clock, a.clock_day)


def blur(a):
    from .ingest.blur import blur_video
    from .ingest.prepare import hints, plan_of
    from .ingest.probe import probe
    out = Path(a.data) / "raw" / (Path(a.file).stem + ".blurred.mp4")
    p = probe(a.file)
    plan = plan_of(p, _plan(a).check(p.seconds))
    for _, text in hints(p):
        print(text)
    frames, hits = blur_video(a.file, out, a.detector, plan=plan)
    print(f"{out}: detected faces in {hits} of {frames} frames.")
    print("Faces can be missed. Check at least one frame per second before adding the copy.")
    print("The original file is unchanged.")


def _brought(work, name: str):
    """What the page would show next to the file."""
    row = next((r for r in work.waiting() if r["name"].split(".")[0] == name.split(".")[0]), None)
    if row is None or row["state"] != "ready":
        raise ValueError(row["tell"] if row else f"{name} did not arrive")
    print(f"{work.raw / row['name']}: {row['tell']}.")
    print(f"Look through it, then add it: `stepclock add raw/{row['name']}`")


def record(a):
    from .ingest.camera import record as film
    work = _work(a)
    print("This records people at work. Tell them before, and why. Only pictures are recorded.")
    target = work.expect(f"{a.name}.mkv", size=int(a.minutes * 60 * 1e6), plan=_plan(a))
    copy = work.new_copy()
    try:
        print(f"Recording for {a.minutes:g} minutes.", flush=True)
        film(a.address, copy, a.minutes)
    except BaseException:
        copy.unlink(missing_ok=True)
        work.give_up(target)
        raise
    work.bring_in(copy, target, plan=_plan(a))
    _brought(work, target)


def join(a):
    work = _work(a)
    _brought(work, work.join([Path(f).name for f in a.files]))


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
            put(text)
        put(say("Nothing was added. If yes, run it again with --sure --who and your initials."))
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
    put(say("Run {run}: learned from {learned_from} repeats and found {repeats_found}.",
            **{k: r[k] for k in ("run", "learned_from", "repeats_found")}))


def exam(a):
    work = _work(a)
    work.store.job(a.job)
    if not a.sure:
        put(say("The exam opens once for these repeats, and nobody can take it back."))
        if _typed(say("Type {word} to go on", word=a.job)) != a.job:
            put(say("The exam stays closed."))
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
    if _as_json(a, r):
        return 0 if r["ready"] else 1
    put(say("{job}, version {version}", job=r["job"], version=r["version"]))
    for row in r["rows"]:
        put("ok   " if row["ok"] else "open ", say("{name}: {tell}", name=row["name"],
                                                   tell=row["tell"]))
    for video, start, end in r["again"]:
        put("     ", say("Label again in video {v}, from {a} to {b}.", v=video,
                         a=f"{start // 60}:{start % 60:02d}", b=f"{end // 60}:{end % 60:02d}"))
    put(say("Next: {tell}", tell=r["next"]))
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
    if _as_json(a, c):
        return
    print(f"{'step':30} {'before':>8} {'after':>8} {'change':>8} {'± s':>6}")
    for r in [*c["steps"], {"name": "whole repeat", **c["whole"]}]:
        print(f"{r['name'][:30]:30} {number(r['before']):>8} {number(r['after']):>8} "
              f"{number(r['difference'], '+.2f'):>8} {number(r['range']):>6}")
    put(say("The change is larger than its uncertainty.") if c["certain"] else
        say("The change may be chance. More repeats would tell."))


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
    store = _work(a).store
    if a.days:
        store.change_setting("keep_days", a.days, a.who)
    if _as_json(a, {"days": store.setting("keep_days", 30), "videos": store.retention(),
                    "deleted": [{"day": iso(g["made"]), "consent": g["item"], "who": g["who"],
                                 **g["new"]} for g in store.notes("deleted")]}):
        return
    put(Listed([say("Video"), say("Consent"), say("Review by"), say("Status")], " | "))
    for item in store.retention():
        print("{video} | {consent} | {deadline} | {status}".format(**item))
    put(say("A video is due after {days} days, or on the agreed date if that comes first.",
            days=store.setting("keep_days", 30)))
    for gone in store.notes("deleted"):
        put(say("Deleted on {day}: {consent}, {videos} videos, {files} files, by {who}",
                day=day(gone["made"]), consent=gone["item"], videos=gone["new"]["videos"],
                files=gone["new"]["files"], who=gone["who"] or say("nobody named")))
    put(say("No files changed. Check original footage and exported copies separately."))


def forget(a):
    work = _work(a)
    videos = [v for v in work.store.videos()
              if v["consent"] == a.consent and a.video in (None, v["id"])]
    if not videos:
        put(say("No video has the consent number {consent} and the number {video}.",
                consent=a.consent, video=a.video) if a.video else
            say("No video has the consent number {consent}.", consent=a.consent))
        return 1
    put(say("This deletes {n} videos with all their files, labels and times. It cannot be "
            "undone.", n=len(videos)))
    for v in videos:
        put(" ", say("video {id}: {path}, {minutes:.0f} minutes, {n} repeats", id=v["id"],
                     path=v["path"], minutes=(v["seconds"] or 0) / 60,
                     n=len(work.store.numbers_of(v["id"]))))
    if exports := work.store.notes("export"):
        put(say("These sheets were saved or downloaded. Stepclock cannot reach them:"))
        for e in exports:
            print(f"  {day(e['made'])}  {e['new']['file']}")
    if _typed(say("Type {word} to go on", word=a.consent)) != a.consent:
        put(say("Nothing was deleted."))
        return 1
    gone = work.store.forget(a.consent, work.files_of, a.who, a.video)
    put(say("Deleted {videos} videos and {files} files.", videos=gone["videos"],
            files=gone["files"]))
    put(say("The study keeps one line about it: `stepclock retention` shows it."))
    return 0


def held(a):
    """For a worker who asks what is stored."""
    work = _work(a)
    text = work.held(a.consent)
    print(text)
    if a.out:
        _new_file(a.out, a.force).write_text(text + "\n", encoding="utf-8")


def _typed(question) -> str:
    return input(f"{tell(question, LANGUAGE)}: ").strip()


def _new_file(path, force) -> Path:
    """A sheet that somebody approved or changed by hand must not go without a word."""
    path = Path(path)
    if path.exists() and not force:
        raise ValueError(say("{path} is there already. Name another file, or add --force",
                             path=str(path)))
    return path


def app(a):
    if a.window:                        # the window comes first, everything slow after it
        from .app.opening import in_window
        in_window(lambda: _work(a), a.port, _folder(a))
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


def pack(a):
    from . import share
    if Path(a.out).exists() and not a.force:
        raise ValueError(f"{a.out} is there already. Add --force to replace it")
    about = share.pack(_work(a), a.out, not a.without_videos)
    print(f"{a.out}: {len(about['files'])} files, each with its checksum, and all tables as CSV.")
    for x in about["left_out"]:
        print(f"Left out: {x['file']}, {x['why']}.")
    if not a.without_videos:
        print("It holds videos of workers. Give it only to somebody who may see them.")


def unpack(a):
    from . import share
    about = share.unpack(a.file, a.folder)
    print(f"{a.folder}: every one of the {len(about['files'])} files arrived whole.")
    print(f'Open it: `stepclock app --data "{a.folder}"`')


def tables(a):
    from . import share
    files = share.write_tables(_work(a).store, a.folder)
    print(f"{len(files)} tables in {a.folder}. README.txt there says what each one holds.")


def task(a):
    from . import share
    share.task(_work(a), a.job, a.video, a.out)
    print(f"{a.out} holds the video and the steps, and none of your labels.")
    print("The second person runs `stepclock open-task`, labels, and sends the file of "
          "`stepclock answers` back.")


def open_task(a):
    from . import share
    job, folder = share.open_task(a.file, a.folder)
    print(f"Open it: `stepclock app --data \"{folder}\" --encoder tiny`")
    print("Choose second labelling and the split exam, and label every repeat that you see. "
          f"Then: `stepclock answers {job} --out answers.json --data \"{folder}\"`")


def answers(a):
    from . import share
    found = share.answers(_work(a).store, a.job)
    with open(a.out, "w" if a.force else "x", encoding="utf-8") as f:
        json.dump(found, f, ensure_ascii=False, indent=1)
    print(f"{a.out}: {len(found['repeats'])} repeats. Send this file back.")


def take_answers(a):
    from . import share
    try:
        given = json.loads(Path(a.file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot read {a.file}: {e}") from e
    r = share.take_answers(_work(a).store, given)
    print(f"Video {r['video']}, {r['job']}. New repeats: {r['new']}. Moved edges: {r['moved']}")


def list_(a):
    """Every number that another command asks for."""
    store = _work(a).store
    data = {
        "videos": [{"id": v["id"], "file": v["path"], "minutes": round((v["seconds"] or 0) / 60, 1),
                    "worker": v["worker"], "consent": v["consent"]} for v in store.videos()],
        "jobs": [{"job": j, "version": store.job(j).version, "steps": len(store.job(j).steps),
                  "repeats": len(store.repeats(None, j, approved=1)),
                  "approved_by": store.approved_by(j)} for j in store.jobs()],
        "runs": [{"id": r["id"], "job": j, "kind": r["kind"], "day": iso(r["made"]),
                  "method": (r["scores"] or {}).get("method"), "file": r["file"]}
                 for j in store.jobs(hidden=True) for r in store.runs(j)]}
    if _as_json(a, data):
        return
    for name, title in (("videos", say("Videos")), ("jobs", say("Jobs")), ("runs", say("Runs"))):
        put(title)
        for r in data[name]:
            print("  " + "  ".join(f"{k} {v}" if k not in ("file", "job") else str(v)
                                   for k, v in r.items() if v is not None))


def version(_) -> str:
    from .app.diary import versions
    return ", ".join(f"{k} {v}" for k, v in versions().items()
                     if k in ("Stepclock", "Python", "torch"))


class _Version(argparse.Action):
    def __call__(self, parser, *_):
        print(version(None))
        parser.exit()


class _Groups:
    """Adds commands, and remembers under which heading the help shows each of them."""
    def __init__(self, sub):
        self.sub, self.shown, self.title = sub, {}, ""

    def begin(self, title):
        self.title = title
        self.shown[title] = []

    def plain(self, f, name, text):
        c = self.sub.add_parser(name, description=text)
        c.set_defaults(run=f)
        self.shown[self.title].append((name, text))
        return c

    def command(self, f, name, text, data=None, uses="", json=False):
        """uses: the options that change what this command does. The others are read as well, so
        that an older script still runs, but the help does not name them."""
        c = self.plain(f, name, text)

        def option(flag, help_, **more):
            there = flag[2:] in uses.split()
            c.add_argument(flag, help=help_ if there else argparse.SUPPRESS, **more)
        c.add_argument("--data", default=data, help="the data folder. Left out: the one here, or "
                                                    "the study that was open last")
        option("--encoder", "vitl2 is the older model, which Meta offers under the MIT licence. "
               "tiny is a stand-in that needs no weights. +fit, +areas or +384 behind the name "
               "shows the picture in another way, for tests", default="vitl", type=_encoder,
               metavar="{vitl,vitl2,vitb,tiny}")
        option("--weights", "the weight file, if it lies outside the folder weights")
        option("--dev", "cuda, mps, xpu or cpu, chosen for you if left out")
        option("--rounds", "training rounds", type=int, default=300)
        if name != "bench":
            option("--batch", "windows at a time on the GPU", type=int, default=8)
        if json:
            c.add_argument("--json", action="store_true", help="for another program")
        return c

    def text(self) -> str:
        wide = max(len(n) for rows in self.shown.values() for n, _ in rows)
        return "\n".join(line for title, rows in self.shown.items() for line in
                         ["", title, *(f"  {n:<{wide}}  {t}" for n, t in rows)])


def _in_language(c):
    from .words import languages
    c.add_argument("--language", default="en", choices=languages(),
                   help="of the file. All but English are machine translations so far")


def _to_others(to):
    command, plain = to.command, to.plain
    c = command(pack, "pack", "One zip file with the whole study, to move it or to keep it")
    c.add_argument("out", help="such as line3.zip")
    c.add_argument("--without-videos", action="store_true")
    c.add_argument("--force", action="store_true", help="replace a file of this name")
    c = plain(unpack, "unpack", "Make a study of such a file, in an empty folder")
    c.add_argument("file")
    c.add_argument("folder")
    c = command(tables, "tables", "Everything that people entered, as CSV for any program")
    c.add_argument("folder")
    c = command(task, "task", "One video for a second labeller on another computer")
    c.add_argument("job")
    c.add_argument("video", type=int)
    c.add_argument("--out", required=True, help="such as task.zip")
    c = plain(open_task, "open-task", "Open such a task, as the second labeller")
    c.add_argument("file")
    c.add_argument("folder", help="an empty folder")
    c = command(answers, "answers", "What the second labeller sends back")
    c.add_argument("job")
    c.add_argument("--out", required=True, help="such as answers.json")
    c.add_argument("--force", action="store_true", help="replace a file of this name")
    c = command(take_answers, "take-answers", "Bring the answers of the second labeller in")
    c.add_argument("file")


def _every_day(to):
    command = to.command
    c = command(app, "app", "Open the page for labelling and review",
                uses="encoder weights dev batch")
    c.add_argument("--port", type=int, default=8321)
    c.add_argument("--open", action="store_true", help="also open it in the browser")
    c.add_argument("--window", action="store_true",
                   help="in a window of its own, on Windows. Closing it stops the program")
    command(demo, "demo", "Run everything on a made-up video, without a GPU", data="data-demo")
    command(list_, "list", "Videos, jobs and runs with their numbers", json=True)
    c = command(job, "job", "Save a step sheet")
    c.add_argument("file")
    c = command(add, "add", "Add a video that lies in the data folder")
    c.add_argument("path", help="for example raw/video.mp4")
    c.add_argument("--consent", required=True, help="consent number, or the public data set")
    c.add_argument("--camera", required=True, choices=["head", "fixed"])
    c.add_argument("--factory", required=True, help="a code")
    c.add_argument("--worker", required=True, help="a code, never a name")
    c.add_argument("--delete-after", help="the agreed date, such as 2027-06-30")
    c.add_argument("--sure", action="store_true", help="yes to every question about this video")
    c.add_argument("--who", default="", help="your initials, with --sure")
    c = command(learn, "learn", "Train on your labels and time the rest of the videos",
                uses="rounds dev")
    c.add_argument("job")
    c.add_argument("--method", choices=["step model", "matching", "long repeats"],
                   help="if left out: what the exam tested. Before an exam: the step model, or "
                        "the one for long repeats if they last a minute or more")
    c = command(ready, "ready", "What is still missing before the exam", json=True)
    c.add_argument("job")
    for name, words in (("learn", "to learn from"), ("tune", "for tuning"), ("exam", "for the "
                        "exam"), ("second", "labelled a second time")):
        c.add_argument(f"--{name}", type=int, help=f"ask for this many repeats {words}")
    c.add_argument("--who", default="", help="your initials, to change these numbers")
    c = command(exam, "exam", "Open the exam once: passed, not yet, or not suitable",
                uses="rounds dev")
    c.add_argument("job")
    c.add_argument("--sure", action="store_true", help="do not ask for the name of the job")
    c.add_argument("--allow-seen", action="store_true",
                   help="accept exam labels that were made after a model had run")
    c.add_argument("--anyway", action="store_true",
                   help="open it although the ready list is not complete")
    c = command(sheet, "sheet", "Write the sheet as .xlsx, .pdf, .html, .csv or .json")
    c.add_argument("job")
    c.add_argument("--out")
    c.add_argument("--form", help="an Excel form of your firm, with marks such as {mean_1}")
    c.add_argument("--force", action="store_true", help="replace a file of this name")
    _in_language(c)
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
    _in_language(c)
    c = command(compare, "compare", "Two studies side by side, with the range of the difference",
                json=True)
    for name in ("before", "after"):
        c.add_argument(name, help="job, job@1 for version 1, job~name for a stopwatch study, or "
                       "job#shift=early for the videos of one shift")
    c = command(stopwatch, "stopwatch", "Bring in times that were taken with a stopwatch")
    c.add_argument("job")
    c.add_argument("file", nargs="?", help="a CSV with a row for each repeat and a column with "
                   "seconds for each step")
    c.add_argument("--name")
    c.add_argument("--who", default="", help="your initials")
    c = command(rate, "rate", "Show or enter the rating and the allowance of each step")
    c.add_argument("job")
    c.add_argument("file", nargs="?", help="what this command shows, saved and changed by you")
    c.add_argument("--who", default="", help="your initials")
    c = command(retention, "retention", "List deletion dates, and what was deleted before",
                json=True)
    c.add_argument("--days", type=int, choices=range(1, 3651), metavar="1 to 3650",
                   help="keep videos this long, in place of 30 days")
    c.add_argument("--who", default="", help="your initials, with --days")
    c = command(held, "about", "Everything the study holds under one consent number")
    c.add_argument("consent")
    c.add_argument("--out", help="also write it to this file, to hand it over")
    c.add_argument("--force", action="store_true", help="replace a file of this name")
    c = command(forget, "forget", "Remove videos and labels for one consent number")
    c.add_argument("consent")
    c.add_argument("--video", type=int, help="only this one")
    c.add_argument("--who", help="your initials, for the record of the deletion")


def _prepared(c):
    """Options for a recording that is not used as it is."""
    c.add_argument("--more", action="store_true",
                   help="search harder, for dark pictures. It hides more by mistake")
    c.add_argument("--from", dest="start", type=float, default=0., help="first second to keep")
    c.add_argument("--to", dest="end", type=float, help="last second to keep")
    c.add_argument("--area", help="left,top,width,height in percent, to keep only this part")
    c.add_argument("--clock", type=float, default=1., help="real seconds in one second of the "
                   "video, such as 0.125 for slow motion. See docs/FILMING.md")
    c.add_argument("--clock-day", default="", help="when the clock of the camera was compared "
                   "with a stopwatch, such as 2026-12-31")


def _check(to):
    plain, command = to.plain, to.command
    command(doctor, "doctor", "Check Python, GPU, ffmpeg, disk and weights",
            uses="encoder weights", json=True)
    command(get_weights, "weights", "Get the video model from Meta, 5.2 GB, and keep 0.6 GB",
            uses="encoder")
    c = plain(get_detector, "detector", "Get the face detector that blurring needs, 0.2 MB")
    c.add_argument("--out", default="weights/yunet.onnx")
    c = command(features, "features", "Turn videos into features. Safe to stop and start again",
                uses="encoder weights dev batch")
    c.add_argument("videos", nargs="*", type=int)
    c.add_argument("--again", action="store_true", help="make them again, also if they are there")
    c = plain(blur, "blur", "Blur faces before import and strip sound and metadata")
    c.add_argument("file", help="original video outside the data folder")
    c.add_argument("--data", default="data")
    c.add_argument("--detector", default="weights/yunet.onnx", help="local YuNet ONNX model")
    _prepared(c)
    c = command(record, "record", "Record from a camera in your network for some minutes",
                uses="encoder weights dev batch")
    c.add_argument("address", help="such as rtsp://user:password@192.0.2.7/stream1. The password "
                   "is not kept")
    c.add_argument("--minutes", type=float, required=True)
    c.add_argument("--name", default="camera", help="name of the file")
    c.add_argument("--no-blur", action="store_true", help="only where nobody is in the picture")
    _prepared(c)
    c = command(join, "join", "Join the files of one recording that a camera cut into parts",
                uses="encoder weights dev batch")
    c.add_argument("files", nargs="+", help="copies in the folder raw, in the order of filming")
    c = command(blur_again, "blur-again", "Find copies that an older version blurred",
                uses="encoder weights dev batch")
    c.add_argument("--go", action="store_true", help="blur them again. All labels stay")
    c = command(cover, "cover", "Cover a face that the blur missed. All labels stay",
                uses="encoder weights dev batch")
    c.add_argument("file", help="name of the blurred copy, such as video.blurred.mp4")
    c.add_argument("--from", dest="start", type=float, required=True, help="first second")
    c.add_argument("--to", dest="end", type=float, required=True, help="last second")
    c.add_argument("--area", default="0,0,100,100",
                   help="left,top,width,height in percent. Left out: the whole picture")
    c.add_argument("--go", action="store_true", help="do it. Without this, it only checks")
    c = command(find, "find", "Tell which state of the study a printed sheet stands for")
    c.add_argument("mark", help="the letters at the foot of the sheet, such as 1A2B3-C4D5E")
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
    c = command(skips, "skips", "Was a step skipped? How often that question was right")
    c.add_argument("--use", type=float, help="ask only when the order without the step fits "
                   "better by more than this")
    c.add_argument("--who", default="", help="your initials, to change it")
    command(retire_exam, "retire-exam", "Move known exam repeats to learn").add_argument("job")
    c = command(bench, "bench", "Measure how fast this computer makes features", uses="dev")
    c.set_defaults(rounds=10)
    c.add_argument("--models", nargs="+", default=["vitb", "vitl"],
                   choices=["vitb", "vitl", "tiny"])
    c.add_argument("--batch", dest="batch_sizes", type=int, nargs="+", default=[1, 8])
    command(slim, "slim", "Keep only the part of the weights file that is used",
            uses="encoder weights")
    c = command(list_parts, "parts", "List every package and model inside, with its terms",
                uses="encoder")
    c.add_argument("--out", default="data/runs", help="folder for the two files")
    c.add_argument("--sale", action="store_true", help="fail while something is open")


def _research(to):
    plain, command = to.plain, to.command
    c = command(scout, "scout", "One contact sheet for each clip, to look for a good job")
    c.add_argument("files", nargs="+")
    c.add_argument("--every", type=float, default=2.0, help="seconds between two pictures")
    c = command(scan, "scan", "Check feature coverage and find unlabelled motion cycles",
                uses="encoder weights dev batch")
    c.add_argument("files", nargs="+")
    c = command(cameras, "cameras", "Compare two synchronised views using development labels",
                uses="rounds dev")
    c.add_argument("job")
    c.add_argument("head", type=int)
    c.add_argument("fixed", type=int)
    c = command(labels, "labels", "Prepare a local public-dataset annotation package")
    c.add_argument("job")
    c.add_argument("--dataset", required=True)
    c = plain(factory_split, "split", "Draw the split of 18, or of 23 to 28, factories once")
    c.add_argument("factories", nargs="+")
    c.add_argument("--out", default="splits/factories.json")
    c = command(benchmark, "benchmark", "Compare methods across held-out factories",
                uses="encoder rounds dev")
    c.add_argument("--split", default="splits/factories.json")
    c.add_argument("--method", choices=["matching", "average of matches", "step model"],
                   help="with calibrate: the method that did best on the tuning factories")
    c.add_argument("--part", choices=["tune", "calibrate", "exam"], default="tune")
    c = plain(paper, "paper", "Every table and figure of the paper from the saved results")
    c.add_argument("exam", nargs="?", help="data/runs/factories-exam-<commit>.json")
    c.add_argument("calibration", nargs="?", help="data/runs/factories-calibrate-<commit>.json")
    c.add_argument("--out", default="data/paper")
    c.add_argument("--made-up", action="store_true", help="try it on results drawn at random")
    c = command(selection, "selection", "Compare random and high-doubt labelling in simulation",
                uses="rounds dev")
    c.add_argument("--noise", type=float, default=1.25)
    c.add_argument("--jobs", type=int, default=5)
    c.set_defaults(rounds=100)
    c = command(curve, "curve", "What each label buys, on made-up jobs", uses="rounds dev")
    c.set_defaults(rounds=150)
    c.add_argument("--jobs", type=int, default=5)
    c.add_argument("--plot", help="save a chart as SVG")
    c.add_argument("--noise", type=float, default=1.0)


def parser():
    p = argparse.ArgumentParser(prog="stepclock", description="Times each step of a repeated job.",
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action=_Version, nargs=0, help="of Stepclock, Python and torch")
    p.add_argument("--in", dest="language_here", metavar="LANGUAGE",
                   help="what a command prints, such as de. Left out: as the computer")
    sub = p.add_subparsers(dest="command", metavar="command", required=True)
    add = _Groups(sub)
    for title, group in (("Every day", _every_day), ("With others", _to_others),
                         ("Check and repair", _check),
                         ("Research", _research)):
        add.begin(title)
        group(add)
    p.epilog = add.text() + "\n\nMore about one of them: stepclock ready --help"
    return p


def main(argv=None) -> int:
    global LANGUAGE
    for stream in (sys.stdout, sys.stderr):     # a folder may have letters that these cannot show
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    a = parser().parse_args(argv)
    LANGUAGE = known(a.language_here or os.environ.get("STEPCLOCK_LANGUAGE") or of_computer())
    try:
        return a.run(a) or 0
    except (ValueError, KeyError, OSError, RuntimeError) as e:
        why = e.args[0] if isinstance(e, KeyError) or e.args and isinstance(e.args[0], Said) else e
        put("stepclock:", why, file=sys.stderr)
        if (more := explain(why)) and more != why:
            put(more, file=sys.stderr)
    except subprocess.CalledProcessError as e:
        put("stepclock:", say("{program} failed", program=Path(e.cmd[0]).name), file=sys.stderr)
    finally:
        while OPEN:
            OPEN.pop().close()
    return 2


if __name__ == "__main__":
    sys.exit(main())

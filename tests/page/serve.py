"""A small made-up study for the page test. Prints the address when it is ready.

It stops when its input is closed. A signal would only reach the launcher of a Windows .venv.
"""
import re
import sys
import threading
from pathlib import Path

from stepclock import words

if sys.argv[3:] == ["dots"]:            # a made-up language in which every letter is a dot
    sys.path.insert(0, "scripts")
    from words import everything
    TEXTS = {k: "".join(p if p[:1] == "{" else re.sub(r"[^\W\d_]", "•", p)
                        for p in re.split(r"(\{[^{}]*\})", k)) for k in everything()[0]}
    words.languages = lambda: ("en", "xx")
    words.texts = lambda la: TEXTS if la == "xx" else {}
    words._file = lambda la: {"name": "•••", "machine": TEXTS, "comma": True} if la == "xx" else {}

from stepclock.app import arrivals, launch
from stepclock.app import work as at_work
from stepclock.app.work import Work
from stepclock.demo import draw
from stepclock.sheet import load, parse

root, port = Path(sys.argv[1]), int(sys.argv[2])
(root / "raw").mkdir(parents=True)
# Missing here, also where the program has one.
arrivals.DETECTOR = at_work.DETECTOR = str(root / "yunet.onnx")
work = Work(root, encoder="tiny")
if sys.argv[3:] != ["empty"]:           # the very first start has neither
    sheet = load("configs/jobs/made_up_box.yaml")
    if sys.argv[3:] == ["dots"]:        # what a person typed, in letters that are easy to tell
        greek = ("βήμα", "κουτί", "φύλλο", "πίσω", "τέλος")
        sheet = parse({"job": sheet.job, "version": 1, "repeat_starts": "αρχή", "steps": [
            {"id": i, "name": x, "ends": "φεύγει", "may_skip": i == 2}
            for i, x in enumerate(greek, 1)], "odd_when": ["πτώση"]})
    work.store.save_job(sheet)
    truth = draw(root / "raw" / "box.mp4", repeats=6, seed=4)
    video = work.add("raw/box.mp4", consent="made up", camera="fixed", factory="none", worker="w1")
    work.make_features(video)
    work.store.add_repeat(video, "made_up_box", truth[0], split="learn", who="AA")
server = launch.server(work, port)


def stop_with_the_test():
    sys.stdin.read()
    server.should_exit = True


threading.Thread(target=stop_with_the_test, daemon=True).start()
launch.run(server, lambda address: print(address, flush=True))

"""A small made-up study for the page test. Prints the address when it is ready."""
import sys
from pathlib import Path

from stepclock.app import launch
from stepclock.app.work import Work
from stepclock.demo import draw
from stepclock.sheet import load

root, port = Path(sys.argv[1]), int(sys.argv[2])
(root / "raw").mkdir(parents=True)
work = Work(root, encoder="tiny")
work.store.save_job(load("configs/jobs/made_up_box.yaml"))
truth = draw(root / "raw" / "box.mp4", repeats=6, seed=4)
video = work.add("raw/box.mp4", consent="made up", camera="fixed", factory="none", worker="w1")
work.make_features(video)
work.store.add_repeat(video, "made_up_box", truth[0], split="learn", who="AA")
launch.run(launch.server(work, port), port, lambda address: print(address, flush=True))

"""A small made-up study for the page test. Prints the address when it is ready.

It stops when its input is closed. A signal would only reach the launcher of a Windows .venv.
"""
import sys
import threading
from pathlib import Path

from stepclock.app import launch
from stepclock.app import work as at_work
from stepclock.app.work import Work
from stepclock.demo import draw
from stepclock.sheet import load

root, port = Path(sys.argv[1]), int(sys.argv[2])
(root / "raw").mkdir(parents=True)
at_work.DETECTOR = str(root / "yunet.onnx")     # missing here, also where the program has one
work = Work(root, encoder="tiny")
if sys.argv[3:] != ["empty"]:           # the very first start has neither
    work.store.save_job(load("configs/jobs/made_up_box.yaml"))
    truth = draw(root / "raw" / "box.mp4", repeats=6, seed=4)
    video = work.add("raw/box.mp4", consent="made up", camera="fixed", factory="none", worker="w1")
    work.make_features(video)
    work.store.add_repeat(video, "made_up_box", truth[0], split="learn", who="AA")
server = launch.server(work, port)


def stop_with_the_test():
    sys.stdin.read()
    server.should_exit = True


threading.Thread(target=stop_with_the_test, daemon=True).start()
launch.run(server, port, lambda address: print(address, flush=True))

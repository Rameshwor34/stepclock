"""Make a silent, face-blurred copy before adding any footage to the study."""
import os
import re
import threading
from collections import deque
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from itertools import chain
from pathlib import Path

import cv2
import numpy as np

from . import download, pictures
from .prepare import USUAL, filters, times_as
from .probe import about, fingerprint

# Raise VERSION when a change finds or hides faces differently. Each copy carries the number, so
# `stepclock blur-again` can find the older ones. LOOKS is a checksum of the two functions below:
# a test fails when they change and the number does not.
VERSION = 3
LOOKS = "d3cd3af0f590"
MARK = "Stepclock blur "
YUNET = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
YUNET_URL = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
             "face_detection_yunet/face_detection_yunet_2023mar.onnx")


SURE, MORE = .6, .3     # how sure the search is, usually and with "hide more by mistake"
HOLD = Fraction(1, 2)   # seconds that a face stays hidden before and after it was found
ROOM = 400e6            # bytes of pictures that wait for the half second after them
LOOK = 640      # the detector knows faces up to about 300 pixels, so it also sees a small copy


def fetch_detector(path) -> Path:
    """Get the face detector, a file of 0.2 MB. A file with another checksum is not kept."""
    with download.client() as web:
        return download.to_file(web, YUNET_URL, path, YUNET)


def detector(model, limit=SURE):
    """limit: how sure the search has to be. A lower one finds more faces in dark or distant
    pictures, and hides more that is none."""
    if not Path(model).is_file() or fingerprint(model) != YUNET:
        raise ValueError("the face detector is missing: expected the YuNet 2023mar weights. Run "
                         "`stepclock detector` to get them")
    mine = threading.local()            # each thread has its own net, because a net keeps its size

    def look(image):
        if not hasattr(mine, "net"):
            mine.net = cv2.FaceDetectorYN.create(str(model), "", (320, 320), limit)
        height, width = image.shape[:2]
        mine.net.setInputSize((width, height))
        _, faces = mine.net.detect(image)
        return np.empty((0, 4)) if faces is None else faces[:, :4]

    def boxes(image):
        """Small faces show in the full picture. A face that fills it shows only in a small one."""
        found = look(image)
        height, width = image.shape[:2]
        if max(height, width) <= LOOK:
            return found
        size = [max(1, round(n * LOOK / max(height, width))) for n in (width, height)]
        small = look(cv2.resize(image, size, interpolation=cv2.INTER_AREA))
        return np.vstack([found, small * np.tile(np.divide((width, height), size), 2)])

    return boxes


def _near(a, b, far=1.) -> bool:
    """Are these two boxes probably the same face? far: how many face sizes it may have moved."""
    size = max(a[2], a[3], b[2], b[3])
    return (abs(a[0] + a[2] / 2 - b[0] - b[2] / 2) <= far * size
            and abs(a[1] + a[3] / 2 - b[1] - b[3] / 2) <= far * size)


def _around(a, b):
    left, top = min(a[0], b[0]), min(a[1], b[1])
    return (left, top, max(a[0] + a[2], b[0] + b[2]) - left,
            max(a[1] + a[3], b[1] + b[3]) - top)


def carried(own, before, after) -> list:
    """The faces of one picture, and those that were there a moment before or come a moment later
    and that the search missed here. A face seen on both sides hides the whole way between.

    before, after: faces by picture, the nearest picture first. The nearest one counts for each
    face, so a face that moves does not leave a trail.
    """
    def lost(side):
        out: list = []
        for boxes in side:
            out += [b for b in boxes if not any(_near(b, o, 3.) for o in [*own, *out])]
        return out
    left, right = lost(before), lost(after)
    pairs = [(b, next((a for a in right if _near(a, b, 3.)), None)) for b in left]
    return [*own, *(b if a is None else _around(b, a) for b, a in pairs),
            *(a for a in right if not any(_near(a, b, 3.) for b in left))]


def steady(frames, detect):
    """(second, picture, how long it stays, boxes). The search runs in several threads while ffmpeg
    reads ahead, and each picture waits until the half second after it has been searched."""
    waiting: deque = deque()            # (second, picture, how long, boxes that will come)
    behind: deque = deque()             # (second, boxes)
    threads = max(1, min(8, (os.cpu_count() or 2) - 1))

    def ready():
        now, image, lasts, boxes = waiting.popleft()
        while behind and now - behind[0][0] > HOLD:
            behind.popleft()
        own = boxes.result()
        after = [f.result() for t, *_, f in waiting if t - now <= HOLD]
        out = carried(own, [bs for _, bs in reversed(behind)], after)
        behind.append((now, own))
        return now, image, lasts, out
    with ThreadPoolExecutor(threads) as pool:
        for now, image, lasts in frames:
            waiting.append((now, image, lasts, pool.submit(detect, image)))
            # A 4K picture has 25 MB, so a slow computer waits for fewer of them.
            while waiting and (now - waiting[0][0] > HOLD or len(waiting) * image.nbytes > ROOM):
                yield ready()
        while waiting:
            yield ready()


def obscure(image, boxes, margin=.35):
    """Expand each detection and discard fine detail before smoothing."""
    height, width = image.shape[:2]
    for x, y, w, h in boxes:
        left, top = max(0, int(x - w * margin)), max(0, int(y - h * margin))
        right = min(width, int(np.ceil(x + w * (1 + margin))))
        bottom = min(height, int(np.ceil(y + h * (1 + margin))))
        if right <= left or bottom <= top:
            continue
        face = image[top:bottom, left:right]
        small = cv2.resize(face, (5, 5), interpolation=cv2.INTER_AREA)
        face[:] = cv2.resize(cv2.GaussianBlur(small, (5, 5), 1), (right - left, bottom - top))


def made_by(path) -> int:
    """Which version blurred this copy. 0: before the copies carried a number."""
    return _mark(path)[0]


def _mark(path) -> tuple[int, int]:
    """(version, how often the picture was compressed). Another program may change the note."""
    found = re.fullmatch(MARK + r"(\d+)(?:, copy (\d+))?(?:, more)?", pictures.comment(path))
    return (int(found[1]), int(found[2] or 1)) if found else (0, 0)


def compressed(path) -> int:
    """How often Stepclock made these pictures again. Each time loses a little."""
    return _mark(path)[1]


def mark_of(files) -> str:
    """The note for one copy that is joined from these. The oldest of them counts."""
    marks = [_mark(f) for f in files]
    return (f"{MARK}{min(v for v, _ in marks)}, copy {max(n for _, n in marks)}"
            if all(v for v, _ in marks) else "Stepclock copy")


def check_areas(areas, seconds: float):
    """A typing error must not look like a covered face."""
    for start, end, (x, y, w, h) in areas:
        if not 0 <= start < end <= seconds + .5:
            raise ValueError(f"cannot cover {start} to {end} s: the video has {seconds:.1f} s, and "
                             "the end comes after the start")
        if not (0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0 and x + w <= 1.001
                and y + h <= 1.001):
            raise ValueError("cannot cover this area: it has to lie inside the picture and have a "
                             "size")


def blur_video(src, dst, model, areas=(), tell=lambda pictures: None, plan=USUAL,
               found=lambda second, boxes: None):
    """Decode one frame at a time. Only redacted frames reach the new file.

    areas: what a person covers, [(start, end, (left, top, width, height))]. Seconds count from the
    first picture like the labels, and the area is given as shares of the picture.
    plan: see prepare.py. Without hide the pictures are only cut, turned right and timed.
    found: hears for each picture where faces are hidden, as shares of the picture.
    """
    detect = (None if not plan.hide else detector(model, MORE) if plan.more else detector(model))
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.open("xb").close()              # never over a file that is there
    note = (f"{MARK}{VERSION}, copy {compressed(src) + 1}{', more' if plan.more else ''}"
            if detect else "Stepclock copy")
    try:
        with pictures.reading(src, filters(about(src), plan)) as frames:
            return _copy(frames, dst, detect, areas, tell, note, times_as(plan.clock), found)
    except BaseException:
        dst.unlink(missing_ok=True)
        raise


def _copy(frames, dst, detect, areas, tell, note="", clock=Fraction(1),
          found=lambda second, boxes: None):
    start = next(frames, None)
    if start is None:
        raise ValueError("no frames decoded")
    begin, (height, width) = start[0], start[1].shape[:2]
    if width % 2 or height % 2:
        raise ValueError("expected fixed, even frame dimensions")
    count, hits, again = 0, 0, 0

    def in_order():
        """Each picture once, with its second in the copy."""
        nonlocal again
        previous = Fraction(-1)
        for stamp, image, lasts in chain([start], frames):
            now = (stamp - begin) * clock
            if image.shape[:2] != (height, width):
                raise ValueError("expected fixed, even frame dimensions")
            if now <= previous:         # cheap cameras write the same time twice now and then
                again += 1
                continue
            previous = now
            yield now, image, lasts * clock
    every: Iterable = (steady(in_order(), detect) if detect
                       else ((*row, ()) for row in in_order()))
    with pictures.writing(dst, width, height, note) as write:
        for now, image, lasts, boxes in every:
            hits += int(len(boxes) > 0)
            found(float(now), [(x / width, y / height, w / width, h / height)
                               for x, y, w, h in boxes])
            obscure(image, boxes)
            obscure(image, [(x * width, y * height, w * width, h * height)
                            for since, end, (x, y, w, h) in areas if since <= now <= end], margin=0)
            write(now, image, lasts)
            count += 1
            tell(count)
        if again > max(1, .01 * count):
            raise ValueError("too many pictures of this video carry the time of the one before, "
                             "so no step in it can be timed")
    return count, hits

"""Make a silent, face-blurred copy before adding any footage to the study."""
from fractions import Fraction
from itertools import chain
from pathlib import Path

import cv2
import numpy as np

from . import download, pictures
from .probe import fingerprint

# Raise VERSION when a change finds or hides faces differently. Each copy carries the number, so
# `stepclock blur-again` can find the older ones. LOOKS is a checksum of the two functions below:
# a test fails when they change and the number does not.
VERSION = 2
LOOKS = "04ce860669bf"
MARK = "Stepclock blur "
YUNET = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
YUNET_URL = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
             "face_detection_yunet/face_detection_yunet_2023mar.onnx")


LOOK = 640      # the detector knows faces up to about 300 pixels, so it also sees a small copy


def fetch_detector(path) -> Path:
    """Get the face detector, a file of 0.2 MB. A file with another checksum is not kept."""
    with download.client() as web:
        return download.to_file(web, YUNET_URL, path, YUNET)


def detector(model):
    if not Path(model).is_file() or fingerprint(model) != YUNET:
        raise ValueError("the face detector is missing: expected the YuNet 2023mar weights. Run "
                         "`stepclock detector` to get them")
    net = cv2.FaceDetectorYN.create(str(model), "", (320, 320), .6)

    def look(image):
        height, width = image.shape[:2]
        net.setInputSize((width, height))
        _, faces = net.detect(image)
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
    said = pictures.comment(path)
    number = said.removeprefix(MARK) if said.startswith(MARK) else ""
    return int(number) if number.isdecimal() else 0     # another program may have changed the note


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


def blur_video(src, dst, model, areas=(), tell=lambda pictures: None):
    """Decode one frame at a time. Only redacted frames reach the new file.

    areas: what a person covers, [(start, end, (left, top, width, height))]. Seconds count from the
    first picture like the labels, and the area is given as shares of the picture.
    """
    detect = detector(model)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.open("xb").close()              # never over a file that is there
    try:
        with pictures.reading(src) as frames:
            return _copy(frames, dst, detect, areas, tell)
    except BaseException:
        dst.unlink(missing_ok=True)
        raise


def _copy(frames, dst, detect, areas, tell):
    start = next(frames, None)
    if start is None:
        raise ValueError("no frames decoded")
    begin, (height, width) = start[0], start[1].shape[:2]
    if width % 2 or height % 2:
        raise ValueError("expected fixed, even frame dimensions")
    count, hits, again, previous = 0, 0, 0, Fraction(-1)
    with pictures.writing(dst, width, height, f"{MARK}{VERSION}") as write:
        for stamp, image, lasts in chain([start], frames):
            now = stamp - begin
            if image.shape[:2] != (height, width):
                raise ValueError("expected fixed, even frame dimensions")
            if now <= previous:         # cheap cameras write the same time twice now and then
                again += 1
                continue
            boxes = detect(image)
            hits += int(len(boxes) > 0)
            obscure(image, boxes)
            obscure(image, [(x * width, y * height, w * width, h * height)
                            for since, end, (x, y, w, h) in areas if since <= now <= end], margin=0)
            write(now, image, lasts)
            count, previous = count + 1, now
            tell(count)
        if again > max(1, .01 * count):
            raise ValueError("too many pictures of this video carry the time of the one before, "
                             "so no step in it can be timed")
    return count, hits

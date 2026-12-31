"""Make a silent, face-blurred copy before adding any footage to the study."""
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np

from . import download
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
    with av.open(str(path)) as f:
        said = f.metadata.get("comment", "")
    return int(said.removeprefix(MARK)) if said.startswith(MARK) else 0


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


def blur_video(src, dst, model, areas=()):
    """Decode one frame at a time. Only redacted frames reach the new file.

    areas: what a person covers, [(start, end, (left, top, width, height))]. Seconds count from the
    first picture like the labels, and the area is given as shares of the picture.
    """
    detect = detector(model)
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with av.open(src) as source:
        if not source.streams.video:
            raise ValueError("no video stream")
        video = source.streams.video[0]
        handle = dst.open("xb")
        try:
            with handle, av.open(handle, "w", format="mp4") as output:
                output.metadata["comment"] = f"{MARK}{VERSION}"
                return _encode(source.decode(video), output, video.average_rate, detect, areas)
        except BaseException:
            dst.unlink(missing_ok=True)
            raise


def _encode(frames, output, rate, detect, areas):
    target = output.add_stream("libx264", rate=rate or 30, options={"preset": "veryfast"})
    codec = target.codec_context
    codec.pix_fmt = "yuv420p"
    clock = codec.time_base = Fraction(1, 90000)
    first, previous = None, -1
    count = hits = 0
    for frame in frames:
        if frame.pts is None:
            raise ValueError("video frame lacks a timestamp")
        stamp = frame.pts * frame.time_base
        image = frame.to_ndarray(format="bgr24")
        if frame.rotation:
            # Phone display transforms are lost when stripping metadata.
            image = np.ascontiguousarray(np.rot90(image, frame.rotation // 90))
        height, width = image.shape[:2]
        if first is None:
            first = stamp
            codec.width, codec.height = width, height
        if (width, height) != (codec.width, codec.height) or width % 2 or height % 2:
            raise ValueError("expected fixed, even frame dimensions")
        boxes = detect(image)
        hits += int(len(boxes) > 0)
        obscure(image, boxes)
        obscure(image, [(x * width, y * height, w * width, h * height)
                        for start, end, (x, y, w, h) in areas
                        if start <= stamp - first <= end], margin=0)
        clean = av.VideoFrame.from_ndarray(image, format="bgr24")
        clean.time_base = clock
        clean.pts = round((stamp - first) / clock)
        if clean.pts <= previous:
            raise ValueError("frame timestamps must increase")
        previous = clean.pts
        output.mux(target.encode(clean))
        count += 1
    if not count:
        raise ValueError("no frames decoded")
    output.mux(target.encode())
    return count, hits

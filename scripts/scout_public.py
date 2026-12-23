"""Fetch one pinned public example at a time. The source media stays in memory."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path

import httpx

from stepclock.ingest.blur import blur_video
from stepclock.ingest.cut import contact_sheet

REVISION = "8a136de2d005a7041d80d2f78ac0478ce5f2fb54"
BASE = f"https://huggingface.co/datasets/Voxel51/Egocentric_10K_subset/resolve/{REVISION}/data/"
HASHES = (
    "614a4f10bceb0eb1ee4a0e7f7db473ab84eb21f083f86b3cf1cf69b9acd64bec",
    "bff2e311233d15b52ba36891eeaaa2b86e106ff65501b40737d9d577a35e2882",
    "9f92b72ea57204cf554457853b790a56c004196bfb5d89d4411f2fb097fa1455",
    "634ab0c63f429b92e90e4d797203b4a5305264fd1af11adc3f73c1e4675ffe97",
    "b2848fa10b42833a8893038a460ece213f277c307fa5b12c34d6302f727b43e3",
    "89a5930390a20f851795a22d82bfa98ca0560caa9c12c55117263fb286eec13c",
    "57c9452683436330a8d5be10ced1cb20702af77da48aec4e3c23b4ad3be2208f",
    "1ab272f5ad5b0c3e889aa1bd8d712fa4290c1b37d4e03734be1b0d80fd2365d1",
)


def fetch(number, folder):
    name = f"factory051_worker{number:03d}_00010"
    dst = folder / "raw" / f"{name}.blurred.mp4"
    if dst.exists():
        raise FileExistsError(f"{dst} exists. Review it before proceeding.")
    print(f"Fetching {name}.mp4", flush=True)
    data = httpx.get(BASE + name + ".mp4", timeout=120, follow_redirects=True)
    data.raise_for_status()
    if hashlib.sha256(data.content).hexdigest() != HASHES[number - 1]:
        raise ValueError("unexpected file content for the pinned dataset revision")
    print("Blurring faces on this machine. This may take several minutes.", flush=True)
    frames, hits = blur_video(BytesIO(data.content), dst, "weights/yunet.onnx")
    print(f"{dst}: detections in {hits} of {frames} frames. Review for missed faces.")
    contact_sheet(dst, folder / f"{name}.jpg", every=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+", type=int, choices=range(1, 9))
    parser.add_argument("--data", type=Path, default=Path("data-scout"))
    args = parser.parse_args()
    for clip in args.clips:
        fetch(clip, args.data)

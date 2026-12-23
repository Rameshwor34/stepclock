"""Fetch public example clips and blur them. The source video stays in memory.

The open data set holds about 50 clips of 3 minutes for each of 8 workers in one factory.
"""
import argparse
import hashlib
import sys
from io import BytesIO
from pathlib import Path

from stepclock.ingest.blur import blur_video
from stepclock.ingest.cut import contact_sheet
from stepclock.ingest.download import client
from stepclock.ingest.download import fetch as download_file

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


def download(worker, clip, web):
    """One clip in memory, compared with the SHA-256 that belongs to it."""
    out = BytesIO()
    answers = download_file(web, f"{BASE}factory051_worker{worker:03d}_{clip:05d}.mp4", out)
    # Clip 10 of each worker is pinned here. For the others, the host names the hash it stores.
    known = HASHES[worker - 1] if clip == 10 else next(
        (r.headers["x-linked-etag"].strip('"') for r in answers if "x-linked-etag" in r.headers),
        None)
    if known is None:
        print("The host gave no hash, so only the fixed revision and HTTPS protect this file.")
    elif hashlib.sha256(out.getvalue()).hexdigest() != known:
        raise ValueError("the file differs from the one in the fixed data set revision")
    return out.getvalue()


def fetch(worker, clip, folder, web):
    name = f"factory051_worker{worker:03d}_{clip:05d}"
    dst = folder / "raw" / f"{name}.blurred.mp4"
    if dst.exists():
        print(f"{dst} is there already. Review it before you use it.")
        return
    print(f"Fetching {name}.mp4", flush=True)
    data = download(worker, clip, web)
    print("Blurring faces on this machine. This may take several minutes.", flush=True)
    frames, hits = blur_video(BytesIO(data), dst, "weights/yunet.onnx")
    print(f"{dst}: detections in {hits} of {frames} frames. Review for missed faces.")
    contact_sheet(dst, folder / f"{name}.jpg", every=2)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workers", nargs="+", type=int, choices=range(1, 9))
    parser.add_argument("--clips", nargs="+", type=int, default=[10], choices=range(52),
                        metavar="0..51", help="clips of one worker follow each other")
    parser.add_argument("--data", type=Path, default=Path("data-scout"))
    args = parser.parse_args(argv)
    failed = []
    with client() as web:
        for w in args.workers:
            for c in args.clips:
                try:
                    fetch(w, c, args.data, web)
                except (OSError, ValueError) as e:
                    print(f"Not fetched: {e}", flush=True)
                    failed.append(f"worker {w}, clip {c}")
    if failed:
        print(f"Missing: {'; '.join(failed)}. Run the same line again. Finished clips are kept.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

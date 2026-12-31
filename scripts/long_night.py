"""Does the program get through a long shift? It writes down time, memory and disk.

    python scripts/long_night.py D:\\clips --hours 3 --out night.csv

It goes through the videos of a folder again and again until the hours are full, in a study of its
own that it makes beside the table. Each video is blurred, copied for viewing and turned into
features, as on the page. Your study and the videos are only read. It ends by itself when the disk
is nearly full, and writes a line after each video, so a stop in between loses nothing.
"""
import argparse
import csv
import shutil
import sys
import time
from pathlib import Path

from stepclock.app.work import Work
from stepclock.features.bench import device
from stepclock.ingest.blur import blur_video
from stepclock.ingest.probe import probe

KINDS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts", ".webm"}
HEAD = ["video", "hours_so_far", "seconds_of_video", "blur_s", "features_s", "memory_mb",
        "gpu_memory_mb", "free_disk_gb"]
SPARE = 5e9             # bytes of disk that stay free


def memory() -> float:
    """Megabytes that this process holds now."""
    if sys.platform != "win32":
        import resource
        most = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss       # bytes on a Mac
        now = Path("/proc/self/statm")
        if now.exists():
            return int(now.read_text().split()[1]) * resource.getpagesize() / 1e6
        return most / (1e6 if sys.platform == "darwin" else 1e3)
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                    *((n, ctypes.c_size_t) for n in (
                        "peak", "now", "peak_paged", "paged", "peak_other", "other", "page_file",
                        "peak_page_file"))]
    row = Counters(size=ctypes.sizeof(Counters))
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(row), row.size):
        raise ctypes.WinError()
    return row.now / 1e6


def graphics() -> float:
    import torch
    return torch.cuda.memory_reserved() / 1e6 if torch.cuda.is_available() else 0.


def verdict(rows: list[dict]) -> str:
    """Memory after the first hour against memory at the end. A leak grows, a cache does not."""
    first = [r["memory_mb"] for r in rows if r["hours_so_far"] <= 1] or [rows[0]["memory_mb"]]
    grown = rows[-1]["memory_mb"] / max(first) - 1
    return (f"{rows[-1]['hours_so_far']:.2f} hours of video. Memory at the end is "
            f"{grown:+.0%} against the most in the first hour: "
            f"{'fine' if grown <= .1 else 'it grows, so something is not given back'}")


def night(files, hours: float, out: Path, encoder="vitl", dev="cpu", detector=None, tell=print):
    study, rows, seen = out.with_suffix(".study"), [], 0.
    work = Work(study, encoder=encoder, dev=dev)
    with out.open("w", newline="", encoding="utf-8") as f:
        table = csv.DictWriter(f, HEAD)
        table.writeheader()
        n = 0
        while seen < hours * 3600:
            file = files[n % len(files)]
            n += 1
            if shutil.disk_usage(out.parent).free < SPARE:
                tell("The disk is nearly full, so it stops here.")
                break
            long = probe(file).seconds
            raw = work.raw / f"{n:04d}.mp4"
            start = time.perf_counter()
            if detector:
                blur_video(file, raw, detector)
            else:
                shutil.copyfile(file, raw)
            blurred = time.perf_counter()
            v = work.add(f"raw/{raw.name}", consent="long-night", camera="fixed", factory="f1",
                         worker="w1")
            work.make_features(v)
            seen += long
            row = {"video": file.name, "hours_so_far": round(seen / 3600, 3),
                   "seconds_of_video": round(long, 1), "blur_s": round(blurred - start, 1),
                   "features_s": round(time.perf_counter() - blurred, 1),
                   "memory_mb": round(memory()), "gpu_memory_mb": round(graphics()),
                   "free_disk_gb": round(shutil.disk_usage(out.parent).free / 1e9, 1)}
            table.writerow(row)
            f.flush()
            rows.append(row)
            tell(f"{row['hours_so_far']:.2f} of {hours:g} hours, {row['memory_mb']} MB")
            work.store.forget("long-night", work.files_of, who="long night")
    work.close()
    return rows


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--hours", type=float, default=3)
    p.add_argument("--out", type=Path, default=Path("night.csv"))
    p.add_argument("--encoder", default="vitl")
    p.add_argument("--detector", default="weights/yunet.onnx")
    p.add_argument("--without-blur", action="store_true")
    a = p.parse_args(argv)
    files = sorted(f for f in a.folder.iterdir() if f.suffix.lower() in KINDS)
    if not files:
        print(f"{a.folder} holds no video", file=sys.stderr)
        return 1
    rows = night(files, a.hours, a.out, a.encoder, device(),
                 None if a.without_blur else a.detector)
    if not rows:
        return 1
    print(verdict(rows))
    print(f"{a.out} has a line for each video. The folder {a.out.with_suffix('.study')} can go.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

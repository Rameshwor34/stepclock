"""Blur a copy again when a newer version of the program finds more faces.

Labels are seconds from the first picture, and a new copy keeps every time stamp. So the labels,
the approval and an opened exam stay as they are. Everything that was made from the old pictures
is made again. It starts from the old copy, because the program never keeps the original.
"""
import os
from pathlib import Path

from ..ingest import blur
from ..ingest.probe import fingerprint, frame_times
from ..words import say
from .arrivals import DETECTOR
from .work import Work


def old_copies(work: Work) -> list[Path]:
    """Blurred copies in the data folder that an older version made, in the study or not yet."""
    return sorted(f for f in work.raw.glob("*.blurred.mp4") if blur.made_by(f) < blur.VERSION)


def blur_again(work: Work, file: Path, areas=()) -> tuple[int, int]:
    """(pictures, pictures with a face that the old copy still showed).

    areas: what a person covers in addition, as in blur_video.
    """
    if areas:
        times = frame_times(file)
        blur.check_areas(areas, times[-1] - times[0])
    row = next((v for v in work.store.videos() if work.root / v["path"] == file), None)
    new, viewing = work.new_copy(), work.new_copy().with_suffix(".mp4")
    try:
        counts = blur.blur_video(file, new, DETECTOR, areas)
        old_times, times = frame_times(file), frame_times(new)
        if len(times) != len(old_times) or any(
                abs((a - old_times[0]) - (b - times[0])) > .002 for a, b in zip(old_times, times)):
            raise ValueError(say("the new copy of {name} has another clock, so it was thrown away. "
                                 "The labels would not fit", name=file.name))
        if row:
            work.viewing_copy(new, viewing)
            _swap(work, row, new, viewing, file)
        else:
            os.replace(new, file)
    except PermissionError as e:                # Windows keeps a file that a player has open
        if row:
            work.try_features(row["id"])
        raise ValueError(say("{name} is open somewhere, perhaps in the player. Close it and try "
                             "again", name=file.name)) from e
    finally:
        new.unlink(missing_ok=True)
        viewing.unlink(missing_ok=True)
    if row:
        work.try_features(row["id"])            # a missing model must not stop the other copies
    return counts


def _swap(work: Work, row: dict, new: Path, viewing: Path, file: Path):
    """The file itself comes last. If this stops halfway, its old mark keeps it on the list."""
    with work.busy:                             # nobody makes features from the old pictures now
        os.replace(viewing, work.proxy_file(row["id"]))
        for f in work.made_from(row):
            f.unlink(missing_ok=True)
        os.replace(new, file)
        work.store.new_file(row["id"], fingerprint(file))


def all_again(work: Work, tell=lambda done, total: None) -> list[tuple[str, int, int]]:
    """[(name, pictures, pictures with a face)] for every old copy."""
    files, out = old_copies(work), []
    tell(0, len(files))
    for i, f in enumerate(files, 1):
        out.append((f.name, *blur_again(work, f)))
        tell(i, len(files))
    return out

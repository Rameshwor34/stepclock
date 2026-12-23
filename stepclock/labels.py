"""Create a local, inspectable annotation package for public research clips only."""
import re
from pathlib import Path


def package(store, job, dataset):
    if dataset not in ("Egocentric-10K", "Voxel51/Egocentric_10K_subset"):
        raise ValueError("label packages are limited to registered public research clips")
    sheet = store.job(job)
    clips = {}
    for video in store.videos():
        if video["consent"] != dataset:
            continue
        annotations = []
        for number in (1, 2):
            for key, r in store.repeats(video["id"], job, round=number, approved=1):
                info = store.repeat_row(key)
                if info["split"] == "exam" and info["source"] != "person":
                    raise ValueError("model-generated exam labels cannot be published")
                annotations.append({"round": number, "split": info["split"],
                                    "source": info["source"], "kind": r.kind,
                                    "reason": info["reason"], "start": r.start, "ends": r.ends})
        if annotations:
            name = Path(video["path"]).name.replace(".blurred.mp4", ".mp4")
            if not re.fullmatch(r"factory[0-9]+_worker[0-9]+_[0-9]+\.mp4", name):
                raise ValueError("expected an original public clip identifier")
            if name in clips:
                raise ValueError("duplicate public clip identifier")
            clips[name] = annotations
    if not clips:
        raise ValueError("no approved public labels for this job and dataset")
    if store.exam_seen_by_a_model(job):
        raise ValueError("exam labels made after training require review before release")
    return {"schema": 1, "dataset": dataset, "unit": "seconds", "sheet": sheet.as_dict(),
            "clips": clips}

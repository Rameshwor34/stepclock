import numpy as np
import pytest

from stepclock.app.work import Work
from stepclock.cameras import camera_gap
from stepclock.sheet import load
from stepclock.synthetic import made_up_features


def test_paired_experiment_uses_no_exam_labels_or_saved_models(tmp_path):
    work = Work(tmp_path, encoder="tiny")
    sheet = load("configs/jobs/made_up_box.yaml")
    work.store.save_job(sheet)
    x, truth = made_up_features(repeats=10, seed=2)
    for camera in ("head", "fixed"):
        v = work.store.add_video(path=camera, sha256=camera, fps=30, seconds=200, camera=camera,
                                 factory="f1", worker="w1", consent="synthetic")
        np.save(work.feature_file(v), x)
        for i, r in enumerate(truth):
            work.store.add_repeat(v, sheet.job, r, split="learn" if i < 4 else "tune")
    results = camera_gap(work, sheet.job, 1, 2, rounds=40)
    assert results["head"]["edge_gap_s"] == results["fixed"]["edge_gap_s"] == 0
    assert not work.store.runs(sheet.job) and not list(work.runs.iterdir())
    with pytest.raises(ValueError, match="head camera"):
        camera_gap(work, sheet.job, 2, 1, rounds=2)
    work.store.remove_repeat(1)
    with pytest.raises(ValueError, match="same number"):
        camera_gap(work, sheet.job, 1, 2, rounds=2)

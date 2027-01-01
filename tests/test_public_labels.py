"""The first test on real people, tried here with made-up ones and without the internet."""
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from stepclock import HZ, exam
from stepclock.ingest import download
from stepclock.synthetic import made_up_features

SPEC = importlib.util.spec_from_file_location("public_labels", Path("scripts/public_labels.py"))
public = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(public)


def lines(r, gap=.0):
    starts = [r.start, *(r.ends[k] + gap for k in range(1, public.STEPS))]
    return "\n".join(f"{k},{a:.2f},{r.ends[k]:.2f}" for k, a in enumerate(starts, 1))


def test_labels_become_one_repeat_and_a_gap_belongs_to_the_next_step():
    text = "\ufeff" + "\n".join(f"{k},{10 * k + 1}.5,{10 * k + 9}" for k in range(1, 10))
    r = public.labels(text)
    assert r.start == 11.5 and r.ends[1] == 19 and r.ends[9] == 99
    assert r.step_times()[2] == 10
    for bad in (text.replace("3,31.5,39", ""), text.replace("3,31.5,39", "3,31.5,28")):
        with pytest.raises(ValueError):
            public.labels(bad)


def test_nobody_teaches_and_tests():
    part = public.parts(range(1, 18))
    assert [list(part.values()).count(k) for k in ("learn", "tune", "exam")] == [5, 3, 9]
    assert set(public.parts([1, 2, 5, 9]).values()) == {"learn", "tune", "exam"}


def test_each_question_gets_its_numbers(monkeypatch):
    monkeypatch.setattr(exam, "TRIES", 1)          # one network, for speed
    monkeypatch.setattr(exam, "FOLDS", 0)
    monkeypatch.setattr(exam, "SIZES", exam.SIZES[:1])
    x, truth = made_up_features(repeats=24, steps=public.STEPS, noise=.4, seed=3)
    keys = [(p, g) for p in range(1, 13) for g in ("glove", "noglove")]
    files, rows, repeats = {}, {}, {}
    for key, r in zip(keys, truth):
        a = max(0, int(r.start * HZ) - 5)
        rows[key] = x[a:int(r.end * HZ) + 6]
        repeats[key] = public.labels(lines(public.Repeat(
            r.start - a / HZ, {k: e - a / HZ for k, e in r.ends.items()})))
        for c in ("cam1", "cam2"):
            files[*key, c] = ("", "", "")
    found = public.tests(files, lambda p, g, c, dark: rows[p, g], repeats, rounds=40)
    assert len(found) == 5
    main = found["the main test"]
    assert main["of"] == 8 and main["found"] >= 7 and main["learned_from"] == 10
    assert main["edge_median_s"] < .3 and main["whole_repeat_off_s"] < 1
    assert set(main["step_error_pct"]) == set(range(1, 10))
    assert found["learned without gloves, tested with gloves"]["of"] == 4


def test_the_whole_way_from_the_list_to_the_saved_numbers(ffmpeg_video, tmp_path, monkeypatch):
    film, store = ffmpeg_video("box.mp4", seconds=12), tmp_path / "there"
    store.mkdir()
    for p in range(1, 5):
        shutil.copyfile(film, store / f"{p:02d}_noglove_cam1_720.mp4")
        ends = 1 + np.cumsum(np.full(9, 1.)) + p / 50
        (store / f"{p:02d}_noglove.csv").write_text(
            lines(public.Repeat(1., dict(enumerate(ends.tolist(), 1)))))
    record = {"files": [{"key": f.name, "links": {"self": f.name}, "checksum":
                         "md5:" + hashlib.md5(f.read_bytes()).hexdigest()}      # noqa: S324
                        for f in store.iterdir()]}

    class Web:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def get(self, url):
            assert url == public.RECORD
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: record)
    monkeypatch.setattr(download, "client", Web)
    monkeypatch.setattr(download, "to_file", lambda web, a, path: shutil.copyfile(store / a, path))
    monkeypatch.setattr(public, "SAVED", tmp_path / "saved.json")
    assert public.main([str(tmp_path / "here"), "--encoder", "tiny", "--rounds", "5"]) == 0
    saved = json.loads(public.SAVED.read_text())["tiny"]
    assert saved["people"] == 4 and "the main test" in saved["tests"]
    assert "learned in good light, tested in darkened pictures" in saved["tests"]
    # A darkened video is ten times as large as the real one, and nobody needs it any more.
    assert len(list((tmp_path / "here").glob("*.mp4"))) == 4
    assert list((tmp_path / "here" / "feat").glob("*_dark.tiny.npy"))


def test_a_broken_download_is_thrown_away(tmp_path):
    with pytest.raises(ValueError, match="whole"):
        public.fetch(None, lambda web, a, path: path.write_bytes(b"half"), tmp_path, "a.mp4", "",
                     "0" * 32)
    assert not list(tmp_path.iterdir())

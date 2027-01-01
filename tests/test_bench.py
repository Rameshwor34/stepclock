from stepclock.features.bench import bench, doctor, minutes_per_hour
from stepclock.features.extract import Tiny


def test_minutes_for_one_hour_of_video():
    # 6,750 windows in an hour: 15 frames a second, one window every 8 frames
    assert minutes_per_hour(seconds_per_clip=.4) == 45


def test_bench_measures_a_real_run():
    r = bench(Tiny(), "tiny", batch=2, rounds=2, dev="cpu")
    assert r["seconds_per_clip"] > 0
    assert r["minutes_per_hour_of_video"] == minutes_per_hour(r["seconds_per_clip"])
    assert r["peak_gb"] is None         # only a GPU can tell


def test_doctor_lists_each_need_with_a_clear_answer(tmp_path):
    rows = {name: (ok, text) for name, ok, text in doctor(tmp_path / "vitl.pt", tmp_path)}
    assert rows["ffmpeg"][0] is True
    assert rows["weights"][0] is False and "from Meta: https" in rows["weights"][1]
    # Some computers with Windows also say whether the disk is encrypted.
    assert set(rows) - {"disk protection"} == {"python", "torch", "gpu", "ffmpeg", "disk",
                                               "weights"}

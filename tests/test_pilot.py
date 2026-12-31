"""Is the tool as good as the stopwatch? 'The means are within 5%' does not show that."""
import numpy as np
import pytest

from stepclock import cli
from stepclock.pilot import agreement, compare_watch, pdf, said, set_limit, t95, table
from stepclock.repeats import Repeat
from stepclock.sheet import parse


def test_student_t_is_right():
    for df, known in ((5, 2.0150), (10, 1.8125), (19, 1.7291), (39, 1.6849), (200, 1.6525)):
        assert t95(df) == pytest.approx(known, abs=2e-3)


def share_accepted(true_ratio, pairs, spread=.1, studies=2000):
    r = np.random.default_rng(3)
    watch = 20 * np.exp(r.normal(0, .1, (studies, pairs)))
    timed = watch * true_ratio * np.exp(r.normal(0, spread, (studies, pairs)))
    return np.mean([agreement(a, b)["proven"] for a, b in zip(timed, watch)])


def test_a_tool_that_is_5_percent_wrong_is_rarely_accepted():
    # The old rule, 'the difference of the means is at most 5%', accepts it half the time.
    assert share_accepted(1.05, 40) < .07
    assert share_accepted(.95, 40) < .07


def test_a_right_tool_passes_with_40_cycles_and_often_fails_with_20():
    assert share_accepted(1.0, 40) > .8 > .5 > share_accepted(1.0, 20)


def test_the_range_is_calculated_from_pairs():
    r = agreement([10.1, 20.6, 15.3, 12.0], [10, 20, 15, 12])
    d = np.log([1.01, 1.03, 1.02, 1.0])
    half = 2.353 * d.std(ddof=1) / 2
    assert r["difference_pct"] == pytest.approx(100 * (np.exp(d.mean()) - 1))
    assert r["range_pct"] == [pytest.approx(100 * (np.exp(d.mean() + s * half) - 1), abs=.01)
                              for s in (-1, 1)]


def test_two_equal_lists_are_proven_and_one_pair_proves_nothing():
    assert agreement([10, 11, 12], [10, 11, 12])["proven"]
    one = agreement([10], [10])
    assert one["range_pct"] is None and not one["proven"]


def test_errors_that_come_in_runs_prove_less():
    """Forty cycles in a row are no forty separate proofs when slow ones come together."""
    r = np.random.default_rng(5)
    alone = r.normal(0, .1, 40)
    alone -= alone.mean()
    runs = np.sort(alone)                                   # the same errors, side by side
    watch = np.full(40, 20.)
    a, b = (agreement(watch * np.exp(e), watch) for e in (alone, runs))
    assert a["difference_pct"] == pytest.approx(b["difference_pct"])
    assert np.ptp(b["range_pct"]) > 2 * np.ptp(a["range_pct"])
    assert a["proven"] and not b["proven"]


@pytest.fixture
def piloted(tmp_path):
    from stepclock.app.db import Store
    store = Store(tmp_path / "labels" / "s.sqlite")
    store.save_job(parse({"job": "box", "version": 1, "repeat_starts": "a hand", "steps": [
        {"id": 1, "name": "take", "ends": "it lies"}, {"id": 2, "name": "fold", "ends": "shut"}]}))
    v = store.add_video(path="a.mp4", sha256="1" * 64, fps=30, seconds=900, camera="fixed",
                        factory="f", worker="w", consent="c")
    ids = [store.add_repeat(v, "box", Repeat(20 * n, {1: 20 * n + 5, 2: 20 * n + 19}), who="me")
           for n in range(41)]
    store.approve_job("box", "QA")
    return store, v, ids, tmp_path


def test_each_step_is_compared_as_well(piloted):
    """The whole cycle is right and both steps are wrong. A buyer needs the steps."""
    store, v, ids, tmp = piloted
    lines = ["repeat,step,seconds"]
    for i in ids[:40]:
        lines += [f"{i},,20", f"{i},1,6", f"{i},2,13"]
    (tmp / "w.csv").write_text("\n".join(lines))
    r = compare_watch(store, "box", v, tmp / "w.csv")
    assert r["pilot_target_met"]
    assert [(s["step"], said(s)) for s in r["steps"]] == [(1, "differs"), (2, "differs")]
    text = table(r)
    assert "1  take" in text and "-16.7%" in text and "Whole cycle" in text
    assert pdf(r, "box").startswith(b"%PDF")
    (tmp / "w.csv").write_text(f"repeat,step,seconds\n{ids[0]},7,3\n")
    with pytest.raises(ValueError, match="no step 7"):
        compare_watch(store, "box", v, tmp / "w.csv")


def test_the_limit_is_written_down_with_its_day_and_a_later_change_shows(piloted):
    store, v, ids, tmp = piloted
    (tmp / "w.csv").write_text("repeat,seconds\n" + "".join(f"{i},20.6\n" for i in ids[:40]))
    set_limit(store, 2, "QA")
    first = compare_watch(store, "box", v, tmp / "w.csv")
    assert first["limit_pct"] == 2 and first["limit_set"] and not first["pilot_target_met"]
    assert not first["limit_changed_after_a_result"]
    set_limit(store, 5, "QA")
    second = compare_watch(store, "box", v, tmp / "w.csv")
    assert second["pilot_target_met"] and second["limit_changed_after_a_result"]
    assert "changed after an earlier result" in table(second)
    for wrong in (0, -1, 40, float("nan")):
        with pytest.raises(ValueError, match="percent"):
            set_limit(store, wrong, "QA")


def test_the_command_prints_a_table_and_writes_a_page(tmp_path, piloted, capsys):
    store, v, ids, tmp = piloted
    store.close()                       # Windows renames no file that is open
    (tmp / "labels" / "s.sqlite").rename(tmp / "labels" / "stepclock.sqlite")
    (tmp / "w.csv").write_text("repeat,seconds\n" + "".join(f"{i},20\n" for i in ids[:40]))
    args = ["pilot", "box", str(v), str(tmp / "w.csv"), "--data", str(tmp), "--encoder", "tiny"]
    assert not cli.main([*args, "--out", str(tmp / "p.pdf")])
    out = capsys.readouterr().out
    assert "agrees" in out and "{" not in out and (tmp / "p.pdf").exists()
    assert not cli.main([*args, "--json"])
    assert '"pilot_target_met": true' in capsys.readouterr().out

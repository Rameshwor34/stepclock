from pathlib import Path

import pytest

from stepclock.sheet import SheetError, load, parse

JOBS = Path(__file__).parent.parent / "configs" / "jobs"


def raw(**change):
    d = {"job": "a_job", "version": 1, "repeat_starts": "touch",
         "steps": [{"id": 1, "name": "A", "ends": "x"},
                   {"id": 2, "name": "B", "ends": "y", "may_skip": True}]}
    return d | change


def test_reads_the_example_sheet():
    s = load(JOBS / "pack_shirt.yaml")
    assert (s.job, s.version, len(s.steps)) == ("pack_shirt", 1, 5)
    assert s.steps[3].name == "Fold the opening"
    assert "drops an item" in s.odd_when


def test_required_steps_leave_out_the_ones_that_may_be_skipped():
    assert parse(raw()).required == {1}


@pytest.mark.parametrize("change, word", [
    ({"steps": [{"id": 1, "name": "A", "ends": "x"}, {"id": 3, "name": "B", "ends": "y"}]}, "1, 2"),
    ({"steps": [{"id": 1, "name": "A", "ends": " "}]}, "ends"),
    ({"steps": []}, "step"),
    ({"version": 0}, "version"),
    ({"job": "../up"}, "job"),
])
def test_refuses_a_sheet_that_would_give_bad_labels(change, word):
    with pytest.raises(SheetError, match=word):
        parse(raw(**change))

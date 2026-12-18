from trainer.ui.trend import Trend


def test_window_keeps_last_n():
    t = Trend(window=3)
    for v in range(5):
        t.push(v, 100)
    assert list(t.values) == [2, 3, 4]
    assert list(t.targets) == [100, 100, 100]


def test_smoothing_and_gap_reset():
    t = Trend(smooth_s=3)
    for v in (100, 200, 300):
        t.push(v)
    assert t.values[-1] == 200
    t.push(None)
    assert t.values[-1] is None
    t.push(50)
    assert t.values[-1] == 50  # no averaging across the dropout


def test_y_range_centred_on_target_with_minimum():
    t = Trend(min_half_range=40)
    t.push(200, 200)
    lo, hi = t.y_range()
    assert (lo + hi) / 2 == 200 and hi - lo >= 80
    t.push(100, 200)
    lo, hi = t.y_range()
    assert lo < 100 and hi > 300  # symmetric around target, fits the dip


def test_y_range_without_target_or_data():
    t = Trend(min_half_range=10)
    assert t.y_range() is None
    t.push(None)
    assert t.y_range() is None
    t.push(140)
    t.push(150)
    lo, hi = t.y_range()
    assert lo < 140 and hi > 150 and (lo + hi) / 2 == 145

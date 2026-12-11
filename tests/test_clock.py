from __future__ import annotations

from trainer.workout.clock import TickClock


def test_one_tick_per_second():
    c = TickClock()
    c.reset(100.0)
    assert [c.due(100.0 + s) for s in (1.0, 2.0, 3.0)] == [1, 1, 1]


def test_jitter_does_not_drop_or_double_seconds():
    c = TickClock()
    c.reset(0.0)
    times = [0.995, 2.004, 2.998, 4.01, 4.99]
    assert sum(c.due(t) for t in times) == 5
    assert all(c.due(t) in (0, 1) for t in [5.99, 7.0])


def test_catches_up_after_a_stall():
    c = TickClock()
    c.reset(0.0)
    assert c.due(1.0) == 1
    assert c.due(96.0) == 95
    assert c.due(97.0) == 1


def test_early_fire_waits_for_the_next_tick():
    c = TickClock()
    c.reset(0.0)
    assert c.due(0.3) == 0
    assert c.due(1.0) == 1


def test_reset_discards_paused_time():
    c = TickClock()
    c.reset(0.0)
    c.due(10.0)
    c.reset(500.0)  # was paused
    assert c.due(501.0) == 1

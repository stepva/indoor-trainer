from __future__ import annotations

import pytest

from trainer.physics import DEFAULT_MASS_KG, virtual_speed_kph
from trainer.recording.recorder import Recorder


@pytest.mark.parametrize("power", [None, 0, -50])
def test_no_power_no_speed(power):
    assert virtual_speed_kph(power) == 0.0


def test_typical_speed():
    assert 30.0 < virtual_speed_kph(200) < 36.0


def test_monotonic_in_power():
    speeds = [virtual_speed_kph(p) for p in range(10, 1500, 10)]
    assert speeds == sorted(speeds)


def test_solution_satisfies_power_equation():
    v = virtual_speed_kph(250) / 3.6
    p = (0.5 * 1.225 * 0.30 * v**3 + 0.005 * DEFAULT_MASS_KG * 9.81 * v) / 0.98
    assert p == pytest.approx(250, abs=0.1)


def test_parameters_move_speed_the_right_way():
    base = virtual_speed_kph(200)
    assert virtual_speed_kph(200, cda=0.25) > base
    assert virtual_speed_kph(200, mass_kg=100) < base
    assert virtual_speed_kph(200, crr=0.008) < base


def test_recorder_integrates_distance_from_power():
    rec = Recorder(physics={"mass_kg": 75.0})
    rec.start()
    rec.last_power = 200
    rec.last_cadence = 89.7
    rec.last_hr = 150
    rec.current_target_w = 200
    rec.current_step_idx = 2
    for _ in range(10):
        r = rec.tick()
    speed = virtual_speed_kph(200, mass_kg=75.0)
    assert r.t_s == 10.0
    assert r.speed_kph == pytest.approx(speed)
    assert r.distance_m == pytest.approx(speed / 3.6 * 10)
    assert (r.cadence_rpm, r.hr_bpm, r.target_w, r.step_idx) == (89, 150, 200, 2)
    assert len(rec.records) == 10


def test_recorder_records_gaps_as_none():
    rec = Recorder()
    rec.start()
    r = rec.tick()
    assert r.power_w is None and r.cadence_rpm is None and r.speed_kph == 0.0

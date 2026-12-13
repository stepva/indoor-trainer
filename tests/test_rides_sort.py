from trainer.recording.results import RideResult
from trainer.ui.rides_view import SORTS, ride_matches, sort_rides


def _ride(t: float, name: str = "Ride", *, power: int | None = 200, hr: int | None = 140) -> RideResult:
    return RideResult(
        started_at_unix=t,
        workout_name=name,
        duration_s=int(t),
        distance_m=t * 10,
        avg_power_w=power,
        avg_hr_bpm=hr,
        best_1min_w=power,
        ftp_estimate_w=None,
    )


def test_default_date_is_newest_first():
    rides = [_ride(1), _ride(3), _ride(2)]
    assert [r.started_at_unix for r in sort_rides(rides, "date")] == [3, 2, 1]
    assert [r.started_at_unix for r in sort_rides(rides, "date", reverse=True)] == [1, 2, 3]


def test_name_sort_ascending_ties_newest_first():
    rides = [_ride(1, "b"), _ride(2, "A"), _ride(3, "b")]
    assert [(r.workout_name, r.started_at_unix) for r in sort_rides(rides, "name")] == [
        ("A", 2),
        ("b", 3),
        ("b", 1),
    ]


def test_missing_values_sort_last_both_directions():
    rides = [_ride(1, hr=None), _ride(2, hr=150), _ride(3, hr=120)]
    assert [r.avg_hr_bpm for r in sort_rides(rides, "avg_hr")] == [150, 120, None]
    assert [r.avg_hr_bpm for r in sort_rides(rides, "avg_hr", reverse=True)] == [120, 150, None]
    rides = [_ride(1, power=None), _ride(2, power=250)]
    assert [r.avg_power_w for r in sort_rides(rides, "avg_power", reverse=True)] == [250, None]


def test_every_sort_key_works():
    rides = [_ride(1, power=None, hr=None), _ride(2)]
    for key in SORTS:
        assert len(sort_rides(rides, key)) == 2


def test_search_matches_all_words_in_name():
    r = _ride(1, "4x8 Threshold Intervals")
    assert ride_matches(r, "")
    assert ride_matches(r, "thresh")
    assert ride_matches(r, "INTERVALS 4x8")
    assert not ride_matches(r, "threshold vo2")

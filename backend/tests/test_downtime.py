"""Downtime on operating hours (pure functions) and the three settings that drive it."""
from datetime import datetime, timezone

import pytest

from app.services.downtime import downtime_minutes, episode_downtime_minutes, is_below_advisory
from app.services.runtime_settings import OperatingHours, operating_hours_from

H = OperatingHours(480, 1380)  # 08:00-23:00 Tehran
TEH_OFFSET_MIN = 210  # Asia/Tehran is UTC+03:30 since the 2022 DST abolition (tests use dates after it)


def teh(y, mo, d, hh, mm=0):
    """A Tehran wall-clock time as an aware UTC datetime (UTC+03:30, no DST in the tested dates)."""
    from datetime import timedelta
    return datetime(y, mo, d, hh, mm, tzinfo=timezone.utc) - timedelta(minutes=TEH_OFFSET_MIN)


def test_supervisor_example_19_hours():
    assert downtime_minutes(teh(2026, 12, 1, 11), teh(2026, 12, 2, 15), H) == 19 * 60


def test_inside_one_day():
    assert downtime_minutes(teh(2026, 12, 1, 9), teh(2026, 12, 1, 10, 30), H) == 90


def test_entirely_outside_hours_is_zero():
    assert downtime_minutes(teh(2026, 12, 1, 23, 30), teh(2026, 12, 2, 7, 30), H) == 0


def test_start_before_and_end_after_the_window_is_clipped_to_the_window():
    assert downtime_minutes(teh(2026, 12, 1, 6), teh(2026, 12, 1, 23, 59), H) == 15 * 60


def test_many_full_days():
    assert downtime_minutes(teh(2026, 12, 1, 0), teh(2026, 12, 4, 0), H) == 3 * 15 * 60


def test_crossing_midnight_counts_both_sides_only_inside_hours():
    assert downtime_minutes(teh(2026, 12, 1, 22), teh(2026, 12, 2, 9), H) == 60 + 60


def test_end_of_day_1440_means_midnight_and_zero_length_hours_are_not_possible():
    full = OperatingHours(0, 1440)
    assert downtime_minutes(teh(2026, 12, 1, 12), teh(2026, 12, 2, 12), full) == 24 * 60


def test_empty_and_reversed_spans_are_zero_never_negative():
    t = teh(2026, 12, 1, 10)
    assert downtime_minutes(t, t, H) == 0
    assert downtime_minutes(teh(2026, 12, 1, 12), teh(2026, 12, 1, 10), H) == 0


def test_naive_datetimes_are_read_as_utc():
    naive_start, naive_end = teh(2026, 12, 1, 9).replace(tzinfo=None), teh(2026, 12, 1, 10).replace(tzinfo=None)
    assert downtime_minutes(naive_start, naive_end, H) == 60


def test_hours_are_a_parameter_not_a_constant():
    night = OperatingHours(0, 360)  # 00:00-06:00
    assert downtime_minutes(teh(2026, 12, 1, 1), teh(2026, 12, 1, 3), night) == 120
    assert downtime_minutes(teh(2026, 12, 1, 1), teh(2026, 12, 1, 3), H) == 0


def test_clip_window_keeps_only_the_inside_part():
    start, end = teh(2026, 12, 1, 9), teh(2026, 12, 3, 10)  # 14h + 15h + 2h
    assert downtime_minutes(start, end, H) == (14 + 15 + 2) * 60
    assert downtime_minutes(start, end, H, clip_from=teh(2026, 12, 2, 0), clip_to=teh(2026, 12, 3, 0)) == 15 * 60
    assert downtime_minutes(start, end, H, clip_from=teh(2026, 12, 5, 0)) == 0  # window after the episode


def test_open_episode_is_measured_up_to_the_injected_now_and_closed_ignores_now():
    start, now = teh(2026, 12, 1, 11), teh(2026, 12, 1, 13)
    assert episode_downtime_minutes(start, None, now, H) == 120
    assert episode_downtime_minutes(start, teh(2026, 12, 1, 12), now, H) == 60  # `now` is ignored when closed
    assert episode_downtime_minutes(start, None, teh(2026, 12, 1, 10), H) == 0  # now before start


@pytest.mark.parametrize("minutes,advisory,expected", [(10, 20, True), (20, 20, False), (45, 20, False), (5, 0, False)])
def test_advisory_threshold(minutes, advisory, expected):
    from datetime import timedelta
    start = teh(2026, 12, 1, 9)
    assert is_below_advisory(start, start + timedelta(minutes=minutes), advisory) is expected


def test_a_bad_pair_falls_back_to_the_defaults():
    assert operating_hours_from(600, 600) == OperatingHours(480, 1380)
    assert operating_hours_from(900, 600) == OperatingHours(480, 1380)
    assert operating_hours_from(540, 1200) == OperatingHours(540, 1200)

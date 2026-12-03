"""Unit tests for Jalali/Gregorian/Hijri calendar math and offline calendar DB."""

from __future__ import annotations

import datetime as dt

import pytest

from chandome.core.calendar_math import (
    days_until_nowruz,
    gregorian_to_hijri_tabular,
    gregorian_to_jalali,
    hijri_to_gregorian_tabular,
    is_jalali_leap,
    jalali_day_of_year,
    jalali_month_days,
    jalali_to_gregorian,
    persian_weekday_name,
    sat_first_weekday_index,
    season_for_jalali_month,
    to_ascii_digits,
    to_persian_digits,
)
from chandome.core.iran_calendar_db import (
    build_offline_day_snapshot,
    build_offline_month_calendar,
)
from chandome.core.models import CalendarDate


class TestCalendarMath:
    def test_1403_leap_year_and_nowruz_1404(self) -> None:
        assert is_jalali_leap(1403) is True
        assert is_jalali_leap(1404) is False
        assert is_jalali_leap(1405) is False
        assert jalali_month_days(1403, 12) == 30
        assert jalali_month_days(1404, 12) == 29

        assert gregorian_to_jalali(dt.date(2025, 3, 20)) == CalendarDate(1403, 12, 30)
        assert gregorian_to_jalali(dt.date(2025, 3, 21)) == CalendarDate(1404, 1, 1)
        assert jalali_to_gregorian(CalendarDate(1403, 12, 30)) == dt.date(2025, 3, 20)
        assert jalali_to_gregorian(CalendarDate(1405, 9, 11)) == dt.date(2026, 12, 2)

    @pytest.mark.parametrize(
        ("g_date", "expected_j"),
        [
            (dt.date(2026, 12, 2), CalendarDate(1405, 9, 11)),
            (dt.date(2026, 3, 21), CalendarDate(1405, 1, 1)),
            (dt.date(2026, 3, 20), CalendarDate(1404, 12, 29)),
            (dt.date(2000, 1, 1), CalendarDate(1378, 10, 11)),
        ],
    )
    def test_roundtrip_jalali_gregorian(self, g_date: dt.date, expected_j: CalendarDate) -> None:
        j = gregorian_to_jalali(g_date)
        assert j == expected_j
        assert jalali_to_gregorian(j) == g_date

    def test_tabular_hijri_roundtrip(self) -> None:
        g = dt.date(2026, 12, 2)
        h = gregorian_to_hijri_tabular(g)
        assert h.is_valid()
        assert hijri_to_gregorian_tabular(h) == g

    def test_day_of_year_and_nowruz_countdown(self) -> None:
        assert jalali_day_of_year(CalendarDate(1405, 1, 1)) == 1
        assert days_until_nowruz(CalendarDate(1405, 1, 1)) == 0
        assert jalali_day_of_year(CalendarDate(1405, 9, 11)) == 257
        assert days_until_nowruz(CalendarDate(1405, 9, 11)) == 365 - 257 + 1

    def test_weekday_and_digits(self) -> None:
        wed = dt.date(2026, 12, 2)
        assert persian_weekday_name(wed) == "چهارشنبه"
        assert sat_first_weekday_index(dt.date(2026, 11, 28)) == 0
        assert sat_first_weekday_index(dt.date(2026, 12, 4)) == 6
        assert to_persian_digits("1405/09/11") == "۱۴۰۵/۰۹/۱۱"
        assert to_ascii_digits("١٤٤٨/٠٦/٢٢ ۱۴۰۵") == "1448/06/22 1405"

    def test_seasons(self) -> None:
        assert season_for_jalali_month(1) == ("spring", "بهار")
        assert season_for_jalali_month(5) == ("summer", "تابستان")
        assert season_for_jalali_month(9) == ("autumn", "پاییز")
        assert season_for_jalali_month(11) == ("winter", "زمستان")


class TestOfflineCalendarDb:
    def test_build_offline_snapshot_normal_day(self) -> None:
        snap = build_offline_day_snapshot(dt.date(2026, 12, 2))
        assert snap.jalali == CalendarDate(1405, 9, 11)
        assert snap.weekday_name == "چهارشنبه"
        assert snap.season_key == "autumn"
        assert snap.zodiac_name_fa == "قوس"
        assert snap.is_holiday is False
        assert snap.from_api is False

    def test_build_offline_snapshot_nowruz_and_friday(self) -> None:
        nowruz = build_offline_day_snapshot(dt.date(2026, 3, 21))
        assert nowruz.is_holiday is True
        assert any(occ.is_holiday for occ in nowruz.occasions)

        friday = build_offline_day_snapshot(dt.date(2026, 12, 4))
        assert friday.is_friday is True
        assert friday.is_holiday is True

    def test_offline_month_calendar_grid(self) -> None:
        month = build_offline_month_calendar(1405, 9, today_g=dt.date(2026, 12, 2))
        assert month.month_name == "آذر"
        assert len(month.cells) in (35, 42)
        in_month = [c for c in month.cells if c.is_current_month]
        assert len(in_month) == 30
        today_cells = [c for c in month.cells if c.is_today]
        assert len(today_cells) == 1
        assert today_cells[0].jalali == CalendarDate(1405, 9, 11)

"""Regression coverage for year retries and cached today markers."""

from __future__ import annotations

import datetime as dt
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from chandome.core.models import CalendarDate, DaySnapshot, MonthCalendar, MonthDayCell, Occasion
from chandome.data import timeir_client
from chandome.data.timeir_client import CalendarService


def _month() -> MonthCalendar:
    old = MonthDayCell(
        jalali=CalendarDate(1405, 9, 11),
        gregorian=CalendarDate(2026, 12, 2),
        hijri=CalendarDate(1448, 6, 22),
        is_current_month=True,
        is_today=True,
        is_friday=False,
        is_holiday=False,
        occasions=(Occasion("Old occasion"),),
    )
    new = replace(
        old,
        jalali=CalendarDate(1405, 9, 12),
        gregorian=CalendarDate(2026, 12, 3),
        hijri=CalendarDate(1448, 6, 23),
        is_today=False,
        occasions=(Occasion("New occasion"),),
    )
    return MonthCalendar(1405, 9, "Azar", (old, new), from_api=True)


def _snapshot() -> DaySnapshot:
    return DaySnapshot(
        jalali=CalendarDate(1405, 9, 12),
        gregorian=CalendarDate(2026, 12, 3),
        hijri=CalendarDate(1448, 6, 23),
        jalali_month_name="Azar",
        gregorian_month_name_fa="December",
        gregorian_month_name_en="December",
        hijri_month_name="Jumada",
        weekday_name="Thursday",
        season_key="autumn",
        season_name_fa="Autumn",
        zodiac_name_fa="Sagittarius",
        is_holiday=False,
        is_friday=False,
        day_of_year=258,
        days_in_year=365,
        days_to_nowruz=108,
    )


def test_cached_today_marker_preserves_official_data() -> None:
    cached = _month()
    updated = cached.with_today(CalendarDate(2026, 12, 3))
    assert [cell.is_today for cell in cached.cells] == [True, False]
    assert [cell.is_today for cell in updated.cells] == [False, True]
    assert updated.from_api
    assert updated.cells[0].occasions == cached.cells[0].occasions
    assert updated.cells[1].occasions == cached.cells[1].occasions
    assert updated.with_today(CalendarDate(2026, 12, 3)) is updated
    assert not any(cell.is_today for cell in updated.with_today(CalendarDate(2027, 1, 1)).cells)


def test_service_refreshes_cached_today_without_network(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    snapshot = _snapshot()
    monkeypatch.setattr(timeir_client, "build_offline_day_snapshot", lambda *_: snapshot)
    monkeypatch.setattr(timeir_client, "build_offline_month_calendar", lambda *_, **__: _month())
    service = CalendarService(cache_path=tmp_path / "cache.json")
    service._snapshot = replace(snapshot, gregorian=CalendarDate(2026, 12, 2))
    service._year_calendars[(1405, 9)] = _month()

    class FixedDate(dt.date):
        @classmethod
        def today(cls) -> FixedDate:
            return cls(2026, 12, 3)

    monkeypatch.setattr(timeir_client, "dt", SimpleNamespace(date=FixedDate))
    current, month = service.state()
    assert current.gregorian == snapshot.gregorian
    assert [cell.is_today for cell in month.cells] == [False, True]
    assert month.from_api


@pytest.mark.parametrize("partial", [False, True])
def test_failed_or_partial_year_can_retry_without_duplicate_requests(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, partial: bool
) -> None:
    clock = [100.0]
    monkeypatch.setattr(timeir_client, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(timeir_client, "build_offline_day_snapshot", lambda *_: _snapshot())
    monkeypatch.setattr(timeir_client, "build_offline_month_calendar", lambda *_, **__: _month())
    started = threading.Event()
    release = threading.Event()
    updated = threading.Event()
    calls: list[int] = []
    year = 1404
    full_year = {
        (year, month): MonthCalendar(year, month, str(month), (), from_api=True)
        for month in range(1, 13)
    }
    service = CalendarService(
        cache_path=tmp_path / "cache.json", on_update=lambda *_: updated.set()
    )

    def fetch(*args: object) -> dict[tuple[int, int], MonthCalendar]:
        calls.append(year)
        if len(calls) == 1:
            started.set()
            if not release.wait(5):
                raise TimeoutError
            return {(year, 1): full_year[(year, 1)]} if partial else {}
        return full_year

    monkeypatch.setattr(service, "_fetch_year_months", fetch)
    service.start()
    try:
        assert service.request_year(year)
        assert started.wait(5)
        assert service.request_year(year)
        assert service._pending_years == []
        release.set()
        deadline = time.monotonic() + 5
        while service.is_pending() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not service.is_pending()
        assert not service.request_year(year)
        clock[0] += 29
        assert not service.request_year(year)
        clock[0] += 1
        if partial:
            assert updated.wait(5)
            updated.clear()
        assert service.request_year(year)
        assert updated.wait(5)
        assert len(calls) == 2
        assert not service.request_year(year)
        assert sum(1 for y, _ in service.year_calendars() if y == year) == 12
    finally:
        release.set()
        service.stop()

"""Regression coverage for calendar UI and seasonal tray icon refreshes."""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import pytest
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from chandome.core.iran_calendar_db import build_offline_day_snapshot, build_offline_month_calendar
from chandome.platform.win_theme import AppSettings
from chandome.ui import tray_controller
from chandome.ui.calendar_window import CalendarFlyoutWindow


def test_flyout_retries_incomplete_year(qapp: QApplication) -> None:
    fly = CalendarFlyoutWindow()
    requested: list[int] = []
    fly.year_requested.connect(requested.append)
    fly._view_year = 1404
    try:
        fly._request_view_year_if_needed()
        fly.set_year_pending(1404, True)
        fly._request_view_year_if_needed()
        fly.set_year_pending(1404, False)
        assert 1404 not in fly._requested_years
        fly._request_view_year_if_needed()
        assert requested == [1404, 1404, 1404]
    finally:
        fly.close()


def test_flyout_refreshes_today_in_cached_month(qapp: QApplication) -> None:
    old = dt.date(2026, 12, 2)
    new = old + dt.timedelta(days=1)
    snapshot = build_offline_day_snapshot(new)
    month = replace(
        build_offline_month_calendar(snapshot.jalali.year, snapshot.jalali.month, today_g=old),
        from_api=True,
    )
    fly = CalendarFlyoutWindow()
    fly._view_year, fly._view_month = snapshot.jalali.year, snapshot.jalali.month
    try:
        fly.configure(
            snapshot=snapshot,
            month_calendar=month,
            year_calendars={(month.jalali_year, month.jalali_month): month},
            settings=AppSettings(),
            startup_enabled=False,
            is_dark=True,
            blur_enabled=False,
        )
        assert [hit.cell.gregorian for hit in fly._grid_hits if hit.cell.is_today] == [
            snapshot.gregorian
        ]
        assert fly._active_month_calendar().from_api
    finally:
        fly.close()


def test_tray_refreshes_when_only_season_changes(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    colors: list[str] = []

    def render(day: int, **kwargs: object) -> QIcon:
        from PySide6.QtGui import QColor

        color = kwargs["accent_color"]
        assert isinstance(color, QColor)
        colors.append(color.name())
        return QIcon()

    monkeypatch.setattr(tray_controller, "render_tray_day_icon", render)
    tray = tray_controller.TrayController()
    spring = replace(build_offline_day_snapshot(dt.date(2026, 4, 1)), is_holiday=False)
    winter = replace(spring, season_key="winter")
    try:
        for snapshot in (spring, spring, winter, winter):
            tray.update_state(
                snapshot,
                show_day_icon=True,
                system_light_taskbar=False,
                accent_override="seasonal",
                startup_enabled=False,
            )
        assert colors == ["#34d399", "#60a5fa"]
    finally:
        tray.hide()

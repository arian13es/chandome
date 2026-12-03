"""Offscreen UI render tests producing PNG snapshots for visual inspection."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtWidgets import QApplication

from chandome.core.iran_calendar_db import build_offline_month_calendar
from chandome.core.models import CalendarDate, DaySnapshot, Occasion
from chandome.platform.win_theme import AppSettings
from chandome.ui.calendar_window import CalendarFlyoutWindow
from chandome.ui.fonts import ensure_fonts_loaded
from chandome.ui.popover_window import PopoverWindow


def _sample_snapshot(*, holiday: bool = False) -> DaySnapshot:
    if holiday:
        return DaySnapshot(
            jalali=CalendarDate(1405, 1, 1),
            gregorian=CalendarDate(2026, 3, 21),
            hijri=CalendarDate(1447, 10, 1),
            jalali_month_name="فروردین",
            gregorian_month_name_fa="مارس",
            gregorian_month_name_en="March",
            hijri_month_name="شوال",
            weekday_name="شنبه",
            season_key="spring",
            season_name_fa="بهار",
            zodiac_name_fa="حمل",
            is_holiday=True,
            is_friday=False,
            day_of_year=1,
            days_in_year=365,
            days_to_nowruz=0,
            occasions=(
                Occasion("جشن نوروز / آغاز سال نو خورشیدی", "https://www.time.ir", is_holiday=True),
                Occasion("عید سعید فطر (فرضی برای نمایش)", "", is_holiday=True),
            ),
            from_api=True,
            hijri_from_api=True,
            source_label="time.ir",
        )
    return DaySnapshot(
        jalali=CalendarDate(1405, 9, 11),
        gregorian=CalendarDate(2026, 12, 2),
        hijri=CalendarDate(1448, 6, 22),
        jalali_month_name="آذر",
        gregorian_month_name_fa="دسامبر",
        gregorian_month_name_en="December",
        hijri_month_name="جمادی‌الثانیه",
        weekday_name="چهارشنبه",
        season_key="autumn",
        season_name_fa="پاییز",
        zodiac_name_fa="قوس",
        is_holiday=False,
        is_friday=False,
        day_of_year=257,
        days_in_year=365,
        days_to_nowruz=109,
        occasions=(
            Occasion("کشته شدن میرزا کوچک خان جنگلی، مبارز و رهبر جنبش ملی جنگل"),
            Occasion("مراسم تاج‌گذاری ناپلئون بناپارت به عنوان امپراتور فرانسه"),
            Occasion("درگذشت لوییز اف لیلویر، برنده جایزه نوبل فیزیولوژی و پزشکی"),
        ),
        from_api=True,
        hijri_from_api=True,
        source_label="time.ir",
    )


class TestOffscreenUiRenders:
    def test_render_popover_variants(self, qapp: QApplication, tmp_path: Path) -> None:
        ensure_fonts_loaded()

        pop = PopoverWindow()
        pop.configure_appearance(is_dark=True, blur_enabled=False, accent_override="seasonal")
        pop.set_snapshot(_sample_snapshot(holiday=False))
        pm = pop.grab()
        assert not pm.isNull()
        assert pm.save(str(tmp_path / "popover_dark_autumn.png"))

        pop.configure_appearance(is_dark=False, blur_enabled=False, accent_override="seasonal")
        pop.set_snapshot(_sample_snapshot(holiday=True))
        pm2 = pop.grab()
        assert not pm2.isNull()
        assert pm2.save(str(tmp_path / "popover_light_holiday.png"))
        pop.close()

    def test_render_flyout_tabs(self, qapp: QApplication, tmp_path: Path) -> None:
        ensure_fonts_loaded()

        snap = _sample_snapshot(holiday=False)
        month_cal = build_offline_month_calendar(1405, 9, today_g=dt.date(2026, 12, 2))
        fly = CalendarFlyoutWindow()
        fly.configure(
            snapshot=snap,
            month_calendar=month_cal,
            settings=AppSettings(theme_mode="dark"),
            startup_enabled=True,
            is_dark=True,
            blur_enabled=False,
        )
        for idx, name in (
            (0, "flyout_calendar.png"),
            (1, "flyout_converter.png"),
            (2, "flyout_settings.png"),
        ):
            fly.set_tab(idx)
            pm = fly.grab()
            assert not pm.isNull()
            assert pm.save(str(tmp_path / name))
        fly.close()

    def test_out_of_range_year_skips_remote_request(self, qapp: QApplication) -> None:
        ensure_fonts_loaded()
        fly = CalendarFlyoutWindow()
        requested: list[int] = []
        fly.year_requested.connect(requested.append)
        fly._view_year = 1200
        fly._request_view_year_if_needed()
        assert requested == []
        fly.close()

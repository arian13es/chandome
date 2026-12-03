"""Built-in offline Iranian solar holidays, cultural occasions, and calendar builders."""

from __future__ import annotations

import datetime as dt

from chandome.core.calendar_math import (
    days_until_nowruz,
    gregorian_month_name_en,
    gregorian_month_name_fa,
    gregorian_to_hijri_tabular,
    gregorian_to_jalali,
    hijri_month_name_fa,
    jalali_day_of_year,
    jalali_days_in_year,
    jalali_month_days,
    jalali_month_name,
    jalali_to_gregorian,
    persian_weekday_name,
    sat_first_weekday_index,
    season_for_jalali_month,
    zodiac_for_jalali_month,
)
from chandome.core.models import (
    CalendarDate,
    DaySnapshot,
    MonthCalendar,
    MonthDayCell,
    Occasion,
)

_FIXED_JALALI_OCCASIONS: dict[tuple[int, int], tuple[tuple[str, bool], ...]] = {
    (1, 1): (("جشن نوروز / آغاز سال نو خورشیدی", True),),
    (1, 2): (("عید نوروز", True),),
    (1, 3): (("عید نوروز", True),),
    (1, 4): (("عید نوروز", True),),
    (1, 6): (("زادروز زرتشت پیامبر، روز امید و شادباش‌نویسی", False),),
    (1, 12): (("روز جمهوری اسلامی ایران", True),),
    (1, 13): (("جشن سیزده‌به‌در / روز طبیعت", True),),
    (1, 25): (("روز بزرگداشت عطار نیشابوری", False),),
    (2, 1): (("روز بزرگداشت سعدی", False),),
    (2, 10): (("روز ملی خلیج فارس", False),),
    (2, 25): (("روز پاسداشت زبان فارسی و بزرگداشت حکیم ابوالقاسم فردوسی", False),),
    (2, 28): (("روز بزرگداشت حکیم عمر خیام", False),),
    (3, 14): (("رحلت امام خمینی (ره)", True),),
    (3, 15): (("قیام خونین ۱۵ خرداد", True),),
    (4, 10): (("جشن تیرگان", False),),
    (4, 14): (("روز قلم", False),),
    (5, 7): (("جشن امردادگان", False),),
    (6, 1): (("روز بزرگداشت ابوعلی سینا و روز پزشک", False),),
    (6, 5): (("روز بزرگداشت محمدبن زکریای رازی و روز داروساز", False),),
    (6, 27): (("روز شعر و ادب فارسی و بزرگداشت استاد شهریار", False),),
    (7, 8): (("روز بزرگداشت مولوی", False),),
    (7, 16): (("جشن مهرگان", False),),
    (7, 20): (("روز بزرگداشت حافظ", False),),
    (8, 10): (("جشن آبانگان", False),),
    (9, 9): (("جشن آذرگان", False),),
    (9, 30): (("شب یلدا (چله)", False),),
    (10, 1): (("جشن دی‌گان / آغاز زمستان", False),),
    (11, 10): (("جشن سده", False),),
    (11, 22): (("پیروزی انقلاب اسلامی", True),),
    (12, 5): (("روز بزرگداشت خواجه نصیرالدین طوسی و روز مهندس", False),),
    (12, 29): (("روز ملی شدن صنعت نفت ایران", True),),
}


def fixed_jalali_occasions(month: int, day: int) -> tuple[Occasion, ...]:
    """Return built-in fixed Jalali occasions for (month, day)."""
    entries = _FIXED_JALALI_OCCASIONS.get((month, day), ())
    return tuple(Occasion(text=text, is_holiday=holiday) for text, holiday in entries)


def build_offline_day_snapshot(g_date: dt.date | None = None) -> DaySnapshot:
    """Construct a complete local DaySnapshot using built-in calendar math and fixed events."""
    target_g = g_date or dt.date.today()
    j_date = gregorian_to_jalali(target_g)
    h_date = gregorian_to_hijri_tabular(target_g)
    is_friday = target_g.weekday() == 4
    occasions = fixed_jalali_occasions(j_date.month, j_date.day)
    is_holiday = is_friday or any(occ.is_holiday for occ in occasions)
    season_key, season_fa = season_for_jalali_month(j_date.month)

    return DaySnapshot(
        jalali=j_date,
        gregorian=CalendarDate(target_g.year, target_g.month, target_g.day),
        hijri=h_date,
        jalali_month_name=jalali_month_name(j_date.month),
        gregorian_month_name_fa=gregorian_month_name_fa(target_g.month),
        gregorian_month_name_en=gregorian_month_name_en(target_g.month),
        hijri_month_name=hijri_month_name_fa(h_date.month),
        weekday_name=persian_weekday_name(target_g),
        season_key=season_key,
        season_name_fa=season_fa,
        zodiac_name_fa=zodiac_for_jalali_month(j_date.month),
        is_holiday=is_holiday,
        is_friday=is_friday,
        day_of_year=jalali_day_of_year(j_date),
        days_in_year=jalali_days_in_year(j_date.year),
        days_to_nowruz=days_until_nowruz(j_date),
        occasions=occasions,
        from_api=False,
        hijri_from_api=False,
        source_label="محاسبه محلی",
    )


def build_offline_month_calendar(
    jalali_year: int,
    jalali_month: int,
    today_g: dt.date | None = None,
) -> MonthCalendar:
    """Build a 42-cell (6x7, Saturday-first) Jalali monthly calendar grid."""
    today = today_g or dt.date.today()
    first_j = CalendarDate(jalali_year, jalali_month, 1)
    first_g = jalali_to_gregorian(first_j)
    leading = sat_first_weekday_index(first_g)
    grid_start_g = first_g - dt.timedelta(days=leading)

    days_count = jalali_month_days(jalali_year, jalali_month)
    total_cells = 35 if leading + days_count <= 35 else 42

    cells: list[MonthDayCell] = []
    month_events: list[Occasion] = []
    for offset in range(total_cells):
        cell_g = grid_start_g + dt.timedelta(days=offset)
        cell_j = gregorian_to_jalali(cell_g)
        cell_h = gregorian_to_hijri_tabular(cell_g)
        in_month = cell_j.year == jalali_year and cell_j.month == jalali_month
        is_friday = cell_g.weekday() == 4
        occasions = fixed_jalali_occasions(cell_j.month, cell_j.day)
        is_holiday = is_friday or any(occ.is_holiday for occ in occasions)
        if in_month:
            month_events.extend(occasions)
        cells.append(
            MonthDayCell(
                jalali=cell_j,
                gregorian=CalendarDate(cell_g.year, cell_g.month, cell_g.day),
                hijri=cell_h,
                is_current_month=in_month,
                is_today=cell_g == today,
                is_friday=is_friday,
                is_holiday=is_holiday,
                occasions=occasions,
            )
        )

    return MonthCalendar(
        jalali_year=jalali_year,
        jalali_month=jalali_month,
        month_name=jalali_month_name(jalali_month),
        cells=tuple(cells),
        month_events=tuple(month_events),
        from_api=False,
    )

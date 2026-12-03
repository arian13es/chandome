"""Pure calendar conversion, formatting, and Persian astronomical/season utilities."""

from __future__ import annotations

import datetime as dt

import jdatetime

from chandome.core.models import CalendarDate

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_DIGIT_NORMALIZATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

JALALI_MONTH_NAMES: tuple[str, ...] = (
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
)

GREGORIAN_MONTH_NAMES_FA: tuple[str, ...] = (
    "ژانویه",
    "فوریه",
    "مارس",
    "آوریل",
    "مه",
    "ژوئن",
    "ژوئیه",
    "اوت",
    "سپتامبر",
    "اکتبر",
    "نوامبر",
    "دسامبر",
)

GREGORIAN_MONTH_NAMES_EN: tuple[str, ...] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

HIJRI_MONTH_NAMES_FA: tuple[str, ...] = (
    "محرم",
    "صفر",
    "ربیع‌الاول",
    "ربیع‌الثانی",
    "جمادی‌الاول",
    "جمادی‌الثانی",
    "رجب",
    "شعبان",
    "رمضان",
    "شوال",
    "ذی‌القعده",
    "ذی‌الحجه",
)

_WEEKDAY_NAMES_PY: tuple[str, ...] = (
    "دوشنبه",
    "سه‌شنبه",
    "چهارشنبه",
    "پنج‌شنبه",
    "جمعه",
    "شنبه",
    "یک‌شنبه",
)

PERSIAN_WEEKDAY_SHORT: tuple[str, ...] = ("ش", "ی", "د", "س", "چ", "پ", "ج")

_ZODIAC_BY_JALALI_MONTH: tuple[str, ...] = (
    "حمل (فروردین)",
    "ثور (اردیبهشت)",
    "جوزا (خرداد)",
    "سرطان (تیر)",
    "اسد (مرداد)",
    "سنبله (شهریور)",
    "میزان (مهر)",
    "عقرب (آبان)",
    "قوس (آذر)",
    "جدی (دی)",
    "دلو (بهمن)",
    "حوت (اسفند)",
)

_ZODIAC_SHORT_BY_JALALI_MONTH: tuple[str, ...] = (
    "حمل",
    "ثور",
    "جوزا",
    "سرطان",
    "اسد",
    "سنبله",
    "میزان",
    "عقرب",
    "قوس",
    "جدی",
    "دلو",
    "حوت",
)


def to_persian_digits(text: str) -> str:
    """Convert ASCII digits 0-9 into Persian digits ۰-۹."""
    return text.translate(_PERSIAN_DIGITS)


def to_ascii_digits(text: str) -> str:
    """Normalize both Persian and Arabic-Indic digits into ASCII 0-9."""
    return text.translate(_DIGIT_NORMALIZATION)


def jalali_month_name(month: int) -> str:
    """Return Persian Jalali month name for 1..12."""
    if 1 <= month <= 12:
        return JALALI_MONTH_NAMES[month - 1]
    return ""


def gregorian_month_name_fa(month: int) -> str:
    """Return Persian transliteration of Gregorian month name for 1..12."""
    if 1 <= month <= 12:
        return GREGORIAN_MONTH_NAMES_FA[month - 1]
    return ""


def gregorian_month_name_en(month: int) -> str:
    """Return English Gregorian month name for 1..12."""
    if 1 <= month <= 12:
        return GREGORIAN_MONTH_NAMES_EN[month - 1]
    return ""


def hijri_month_name_fa(month: int) -> str:
    """Return Persian Hijri lunar month name for 1..12."""
    if 1 <= month <= 12:
        return HIJRI_MONTH_NAMES_FA[month - 1]
    return ""


def persian_weekday_name(g_date: dt.date) -> str:
    """Return Persian weekday name for a Gregorian date."""
    return _WEEKDAY_NAMES_PY[g_date.weekday()]


def sat_first_weekday_index(g_date: dt.date) -> int:
    """Return 0 for Saturday, 1 for Sunday, ..., 6 for Friday."""
    return (g_date.weekday() + 2) % 7


def is_jalali_leap(year: int) -> bool:
    """Return True if the given Jalali year is a leap year (366 days)."""
    return bool(jdatetime.date(year, 1, 1).isleap())


def jalali_month_days(year: int, month: int) -> int:
    """Return number of days in the specified Jalali month."""
    if 1 <= month <= 6:
        return 31
    if 7 <= month <= 11:
        return 30
    if month == 12:
        return 30 if is_jalali_leap(year) else 29
    raise ValueError(f"Invalid Jalali month: {month}")


def jalali_days_in_year(year: int) -> int:
    """Return 366 for Jalali leap years and 365 otherwise."""
    return 366 if is_jalali_leap(year) else 365


def gregorian_to_jalali(g_date: dt.date) -> CalendarDate:
    """Convert Gregorian date to Jalali CalendarDate."""
    j = jdatetime.date.fromgregorian(date=g_date)
    return CalendarDate(year=int(j.year), month=int(j.month), day=int(j.day))


def jalali_to_gregorian(j_date: CalendarDate) -> dt.date:
    """Convert Jalali CalendarDate to Gregorian datetime.date."""
    g = jdatetime.date(j_date.year, j_date.month, j_date.day).togregorian()
    return dt.date(int(g.year), int(g.month), int(g.day))


def gregorian_to_hijri_tabular(g_date: dt.date) -> CalendarDate:
    """Convert Gregorian date to tabular arithmetic Hijri date (approximate)."""
    y = g_date.year
    m = g_date.month
    d = g_date.day
    a = (14 - m) // 12
    yy = y + 4800 - a
    mm = m + (12 * a) - 3
    jd = d + ((153 * mm + 2) // 5) + (365 * yy) + (yy // 4) - (yy // 100) + (yy // 400) - 32045

    l_val = jd - 1948440 + 10632
    n_val = (l_val - 1) // 10631
    l_val = l_val - (10631 * n_val) + 354
    j_val = ((10985 - l_val) // 5316) * ((50 * l_val) // 17719) + (
        (l_val // 5670) * ((43 * l_val) // 15238)
    )
    l_val = (
        l_val
        - (((30 - j_val) // 15) * ((17719 * j_val) // 50))
        - ((j_val // 16) * ((15238 * j_val) // 43))
        + 29
    )

    h_month = (24 * l_val) // 709
    h_day = l_val - ((709 * h_month) // 24)
    h_year = (30 * n_val) + j_val - 30
    if h_year <= 0 or not (1 <= h_month <= 12) or not (1 <= h_day <= 30):
        return CalendarDate(0, 0, 0)
    return CalendarDate(year=h_year, month=h_month, day=h_day)


def hijri_to_gregorian_tabular(h_date: CalendarDate) -> dt.date:
    """Convert tabular arithmetic Hijri date to Gregorian datetime.date."""
    if not h_date.is_valid():
        raise ValueError(f"Invalid Hijri date: {h_date}")
    jd = (
        ((11 * h_date.year + 3) // 30)
        + (354 * h_date.year)
        + (30 * h_date.month)
        - ((h_date.month - 1) // 2)
        + h_date.day
        + 1948440
        - 385
    )
    l_val = jd + 68569
    n_val = (4 * l_val) // 146097
    l_val = l_val - ((146097 * n_val + 3) // 4)
    i_val = (4000 * (l_val + 1)) // 1461001
    l_val = l_val - ((1461 * i_val) // 4) + 31
    j_val = (80 * l_val) // 2447
    day = l_val - ((2447 * j_val) // 80)
    l_val = j_val // 11
    month = j_val + 2 - (12 * l_val)
    year = (100 * (n_val - 49)) + i_val + l_val
    return dt.date(year, month, day)


def hijri_month_days_tabular(year: int, month: int) -> int:
    """Return tabular month length (30 for odd months, 29 for even, 30 for 12 in leap)."""
    if not (1 <= month <= 12):
        raise ValueError(f"Invalid Hijri month: {month}")
    if month % 2 == 1:
        return 30
    if month == 12 and ((11 * year + 14) % 30) < 11:
        return 30
    return 29


def jalali_day_of_year(j_date: CalendarDate) -> int:
    """Return 1-based day index within the Jalali year."""
    if j_date.month <= 6:
        return ((j_date.month - 1) * 31) + j_date.day
    return 186 + ((j_date.month - 7) * 30) + j_date.day


def days_until_nowruz(j_date: CalendarDate) -> int:
    """Return number of days remaining until next Farvardin 1 (0 if today is 1/1)."""
    doy = jalali_day_of_year(j_date)
    if doy == 1:
        return 0
    return jalali_days_in_year(j_date.year) - doy + 1


def season_for_jalali_month(month: int) -> tuple[str, str]:
    """Return (season_key, Persian season name) for a Jalali month 1..12."""
    if 1 <= month <= 3:
        return ("spring", "بهار")
    if 4 <= month <= 6:
        return ("summer", "تابستان")
    if 7 <= month <= 9:
        return ("autumn", "پاییز")
    return ("winter", "زمستان")


def zodiac_for_jalali_month(month: int) -> str:
    """Return traditional Persian zodiac sign corresponding to a Jalali month."""
    if 1 <= month <= 12:
        return _ZODIAC_SHORT_BY_JALALI_MONTH[month - 1]
    return ""


def zodiac_with_month(month: int) -> str:
    """Return zodiac sign paired with its Jalali month."""
    if 1 <= month <= 12:
        return _ZODIAC_BY_JALALI_MONTH[month - 1]
    return ""

"""Core domain data models for Chandome? (چندمه؟)."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class CalendarDate:
    """Represents a calendar date across Jalali, Gregorian, or Hijri systems."""

    year: int
    month: int
    day: int

    def is_valid(self) -> bool:
        """Return True if year, month, and day carry plausible positive bounds."""
        return self.year > 0 and 1 <= self.month <= 12 and 1 <= self.day <= 31

    def format_slash(self) -> str:
        """Format as YYYY/MM/DD using ASCII digits."""
        return f"{self.year:04d}/{self.month:02d}/{self.day:02d}"

    def format_iso(self) -> str:
        """Format as YYYY-MM-DD using ASCII digits."""
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"


@dataclass(frozen=True, slots=True)
class Occasion:
    """Single historical, cultural, or religious occasion for a date."""

    text: str
    url: str = ""
    is_holiday: bool = False


@dataclass(frozen=True, slots=True)
class DaySnapshot:
    """Complete resolved view of a single calendar day."""

    jalali: CalendarDate
    gregorian: CalendarDate
    hijri: CalendarDate
    jalali_month_name: str
    gregorian_month_name_fa: str
    gregorian_month_name_en: str
    hijri_month_name: str
    weekday_name: str
    season_key: str
    season_name_fa: str
    zodiac_name_fa: str
    is_holiday: bool
    is_friday: bool
    day_of_year: int
    days_in_year: int
    days_to_nowruz: int
    occasions: tuple[Occasion, ...] = ()
    from_api: bool = False
    hijri_from_api: bool = False
    source_label: str = "محاسبه محلی"


@dataclass(frozen=True, slots=True)
class MonthDayCell:
    """Single cell inside a 6x7 (or 5x7) Jalali monthly calendar grid."""

    jalali: CalendarDate
    gregorian: CalendarDate
    hijri: CalendarDate
    is_current_month: bool
    is_today: bool
    is_friday: bool
    is_holiday: bool
    occasions: tuple[Occasion, ...] = ()


@dataclass(frozen=True, slots=True)
class MonthCalendar:
    """Full Jalali month grid plus month-wide occasions."""

    jalali_year: int
    jalali_month: int
    month_name: str
    cells: tuple[MonthDayCell, ...]
    month_events: tuple[Occasion, ...] = ()
    from_api: bool = False

    def with_today(self, today: CalendarDate) -> MonthCalendar:
        """Refresh today markers without discarding cached dates or occasions."""
        cells = tuple(
            replace(cell, is_today=cell.gregorian == today)
            if cell.is_today != (cell.gregorian == today)
            else cell
            for cell in self.cells
        )
        return self if cells == self.cells else replace(self, cells=cells)

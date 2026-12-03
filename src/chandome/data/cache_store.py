"""Persistent atomic JSON cache in %LOCALAPPDATA%/Chandome."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import datetime as dt
import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from chandome.core.models import (
    CalendarDate,
    DaySnapshot,
    MonthCalendar,
    MonthDayCell,
    Occasion,
)

_CACHE_VERSION = 2


def get_local_appdata_dir() -> Path:
    """Resolve %LOCALAPPDATA% via SHGetKnownFolderPath with env/home fallbacks."""
    try:

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_uint32),
                ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        folder_id = GUID(
            0xF1B32785,
            0x6FBA,
            0x4FCF,
            (ctypes.c_ubyte * 8)(0x9D, 0x55, 0x7B, 0x8E, 0x7F, 0x15, 0x70, 0x91),
        )
        path_ptr = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        hr = shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path_ptr))
        if path_ptr.value:
            resolved = Path(path_ptr.value)
            ole32.CoTaskMemFree(path_ptr)
            if hr == 0:
                return resolved
    except (AttributeError, OSError):
        pass

    env_val = os.environ.get("LOCALAPPDATA")
    if env_val:
        return Path(env_val)
    return Path.home() / "AppData" / "Local"


def default_cache_path() -> Path:
    """Return default cache file path under %LOCALAPPDATA%/Chandome/cache.json."""
    return get_local_appdata_dir() / "Chandome" / "cache.json"


def default_year_cache_path(cache_path: Path | None = None) -> Path:
    """Return sibling JSON cache path for multi-month / multi-year official calendars."""
    base = cache_path or default_cache_path()
    return base.with_name("year_calendars.json")


def default_settings_path() -> Path:
    """Return default settings file path under %LOCALAPPDATA%/Chandome/settings.json."""
    return get_local_appdata_dir() / "Chandome" / "settings.json"


def _date_from_dict(raw: Any) -> CalendarDate | None:
    if not isinstance(raw, dict):
        return None
    y = raw.get("year")
    m = raw.get("month")
    d = raw.get("day")
    if isinstance(y, int) and isinstance(m, int) and isinstance(d, int):
        dt_obj = CalendarDate(y, m, d)
        return dt_obj if dt_obj.is_valid() else None
    return None


def _occasions_from_list(raw: Any) -> tuple[Occasion, ...]:
    if not isinstance(raw, list):
        return ()
    out: list[Occasion] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        url = item.get("url", "")
        is_hol = item.get("is_holiday", False)
        if isinstance(text, str) and text and isinstance(url, str) and isinstance(is_hol, bool):
            out.append(Occasion(text=text, url=url, is_holiday=is_hol))
    return tuple(out)


def _month_calendar_from_dict(
    mc_raw: Any,
    *,
    today_g: dt.date | None = None,
    fallback_year: int = 0,
    fallback_month: int = 0,
    fallback_name: str = "",
) -> MonthCalendar | None:
    if not isinstance(mc_raw, dict) or not isinstance(mc_raw.get("cells"), list):
        return None
    cells: list[MonthDayCell] = []
    for c in mc_raw["cells"]:
        if not isinstance(c, dict):
            continue
        cj = _date_from_dict(c.get("jalali"))
        cg = _date_from_dict(c.get("gregorian"))
        ch = _date_from_dict(c.get("hijri"))
        if cj and cg and ch:
            is_today = (
                cg == CalendarDate(today_g.year, today_g.month, today_g.day)
                if today_g is not None
                else bool(c.get("is_today", False))
            )
            cells.append(
                MonthDayCell(
                    jalali=cj,
                    gregorian=cg,
                    hijri=ch,
                    is_current_month=bool(c.get("is_current_month", False)),
                    is_today=is_today,
                    is_friday=bool(c.get("is_friday", False)),
                    is_holiday=bool(c.get("is_holiday", False)),
                    occasions=_occasions_from_list(c.get("occasions")),
                )
            )
    if not cells:
        return None
    j_year = int(mc_raw.get("jalali_year", fallback_year))
    j_month = int(mc_raw.get("jalali_month", fallback_month))
    if j_year <= 0 or not (1 <= j_month <= 12):
        return None
    return MonthCalendar(
        jalali_year=j_year,
        jalali_month=j_month,
        month_name=str(mc_raw.get("month_name", fallback_name)),
        cells=tuple(cells),
        month_events=_occasions_from_list(mc_raw.get("month_events")),
        from_api=bool(mc_raw.get("from_api", True)),
    )


def save_year_calendars(
    months: dict[tuple[int, int], MonthCalendar],
    cache_path: Path | None = None,
) -> bool:
    """Persist fetched time.ir full-year MonthCalendars atomically across app restarts."""
    if not months:
        return False
    target = default_year_cache_path(cache_path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        serialized = [
            asdict(cal) for _, cal in sorted(months.items(), key=lambda kv: kv[0]) if cal.from_api
        ]
        if not serialized:
            return False
        payload: dict[str, Any] = {
            "version": _CACHE_VERSION,
            "months": serialized,
        }
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target)
        return True
    except OSError:
        return False


def load_year_calendars(
    cache_path: Path | None = None,
    *,
    today_g: dt.date | None = None,
) -> dict[tuple[int, int], MonthCalendar]:
    """Load persisted multi-year MonthCalendars with refreshed is_today markers."""
    target = default_year_cache_path(cache_path)
    if not target.is_file():
        return {}
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict) or raw.get("version") != _CACHE_VERSION:
        return {}
    items = raw.get("months")
    if not isinstance(items, list):
        return {}
    ref_today = today_g or dt.date.today()
    out: dict[tuple[int, int], MonthCalendar] = {}
    for entry in items:
        parsed = _month_calendar_from_dict(entry, today_g=ref_today)
        if parsed is not None:
            out[(parsed.jalali_year, parsed.jalali_month)] = parsed
    return out


def save_cache(
    snapshot: DaySnapshot,
    month_calendar: MonthCalendar | None,
    path: Path | None = None,
) -> bool:
    """Persist DaySnapshot and optional MonthCalendar atomically as UTF-8 JSON."""
    if not snapshot.from_api or not snapshot.gregorian.is_valid():
        return False

    target = path or default_cache_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "version": _CACHE_VERSION,
            "snapshot": asdict(snapshot),
            "month_calendar": asdict(month_calendar) if month_calendar else None,
        }
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target)
        return True
    except OSError:
        return False


def load_cache(
    expected_today: dt.date | None = None,
    path: Path | None = None,
) -> tuple[DaySnapshot, MonthCalendar | None] | None:
    """Load cached DaySnapshot + MonthCalendar if valid for expected_today."""
    target = path or default_cache_path()
    if not target.is_file():
        return None
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if not isinstance(raw, dict) or raw.get("version") != _CACHE_VERSION:
        return None

    snap_raw = raw.get("snapshot")
    if not isinstance(snap_raw, dict):
        return None

    jalali = _date_from_dict(snap_raw.get("jalali"))
    gregorian = _date_from_dict(snap_raw.get("gregorian"))
    hijri = _date_from_dict(snap_raw.get("hijri"))
    if jalali is None or gregorian is None or hijri is None:
        return None

    today_g = expected_today or dt.date.today()
    if gregorian != CalendarDate(today_g.year, today_g.month, today_g.day):
        return None

    try:
        snapshot = DaySnapshot(
            jalali=jalali,
            gregorian=gregorian,
            hijri=hijri,
            jalali_month_name=str(snap_raw["jalali_month_name"]),
            gregorian_month_name_fa=str(snap_raw["gregorian_month_name_fa"]),
            gregorian_month_name_en=str(snap_raw["gregorian_month_name_en"]),
            hijri_month_name=str(snap_raw["hijri_month_name"]),
            weekday_name=str(snap_raw["weekday_name"]),
            season_key=str(snap_raw["season_key"]),
            season_name_fa=str(snap_raw["season_name_fa"]),
            zodiac_name_fa=str(snap_raw["zodiac_name_fa"]),
            is_holiday=bool(snap_raw["is_holiday"]),
            is_friday=bool(snap_raw["is_friday"]),
            day_of_year=int(snap_raw["day_of_year"]),
            days_in_year=int(snap_raw["days_in_year"]),
            days_to_nowruz=int(snap_raw["days_to_nowruz"]),
            occasions=_occasions_from_list(snap_raw.get("occasions")),
            from_api=bool(snap_raw.get("from_api", True)),
            hijri_from_api=bool(snap_raw.get("hijri_from_api", True)),
            source_label=str(snap_raw.get("source_label", "time.ir")),
        )
    except (KeyError, TypeError, ValueError):
        return None

    month_cal = _month_calendar_from_dict(
        raw.get("month_calendar"),
        today_g=today_g,
        fallback_year=jalali.year,
        fallback_month=jalali.month,
        fallback_name=snapshot.jalali_month_name,
    )

    return snapshot, month_cal

"""Resilient BeautifulSoup/lxml parser for time.ir (/today and /)."""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, replace
from typing import Any

from bs4 import BeautifulSoup, Tag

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
    to_ascii_digits,
    zodiac_for_jalali_month,
)
from chandome.core.iran_calendar_db import build_offline_day_snapshot, fixed_jalali_occasions
from chandome.core.models import (
    CalendarDate,
    DaySnapshot,
    MonthCalendar,
    MonthDayCell,
    Occasion,
)

_SITE_BASE = "https://www.time.ir"
_BIDI_RE = re.compile(r"[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]")
_WS_RE = re.compile(r"\s+")
_THREE_NUMS_RE = re.compile(r"(\d+)\D+(\d+)\D+(\d+)")


@dataclass(frozen=True, slots=True)
class ParsedTodayPage:
    """Data extracted from https://www.time.ir/today."""

    jalali: CalendarDate
    gregorian: CalendarDate
    hijri: CalendarDate
    jalali_month_name: str
    hijri_month_name: str
    zodiac_name_fa: str
    season_key: str
    occasions: tuple[Occasion, ...]
    is_holiday: bool


@dataclass(frozen=True, slots=True)
class ParsedHomeGridCell:
    """Raw cell parsed from time.ir homepage monthly calendar grid."""

    jalali_day: int
    gregorian_day: int
    hijri_day: int
    is_disabled: bool
    is_today: bool
    is_holiday: bool


@dataclass(frozen=True, slots=True)
class ParsedHomePage:
    """Data extracted from https://www.time.ir/."""

    jalali: CalendarDate
    gregorian: CalendarDate
    hijri: CalendarDate
    jalali_month_name: str
    hijri_month_name: str
    zodiac_name_fa: str
    season_key: str
    grid_cells: tuple[ParsedHomeGridCell, ...]
    month_events_by_day: dict[int, tuple[Occasion, ...]]
    today_cell_holiday: bool


def _clean_text(raw: str) -> str:
    stripped = _BIDI_RE.sub("", raw).replace("\xa0", " ").replace("\u200b", "")
    return _WS_RE.sub(" ", stripped).strip()


def _norm_key(raw: str) -> str:
    return _clean_text(raw).replace("\u200c", "")


def _has_class_part(tag: Tag, module_hint: str, suffix: str | None = None) -> bool:
    classes = tag.get("class")
    if not isinstance(classes, list):
        return False
    return any(module_hint in cls and (suffix is None or cls.endswith(suffix)) for cls in classes)


def _has_holiday_class(tag: Tag) -> bool:
    classes = tag.get("class")
    if not isinstance(classes, list):
        return False
    return any("__holiday" in cls for cls in classes)


def _parse_three_numbers(text: str) -> CalendarDate | None:
    ascii_text = to_ascii_digits(_clean_text(text))
    match = _THREE_NUMS_RE.search(ascii_text)
    if not match:
        return None
    y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
    candidate = CalendarDate(y, m, d)
    return candidate if candidate.is_valid() else None


def _month_name_from_long_line(text: str) -> str:
    cleaned = _clean_text(text)
    if "-" in cleaned:
        cleaned = cleaned.rsplit("-", 1)[-1]
    tokens: list[str] = []
    for tok in cleaned.split():
        ascii_tok = to_ascii_digits(tok)
        if any(ch.isdigit() for ch in ascii_tok):
            continue
        tokens.append(tok)
    return " ".join(tokens).strip()


def _strip_trailing_bracket(text: str) -> str:
    cleaned = _clean_text(text)
    if len(cleaned) < 2 or not cleaned.endswith("]"):
        return cleaned
    depth = 0
    for idx in range(len(cleaned) - 1, -1, -1):
        ch = cleaned[idx]
        if ch == "]":
            depth += 1
        elif ch == "[":
            depth -= 1
            if depth == 0:
                return cleaned[:idx].strip()
    return cleaned


def _resolve_url(href: str | None) -> str:
    if not href:
        return ""
    cleaned = href.strip()
    if not cleaned:
        return ""
    if cleaned.startswith(("https://", "http://")):
        return cleaned
    if cleaned.startswith("/"):
        return f"{_SITE_BASE}{cleaned}"
    return f"{_SITE_BASE}/{cleaned}"


def _extract_date_boxes(
    soup: BeautifulSoup,
) -> tuple[CalendarDate, CalendarDate, CalendarDate, str, str, str]:
    jalali = CalendarDate(0, 0, 0)
    gregorian = CalendarDate(0, 0, 0)
    hijri = CalendarDate(0, 0, 0)
    jalali_month = ""
    hijri_month = ""
    zodiac = ""

    for p_tag in soup.find_all("p"):
        label = _norm_key(p_tag.get_text())
        if label in ("تاریخ خورشیدی", "تاریخ میلادی", "تاریخ قمری"):
            siblings = [sib for sib in p_tag.find_next_siblings("p", limit=2)]
            if not siblings:
                continue
            parsed = _parse_three_numbers(siblings[0].get_text())
            if parsed is None:
                continue
            month_text = (
                _month_name_from_long_line(siblings[1].get_text()) if len(siblings) > 1 else ""
            )
            if label == "تاریخ خورشیدی":
                jalali = parsed
                jalali_month = month_text
            elif label == "تاریخ میلادی":
                gregorian = parsed
            else:
                hijri = parsed
                hijri_month = month_text
        elif label == "برج فلکی":
            sib_div = p_tag.find_next_sibling("div")
            if sib_div is not None:
                text = _clean_text(sib_div.get_text(" ", strip=True))
                if text:
                    zodiac = text.split()[0]

    return jalali, gregorian, hijri, jalali_month, hijri_month, zodiac


def _extract_today_occasions(soup: BeautifulSoup) -> tuple[Occasion, ...]:
    target_h2: Tag | None = None
    for h2 in soup.find_all("h2"):
        if _norm_key(h2.get_text()) == "مناسبتهای امروز":
            target_h2 = h2
            break
    if target_h2 is None:
        return ()

    container = target_h2.find_next_sibling("div")
    if not isinstance(container, Tag):
        return ()

    occasions: list[Occasion] = []
    for child in container.find_all(["div", "a"], recursive=False):
        item_holiday = _has_holiday_class(child)
        url = _resolve_url(str(child.get("href", ""))) if child.name == "a" else ""

        title_div = child.find("div", recursive=False)
        if title_div is None:
            raw_text = _strip_trailing_bracket(child.get_text(" ", strip=True))
        else:
            clone_parts: list[str] = []
            for node in title_div.contents:
                if isinstance(node, Tag) and node.name == "span":
                    continue
                if isinstance(node, Tag):
                    clone_parts.append(node.get_text(" ", strip=True))
                else:
                    clone_parts.append(str(node))
            raw_text = _clean_text("".join(clone_parts))
            if not raw_text:
                raw_text = _strip_trailing_bracket(title_div.get_text(" ", strip=True))

        if raw_text:
            occasions.append(Occasion(text=raw_text, url=url, is_holiday=item_holiday))

    occasions.sort(key=lambda occ: not occ.is_holiday)
    return tuple(occasions)


def _extract_season(soup: BeautifulSoup, jalali_month: int) -> str:
    html_tag = soup.find("html")
    if isinstance(html_tag, Tag):
        season_attr = html_tag.get("data-season")
        if isinstance(season_attr, str) and season_attr in (
            "spring",
            "summer",
            "autumn",
            "winter",
        ):
            return season_attr
    key, _ = season_for_jalali_month(jalali_month if 1 <= jalali_month <= 12 else 1)
    return key


def parse_today_html(html: str, reference_g: dt.date | None = None) -> ParsedTodayPage | None:
    """Parse https://www.time.ir/today HTML into structured daily info."""
    if not html.strip():
        return None
    soup = BeautifulSoup(html, "lxml")
    jalali, gregorian, hijri, j_month, h_month, zodiac = _extract_date_boxes(soup)

    if not gregorian.is_valid():
        return None
    if not jalali.is_valid():
        ref = reference_g or dt.date(gregorian.year, gregorian.month, gregorian.day)
        jalali = gregorian_to_jalali(ref)

    occasions = _extract_today_occasions(soup)
    is_friday = dt.date(gregorian.year, gregorian.month, gregorian.day).weekday() == 4
    is_holiday = is_friday or any(occ.is_holiday for occ in occasions)
    season_key = _extract_season(soup, jalali.month)

    return ParsedTodayPage(
        jalali=jalali,
        gregorian=gregorian,
        hijri=hijri,
        jalali_month_name=j_month or jalali_month_name(jalali.month),
        hijri_month_name=h_month or (hijri_month_name_fa(hijri.month) if hijri.is_valid() else ""),
        zodiac_name_fa=zodiac or zodiac_for_jalali_month(jalali.month),
        season_key=season_key,
        occasions=occasions,
        is_holiday=is_holiday,
    )


def _extract_grid_cells(soup: BeautifulSoup) -> tuple[ParsedHomeGridCell, ...]:
    cells: list[ParsedHomeGridCell] = []
    for div in soup.find_all("div", class_=True):
        if not _has_class_part(div, "CalendarDaysItem", "__root"):
            continue
        main_div = next(
            (c for c in div.find_all("div", recursive=False) if _has_class_part(c, "mainDate")),
            None,
        )
        en_div = next(
            (c for c in div.find_all("div", recursive=False) if _has_class_part(c, "__item__en")),
            None,
        )
        ar_div = next(
            (c for c in div.find_all("div", recursive=False) if _has_class_part(c, "__item__ar")),
            None,
        )
        if main_div is None or en_div is None or ar_div is None:
            continue
        try:
            j_day = int(to_ascii_digits(_clean_text(main_div.get_text())))
            g_day = int(to_ascii_digits(_clean_text(en_div.get_text())))
            h_day = int(to_ascii_digits(_clean_text(ar_div.get_text())))
        except ValueError:
            continue

        classes = div.get("class")
        cls_list = classes if isinstance(classes, list) else []
        is_today = any("__today" in c for c in cls_list)
        is_holiday = _has_holiday_class(div)
        main_classes = main_div.get("class")
        main_cls_list = main_classes if isinstance(main_classes, list) else []
        is_disabled = main_div.get("aria-disabled") == "true" or any(
            "__disabled" in c for c in main_cls_list
        )
        cells.append(
            ParsedHomeGridCell(
                jalali_day=j_day,
                gregorian_day=g_day,
                hijri_day=h_day,
                is_disabled=is_disabled,
                is_today=is_today,
                is_holiday=is_holiday,
            )
        )
    return tuple(cells)


def _extract_month_events(soup: BeautifulSoup) -> dict[int, tuple[Occasion, ...]]:
    grouped: dict[int, list[Occasion]] = {}
    for item in soup.find_all(["div", "li", "a"], class_=True):
        if not _has_class_part(item, "EventListItem", "__root"):
            continue
        date_span = next(
            (s for s in item.find_all("span") if _has_class_part(s, "__date")),
            None,
        )
        event_span = next(
            (s for s in item.find_all("span") if _has_class_part(s, "__event")),
            None,
        )
        if date_span is None or event_span is None:
            continue
        date_str = to_ascii_digits(_clean_text(date_span.get_text()))
        num_match = re.search(r"(\d+)", date_str)
        if not num_match:
            continue
        day_num = int(num_match.group(1))
        text = _clean_text(event_span.get_text(" ", strip=True))
        if not text:
            continue
        is_hol = _has_holiday_class(item)
        url = _resolve_url(str(item.get("href", ""))) if item.name == "a" else ""
        grouped.setdefault(day_num, []).append(Occasion(text=text, url=url, is_holiday=is_hol))

    return {day: tuple(items) for day, items in grouped.items()}


def parse_home_html(html: str, reference_g: dt.date | None = None) -> ParsedHomePage | None:
    """Parse https://www.time.ir/ homepage for monthly grid and month events."""
    if not html.strip():
        return None
    soup = BeautifulSoup(html, "lxml")
    jalali, gregorian, hijri, j_month, h_month, zodiac = _extract_date_boxes(soup)
    if not gregorian.is_valid():
        return None
    if not jalali.is_valid():
        ref = reference_g or dt.date(gregorian.year, gregorian.month, gregorian.day)
        jalali = gregorian_to_jalali(ref)

    grid_cells = _extract_grid_cells(soup)
    today_cell_holiday = any(cell.is_today and cell.is_holiday for cell in grid_cells)
    month_events = _extract_month_events(soup)
    season_key = _extract_season(soup, jalali.month)

    return ParsedHomePage(
        jalali=jalali,
        gregorian=gregorian,
        hijri=hijri,
        jalali_month_name=j_month or jalali_month_name(jalali.month),
        hijri_month_name=h_month or (hijri_month_name_fa(hijri.month) if hijri.is_valid() else ""),
        zodiac_name_fa=zodiac or zodiac_for_jalali_month(jalali.month),
        season_key=season_key,
        grid_cells=grid_cells,
        month_events_by_day=month_events,
        today_cell_holiday=today_cell_holiday,
    )


def _walk_hijri_dates(
    anchor_idx: int,
    anchor_year: int,
    anchor_month: int,
    hijri_days: list[int],
) -> list[CalendarDate]:
    """Propagate Hijri (year, month, day) forward and backward from one known anchor cell."""
    total = len(hijri_days)
    if not (0 <= anchor_idx < total) or anchor_year <= 0 or not (1 <= anchor_month <= 12):
        return []
    result = [CalendarDate(0, 0, 0)] * total
    anchor_day = hijri_days[anchor_idx]
    if not (1 <= anchor_day <= 30):
        return []
    result[anchor_idx] = CalendarDate(anchor_year, anchor_month, anchor_day)

    cur_y, cur_m, cur_d = anchor_year, anchor_month, anchor_day
    for idx in range(anchor_idx + 1, total):
        d = hijri_days[idx]
        if d < cur_d:
            cur_m += 1
            if cur_m > 12:
                cur_m = 1
                cur_y += 1
        cur_d = d
        result[idx] = CalendarDate(cur_y, cur_m, cur_d)

    cur_y, cur_m, cur_d = anchor_year, anchor_month, anchor_day
    for idx in range(anchor_idx - 1, -1, -1):
        d = hijri_days[idx]
        if d > cur_d:
            cur_m -= 1
            if cur_m < 1:
                cur_m = 12
                cur_y -= 1
        cur_d = d
        result[idx] = CalendarDate(cur_y, cur_m, cur_d)

    return result


def _merge_day_occasions(
    primary: tuple[Occasion, ...],
    secondary: tuple[Occasion, ...],
) -> tuple[Occasion, ...]:
    """Combine occasion tuples preserving order, deduplicating text, holidays first."""
    by_text: dict[str, Occasion] = {}
    for occ in (*primary, *secondary):
        key = occ.text.strip()
        if not key:
            continue
        prev = by_text.get(key)
        if prev is None:
            by_text[key] = occ
        else:
            by_text[key] = Occasion(
                text=prev.text,
                url=prev.url or occ.url,
                is_holiday=prev.is_holiday or occ.is_holiday,
            )
    merged = sorted(by_text.values(), key=lambda o: not o.is_holiday)
    return tuple(merged)


def _build_month_calendar_from_home(
    home: ParsedHomePage,
    today_g: dt.date,
) -> MonthCalendar | None:
    if not home.grid_cells:
        return None

    j_year = home.jalali.year
    j_month = home.jalali.month
    first_g = jalali_to_gregorian(CalendarDate(j_year, j_month, 1))
    leading = sat_first_weekday_index(first_g)
    grid_start_g = first_g - dt.timedelta(days=leading)
    days_in_month = jalali_month_days(j_year, j_month)

    if len(home.grid_cells) < leading + days_in_month:
        return None

    anchor_idx: int | None = None
    for idx, raw in enumerate(home.grid_cells):
        if not raw.is_disabled and raw.jalali_day == home.jalali.day:
            anchor_idx = idx
            break

    hijri_dates: list[CalendarDate] = []
    if anchor_idx is not None and home.hijri.is_valid():
        hijri_dates = _walk_hijri_dates(
            anchor_idx,
            home.hijri.year,
            home.hijri.month,
            [cell.hijri_day for cell in home.grid_cells],
        )

    cells: list[MonthDayCell] = []
    all_month_events: list[Occasion] = []
    for idx, raw in enumerate(home.grid_cells):
        cell_g = grid_start_g + dt.timedelta(days=idx)
        cell_j = gregorian_to_jalali(cell_g)
        in_month = (cell_j.year == j_year and cell_j.month == j_month) and not raw.is_disabled
        cell_h = (
            hijri_dates[idx]
            if idx < len(hijri_dates) and hijri_dates[idx].is_valid()
            else gregorian_to_hijri_tabular(cell_g)
        )
        is_friday = cell_g.weekday() == 4
        if in_month:
            occasions = _merge_day_occasions(
                home.month_events_by_day.get(cell_j.day, ()),
                fixed_jalali_occasions(cell_j.month, cell_j.day),
            )
            all_month_events.extend(occasions)
        else:
            occasions = fixed_jalali_occasions(cell_j.month, cell_j.day)

        is_hol = raw.is_holiday or is_friday or any(o.is_holiday for o in occasions)
        cells.append(
            MonthDayCell(
                jalali=cell_j,
                gregorian=CalendarDate(cell_g.year, cell_g.month, cell_g.day),
                hijri=cell_h,
                is_current_month=in_month,
                is_today=cell_g == today_g,
                is_friday=is_friday,
                is_holiday=is_hol,
                occasions=occasions,
            )
        )

    return MonthCalendar(
        jalali_year=j_year,
        jalali_month=j_month,
        month_name=home.jalali_month_name or jalali_month_name(j_month),
        cells=tuple(cells),
        month_events=tuple(all_month_events),
        from_api=True,
    )


def merge_day_and_home(
    today_page: ParsedTodayPage | None,
    home_page: ParsedHomePage | None,
    target_g: dt.date | None = None,
) -> tuple[DaySnapshot, MonthCalendar | None]:
    """Combine /today and / parsed structures with local calendar math safely."""
    g_today = target_g or dt.date.today()
    expected_g = CalendarDate(g_today.year, g_today.month, g_today.day)
    local_snap = build_offline_day_snapshot(g_today)

    valid_today = today_page if (today_page and today_page.gregorian == expected_g) else None
    valid_home = home_page if (home_page and home_page.gregorian == expected_g) else None

    if valid_today is None and valid_home is None:
        return local_snap, None

    jalali = (
        valid_today.jalali
        if valid_today
        else (valid_home.jalali if valid_home else local_snap.jalali)
    )
    hijri = local_snap.hijri
    hijri_month = local_snap.hijri_month_name
    hijri_from_api = False

    if valid_today and valid_today.hijri.is_valid():
        hijri = valid_today.hijri
        hijri_month = valid_today.hijri_month_name or hijri_month_name_fa(hijri.month)
        hijri_from_api = True
    elif valid_home and valid_home.hijri.is_valid():
        hijri = valid_home.hijri
        hijri_month = valid_home.hijri_month_name or hijri_month_name_fa(hijri.month)
        hijri_from_api = True

    if valid_today and valid_today.occasions:
        occasions = valid_today.occasions
    elif valid_home:
        occasions = valid_home.month_events_by_day.get(jalali.day, ())
        if not occasions:
            occasions = fixed_jalali_occasions(jalali.month, jalali.day)
    else:
        occasions = local_snap.occasions

    is_friday = g_today.weekday() == 4
    today_holiday = is_friday or any(o.is_holiday for o in occasions)
    if valid_today and valid_today.is_holiday:
        today_holiday = True
    if valid_home and valid_home.today_cell_holiday:
        today_holiday = True

    season_key = (
        valid_today.season_key
        if valid_today
        else (valid_home.season_key if valid_home else local_snap.season_key)
    )
    _, season_fa = season_for_jalali_month(jalali.month)
    zodiac = (
        valid_today.zodiac_name_fa
        if valid_today
        else (valid_home.zodiac_name_fa if valid_home else local_snap.zodiac_name_fa)
    )
    j_month_name = (
        valid_today.jalali_month_name
        if valid_today
        else (valid_home.jalali_month_name if valid_home else local_snap.jalali_month_name)
    )

    snapshot = DaySnapshot(
        jalali=jalali,
        gregorian=expected_g,
        hijri=hijri,
        jalali_month_name=j_month_name or jalali_month_name(jalali.month),
        gregorian_month_name_fa=gregorian_month_name_fa(expected_g.month),
        gregorian_month_name_en=gregorian_month_name_en(expected_g.month),
        hijri_month_name=hijri_month,
        weekday_name=persian_weekday_name(g_today),
        season_key=season_key,
        season_name_fa=season_fa,
        zodiac_name_fa=zodiac,
        is_holiday=today_holiday,
        is_friday=is_friday,
        day_of_year=jalali_day_of_year(jalali),
        days_in_year=jalali_days_in_year(jalali.year),
        days_to_nowruz=days_until_nowruz(jalali),
        occasions=occasions,
        from_api=True,
        hijri_from_api=hijri_from_api,
        source_label="time.ir",
    )

    month_cal = _build_month_calendar_from_home(valid_home, g_today) if valid_home else None
    return snapshot, month_cal


_NEXT_F_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[\s*\d+\s*,\s*"((?:\\.|[^"\\])*)"\s*\]\)')
_DAY_LIST_RE = re.compile(r'"day_list"\s*:\s*\[')
_CDL_RE = re.compile(r'"calendar_detail_list"\s*:\s*\[')
_ACTION_ID_RE = re.compile(
    r'createServerReference\)\("([0-9a-f]{30,64})"[^)]{0,160}"fetchEventYearlyCalendarAction"'
)


def extract_yearly_action_id(js_or_html: str) -> str | None:
    """Extract Next.js server action ID for fetchEventYearlyCalendarAction if present."""
    match = _ACTION_ID_RE.search(js_or_html)
    return match.group(1) if match else None


def _decode_rsc_payload(payload: str) -> str:
    """Combine decoded self.__next_f chunks (HTML SSR) or return Next-Action body as-is."""
    chunks = _NEXT_F_PUSH_RE.findall(payload)
    if not chunks:
        return payload
    parts: list[str] = []
    for raw in chunks:
        try:
            decoded = json.loads(f'"{raw}"')
            if isinstance(decoded, str):
                parts.append(decoded)
        except json.JSONDecodeError:
            continue
    return "".join(parts) if parts else payload


def _find_month_object_start(text: str, day_list_pos: int) -> int:
    """Locate the opening brace of the month object containing day_list_pos."""
    window_start = max(0, day_list_pos - 4096)
    cdl_matches = list(_CDL_RE.finditer(text, window_start, day_list_pos))
    if cdl_matches:
        brace = text.rfind("{", window_start, cdl_matches[-1].start())
        if brace != -1:
            return brace

    depth = 0
    in_str = False
    for idx in range(day_list_pos - 1, window_start - 1, -1):
        ch = text[idx]
        if ch == '"':
            bs = 0
            k = idx - 1
            while k >= 0 and text[k] == "\\":
                bs += 1
                k -= 1
            if bs % 2 == 0:
                in_str = not in_str
            continue
        if in_str:
            continue
        if ch == "}":
            depth += 1
        elif ch == "{":
            if depth == 0:
                return idx
            depth -= 1
    return -1


def _parse_month_json_entry(
    entry: dict[str, Any],
    target_year: int | None,
    today_g: dt.date,
) -> MonthCalendar | None:
    cdl = entry.get("calendar_detail_list")
    day_list = entry.get("day_list")
    if not isinstance(cdl, list) or not isinstance(day_list, list) or not day_list:
        return None

    j_year = 0
    j_month = 0
    j_month_title = ""
    h_start_year = 0
    h_start_month = 0

    for detail in cdl:
        if not isinstance(detail, dict):
            continue
        base = detail.get("base")
        m_list = detail.get("month_list")
        if not isinstance(m_list, list) or not m_list or not isinstance(m_list[0], dict):
            continue
        first_m = m_list[0]
        if base == 0:
            y_val = first_m.get("year")
            m_val = first_m.get("month_index")
            if isinstance(y_val, int) and isinstance(m_val, int):
                j_year = y_val
                j_month = m_val
                j_month_title = _clean_text(str(first_m.get("month_title", "")))
        elif base == 2:
            y_val = first_m.get("year")
            m_val = first_m.get("month_index")
            if isinstance(y_val, int) and isinstance(m_val, int):
                h_start_year = y_val
                h_start_month = m_val

    if j_year <= 0 or not (1 <= j_month <= 12):
        return None
    if target_year is not None and j_year != target_year:
        return None

    first_g = jalali_to_gregorian(CalendarDate(j_year, j_month, 1))
    leading = sat_first_weekday_index(first_g)
    grid_start_g = first_g - dt.timedelta(days=leading)
    days_in_month = jalali_month_days(j_year, j_month)
    if len(day_list) < leading + days_in_month:
        return None

    events_raw = entry.get("event_list")
    grouped_events: dict[int, list[Occasion]] = {}
    hijri_anchor_by_day: dict[int, tuple[int, int, int]] = {}
    if isinstance(events_raw, list):
        for ev in events_raw:
            if not isinstance(ev, dict):
                continue
            ev_month = ev.get("jalali_month")
            ev_day = ev.get("jalali_day")
            title = _clean_text(str(ev.get("title", "")))
            if not isinstance(ev_month, int) or not isinstance(ev_day, int):
                continue
            if ev_month != j_month or not (1 <= ev_day <= days_in_month):
                continue
            hy, hm, hd = ev.get("hijri_year"), ev.get("hijri_month"), ev.get("hijri_day")
            if (
                isinstance(hy, int)
                and isinstance(hm, int)
                and isinstance(hd, int)
                and hy > 0
                and 1 <= hm <= 12
                and 1 <= hd <= 30
            ):
                hijri_anchor_by_day.setdefault(ev_day, (hy, hm, hd))
            if not title:
                continue
            seo = ev.get("seo")
            page_url = ""
            if isinstance(seo, dict):
                raw_url = seo.get("page_url") or seo.get("canonical_url") or ""
                if isinstance(raw_url, str) and raw_url.strip():
                    page_url = _resolve_url(raw_url.strip())
            is_hol = bool(ev.get("is_holiday", False))
            grouped_events.setdefault(ev_day, []).append(
                Occasion(text=title, url=page_url, is_holiday=is_hol)
            )

    hijri_days_raw: list[int] = []
    for raw_cell in day_list:
        val = raw_cell.get("index_in_base3") if isinstance(raw_cell, dict) else 0
        hijri_days_raw.append(int(val) if isinstance(val, int) else 0)

    anchor_idx = leading
    anchor_y = h_start_year
    anchor_m = h_start_month
    for day_num, (hy, hm, hd) in hijri_anchor_by_day.items():
        idx_candidate = leading + day_num - 1
        if 0 <= idx_candidate < len(hijri_days_raw) and hijri_days_raw[idx_candidate] == hd:
            anchor_idx = idx_candidate
            anchor_y = hy
            anchor_m = hm
            break

    hijri_dates = _walk_hijri_dates(anchor_idx, anchor_y, anchor_m, hijri_days_raw)

    cells: list[MonthDayCell] = []
    all_month_events: list[Occasion] = []
    for idx, raw_cell in enumerate(day_list):
        if not isinstance(raw_cell, dict):
            continue
        cell_g = grid_start_g + dt.timedelta(days=idx)
        cell_j = gregorian_to_jalali(cell_g)
        enabled = bool(raw_cell.get("enabled", False))
        in_month = enabled and cell_j.year == j_year and cell_j.month == j_month
        cell_h = (
            hijri_dates[idx]
            if idx < len(hijri_dates) and hijri_dates[idx].is_valid()
            else gregorian_to_hijri_tabular(cell_g)
        )
        is_friday = cell_g.weekday() == 4
        if in_month:
            api_day_events = tuple(grouped_events.get(cell_j.day, ()))
            occasions = _merge_day_occasions(
                api_day_events,
                fixed_jalali_occasions(cell_j.month, cell_j.day),
            )
            all_month_events.extend(occasions)
        else:
            occasions = fixed_jalali_occasions(cell_j.month, cell_j.day)

        cell_hol = (
            bool(raw_cell.get("is_holiday", False))
            or bool(raw_cell.get("is_weekend", False))
            or is_friday
            or any(o.is_holiday for o in occasions)
        )
        cells.append(
            MonthDayCell(
                jalali=cell_j,
                gregorian=CalendarDate(cell_g.year, cell_g.month, cell_g.day),
                hijri=cell_h,
                is_current_month=in_month,
                is_today=cell_g == today_g,
                is_friday=is_friday,
                is_holiday=cell_hol,
                occasions=occasions,
            )
        )

    return MonthCalendar(
        jalali_year=j_year,
        jalali_month=j_month,
        month_name=j_month_title or jalali_month_name(j_month),
        cells=tuple(cells),
        month_events=tuple(all_month_events),
        from_api=True,
    )


def stitch_adjacent_month_cells(
    months: dict[tuple[int, int], MonthCalendar],
) -> dict[tuple[int, int], MonthCalendar]:
    """Propagate known official occasions/holidays into adjacent leading/trailing cells."""
    if not months:
        return months

    in_month_lookup: dict[CalendarDate, MonthDayCell] = {}
    for cal in months.values():
        for cell in cal.cells:
            if cell.is_current_month:
                in_month_lookup[cell.jalali] = cell

    stitched: dict[tuple[int, int], MonthCalendar] = {}
    for key, cal in months.items():
        changed = False
        new_cells: list[MonthDayCell] = []
        for cell in cal.cells:
            if not cell.is_current_month:
                ref = in_month_lookup.get(cell.jalali)
                if ref is not None:
                    merged_occ = _merge_day_occasions(ref.occasions, cell.occasions)
                    new_hol = cell.is_holiday or ref.is_holiday
                    new_h = ref.hijri if ref.hijri.is_valid() else cell.hijri
                    if (
                        merged_occ != cell.occasions
                        or new_hol != cell.is_holiday
                        or new_h != cell.hijri
                    ):
                        changed = True
                        new_cells.append(
                            replace(
                                cell,
                                hijri=new_h,
                                is_holiday=new_hol,
                                occasions=merged_occ,
                            )
                        )
                        continue
            new_cells.append(cell)
        stitched[key] = replace(cal, cells=tuple(new_cells)) if changed else cal
    return stitched


def parse_event_year_payload(
    payload: str,
    target_year: int | None = None,
    today_g: dt.date | None = None,
) -> dict[tuple[int, int], MonthCalendar]:
    """Parse all months embedded in time.ir /event-year HTML or Next-Action RSC payload."""
    if not payload.strip():
        return {}
    ref_today = today_g or dt.date.today()
    decoded = _decode_rsc_payload(payload)
    decoder = json.JSONDecoder()
    months: dict[tuple[int, int], MonthCalendar] = {}

    for match in _DAY_LIST_RE.finditer(decoded):
        start = _find_month_object_start(decoded, match.start())
        if start == -1:
            continue
        try:
            obj, _ = decoder.raw_decode(decoded, start)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        parsed = _parse_month_json_entry(obj, target_year=target_year, today_g=ref_today)
        if parsed is not None:
            months[(parsed.jalali_year, parsed.jalali_month)] = parsed

    return stitch_adjacent_month_cells(months)

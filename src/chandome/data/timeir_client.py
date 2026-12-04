"""Background synchronization service for time.ir with exponential backoff and caching."""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import httpx

from chandome.core.iran_calendar_db import (
    build_offline_day_snapshot,
    build_offline_month_calendar,
)
from chandome.core.models import DaySnapshot, MonthCalendar
from chandome.data.cache_store import (
    load_cache,
    load_year_calendars,
    save_cache,
    save_year_calendars,
)
from chandome.data.timeir_parser import (
    ParsedHomePage,
    ParsedTodayPage,
    extract_yearly_action_id,
    merge_day_and_home,
    parse_event_year_payload,
    parse_home_html,
    parse_today_html,
    stitch_adjacent_month_cells,
)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
}
_DEFAULT_YEARLY_ACTION_ID = "7fca86ca1a4519af93bc69256c0d2820f70c1d7384"
_CHUNK_SRC_RE = re.compile(r'src="(/_next/static/chunks/[^"]+\.js[^"]*)"')


class CalendarService:
    """Thread-safe calendar service syncing today + month data from time.ir."""

    def __init__(
        self,
        cache_path: Path | None = None,
        on_update: Callable[[DaySnapshot, MonthCalendar], None] | None = None,
    ) -> None:
        self._cache_path = cache_path
        self._on_update = on_update
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._stop = False
        self._pending = False
        self._busy = False
        self._force_refresh = False
        self._failures = 0
        self._last_attempt: float = 0.0
        self._worker: threading.Thread | None = None
        self._action_id: str = _DEFAULT_YEARLY_ACTION_ID
        self._synced_years: set[int] = set()
        self._pending_years: list[int] = []
        self._active_year: int | None = None
        self._year_failures: dict[int, float] = {}

        today = dt.date.today()
        self._snapshot: DaySnapshot = build_offline_day_snapshot(today)
        self._year_calendars: dict[tuple[int, int], MonthCalendar] = {}
        self._month_calendar: MonthCalendar = build_offline_month_calendar(
            self._snapshot.jalali.year,
            self._snapshot.jalali.month,
            today_g=today,
        )

    def start(self) -> None:
        """Load local caches for today + full years if available and start worker thread."""
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop = False
            today = dt.date.today()
            cached_years = load_year_calendars(self._cache_path, today_g=today)
            if cached_years:
                self._year_calendars = stitch_adjacent_month_cells(cached_years)
            cached = load_cache(today, self._cache_path)
            if cached is not None:
                snap, month_cal = cached
                self._snapshot = snap
                key = (snap.jalali.year, snap.jalali.month)
                if key in self._year_calendars:
                    self._month_calendar = self._year_calendars[key]
                elif month_cal is not None:
                    self._month_calendar = month_cal
                    self._year_calendars[(month_cal.jalali_year, month_cal.jalali_month)] = (
                        month_cal
                    )
            else:
                key = (self._snapshot.jalali.year, self._snapshot.jalali.month)
                if key in self._year_calendars:
                    self._month_calendar = self._year_calendars[key]
            self._worker = threading.Thread(target=self._run, name="ChandomeSync", daemon=True)
            self._worker.start()

    def stop(self) -> None:
        """Signal worker thread to exit and wait briefly for clean shutdown."""
        with self._lock:
            self._stop = True
            self._cond.notify_all()
            worker = self._worker
        if worker is not None:
            worker.join(timeout=2.0)
        with self._lock:
            self._worker = None

    def _has_complete_year(self, year: int) -> bool:
        count = sum(1 for y, _ in self._year_calendars if y == year)
        return count >= 12 and year in self._synced_years

    def request_today(self, *, force: bool = False) -> None:
        """Queue an online refresh if today's data or current year calendar is incomplete/stale."""
        today = dt.date.today()
        with self._lock:
            if self._stop:
                return
            expected = (today.year, today.month, today.day)
            current = (
                self._snapshot.gregorian.year,
                self._snapshot.gregorian.month,
                self._snapshot.gregorian.day,
            )
            need_year = not self._has_complete_year(self._snapshot.jalali.year)
            if not force and self._snapshot.from_api and current == expected and not need_year:
                return
            if current != expected:
                self._snapshot = build_offline_day_snapshot(today)
                key = (self._snapshot.jalali.year, self._snapshot.jalali.month)
                self._month_calendar = self._year_calendars.get(
                    key,
                    build_offline_month_calendar(
                        self._snapshot.jalali.year,
                        self._snapshot.jalali.month,
                        today_g=today,
                    ),
                )
            if self._pending or self._busy:
                if force:
                    self._force_refresh = True
                return

            now = time.monotonic()
            retry_delay = 60.0
            if self._failures > 0:
                retry_delay = min(60.0, float(2 << min(self._failures - 1, 5)))
            if not force and self._last_attempt > 0 and (now - self._last_attempt) < retry_delay:
                return

            self._force_refresh = force
            self._pending = True
            self._cond.notify()

    def request_year(self, year: int) -> bool:
        """Queue a year fetch; return True while that year is queued or active."""
        if not (1350 <= year <= 1450):
            return False
        with self._lock:
            if self._stop or self._has_complete_year(year):
                return False
            if year == self._active_year or year in self._pending_years:
                return True
            last_fail = self._year_failures.get(year)
            if last_fail is not None and time.monotonic() - last_fail < 30.0:
                return False
            self._pending_years.append(year)
            self._cond.notify()
            return True

    def state(self) -> tuple[DaySnapshot, MonthCalendar]:
        """Return the latest thread-safe (DaySnapshot, MonthCalendar) pair."""
        today = dt.date.today()
        with self._lock:
            if (
                self._snapshot.gregorian.year,
                self._snapshot.gregorian.month,
                self._snapshot.gregorian.day,
            ) != (today.year, today.month, today.day):
                self._snapshot = build_offline_day_snapshot(today)
                key = (self._snapshot.jalali.year, self._snapshot.jalali.month)
                self._month_calendar = self._year_calendars.get(
                    key,
                    build_offline_month_calendar(
                        self._snapshot.jalali.year,
                        self._snapshot.jalali.month,
                        today_g=today,
                    ),
                )
            self._month_calendar = self._month_calendar.with_today(self._snapshot.gregorian)
            return self._snapshot, self._month_calendar

    def year_calendars(self) -> dict[tuple[int, int], MonthCalendar]:
        """Return a thread-safe copy of all loaded/fetched time.ir months."""
        with self._lock:
            return dict(self._year_calendars)

    def is_pending(self) -> bool:
        """Return True while an HTTP refresh is queued or active."""
        with self._lock:
            return self._pending or self._busy or bool(self._pending_years)

    def _refresh_yearly_action_id(self, client: httpx.Client, ey_html: str) -> str | None:
        direct = extract_yearly_action_id(ey_html)
        if direct:
            return direct
        for src in _CHUNK_SRC_RE.findall(ey_html)[:16]:
            try:
                r = client.get(f"https://www.time.ir{src}")
                if r.status_code == 200 and "fetchEventYearlyCalendarAction" in r.text:
                    found = extract_yearly_action_id(r.text)
                    if found:
                        return found
            except httpx.HTTPError:
                continue
        return None

    def _fetch_year_months(
        self,
        client: httpx.Client,
        year: int,
        today: dt.date,
        *,
        event_year_html: str | None = None,
    ) -> dict[tuple[int, int], MonthCalendar]:
        if event_year_html:
            parsed = parse_event_year_payload(event_year_html, target_year=year, today_g=today)
            if len(parsed) >= 12:
                return parsed

        for attempt in range(2):
            action_id = self._action_id
            post_headers = {
                **_HEADERS,
                "Origin": "https://www.time.ir",
                "Referer": "https://www.time.ir/event-year",
                "Accept": "text/x-component",
                "Content-Type": "text/plain;charset=UTF-8",
                "Next-Action": action_id,
            }
            try:
                r_post = client.post(
                    "https://www.time.ir/event-year",
                    headers=post_headers,
                    content=json.dumps([year]),
                )
                if r_post.status_code == 200 and r_post.text:
                    parsed = parse_event_year_payload(r_post.text, target_year=year, today_g=today)
                    if parsed:
                        return parsed
            except httpx.HTTPError:
                return {}

            if attempt == 0:
                html_src = event_year_html
                if not html_src:
                    try:
                        r_ey = client.get("https://www.time.ir/event-year")
                        if r_ey.status_code == 200:
                            html_src = r_ey.text
                    except httpx.HTTPError:
                        return {}
                if html_src:
                    new_id = self._refresh_yearly_action_id(client, html_src)
                    if new_id and new_id != self._action_id:
                        self._action_id = new_id
                        continue
            break
        return {}

    def _fetch_from_time_ir(
        self,
        today: dt.date,
    ) -> tuple[DaySnapshot, MonthCalendar, dict[tuple[int, int], MonthCalendar]] | None:
        today_parsed: ParsedTodayPage | None = None
        home_parsed: ParsedHomePage | None = None
        ey_html: str | None = None

        try:
            with httpx.Client(headers=_HEADERS, timeout=12.0, follow_redirects=True) as client:
                r_today = client.get("https://www.time.ir/today")
                if r_today.status_code == 200 and r_today.text:
                    today_parsed = parse_today_html(r_today.text, reference_g=today)

                r_home = client.get("https://www.time.ir/")
                if r_home.status_code == 200 and r_home.text:
                    home_parsed = parse_home_html(r_home.text, reference_g=today)

                r_ey = client.get("https://www.time.ir/event-year")
                if r_ey.status_code == 200 and r_ey.text:
                    ey_html = r_ey.text

                if today_parsed is None and home_parsed is None:
                    return None

                snap, month_cal = merge_day_and_home(today_parsed, home_parsed, target_g=today)
                if not snap.from_api:
                    return None

                year_map: dict[tuple[int, int], MonthCalendar] = {}
                cur_year_months = self._fetch_year_months(
                    client,
                    snap.jalali.year,
                    today,
                    event_year_html=ey_html,
                )
                year_map.update(cur_year_months)
                if snap.jalali.month >= 11:
                    next_year_months = self._fetch_year_months(client, snap.jalali.year + 1, today)
                    year_map.update(next_year_months)
        except httpx.HTTPError:
            return None

        resolved_month = year_map.get((snap.jalali.year, snap.jalali.month)) or month_cal
        if resolved_month is None:
            resolved_month = build_offline_month_calendar(
                snap.jalali.year, snap.jalali.month, today_g=today
            )
        else:
            today_cell = next((c for c in resolved_month.cells if c.is_today), None)
            if today_cell is not None:
                is_hol = snap.is_holiday or today_cell.is_holiday
                occs = snap.occasions or today_cell.occasions
                if is_hol != snap.is_holiday or occs != snap.occasions:
                    snap = replace(snap, is_holiday=is_hol, occasions=occs)

        return snap, resolved_month, year_map

    def _run(self) -> None:
        while True:
            req_today = False
            req_year: int | None = None
            with self._lock:
                self._cond.wait_for(
                    lambda: self._stop or self._pending or bool(self._pending_years)
                )
                if self._stop:
                    return
                if self._pending:
                    req_today = True
                    self._pending = False
                    self._force_refresh = False
                    self._busy = True
                    self._last_attempt = time.monotonic()
                elif self._pending_years:
                    req_year = self._pending_years.pop(0)
                    if self._has_complete_year(req_year):
                        continue
                    self._active_year = req_year
                    self._busy = True

            today = dt.date.today()
            callback: Callable[[DaySnapshot, MonthCalendar], None] | None = None
            snap_out: DaySnapshot | None = None
            month_out: MonthCalendar | None = None
            years_to_save: dict[tuple[int, int], MonthCalendar] | None = None

            if req_today:
                try:
                    result = self._fetch_from_time_ir(today)
                except Exception:
                    result = None
                with self._lock:
                    self._busy = False
                    if self._stop:
                        return
                    if result is not None:
                        snap_out, month_out, fetched_years = result
                        self._snapshot = snap_out
                        self._year_calendars.update(fetched_years)
                        self._year_calendars[(month_out.jalali_year, month_out.jalali_month)] = (
                            self._year_calendars.get(
                                (month_out.jalali_year, month_out.jalali_month),
                                month_out,
                            )
                        )
                        self._year_calendars = stitch_adjacent_month_cells(self._year_calendars)
                        for y_val in {k[0] for k in fetched_years}:
                            if sum(1 for ky, _ in self._year_calendars if ky == y_val) >= 12:
                                self._synced_years.add(y_val)
                        month_out = self._year_calendars.get(
                            (snap_out.jalali.year, snap_out.jalali.month),
                            month_out,
                        )
                        self._month_calendar = month_out
                        self._failures = 0
                        years_to_save = dict(self._year_calendars)
                        callback = self._on_update
                        if self._force_refresh:
                            self._force_refresh = False
                            self._pending = True
                            self._cond.notify()
                    else:
                        self._failures += 1
            elif req_year is not None:
                fetched_specific: dict[tuple[int, int], MonthCalendar] = {}
                try:
                    with httpx.Client(headers=_HEADERS, timeout=12.0, follow_redirects=True) as cl:
                        fetched_specific = self._fetch_year_months(cl, req_year, today)
                except Exception:
                    fetched_specific = {}
                with self._lock:
                    self._busy = False
                    self._active_year = None
                    if self._stop:
                        return
                    if fetched_specific:
                        self._year_calendars.update(fetched_specific)
                        self._year_calendars = stitch_adjacent_month_cells(self._year_calendars)
                        if sum(1 for y, _ in self._year_calendars if y == req_year) >= 12:
                            self._synced_years.add(req_year)
                            self._year_failures.pop(req_year, None)
                        else:
                            self._year_failures[req_year] = time.monotonic()
                        snap_out = self._snapshot
                        month_out = self._year_calendars.get(
                            (self._snapshot.jalali.year, self._snapshot.jalali.month),
                            self._month_calendar,
                        )
                        self._month_calendar = month_out
                        years_to_save = dict(self._year_calendars)
                        callback = self._on_update
                    else:
                        self._year_failures[req_year] = time.monotonic()

            if snap_out is not None and month_out is not None:
                if req_today:
                    save_cache(snap_out, month_out, self._cache_path)
                if years_to_save:
                    save_year_calendars(years_to_save, self._cache_path)
                if callback is not None:
                    callback(snap_out, month_out)

"""Main application orchestrator tying together taskbar clock tracking, sync, and UI."""

from __future__ import annotations

import os
import sys
import time
from dataclasses import replace

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from chandome import __version__
from chandome.core.calendar_math import to_persian_digits
from chandome.core.models import DaySnapshot, MonthCalendar
from chandome.data.timeir_client import CalendarService
from chandome.platform.win_startup import (
    ActivationSignal,
    SingleInstanceGuard,
    is_startup_enabled,
    set_startup_enabled,
    show_native_info_dialog,
)
from chandome.platform.win_taskbar import (
    ClockPlacement,
    TaskbarClockLocator,
    any_mouse_button_down,
    ensure_window_topmost,
    get_cursor_pos,
    is_taskbar_under_clock,
    suppress_native_clock_tooltip,
)
from chandome.platform.win_theme import (
    AppSettings,
    load_settings,
    read_windows_theme,
    resolve_is_dark,
    save_settings,
)
from chandome.ui.calendar_window import CalendarFlyoutWindow
from chandome.ui.fonts import ensure_fonts_loaded, resource_root
from chandome.ui.popover_window import PopoverWindow
from chandome.ui.tray_controller import TrayController

_HOVER_DELAY_SEC = 0.30
_DATA_WAIT_SEC = 1.0
_POLL_IDLE_MS = 60
_POLL_ACTIVE_MS = 16


class _SyncBridge(QObject):
    """Marshals background worker updates safely onto the Qt main GUI thread."""

    updated = Signal(object, object)


class ChandomeApp(QObject):
    """Application controller for Chandome? (چندمه؟)."""

    def __init__(
        self,
        qt_app: QApplication,
        *,
        activation: ActivationSignal | None = None,
        silent_start: bool = False,
    ) -> None:
        super().__init__(qt_app)
        self._qt_app = qt_app
        self._settings: AppSettings = load_settings()
        self._win_theme = read_windows_theme()
        self._startup_enabled = is_startup_enabled()
        self._activation = activation
        self._silent_start = silent_start

        self._bridge = _SyncBridge(self)
        self._bridge.updated.connect(self._on_calendar_updated)

        self._calendar = CalendarService(
            on_update=lambda snap, mon: self._bridge.updated.emit(snap, mon)
        )
        self._locator = TaskbarClockLocator()

        self._popover = PopoverWindow()
        self._flyout = CalendarFlyoutWindow()
        self._tray = TrayController(self)

        self._placements: list[ClockPlacement] = []
        self._active_placement: ClockPlacement | None = None
        self._hover_since: float = 0.0
        self._click_suppressed = False
        self._last_theme_check = 0.0
        self._last_topmost_check = 0.0
        self._rendered_day: tuple[int, int, int] | None = None
        self._own_pid = os.getpid()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(_POLL_IDLE_MS)
        self._poll_timer.timeout.connect(self._on_poll)

        self._activation_timer = QTimer(self)
        self._activation_timer.setInterval(400)
        self._activation_timer.timeout.connect(self._on_activation_request)

        self._popover.open_calendar_requested.connect(lambda: self._open_flyout(tab=0))
        self._popover.open_about_requested.connect(lambda: self._open_flyout(tab=2))

        self._flyout.settings_changed.connect(self._on_settings_changed)
        self._flyout.startup_toggled.connect(self._on_startup_toggled)
        self._flyout.refresh_requested.connect(lambda: self._calendar.request_today(force=True))
        self._flyout.year_requested.connect(self._on_year_requested)

        self._tray.open_calendar_requested.connect(lambda: self._open_flyout(tab=0))
        self._tray.open_settings_requested.connect(lambda: self._open_flyout(tab=2))
        self._tray.refresh_requested.connect(lambda: self._calendar.request_today(force=True))
        self._tray.startup_toggled.connect(self._on_startup_toggled)
        self._tray.exit_requested.connect(self.shutdown)

    def start(self) -> None:
        ensure_fonts_loaded()
        ico = resource_root() / "icons" / "chandome.ico"
        if ico.is_file():
            self._qt_app.setWindowIcon(QIcon(str(ico)))

        self._locator.start()
        self._calendar.start()
        self._calendar.request_today()

        self._apply_theme_and_data()
        self._tray.show()
        self._poll_timer.start()

        if self._activation is not None:
            self._activation_timer.start()
        if self._startup_enabled:
            set_startup_enabled(True)
        if not self._silent_start:
            QTimer.singleShot(900, self._announce_launch)

    def shutdown(self) -> None:
        self._poll_timer.stop()
        self._activation_timer.stop()
        self._popover.hide_immediately()
        self._flyout.hide_immediately()
        self._tray.hide()
        self._locator.stop()
        self._calendar.stop()
        self._qt_app.quit()

    def _on_calendar_updated(self, _snap: DaySnapshot, _month: MonthCalendar) -> None:
        self._apply_theme_and_data()

    def _on_year_requested(self, year: int) -> None:
        self._flyout.set_year_pending(year, self._calendar.request_year(year))

    def _on_settings_changed(self, settings: AppSettings) -> None:
        settings = replace(
            settings,
            last_notified_version=self._settings.last_notified_version,
        )
        self._settings = settings
        save_settings(settings)
        if not settings.enable_hover_popover:
            self._popover.hide_immediately()
        self._apply_theme_and_data()

    def _on_startup_toggled(self, enabled: bool) -> None:
        if set_startup_enabled(enabled):
            self._startup_enabled = is_startup_enabled()
        self._apply_theme_and_data()

    def _announce_launch(self) -> None:
        """Tell the user the app is ready and reveal the calendar on manual launches."""
        version = __version__
        version_fa = to_persian_digits(version)
        previous_version = self._settings.last_notified_version
        if previous_version != version:
            self._settings = replace(self._settings, last_notified_version=version)
            save_settings(self._settings)

        if previous_version == version:
            self._tray.notify(
                "چندمه؟ آماده استفاده است",
                (
                    f"نسخه {version_fa} در حال اجراست و پنجره تقویم باز شد. "
                    "آیکون چندمه؟ هم در سینی سیستم، کنار ساعت ویندوز، در دسترس است."
                ),
                msecs=6000,
            )
        elif not previous_version:
            self._tray.notify(
                "چندمه؟ نصب شد",
                (
                    f"نسخه {version_fa} روی کامپیوتر شما نصب شد و آماده استفاده است.\n"
                    "برای شروع، نشانگر ماوس را روی ساعت نوار وظیفه ببرید "
                    "یا روی آیکون چندمه؟ در سینی سیستم کلیک کنید."
                ),
                msecs=10000,
            )
        else:
            self._tray.notify(
                "چندمه؟ به‌روزرسانی شد",
                (
                    f"نسخه {version_fa} با موفقیت نصب شد و آماده استفاده است. "
                    "پنجره تقویم را همین حالا می‌بینید."
                ),
                msecs=8000,
            )

        QTimer.singleShot(600, lambda: self._open_flyout(tab=0))

    def _on_activation_request(self) -> None:
        """Reveal the calendar when a second Chandome.exe launch asks for it."""
        if self._activation is None or not self._activation.consume():
            return
        self._open_flyout(tab=0)
        self._tray.notify(
            "چندمه؟ از قبل در حال اجراست",
            "پنجره تقویم باز شد. آیکون چندمه؟ هم در سینی سیستم، کنار ساعت ویندوز، در دسترس است.",
            msecs=5000,
        )

    def _apply_theme_and_data(self) -> None:
        snap, month_cal = self._calendar.state()
        self._rendered_day = (snap.gregorian.year, snap.gregorian.month, snap.gregorian.day)
        is_dark = resolve_is_dark(self._settings, self._win_theme)
        blur = self._win_theme.transparency_enabled

        self._popover.configure_appearance(
            is_dark=is_dark,
            blur_enabled=blur,
            accent_override=self._settings.accent_override,
        )
        self._popover.set_snapshot(snap)

        self._flyout.configure(
            snapshot=snap,
            month_calendar=month_cal,
            settings=self._settings,
            startup_enabled=self._startup_enabled,
            is_dark=is_dark,
            blur_enabled=blur,
            year_calendars=self._calendar.year_calendars(),
        )

        self._tray.update_state(
            snap,
            show_day_icon=self._settings.show_tray_day_icon,
            system_light_taskbar=self._win_theme.system_light,
            accent_override=self._settings.accent_override,
            startup_enabled=self._startup_enabled,
        )

    def _preferred_placement(self) -> ClockPlacement | None:
        if self._active_placement is not None:
            return self._active_placement
        return self._placements[0] if self._placements else None

    def _open_flyout(self, *, tab: int = 0) -> None:
        self._hover_since = 0.0
        self._popover.hide_immediately()
        self._apply_theme_and_data()
        self._flyout.show_anchored(self._preferred_placement(), tab=tab)
        self._flyout.refresh_view_year()

    def _set_poll_interval(self, interval_ms: int) -> None:
        if self._poll_timer.interval() != interval_ms:
            self._poll_timer.setInterval(interval_ms)

    def _reset_hover(self) -> None:
        self._hover_since = 0.0
        self._popover.hide_animated()
        if not self._popover.isVisible():
            self._set_poll_interval(_POLL_IDLE_MS)

    def _on_poll(self) -> None:
        now = time.monotonic()
        if now - self._last_theme_check >= 2.0:
            self._last_theme_check = now
            self._calendar.request_today()
            snap, _ = self._calendar.state()
            day_key = (snap.gregorian.year, snap.gregorian.month, snap.gregorian.day)
            fresh_theme = read_windows_theme()
            if day_key != self._rendered_day or fresh_theme != self._win_theme:
                self._win_theme = fresh_theme
                self._apply_theme_and_data()
            self._flyout.refresh_view_year()

        self._placements = self._locator.placements()
        cursor = get_cursor_pos()

        matched: ClockPlacement | None = None
        if cursor is not None:
            for cand in self._placements:
                if cand.clock_rect.contains(cursor[0], cursor[1], inflate=2):
                    matched = cand
                    break

        if matched is not None:
            self._active_placement = matched
        elif self._active_placement is not None:
            still = next(
                (
                    p
                    for p in self._placements
                    if p.taskbar_hwnd == self._active_placement.taskbar_hwnd
                ),
                None,
            )
            self._active_placement = still or (self._placements[0] if self._placements else None)
        elif self._placements:
            self._active_placement = self._placements[0]

        if (
            self._popover.isVisible()
            and cursor is not None
            and any_mouse_button_down()
            and not self._popover.contains_screen_point(cursor[0], cursor[1], margin=2)
        ):
            self._hover_since = 0.0
            self._popover.hide_immediately()
            if self._active_placement and self._active_placement.clock_rect.contains(
                cursor[0], cursor[1], inflate=2
            ):
                self._click_suppressed = True
            return

        if self._flyout.isVisible() or not self._settings.enable_hover_popover:
            if self._popover.isVisible():
                self._popover.hide_immediately()
            self._set_poll_interval(_POLL_IDLE_MS)
            self._hover_since = 0.0
            return

        placement = self._active_placement
        if cursor is None or placement is None or not placement.taskbar_visible:
            self._reset_hover()
            return

        over_clock = placement.clock_rect.contains(cursor[0], cursor[1], inflate=2)
        over_popover = self._popover.contains_screen_point(cursor[0], cursor[1], margin=32)

        if not over_clock and not over_popover:
            self._click_suppressed = False
            self._reset_hover()
            return

        if over_clock:
            if any_mouse_button_down():
                self._click_suppressed = True
                self._hover_since = 0.0
                self._popover.hide_immediately()
                self._set_poll_interval(_POLL_IDLE_MS)
                return
            if self._click_suppressed:
                self._set_poll_interval(_POLL_IDLE_MS)
                return

        own_hwnds = {int(self._popover.winId())} if self._popover.isVisible() else set()
        if not is_taskbar_under_clock(placement, own_hwnds):
            self._reset_hover()
            return

        pop_visible = self._popover.isVisible()
        if over_clock or pop_visible:
            self._set_poll_interval(_POLL_ACTIVE_MS)
            hid_tooltip = suppress_native_clock_tooltip(placement, self._own_pid)
        else:
            self._set_poll_interval(_POLL_IDLE_MS)
            hid_tooltip = False

        if pop_visible and (hid_tooltip or (now - self._last_topmost_check) >= 0.10):
            self._last_topmost_check = now
            ensure_window_topmost(int(self._popover.winId()))

        if self._hover_since == 0.0:
            self._hover_since = now

        if not pop_visible and (now - self._hover_since) < _HOVER_DELAY_SEC:
            return

        snap, _ = self._calendar.state()
        if (
            not pop_visible
            and not snap.from_api
            and self._calendar.is_pending()
            and (now - self._hover_since) < _DATA_WAIT_SEC
        ):
            return

        if not pop_visible:
            self._popover.show_anchored(snap, placement)
            suppress_native_clock_tooltip(placement, self._own_pid)
            ensure_window_topmost(int(self._popover.winId()))
            self._last_topmost_check = now
        else:
            self._popover.set_snapshot(snap)
            self._popover.refresh_anchor(placement)


def run_app() -> int:
    """Application entrypoint with Windows single-instance protection."""
    args = sys.argv[1:]
    smoke_test = "--smoke-test" in args
    autostart = "--autostart" in args
    guard = SingleInstanceGuard(
        name="Local\\Chandome.SmokeTest.Mutex"
        if smoke_test
        else "Local\\Chandome.SingleInstance.Mutex"
    )
    activation = ActivationSignal(
        "Local\\Chandome.SmokeTest.Activate.Event"
        if smoke_test
        else "Local\\Chandome.Activate.Event"
    )
    if not guard.acquire():
        if not activation.notify():
            show_native_info_dialog(
                "چندمه؟",
                "چندمه؟ از قبل روی این کامپیوتر در حال اجراست. "
                "آیکون آن را در سینی سیستم، کنار ساعت ویندوز، پیدا کنید.",
            )
        return 0

    try:
        activation.create()
        qt_app = QApplication(sys.argv)
        qt_app.setApplicationName("Chandome")
        qt_app.setApplicationDisplayName("چندمه؟")
        qt_app.setApplicationVersion(__version__)
        qt_app.setQuitOnLastWindowClosed(False)
        qt_app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        controller = ChandomeApp(
            qt_app,
            activation=activation,
            silent_start=smoke_test or autostart,
        )
        controller.start()
        if smoke_test:
            QTimer.singleShot(350, controller.shutdown)
        return int(qt_app.exec())
    finally:
        activation.close()
        guard.release()

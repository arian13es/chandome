"""System Tray icon controller with dynamic Persian day badge and Persian menu."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QColor, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from chandome.core.calendar_math import to_persian_digits
from chandome.core.models import DaySnapshot
from chandome.ui.fonts import resource_root
from chandome.ui.persian_art import render_tray_day_icon
from chandome.ui.theme import build_palette


class TrayController(QObject):
    """Manages QSystemTrayIcon appearance, dynamic day icon, and context menu."""

    open_calendar_requested = Signal()
    open_settings_requested = Signal()
    refresh_requested = Signal()
    startup_toggled = Signal(bool)
    exit_requested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(self)
        self._menu = QMenu()

        self._act_open = QAction("تقویم کامل و مبدل", self._menu)
        self._act_refresh = QAction("همگام‌سازی با time.ir", self._menu)
        self._act_settings = QAction("تنظیمات و درباره چندمه؟", self._menu)
        self._act_startup = QAction("اجرا همراه با ویندوز", self._menu)
        self._act_startup.setCheckable(True)
        self._act_exit = QAction("خروج", self._menu)

        self._menu.addAction(self._act_open)
        self._menu.addAction(self._act_refresh)
        self._menu.addSeparator()
        self._menu.addAction(self._act_settings)
        self._menu.addAction(self._act_startup)
        self._menu.addSeparator()
        self._menu.addAction(self._act_exit)

        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)
        self._act_open.triggered.connect(self.open_calendar_requested.emit)
        self._act_refresh.triggered.connect(self.refresh_requested.emit)
        self._act_settings.triggered.connect(self.open_settings_requested.emit)
        self._act_startup.toggled.connect(self.startup_toggled.emit)
        self._act_exit.triggered.connect(self.exit_requested.emit)

        self._last_icon_key: tuple[int, bool, bool, bool, str, str] | None = None

    def show(self) -> None:
        self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    def notify(self, title: str, message: str, *, msecs: int = 8000) -> None:
        """Show a Windows toast/balloon notification through the tray icon."""
        self._tray.showMessage(
            title,
            message,
            QSystemTrayIcon.MessageIcon.Information,
            msecs,
        )

    def update_state(
        self,
        snapshot: DaySnapshot,
        *,
        show_day_icon: bool,
        system_light_taskbar: bool,
        accent_override: str,
        startup_enabled: bool,
    ) -> None:
        self._act_startup.blockSignals(True)
        self._act_startup.setChecked(startup_enabled)
        self._act_startup.blockSignals(False)

        tooltip = (
            f"چندمه؟ — {snapshot.weekday_name} "
            f"{to_persian_digits(str(snapshot.jalali.day))} "
            f"{snapshot.jalali_month_name} "
            f"{to_persian_digits(str(snapshot.jalali.year))}"
        )
        self._tray.setToolTip(tooltip)

        icon_key = (
            snapshot.jalali.day,
            snapshot.is_holiday,
            show_day_icon,
            system_light_taskbar,
            accent_override,
            snapshot.season_key,
        )
        if icon_key == self._last_icon_key:
            return
        self._last_icon_key = icon_key

        if show_day_icon:
            pal = build_palette(
                is_dark=not system_light_taskbar,
                season_key=snapshot.season_key,
                is_holiday=snapshot.is_holiday,
                accent_override=accent_override,
            )
            icon = render_tray_day_icon(
                snapshot.jalali.day,
                is_holiday=snapshot.is_holiday,
                system_light_taskbar=system_light_taskbar,
                accent_color=QColor(pal.accent),
                size=64,
            )
            self._tray.setIcon(icon)
        else:
            ico_path = resource_root() / "icons" / "chandome.ico"
            self._tray.setIcon(QIcon(str(ico_path)) if ico_path.is_file() else QIcon())

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_calendar_requested.emit()

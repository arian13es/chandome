"""Interactive Windows 11 frosted-glass flyout: Monthly Calendar, Date Converter & Settings."""

from __future__ import annotations

import datetime as dt
import webbrowser
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import quote_plus

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QTextOption,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from chandome import __version__
from chandome.core.calendar_math import (
    PERSIAN_WEEKDAY_SHORT,
    gregorian_month_name_en,
    gregorian_month_name_fa,
    gregorian_to_hijri_tabular,
    gregorian_to_jalali,
    hijri_month_days_tabular,
    hijri_month_name_fa,
    hijri_to_gregorian_tabular,
    jalali_month_days,
    jalali_month_name,
    jalali_to_gregorian,
    persian_weekday_name,
    to_persian_digits,
)
from chandome.core.iran_calendar_db import build_offline_month_calendar, fixed_jalali_occasions
from chandome.core.models import CalendarDate, DaySnapshot, MonthCalendar, MonthDayCell, Occasion
from chandome.platform.win_backdrop import apply_acrylic_backdrop
from chandome.platform.win_taskbar import ClockPlacement
from chandome.platform.win_theme import AppSettings, ThemeMode
from chandome.ui.fonts import make_font
from chandome.ui.persian_art import (
    draw_brand_crest,
    draw_rtl_text,
    draw_vector_chevron,
    draw_vector_close_icon,
    paint_glass_shell,
)
from chandome.ui.theme import build_palette

if TYPE_CHECKING:
    from PySide6.QtGui import QEnterEvent


@dataclass(slots=True)
class _GridCellHit:
    rect: QRectF
    cell: MonthDayCell


@dataclass(slots=True)
class _CopyBoxHit:
    rect: QRectF
    title: str
    value: str
    sub: str


class _GlassComboBox(QComboBox):
    """Flat modern RTL QComboBox with vector chevron (no native 3D drop-down bevel)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._arrow_color = QColor("#334155")

    def set_arrow_color(self, color: QColor) -> None:
        self._arrow_color = color
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(self._arrow_color, 1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx = 15.0
        cy = float(self.height()) / 2.0 + 1.0
        painter.drawLine(QPointF(cx - 4.0, cy - 2.5), QPointF(cx, cy + 2.0))
        painter.drawLine(QPointF(cx, cy + 2.0), QPointF(cx + 4.0, cy - 2.5))
        painter.end()


class CalendarFlyoutWindow(QWidget):
    """Full interactive monthly calendar, offline date converter, and settings flyout."""

    settings_changed = Signal(object)
    startup_toggled = Signal(bool)
    refresh_requested = Signal()
    year_requested = Signal(int)

    _WIDTH = 436
    _HEIGHT = 656
    _RADIUS = 8.0

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(self._WIDTH, self._HEIGHT)
        self.setMouseTracking(True)

        self._snapshot: DaySnapshot | None = None
        self._api_month: MonthCalendar | None = None
        self._month_cache: dict[tuple[int, int], MonthCalendar] = {}
        self._requested_years: set[int] = set()
        self._settings = AppSettings()
        self._startup_enabled = False
        self._is_dark = True
        self._blur_enabled = True
        self._palette = build_palette(is_dark=True, season_key="autumn", is_holiday=False)

        today = dt.date.today()
        j_today = gregorian_to_jalali(today)
        self._view_year = j_today.year
        self._view_month = j_today.month
        self._selected_jalali = j_today
        self._active_tab = 0

        self._tab_rects: list[QRectF] = []
        self._close_rect = QRectF()
        self._prev_month_rect = QRectF()
        self._next_month_rect = QRectF()
        self._today_btn_rect = QRectF()
        self._grid_hits: list[_GridCellHit] = []
        self._day_copy_rects: list[_CopyBoxHit] = []
        self._occ_rects: list[tuple[QRectF, Occasion]] = []

        self._theme_pills: list[tuple[QRectF, ThemeMode, str]] = []
        self._accent_pills: list[tuple[QRectF, str, str]] = []
        self._toggle_rows: list[tuple[QRectF, str, str, bool]] = []
        self._sync_btn_rect = QRectF()
        self._github_rect = QRectF(18.0 + 12.0, 108.0 + 38.0, 128.0, 22.0)

        self._hover_tag = ""
        self._copied_tag = ""
        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.timeout.connect(self._clear_copied)

        self._last_backdrop_key: tuple[bool, bool] | None = None
        self._ignore_deactivate_until = 0.0

        self._build_converter_overlay()
        self._sync_converter_visibility()
        self._recompute_hitboxes()

    def _build_converter_overlay(self) -> None:
        self._conv_panel = QWidget(self)
        self._conv_panel.setGeometry(18, 108, self._WIDTH - 36, 476)
        self._conv_panel.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self._conv_panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        root = QVBoxLayout(self._conv_panel)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(12)

        self._conv_title = QLabel("تبدیل آنی تاریخ خورشیدی، میلادی و قمری")
        self._conv_title.setAlignment(
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignAbsolute
            | Qt.AlignmentFlag.AlignVCenter
        )
        self._conv_title.setFont(make_font(13.5, QFont.Weight.DemiBold))
        root.addWidget(self._conv_title)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(8)

        self._conv_system = _GlassComboBox()
        self._conv_system.addItem("خورشیدی", "jalali")
        self._conv_system.addItem("میلادی", "gregorian")
        self._conv_system.addItem("قمری (حسابی)", "hijri")
        self._conv_system.setFont(make_font(12.5, QFont.Weight.Medium))
        self._conv_system.setMinimumHeight(36)

        self._conv_day = QSpinBox()
        self._conv_day.setRange(1, 31)
        self._conv_day.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self._conv_day.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._conv_day.setFont(make_font(13.5, QFont.Weight.DemiBold))
        self._conv_day.setMinimumHeight(36)

        self._conv_month = QSpinBox()
        self._conv_month.setRange(1, 12)
        self._conv_month.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self._conv_month.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._conv_month.setFont(make_font(13.5, QFont.Weight.DemiBold))
        self._conv_month.setMinimumHeight(36)

        self._conv_year = QSpinBox()
        self._conv_year.setRange(1200, 2200)
        self._conv_year.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self._conv_year.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._conv_year.setFont(make_font(13.5, QFont.Weight.DemiBold))
        self._conv_year.setMinimumHeight(36)

        controls_row.addWidget(self._conv_system, 2)
        controls_row.addWidget(self._conv_year, 2)
        controls_row.addWidget(self._conv_month, 1)
        controls_row.addWidget(self._conv_day, 1)
        root.addLayout(controls_row)

        cap_row = QHBoxLayout()
        cap_row.setSpacing(8)
        self._conv_caps: list[QLabel] = []
        for txt, stretch in (("تقویم مبدا", 2), ("سال", 2), ("ماه", 1), ("روز", 1)):
            cap = QLabel(txt)
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setFont(make_font(10.5, QFont.Weight.Normal))
            cap_row.addWidget(cap, stretch)
            self._conv_caps.append(cap)
        root.addLayout(cap_row)

        btn_row = QHBoxLayout()
        self._conv_today_btn = QPushButton("تنظیم روی امروز")
        self._conv_today_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._conv_today_btn.setFont(make_font(12.0, QFont.Weight.DemiBold))
        self._conv_today_btn.setMinimumHeight(30)
        btn_row.addWidget(self._conv_today_btn)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        self._conv_result_cards: list[tuple[QPushButton, QLabel, QLabel, str]] = []
        self._conv_meta_lbl = QLabel()
        self._conv_meta_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight
            | Qt.AlignmentFlag.AlignAbsolute
            | Qt.AlignmentFlag.AlignVCenter
        )
        self._conv_meta_lbl.setFont(make_font(13.5, QFont.Weight.Bold))
        root.addWidget(self._conv_meta_lbl)

        for _ in range(3):
            btn = QPushButton()
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setMinimumHeight(56)
            card_lay = QHBoxLayout(btn)
            card_lay.setContentsMargins(14, 6, 14, 6)
            card_lay.setSpacing(8)

            lbl_right = QLabel()
            lbl_right.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lbl_right.setAlignment(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignVCenter
            )
            lbl_right.setFont(make_font(12.5, QFont.Weight.Medium))

            lbl_left = QLabel()
            lbl_left.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lbl_left.setAlignment(
                Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignVCenter
            )
            lbl_left.setFont(make_font(13.5, QFont.Weight.Bold))

            card_lay.addWidget(lbl_right, 1)
            card_lay.addWidget(lbl_left)
            root.addWidget(btn)
            self._conv_result_cards.append((btn, lbl_right, lbl_left, ""))

        self._conv_copy_hint = QLabel("برای کپی هر تاریخ، روی کارت آن کلیک کنید")
        self._conv_copy_hint.setAlignment(
            Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter
        )
        self._conv_copy_hint.setFont(make_font(11.0, QFont.Weight.Normal))
        root.addWidget(self._conv_copy_hint)
        root.addStretch(1)

        self._conv_system.currentIndexChanged.connect(self._on_converter_system_changed)
        self._conv_year.valueChanged.connect(self._update_converter_outputs)
        self._conv_month.valueChanged.connect(self._update_converter_outputs)
        self._conv_day.valueChanged.connect(self._update_converter_outputs)
        self._conv_today_btn.clicked.connect(self._reset_converter_today)
        for idx, (btn, _, _, _) in enumerate(self._conv_result_cards):
            btn.clicked.connect(lambda _chk=False, i=idx: self._copy_converter_result(i))

        self._reset_converter_today()

    def _apply_converter_qss(self) -> None:
        pal = self._palette
        card_bg = (
            f"rgba({pal.surface_card.red()},{pal.surface_card.green()},"
            f"{pal.surface_card.blue()},{pal.surface_card.alpha()})"
        )
        hover_bg = (
            f"rgba({pal.surface_card_hover.red()},{pal.surface_card_hover.green()},"
            f"{pal.surface_card_hover.blue()},{pal.surface_card_hover.alpha()})"
        )
        border_col = (
            f"rgba({pal.surface_border.red()},{pal.surface_border.green()},"
            f"{pal.surface_border.blue()},{pal.surface_border.alpha()})"
        )
        accent_hex = pal.accent.name()
        text_hex = pal.text_primary.name()
        muted_hex = pal.text_muted.name()
        self._conv_title.setStyleSheet(f"color: {text_hex}; background: transparent;")
        self._conv_meta_lbl.setStyleSheet(f"color: {accent_hex}; background: transparent;")
        self._conv_copy_hint.setStyleSheet(f"color: {muted_hex}; background: transparent;")
        for cap in self._conv_caps:
            cap.setStyleSheet(f"color: {muted_hex}; background: transparent;")
        sec_hex = pal.text_secondary.name()
        for _btn, lbl_r, lbl_l, _val in self._conv_result_cards:
            lbl_r.setStyleSheet(f"color: {sec_hex}; background: transparent;")
            lbl_l.setStyleSheet(f"color: {text_hex}; background: transparent;")

        dropdown_bg = "#161B26" if pal.is_dark else "#FFFFFF"
        self._conv_system.set_arrow_color(pal.text_secondary)
        input_qss = (
            f"QSpinBox, QComboBox {{ background: {card_bg}; color: {text_hex}; "
            f"border: 1px solid {border_col}; border-radius: 8px; padding: 4px 10px; }}"
            f"QComboBox {{ padding-left: 28px; }}"
            f"QComboBox::drop-down {{ subcontrol-origin: padding; "
            f"subcontrol-position: center left; "
            f"width: 26px; border: none; background: transparent; }}"
            f"QComboBox::down-arrow {{ image: none; width: 0px; height: 0px; }}"
            f"QSpinBox:hover, QComboBox:hover {{ border-color: {accent_hex}; }}"
            f"QComboBox QAbstractItemView {{ background: {dropdown_bg}; color: {text_hex}; "
            f"border: 1px solid {border_col}; border-radius: 8px; padding: 4px; outline: none; "
            f"selection-background-color: {accent_hex}; selection-color: #FFFFFF; }}"
            f"QPushButton {{ background: {card_bg}; color: {text_hex}; "
            f"border: 1px solid {border_col}; border-radius: 10px; "
            f"padding: 6px 12px; text-align: right; }}"
            f"QPushButton:hover {{ background: {hover_bg}; border-color: {accent_hex}; }}"
        )
        self._conv_panel.setStyleSheet(input_qss)
        accent_rgba = f"rgba({pal.accent.red()},{pal.accent.green()},{pal.accent.blue()},35)"
        self._conv_today_btn.setStyleSheet(
            f"QPushButton {{ background: {accent_rgba}; "
            f"color: {accent_hex}; border: 1px solid {accent_hex}; "
            f"border-radius: 8px; padding: 4px 12px; text-align: center; }}"
        )

    def _on_converter_system_changed(self) -> None:
        sys_key = str(self._conv_system.currentData())
        today = dt.date.today()
        self._conv_year.blockSignals(True)
        self._conv_month.blockSignals(True)
        self._conv_day.blockSignals(True)
        if sys_key == "jalali":
            j = gregorian_to_jalali(today)
            self._conv_year.setRange(1200, 1600)
            self._conv_year.setValue(j.year)
            self._conv_month.setValue(j.month)
            self._conv_day.setValue(j.day)
        elif sys_key == "gregorian":
            self._conv_year.setRange(1800, 2200)
            self._conv_year.setValue(today.year)
            self._conv_month.setValue(today.month)
            self._conv_day.setValue(today.day)
        else:
            h = gregorian_to_hijri_tabular(today)
            self._conv_year.setRange(1200, 1600)
            self._conv_year.setValue(h.year)
            self._conv_month.setValue(h.month)
            self._conv_day.setValue(h.day)
        self._conv_year.blockSignals(False)
        self._conv_month.blockSignals(False)
        self._conv_day.blockSignals(False)
        self._update_converter_outputs()

    def _reset_converter_today(self) -> None:
        self._conv_system.setCurrentIndex(0)
        self._on_converter_system_changed()

    def _update_converter_outputs(self) -> None:
        sys_key = str(self._conv_system.currentData())
        y = self._conv_year.value()
        m = self._conv_month.value()
        d = self._conv_day.value()

        try:
            if sys_key == "jalali":
                max_d = jalali_month_days(y, m)
                if d > max_d:
                    d = max_d
                    self._conv_day.blockSignals(True)
                    self._conv_day.setValue(d)
                    self._conv_day.blockSignals(False)
                g = jalali_to_gregorian(CalendarDate(y, m, d))
            elif sys_key == "gregorian":
                import calendar

                max_d = calendar.monthrange(y, m)[1]
                if d > max_d:
                    d = max_d
                    self._conv_day.blockSignals(True)
                    self._conv_day.setValue(d)
                    self._conv_day.blockSignals(False)
                g = dt.date(y, m, d)
            else:
                max_d = hijri_month_days_tabular(y, m)
                if d > max_d:
                    d = max_d
                    self._conv_day.blockSignals(True)
                    self._conv_day.setValue(d)
                    self._conv_day.blockSignals(False)
                g = hijri_to_gregorian_tabular(CalendarDate(y, m, d))

            j = gregorian_to_jalali(g)
            h = gregorian_to_hijri_tabular(g)
        except ValueError:
            self._conv_meta_lbl.setText("تاریخ واردشده معتبر نیست")
            for idx, (btn, lbl_r, lbl_l, _old) in enumerate(self._conv_result_cards):
                lbl_r.setText("?")
                lbl_l.setText("?")
                self._conv_result_cards[idx] = (btn, lbl_r, lbl_l, "")
            return

        wd = persian_weekday_name(g)
        j_full = (
            f"{to_persian_digits(str(j.day))} {jalali_month_name(j.month)} "
            f"{to_persian_digits(str(j.year))}"
        )
        self._conv_meta_lbl.setText(f"{wd}، {j_full}")

        j_str = to_persian_digits(j.format_slash())
        g_str = f"{g.year:04d}/{g.month:02d}/{g.day:02d}"
        h_str = to_persian_digits(h.format_slash())
        g_full = (
            f"{to_persian_digits(str(g.day))} {gregorian_month_name_fa(g.month)} "
            f"({gregorian_month_name_en(g.month)})"
        )
        h_full = (
            f"{to_persian_digits(str(h.day))} {hijri_month_name_fa(h.month)} "
            f"{to_persian_digits(str(h.year))}"
        )

        lines = [
            (f"خورشیدی، {j_full}", j_str),
            (f"میلادی، {g_full}", g_str),
            (f"قمری (تقریبی)، {h_full}", h_str),
        ]
        sec_hex = self._palette.text_secondary.name()
        pri_hex = self._palette.text_primary.name()
        for idx, (right_txt, left_txt) in enumerate(lines):
            btn, lbl_r, lbl_l, _ = self._conv_result_cards[idx]
            lbl_r.setText(right_txt)
            lbl_r.setStyleSheet(f"color: {sec_hex}; background: transparent;")
            lbl_l.setText(left_txt)
            lbl_l.setStyleSheet(f"color: {pri_hex}; background: transparent;")
            self._conv_result_cards[idx] = (btn, lbl_r, lbl_l, left_txt)

    def _copy_converter_result(self, idx: int) -> None:
        _btn, _lbl_r, lbl_l, copy_val = self._conv_result_cards[idx]
        if not copy_val:
            return
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(copy_val)
        lbl_l.setText("کپی شد ✓")
        lbl_l.setStyleSheet(f"color: {self._palette.success.name()}; background: transparent;")
        QTimer.singleShot(1300, self._update_converter_outputs)

    def _sync_converter_visibility(self) -> None:
        self._conv_panel.setVisible(self._active_tab == 1)

    def set_tab(self, tab_index: int) -> None:
        self._active_tab = max(0, min(2, tab_index))
        self._sync_converter_visibility()
        self._recompute_hitboxes()
        self.update()

    def configure(
        self,
        *,
        snapshot: DaySnapshot,
        month_calendar: MonthCalendar,
        settings: AppSettings,
        startup_enabled: bool,
        is_dark: bool,
        blur_enabled: bool,
        year_calendars: dict[tuple[int, int], MonthCalendar] | None = None,
    ) -> None:
        self._snapshot = snapshot
        self._api_month = month_calendar
        if year_calendars:
            self._month_cache = dict(year_calendars)
        if month_calendar.from_api:
            self._month_cache.setdefault(
                (month_calendar.jalali_year, month_calendar.jalali_month),
                month_calendar,
            )
        self._requested_years.difference_update(
            y for y in tuple(self._requested_years)
            if all((y, month) in self._month_cache for month in range(1, 13))
        )
        self._settings = settings
        self._startup_enabled = startup_enabled
        self._is_dark = is_dark
        self._blur_enabled = blur_enabled
        self._palette = build_palette(
            is_dark=is_dark,
            season_key=snapshot.season_key,
            is_holiday=snapshot.is_holiday,
            accent_override=settings.accent_override,
            blur_enabled=blur_enabled,
        )
        self._apply_converter_qss()
        self._apply_backdrop_if_needed()
        self._recompute_hitboxes()
        self.update()

    def show_anchored(self, placement: ClockPlacement | None, *, tab: int = 0) -> None:
        import time

        self.set_tab(tab)
        if placement is not None:
            scale = max(1.0, placement.dpi / 96.0)
            mon_l = round(placement.monitor_rect.left / scale)
            mon_t = round(placement.monitor_rect.top / scale)
            mon_r = round(placement.monitor_rect.right / scale)
            mon_b = round(placement.monitor_rect.bottom / scale)
            clk_r = round(placement.clock_rect.right / scale)
            clk_t = round(placement.clock_rect.top / scale)
            clk_b = round(placement.clock_rect.bottom / scale)

            x = max(mon_l + 10, min(clk_r - self._WIDTH, mon_r - self._WIDTH - 10))
            y = clk_t - 10 - self._HEIGHT
            if y < mon_t + 10:
                y = min(mon_b - self._HEIGHT - 10, clk_b + 10)
            self.move(QPoint(x, y))
        else:
            screen = QApplication.primaryScreen()
            if screen is not None:
                avail = screen.availableGeometry()
                self.move(
                    avail.center().x() - self._WIDTH // 2,
                    avail.center().y() - self._HEIGHT // 2,
                )

        self._ignore_deactivate_until = time.monotonic() + 0.25
        self.show()
        self._apply_backdrop_if_needed()
        self.raise_()
        self.activateWindow()

    def _apply_backdrop_if_needed(self) -> None:
        if not self.isVisible():
            return
        key = (self._is_dark, self._blur_enabled)
        if key == self._last_backdrop_key:
            return
        self._last_backdrop_key = key
        apply_acrylic_backdrop(
            int(self.winId()),
            is_dark=self._is_dark,
            enable_blur=self._blur_enabled,
            round_corners=True,
        )

    def _active_month_calendar(self) -> MonthCalendar:
        today = dt.date.today()
        if self._snapshot is not None:
            current = self._snapshot.gregorian
            today = dt.date(current.year, current.month, current.day)
        today_key = CalendarDate(today.year, today.month, today.day)
        cached = self._month_cache.get((self._view_year, self._view_month))
        if cached is not None:
            return cached.with_today(today_key)
        if (
            self._api_month is not None
            and self._api_month.jalali_year == self._view_year
            and self._api_month.jalali_month == self._view_month
        ):
            return self._api_month.with_today(today_key)
        return build_offline_month_calendar(self._view_year, self._view_month, today_g=today)

    def _request_view_year_if_needed(self) -> None:
        if not (1350 <= self._view_year <= 1450):
            return
        if not all((self._view_year, month) in self._month_cache for month in range(1, 13)):
            self.year_requested.emit(self._view_year)

    def set_year_pending(self, year: int, pending: bool) -> None:
        """Display the service's actual request state, including retry cooldown."""
        was_pending = year in self._requested_years
        if pending:
            self._requested_years.add(year)
        else:
            self._requested_years.discard(year)
        if was_pending != pending and year == self._view_year:
            self.update()

    def refresh_view_year(self) -> None:
        """Retry incomplete years while the calendar tab is visible."""
        if self.isVisible() and self._active_tab == 0:
            self._request_view_year_if_needed()

    def _selected_cell(self, cal: MonthCalendar) -> MonthDayCell:
        for cell in cal.cells:
            if cell.jalali == self._selected_jalali:
                return cell
        for cell in cal.cells:
            if cell.is_today:
                return cell
        for cell in cal.cells:
            if cell.is_current_month:
                return cell
        return cal.cells[0]

    def _recompute_hitboxes(self) -> None:
        w = float(self._WIDTH)
        pad = 18.0

        self._close_rect = QRectF(pad, 16.0, 28.0, 28.0)

        tab_y = 63.0
        tab_h = 30.0
        inset = 3.0
        gap = 4.0
        tab_w = (w - 2.0 * pad - 2.0 * inset - 2.0 * gap) / 3.0
        self._tab_rects = [
            QRectF(w - pad - inset - tab_w, tab_y, tab_w, tab_h),
            QRectF(w - pad - inset - 2.0 * tab_w - gap, tab_y, tab_w, tab_h),
            QRectF(pad + inset, tab_y, tab_w, tab_h),
        ]

        self._next_month_rect = QRectF(pad, 108.0, 30.0, 28.0)
        self._prev_month_rect = QRectF(w - pad - 30.0, 108.0, 30.0, 28.0)
        self._today_btn_rect = QRectF(pad + 38.0, 109.0, 52.0, 26.0)

        cal = self._active_month_calendar()
        self._grid_hits.clear()
        grid_top = 172.0
        cols = 7
        col_gap = 5.0
        row_gap = 5.0
        cell_w = (w - 2.0 * pad - (cols - 1) * col_gap) / cols
        cell_h = 42.0

        for idx, cell in enumerate(cal.cells):
            r = idx // 7
            c = idx % 7
            x = w - pad - (c + 1) * cell_w - c * col_gap
            y = grid_top + r * (cell_h + row_gap)
            self._grid_hits.append(_GridCellHit(rect=QRectF(x, y, cell_w, cell_h), cell=cell))

        rows_count = max(5, (len(cal.cells) + 6) // 7)
        detail_top = grid_top + rows_count * (cell_h + row_gap) + 6.0

        sel = self._selected_cell(cal)
        self._day_copy_rects.clear()
        box_gap = 6.0
        box_w = (w - 2.0 * pad - 2.0 * box_gap) / 3.0
        copy_y = detail_top + 32.0
        j_str = to_persian_digits(sel.jalali.format_slash())
        g_str = sel.gregorian.format_slash()
        h_str = to_persian_digits(sel.hijri.format_slash())
        entries = [
            ("خورشیدی", j_str, jalali_month_name(sel.jalali.month)),
            ("میلادی", g_str, gregorian_month_name_en(sel.gregorian.month)),
            ("قمری", h_str, hijri_month_name_fa(sel.hijri.month)),
        ]
        for idx, (title, val, sub) in enumerate(entries):
            bx = w - pad - (idx + 1) * box_w - idx * box_gap
            self._day_copy_rects.append(
                _CopyBoxHit(rect=QRectF(bx, copy_y, box_w, 40.0), title=title, value=val, sub=sub)
            )

        self._occ_rects.clear()
        occ_y = copy_y + 48.0
        occasions = sel.occasions or fixed_jalali_occasions(sel.jalali.month, sel.jalali.day)
        if sel.is_today and self._snapshot is not None and self._snapshot.occasions:
            occasions = self._snapshot.occasions

        occ_fm = QFontMetricsF(make_font(11.5, QFont.Weight.Normal))
        occ_text_w = max(80.0, w - 2.0 * pad - 20.0)
        for occ in occasions[:3]:
            bounds = occ_fm.boundingRect(
                QRectF(0.0, 0.0, occ_text_w, 300.0),
                Qt.TextFlag.TextWordWrap,
                occ.text,
            )
            occ_h = max(24.0, bounds.height() + 8.0)
            if occ_y + occ_h <= self._HEIGHT - 12.0:
                self._occ_rects.append((QRectF(pad, occ_y, w - 2.0 * pad, occ_h), occ))
                occ_y += occ_h + 5.0
            else:
                break

        self._theme_pills.clear()
        theme_y = 206.0
        pill_w = (w - 2.0 * pad - 12.0) / 3.0
        t_items: list[tuple[ThemeMode, str]] = [
            ("auto", "خودکار"),
            ("dark", "تیره"),
            ("light", "روشن"),
        ]
        for i, (mode_val, lbl) in enumerate(t_items):
            px = w - pad - (i + 1) * pill_w - i * 6.0
            self._theme_pills.append((QRectF(px, theme_y, pill_w, 30.0), mode_val, lbl))

        self._accent_pills.clear()
        acc_y = 268.0
        acc_w = (w - 2.0 * pad - 18.0) / 4.0
        a_items = [
            ("seasonal", "فصلی"),
            ("emerald", "زمردی"),
            ("amber", "کهربایی"),
            ("sapphire", "لاجوردی"),
        ]
        for i, (key, lbl) in enumerate(a_items):
            px = w - pad - (i + 1) * acc_w - i * 6.0
            self._accent_pills.append((QRectF(px, acc_y, acc_w, 28.0), key, lbl))

        self._toggle_rows.clear()
        tog_y = 320.0
        toggles = [
            ("hover", "نمایش پاپ‌اور با هاور روی ساعت تسکبار", self._settings.enable_hover_popover),
            ("tray_day", "نمایش عدد روز جاری در آیکون تسکبار", self._settings.show_tray_day_icon),
            ("startup", "اجرای خودکار هنگام ورود به ویندوز", self._startup_enabled),
        ]
        for key, lbl, enabled in toggles:
            self._toggle_rows.append((QRectF(pad, tog_y, w - 2.0 * pad, 40.0), key, lbl, enabled))
            tog_y += 46.0

        self._sync_btn_rect = QRectF(pad, self._HEIGHT - 56.0, w - 2.0 * pad, 36.0)

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        pal = self._palette
        paint_glass_shell(
            painter, QRectF(0.0, 0.0, float(self._WIDTH), float(self._HEIGHT)), self._RADIUS, pal
        )

        pad = 18.0
        w = float(self._WIDTH)

        draw_brand_crest(painter, QRectF(w - pad - 34.0, 13.0, 34.0, 34.0))
        painter.setFont(make_font(17.5, QFont.Weight.ExtraBold))
        painter.setPen(pal.text_primary)
        draw_rtl_text(
            painter,
            QRectF(pad + 38.0, 14.0, w - 2.0 * pad - 80.0, 32.0),
            "چندمه؟",
        )

        close_hov = self._hover_tag == "close"
        painter.setPen(QPen(pal.surface_border if close_hov else Qt.GlobalColor.transparent, 1.0))
        painter.setBrush(pal.surface_card_hover if close_hov else pal.surface_card)
        painter.drawRoundedRect(self._close_rect, 8.0, 8.0)
        draw_vector_close_icon(
            painter,
            self._close_rect.center(),
            4.5,
            pal.text_primary if close_hov else pal.text_secondary,
        )

        tab_bg = QRectF(pad, 60.0, w - 2.0 * pad, 36.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pal.surface_pill)
        painter.drawRoundedRect(tab_bg, 11.0, 11.0)

        tab_names = ("تقویم ماهانه", "مبدل تاریخ", "تنظیمات و درباره")
        for idx, (t_rect, label) in enumerate(zip(self._tab_rects, tab_names, strict=True)):
            active = self._active_tab == idx
            hov = self._hover_tag == f"tab:{idx}"
            if active:
                if not pal.is_dark:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(15, 23, 42, 16))
                    painter.drawRoundedRect(t_rect.translated(0.0, 1.0), 8.0, 8.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.surface_card_hover)
                painter.drawRoundedRect(t_rect, 8.0, 8.0)
                ind_w = 24.0
                ind_r = QRectF(t_rect.center().x() - ind_w / 2.0, t_rect.bottom() - 3.2, ind_w, 2.2)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.accent)
                painter.drawRoundedRect(ind_r, 1.1, 1.1)
            elif hov:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.surface_card)
                painter.drawRoundedRect(t_rect, 8.0, 8.0)
            painter.setFont(make_font(12.0, QFont.Weight.Bold if active else QFont.Weight.Medium))
            painter.setPen(
                pal.text_primary if active else (pal.text_primary if hov else pal.text_muted)
            )
            painter.drawText(
                t_rect.adjusted(0.0, 0.0, 0.0, -1.0), Qt.AlignmentFlag.AlignCenter, label
            )

        if self._active_tab == 0:
            self._paint_calendar_tab(painter)
        elif self._active_tab == 2:
            self._paint_settings_tab(painter)

        painter.end()

    def _paint_calendar_tab(self, painter: QPainter) -> None:
        pal = self._palette
        w = float(self._WIDTH)
        pad = 18.0
        cal = self._active_month_calendar()

        for rect, tag, points_right in (
            (self._prev_month_rect, "prev_m", True),
            (self._next_month_rect, "next_m", False),
        ):
            hov = self._hover_tag == tag
            painter.setPen(QPen(pal.accent if hov else pal.surface_border, 1.0))
            painter.setBrush(pal.surface_card_hover if hov else pal.surface_card)
            painter.drawRoundedRect(rect, 8.0, 8.0)
            draw_vector_chevron(
                painter,
                rect.center(),
                4.5,
                pal.accent_text if hov else pal.text_primary,
                points_right=points_right,
            )

        today_hov = self._hover_tag == "today_btn"
        painter.setPen(QPen(pal.accent if today_hov else pal.surface_border, 1.0))
        painter.setBrush(pal.accent_soft if today_hov else pal.surface_card)
        painter.drawRoundedRect(self._today_btn_rect, 8.0, 8.0)
        painter.setFont(make_font(11.5, QFont.Weight.DemiBold))
        painter.setPen(pal.accent_text)
        painter.drawText(self._today_btn_rect, Qt.AlignmentFlag.AlignCenter, "امروز")

        title_rect = QRectF(
            self._today_btn_rect.right() + 6.0,
            106.0,
            self._prev_month_rect.left() - self._today_btn_rect.right() - 12.0,
            32.0,
        )
        painter.setFont(make_font(15.0, QFont.Weight.Bold))
        painter.setPen(pal.text_primary)
        draw_rtl_text(
            painter,
            title_rect,
            f"{cal.month_name} {to_persian_digits(str(cal.jalali_year))}",
        )

        hdr_strip = QRectF(pad, 141.0, w - 2.0 * pad, 24.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pal.surface_pill)
        painter.drawRoundedRect(hdr_strip, 7.0, 7.0)

        cols = 7
        col_gap = 5.0
        cell_w = (w - 2.0 * pad - (cols - 1) * col_gap) / cols
        painter.setFont(make_font(11.0, QFont.Weight.Bold))
        for c, label in enumerate(PERSIAN_WEEKDAY_SHORT):
            x = w - pad - (c + 1) * cell_w - c * col_gap
            r = QRectF(x, 142.0, cell_w, 22.0)
            painter.setPen(pal.holiday if c == 6 else pal.text_muted)
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter, label)

        j_font = make_font(14.5, QFont.Weight.Bold)
        sub_font = make_font(9.0, QFont.Weight.Normal)

        for idx, hit in enumerate(self._grid_hits):
            cell = hit.cell
            selected = cell.jalali == self._selected_jalali
            hov = self._hover_tag == f"cell:{idx}"

            if cell.is_today:
                today_grad = QLinearGradient(hit.rect.topLeft(), hit.rect.bottomRight())
                today_grad.setColorAt(0.0, pal.accent.lighter(108))
                today_grad.setColorAt(1.0, pal.accent)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(today_grad)
                painter.drawRoundedRect(hit.rect, 10.0, 10.0)
                if selected:
                    painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(hit.rect.adjusted(1.5, 1.5, -1.5, -1.5), 8.5, 8.5)
            else:
                if selected:
                    bg = pal.surface_card_hover
                    border = pal.accent
                elif cell.is_holiday and cell.is_current_month:
                    bg = pal.holiday_soft
                    border = QColor(0, 0, 0, 0)
                elif hov:
                    bg = pal.surface_card_hover
                    border = pal.surface_border
                else:
                    bg = pal.surface_card if cell.is_current_month else QColor(0, 0, 0, 0)
                    border = QColor(0, 0, 0, 0)

                painter.setPen(QPen(border, 1.6 if selected else 1.0))
                painter.setBrush(bg)
                painter.drawRoundedRect(hit.rect, 10.0, 10.0)

            alpha_dim = 255 if cell.is_current_month else 84
            if cell.is_today:
                fg = QColor("#FFFFFF")
                muted = QColor(255, 255, 255, 200)
            elif cell.is_holiday:
                fg = QColor(pal.holiday.red(), pal.holiday.green(), pal.holiday.blue(), alpha_dim)
                muted = QColor(
                    pal.text_muted.red(), pal.text_muted.green(), pal.text_muted.blue(), alpha_dim
                )
            else:
                fg = QColor(
                    pal.text_primary.red(),
                    pal.text_primary.green(),
                    pal.text_primary.blue(),
                    alpha_dim,
                )
                muted = QColor(
                    pal.text_muted.red(), pal.text_muted.green(), pal.text_muted.blue(), alpha_dim
                )

            if cell.occasions and (
                cell.is_current_month or any(o.is_holiday for o in cell.occasions)
            ):
                painter.setPen(Qt.PenStyle.NoPen)
                dot_c = (
                    QColor("#FFFFFF")
                    if cell.is_today
                    else (pal.holiday if any(o.is_holiday for o in cell.occasions) else pal.accent)
                )
                painter.setBrush(dot_c)
                painter.drawEllipse(QPointF(hit.rect.right() - 6.0, hit.rect.top() + 6.0), 2.0, 2.0)

            painter.setFont(j_font)
            painter.setPen(fg)
            painter.drawText(
                hit.rect.adjusted(0.0, 2.0, 0.0, -11.0),
                Qt.AlignmentFlag.AlignCenter,
                to_persian_digits(str(cell.jalali.day)),
            )

            painter.setFont(sub_font)
            painter.setPen(muted)
            painter.drawText(
                hit.rect.adjusted(4.0, 0.0, -4.0, -2.0),
                Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignBottom,
                str(cell.gregorian.day),
            )
            painter.drawText(
                hit.rect.adjusted(4.0, 0.0, -4.0, -2.0),
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignBottom,
                to_persian_digits(str(cell.hijri.day)),
            )

        sel = self._selected_cell(cal)
        detail_top = self._day_copy_rects[0].rect.top() - 30.0
        bento_top = detail_top - 6.0
        bento_r = QRectF(
            pad - 4.0, bento_top, w - 2.0 * (pad - 4.0), float(self._HEIGHT) - bento_top - 10.0
        )
        painter.setPen(QPen(pal.surface_border, 1.0))
        painter.setBrush(pal.surface_pill)
        painter.drawRoundedRect(bento_r, 12.0, 12.0)

        sel_g = dt.date(sel.gregorian.year, sel.gregorian.month, sel.gregorian.day)
        sel_title = (
            f"{persian_weekday_name(sel_g)}، {to_persian_digits(str(sel.jalali.day))} "
            f"{jalali_month_name(sel.jalali.month)} {to_persian_digits(str(sel.jalali.year))}"
        )
        painter.setFont(make_font(13.0, QFont.Weight.Bold))
        painter.setPen(pal.holiday if sel.is_holiday else pal.text_primary)
        draw_rtl_text(
            painter, QRectF(pad + 96.0, detail_top, w - 2.0 * pad - 96.0, 24.0), sel_title
        )

        src_text = (
            "time.ir"
            if cal.from_api
            else ("در حال دریافت..." if self._view_year in self._requested_years else "تقویم محلی")
        )
        dot_color = pal.success if cal.from_api else pal.text_muted
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot_color)
        painter.drawEllipse(QPointF(pad + 4.0, detail_top + 12.0), 2.8, 2.8)
        painter.setFont(make_font(10.0, QFont.Weight.Medium))
        painter.setPen(pal.text_muted)
        painter.drawText(
            QRectF(pad + 11.0, detail_top, 84.0, 24.0),
            Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignAbsolute
            | Qt.AlignmentFlag.AlignVCenter,
            src_text,
        )

        for idx, box in enumerate(self._day_copy_rects):
            hov = self._hover_tag == f"copy:{idx}"
            copied = self._copied_tag == f"copy:{idx}"
            painter.setPen(QPen(pal.accent if (hov or copied) else pal.surface_border, 1.0))
            painter.setBrush(pal.surface_card_hover if hov else pal.surface_card)
            painter.drawRoundedRect(box.rect, 8.0, 8.0)

            painter.setFont(make_font(10.0, QFont.Weight.Normal))
            painter.setPen(pal.success if copied else pal.text_muted)
            draw_rtl_text(
                painter,
                box.rect.adjusted(6.0, 3.0, -6.0, -20.0),
                "کپی شد ✓" if copied else f"{box.title} · {box.sub}",
                Qt.AlignmentFlag.AlignCenter,
            )
            painter.setFont(make_font(12.0, QFont.Weight.DemiBold))
            painter.setPen(pal.text_primary)
            painter.drawText(
                box.rect.adjusted(4.0, 17.0, -4.0, -2.0),
                Qt.AlignmentFlag.AlignCenter,
                box.value,
            )

        if self._occ_rects:
            opt = QTextOption(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignVCenter
            )
            opt.setWrapMode(QTextOption.WrapMode.WordWrap)
            opt.setTextDirection(Qt.LayoutDirection.RightToLeft)
            painter.setFont(make_font(11.5, QFont.Weight.Normal))
            for idx, (r_occ, occ) in enumerate(self._occ_rects):
                hov = self._hover_tag == f"occ:{idx}"
                if hov:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(pal.surface_card_hover)
                    painter.drawRoundedRect(r_occ, 6.0, 6.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.holiday if occ.is_holiday else pal.accent)
                painter.drawEllipse(QPointF(r_occ.right() - 6.0, r_occ.top() + 12.0), 2.3, 2.3)
                painter.setPen(
                    pal.holiday
                    if occ.is_holiday
                    else (pal.accent_text if hov else pal.text_secondary)
                )
                painter.drawText(r_occ.adjusted(4.0, 2.0, -14.0, -2.0), occ.text, opt)
        else:
            occ_y = self._day_copy_rects[0].rect.bottom() + 10.0
            painter.setFont(make_font(11.5, QFont.Weight.Normal))
            painter.setPen(pal.text_muted)
            draw_rtl_text(
                painter,
                QRectF(pad, occ_y, w - 2.0 * pad, 22.0),
                "مناسبتی برای این روز ثبت نشده است.",
            )

    def _paint_settings_tab(self, painter: QPainter) -> None:
        pal = self._palette
        w = float(self._WIDTH)
        pad = 18.0

        hero_r = QRectF(pad, 108.0, w - 2.0 * pad, 68.0)
        painter.setPen(QPen(pal.surface_border, 1.0))
        painter.setBrush(pal.surface_card)
        painter.drawRoundedRect(hero_r, 12.0, 12.0)

        draw_brand_crest(painter, QRectF(hero_r.right() - 56.0, hero_r.top() + 11.0, 46.0, 46.0))

        ver_r = QRectF(hero_r.left() + 12.0, hero_r.top() + 11.0, 72.0, 20.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pal.accent_soft)
        painter.drawRoundedRect(ver_r, 10.0, 10.0)
        painter.setFont(make_font(10.0, QFont.Weight.Bold))
        painter.setPen(pal.accent_text)
        painter.drawText(
            ver_r, Qt.AlignmentFlag.AlignCenter, f"نسخه {to_persian_digits(__version__)}"
        )

        gh_hov = self._hover_tag == "github"
        self._github_rect = QRectF(hero_r.left() + 12.0, hero_r.top() + 37.0, 130.0, 22.0)
        painter.setPen(QPen(pal.accent if gh_hov else pal.surface_border, 1.0))
        painter.setBrush(pal.accent_soft if gh_hov else pal.surface_pill)
        painter.drawRoundedRect(self._github_rect, 11.0, 11.0)
        painter.setFont(make_font(10.0, QFont.Weight.DemiBold))
        painter.setPen(pal.accent_text if gh_hov else pal.text_secondary)
        painter.drawText(self._github_rect, Qt.AlignmentFlag.AlignCenter, "GitHub · Arian13es")

        text_left = self._github_rect.right() + 8.0
        text_w = hero_r.right() - 64.0 - text_left
        painter.setFont(make_font(16.0, QFont.Weight.ExtraBold))
        painter.setPen(pal.text_primary)
        draw_rtl_text(
            painter,
            QRectF(text_left, hero_r.top() + 10.0, text_w, 24.0),
            "چندمه؟",
        )
        painter.setFont(make_font(10.5, QFont.Weight.Normal))
        painter.setPen(pal.text_muted)
        draw_rtl_text(
            painter,
            QRectF(text_left, hero_r.top() + 38.0, text_w, 20.0),
            "تقویم ویندوز ۱۱ · همگام با time.ir",
        )

        painter.setFont(make_font(12.0, QFont.Weight.DemiBold))
        painter.setPen(pal.text_secondary)
        draw_rtl_text(
            painter,
            QRectF(pad, 182.0, w - 2.0 * pad, 20.0),
            "تم ظاهری",
        )
        for idx, (rect, mode_val, lbl) in enumerate(self._theme_pills):
            active = self._settings.theme_mode == mode_val
            hov = self._hover_tag == f"theme:{idx}"
            painter.setPen(QPen(pal.accent if active else pal.surface_border, 1.0))
            painter.setBrush(
                pal.accent_soft if active else (pal.surface_card_hover if hov else pal.surface_card)
            )
            painter.drawRoundedRect(rect, 8.0, 8.0)
            painter.setFont(
                make_font(11.5, QFont.Weight.DemiBold if active else QFont.Weight.Normal)
            )
            painter.setPen(pal.accent_text if active else pal.text_primary)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, lbl)

        painter.setFont(make_font(12.0, QFont.Weight.DemiBold))
        painter.setPen(pal.text_secondary)
        draw_rtl_text(
            painter,
            QRectF(pad, 244.0, w - 2.0 * pad, 20.0),
            "پالت رنگی",
        )
        for idx, (rect, key, lbl) in enumerate(self._accent_pills):
            active = self._settings.accent_override == key
            hov = self._hover_tag == f"accent:{idx}"
            painter.setPen(QPen(pal.accent if active else pal.surface_border, 1.0))
            painter.setBrush(
                pal.accent_soft if active else (pal.surface_card_hover if hov else pal.surface_card)
            )
            painter.drawRoundedRect(rect, 8.0, 8.0)
            painter.setFont(
                make_font(11.5, QFont.Weight.DemiBold if active else QFont.Weight.Normal)
            )
            painter.setPen(pal.accent_text if active else pal.text_primary)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, lbl)

        for idx, (rect, _key, lbl, val) in enumerate(self._toggle_rows):
            hov = self._hover_tag == f"toggle:{idx}"
            painter.setPen(QPen(pal.accent if hov else pal.surface_border, 1.0))
            painter.setBrush(pal.surface_card_hover if hov else pal.surface_card)
            painter.drawRoundedRect(rect, 9.0, 9.0)

            painter.setFont(make_font(12.0, QFont.Weight.Medium))
            painter.setPen(pal.text_primary)
            draw_rtl_text(
                painter,
                rect.adjusted(54.0, 0.0, -12.0, 0.0),
                lbl,
            )

            sw = QRectF(rect.left() + 10.0, rect.center().y() - 9.0, 34.0, 18.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pal.accent if val else pal.surface_pill)
            painter.drawRoundedRect(sw, 9.0, 9.0)
            knob_x = sw.right() - 15.0 if val else sw.left() + 3.0
            painter.setBrush(QColor("#FFFFFF") if val else pal.text_muted)
            painter.drawEllipse(QRectF(knob_x, sw.top() + 3.0, 12.0, 12.0))

        sync_hov = self._hover_tag == "sync"
        painter.setPen(QPen(pal.accent, 1.0))
        painter.setBrush(
            pal.accent_soft
            if not sync_hov
            else QColor(pal.accent.red(), pal.accent.green(), pal.accent.blue(), 64)
        )
        painter.drawRoundedRect(self._sync_btn_rect, 9.0, 9.0)
        painter.setFont(make_font(12.5, QFont.Weight.DemiBold))
        painter.setPen(pal.accent_text)
        draw_rtl_text(
            painter,
            self._sync_btn_rect,
            "همگام‌سازی فوری با time.ir",
            Qt.AlignmentFlag.AlignCenter,
        )

    def _clear_copied(self) -> None:
        self._copied_tag = ""
        self.update()

    def _step_month(self, delta: int) -> None:
        m = self._view_month + delta
        y = self._view_year
        if m < 1:
            m = 12
            y -= 1
        elif m > 12:
            m = 1
            y += 1
        self._view_year = max(1250, min(1600, y))
        self._view_month = m
        self._selected_jalali = CalendarDate(self._view_year, self._view_month, 1)
        self._request_view_year_if_needed()
        self._recompute_hitboxes()
        self.update()

    def _jump_to_today(self) -> None:
        j_today = gregorian_to_jalali(dt.date.today())
        self._view_year = j_today.year
        self._view_month = j_today.month
        self._selected_jalali = j_today
        self._request_view_year_if_needed()
        self._recompute_hitboxes()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        tag = ""
        if self._close_rect.contains(pos):
            tag = "close"
        else:
            for i, r in enumerate(self._tab_rects):
                if r.contains(pos):
                    tag = f"tab:{i}"
                    break

        if not tag and self._active_tab == 0:
            if self._prev_month_rect.contains(pos):
                tag = "prev_m"
            elif self._next_month_rect.contains(pos):
                tag = "next_m"
            elif self._today_btn_rect.contains(pos):
                tag = "today_btn"
            else:
                for i, hit in enumerate(self._grid_hits):
                    if hit.rect.contains(pos):
                        tag = f"cell:{i}"
                        break
            if not tag:
                for i, box in enumerate(self._day_copy_rects):
                    if box.rect.contains(pos):
                        tag = f"copy:{i}"
                        break
            if not tag:
                for i, (r_occ, _) in enumerate(self._occ_rects):
                    if r_occ.contains(pos):
                        tag = f"occ:{i}"
                        break

        if not tag and self._active_tab == 2:
            if self._github_rect.contains(pos):
                tag = "github"
            for i, (r, _, _) in enumerate(self._theme_pills):
                if r.contains(pos):
                    tag = f"theme:{i}"
                    break
            if not tag:
                for i, (r, _, _) in enumerate(self._accent_pills):
                    if r.contains(pos):
                        tag = f"accent:{i}"
                        break
            if not tag:
                for i, (r, _, _, _) in enumerate(self._toggle_rows):
                    if r.contains(pos):
                        tag = f"toggle:{i}"
                        break
            if not tag and self._sync_btn_rect.contains(pos):
                tag = "sync"

        if tag != self._hover_tag:
            self._hover_tag = tag
            self.setCursor(
                QCursor(Qt.CursorShape.PointingHandCursor if tag else Qt.CursorShape.ArrowCursor)
            )
            self.update()

    def leaveEvent(self, _event: QEnterEvent) -> None:  # type: ignore[override]
        if self._hover_tag:
            self._hover_tag = ""
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()

        if self._close_rect.contains(pos):
            self.hide()
            return
        for i, r in enumerate(self._tab_rects):
            if r.contains(pos):
                self.set_tab(i)
                return

        if self._active_tab == 0:
            if self._prev_month_rect.contains(pos):
                self._step_month(-1)
                return
            if self._next_month_rect.contains(pos):
                self._step_month(1)
                return
            if self._today_btn_rect.contains(pos):
                self._jump_to_today()
                return
            for hit in self._grid_hits:
                if hit.rect.contains(pos):
                    self._selected_jalali = hit.cell.jalali
                    if not hit.cell.is_current_month:
                        self._view_year = hit.cell.jalali.year
                        self._view_month = hit.cell.jalali.month
                        self._request_view_year_if_needed()
                    self._recompute_hitboxes()
                    self.update()
                    return
            for i, box in enumerate(self._day_copy_rects):
                if box.rect.contains(pos):
                    cb = QApplication.clipboard()
                    if cb is not None:
                        cb.setText(box.value)
                    self._copied_tag = f"copy:{i}"
                    self._copied_timer.start(1400)
                    self.update()
                    return
            for r_occ, occ in self._occ_rects:
                if r_occ.contains(pos):
                    url = occ.url or f"https://www.google.com/search?q={quote_plus(occ.text)}"
                    webbrowser.open(url)
                    return

        if self._active_tab == 2:
            if self._github_rect.contains(pos):
                webbrowser.open("https://github.com/Arian13es")
                return
            for r, mode_val, _ in self._theme_pills:
                if r.contains(pos):
                    self._emit_settings(theme_mode=mode_val)
                    return
            for r, key, _ in self._accent_pills:
                if r.contains(pos):
                    self._emit_settings(accent_override=key)
                    return
            for r, key, _, cur_val in self._toggle_rows:
                if r.contains(pos):
                    if key == "hover":
                        self._emit_settings(enable_hover_popover=not cur_val)
                    elif key == "tray_day":
                        self._emit_settings(show_tray_day_icon=not cur_val)
                    elif key == "startup":
                        self.startup_toggled.emit(not cur_val)
                    return
            if self._sync_btn_rect.contains(pos):
                self.refresh_requested.emit()

    def _emit_settings(
        self,
        *,
        theme_mode: ThemeMode | None = None,
        accent_override: str | None = None,
        enable_hover_popover: bool | None = None,
        show_tray_day_icon: bool | None = None,
    ) -> None:
        updated = AppSettings(
            theme_mode=theme_mode if theme_mode is not None else self._settings.theme_mode,
            accent_override=(
                accent_override if accent_override is not None else self._settings.accent_override
            ),
            enable_hover_popover=(
                enable_hover_popover
                if enable_hover_popover is not None
                else self._settings.enable_hover_popover
            ),
            show_tray_day_icon=(
                show_tray_day_icon
                if show_tray_day_icon is not None
                else self._settings.show_tray_day_icon
            ),
        )
        self.settings_changed.emit(updated)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._active_tab == 0:
            dy = event.angleDelta().y()
            if dy > 0:
                self._step_month(-1)
            elif dy < 0:
                self._step_month(1)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        import time

        super().changeEvent(event)
        if (
            event.type() == QEvent.Type.ActivationChange
            and not self.isActiveWindow()
            and time.monotonic() >= self._ignore_deactivate_until
        ):
            self.hide()

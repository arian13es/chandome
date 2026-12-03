"""Minimal, serene frosted-glass Quick-Peek popover anchored above the taskbar clock."""

from __future__ import annotations

import webbrowser
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import quote_plus

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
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
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QTextOption,
)
from PySide6.QtWidgets import QApplication, QWidget

from chandome.core.calendar_math import to_persian_digits
from chandome.core.models import DaySnapshot, Occasion
from chandome.platform.win_backdrop import apply_acrylic_backdrop
from chandome.platform.win_taskbar import ClockPlacement
from chandome.ui.fonts import make_font
from chandome.ui.persian_art import (
    draw_rtl_text,
    draw_vector_chevron,
    paint_glass_shell,
    paint_shamseh_medallion,
)
from chandome.ui.theme import ThemePalette, build_palette

if TYPE_CHECKING:
    from PySide6.QtGui import QEnterEvent


@dataclass(slots=True)
class _DateRowHit:
    rect: QRectF
    label: str
    month_text: str
    digits_text: str
    copy_value: str


@dataclass(slots=True)
class _OccasionHit:
    rect: QRectF
    text_rect: QRectF
    occasion: Occasion
    bullet_y: float


class PopoverWindow(QWidget):
    """Non-activating Windows 11 minimal frosted-glass quick-peek popover."""

    open_calendar_requested = Signal()
    open_about_requested = Signal()

    _CARD_WIDTH = 344
    _RADIUS = 8.0

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)

        self._snapshot: DaySnapshot | None = None
        self._is_dark = True
        self._blur_enabled = True
        self._accent_override = "seasonal"
        self._palette: ThemePalette = build_palette(
            is_dark=True, season_key="autumn", is_holiday=False
        )

        self._hero_rect = QRectF()
        self._date_panel_rect = QRectF()
        self._date_rows: list[_DateRowHit] = []
        self._occasion_hits: list[_OccasionHit] = []
        self._calendar_btn_rect = QRectF()
        self._about_btn_rect = QRectF()
        self._more_events_rect = QRectF()
        self._has_more_events = False

        self._hover_zone: str = ""
        self._hover_index: int = -1
        self._copied_index: int = -1

        self._copied_timer = QTimer(self)
        self._copied_timer.setSingleShot(True)
        self._copied_timer.timeout.connect(self._clear_copied)

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._slide_anim = QPropertyAnimation(self, b"pos", self)
        self._hiding = False
        self._fade_anim.finished.connect(self._on_anim_finished)

        self._target_pos = QPoint(0, 0)
        self._last_backdrop_key: tuple[bool, bool] | None = None

    def configure_appearance(
        self,
        *,
        is_dark: bool,
        blur_enabled: bool,
        accent_override: str,
    ) -> None:
        self._is_dark = is_dark
        self._blur_enabled = blur_enabled
        self._accent_override = accent_override
        self._rebuild_palette()
        self._apply_backdrop_if_needed()
        self._recompute_layout()
        self.update()

    def set_snapshot(self, snapshot: DaySnapshot) -> None:
        if snapshot == self._snapshot:
            return
        self._snapshot = snapshot
        self._rebuild_palette()
        self._recompute_layout()
        self.update()

    def show_anchored(self, snapshot: DaySnapshot, placement: ClockPlacement) -> None:
        self.set_snapshot(snapshot)
        pos, _above = self._compute_anchor_position(placement)
        self._target_pos = pos
        self._fade_anim.stop()
        self._slide_anim.stop()

        settled = self.isVisible() and not self._hiding and self.windowOpacity() >= 0.99
        self._hiding = False
        if settled:
            self.move(pos)
            self._apply_backdrop_if_needed()
            self.raise_()
            return

        start_opacity = self.windowOpacity() if self.isVisible() else 0.0
        start_opacity = max(0.0, min(1.0, start_opacity))
        self.setWindowOpacity(start_opacity)
        if not self.isVisible():
            self.move(pos.x(), pos.y() + 8)
            self.show()
        self._apply_backdrop_if_needed()

        self._fade_anim.setDuration(175)
        self._fade_anim.setStartValue(start_opacity)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.start()

        self._slide_anim.setDuration(195)
        self._slide_anim.setStartValue(self.pos())
        self._slide_anim.setEndValue(pos)
        self._slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide_anim.start()

    def hide_animated(self) -> None:
        if not self.isVisible() or self._hiding:
            return
        self._hiding = True
        self._hover_zone = ""
        self._hover_index = -1
        self._fade_anim.stop()
        self._slide_anim.stop()

        self._fade_anim.setDuration(130)
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_anim.start()

        self._slide_anim.setDuration(130)
        self._slide_anim.setStartValue(self.pos())
        self._slide_anim.setEndValue(QPoint(self._target_pos.x(), self._target_pos.y() + 6))
        self._slide_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._slide_anim.start()

    def hide_immediately(self) -> None:
        self._hiding = False
        self._fade_anim.stop()
        self._slide_anim.stop()
        self._hover_zone = ""
        self._hover_index = -1
        self.hide()

    def refresh_anchor(self, placement: ClockPlacement) -> None:
        """Keep a settled popover glued to the clock when its content resizes."""
        if not self.isVisible() or self._hiding or self.windowOpacity() < 0.99:
            return
        pos, _above = self._compute_anchor_position(placement)
        self._target_pos = pos
        if self.pos() != pos:
            self.move(pos)

    def contains_screen_point(self, x: int, y: int, margin: int = 0) -> bool:
        if not self.isVisible():
            return False
        geo = self.frameGeometry()
        dpr = self.devicePixelRatioF()
        lx = round(x / dpr)
        ly = round(y / dpr)
        return geo.adjusted(-margin, -margin, margin, margin).contains(lx, ly)

    def _on_anim_finished(self) -> None:
        if self._hiding:
            self._hiding = False
            self.hide()

    def _clear_copied(self) -> None:
        self._copied_index = -1
        self.update()

    def _rebuild_palette(self) -> None:
        season = self._snapshot.season_key if self._snapshot else "autumn"
        holiday = self._snapshot.is_holiday if self._snapshot else False
        self._palette = build_palette(
            is_dark=self._is_dark,
            season_key=season,
            is_holiday=holiday,
            accent_override=self._accent_override,
            blur_enabled=self._blur_enabled,
        )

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

    def _compute_anchor_position(self, placement: ClockPlacement) -> tuple[QPoint, bool]:
        dpr = max(1.0, placement.dpi / 96.0)
        mon_l = round(placement.monitor_rect.left / dpr)
        mon_t = round(placement.monitor_rect.top / dpr)
        mon_r = round(placement.monitor_rect.right / dpr)
        mon_b = round(placement.monitor_rect.bottom / dpr)
        clk_l = round(placement.clock_rect.left / dpr)
        clk_t = round(placement.clock_rect.top / dpr)
        clk_r = round(placement.clock_rect.right / dpr)
        clk_b = round(placement.clock_rect.bottom / dpr)

        w = self.width()
        h = self.height()
        gap = 12
        clk_cx = (clk_l + clk_r) // 2

        above = True
        y = clk_t - gap - h
        if y < mon_t + 8:
            below_y = clk_b + gap
            if below_y + h <= mon_b - 8:
                y = below_y
                above = False
            else:
                y = max(mon_t + 8, y)

        x = max(mon_l + 10, min(clk_cx - w // 2, mon_r - w - 10))
        return QPoint(x, y), above

    def _recompute_layout(self) -> None:
        snap = self._snapshot
        w = self._CARD_WIDTH
        pad = 15.0
        content_w = w - 2.0 * pad

        self._date_rows.clear()
        self._occasion_hits.clear()
        self._has_more_events = False

        if snap is None:
            self.setFixedSize(w, 240)
            return

        y = pad
        self._hero_rect = QRectF(pad, y, content_w, 86.0)
        y += 86.0 + 10.0

        j_digits = to_persian_digits(snap.jalali.format_slash())
        g_digits = snap.gregorian.format_slash()
        h_digits = to_persian_digits(snap.hijri.format_slash()) if snap.hijri.is_valid() else "—"

        rows = [
            ("خورشیدی", snap.jalali_month_name, j_digits, j_digits),
            ("میلادی", snap.gregorian_month_name_fa, g_digits, snap.gregorian.format_iso()),
            ("قمری", snap.hijri_month_name or "—", h_digits, h_digits),
        ]
        row_h = 34.0
        panel_h = row_h * len(rows)
        self._date_panel_rect = QRectF(pad, y, content_w, panel_h)
        for label, month_txt, digits_txt, copy_val in rows:
            self._date_rows.append(
                _DateRowHit(
                    rect=QRectF(pad, y, content_w, row_h),
                    label=label,
                    month_text=month_txt,
                    digits_text=digits_txt,
                    copy_value=copy_val,
                )
            )
            y += row_h

        if not snap.from_api:
            y += 10.0
            y += 20.0

        if snap.occasions:
            y += 12.0
            occ_font = make_font(12.0, QFont.Weight.Normal)
            fm = QFontMetricsF(occ_font)
            text_w = content_w - 20.0
            max_shown = 2
            shown = snap.occasions[:max_shown]
            self._has_more_events = len(snap.occasions) > max_shown

            for occ in shown:
                bounds = fm.boundingRect(
                    QRectF(0.0, 0.0, text_w - 6.0, 400.0),
                    Qt.TextFlag.TextWordWrap,
                    occ.text,
                )
                occ_h = max(26.0, bounds.height() + 10.0)
                rect = QRectF(pad, y, content_w, occ_h)
                t_rect = QRectF(pad + 6.0, y + 3.0, text_w - 6.0, occ_h - 6.0)
                self._occasion_hits.append(
                    _OccasionHit(
                        rect=rect,
                        text_rect=t_rect,
                        occasion=occ,
                        bullet_y=y + 13.0,
                    )
                )
                y += occ_h + 4.0

            if self._has_more_events:
                self._more_events_rect = QRectF(pad, y, content_w, 20.0)
                y += 22.0
        else:
            y += 10.0

        y += 8.0
        footer_y = y
        self._calendar_btn_rect = QRectF(pad + content_w - 134.0, footer_y, 134.0, 30.0)
        self._about_btn_rect = QRectF(pad, footer_y, 62.0, 30.0)
        y += 30.0 + pad

        self.setFixedSize(w, round(y))

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        rect = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
        pal = self._palette
        paint_glass_shell(painter, rect, self._RADIUS, pal)

        snap = self._snapshot
        if snap is None:
            painter.end()
            return

        pad = 15.0
        content_w = float(self.width()) - 2.0 * pad

        hero_r = self._hero_rect
        hero_path = QPainterPath()
        hero_path.addRoundedRect(hero_r, 13.0, 13.0)
        hero_grad = QLinearGradient(hero_r.topLeft(), hero_r.bottomRight())
        accent_wash = QColor(pal.accent.red(), pal.accent.green(), pal.accent.blue(), 28)
        hero_grad.setColorAt(0.0, accent_wash if pal.is_dark else pal.surface_card)
        hero_grad.setColorAt(1.0, pal.surface_card)
        painter.fillPath(hero_path, hero_grad)

        painter.save()
        painter.setClipPath(hero_path)
        paint_shamseh_medallion(
            painter,
            QPointF(hero_r.left() + 48.0, hero_r.center().y()),
            48.0,
            pal,
            rotation_deg=15.0,
        )
        painter.restore()

        painter.setPen(QPen(pal.surface_border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(hero_r, 13.0, 13.0)

        tile_s = 64.0
        tile_r = QRectF(hero_r.left() + 11.0, hero_r.center().y() - tile_s / 2.0, tile_s, tile_s)
        tile_shadow = tile_r.translated(0.0, 2.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 52 if pal.is_dark else 24))
        painter.drawRoundedRect(tile_shadow, 13.0, 13.0)

        tile_path = QPainterPath()
        tile_path.addRoundedRect(tile_r, 13.0, 13.0)
        tile_bg = QColor("#1E293B") if pal.is_dark else QColor("#FFFFFF")
        painter.fillPath(tile_path, tile_bg)

        hdr_h = 20.0
        painter.save()
        painter.setClipPath(tile_path)
        band_c = pal.holiday if snap.is_holiday else pal.accent
        band_grad = QLinearGradient(tile_r.topLeft(), QPointF(tile_r.right(), tile_r.top() + hdr_h))
        band_grad.setColorAt(0.0, band_c.lighter(110))
        band_grad.setColorAt(1.0, band_c)
        painter.fillRect(QRectF(tile_r.left(), tile_r.top(), tile_s, hdr_h), band_grad)
        painter.restore()

        painter.setPen(QPen(pal.surface_border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(tile_r, 13.0, 13.0)

        painter.setFont(make_font(10.0, QFont.Weight.Bold))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            QRectF(tile_r.left(), tile_r.top(), tile_s, hdr_h),
            Qt.AlignmentFlag.AlignCenter,
            snap.jalali_month_name,
        )

        day_str = to_persian_digits(str(snap.jalali.day))
        hero_num_font = make_font(27.0 if len(day_str) <= 2 else 22.0, QFont.Weight.ExtraBold)
        painter.setFont(hero_num_font)
        painter.setPen(pal.holiday if snap.is_holiday else pal.text_primary)
        painter.drawText(
            QRectF(tile_r.left(), tile_r.top() + hdr_h, tile_s, tile_s - hdr_h),
            Qt.AlignmentFlag.AlignCenter,
            day_str,
        )

        text_left = tile_r.right() + 12.0
        text_right = hero_r.right() - 12.0
        text_w = text_right - text_left

        painter.setFont(make_font(20.0, QFont.Weight.ExtraBold))
        painter.setPen(pal.holiday if snap.is_holiday else pal.text_primary)
        draw_rtl_text(
            painter,
            QRectF(text_left, hero_r.top() + 10.0, text_w, 28.0),
            snap.weekday_name,
        )

        painter.setFont(make_font(12.5, QFont.Weight.Medium))
        painter.setPen(pal.text_secondary)
        sub_text = (
            f"{to_persian_digits(str(snap.jalali.day))} {snap.jalali_month_name} "
            f"{to_persian_digits(str(snap.jalali.year))}"
        )
        draw_rtl_text(
            painter,
            QRectF(text_left, hero_r.top() + 38.0, text_w, 19.0),
            sub_text,
        )

        badge_y = hero_r.top() + 59.0
        badge_font = make_font(10.0, QFont.Weight.DemiBold)
        fm_badge = QFontMetricsF(badge_font)
        painter.setFont(badge_font)
        if snap.is_holiday:
            pill_txt = "تعطیل رسمی" if any(o.is_holiday for o in snap.occasions) else "تعطیل · جمعه"
            pill_fg = pal.holiday
            pill_bg = pal.holiday_soft
        else:
            pill_txt = f"{snap.season_name_fa} · برج {snap.zodiac_name_fa}"
            pill_fg = pal.text_muted
            pill_fg_pill = pal.surface_pill
            pill_bg = pill_fg_pill

        p_w = min(text_w, fm_badge.horizontalAdvance(pill_txt) + 16.0)
        p_rect = QRectF(text_right - p_w, badge_y, p_w, 19.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pill_bg)
        painter.drawRoundedRect(p_rect, 9.5, 9.5)
        painter.setPen(pill_fg)
        draw_rtl_text(painter, p_rect, pill_txt, Qt.AlignmentFlag.AlignCenter)

        painter.setPen(QPen(pal.surface_border, 1.0))
        painter.setBrush(pal.surface_card)
        painter.drawRoundedRect(self._date_panel_rect, 12.0, 12.0)

        lbl_font = make_font(11.5, QFont.Weight.DemiBold)
        month_font = make_font(12.0, QFont.Weight.Normal)
        digits_font = make_font(13.0, QFont.Weight.DemiBold)
        copy_font = make_font(11.0, QFont.Weight.Bold)
        bar_colors = (
            pal.accent,
            QColor("#0284C7") if not pal.is_dark else QColor("#38BDF8"),
            QColor("#0D9488") if not pal.is_dark else QColor("#2DD4BF"),
        )

        for idx, row in enumerate(self._date_rows):
            hovered = self._hover_zone == "date" and self._hover_index == idx
            copied = self._copied_index == idx

            if idx > 0:
                painter.setPen(QPen(pal.divider, 1.0))
                painter.drawLine(
                    QPointF(row.rect.left() + 12.0, row.rect.top()),
                    QPointF(row.rect.right() - 12.0, row.rect.top()),
                )

            if hovered or copied:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.surface_card_hover)
                painter.drawRoundedRect(row.rect.adjusted(3.0, 3.0, -3.0, -3.0), 9.0, 9.0)

            bar_r = QRectF(row.rect.right() - 14.0, row.rect.top() + 9.0, 3.0, 16.0)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bar_colors[idx % len(bar_colors)])
            painter.drawRoundedRect(bar_r, 1.5, 1.5)

            lbl_r = QRectF(bar_r.left() - 62.0, row.rect.top(), 56.0, row.rect.height())
            painter.setFont(lbl_font)
            painter.setPen(pal.text_secondary)
            draw_rtl_text(painter, lbl_r, row.label)

            d_rect = QRectF(row.rect.left() + 12.0, row.rect.top(), 116.0, row.rect.height())
            if copied:
                painter.setFont(copy_font)
                painter.setPen(pal.success)
                draw_rtl_text(
                    painter,
                    d_rect,
                    "کپی شد ✓",
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                )
            else:
                painter.setFont(digits_font)
                painter.setPen(pal.text_primary)
                painter.drawText(
                    d_rect,
                    Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignAbsolute
                    | Qt.AlignmentFlag.AlignVCenter,
                    row.digits_text,
                )

            m_rect = QRectF(
                d_rect.right() + 8.0,
                row.rect.top(),
                lbl_r.left() - d_rect.right() - 14.0,
                row.rect.height(),
            )
            painter.setFont(month_font)
            painter.setPen(pal.text_muted)
            draw_rtl_text(painter, m_rect, row.month_text)

        cursor_y = self._date_panel_rect.bottom()

        if not snap.from_api:
            cursor_y += 8.0
            painter.setFont(make_font(10.5, QFont.Weight.Medium))
            painter.setPen(pal.accent_text)
            draw_rtl_text(
                painter,
                QRectF(pad, cursor_y, content_w, 18.0),
                "حالت آفلاین · بدون ارتباط با time.ir",
            )
            cursor_y += 20.0

        if self._occasion_hits:
            cursor_y += 10.0
            occ_font = make_font(12.0, QFont.Weight.Normal)
            painter.setFont(occ_font)
            opt = QTextOption(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignAbsolute
                | Qt.AlignmentFlag.AlignVCenter
            )
            opt.setWrapMode(QTextOption.WrapMode.WordWrap)
            opt.setTextDirection(Qt.LayoutDirection.RightToLeft)

            for idx, hit in enumerate(self._occasion_hits):
                hovered = self._hover_zone == "occasion" and self._hover_index == idx
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal.surface_card_hover if hovered else pal.surface_card)
                painter.drawRoundedRect(hit.rect, 9.0, 9.0)
                painter.setPen(QPen(pal.surface_border, 1.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(hit.rect, 9.0, 9.0)

                dot_color = pal.holiday if hit.occasion.is_holiday else pal.accent
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(dot_color)
                painter.drawEllipse(QPointF(hit.rect.right() - 9.0, hit.bullet_y), 2.5, 2.5)

                painter.setPen(
                    pal.holiday
                    if hit.occasion.is_holiday
                    else (pal.accent_text if hovered else pal.text_secondary)
                )
                painter.drawText(
                    hit.text_rect.adjusted(2.0, 0.0, -4.0, 0.0), hit.occasion.text, opt
                )

            if self._has_more_events:
                more_hov = self._hover_zone == "more"
                extra = len(snap.occasions) - len(self._occasion_hits)
                painter.setFont(make_font(11.0, QFont.Weight.Medium))
                painter.setPen(pal.accent_text if more_hov else pal.text_muted)
                draw_rtl_text(
                    painter,
                    self._more_events_rect,
                    f"+ {to_persian_digits(str(extra))} مناسبت دیگر در تقویم کامل",
                )

        cal_hov = self._hover_zone == "calendar"
        cta_grad = QLinearGradient(
            self._calendar_btn_rect.topLeft(), self._calendar_btn_rect.bottomRight()
        )
        base_cta = pal.accent.lighter(112) if cal_hov else pal.accent
        cta_grad.setColorAt(0.0, base_cta)
        cta_grad.setColorAt(1.0, pal.accent.darker(110))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(cta_grad)
        painter.drawRoundedRect(self._calendar_btn_rect, 9.0, 9.0)

        draw_vector_chevron(
            painter,
            QPointF(self._calendar_btn_rect.left() + 14.0, self._calendar_btn_rect.center().y()),
            4.0,
            QColor("#FFFFFF"),
            points_right=False,
        )
        painter.setFont(make_font(11.5, QFont.Weight.Bold))
        painter.setPen(QColor("#FFFFFF"))
        draw_rtl_text(
            painter,
            self._calendar_btn_rect.adjusted(18.0, 0.0, -6.0, 0.0),
            "تقویم و مبدل",
            Qt.AlignmentFlag.AlignCenter,
        )

        abt_hov = self._hover_zone == "about"
        painter.setPen(QPen(pal.surface_border, 1.0))
        painter.setBrush(pal.surface_card_hover if abt_hov else pal.surface_card)
        painter.drawRoundedRect(self._about_btn_rect, 9.0, 9.0)
        painter.setFont(make_font(11.0, QFont.Weight.Medium))
        painter.setPen(pal.text_primary if abt_hov else pal.text_secondary)
        painter.drawText(self._about_btn_rect, Qt.AlignmentFlag.AlignCenter, "تنظیمات")

        dot_x = self._about_btn_rect.right() + 10.0
        dot_y = self._about_btn_rect.center().y()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pal.success if snap.from_api else pal.text_muted)
        painter.drawEllipse(QPointF(dot_x, dot_y), 3.0, 3.0)
        painter.setFont(make_font(10.0, QFont.Weight.Normal))
        painter.setPen(pal.text_muted)
        painter.drawText(
            QRectF(dot_x + 7.0, self._about_btn_rect.top(), 80.0, self._about_btn_rect.height()),
            Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignAbsolute
            | Qt.AlignmentFlag.AlignVCenter,
            snap.source_label,
        )

        painter.end()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        zone = ""
        idx = -1

        for i, row in enumerate(self._date_rows):
            if row.rect.contains(pos):
                zone = "date"
                idx = i
                break

        if not zone:
            for i, occ in enumerate(self._occasion_hits):
                if occ.rect.contains(pos):
                    zone = "occasion"
                    idx = i
                    break

        if not zone and self._has_more_events and self._more_events_rect.contains(pos):
            zone = "more"
        elif not zone and self._calendar_btn_rect.contains(pos):
            zone = "calendar"
        elif not zone and self._about_btn_rect.contains(pos):
            zone = "about"

        if zone != self._hover_zone or idx != self._hover_index:
            self._hover_zone = zone
            self._hover_index = idx
            self.setCursor(
                QCursor(Qt.CursorShape.PointingHandCursor if zone else Qt.CursorShape.ArrowCursor)
            )
            self.update()

    def leaveEvent(self, _event: QEnterEvent) -> None:  # type: ignore[override]
        if self._hover_zone:
            self._hover_zone = ""
            self._hover_index = -1
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()

        for i, row in enumerate(self._date_rows):
            if row.rect.contains(pos):
                cb = QApplication.clipboard()
                if cb is not None:
                    cb.setText(row.copy_value)
                self._copied_index = i
                self._copied_timer.start(1400)
                self.update()
                return

        for occ in self._occasion_hits:
            if occ.rect.contains(pos):
                url = (
                    occ.occasion.url
                    if occ.occasion.url
                    else f"https://www.google.com/search?q={quote_plus(occ.occasion.text)}"
                )
                webbrowser.open(url)
                return

        if (self._has_more_events and self._more_events_rect.contains(pos)) or (
            self._calendar_btn_rect.contains(pos)
        ):
            self.hide_immediately()
            self.open_calendar_requested.emit()
            return

        if self._about_btn_rect.contains(pos):
            self.hide_immediately()
            self.open_about_requested.emit()

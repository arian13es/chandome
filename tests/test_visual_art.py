"""Tests for bundled Vazirmatn fonts, seasonal palettes, and procedural vector art."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from chandome.ui.fonts import ensure_fonts_loaded
from chandome.ui.persian_art import (
    build_shamseh_paths,
    generate_app_assets,
    paint_glass_shell,
    paint_shamseh_medallion,
    render_tray_day_icon,
)
from chandome.ui.theme import build_palette


class TestFontsAndPalettes:
    def test_bundled_vazirmatn_loads(self, qapp: QApplication) -> None:
        family = ensure_fonts_loaded()
        assert "Vazirmatn" in family

    def test_holiday_keeps_red_marker_but_respects_accent(self) -> None:
        dark_norm = build_palette(is_dark=True, season_key="autumn", is_holiday=False)
        dark_hol = build_palette(
            is_dark=True, season_key="autumn", is_holiday=True, accent_override="emerald"
        )
        light_norm = build_palette(is_dark=False, season_key="spring", is_holiday=False)

        assert dark_hol.accent == QColor("#34D399")
        assert dark_hol.holiday == QColor("#FB7185")
        assert (
            build_palette(is_dark=True, season_key="autumn", is_holiday=True).accent
            == dark_norm.accent
        )
        assert dark_norm.glass_top != light_norm.glass_top


class TestVectorArt:
    def test_shamseh_geometry_non_empty(self) -> None:
        star, petals, inner = build_shamseh_paths(QPointF(50.0, 50.0), 40.0, 28.0)
        assert not star.isEmpty()
        assert not petals.isEmpty()
        assert not inner.isEmpty()

    def test_render_tray_day_icon_and_shell(self, qapp: QApplication) -> None:
        icon = render_tray_day_icon(
            11, is_holiday=False, system_light_taskbar=False, accent_color=QColor("#FB923C")
        )
        assert not icon.isNull()
        assert not icon.pixmap(64, 64).isNull()

        pal = build_palette(is_dark=True, season_key="autumn", is_holiday=False)
        img = QImage(360, 240, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        painter = QPainter(img)
        paint_glass_shell(painter, QRectF(0, 0, 360, 240), 16.0, pal)
        paint_shamseh_medallion(painter, QPointF(60, 60), 38.0, pal)
        painter.end()
        assert img.pixelColor(60, 60).alpha() > 0

    def test_generate_app_ico_and_png(self, qapp: QApplication, tmp_path: Path) -> None:
        ico, png = generate_app_assets(tmp_path)
        assert ico.is_file() and ico.stat().st_size > 1000
        assert png.is_file() and png.stat().st_size > 1000

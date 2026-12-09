"""Tests for bundled Vazirmatn fonts, seasonal palettes, and procedural vector art."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from chandome.ui.fonts import ensure_fonts_loaded
from chandome.ui.persian_art import (
    build_shamseh_paths,
    draw_vector_sync_icon,
    generate_app_assets,
    paint_elevated_card,
    paint_glass_shell,
    paint_recessed_well,
    paint_shamseh_medallion,
    render_tray_day_icon,
)
from chandome.ui.theme import (
    accent_foreground,
    accent_swatch_color,
    accent_swatch_pair,
    build_palette,
    lerp_color,
    lerp_palette,
)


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

    def test_new_accents_and_palette_lerp(self) -> None:
        turq = build_palette(
            is_dark=True, season_key="autumn", is_holiday=False, accent_override="turquoise"
        )
        amet = build_palette(
            is_dark=True, season_key="autumn", is_holiday=False, accent_override="amethyst"
        )
        assert turq.accent == accent_swatch_color("turquoise", is_dark=True)
        assert amet.accent == accent_swatch_color("amethyst", is_dark=True)
        assert turq.accent != amet.accent

        mid_c = lerp_color(QColor(0, 0, 0, 0), QColor(100, 200, 50, 250), 0.5)
        assert (mid_c.red(), mid_c.green(), mid_c.blue(), mid_c.alpha()) == (50, 100, 25, 125)

        assert lerp_palette(turq, amet, 0.0).accent == turq.accent
        assert lerp_palette(turq, amet, 1.0).accent == amet.accent
        mid_pal = lerp_palette(turq, amet, 0.5)
        assert mid_pal.accent != turq.accent
        assert mid_pal.accent != amet.accent
        assert mid_pal.surface_well != turq.surface_well
        assert mid_pal.accent_secondary != amet.accent_secondary

    def test_layered_theme_tokens_and_swatch_pairs(self) -> None:
        turq_pair = accent_swatch_pair("turquoise", is_dark=True)
        assert turq_pair[0] != turq_pair[1]
        assert accent_foreground(QColor("#2DD4BF")) == QColor("#07111E")
        assert accent_foreground(QColor("#7C3AED")) == QColor("#FFFFFF")

        pal_dark = build_palette(
            is_dark=True, season_key="autumn", is_holiday=False, accent_override="amethyst"
        )
        pal_light = build_palette(
            is_dark=False, season_key="autumn", is_holiday=False, accent_override="amethyst"
        )
        assert pal_dark.surface_well.lightness() < pal_dark.glass_top.lightness()
        assert pal_dark.surface_border_top.alpha() > pal_dark.surface_border.alpha()
        assert pal_light.surface_card_top.lightness() >= pal_light.surface_well.lightness()

    def test_all_override_palettes_have_distinct_accents_and_atmospheres(self) -> None:
        keys = ("turquoise", "emerald", "amber", "sapphire", "amethyst")
        for is_dark in (True, False):
            pals = [
                build_palette(
                    is_dark=is_dark,
                    season_key="autumn",
                    is_holiday=False,
                    accent_override=key,
                )
                for key in keys
            ]
            accent_rgbs = {p.accent.rgb() for p in pals}
            glass_rgbs = {p.glass_top.rgb() for p in pals}
            assert len(accent_rgbs) == len(keys)
            assert len(glass_rgbs) == len(keys)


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
        paint_recessed_well(painter, QRectF(16, 16, 328, 36), 8.0, pal)
        paint_elevated_card(painter, QRectF(16, 64, 328, 120), 12.0, pal, hovered=True)
        paint_shamseh_medallion(painter, QPointF(60, 60), 38.0, pal)
        draw_vector_sync_icon(painter, QPointF(180, 180), 6.0, pal.accent_text)
        painter.end()
        assert img.pixelColor(60, 60).alpha() > 0

    def test_generate_app_ico_and_png(self, qapp: QApplication, tmp_path: Path) -> None:
        ico, png = generate_app_assets(tmp_path)
        assert ico.is_file() and ico.stat().st_size > 1000
        assert png.is_file() and png.stat().st_size > 1000

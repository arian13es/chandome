"""Adaptive Dark/Light and Seasonal Persian glassmorphism palette system."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor


@dataclass(frozen=True, slots=True)
class ThemePalette:
    """Complete semantic color tokens for rendering frosted-glass cards."""

    is_dark: bool
    is_holiday: bool
    season_key: str

    glass_top: QColor
    glass_bottom: QColor
    rim_top: QColor
    rim_bottom: QColor
    inner_sheen: QColor

    surface_card: QColor
    surface_card_hover: QColor
    surface_border: QColor
    surface_pill: QColor
    divider: QColor

    text_primary: QColor
    text_secondary: QColor
    text_muted: QColor

    accent: QColor
    accent_soft: QColor
    accent_glow: QColor
    accent_text: QColor
    holiday: QColor
    holiday_soft: QColor
    success: QColor

    art_stroke: QColor
    art_fill: QColor


_SEASON_ACCENTS_DARK: dict[str, tuple[str, str]] = {
    "spring": ("#34D399", "#059669"),
    "summer": ("#38BDF8", "#0284C7"),
    "autumn": ("#FB923C", "#EA580C"),
    "winter": ("#60A5FA", "#2563EB"),
}

_SEASON_ACCENTS_LIGHT: dict[str, tuple[str, str]] = {
    "spring": ("#059669", "#10B981"),
    "summer": ("#0284C7", "#0EA5E9"),
    "autumn": ("#EA580C", "#F97316"),
    "winter": ("#2563EB", "#3B82F6"),
}

_ACCENT_OVERRIDES_DARK: dict[str, tuple[str, str]] = {
    "emerald": ("#34D399", "#059669"),
    "amber": ("#FBBF24", "#D97706"),
    "sapphire": ("#60A5FA", "#3B82F6"),
}

_ACCENT_OVERRIDES_LIGHT: dict[str, tuple[str, str]] = {
    "emerald": ("#059669", "#10B981"),
    "amber": ("#D97706", "#F59E0B"),
    "sapphire": ("#2563EB", "#3B82F6"),
}


def _with_alpha(hex_color: str, alpha: int) -> QColor:
    c = QColor(hex_color)
    c.setAlpha(alpha)
    return c


def build_palette(
    *,
    is_dark: bool,
    season_key: str,
    is_holiday: bool,
    accent_override: str = "seasonal",
    blur_enabled: bool = True,
) -> ThemePalette:
    """Build cohesive high-contrast frosted glass tokens for current day & theme."""
    season = season_key if season_key in _SEASON_ACCENTS_DARK else "autumn"
    if is_dark:
        if accent_override in _ACCENT_OVERRIDES_DARK:
            primary_hex, glow_hex = _ACCENT_OVERRIDES_DARK[accent_override]
        else:
            primary_hex, glow_hex = _SEASON_ACCENTS_DARK[season]
    else:
        if accent_override in _ACCENT_OVERRIDES_LIGHT:
            primary_hex, glow_hex = _ACCENT_OVERRIDES_LIGHT[accent_override]
        else:
            primary_hex, glow_hex = _SEASON_ACCENTS_LIGHT[season]

    holiday_hex = "#FB7185" if is_dark else "#E11D48"
    if is_holiday:
        active_hex = holiday_hex
        active_glow_hex = "#F43F5E" if is_dark else "#E11D48"
    else:
        active_hex = primary_hex
        active_glow_hex = glow_hex

    top_alpha = 224 if blur_enabled else 248
    bot_alpha = 238 if blur_enabled else 253

    if is_dark:
        return ThemePalette(
            is_dark=True,
            is_holiday=is_holiday,
            season_key=season,
            glass_top=QColor(17, 22, 34, top_alpha),
            glass_bottom=QColor(11, 14, 23, bot_alpha),
            rim_top=QColor(255, 255, 255, 56),
            rim_bottom=QColor(255, 255, 255, 14),
            inner_sheen=QColor(255, 255, 255, 18),
            surface_card=QColor(255, 255, 255, 10),
            surface_card_hover=QColor(255, 255, 255, 20),
            surface_border=QColor(255, 255, 255, 18),
            surface_pill=QColor(255, 255, 255, 14),
            divider=QColor(255, 255, 255, 16),
            text_primary=QColor("#F8FAFC"),
            text_secondary=QColor("#CBD5E1"),
            text_muted=QColor("#94A3B8"),
            accent=QColor(active_hex),
            accent_soft=_with_alpha(active_hex, 34),
            accent_glow=_with_alpha(active_glow_hex, 72),
            accent_text=QColor(active_hex),
            holiday=QColor(holiday_hex),
            holiday_soft=_with_alpha(holiday_hex, 30),
            success=QColor("#34D399"),
            art_stroke=_with_alpha(active_hex, 32),
            art_fill=_with_alpha(active_hex, 12),
        )

    return ThemePalette(
        is_dark=False,
        is_holiday=is_holiday,
        season_key=season,
        glass_top=QColor(248, 250, 252, top_alpha),
        glass_bottom=QColor(238, 243, 249, bot_alpha),
        rim_top=QColor(255, 255, 255, 240),
        rim_bottom=QColor(148, 163, 184, 64),
        inner_sheen=QColor(255, 255, 255, 180),
        surface_card=QColor(255, 255, 255, 198),
        surface_card_hover=QColor(255, 255, 255, 244),
        surface_border=QColor(15, 23, 42, 20),
        surface_pill=QColor(15, 23, 42, 12),
        divider=QColor(15, 23, 42, 20),
        text_primary=QColor("#0F172A"),
        text_secondary=QColor("#334155"),
        text_muted=QColor("#64748B"),
        accent=QColor(active_hex),
        accent_soft=_with_alpha(active_hex, 24),
        accent_glow=_with_alpha(active_glow_hex, 44),
        accent_text=QColor(active_hex),
        holiday=QColor(holiday_hex),
        holiday_soft=_with_alpha(holiday_hex, 22),
        success=QColor("#059669"),
        art_stroke=_with_alpha(active_hex, 28),
        art_fill=_with_alpha(active_hex, 10),
    )

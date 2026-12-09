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
    surface_card_top: QColor
    surface_card_hover: QColor
    surface_well: QColor
    surface_border: QColor
    surface_border_top: QColor
    surface_pill: QColor
    divider: QColor

    text_primary: QColor
    text_secondary: QColor
    text_muted: QColor

    accent: QColor
    accent_secondary: QColor
    on_accent: QColor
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
    "turquoise": ("#22D3EE", "#0284C7"),
    "emerald": ("#34D399", "#047857"),
    "amber": ("#FACC15", "#D97706"),
    "sapphire": ("#60A5FA", "#3730A3"),
    "amethyst": ("#E879F9", "#A21CAF"),
}

_ACCENT_OVERRIDES_LIGHT: dict[str, tuple[str, str]] = {
    "turquoise": ("#06B6D4", "#0284C7"),
    "emerald": ("#059669", "#047857"),
    "amber": ("#EAB308", "#CA8A04"),
    "sapphire": ("#2563EB", "#1E40AF"),
    "amethyst": ("#D946EF", "#A21CAF"),
}

_RGB = tuple[int, int, int]

# Per-palette glass atmosphere: (glass_top, glass_bottom, card_base, well_base)
_ATMOSPHERE_DARK: dict[str, tuple[_RGB, _RGB, _RGB, _RGB]] = {
    "seasonal": ((16, 20, 32), (9, 12, 20), (26, 32, 48), (7, 10, 17)),
    "turquoise": ((7, 25, 36), (4, 13, 21), (13, 39, 54), (4, 14, 21)),
    "emerald": ((7, 27, 20), (4, 14, 11), (14, 42, 32), (4, 15, 11)),
    "amber": ((30, 21, 11), (16, 11, 6), (46, 33, 18), (17, 12, 6)),
    "sapphire": ((10, 17, 42), (6, 10, 25), (19, 30, 64), (6, 10, 26)),
    "amethyst": ((28, 11, 36), (15, 6, 21), (44, 20, 56), (15, 6, 21)),
}

_ATMOSPHERE_LIGHT: dict[str, tuple[_RGB, _RGB, _RGB, _RGB]] = {
    "seasonal": ((251, 252, 255), (237, 241, 249), (255, 255, 255), (225, 231, 242)),
    "turquoise": ((238, 252, 255), (212, 242, 249), (252, 255, 255), (204, 236, 244)),
    "emerald": ((240, 253, 246), (214, 245, 229), (253, 255, 254), (206, 238, 221)),
    "amber": ((255, 252, 240), (249, 237, 208), (255, 254, 249), (242, 228, 194)),
    "sapphire": ((241, 246, 255), (219, 230, 253), (253, 254, 255), (210, 223, 248)),
    "amethyst": ((253, 242, 255), (243, 219, 251), (255, 252, 255), (236, 208, 246)),
}


def accent_foreground(color: QColor) -> QColor:
    """Return high-contrast foreground (#07111E or #FFFFFF) for a given accent fill."""
    lum = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    return QColor("#07111E") if lum >= 152.0 else QColor("#FFFFFF")


def _tint_rgb(base: tuple[int, int, int], tint: QColor, ratio: float, alpha: int = 255) -> QColor:
    """Blend ratio (0..1) of tint RGB into base RGB tuple with fixed alpha."""
    clamped = 0.0 if ratio <= 0.0 else (1.0 if ratio >= 1.0 else ratio)
    inv = 1.0 - clamped
    return QColor(
        round(base[0] * inv + tint.red() * clamped),
        round(base[1] * inv + tint.green() * clamped),
        round(base[2] * inv + tint.blue() * clamped),
        alpha,
    )


def accent_swatch_pair(
    key: str, *, is_dark: bool, season_key: str = "autumn"
) -> tuple[QColor, QColor]:
    """Return representative (primary, secondary) swatch colors for an accent option key."""
    season = season_key if season_key in _SEASON_ACCENTS_DARK else "autumn"
    if is_dark:
        pair = (
            _ACCENT_OVERRIDES_DARK[key]
            if key in _ACCENT_OVERRIDES_DARK
            else _SEASON_ACCENTS_DARK[season]
        )
    else:
        pair = (
            _ACCENT_OVERRIDES_LIGHT[key]
            if key in _ACCENT_OVERRIDES_LIGHT
            else _SEASON_ACCENTS_LIGHT[season]
        )
    return QColor(pair[0]), QColor(pair[1])


def accent_swatch_color(key: str, *, is_dark: bool, season_key: str = "autumn") -> QColor:
    """Return representative swatch color for an accent option key."""
    return accent_swatch_pair(key, is_dark=is_dark, season_key=season_key)[0]


def lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    """Linearly interpolate RGBA channels between two QColors (t in [0, 1])."""
    clamped = 0.0 if t <= 0.0 else (1.0 if t >= 1.0 else t)
    inv = 1.0 - clamped
    return QColor(
        round(a.red() * inv + b.red() * clamped),
        round(a.green() * inv + b.green() * clamped),
        round(a.blue() * inv + b.blue() * clamped),
        round(a.alpha() * inv + b.alpha() * clamped),
    )


def lerp_palette(a: ThemePalette, b: ThemePalette, t: float) -> ThemePalette:
    """Smoothly interpolate all color tokens between two ThemePalettes."""
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    return ThemePalette(
        is_dark=b.is_dark if t >= 0.5 else a.is_dark,
        is_holiday=b.is_holiday,
        season_key=b.season_key,
        glass_top=lerp_color(a.glass_top, b.glass_top, t),
        glass_bottom=lerp_color(a.glass_bottom, b.glass_bottom, t),
        rim_top=lerp_color(a.rim_top, b.rim_top, t),
        rim_bottom=lerp_color(a.rim_bottom, b.rim_bottom, t),
        inner_sheen=lerp_color(a.inner_sheen, b.inner_sheen, t),
        surface_card=lerp_color(a.surface_card, b.surface_card, t),
        surface_card_top=lerp_color(a.surface_card_top, b.surface_card_top, t),
        surface_card_hover=lerp_color(a.surface_card_hover, b.surface_card_hover, t),
        surface_well=lerp_color(a.surface_well, b.surface_well, t),
        surface_border=lerp_color(a.surface_border, b.surface_border, t),
        surface_border_top=lerp_color(a.surface_border_top, b.surface_border_top, t),
        surface_pill=lerp_color(a.surface_pill, b.surface_pill, t),
        divider=lerp_color(a.divider, b.divider, t),
        text_primary=lerp_color(a.text_primary, b.text_primary, t),
        text_secondary=lerp_color(a.text_secondary, b.text_secondary, t),
        text_muted=lerp_color(a.text_muted, b.text_muted, t),
        accent=lerp_color(a.accent, b.accent, t),
        accent_secondary=lerp_color(a.accent_secondary, b.accent_secondary, t),
        on_accent=lerp_color(a.on_accent, b.on_accent, t),
        accent_soft=lerp_color(a.accent_soft, b.accent_soft, t),
        accent_glow=lerp_color(a.accent_glow, b.accent_glow, t),
        accent_text=lerp_color(a.accent_text, b.accent_text, t),
        holiday=lerp_color(a.holiday, b.holiday, t),
        holiday_soft=lerp_color(a.holiday_soft, b.holiday_soft, t),
        success=lerp_color(a.success, b.success, t),
        art_stroke=lerp_color(a.art_stroke, b.art_stroke, t),
        art_fill=lerp_color(a.art_fill, b.art_fill, t),
    )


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
    active_hex = primary_hex
    active_glow_hex = glow_hex
    act = QColor(active_hex)
    sec = QColor(active_glow_hex)

    top_alpha = 224 if blur_enabled else 248
    bot_alpha = 238 if blur_enabled else 253
    atm_key = accent_override if accent_override in _ATMOSPHERE_DARK else "seasonal"

    if is_dark:
        g_top, g_bot, c_base, w_base = _ATMOSPHERE_DARK[atm_key]
        c_top = (min(255, c_base[0] + 10), min(255, c_base[1] + 12), min(255, c_base[2] + 14))
        c_hov = (min(255, c_base[0] + 18), min(255, c_base[1] + 20), min(255, c_base[2] + 22))
        return ThemePalette(
            is_dark=True,
            is_holiday=is_holiday,
            season_key=season,
            glass_top=_tint_rgb(g_top, act, 0.06, top_alpha),
            glass_bottom=_tint_rgb(g_bot, sec, 0.05, bot_alpha),
            rim_top=_tint_rgb((255, 255, 255), act, 0.22, 82),
            rim_bottom=QColor(255, 255, 255, 18),
            inner_sheen=QColor(255, 255, 255, 30),
            surface_card=_tint_rgb(c_base, act, 0.05, 128),
            surface_card_top=_tint_rgb(c_top, act, 0.08, 148),
            surface_card_hover=_tint_rgb(c_hov, act, 0.14, 178),
            surface_well=_tint_rgb(w_base, act, 0.04, 165),
            surface_border=QColor(255, 255, 255, 22),
            surface_border_top=QColor(255, 255, 255, 48),
            surface_pill=_tint_rgb(c_top, act, 0.09, 148),
            divider=QColor(255, 255, 255, 18),
            text_primary=QColor("#F8FAFC"),
            text_secondary=QColor("#CBD5E1"),
            text_muted=QColor("#94A3B8"),
            accent=act,
            accent_secondary=sec,
            on_accent=accent_foreground(act),
            accent_soft=_with_alpha(active_hex, 44),
            accent_glow=_with_alpha(active_glow_hex, 112),
            accent_text=QColor(active_hex),
            holiday=QColor(holiday_hex),
            holiday_soft=_with_alpha(holiday_hex, 42),
            success=QColor("#34D399"),
            art_stroke=_with_alpha(active_hex, 38),
            art_fill=_with_alpha(active_hex, 16),
        )

    g_top, g_bot, c_base, w_base = _ATMOSPHERE_LIGHT[atm_key]
    light_on_accent = accent_foreground(act)
    light_accent_text = sec if light_on_accent == QColor("#07111E") else QColor(active_hex)
    return ThemePalette(
        is_dark=False,
        is_holiday=is_holiday,
        season_key=season,
        glass_top=_tint_rgb(g_top, act, 0.04, top_alpha),
        glass_bottom=_tint_rgb(g_bot, sec, 0.06, bot_alpha),
        rim_top=QColor(255, 255, 255, 250),
        rim_bottom=_tint_rgb((148, 163, 184), act, 0.24, 86),
        inner_sheen=QColor(255, 255, 255, 225),
        surface_card=_tint_rgb(c_base, act, 0.02, 224),
        surface_card_top=QColor(255, 255, 255, 248),
        surface_card_hover=QColor(255, 255, 255, 255),
        surface_well=_tint_rgb(w_base, act, 0.05, 192),
        surface_border=_tint_rgb((15, 23, 42), act, 0.22, 28),
        surface_border_top=QColor(255, 255, 255, 252),
        surface_pill=_tint_rgb(g_bot, act, 0.06, 215),
        divider=QColor(15, 23, 42, 20),
        text_primary=QColor("#0F172A"),
        text_secondary=QColor("#334155"),
        text_muted=QColor("#64748B"),
        accent=act,
        accent_secondary=sec,
        on_accent=light_on_accent,
        accent_soft=_with_alpha(active_hex, 30),
        accent_glow=_with_alpha(active_glow_hex, 70),
        accent_text=light_accent_text,
        holiday=QColor(holiday_hex),
        holiday_soft=_with_alpha(holiday_hex, 26),
        success=QColor("#059669"),
        art_stroke=_with_alpha(active_hex, 32),
        art_fill=_with_alpha(active_hex, 13),
    )

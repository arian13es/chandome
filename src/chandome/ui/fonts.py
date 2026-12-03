"""Resource locator and Vazirmatn typography helper for Chandome?."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

_FONT_FILES: tuple[str, ...] = (
    "Vazirmatn-Regular.ttf",
    "Vazirmatn-Medium.ttf",
    "Vazirmatn-SemiBold.ttf",
    "Vazirmatn-Bold.ttf",
    "Vazirmatn-ExtraBold.ttf",
)

_loaded_family: str | None = None


def resource_root() -> Path:
    """Resolve resources directory both in source checkout and PyInstaller bundle."""
    meipass = getattr(sys, "_MEIPASS", None)
    if isinstance(meipass, str) and meipass:
        candidate = Path(meipass) / "resources"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[3] / "resources"


def ensure_fonts_loaded() -> str:
    """Load bundled Vazirmatn TTF weights into Qt's font database once."""
    global _loaded_family
    if _loaded_family is not None:
        return _loaded_family

    fonts_dir = resource_root() / "fonts"
    detected_family = ""
    for fname in _FONT_FILES:
        fpath = fonts_dir / fname
        if fpath.is_file():
            font_id = QFontDatabase.addApplicationFont(str(fpath))
            if font_id >= 0 and not detected_family:
                families = QFontDatabase.applicationFontFamilies(font_id)
                if families:
                    detected_family = families[0]

    _loaded_family = detected_family or "Vazirmatn"
    return _loaded_family


def make_font(
    pixel_size: float,
    weight: QFont.Weight = QFont.Weight.Normal,
    *,
    fallback_family: str | None = None,
) -> QFont:
    """Create a crisp antialiased Vazirmatn font using logical DIP pixels (DPI-consistent)."""
    family = fallback_family or ensure_fonts_loaded()
    font = QFont(family)
    font.setPixelSize(max(8, round(pixel_size)))
    font.setWeight(weight)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font

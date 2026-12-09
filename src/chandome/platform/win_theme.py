"""Windows 11 theme / transparency detection and user settings persistence."""

from __future__ import annotations

import json
import os
import winreg
from dataclasses import asdict, dataclass
from typing import Literal

from chandome.data.cache_store import default_settings_path

ThemeMode = Literal["auto", "dark", "light"]


@dataclass(frozen=True, slots=True)
class WindowsThemeState:
    """Snapshot of Windows 11 Personalize registry flags."""

    apps_light: bool
    system_light: bool
    transparency_enabled: bool


@dataclass(frozen=True, slots=True)
class AppSettings:
    """Persisted user preferences for Chandome? (چندمه؟)."""

    theme_mode: ThemeMode = "auto"
    show_tray_day_icon: bool = True
    enable_hover_popover: bool = True
    accent_override: str = "seasonal"
    last_notified_version: str = ""


_PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def _read_hkcu_dword(subkey: str, value_name: str, default: int) -> int:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
            val, reg_type = winreg.QueryValueEx(key, value_name)
            if reg_type == winreg.REG_DWORD and isinstance(val, int):
                return val
    except OSError:
        pass
    return default


def read_windows_theme() -> WindowsThemeState:
    """Read Windows 11 light/dark mode and transparency settings."""
    apps_light = _read_hkcu_dword(_PERSONALIZE_KEY, "AppsUseLightTheme", 1) != 0
    system_light = _read_hkcu_dword(_PERSONALIZE_KEY, "SystemUsesLightTheme", 1) != 0
    transparency = _read_hkcu_dword(_PERSONALIZE_KEY, "EnableTransparency", 1) != 0
    return WindowsThemeState(
        apps_light=apps_light,
        system_light=system_light,
        transparency_enabled=transparency,
    )


def resolve_is_dark(settings: AppSettings, win_theme: WindowsThemeState | None = None) -> bool:
    """Resolve effective dark mode given user preference and Windows theme."""
    if settings.theme_mode == "dark":
        return True
    if settings.theme_mode == "light":
        return False
    state = win_theme or read_windows_theme()
    return not state.apps_light


def _read_bool(raw: dict[str, object], key: str, default: bool) -> bool:
    value = raw.get(key, default)
    return value if isinstance(value, bool) else default


def load_settings() -> AppSettings:
    """Load AppSettings from %LOCALAPPDATA%/Chandome/settings.json."""
    path = default_settings_path()
    if not path.is_file():
        return AppSettings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return AppSettings()
    if not isinstance(raw, dict):
        return AppSettings()

    mode_raw = raw.get("theme_mode", "auto")
    mode: ThemeMode = mode_raw if mode_raw in ("auto", "dark", "light") else "auto"
    accent = raw.get("accent_override", "seasonal")
    if accent not in ("seasonal", "turquoise", "emerald", "amber", "sapphire", "amethyst"):
        accent = "seasonal"
    last_notified = raw.get("last_notified_version", "")
    last_notified = last_notified.strip() if isinstance(last_notified, str) else ""

    return AppSettings(
        theme_mode=mode,
        show_tray_day_icon=_read_bool(raw, "show_tray_day_icon", True),
        enable_hover_popover=_read_bool(raw, "enable_hover_popover", True),
        accent_override=accent,
        last_notified_version=last_notified,
    )


def save_settings(settings: AppSettings) -> bool:
    """Save AppSettings atomically as JSON."""
    path = default_settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(asdict(settings), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(tmp, path)
        return True
    except OSError:
        return False

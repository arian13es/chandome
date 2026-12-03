"""Windows 11 DWM rounded corners, immersive dark mode, and Acrylic blur helpers."""

from __future__ import annotations

import ctypes
import ctypes.wintypes

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_BORDER_COLOR = 34
_DWMWA_SYSTEMBACKDROP_TYPE = 38

_DWMWCP_ROUND = 2
_DWMSBT_TRANSIENTWINDOW = 3
_DWMWA_COLOR_NONE = 0xFFFFFFFE

_WCA_ACCENT_POLICY = 19
_ACCENT_DISABLED = 0
_ACCENT_ENABLE_ACRYLICBLURBEHIND = 4


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


class _ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class _WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


def _abgr_from_argb(alpha: int, red: int, green: int, blue: int) -> int:
    return ((alpha & 0xFF) << 24) | ((blue & 0xFF) << 16) | ((green & 0xFF) << 8) | (red & 0xFF)


def apply_acrylic_backdrop(
    hwnd: int,
    *,
    is_dark: bool,
    enable_blur: bool = True,
    round_corners: bool = True,
) -> None:
    """Configure Windows 11 rounded corners, shadow, and non-activating Acrylic blur."""
    if hwnd <= 0:
        return

    try:
        dwmapi = ctypes.windll.dwmapi
        user32 = ctypes.windll.user32
    except AttributeError:
        return

    dark_val = ctypes.c_int(1 if is_dark else 0)
    dwmapi.DwmSetWindowAttribute(
        ctypes.wintypes.HWND(hwnd),
        _DWMWA_USE_IMMERSIVE_DARK_MODE,
        ctypes.byref(dark_val),
        ctypes.sizeof(dark_val),
    )

    if round_corners:
        corner_pref = ctypes.c_int(_DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            ctypes.wintypes.HWND(hwnd),
            _DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(corner_pref),
            ctypes.sizeof(corner_pref),
        )
        no_border = ctypes.c_uint32(_DWMWA_COLOR_NONE)
        dwmapi.DwmSetWindowAttribute(
            ctypes.wintypes.HWND(hwnd),
            _DWMWA_BORDER_COLOR,
            ctypes.byref(no_border),
            ctypes.sizeof(no_border),
        )

    margins = _MARGINS(-1, -1, -1, -1)
    dwmapi.DwmExtendFrameIntoClientArea(ctypes.wintypes.HWND(hwnd), ctypes.byref(margins))

    if enable_blur:
        set_wca = getattr(user32, "SetWindowCompositionAttribute", None)
        if set_wca is not None:
            tint = (
                _abgr_from_argb(18, 18, 22, 30) if is_dark else _abgr_from_argb(18, 248, 248, 252)
            )
            policy = _ACCENT_POLICY(_ACCENT_ENABLE_ACRYLICBLURBEHIND, 2, tint, 0)
            data = _WINDOWCOMPOSITIONATTRIBDATA(
                _WCA_ACCENT_POLICY,
                ctypes.cast(ctypes.byref(policy), ctypes.c_void_p),
                ctypes.sizeof(policy),
            )
            set_wca(ctypes.wintypes.HWND(hwnd), ctypes.byref(data))
            return

        backdrop = ctypes.c_int(_DWMSBT_TRANSIENTWINDOW)
        dwmapi.DwmSetWindowAttribute(
            ctypes.wintypes.HWND(hwnd),
            _DWMWA_SYSTEMBACKDROP_TYPE,
            ctypes.byref(backdrop),
            ctypes.sizeof(backdrop),
        )
    else:
        set_wca = getattr(user32, "SetWindowCompositionAttribute", None)
        if set_wca is not None:
            policy = _ACCENT_POLICY(_ACCENT_DISABLED, 0, 0, 0)
            data = _WINDOWCOMPOSITIONATTRIBDATA(
                _WCA_ACCENT_POLICY,
                ctypes.cast(ctypes.byref(policy), ctypes.c_void_p),
                ctypes.sizeof(policy),
            )
            set_wca(ctypes.wintypes.HWND(hwnd), ctypes.byref(data))

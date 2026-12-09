"""Multi-monitor Windows 11 taskbar clock locator (UIA + RTL-aware fallback)."""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes
import gc
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

_WNDENUMPROC = ctypes.WINFUNCTYPE(
    ctypes.wintypes.BOOL, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM
)

_TASKBAR_CLASSES = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")
_NATIVE_TOOLTIP_CLASSES = frozenset(
    {
        "tooltips_class32",
        "XamlExplorerHostIslandWindow",
        "Xaml_WindowedPopupClass",
        "Windows.UI.Core.CoreWindow",
        "Microsoft.UI.Content.DesktopChildSiteBridge",
        "Microsoft.UI.Content.PopupWindowSiteBridge",
        "PopupHost",
        "DirectUIHWND",
    }
)
_GWL_EXSTYLE = -20
_WS_EX_LAYOUTRTL = 0x00400000


@dataclass(frozen=True, slots=True)
class ScreenRect:
    """Integer screen-coordinate rectangle."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def center_x(self) -> int:
        return (self.left + self.right) // 2

    @property
    def center_y(self) -> int:
        return (self.top + self.bottom) // 2

    def contains(self, x: int, y: int, inflate: int = 0) -> bool:
        return (self.left - inflate) <= x <= (self.right + inflate) and (
            self.top - inflate
        ) <= y <= (self.bottom + inflate)


@dataclass(frozen=True, slots=True)
class ClockPlacement:
    """Resolved taskbar clock rectangle, monitor bounds, and DPI."""

    taskbar_hwnd: int
    clock_rect: ScreenRect
    monitor_rect: ScreenRect
    work_rect: ScreenRect
    dpi: int
    taskbar_visible: bool


def _is_plausible_clock_rect(candidate: ScreenRect, taskbar: ScreenRect) -> bool:
    if (
        candidate.width < 24
        or candidate.height < 20
        or candidate.width > 520
        or candidate.height > 160
    ):
        return False
    inter_l = max(candidate.left, taskbar.left)
    inter_t = max(candidate.top, taskbar.top)
    inter_r = min(candidate.right, taskbar.right)
    inter_b = min(candidate.bottom, taskbar.bottom)
    if inter_r <= inter_l or inter_b <= inter_t:
        return False
    cand_area = candidate.width * candidate.height
    vis_area = (inter_r - inter_l) * (inter_b - inter_t)
    return cand_area > 0 and vis_area * 2 >= cand_area


def _score_clock_candidate(
    name: str,
    automation_id: str,
    class_name: str,
    rect: ScreenRect,
    taskbar: ScreenRect,
    is_rtl: bool,
) -> int:
    """Rank UIA elements so the clock/date OmniButton wins reliably in LTR & RTL."""
    if not _is_plausible_clock_rect(rect, taskbar):
        return -10_000

    score = 0
    lower_id = automation_id.lower()
    lower_name = name.lower()
    lower_cls = class_name.lower()

    if "clock" in lower_id or "date" in lower_id or "time" in lower_id:
        score += 500
    if "clock" in lower_cls or "trayclock" in lower_cls:
        score += 350
    if "omnibutton" in lower_cls:
        score += 100
    if ":" in lower_name or any(ch.isdigit() for ch in lower_name):
        score += 250
    for bad in ("notification", "chevron", "overflow", "network", "volume", "battery", "copilot"):
        if bad in lower_id or bad in lower_name:
            score -= 400

    dist_edge = abs(rect.left - taskbar.left) if is_rtl else abs(taskbar.right - rect.right)
    if dist_edge < 140:
        score += 80
    return score


def _get_window_rect(hwnd: int) -> ScreenRect | None:
    rect = ctypes.wintypes.RECT()
    if ctypes.windll.user32.GetWindowRect(ctypes.wintypes.HWND(hwnd), ctypes.byref(rect)) == 0:
        return None
    return ScreenRect(rect.left, rect.top, rect.right, rect.bottom)


def _get_monitor_rects(hwnd: int) -> tuple[ScreenRect, ScreenRect] | None:
    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.wintypes.DWORD),
            ("rcMonitor", ctypes.wintypes.RECT),
            ("rcWork", ctypes.wintypes.RECT),
            ("dwFlags", ctypes.wintypes.DWORD),
        ]

    hmon = ctypes.windll.user32.MonitorFromWindow(ctypes.wintypes.HWND(hwnd), 2)
    if not hmon:
        return None
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(info)) == 0:
        return None
    mon = ScreenRect(
        info.rcMonitor.left, info.rcMonitor.top, info.rcMonitor.right, info.rcMonitor.bottom
    )
    wrk = ScreenRect(info.rcWork.left, info.rcWork.top, info.rcWork.right, info.rcWork.bottom)
    return mon, wrk


def _is_taskbar_mostly_visible(taskbar: ScreenRect, monitor: ScreenRect) -> bool:
    inter_l = max(taskbar.left, monitor.left)
    inter_t = max(taskbar.top, monitor.top)
    inter_r = min(taskbar.right, monitor.right)
    inter_b = min(taskbar.bottom, monitor.bottom)
    if inter_r <= inter_l or inter_b <= inter_t:
        return False
    tb_area = taskbar.width * taskbar.height
    vis_area = (inter_r - inter_l) * (inter_b - inter_t)
    return tb_area > 0 and vis_area * 2 >= tb_area


def _get_dpi_safe(hwnd: int) -> int:
    try:
        dpi = int(ctypes.windll.user32.GetDpiForWindow(ctypes.wintypes.HWND(hwnd)))
        return dpi if dpi > 0 else 96
    except AttributeError:
        return 96


def _is_rtl_window(hwnd: int) -> bool:
    ex_style = int(ctypes.windll.user32.GetWindowLongW(ctypes.wintypes.HWND(hwnd), _GWL_EXSTYLE))
    return bool(ex_style & _WS_EX_LAYOUTRTL)


def _geometric_clock_fallback(
    taskbar_hwnd: int,
    taskbar_rect: ScreenRect,
    dpi: int,
    is_rtl: bool,
) -> ScreenRect | None:
    user32 = ctypes.windll.user32
    notify = user32.FindWindowExW(ctypes.wintypes.HWND(taskbar_hwnd), None, "TrayNotifyWnd", None)
    base_rect = _get_window_rect(int(notify)) if notify else None
    if base_rect is None:
        base_rect = taskbar_rect

    strip = max(8, (14 * dpi) // 96)
    clock_w = max(58, (80 * dpi) // 96)
    if is_rtl:
        cand = ScreenRect(
            left=base_rect.left + strip,
            top=base_rect.top,
            right=base_rect.left + strip + clock_w,
            bottom=base_rect.bottom,
        )
    else:
        cand = ScreenRect(
            left=base_rect.right - strip - clock_w,
            top=base_rect.top,
            right=base_rect.right - strip,
            bottom=base_rect.bottom,
        )
    return cand if _is_plausible_clock_rect(cand, taskbar_rect) else None


def get_cursor_pos() -> tuple[int, int] | None:
    """Return current screen cursor position (x, y)."""
    pt = ctypes.wintypes.POINT()
    if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)) == 0:
        return None
    return int(pt.x), int(pt.y)


def any_mouse_button_down() -> bool:
    """Return True if left, right, or middle physical mouse button is currently pressed."""
    user32 = ctypes.windll.user32
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04))


def is_taskbar_under_clock(placement: ClockPlacement, own_hwnds: set[int]) -> bool:
    """Verify the clock area is not obscured by a full-screen window or Start menu."""
    user32 = ctypes.windll.user32
    pt = ctypes.wintypes.POINT(placement.clock_rect.center_x, placement.clock_rect.center_y)
    hit = int(user32.WindowFromPoint(pt))
    if not hit:
        return False
    if hit in own_hwnds:
        return True
    root = int(user32.GetAncestor(ctypes.wintypes.HWND(hit), 2))
    if root in own_hwnds or root == placement.taskbar_hwnd:
        return True

    buf = ctypes.create_unicode_buffer(64)
    return (
        user32.GetClassNameW(ctypes.wintypes.HWND(hit), buf, 64) > 0
        and buf.value in _NATIVE_TOOLTIP_CLASSES
    )


def suppress_native_clock_tooltip(placement: ClockPlacement, own_pid: int) -> bool:
    """Hide transient Windows clock tooltips near the taskbar clock (DPI-aware)."""
    user32 = ctypes.windll.user32
    scale = max(1.0, placement.dpi / 96.0)
    zone = ScreenRect(
        placement.clock_rect.left - round(260 * scale),
        placement.clock_rect.top - round(260 * scale),
        placement.clock_rect.right + round(120 * scale),
        placement.clock_rect.bottom + round(24 * scale),
    )
    max_w = round(620 * scale)
    max_h = round(260 * scale)
    clk = placement.clock_rect
    clk_area = max(1, clk.width * clk.height)
    suppressed = False

    tb_pid = ctypes.wintypes.DWORD()
    user32.GetWindowThreadProcessId(
        ctypes.wintypes.HWND(placement.taskbar_hwnd), ctypes.byref(tb_pid)
    )
    taskbar_pid = tb_pid.value

    def enum_proc(hwnd: int, _lparam: int) -> bool:
        nonlocal suppressed
        if user32.IsWindowVisible(hwnd) == 0:
            return True
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid:
            return True
        cls_buf = ctypes.create_unicode_buffer(96)
        if user32.GetClassNameW(hwnd, cls_buf, 96) == 0:
            return True
        cls_name = cls_buf.value
        if cls_name in _TASKBAR_CLASSES or cls_name in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return True
        is_tooltip_cls = cls_name in _NATIVE_TOOLTIP_CLASSES or cls_name.startswith(
            ("Xaml", "Windows.UI.", "Microsoft.UI.", "tooltips_class")
        )
        if not is_tooltip_cls and pid.value != taskbar_pid:
            return True

        rect = _get_window_rect(hwnd)
        if rect is None or rect.width <= 0 or rect.height <= 0:
            return True
        if rect.width > max_w or rect.height > max_h:
            return True

        ov_l = max(rect.left, clk.left)
        ov_t = max(rect.top, clk.top)
        ov_r = min(rect.right, clk.right)
        ov_b = min(rect.bottom, clk.bottom)
        if ov_r > ov_l and ov_b > ov_t and ((ov_r - ov_l) * (ov_b - ov_t) * 4) >= clk_area:
            return True

        if (
            rect.right > zone.left
            and rect.left < zone.right
            and rect.bottom > zone.top
            and rect.top < zone.bottom
        ):
            user32.SetWindowPos(
                ctypes.wintypes.HWND(hwnd),
                ctypes.wintypes.HWND(1),  # HWND_BOTTOM
                0,
                0,
                0,
                0,
                0x0001 | 0x0002 | 0x0010 | 0x0080 | 0x0200,
            )
            user32.ShowWindow(hwnd, 0)
            suppressed = True
        return True

    cb: Callable[[int, int], bool] = enum_proc
    user32.EnumWindows(_WNDENUMPROC(cb), 0)
    return suppressed


def ensure_window_topmost(hwnd: int) -> None:
    """Reassert HWND_TOPMOST without activating or resizing the window."""
    if hwnd <= 0:
        return
    ctypes.windll.user32.SetWindowPos(
        ctypes.wintypes.HWND(hwnd),
        ctypes.wintypes.HWND(-1),
        0,
        0,
        0,
        0,
        0x0001 | 0x0002 | 0x0010 | 0x0200,
    )


class TaskbarClockLocator:
    """Background UI Automation tracker for all Windows 11 taskbar clocks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._placements: list[ClockPlacement] = []

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        try:
            import comtypes
            import comtypes.client  # noqa: F401
        except Exception:
            pass
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="ChandomeClockLocator", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def placements(self) -> list[ClockPlacement]:
        with self._lock:
            return list(self._placements)

    @staticmethod
    def _collect_taskbars() -> list[int]:
        user32 = ctypes.windll.user32
        found: list[int] = []

        def enum_proc(hwnd: int, _lparam: int) -> bool:
            buf = ctypes.create_unicode_buffer(64)
            if user32.GetClassNameW(hwnd, buf, 64) > 0 and buf.value in _TASKBAR_CLASSES:
                found.append(int(hwnd))
            return True

        cb: Callable[[int, int], bool] = enum_proc
        user32.EnumWindows(_WNDENUMPROC(cb), 0)
        return found

    def _run(self) -> None:
        com_ok = False
        com_mod: Any = None
        try:
            try:
                import comtypes

                com_mod = comtypes
                com_mod.CoInitializeEx(com_mod.COINIT_MULTITHREADED)
                com_ok = True
            except Exception:
                com_ok = False

            self._run_poll_loop()
        finally:
            gc.collect()
            if com_ok and com_mod is not None:
                with contextlib.suppress(Exception):
                    com_mod.CoUninitialize()

    def _run_poll_loop(self) -> None:
        uia: Any = None
        clock_cond: Any = None
        try:
            try:
                import comtypes.client

                from chandome.data.cache_store import get_local_appdata_dir

                gen_dir = get_local_appdata_dir() / "Chandome" / "comtypes_gen"
                gen_dir.mkdir(parents=True, exist_ok=True)
                client_mod: Any = comtypes.client
                client_mod.gen_dir = str(gen_dir)

                uia_mod = client_mod.GetModule("UIAutomationCore.dll")
                uia = client_mod.CreateObject(
                    "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                    interface=uia_mod.IUIAutomation,
                )
                clock_cond = uia.CreatePropertyCondition(30012, "SystemTray.OmniButton")
            except Exception:
                uia = None
                clock_cond = None

            first_pass = True
            while not self._stop.is_set():
                taskbars = self._collect_taskbars()
                next_placements: list[ClockPlacement] = []

                for tb_hwnd in taskbars:
                    tb_rect = _get_window_rect(tb_hwnd)
                    mon_info = _get_monitor_rects(tb_hwnd)
                    if tb_rect is None or mon_info is None:
                        continue
                    mon_rect, work_rect = mon_info
                    dpi = _get_dpi_safe(tb_hwnd)
                    is_rtl = _is_rtl_window(tb_hwnd)

                    clock_rect: ScreenRect | None = None
                    if not first_pass and uia is not None and clock_cond is not None:
                        clock_rect = self._locate_via_uia(uia, clock_cond, tb_hwnd, tb_rect, is_rtl)
                    if clock_rect is None:
                        clock_rect = _geometric_clock_fallback(tb_hwnd, tb_rect, dpi, is_rtl)
                    if clock_rect is None:
                        continue

                    next_placements.append(
                        ClockPlacement(
                            taskbar_hwnd=tb_hwnd,
                            clock_rect=clock_rect,
                            monitor_rect=mon_rect,
                            work_rect=work_rect,
                            dpi=dpi,
                            taskbar_visible=_is_taskbar_mostly_visible(tb_rect, mon_rect),
                        )
                    )

                with self._lock:
                    self._placements = next_placements

                first_pass = False
                self._stop.wait(0.65)
        finally:
            clock_cond = None
            uia = None

    @staticmethod
    def _locate_via_uia(
        uia: Any,
        clock_cond: Any,
        tb_hwnd: int,
        tb_rect: ScreenRect,
        is_rtl: bool,
    ) -> ScreenRect | None:
        try:
            root = uia.ElementFromHandle(tb_hwnd)
            if not root:
                return None
            elements = root.FindAll(4, clock_cond)
            if not elements:
                return None

            best_score = -10_000
            best_rect: ScreenRect | None = None
            count = elements.Length
            for i in range(count):
                el = elements.GetElement(i)
                if not el:
                    continue
                rc = el.CurrentBoundingRectangle
                cand = ScreenRect(int(rc.left), int(rc.top), int(rc.right), int(rc.bottom))
                name = str(el.CurrentName or "")
                auto_id = str(el.CurrentAutomationId or "")
                cls_name = str(el.CurrentClassName or "")
                score = _score_clock_candidate(name, auto_id, cls_name, cand, tb_rect, is_rtl)
                if score > best_score:
                    best_score = score
                    best_rect = cand
            return best_rect if best_score > 0 else None
        except Exception:
            return None

"""Windows single-instance mutex and optional HKCU Run startup entry."""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes
import sys
import time
import winreg
from pathlib import Path

_MUTEX_NAME = "Local\\Chandome.SingleInstance.Mutex"
_ACTIVATION_EVENT_NAME = "Local\\Chandome.Activate.Event"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "Chandome"
_ERROR_ALREADY_EXISTS = 183
_WAIT_OBJECT_0 = 0
_EVENT_MODIFY_STATE = 0x0002

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.restype = ctypes.wintypes.HANDLE
_kernel32.CreateMutexW.argtypes = [
    ctypes.c_void_p,
    ctypes.wintypes.BOOL,
    ctypes.wintypes.LPCWSTR,
]
_kernel32.CreateEventW.restype = ctypes.wintypes.HANDLE
_kernel32.CreateEventW.argtypes = [
    ctypes.c_void_p,
    ctypes.wintypes.BOOL,
    ctypes.wintypes.BOOL,
    ctypes.wintypes.LPCWSTR,
]
_kernel32.OpenEventW.restype = ctypes.wintypes.HANDLE
_kernel32.OpenEventW.argtypes = [
    ctypes.wintypes.DWORD,
    ctypes.wintypes.BOOL,
    ctypes.wintypes.LPCWSTR,
]
_kernel32.SetEvent.restype = ctypes.wintypes.BOOL
_kernel32.SetEvent.argtypes = [ctypes.wintypes.HANDLE]
_kernel32.WaitForSingleObject.restype = ctypes.wintypes.DWORD
_kernel32.WaitForSingleObject.argtypes = [ctypes.wintypes.HANDLE, ctypes.wintypes.DWORD]
_kernel32.CloseHandle.restype = ctypes.wintypes.BOOL
_kernel32.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]


class SingleInstanceGuard:
    """Process-wide Windows named mutex guard."""

    def __init__(self, name: str = _MUTEX_NAME) -> None:
        self._name = name
        self._handle: int | None = None

    def acquire(self) -> bool:
        """Return True if this process owns the singleton mutex, False if already running."""
        handle = _kernel32.CreateMutexW(None, True, self._name)
        if not handle:
            return True
        if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            _kernel32.CloseHandle(handle)
            return False
        self._handle = int(handle)
        return True

    def release(self) -> None:
        """Release and close the mutex handle on clean shutdown."""
        if self._handle is not None:
            _kernel32.CloseHandle(self._handle)
            self._handle = None


class ActivationSignal:
    """Cross-process activation signal for the running single instance.

    The first instance owns a named auto-reset event and polls it from the Qt
    loop. A second launch (for example a double-click on Chandome.exe) sets the
    event, which makes the running app reveal its calendar window instead of
    exiting silently.
    """

    def __init__(self, name: str = _ACTIVATION_EVENT_NAME) -> None:
        self._name = name
        self._handle: int | None = None

    def create(self) -> bool:
        """Create the auto-reset event owned by the primary instance."""
        handle = _kernel32.CreateEventW(None, False, False, self._name)
        if not handle:
            return False
        self._handle = int(handle)
        return True

    def notify(self, timeout: float = 1.5) -> bool:
        """Signal the primary instance from a secondary process.

        Retries briefly because a second launch can happen in the short window
        after the primary instance grabs the mutex but before it has created
        the activation event.
        """
        deadline = time.monotonic() + max(0.0, timeout)
        handle = _kernel32.OpenEventW(_EVENT_MODIFY_STATE, False, self._name)
        while not handle and time.monotonic() < deadline:
            time.sleep(0.05)
            handle = _kernel32.OpenEventW(_EVENT_MODIFY_STATE, False, self._name)
        if not handle:
            return False
        try:
            return bool(_kernel32.SetEvent(handle))
        finally:
            _kernel32.CloseHandle(handle)

    def consume(self) -> bool:
        """Return True once if an activation request is pending."""
        if self._handle is None:
            return False
        return bool(_kernel32.WaitForSingleObject(self._handle, 0) == _WAIT_OBJECT_0)

    def close(self) -> None:
        """Close the event handle on clean shutdown."""
        if self._handle is not None:
            _kernel32.CloseHandle(self._handle)
            self._handle = None


def show_native_info_dialog(title: str, text: str) -> None:
    """Show a topmost native message box (fallback when the app cannot be reached)."""
    _MB_ICONINFORMATION = 0x00000040
    _MB_TOPMOST = 0x00040000
    with contextlib.suppress(OSError):
        ctypes.windll.user32.MessageBoxW(
            None,
            text,
            title,
            _MB_ICONINFORMATION | _MB_TOPMOST,
        )


def current_launch_command() -> str:
    """Build exact command string for launching Chandome at Windows logon."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --autostart'
    exe = Path(sys.executable).resolve()
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else exe
    return f'"{runner}" -m chandome --autostart'


def is_startup_enabled() -> bool:
    """Return True if HKCU Run contains our startup entry."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
            val, reg_type = winreg.QueryValueEx(key, _RUN_VALUE)
            if reg_type == winreg.REG_SZ and isinstance(val, str):
                return bool(val.strip())
    except OSError:
        pass
    return False


def set_startup_enabled(enabled: bool) -> bool:
    """Enable or disable HKCU Run startup entry cleanly without elevation."""
    try:
        if enabled:
            command = current_launch_command()
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ) as key:
                    existing, reg_type = winreg.QueryValueEx(key, _RUN_VALUE)
                if reg_type == winreg.REG_SZ and existing == command:
                    return True
            except OSError:
                pass
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            _RUN_KEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            if enabled:
                winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, command)
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(key, _RUN_VALUE)
        return True
    except OSError:
        return False

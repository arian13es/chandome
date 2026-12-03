"""Unit tests for Windows platform helpers (scoring, geometry, and theme resolution)."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest

from chandome.platform.win_startup import (
    ActivationSignal,
    SingleInstanceGuard,
    current_launch_command,
)
from chandome.platform.win_taskbar import ScreenRect, _score_clock_candidate
from chandome.platform.win_theme import (
    AppSettings,
    WindowsThemeState,
    load_settings,
    resolve_is_dark,
    save_settings,
)


class TestClockScoring:
    def test_ltr_clock_beats_notification_bell(self) -> None:
        tb = ScreenRect(0, 1032, 1920, 1080)
        clock = ScreenRect(1810, 1036, 1892, 1076)
        bell = ScreenRect(1894, 1036, 1918, 1076)
        quick = ScreenRect(1720, 1036, 1805, 1076)

        s_clock = _score_clock_candidate(
            "18:30 1405/09/11", "SystemTrayClock", "SystemTray.OmniButton", clock, tb, False
        )
        s_bell = _score_clock_candidate(
            "Notifications", "NotificationCenter", "SystemTray.OmniButton", bell, tb, False
        )
        s_quick = _score_clock_candidate(
            "Network Volume", "ControlCenterButton", "SystemTray.OmniButton", quick, tb, False
        )

        assert s_clock > s_bell
        assert s_clock > s_quick

    def test_rtl_clock_on_left_edge_wins(self) -> None:
        tb = ScreenRect(0, 1032, 1920, 1080)
        rtl_clock = ScreenRect(20, 1036, 110, 1076)
        quick = ScreenRect(120, 1036, 200, 1076)

        s_clock = _score_clock_candidate(
            "۱۸:۳۰ ۱۴۰۵/۰۹/۱۱", "ClockButton", "SystemTray.OmniButton", rtl_clock, tb, True
        )
        s_quick = _score_clock_candidate(
            "تنظیمات سریع", "ControlCenterButton", "SystemTray.OmniButton", quick, tb, True
        )

        assert s_clock > s_quick


class TestThemeResolution:
    def test_resolve_is_dark_auto_and_overrides(self) -> None:
        win_dark = WindowsThemeState(
            apps_light=False, system_light=False, transparency_enabled=True
        )
        win_light = WindowsThemeState(apps_light=True, system_light=True, transparency_enabled=True)

        assert resolve_is_dark(AppSettings(theme_mode="auto"), win_dark) is True
        assert resolve_is_dark(AppSettings(theme_mode="auto"), win_light) is False
        assert resolve_is_dark(AppSettings(theme_mode="dark"), win_light) is True
        assert resolve_is_dark(AppSettings(theme_mode="light"), win_dark) is False

    def test_default_settings_keep_hover_minimal(self) -> None:
        defaults = AppSettings()
        assert defaults.enable_hover_popover is True
        assert defaults.show_tray_day_icon is True
        assert defaults.last_notified_version == ""

    def test_settings_roundtrip_keeps_notified_version(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "settings.json"
        monkeypatch.setattr(
            "chandome.platform.win_theme.default_settings_path",
            lambda: path,
        )
        expected = AppSettings(
            theme_mode="dark",
            accent_override="sapphire",
            last_notified_version="1.2.3",
        )
        assert save_settings(expected)
        assert load_settings() == expected

    def test_settings_ignore_non_boolean_flags(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "settings.json"
        path.write_text(
            json.dumps({"show_tray_day_icon": "false", "enable_hover_popover": 0}),
            encoding="utf-8",
        )
        monkeypatch.setattr(
            "chandome.platform.win_theme.default_settings_path",
            lambda: path,
        )
        loaded = load_settings()
        assert loaded.show_tray_day_icon is True
        assert loaded.enable_hover_popover is True


class TestLaunchAndActivation:
    def test_autostart_command_carries_silent_flag(self) -> None:
        command = current_launch_command()
        assert command.endswith("--autostart")
        assert "chandome" in command.lower()

    def test_activation_signal_is_consumed_once(self) -> None:
        owner = ActivationSignal(f"Local\\Chandome.Test.{uuid4().hex}")
        assert owner.create()
        try:
            assert not owner.consume()
            assert owner.notify()
            assert owner.consume()
            assert not owner.consume()
        finally:
            owner.close()

    def test_activation_notify_without_owner_fails_fast(self) -> None:
        signal = ActivationSignal(f"Local\\Chandome.Test.{uuid4().hex}")
        assert not signal.notify(timeout=0.0)

    def test_single_instance_guard_rejects_second_owner(self) -> None:
        name = f"Local\\Chandome.Test.{uuid4().hex}"
        first = SingleInstanceGuard(name)
        second = SingleInstanceGuard(name)
        assert first.acquire()
        try:
            assert not second.acquire()
        finally:
            second.release()
            first.release()

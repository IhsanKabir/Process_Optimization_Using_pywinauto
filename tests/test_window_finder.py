import sys

import pytest

import smartpoint_automation as spa
from smartpoint_automation import SmartpointAutomation
from window_finder import TopWindow, list_top_level_windows, pick_window_by_title


def _never_self(_title):
    return False


def test_pick_returns_first_title_in_priority_order():
    windows = [
        TopWindow(1, "Travelport Smartpoint"),
        TopWindow(2, "Application Window 1"),
    ]

    result = pick_window_by_title(
        windows, ["Application Window 1", "Travelport Smartpoint"], _never_self
    )

    assert result == (TopWindow(2, "Application Window 1"), "Application Window 1")


def test_pick_matches_title_as_substring():
    windows = [TopWindow(7, "Travelport Smartpoint - Application Window 1")]

    result = pick_window_by_title(windows, ["Application Window 1"], _never_self)

    assert result is not None
    assert result[0].handle == 7


def test_pick_is_case_sensitive_so_code_editors_do_not_match():
    windows = [TopWindow(3, "smartpoint_automation.py - travelport-automation")]

    assert pick_window_by_title(windows, ["Smartpoint"], _never_self) is None


def test_pick_skips_own_windows():
    windows = [
        TopWindow(1, "TravelportAuto  v1.5.38 - Smartpoint"),
        TopWindow(2, "Travelport Smartpoint"),
    ]

    result = pick_window_by_title(
        windows, ["Smartpoint"], lambda t: t.startswith("TravelportAuto")
    )

    assert result is not None
    assert result[0].handle == 2


def test_pick_ignores_blank_titles_and_returns_none_without_match():
    windows = [TopWindow(1, "Excel")]

    assert pick_window_by_title(windows, ["", "  "], _never_self) is None
    assert pick_window_by_title(windows, ["Smartpoint"], _never_self) is None


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 only")
def test_list_top_level_windows_returns_titled_windows():
    windows = list_top_level_windows()

    assert all(isinstance(w.handle, int) and w.title for w in windows)


class _FakeCandidate:
    def __init__(self, title):
        self._title = title

    def exists(self):
        return bool(self._title)

    def window_text(self):
        return self._title


def test_connect_attaches_by_handle_without_ui_automation_scan(monkeypatch):
    connect_calls = []

    class FakeApp:
        def __init__(self, backend=None):
            self.backend = backend

        def connect(self, **kwargs):
            connect_calls.append(kwargs)
            return self

        def window(self, **kwargs):
            assert kwargs == {"handle": 99}
            return _FakeCandidate("Application Window 1")

    class ExplodingDesktop:
        def __init__(self, backend=None):
            raise AssertionError("UI Automation scan should not run")

    monkeypatch.setattr(spa, "_PWApp", FakeApp)
    monkeypatch.setattr(spa, "Desktop", ExplodingDesktop)
    monkeypatch.setattr(
        spa,
        "list_top_level_windows",
        lambda: [
            TopWindow(10, "TravelportAuto  v1.5.38"),
            TopWindow(99, "Application Window 1"),
        ],
    )

    automation = SmartpointAutomation()

    assert automation.connect() is True
    assert automation.connected is True
    assert automation.window_title == "Application Window 1"
    assert connect_calls == [{"handle": 99, "timeout": 0.5}]


def test_connect_falls_back_when_title_scan_fails(monkeypatch):
    def broken_scan():
        raise OSError("EnumWindows failed")

    class FakeApp:
        def __init__(self, backend=None):
            pass

        def connect(self, **kwargs):
            raise RuntimeError("not found")

    class EmptyDesktop:
        def __init__(self, backend=None):
            pass

        def window(self, **kwargs):
            return _FakeCandidate("")

        def windows(self):
            return []

    monkeypatch.setattr(spa, "list_top_level_windows", broken_scan)
    monkeypatch.setattr(spa, "_PWApp", FakeApp)
    monkeypatch.setattr(spa, "Desktop", EmptyDesktop)

    assert SmartpointAutomation().connect() is False

"""Find top-level windows by title with plain Win32 calls.

UI Automation asks every open window for its name, so one frozen program
can make that search take minutes. Here we read each window's stored title
with ``InternalGetWindowText``, which never sends a message to the window's
owner, so a frozen program cannot slow the search.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Callable, Iterable, NamedTuple, Optional

_TITLE_BUFFER_CHARS = 512


class TopWindow(NamedTuple):
    handle: int
    title: str


def list_top_level_windows() -> list[TopWindow]:
    """Return visible top-level windows that have a title, in z-order."""
    if sys.platform != "win32":
        return []

    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.InternalGetWindowText.argtypes = [
        wintypes.HWND,
        wintypes.LPWSTR,
        ctypes.c_int,
    ]
    user32.InternalGetWindowText.restype = ctypes.c_int
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL

    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL

    found: list[TopWindow] = []

    def _collect(hwnd, _lparam):
        if hwnd and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(_TITLE_BUFFER_CHARS)
            user32.InternalGetWindowText(hwnd, buf, _TITLE_BUFFER_CHARS)
            title = buf.value.strip()
            if title:
                found.append(TopWindow(int(hwnd), title))
        return True

    if not user32.EnumWindows(enum_proc_type(_collect), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return found


def pick_window_by_title(
    windows: Iterable[TopWindow],
    titles: Iterable[str],
    is_self: Callable[[str], bool],
) -> Optional[tuple[TopWindow, str]]:
    """Return the first window whose title contains one of *titles*.

    *titles* are tried in order, and each is matched as a case-sensitive
    substring (the same rule as the UI Automation ``title_re`` search it
    replaces). Windows for which *is_self* returns True are skipped.
    Returns ``(window, matched_title)`` or None.
    """
    candidates = [w for w in windows if not is_self(w.title)]
    for title in titles:
        if not title.strip():
            continue
        for window in candidates:
            if title in window.title:
                return window, title
    return None

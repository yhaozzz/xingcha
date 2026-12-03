"""System clipboard fallback for Windows.

Textual's ``copy_to_clipboard`` writes an OSC 52 escape sequence, which some
Windows terminals ignore. On Windows we also write CF_UNICODETEXT through the
Win32 clipboard API so copy is reliable regardless of the terminal.
"""

from __future__ import annotations

import ctypes
import os
import time


CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def copy_to_system_clipboard(text: str) -> bool:
    """Copy *text* to the Windows clipboard. Returns True on success."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_bool
        user32.EmptyClipboard.restype = ctypes.c_bool
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        user32.CloseClipboard.restype = ctypes.c_bool
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.restype = ctypes.c_bool

        data = text.encode("utf-16-le") + b"\x00\x00"
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            return False
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return False
        ctypes.memmove(pointer, data, len(data))
        kernel32.GlobalUnlock(handle)

        for _ in range(5):
            if user32.OpenClipboard(None):
                try:
                    user32.EmptyClipboard()
                    if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                        return False
                    handle = 0  # the clipboard now owns the block
                    return True
                finally:
                    user32.CloseClipboard()
            time.sleep(0.05)
        return False
    except Exception:
        return False

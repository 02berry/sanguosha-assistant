"""从 Windows 前台与 Z 顺序判断最后使用的模拟器。"""

import ctypes
from ctypes import wintypes as wt
import os
from pathlib import PureWindowsPath


class EmulatorFocus:
    def __init__(self):
        self.target = None
        self.last_window = None
        if os.name != "nt":
            self.user = None
            return
        self.user = ctypes.WinDLL("user32")
        self.kernel = ctypes.WinDLL("kernel32")
        self.user.GetForegroundWindow.restype = wt.HWND
        self.user.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
        self.user.IsWindowVisible.argtypes = self.user.IsIconic.argtypes = (wt.HWND,)
        self.kernel.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
        self.kernel.OpenProcess.restype = wt.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = (
            wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD),
        )
        self.kernel.CloseHandle.argtypes = (wt.HANDLE,)

    def emulator(self, window):
        if not window or not self.user.IsWindowVisible(window) or self.user.IsIconic(window):
            return None
        pid = wt.DWORD()
        self.user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if not (handle := self.kernel.OpenProcess(0x1000, False, pid.value)):
            return None
        try:
            size = wt.DWORD(512)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return None
            executable = PureWindowsPath(buffer.value).name.casefold()
            if executable == "dnplayer.exe":
                return "雷电"
            if executable in ("mumunxdevice.exe", "mumuplayer.exe", "nemuplayer.exe"):
                return "MuMu"
            return None
        finally:
            self.kernel.CloseHandle(handle)

    def update(self):
        if self.user and (window := self.user.GetForegroundWindow()) != self.last_window:
            self.last_window = window
            if self.emulator(window):
                self.target = window

    def preferred(self):
        if not self.user:
            return None
        self.update()
        if name := self.emulator(self.target):
            return name
        found = []
        callback_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

        @callback_type
        def first(window, _args):
            if name := self.emulator(window):
                found.append(name)
                return False
            return True

        self.user.EnumWindows.argtypes = (callback_type, wt.LPARAM)
        self.user.EnumWindows(first, 0)
        return found[0] if found else None

"""单实例保护：使用 Windows 命名互斥体和事件。

首个实例创建互斥体和事件；后续实例检测到互斥体后设置事件并退出。
首实例轮询事件，收到请求后恢复并激活已有的主窗口。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

ERROR_ALREADY_EXISTS = 183
WAIT_OBJECT_0 = 0
ASFW_ANY = 0xFFFFFFFF

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateEventW.argtypes = [
    wintypes.LPVOID,
    wintypes.BOOL,
    wintypes.BOOL,
    wintypes.LPCWSTR,
]
_kernel32.CreateEventW.restype = wintypes.HANDLE
_kernel32.CreateMutexW.argtypes = [
    wintypes.LPVOID,
    wintypes.BOOL,
    wintypes.LPCWSTR,
]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.SetEvent.argtypes = [wintypes.HANDLE]
_kernel32.SetEvent.restype = wintypes.BOOL
_kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
_kernel32.ResetEvent.restype = wintypes.BOOL
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
_user32.AllowSetForegroundWindow.restype = wintypes.BOOL


class SingleInstance:
    """同一 Windows 会话内只允许运行一个实例。"""

    _EVENT_NAME = "Local\\RealTimeTranslate.SingleInstance.Show"
    _MUTEX_NAME = "Local\\RealTimeTranslate.SingleInstance.Mutex"

    def __init__(self) -> None:
        self._event: int | None = None
        self._mutex: int | None = None

    def acquire(self) -> bool:
        """尝试成为唯一实例。

        返回 False 表示已有实例在运行；此时已设置事件请求其显示主窗口。
        Windows API 不可用时返回 True，避免阻止程序启动。
        """
        try:
            event = _kernel32.CreateEventW(
                None, True, False, self._EVENT_NAME
            )
            if not event:
                return True

            ctypes.set_last_error(0)
            mutex = _kernel32.CreateMutexW(
                None, False, self._MUTEX_NAME
            )
            if not mutex:
                _kernel32.CloseHandle(event)
                return True

            if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
                # 允许已有实例把窗口带到前台，然后唤醒它。
                try:
                    _user32.AllowSetForegroundWindow(ASFW_ANY)
                    _kernel32.SetEvent(event)
                except Exception:
                    pass
                try:
                    _kernel32.CloseHandle(mutex)
                    _kernel32.CloseHandle(event)
                except Exception:
                    pass
                return False

            self._event = event
            self._mutex = mutex
            return True
        except Exception:
            self.close()
            return True

    def take_show_request(self) -> bool:
        """取出“显示主窗口”请求；每次请求只消费一次。"""
        if not self._event:
            return False
        try:
            if _kernel32.WaitForSingleObject(self._event, 0) == WAIT_OBJECT_0:
                _kernel32.ResetEvent(self._event)
                return True
        except Exception:
            pass
        return False

    def close(self) -> None:
        """释放互斥体和事件句柄。"""
        if self._event:
            try:
                _kernel32.CloseHandle(self._event)
            except Exception:
                pass
            self._event = None
        if self._mutex:
            try:
                _kernel32.CloseHandle(self._mutex)
            except Exception:
                pass
            self._mutex = None

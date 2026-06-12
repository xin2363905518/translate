"""全局热键管理器，基于 Windows RegisterHotKey API + QAbstractNativeEventFilter。

零额外依赖，通过 ctypes 调用 user32.dll 注册系统级热键，最小化到托盘时仍生效。
"""

import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from PySide6.QtWidgets import QWidget

logger = logging.getLogger(__name__)

# ── Windows API 常量 ────────────────────────────────
WM_HOTKEY = 0x0312

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# 热键 ID
HK_SELECT_REGION = 1
HK_START_STOP = 2

# ── 按键名 → 虚拟键码映射 ────────────────────────────
# 字母 A-Z: VK 0x41-0x5A
_KEY_NAME_TO_VK: dict[str, int] = {}
for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    _KEY_NAME_TO_VK[ch] = 0x41 + i
    _KEY_NAME_TO_VK[ch.lower()] = 0x41 + i

# 数字 0-9: VK 0x30-0x39
for i, ch in enumerate("0123456789"):
    _KEY_NAME_TO_VK[ch] = 0x30 + i

# 功能键 F1-F12: VK 0x70-0x7B
for i in range(1, 13):
    _KEY_NAME_TO_VK[f"F{i}"] = 0x6F + i

# 其他常用键
_KEY_NAME_TO_VK.update({
    "Space": 0x20,
    "Tab": 0x09,
    "Enter": 0x0D,
    "Return": 0x0D,
    "Escape": 0x1B,
    "Esc": 0x1B,
    "Backspace": 0x08,
    "Delete": 0x2E,
    "Insert": 0x2D,
    "Home": 0x24,
    "End": 0x23,
    "PageUp": 0x21,
    "PageDown": 0x22,
    "Up": 0x26,
    "Down": 0x28,
    "Left": 0x25,
    "Right": 0x27,
    "PrintScreen": 0x2C,
    "Pause": 0x13,
    "CapsLock": 0x14,
    "NumLock": 0x90,
    "ScrollLock": 0x91,
    "Menu": 0x5D,
    "OemMinus": 0xBD,       # -
    "OemPlus": 0xBB,        # =
    "Oemcomma": 0xBC,       # ,
    "OemPeriod": 0xBE,      # .
    "OemQuestion": 0xBF,    # /
    "OemBackslash": 0xDC,   # \
    "OemOpenBrackets": 0xDB,  # [
    "OemCloseBrackets": 0xDD, # ]
    "OemSemicolon": 0xBA,   # ;
    "OemQuotes": 0xDE,      # '
    "Oemtilde": 0xC0,       # `
})

# ── 虚拟键码 → 按键名（反向映射，用于显示）─────────────
_VK_TO_KEY_NAME: dict[int, str] = {}
# 字母
for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    _VK_TO_KEY_NAME[0x41 + i] = ch
# 数字
for i, ch in enumerate("0123456789"):
    _VK_TO_KEY_NAME[0x30 + i] = ch
# 功能键
for i in range(1, 13):
    _VK_TO_KEY_NAME[0x6F + i] = f"F{i}"
# 其他
_VK_TO_KEY_NAME.update({
    0x20: "Space",
    0x09: "Tab",
    0x0D: "Enter",
    0x1B: "Esc",
    0x08: "Backspace",
    0x2E: "Delete",
    0x2D: "Insert",
    0x24: "Home",
    0x23: "End",
    0x21: "PageUp",
    0x22: "PageDown",
    0x26: "Up",
    0x28: "Down",
    0x25: "Left",
    0x27: "Right",
    0x2C: "PrintScreen",
    0x14: "CapsLock",
})

# ── 修饰键显示名 ────────────────────────────────────
_MOD_DISPLAY = {
    MOD_CONTROL: "Ctrl",
    MOD_ALT: "Alt",
    MOD_SHIFT: "Shift",
    MOD_WIN: "Win",
}
_MOD_ORDER = [MOD_CONTROL, MOD_ALT, MOD_SHIFT, MOD_WIN]


def parse_key_combo(combo: str) -> tuple[int, int]:
    """解析 "Ctrl+Shift+R" 格式的字符串为 (modifiers, vk)。"""
    if not combo or not combo.strip():
        return 0, 0

    parts = [p.strip() for p in combo.split("+")]
    modifiers = 0
    vk = 0

    modifier_map = {
        "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
        "alt": MOD_ALT,
        "shift": MOD_SHIFT,
        "win": MOD_WIN, "windows": MOD_WIN, "meta": MOD_WIN,
    }

    for part in parts:
        low = part.lower()
        if low in modifier_map:
            modifiers |= modifier_map[low]
        else:
            key_name = part.strip()
            # 规范化大小写：单字母大写
            vk = _KEY_NAME_TO_VK.get(key_name, 0)
            if vk == 0:
                # 尝试按大写匹配
                vk = _KEY_NAME_TO_VK.get(key_name.upper(), 0)
            if vk == 0:
                logger.warning("无法识别的按键名: %r", key_name)

    return modifiers, vk


def format_key_combo(modifiers: int, vk: int) -> str:
    """将 (modifiers, vk) 格式化为 "Ctrl+Shift+R" 字符串。"""
    parts = []
    for mod in _MOD_ORDER:
        if modifiers & mod:
            parts.append(_MOD_DISPLAY.get(mod, f"Mod({mod})"))
    key_name = _VK_TO_KEY_NAME.get(vk, f"VK({vk})" if vk else "")
    if key_name:
        parts.append(key_name)
    return "+".join(parts) if parts else ""


class HotkeyManager(QAbstractNativeEventFilter, QObject):
    """全局热键管理器。

    使用 Windows RegisterHotKey/UnregisterHotKey API，
    通过 QAbstractNativeEventFilter 捕获 WM_HOTKEY 消息。
    """

    select_region_triggered = Signal()
    start_stop_triggered = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        QAbstractNativeEventFilter.__init__(self)  # 双继承必须显式初始化，否则 installNativeEventFilter 静默失败
        QObject.__init__(self, parent)
        self._hwnd: int = 0
        self._registered: dict[int, tuple[int, int]] = {}  # id → (modifiers, vk)
        self._enabled = True
        self._pending_select_key: str = ""
        self._pending_start_stop_key: str = ""

    def init(self, widget: QWidget, select_key: str, start_stop_key: str, enabled: bool) -> None:
        """初始化：获取窗口句柄，安装事件过滤器，注册热键。"""
        if widget.winId() == 0:
            widget.create()  # 确保原生窗口已创建
        self._hwnd = int(widget.winId())
        from PySide6.QtWidgets import QApplication
        qapp = QApplication.instance()
        if qapp:
            qapp.installNativeEventFilter(self)
        self._enabled = enabled
        self._pending_select_key = select_key
        self._pending_start_stop_key = start_stop_key
        if enabled:
            self._do_register_all()

    def set_enabled(self, enabled: bool) -> None:
        """启用/禁用全局热键。"""
        if enabled == self._enabled:
            return
        self._enabled = enabled
        if enabled:
            self._do_register_all()
        else:
            self.unregister_all()

    def update_hotkeys(self, select_key: str, start_stop_key: str) -> None:
        """更新两个热键的组合。先全部注销，再按 enabled 状态重新注册。"""
        self.unregister_all()
        self._pending_select_key = select_key
        self._pending_start_stop_key = start_stop_key
        if self._enabled:
            self._do_register_all()

    def _do_register_all(self) -> None:
        """注册所有已配置的热键。"""
        if not self._enabled:
            return
        self._register_one(HK_SELECT_REGION, self._pending_select_key)
        self._register_one(HK_START_STOP, self._pending_start_stop_key)

    def _register_one(self, hotkey_id: int, combo: str) -> None:
        """注册单个热键。如果 combo 为空或无效则跳过。"""
        if not combo or not combo.strip():
            return
        modifiers, vk = parse_key_combo(combo)
        if vk == 0:
            logger.warning("快捷键组合无效，跳过注册: %r (id=%d)", combo, hotkey_id)
            return

        # 先注销同 ID 的旧热键
        if hotkey_id in self._registered:
            self._unregister_one(hotkey_id)

        result = ctypes.windll.user32.RegisterHotKey(
            wintypes.HWND(self._hwnd),
            hotkey_id,
            modifiers | MOD_NOREPEAT,
            vk,
        )
        if result:
            self._registered[hotkey_id] = (modifiers, vk)
            logger.debug("热键已注册: id=%d, %s", hotkey_id, format_key_combo(modifiers, vk))
        else:
            err = ctypes.get_last_error()
            if err == 0:
                # Windows 怪癖：快速注销/重注时可能返回 0 但 error=0，热键实际已生效
                logger.debug("热键已注册: id=%d, %s (error=0)", hotkey_id, format_key_combo(modifiers, vk))
            else:
                logger.warning(
                    "注册热键失败: %s (id=%d, error=%d)，可能被其他程序占用",
                    format_key_combo(modifiers, vk), hotkey_id, err,
                )

    def _unregister_one(self, hotkey_id: int) -> None:
        """注销单个热键。"""
        if hotkey_id not in self._registered:
            return
        ctypes.windll.user32.UnregisterHotKey(
            wintypes.HWND(self._hwnd), hotkey_id
        )
        del self._registered[hotkey_id]

    def unregister_all(self) -> None:
        """注销所有已注册的热键。"""
        for hid in list(self._registered.keys()):
            self._unregister_one(hid)

    def suspend(self) -> None:
        """录制快捷键时临时暂停所有热键，防止 WM_HOTKEY 触发功能。"""
        self.unregister_all()

    def resume(self) -> None:
        """录制结束后恢复热键注册。"""
        if self._enabled:
            self._do_register_all()

    def cleanup(self) -> None:
        """清理：注销热键，移除事件过滤器。"""
        self.unregister_all()
        QApplication_instance = None
        try:
            from PySide6.QtWidgets import QApplication
            QApplication_instance = QApplication.instance()
        except Exception:
            pass
        if QApplication_instance:
            QApplication_instance.removeNativeEventFilter(self)

    # ─── QAbstractNativeEventFilter ────────────────────

    def nativeEventFilter(self, event_type: bytes, message: int) -> tuple[bool, int]:
        """捕获 WM_HOTKEY 消息并发射对应信号。

        Qt6 将 Windows MSG 分两类投递，WM_HOTKEY 走 dispatcher。
        注意: message 可能是 sip.voidptr，用 int() 转换后通过 ctypes 解析 MSG。
        """
        if message is None:
            return False, 0
        et = bytes(event_type)
        if et not in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            return False, 0

        msg = ctypes.cast(
            ctypes.c_void_p(int(message)),
            ctypes.POINTER(ctypes.c_ulong * 8),
        ).contents
        is_x64 = ctypes.sizeof(ctypes.c_void_p) == 8
        if is_x64:
            msg_id, wparam = msg[2], msg[4]
        else:
            msg_id, wparam = msg[1], msg[2]

        if msg_id == WM_HOTKEY:
            if wparam == HK_SELECT_REGION:
                logger.debug("热键触发: 选择区域")
                self.select_region_triggered.emit()
                return True, 0
            elif wparam == HK_START_STOP:
                logger.debug("热键触发: 开始/停止翻译")
                self.start_stop_triggered.emit()
                return True, 0
        return False, 0

import os as _os
import sys

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from utils.constants import CHANNEL_DISPLAY_NAMES, PLUGINS_DIR, resource_path
from ui.region_selector import RegionSelector
from ui.spinner_widget import SpinnerWidget
from utils.settings_manager import SettingsManager
from translators.translator import (
    channel_has_credentials,
    create_translator,
    get_plugin_channels,
    is_plugin_channel,
)

CORNER_RADIUS = 8
SHADOW = 4
SHADOW_PRESET = 3
GEAR_STYLE = 5  # 1~5 切换不同齿轮样式

# 配色
COLOR_BG = "#ffffff"
COLOR_TITLE_TEXT = "#555555"
COLOR_BODY_TEXT = "#333333"
COLOR_CLOSE_HOVER = "#e74c3c"
COLOR_ACCENT = "#3498db"
COLOR_BTN_BORDER = "#999999"

MAIN_W, MAIN_H = 300, 220
SETTINGS_W, SETTINGS_H = 380, 300


class _ContentWidget(QWidget):
    """内容容器：WA_TranslucentBackground + 自绘白底圆角，抗锯齿，子 widget 背景透明。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # 白色填充
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(COLOR_BG))
        fill_path = QPainterPath()
        fill_path.addRoundedRect(QRectF(self.rect()), CORNER_RADIUS, CORNER_RADIUS)
        painter.drawPath(fill_path)
        # 黑色边框
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#000000"), 0.5))
        border_path = QPainterPath()
        border_path.addRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
            CORNER_RADIUS, CORNER_RADIUS,
        )
        painter.drawPath(border_path)


class _KeyCaptureWidget(QPushButton):
    """快捷键捕获控件：点击后捕获下一次按键组合。

    信号:
        capture_state_changed(bool): True=开始录制, False=录制结束
    """

    capture_state_changed = Signal(bool)

    def __init__(self, key_combo: str = "", parent: QWidget | None = None) -> None:
        super().__init__(key_combo if key_combo else "（未设置）", parent)
        self._key_combo = key_combo
        self._previous_key_combo = key_combo
        self._capturing = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(30)
        self.clicked.connect(self._on_click)
        self._update_style()

    def _update_style(self) -> None:
        text = "按下快捷键..." if self._capturing else (self._key_combo if self._key_combo else "（未设置）")
        self.setText(text)
        if self._capturing:
            self.setStyleSheet(f"""
                QPushButton {{
                    background: #fff3cd; border: 2px solid #ffc107; border-radius: 4px;
                    color: #856404; font-size: 12px; padding: 4px 12px;
                }}
            """)
        else:
            self.setStyleSheet(f"""
                QPushButton {{
                    background: white; border: 1px solid {COLOR_BTN_BORDER}; border-radius: 4px;
                    color: {COLOR_BODY_TEXT}; font-size: 12px; padding: 4px 12px;
                }}
                QPushButton:hover {{ background: #f0f7ff; border-color: {COLOR_ACCENT}; }}
                QPushButton:disabled {{ background: #f5f5f5; color: #cccccc; border-color: #e8e8e8; }}
            """)

    def _on_click(self) -> None:
        if not self._capturing:
            self._previous_key_combo = self._key_combo
            self._capturing = True
            self._update_style()
            self.grabKeyboard()
            self.setFocus()
            self.capture_state_changed.emit(True)

    def keyPressEvent(self, event) -> None:
        if not self._capturing:
            super().keyPressEvent(event)
            return

        key = event.key()
        modifiers = event.modifiers()

        # Escape 取消捕获
        if key == Qt.Key.Key_Escape:
            self._key_combo = self._previous_key_combo
            self._end_capture()
            return

        # Backspace / Delete 清除快捷键
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self._key_combo = ""
            self._end_capture()
            return

        # 忽略纯修饰键
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift,
                    Qt.Key.Key_Meta, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R):
            return

        # 构建按键组合字符串
        self._key_combo = self._build_combo_string(modifiers, key)
        self._end_capture()

    def _build_combo_string(self, qt_modifiers, qt_key: int) -> str:
        """将 Qt 修饰键 + 键码转换为 'Ctrl+Shift+R' 格式字符串。"""
        parts = []
        if qt_modifiers & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if qt_modifiers & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if qt_modifiers & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if qt_modifiers & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")

        # 按键名映射
        from PySide6.QtGui import QKeySequence
        key_str = QKeySequence(qt_key).toString()
        if key_str:
            parts.append(key_str)
        else:
            # 回退：处理特殊键
            key_map = {
                Qt.Key.Key_Space: "Space",
                Qt.Key.Key_Tab: "Tab",
                Qt.Key.Key_Return: "Enter",
                Qt.Key.Key_Enter: "Enter",
                Qt.Key.Key_Escape: "Esc",
                Qt.Key.Key_Backspace: "Backspace",
                Qt.Key.Key_Delete: "Delete",
                Qt.Key.Key_Insert: "Insert",
                Qt.Key.Key_Home: "Home",
                Qt.Key.Key_End: "End",
                Qt.Key.Key_PageUp: "PageUp",
                Qt.Key.Key_PageDown: "PageDown",
                Qt.Key.Key_Up: "Up",
                Qt.Key.Key_Down: "Down",
                Qt.Key.Key_Left: "Left",
                Qt.Key.Key_Right: "Right",
            }
            parts.append(key_map.get(qt_key, f"Key({qt_key})"))

        return "+".join(parts) if parts else ""

    def _end_capture(self) -> None:
        self._capturing = False
        self.releaseKeyboard()
        self._update_style()
        self.clearFocus()
        self.capture_state_changed.emit(False)

    def key_combo(self) -> str:
        return self._key_combo

    def set_key_combo(self, combo: str) -> None:
        self._key_combo = combo
        self._previous_key_combo = combo
        self._update_style()

    def focusOutEvent(self, event) -> None:
        """失去焦点时取消捕获（如点击其他地方）。"""
        if self._capturing:
            self._key_combo = self._previous_key_combo
            self._end_capture()
        super().focusOutEvent(event)


class _TitleBar(QWidget):
    close_clicked = Signal()

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(32)

        icon_label = QLabel()
        icon_pixmap = QIcon(resource_path("img/app.ico")).pixmap(28, 28)
        icon_label.setPixmap(icon_pixmap.scaled(
            28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        ))
        icon_label.setMaximumSize(28, 28)
        icon_label.setStyleSheet("margin-left: 10px;")

        self._title_label = QLabel(title)
        self._title_label.setStyleSheet(
            f"color: {COLOR_TITLE_TEXT}; font-size: 12px; padding-left: 6px;"
        )

        self._close_btn = QPushButton("✕")
        self._close_btn.setFixedSize(28, 24)
        self._close_btn.setFlat(True)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setStyleSheet(f"""
            QPushButton {{
                border: none;
                background: transparent;
                color: #999999;
                font-size: 14px;
            }}
            QPushButton:hover {{
                background: {COLOR_CLOSE_HOVER};
                color: white;
                border-radius: 4px;
            }}
        """)
        self._close_btn.clicked.connect(self.close_clicked.emit)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(0)
        layout.addWidget(icon_label)
        layout.addWidget(self._title_label)
        layout.addStretch()
        layout.addWidget(self._close_btn)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.window()._drag_start = event.globalPosition().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self.window()._drag_start:
            delta = event.globalPosition().toPoint() - self.window()._drag_start
            self.window().move(self.window().pos() + delta)
            self.window()._drag_start = event.globalPosition().toPoint()
        super().mouseMoveEvent(event)

    def paintEvent(self, event) -> None:
        pass  # 背景由 _ContentWidget 统一绘制


class MainWindow(QWidget):
    start_clicked = Signal()
    stop_clicked = Signal()
    settings_clicked = Signal()
    region_selected = Signal(QRect)
    channel_switch_requested = Signal(str)  # 手动切换渠道
    channel_verified = Signal(str)  # 设置中测试连接成功
    hotkey_capture_started = Signal()  # 录制快捷键开始（用于暂停全局热键）
    hotkey_capture_ended = Signal()    # 录制快捷键结束（用于恢复全局热键）

    def __init__(self, settings: SettingsManager | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("")
        self.setWindowIcon(QIcon(resource_path("img/app.ico")))
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._region: QRect | None = None
        self._selectors: list[RegionSelector] = []
        self._pre_select_state: tuple[bool, bool] | None = None
        self._result_window = None  # 由 AppController 注入
        self._drag_start = None
        self._model_ready = True  # 本地翻译模型加载状态（默认就绪，预热期间设为 False）
        self._settings = settings
        self._channel_active = settings.get("translation.active_channel", "youdao") if settings else "youdao"
        self._channel_failed_set: set[str] = set()

        self._title_bar = _TitleBar("")
        self._title_bar.close_clicked.connect(self._on_close)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._create_main_page())
        self._stack.addWidget(self._create_settings_page())

        # 内容容器：自绘抗锯齿圆角背景
        self._content = _ContentWidget()
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self._title_bar)
        content_layout.addWidget(self._stack, 1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW, SHADOW, SHADOW, SHADOW)
        outer.setSpacing(0)
        outer.addWidget(self._content)

        self._set_window_size(MAIN_W, MAIN_H)

    def set_result_window(self, rw) -> None:
        self._result_window = rw

    def _set_window_size(self, w: int, h: int) -> None:
        self.setFixedSize(w + SHADOW * 2, h + SHADOW * 2)

    # ─── 窗口修饰 ─────────────────────────────

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        inner = self.rect().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        self._draw_shadow(painter, inner)

    def _draw_shadow(self, painter, inner) -> None:
        if SHADOW_PRESET == 1:
            alphas = [3, 8, 14, 8]
            offset_y = 0
        elif SHADOW_PRESET == 2:
            alphas = [2, 7, 14, 18]
            offset_y = 1
        elif SHADOW_PRESET == 3:
            alphas = [3, 10, 18, 24]
            offset_y = 0
        else:
            alphas = [1, 3, 5, 4]
            offset_y = 0

        for i, alpha in enumerate(alphas):
            if alpha <= 0:
                continue
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, alpha))
            r = inner.adjusted(-SHADOW + i, -SHADOW + i + offset_y, SHADOW - i, SHADOW - i + offset_y)
            path = QPainterPath()
            path.addRoundedRect(r, CORNER_RADIUS + i // 2, CORNER_RADIUS + i // 2)
            painter.drawPath(path)

    # ─── 主页面 ─────────────────────────────

    def _create_main_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")

        self._select_btn = QPushButton("选择区域")
        self._select_btn.setFixedHeight(30)
        self._select_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_btn.clicked.connect(self._on_select_region)

        self._start_stop_btn = QPushButton("开始翻译")
        self._start_stop_btn.setFixedHeight(30)
        self._start_stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_stop_btn.setEnabled(False)
        self._start_stop_btn.clicked.connect(self._on_start_stop)

        # spinner 作为按钮子 widget 绝对定位 overlay，不在布局中
        self._spinner = SpinnerWidget(size=18, color=QColor("#555555"),
                                      parent=self._start_stop_btn)

        active = self._channel_active if self._settings else "youdao"
        self._channel_label = QLabel(f"翻译渠道：{CHANNEL_DISPLAY_NAMES.get(active, active)}")
        self._channel_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._channel_label.setStyleSheet(f"color: {COLOR_BODY_TEXT}; font-size: 12px; background: transparent;")

        self._region_info_label = QLabel("未设置区域")
        self._region_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._region_info_label.setStyleSheet("color: #999999; font-size: 11px; background: transparent;")

        self._settings_btn = QPushButton()
        self._settings_btn.setFixedSize(26, 26)
        self._settings_btn.setIcon(self._make_gear_icon())
        self._settings_btn.setIconSize(self._settings_btn.size())
        self._settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_btn.clicked.connect(self._on_open_settings)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 12, 20, 12)
        layout.setSpacing(12)

        # 选择区域行（与开始翻译按钮布局相同，保证大小一致）
        layout.addLayout(self._wrap_btn(self._select_btn))

        # 渠道切换按钮（绝对定位在 select_btn 右侧，不影响其尺寸）
        self._channel_switch_btn = QPushButton()
        self._channel_switch_btn.setFixedSize(28, 28)
        self._channel_switch_btn.setIcon(self._make_swap_icon())
        self._channel_switch_btn.setIconSize(QSize(18, 18))
        self._channel_switch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._channel_switch_btn.setToolTip("切换翻译渠道")
        self._channel_switch_btn.setStyleSheet("""
            QPushButton { background: transparent; border: none; }
            QPushButton:hover { background: #e8e8e8; border-radius: 4px; }
        """)
        self._channel_switch_btn.setParent(page)
        self._channel_switch_btn.clicked.connect(self._on_channel_switch_clicked)
        QTimer.singleShot(0, self._update_switch_btn_position)
        # 开始按钮行：stretch + 按钮 + stretch（spinner 作为按钮子 widget overlay）
        start_btn_row = QHBoxLayout()
        start_btn_row.addStretch(1)
        start_btn_row.addWidget(self._start_stop_btn, 2)
        start_btn_row.addStretch(1)
        layout.addLayout(start_btn_row)
        layout.addSpacing(16)
        layout.addWidget(self._channel_label)
        layout.addWidget(self._region_info_label)
        layout.addStretch()

        bottom_layout = QHBoxLayout()
        bottom_layout.addStretch()
        bottom_layout.addWidget(self._settings_btn)
        layout.addLayout(bottom_layout)

        self._apply_button_styles()
        return page

    @staticmethod
    def _wrap_btn(btn: QPushButton) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(btn, 2)
        row.addStretch(1)
        return row

    def _apply_button_styles(self) -> None:
        btn_style = f"""
            QPushButton {{
                background: white;
                border: 1px solid {COLOR_BTN_BORDER};
                border-radius: 4px;
                color: {COLOR_BODY_TEXT};
                font-size: 13px;
            }}
            QPushButton:hover {{
                background: #f0f7ff;
                border-color: {COLOR_ACCENT};
            }}
            QPushButton:disabled {{
                background: #f9f9f9;
                color: #cccccc;
                border-color: #e0e0e0;
            }}
        """
        self._select_btn.setStyleSheet(btn_style)
        self._start_stop_btn.setStyleSheet(btn_style)
        self._settings_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: none;
                color: #888888;
                font-size: 18px;
            }}
            QPushButton:hover {{
                color: #333333;
                background: #e8e8e8;
                border-radius: 4px;
            }}
        """)

    # ─── 设置页面 ─────────────────────────────

    def _create_settings_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        tabs = QTabWidget()
        tabs.setStyleSheet("""
            QTabWidget::pane { background: transparent; border: none; }
            QTabBar::tab {
                background: #f0f0f0; color: #666; padding: 6px 14px;
                border: 1px solid #e0e0e0; border-bottom: none;
                border-top-left-radius: 4px; border-top-right-radius: 4px;
                margin-right: 2px; font-size: 12px;
            }
            QTabBar::tab:selected { background: white; color: #333; }
            QTabBar::tab:hover { background: #e8f4fd; }
        """)
        tabs.addTab(self._create_translation_tab(), "翻译")
        tabs.addTab(self._create_ocr_tab(), "OCR")
        tabs.addTab(self._create_display_tab(), "显示")
        tabs.addTab(self._create_hotkeys_tab(), "快捷键")
        tab_wrapper = QHBoxLayout()
        tab_wrapper.setContentsMargins(5, 0, 0, 0)
        tab_wrapper.addWidget(tabs)
        layout.addLayout(tab_wrapper)

        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(16, 10, 16, 12)
        btn_layout.setSpacing(10)
        back_btn = QPushButton("← 返回")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(self._on_back_from_settings)
        back_btn.setStyleSheet(f"""
            QPushButton {{ background: white; border: 1px solid {COLOR_BTN_BORDER};
                border-radius: 4px; color: #888; font-size: 13px; padding: 6px 18px; }}
            QPushButton:hover {{ background: #f5f5f5; }}
        """)
        confirm_btn = QPushButton("确认")
        confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm_btn.clicked.connect(self._on_confirm_settings)
        confirm_btn.setStyleSheet(f"""
            QPushButton {{ background: {COLOR_ACCENT}; border: none; border-radius: 4px;
                color: white; font-size: 13px; padding: 6px 24px; }}
            QPushButton:hover {{ background: #2980b9; }}
        """)
        btn_layout.addStretch()
        btn_layout.addWidget(back_btn)
        btn_layout.addWidget(confirm_btn)
        layout.addLayout(btn_layout)
        return page

    def _create_translation_tab(self) -> QWidget:
        tab = QWidget()
        tab.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(16, 12, 16, 0)
        outer.setSpacing(12)

        LABEL_W = 90

        CELL_BORDER = "border: none; border-bottom: 1px solid #d0d0d0;"

        def _lbl(text: str) -> QLabel:
            label = QLabel(text)
            label.setFixedWidth(LABEL_W)
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            label.setStyleSheet(f"QLabel {{ {CELL_BORDER} }}")
            return label

        def _le(text: str, ph: str, pw: bool = False) -> QLineEdit:
            le = QLineEdit(text)
            le.setPlaceholderText(ph)
            le.setStyleSheet(f"QLineEdit {{ padding: 4px 8px; {CELL_BORDER} }}")
            if pw:
                le.setEchoMode(QLineEdit.EchoMode.Password)
            return le

        active = self._settings.get("translation.active_channel", "youdao") if self._settings else "youdao"
        chs = self._settings.config.get("translation", {}).get("channels", {}) if self._settings else {}

        # ── 表格 ──
        from PySide6.QtWidgets import QFrame
        table = QFrame()
        table.setStyleSheet("QFrame { border: none; }")
        grid = QGridLayout(table)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)

        # row 0: 翻译渠道
        self._channel_combo = QComboBox()
        # 内置在线渠道
        for ch_name in ("youdao", "baidu", "ali", "tencent", "niutrans"):
            self._channel_combo.addItem(CHANNEL_DISPLAY_NAMES.get(ch_name, ch_name), ch_name)
        # 插件渠道
        self._plugin_channel_names: list[str] = []
        for ch_name, plugin in get_plugin_channels().items():
            display = plugin["info"].get("display_name", ch_name)
            self._channel_combo.addItem(display, ch_name)
            self._plugin_channel_names.append(ch_name)
        # 用动态查找代替硬编码 idx_map
        for i in range(self._channel_combo.count()):
            if self._channel_combo.itemData(i) == active:
                self._channel_combo.setCurrentIndex(i)
                break
        self._channel_combo.currentIndexChanged.connect(self._on_channel_changed)
        self._channel_combo.setStyleSheet(f"""
            QComboBox {{ padding: 4px 8px; {CELL_BORDER} }}
            QComboBox QAbstractItemView {{
                background: white; color: #333;
                selection-background-color: #e8f4fd; selection-color: #333;
                border: 1px solid #d0d0d0;
            }}
        """)

        grid.addWidget(_lbl("翻译渠道"), 0, 0)
        grid.addWidget(self._channel_combo, 0, 1)

        # 有道字段: row 1-2
        yd = chs.get("youdao", {})
        self._youdao_app_key = _le(yd.get("app_key", ""), "App Key")
        self._youdao_app_secret = _le(yd.get("app_secret", ""), "App Secret", pw=True)
        self._yd_key_lbl = _lbl("App Key")
        self._yd_secret_lbl = _lbl("App Secret")

        grid.addWidget(self._yd_key_lbl, 1, 0)
        grid.addWidget(self._youdao_app_key, 1, 1)
        grid.addWidget(self._yd_secret_lbl, 2, 0)
        grid.addWidget(self._youdao_app_secret, 2, 1)

        # 百度字段: row 3-4
        bd = chs.get("baidu", {})
        self._baidu_app_id = _le(bd.get("app_id", ""), "App ID")
        self._baidu_app_secret = _le(bd.get("app_secret", ""), "Secret Key", pw=True)
        self._bd_id_lbl = _lbl("App ID")
        self._bd_secret_lbl = _lbl("Secret Key")

        grid.addWidget(self._bd_id_lbl, 3, 0)
        grid.addWidget(self._baidu_app_id, 3, 1)
        grid.addWidget(self._bd_secret_lbl, 4, 0)
        grid.addWidget(self._baidu_app_secret, 4, 1)

        # 阿里字段: row 5-6
        ali_cfg = chs.get("ali", {})
        self._ali_key = _le(ali_cfg.get("access_key_id", ""), "AccessKey ID")
        self._ali_secret = _le(ali_cfg.get("access_key_secret", ""), "AccessKey Secret", pw=True)
        self._ali_key_lbl = _lbl("AccessKey ID")
        self._ali_secret_lbl = _lbl("AccessKey Secret")

        grid.addWidget(self._ali_key_lbl, 5, 0)
        grid.addWidget(self._ali_key, 5, 1)
        grid.addWidget(self._ali_secret_lbl, 6, 0)
        grid.addWidget(self._ali_secret, 6, 1)

        # 腾讯字段: row 7-8
        tx = chs.get("tencent", {})
        self._tx_secret_id = _le(tx.get("secret_id", ""), "SecretId")
        self._tx_secret_key = _le(tx.get("secret_key", ""), "SecretKey", pw=True)
        self._tx_id_lbl = _lbl("SecretId")
        self._tx_key_lbl = _lbl("SecretKey")

        grid.addWidget(self._tx_id_lbl, 7, 0)
        grid.addWidget(self._tx_secret_id, 7, 1)
        grid.addWidget(self._tx_key_lbl, 8, 0)
        grid.addWidget(self._tx_secret_key, 8, 1)

        # 小牛字段: row 9
        niu = chs.get("niutrans", {})
        self._niu_api_key = _le(niu.get("api_key", ""), "API Key")
        self._niu_key_lbl = _lbl("API Key")

        grid.addWidget(self._niu_key_lbl, 9, 0)
        grid.addWidget(self._niu_api_key, 9, 1)

        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)

        outer.addWidget(table)

        # ── 自动切换 + 测试按钮（表格外）──
        auto_switch = self._settings.get("translation.auto_switch_channel", True) if self._settings else True
        self._auto_switch_cb = QCheckBox("自动切换翻译渠道")
        self._auto_switch_cb.setChecked(auto_switch)
        self._auto_switch_cb.setStyleSheet("QCheckBox { font-size: 12px; color: #333; }")

        tb = QPushButton("测试连接")
        tb.setCursor(Qt.CursorShape.PointingHandCursor)
        tb.setStyleSheet(f"""
            QPushButton {{ background: white; border: 1px solid {COLOR_BTN_BORDER};
                border-radius: 4px; color: {COLOR_ACCENT}; font-size: 12px; padding: 4px 12px; }}
            QPushButton:hover {{ background: #f0f7ff; }}
        """)
        tb.clicked.connect(self._on_test_connection)
        btn_row = QHBoxLayout()
        btn_row.addWidget(self._auto_switch_cb)
        btn_row.addStretch()
        btn_row.addWidget(tb)
        outer.addLayout(btn_row)

        self._test_result_label = QLabel()
        self._test_result_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._test_result_label.setStyleSheet("color: #888; font-size: 11px;")
        result_row = QHBoxLayout()
        result_row.addWidget(self._test_result_label)
        result_row.addStretch()
        outer.addLayout(result_row)

        # ── 插件渠道信息（仅选中插件渠道时可见）──
        self._plugin_info_widget = QFrame()
        self._plugin_info_widget.setStyleSheet(
            "QFrame { background: #f8f9fa; border: 1px solid #e0e0e0; border-radius: 4px; }"
        )
        pi_layout = QVBoxLayout(self._plugin_info_widget)
        pi_layout.setContentsMargins(10, 8, 10, 8)
        pi_layout.setSpacing(6)

        self._plugin_model_status = QLabel("模型状态：检查中...")
        self._plugin_model_status.setStyleSheet("color: #333; font-size: 12px; border: none; background: transparent;")
        pi_layout.addWidget(self._plugin_model_status)

        pi_btn_row = QHBoxLayout()
        pi_btn_row.setSpacing(8)
        self._plugin_download_btn = QPushButton(
            "获取模型" if getattr(sys, "frozen", False) else "下载模型"
        )
        self._plugin_download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._plugin_download_btn.setStyleSheet(f"""
            QPushButton {{ background: white; border: 1px solid {COLOR_BTN_BORDER};
                border-radius: 4px; color: {COLOR_ACCENT}; font-size: 12px; padding: 4px 12px; }}
            QPushButton:hover {{ background: #f0f7ff; }}
        """)
        self._plugin_download_btn.clicked.connect(self._on_download_model)
        pi_btn_row.addWidget(self._plugin_download_btn)

        self._plugin_verify_btn = QPushButton("检查模型")
        self._plugin_verify_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._plugin_verify_btn.setStyleSheet(f"""
            QPushButton {{ background: white; border: 1px solid {COLOR_BTN_BORDER};
                border-radius: 4px; color: #333; font-size: 12px; padding: 4px 12px; }}
            QPushButton:hover {{ background: #f0f7ff; }}
        """)
        self._plugin_verify_btn.clicked.connect(self._on_verify_plugin_model)
        pi_btn_row.addWidget(self._plugin_verify_btn)
        pi_btn_row.addStretch()
        pi_layout.addLayout(pi_btn_row)

        self._plugin_info_widget.hide()
        outer.addWidget(self._plugin_info_widget)

        # 在所有控件创建完成后，根据当前渠道设置显隐
        self._update_channel_visibility(active)

        outer.addStretch()
        return tab

    def _update_channel_visibility(self, channel: str) -> None:
        is_plugin = is_plugin_channel(channel)

        # 在线渠道控件
        self._yd_key_lbl.setVisible(channel == "youdao")
        self._youdao_app_key.setVisible(channel == "youdao")
        self._yd_secret_lbl.setVisible(channel == "youdao")
        self._youdao_app_secret.setVisible(channel == "youdao")

        self._bd_id_lbl.setVisible(channel == "baidu")
        self._baidu_app_id.setVisible(channel == "baidu")
        self._bd_secret_lbl.setVisible(channel == "baidu")
        self._baidu_app_secret.setVisible(channel == "baidu")

        self._ali_key_lbl.setVisible(channel == "ali")
        self._ali_key.setVisible(channel == "ali")
        self._ali_secret_lbl.setVisible(channel == "ali")
        self._ali_secret.setVisible(channel == "ali")

        self._tx_id_lbl.setVisible(channel == "tencent")
        self._tx_secret_id.setVisible(channel == "tencent")
        self._tx_key_lbl.setVisible(channel == "tencent")
        self._tx_secret_key.setVisible(channel == "tencent")

        self._niu_key_lbl.setVisible(channel == "niutrans")
        self._niu_api_key.setVisible(channel == "niutrans")

        # 插件渠道控件
        self._plugin_info_widget.setVisible(is_plugin)
        if is_plugin:
            self._refresh_plugin_model_status()

    def _create_ocr_tab(self) -> QWidget:
        tab = QWidget()
        tab.setStyleSheet("background: transparent;")
        layout = QFormLayout(tab)
        layout.setContentsMargins(16, 12, 16, 0)
        layout.setSpacing(12)

        self._ocr_interval = QSpinBox()
        self._ocr_interval.setRange(500, 5000)
        self._ocr_interval.setSingleStep(100)
        self._ocr_interval.setSuffix(" ms")
        if self._settings:
            self._ocr_interval.setValue(self._settings.get("general.ocr_interval_ms", 1000))
        layout.addRow("识别间隔", self._ocr_interval)

        self._ocr_chinese = QCheckBox("中文")
        self._ocr_english = QCheckBox("英语")
        if self._settings:
            langs = self._settings.get("general.ocr_languages", [])
            self._ocr_chinese.setChecked("chi_sim" in langs)
            self._ocr_english.setChecked("eng" in langs)
        lr = QHBoxLayout()
        lr.addWidget(self._ocr_chinese); lr.addWidget(self._ocr_english); lr.addStretch()
        layout.addRow("识别语言", lr)

        self._ocr_preprocessing = QCheckBox("图像预处理（灰度+对比度增强）")
        if self._settings:
            self._ocr_preprocessing.setChecked(self._settings.get("general.ocr_preprocessing", True))
        layout.addRow(self._ocr_preprocessing)
        return tab

    def _create_display_tab(self) -> QWidget:
        tab = QWidget()
        tab.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 12, 16, 0)
        layout.setSpacing(10)

        fr = QHBoxLayout()
        fr.addWidget(QLabel("翻译字体大小"))
        self._font_size = QSpinBox()
        self._font_size.setRange(10, 48)
        if self._settings:
            self._font_size.setValue(self._settings.get("result_window.font_size", 16))
        self._font_size.valueChanged.connect(lambda v: self._update_preview())
        fr.addWidget(self._font_size)
        fr.addSpacing(16)
        self._show_source = QCheckBox("显示识别原文")
        if self._settings:
            self._show_source.setChecked(self._settings.get("result_window.show_source_text", False))
        self._show_source.toggled.connect(lambda v: self._update_preview())
        fr.addWidget(self._show_source)
        fr.addStretch()
        layout.addLayout(fr)

        bg = self._settings.get("result_window.bg_color", "#c8dcf0") if self._settings else "#c8dcf0"
        fg = self._settings.get("result_window.fg_color", "#1a1a1a") if self._settings else "#1a1a1a"
        self._bg_color = bg
        self._fg_color = fg
        self._opacity = self._settings.get("result_window.opacity", 0.85) if self._settings else 0.85

        self._bg_color_btn = QPushButton()
        self._bg_color_btn.setFixedSize(36, 22)
        self._bg_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._bg_color_btn.setStyleSheet(f"background: {bg}; border: 1px solid #999; border-radius: 3px;")
        self._bg_color_btn.clicked.connect(self._on_pick_bg_color)

        self._fg_color_btn = QPushButton()
        self._fg_color_btn.setFixedSize(36, 22)
        self._fg_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fg_color_btn.setStyleSheet(f"background: {fg}; border: 1px solid #999; border-radius: 3px;")
        self._fg_color_btn.clicked.connect(self._on_pick_fg_color)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("背景"))
        color_row.addWidget(self._bg_color_btn)
        color_row.addSpacing(12)
        color_row.addWidget(QLabel("文字"))
        color_row.addWidget(self._fg_color_btn)
        color_row.addStretch()
        layout.addLayout(color_row)

        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel("背景透明度"))
        self._opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self._opacity_slider.setRange(10, 100)
        self._opacity_slider.setValue(int(self._opacity * 100))
        self._opacity_slider.valueChanged.connect(self._on_opacity_changed)
        self._opacity_label = QLabel(f"{int(self._opacity * 100)}%")
        opacity_row.addWidget(self._opacity_slider, 1)
        opacity_row.addWidget(self._opacity_label)
        layout.addLayout(opacity_row)

        self._preview_result_btn = QPushButton("调整结果窗口")
        self._preview_result_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._preview_result_btn.clicked.connect(self._on_toggle_result_preview)
        self._preview_result_btn.setStyleSheet(f"""
            QPushButton {{ background: white; border: 1px solid {COLOR_BTN_BORDER};
                border-radius: 4px; color: {COLOR_BODY_TEXT}; font-size: 12px; padding: 8px 12px; }}
            QPushButton:hover {{ background: #f0f7ff; border-color: {COLOR_ACCENT}; }}
        """)
        layout.addWidget(self._preview_result_btn)
        self._preview_active = False
        layout.addStretch()
        return tab

    def _create_hotkeys_tab(self) -> QWidget:
        tab = QWidget()
        tab.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 12, 16, 0)
        layout.setSpacing(12)

        # 总开关
        hotkeys_enabled = True
        if self._settings:
            hotkeys_enabled = self._settings.get("hotkeys.enabled", True)
        self._hotkey_enabled_cb = QCheckBox("启用全局快捷键")
        self._hotkey_enabled_cb.setChecked(hotkeys_enabled)
        self._hotkey_enabled_cb.setStyleSheet("QCheckBox { font-size: 13px; color: #333; }")
        self._hotkey_enabled_cb.toggled.connect(self._on_hotkey_enabled_toggled)
        layout.addWidget(self._hotkey_enabled_cb)

        # 两行两列表格
        from PySide6.QtWidgets import QFrame
        table = QFrame()
        table.setStyleSheet("QFrame { border: none; }")
        grid = QGridLayout(table)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)

        header_style = f"color: {COLOR_BODY_TEXT}; font-size: 12px; font-weight: bold; background: transparent;"

        action_hdr = QLabel("操作")
        action_hdr.setStyleSheet(header_style)
        grid.addWidget(action_hdr, 0, 0)

        key_hdr = QLabel("快捷键")
        key_hdr.setStyleSheet(header_style)
        grid.addWidget(key_hdr, 0, 1)

        sr_label = QLabel("选择区域")
        sr_label.setStyleSheet(f"color: {COLOR_BODY_TEXT}; font-size: 12px; background: transparent;")
        grid.addWidget(sr_label, 1, 0)

        select_key = self._settings.get("hotkeys.select_region", "Ctrl+Shift+R") if self._settings else "Ctrl+Shift+R"
        self._select_region_key = _KeyCaptureWidget(select_key)
        self._select_region_key.setEnabled(hotkeys_enabled)
        self._select_region_key.capture_state_changed.connect(self._on_hotkey_capture_changed)
        grid.addWidget(self._select_region_key, 1, 1)

        ss_label = QLabel("开始 / 停止翻译")
        ss_label.setStyleSheet(f"color: {COLOR_BODY_TEXT}; font-size: 12px; background: transparent;")
        grid.addWidget(ss_label, 2, 0)

        start_stop_key = self._settings.get("hotkeys.start_stop", "Ctrl+Shift+T") if self._settings else "Ctrl+Shift+T"
        self._start_stop_key = _KeyCaptureWidget(start_stop_key)
        self._start_stop_key.setEnabled(hotkeys_enabled)
        self._start_stop_key.capture_state_changed.connect(self._on_hotkey_capture_changed)
        grid.addWidget(self._start_stop_key, 2, 1)

        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)

        layout.addWidget(table)
        layout.addStretch()
        return tab

    def _on_hotkey_enabled_toggled(self, checked: bool) -> None:
        self._select_region_key.setEnabled(checked)
        self._start_stop_key.setEnabled(checked)

    def _on_hotkey_capture_changed(self, capturing: bool) -> None:
        """快捷键录制状态变化：通知 AppController 暂停/恢复热键，结束时检测冲突。"""
        if capturing:
            self.hotkey_capture_started.emit()
        else:
            self.hotkey_capture_ended.emit()
            self._check_hotkey_conflict()

    def _check_hotkey_conflict(self) -> None:
        """检测两个快捷键是否冲突（设置为相同组合），提示用户是否交换。"""
        sr = self._select_region_key.key_combo()
        ss = self._start_stop_key.key_combo()
        if not sr or not ss or sr != ss:
            return

        sender = self.sender()
        other_widget = self._start_stop_key if sender is self._select_region_key else self._select_region_key
        other_label = "开始 / 停止翻译" if sender is self._select_region_key else "选择区域"

        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self,
            "快捷键冲突",
            f"「{sr}」已被「{other_label}」占用，是否交换两个快捷键？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            # 交换：sender 保留新值，other 换为 sender 的旧值
            other_widget.set_key_combo(sender._previous_key_combo)
        else:
            # 取消：sender 恢复为旧值
            sender.set_key_combo(sender._previous_key_combo)

    def _on_opacity_changed(self, value: int) -> None:
        self._opacity = value / 100.0
        self._opacity_label.setText(f"{value}%")
        self._update_preview()

    def _update_preview(self) -> None:
        if self._preview_active and self._result_window:
            self._result_window.apply_settings({
                "bg_color": self._bg_color,
                "fg_color": self._fg_color,
                "font_size": self._font_size.value(),
                "opacity": self._opacity,
                "show_source_text": self._show_source.isChecked(),
            })

    def _on_pick_bg_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self._bg_color), self, "选择背景颜色")
        if c.isValid():
            self._bg_color = c.name()
            self._bg_color_btn.setStyleSheet(f"background: {self._bg_color}; border: 1px solid #999; border-radius: 4px;")
            self._update_preview()

    def _on_pick_fg_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self._fg_color), self, "选择文字颜色")
        if c.isValid():
            self._fg_color = c.name()
            self._fg_color_btn.setStyleSheet(f"background: {self._fg_color}; border: 1px solid #999; border-radius: 4px;")
            self._update_preview()

    @staticmethod
    def _make_gear_icon() -> QIcon:
        """标准齿轮图标：一条连续外轮廓路径 + 空心中心孔。"""
        size = 22
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx, cy = size / 2, size / 2
        body_r = 5.5    # 齿根半径
        tooth_h = 2.5   # 齿高
        top_r = body_r + tooth_h  # 齿顶半径
        center_r = 2.0  # 中心孔半径
        teeth = 6

        import math

        # 一条连续外轮廓：交替走齿顶弧和齿根弧
        gear_path = QPainterPath()
        step = (2 * math.pi) / teeth       # 每齿角度
        half_flat = step * 0.25            # 齿顶弧/齿根弧各占半步的 1/4（齿顶扁）
        half_valley = step * 0.25          # 齿谷弧

        for i in range(teeth):
            base = i * step - math.pi / 2
            # 齿根弧起点
            a1 = base - half_valley
            a2 = base + half_valley

            if i == 0:
                # 从齿根弧起点开始
                x = cx + body_r * math.cos(a1)
                y = cy + body_r * math.sin(a1)
                gear_path.moveTo(x, y)
            # 齿根弧
            MainWindow._arc_to(gear_path, cx, cy, body_r, a1, a2)
            # 径向过渡到齿顶
            x2 = cx + top_r * math.cos(a2)
            y2 = cy + top_r * math.sin(a2)
            gear_path.lineTo(x2, y2)
            # 齿顶弧
            a3 = a2
            a4 = base + half_valley + half_flat * 2
            MainWindow._arc_to(gear_path, cx, cy, top_r, a3, a4)
            # 径向过渡回齿根
            x3 = cx + body_r * math.cos(a4)
            y3 = cy + body_r * math.sin(a4)
            gear_path.lineTo(x3, y3)

        gear_path.closeSubpath()
        # 中心孔：加入路径，OddEvenFill 让填充自然避开
        gear_path.addEllipse(QPointF(cx, cy), center_r, center_r)
        gear_path.setFillRule(Qt.FillRule.OddEvenFill)

        painter.setPen(QPen(QColor("#333333"), 1.0))
        painter.setBrush(QColor("white"))
        painter.drawPath(gear_path)

        # 中心孔边框（空心小圆环）
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#333333"), 1.0))
        painter.drawEllipse(QPointF(cx, cy), center_r, center_r)

        painter.end()
        return QIcon(pixmap)

    @staticmethod
    def _arc_to(path: QPainterPath, cx: float, cy: float, r: float,
                 start_angle: float, end_angle: float) -> None:
        """用多个三次贝塞尔曲线近似圆弧。"""
        import math
        span = end_angle - start_angle
        segments = max(1, int(abs(span) / (math.pi / 4)) + 1)
        da = span / segments
        for i in range(segments):
            a0 = start_angle + i * da
            a1 = a0 + da
            k = (4.0 / 3.0) * math.tan(da / 4.0)
            x0 = cx + r * math.cos(a0)
            y0 = cy + r * math.sin(a0)
            x1 = cx + r * (math.cos(a0) - k * math.sin(a0))
            y1 = cy + r * (math.sin(a0) + k * math.cos(a0))
            x2 = cx + r * (math.cos(a1) + k * math.sin(a1))
            y2 = cy + r * (math.sin(a1) - k * math.cos(a1))
            x3 = cx + r * math.cos(a1)
            y3 = cy + r * math.sin(a1)
            if i == 0:
                path.lineTo(x0, y0)
            path.cubicTo(x1, y1, x2, y2, x3, y3)

    # ─── 事件处理 ─────────────────────────────

    def _on_close(self) -> None:
        self.hide()

    def show_and_activate(self) -> None:
        """恢复最小化或被隐藏的主窗口，并尝试将其激活。"""
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                user32.SetForegroundWindow.argtypes = [wintypes.HWND]
                user32.SetForegroundWindow.restype = wintypes.BOOL
                user32.SetForegroundWindow(int(self.winId()))
            except Exception:
                pass

    def _on_open_settings(self) -> None:
        self._stack.setCurrentIndex(1)
        self._title_bar._title_label.setText("设置")
        self._set_window_size(SETTINGS_W, SETTINGS_H)
        # 同步渠道下拉菜单（可能已通过主界面 🔄 切换过）
        active = self._settings.get("translation.active_channel", "youdao") if self._settings else "youdao"
        for i in range(self._channel_combo.count()):
            if self._channel_combo.itemData(i) == active:
                self._channel_combo.setCurrentIndex(i)
                break

    def reset_preview_button(self) -> None:
        if self._preview_active:
            self._preview_active = False
            self._preview_result_btn.setText("调整结果窗口")

    def _on_toggle_result_preview(self) -> None:
        if not self._result_window:
            return
        if self._preview_active:
            self._preview_active = False
            self._preview_result_btn.setText("调整结果窗口")
            self._result_window.hide()
        else:
            self._preview_active = True
            self._preview_result_btn.setText("隐藏预览")
            self._result_window.update_content("预览原文", "这是一段翻译预览文本")
            self._result_window.show()
            self._result_window.raise_()

    def _on_back_from_settings(self) -> None:
        if self._preview_active and self._result_window:
            self._result_window.hide()
            self._preview_active = False
            self._preview_result_btn.setText("调整结果窗口")
        self._stack.setCurrentIndex(0)
        self._title_bar._title_label.setText("")
        self._set_window_size(MAIN_W, MAIN_H)

    def _on_confirm_settings(self) -> None:
        self._apply_settings()
        if self._preview_active and self._result_window and self._settings:
            state = self._result_window.get_state()
            for k, v in state.items():
                self._settings.set(f"result_window.{k}", v)
            self._result_window.hide()
            self._preview_active = False
            self._preview_result_btn.setText("调整结果窗口")
        self._stack.setCurrentIndex(0)
        self._title_bar._title_label.setText("")
        self._set_window_size(MAIN_W, MAIN_H)
        self.settings_clicked.emit()

    def set_channel_state(self, active: str, failed: set[str]) -> None:
        """AppController 通知更新渠道菜单状态。"""
        self._channel_active = active
        self._channel_failed_set = failed
        self._channel_label.setText(f"翻译渠道：{CHANNEL_DISPLAY_NAMES.get(active, active)}")

    def _plugin_channel_available(self, channel: str) -> bool:
        """判断插件渠道是否可用（本地翻译要求模型已安装）。"""
        try:
            translator = create_translator(
                channel,
                self._settings.config.get("translation", {}) if self._settings else {},
            )
            return translator.validate_credentials()
        except Exception:
            return False

    def _on_channel_switch_clicked(self) -> None:
        """弹出渠道切换下拉菜单。"""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu { background: white; border: 1px solid #d0d0d0; padding: 3px 0; }
            QMenu::item { padding: 4px 20px 4px 8px; font-size: 12px; color: #333; }
            QMenu::item:selected { background: #e8f4fd; }
            QMenu::item:disabled { color: #999; }
        """)

        chs = self._settings.config.get("translation", {}).get("channels", {}) if self._settings else {}

        for ch_name, cfg in chs.items():
            # 不显示未配置的渠道
            if not channel_has_credentials(cfg):
                continue
            label = CHANNEL_DISPLAY_NAMES.get(ch_name, ch_name)
            is_current = (ch_name == self._channel_active)
            is_failed = (ch_name in self._channel_failed_set)

            if is_current:
                action = menu.addAction(self._make_icon("✓", "#27ae60"), f" {label}")
                action.setEnabled(False)
            elif is_failed:
                action = menu.addAction(self._make_icon("✗", "#e74c3c"), f" {label}")
                action.setEnabled(False)
            else:
                action = menu.addAction(f"   {label}")
                action.triggered.connect(lambda checked, cn=ch_name: self._on_switch_channel(cn))

        # 插件渠道：仅在引擎资源就绪（例如本地模型已安装）时显示；设置页仍保留全部插件渠道
        for ch_name, plugin in get_plugin_channels().items():
            if not self._plugin_channel_available(ch_name):
                continue
            display = plugin["info"].get("display_name", ch_name)
            is_current = (ch_name == self._channel_active)
            if is_current:
                action = menu.addAction(self._make_icon("✓", "#27ae60"), f" {display}")
                action.setEnabled(False)
            else:
                action = menu.addAction(f"   {display}")
                action.triggered.connect(lambda checked, cn=ch_name: self._on_switch_channel(cn))

        btn = self._channel_switch_btn
        menu.exec(btn.mapToGlobal(QPoint(btn.width(), 0)))

    @staticmethod
    def _make_icon(text: str, color: str) -> QIcon:
        """创建单字符彩色图标。"""
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(color))
        font = painter.font()
        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()
        return QIcon(pixmap)

    @staticmethod
    def _make_swap_icon() -> QIcon:
        """绘制循环切换图标（两个首尾相接的弧形箭头）。"""
        import math
        size = 22
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx, cy = size / 2, size / 2
        r = 7.0

        # 两条弧形
        pen = QPen(QColor("#555555"), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rect = QRectF(cx - r, cy - r, r * 2, r * 2)
        painter.drawArc(rect, 40 * 16, 125 * 16)
        painter.drawArc(rect, 220 * 16, 125 * 16)

        # 箭头：填充小三角
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#555555"))
        for angle_deg in (165, 345):
            a = math.radians(angle_deg)
            ex = cx + r * math.cos(a)
            ey = cy - r * math.sin(a)
            # CCW 切线方向
            tx, ty = math.sin(a), math.cos(a)
            head = QPainterPath()
            head.moveTo(ex + tx * 3.5, ey - ty * 3.5)
            head.lineTo(ex - tx * 1.2 + ty * 2.2, ey + ty * 1.2 + tx * 2.2)
            head.lineTo(ex - tx * 1.2 - ty * 2.2, ey + ty * 1.2 - tx * 2.2)
            head.closeSubpath()
            painter.drawPath(head)

        painter.end()
        return QIcon(pixmap)

    def _update_switch_btn_position(self) -> None:
        """将渠道切换按钮定位到选择区域按钮右侧。"""
        if not hasattr(self, '_channel_switch_btn') or not self._channel_switch_btn:
            return
        if not hasattr(self, '_select_btn') or not self._select_btn:
            return
        if self._select_btn.isHidden():
            self._channel_switch_btn.hide()
            return
        geo = self._select_btn.geometry()
        x = geo.right() + 4
        y = geo.top() + (geo.height() - 28) // 2
        self._channel_switch_btn.move(x, y)
        self._channel_switch_btn.show()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self._update_switch_btn_position)

    def _on_switch_channel(self, channel: str) -> None:
        """手动切换到指定渠道。"""
        self.channel_switch_requested.emit(channel)

    def _on_channel_changed(self, index: int) -> None:
        channel = self._channel_combo.currentData()
        self._update_channel_visibility(channel)
        self._test_result_label.clear()

    def _on_download_model(self) -> None:
        """开发模式运行下载脚本；安装版提示使用独立的本地翻译模型安装包。"""
        if getattr(sys, "frozen", False):
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(
                self,
                "获取本地翻译模型",
                "本地翻译模型由独立的安装包提供。\n\n"
                "请运行 RealTimeTranslate 本地翻译模型安装包，"
                "安装完成后点击「检查模型」。",
            )
            return

        import subprocess
        try:
            script_dir = _os.path.join(PLUGINS_DIR, "local_translator")
            script_path = _os.path.join(script_dir, "download_model.py")
            if _os.path.isfile(script_path):
                subprocess.Popen(
                    [sys.executable, script_path],
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
                self._test_result_label.setStyleSheet("color: #27ae60; font-size: 11px;")
                self._test_result_label.setText("正在下载模型，请查看新打开的控制台窗口...")
            else:
                raise FileNotFoundError(script_path)
        except Exception as e:
            from PySide6.QtWidgets import QApplication, QMessageBox
            cmd = "python plugins/local_translator/download_model.py"
            QApplication.clipboard().setText(cmd)
            QMessageBox.information(
                self,
                "下载模型",
                f"请手动在项目目录中运行以下命令:\n\n  {cmd}\n\n"
                f"（命令已复制到剪贴板）\n\n"
                f"错误: {e}",
            )

    def _on_verify_plugin_model(self) -> None:
        """检查插件模型是否就绪。"""
        self._refresh_plugin_model_status()

    def _refresh_plugin_model_status(self) -> None:
        """刷新插件模型状态标签。"""
        channel = self._channel_combo.currentData()
        if not is_plugin_channel(channel):
            return

        try:
            from translators.translator import create_translator
            translator = create_translator(channel, {})
            if translator.validate_credentials():
                self._plugin_model_status.setText("模型状态：✓ 已就绪")
                self._plugin_model_status.setStyleSheet(
                    "color: #27ae60; font-size: 12px; border: none; background: transparent;"
                )
            else:
                self._plugin_model_status.setText("模型状态：✗ 未下载")
                self._plugin_model_status.setStyleSheet(
                    "color: #e74c3c; font-size: 12px; border: none; background: transparent;"
                )
        except Exception as e:
            self._plugin_model_status.setText(f"模型状态：检查失败 ({e})")
            self._plugin_model_status.setStyleSheet(
                "color: #e74c3c; font-size: 12px; border: none; background: transparent;"
            )

    def _collect_settings(self) -> dict:
        active_channel = self._channel_combo.currentData()
        is_plugin = is_plugin_channel(active_channel)

        settings: dict = {
            "translation.active_channel": active_channel,
            "translation.auto_switch_channel": self._auto_switch_cb.isChecked(),
            "general.ocr_interval_ms": self._ocr_interval.value(),
            "general.ocr_languages": self._collect_languages(),
            "general.ocr_preprocessing": self._ocr_preprocessing.isChecked(),
            "result_window.font_size": self._font_size.value(),
            "result_window.bg_color": self._bg_color,
            "result_window.fg_color": self._fg_color,
            "result_window.opacity": self._opacity,
            "result_window.show_source_text": self._show_source.isChecked(),
            "hotkeys.enabled": self._hotkey_enabled_cb.isChecked(),
            "hotkeys.select_region": self._select_region_key.key_combo(),
            "hotkeys.start_stop": self._start_stop_key.key_combo(),
        }

        # 插件渠道：不收集 API 凭证（插件不需要持久化到 config.json）
        if not is_plugin:
            settings["translation.channels"] = {
                "youdao": {
                    "app_key": self._youdao_app_key.text(),
                    "app_secret": self._youdao_app_secret.text(),
                    "enabled": True,
                },
                "baidu": {
                    "app_id": self._baidu_app_id.text(),
                    "app_secret": self._baidu_app_secret.text(),
                    "enabled": True,
                },
                "ali": {
                    "access_key_id": self._ali_key.text(),
                    "access_key_secret": self._ali_secret.text(),
                    "enabled": True,
                },
                "tencent": {
                    "secret_id": self._tx_secret_id.text(),
                    "secret_key": self._tx_secret_key.text(),
                    "enabled": True,
                },
                "niutrans": {
                    "api_key": self._niu_api_key.text(),
                    "enabled": True,
                },
            }

        return settings

    def _collect_languages(self) -> list[str]:
        langs = []
        if self._ocr_chinese.isChecked():
            langs.append("chi_sim")
        if self._ocr_english.isChecked():
            langs.append("eng")
        return langs or ["eng"]

    def _apply_settings(self) -> None:
        if not self._settings:
            return
        for key, value in self._collect_settings().items():
            self._settings.set(key, value)

    def _on_test_connection(self) -> None:
        channel = self._channel_combo.currentData()

        # 插件渠道：检查模型是否可用
        if is_plugin_channel(channel):
            try:
                from translators.translator import create_translator
                translator = create_translator(channel, {})
                if translator.validate_credentials():
                    self._test_result_label.setStyleSheet("color: #27ae60; font-size: 11px;")
                    self._test_result_label.setText("✓ 模型已就绪")
                    self.channel_verified.emit(channel)
                else:
                    self._test_result_label.setStyleSheet("color: #e74c3c; font-size: 11px;")
                    self._test_result_label.setText("✗ 模型未下载，请点击「下载模型」按钮")
            except Exception as e:
                self._test_result_label.setStyleSheet("color: #e74c3c; font-size: 11px;")
                self._test_result_label.setText(f"模型检查失败: {e}")
            return

        # 在线渠道：检查 API 凭证
        missing_msg: dict[str, tuple[list[str], str]] = {
            "youdao": ([self._youdao_app_key.text(), self._youdao_app_secret.text()],
                        "App Key 和 Secret 不能为空"),
            "baidu": ([self._baidu_app_id.text(), self._baidu_app_secret.text()],
                       "App ID 和 Secret Key 不能为空"),
            "ali": ([self._ali_key.text(), self._ali_secret.text()],
                     "AccessKey ID 和 Secret 不能为空"),
            "tencent": ([self._tx_secret_id.text(), self._tx_secret_key.text()],
                         "SecretId 和 SecretKey 不能为空"),
            "niutrans": ([self._niu_api_key.text()],
                          "API Key 不能为空"),
        }
        check = missing_msg.get(channel)
        if check and not all(check[0]):
            self._test_result_label.setStyleSheet("color: #e74c3c; font-size: 11px;")
            self._test_result_label.setText(check[1])
            return

        self._apply_settings()
        try:
            from translators.translator import create_translator
            temp_config = {
                "channels": {channel: self._collect_settings()["translation.channels"][channel]},
                "request_timeout_sec": 5,
            }
            translator = create_translator(channel, temp_config)
            translator.translate("Hello", "en", "zh")
            self._test_result_label.setStyleSheet("color: #27ae60; font-size: 11px;")
            self._test_result_label.setText("✓ 连接成功")
            self.channel_verified.emit(channel)
        except Exception as e:
            self._test_result_label.setStyleSheet("color: #e74c3c; font-size: 11px;")
            self._test_result_label.setText(f"连接失败: {e}")

    def trigger_select_region(self) -> None:
        """公开方法：触发区域选择（供热键回调使用）。"""
        if self._start_stop_btn.text() == "停止翻译":
            return  # 翻译运行中不允许重新选择区域
        if self._selectors:
            return  # 选择进行中，忽略重复触发
        self._on_select_region()

    def _on_select_region(self) -> None:
        if self._selectors:
            return
        self._pre_select_state = (self.isVisible(), self.isMinimized())
        self._selectors = []
        try:
            for screen in QApplication.screens():
                selector = RegionSelector(screen)
                selector.region_selected.connect(self._on_region_selected)
                selector.selection_cancelled.connect(self._on_selection_cancelled)
                self._selectors.append(selector)
            # 选择器创建完成后再隐藏主窗口，避免创建失败时主窗口消失
            if self.isVisible():
                self.hide()
            for selector in self._selectors:
                selector.show()
                selector.raise_()

            # 将焦点交给鼠标所在屏幕的选择器，便于直接使用 Esc / Enter
            focus_screen = (
                QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            )
            target = None
            if focus_screen is not None:
                for selector in self._selectors:
                    if selector.geometry() == focus_screen.geometry():
                        target = selector
                        break
            if target is None and self._selectors:
                target = self._selectors[0]
            if target is not None:
                target.activateWindow()
                target.setFocus()
        except Exception:
            import logging
            import traceback
            logging.getLogger(__name__).error(
                "RegionSelector 创建失败:\n%s", traceback.format_exc()
            )
            self._close_selectors()
            self._restore_after_selection(confirmed=False)

    def _restore_after_selection(self, confirmed: bool) -> None:
        """恢复主窗口：确认后总是显示；取消时恢复选择前的显示/最小化状态。"""
        visible, minimized = self._pre_select_state or (True, False)
        self._pre_select_state = None
        if confirmed:
            self.show_and_activate()
        elif visible:
            if minimized:
                self.showMinimized()
            else:
                self.show_and_activate()

    def _close_selectors(self) -> None:
        selectors = self._selectors
        self._selectors = []
        for selector in selectors:
            try:
                selector.region_selected.disconnect(self._on_region_selected)
                selector.selection_cancelled.disconnect(self._on_selection_cancelled)
            except (TypeError, RuntimeError):
                pass
            try:
                selector.close()
            except RuntimeError:
                pass

    def _on_region_selected(self, rect: QRect) -> None:
        self._restore_after_selection(confirmed=True)
        self._close_selectors()
        self._region = rect
        self._region_info_label.setText(
            f"区域: ({rect.x()}, {rect.y()}) {rect.width()}x{rect.height()}"
        )
        self._update_start_btn_state()
        self.region_selected.emit(rect)

    def set_region(self, rect: QRect) -> None:
        """从配置恢复区域（设置区域、更新标签、更新按钮状态，不发射信号避免重复保存）。"""
        self._region = rect
        self._region_info_label.setText(
            f"区域: ({rect.x()}, {rect.y()}) {rect.width()}x{rect.height()}"
        )
        self._update_start_btn_state()

    def _on_selection_cancelled(self) -> None:
        self._restore_after_selection(confirmed=False)
        self._close_selectors()

    def _on_start_stop(self) -> None:
        if self._start_stop_btn.text() == "开始翻译":
            self._start_stop_btn.setText("停止翻译")
            self._select_btn.setEnabled(False)
            self.start_clicked.emit()
        else:
            self._start_stop_btn.setText("开始翻译")
            self._select_btn.setEnabled(True)
            self.stop_clicked.emit()

    def set_running(self, running: bool) -> None:
        if running:
            self._start_stop_btn.setText("停止翻译")
            self._select_btn.setEnabled(False)
        else:
            self._start_stop_btn.setText("开始翻译")
            self._select_btn.setEnabled(True)

    def set_running_enabled(self, enabled: bool) -> None:
        """设置开始/停止按钮是否可用（模型加载期间禁用按钮并显示加载动画）。"""
        self._model_ready = enabled
        if not enabled:
            self._spinner.position_on_button(margin_right=10)
            self._spinner.start()
        else:
            self._spinner.stop()
        self._update_start_btn_state()

    def _update_start_btn_state(self) -> None:
        """根据模型就绪状态更新开始按钮可用性。"""
        self._start_stop_btn.setEnabled(self._model_ready)

    @property
    def selected_region(self) -> QRect | None:
        return self._region

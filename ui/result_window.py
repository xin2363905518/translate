from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.result_entry import ResultEntry
from utils.constants import (
    EDGE_MARGIN,
    ENTRY_SPACING,
    MAX_VISIBLE_ENTRIES,
    MAX_WINDOW_HEIGHT,
    MIN_ENTRY_HEIGHT,
)


class ResultWindow(QWidget):
    """翻译结果悬浮窗 — 底部堆叠式 Toast。

    窗口本身完全透明，每个翻译条目是独立的圆角气泡，
    新条目从底部推入，旧条目依次上移。
    """

    stop_requested = Signal()
    resized_by_user = Signal(int, int)  # width, height — 用户拖动边框缩放后发射

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(180, 60)
        self.resize(360, 200)

        self._drag_start: QPoint | None = None
        self._resize_edge: str | None = None
        self._pinned = True
        self._bg_color = "#c8dcf0"
        self._fg_color = "#1a1a1a"
        self._font_size = 16
        self._opacity = 0.85
        self._show_source_text = False
        self._max_visible_entries = MAX_VISIBLE_ENTRIES

        # ── 右上角浮动按钮 ──
        self._pin_btn = QPushButton("\U0001f4cc")
        self._pin_btn.setFixedSize(22, 22)
        self._pin_btn.setFlat(True)
        self._pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_btn.setToolTip("置顶")
        self._pin_btn.clicked.connect(self._on_pin_toggled)

        self._close_btn = QPushButton("✕")
        self._close_btn.setFixedSize(22, 22)
        self._close_btn.setFlat(True)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setToolTip("停止翻译")
        self._close_btn.clicked.connect(self.stop_requested.emit)

        # ── 通知标签 ──
        self._notify_label = QLabel()
        self._notify_label.setStyleSheet(
            "color: #e67e22; font-size: 12px; padding: 2px 6px; background: transparent;"
        )
        self._notify_label.hide()
        self._notify_timer = QTimer(self)
        self._notify_timer.setSingleShot(True)
        self._notify_timer.timeout.connect(self._notify_label.hide)

        # ── 按钮栏（浮动在顶部） ──
        btn_bar = QHBoxLayout()
        btn_bar.setContentsMargins(0, 0, 2, 0)
        btn_bar.setSpacing(2)
        btn_bar.addWidget(self._notify_label)
        btn_bar.addStretch()
        btn_bar.addWidget(self._pin_btn)
        btn_bar.addWidget(self._close_btn)

        # ── 条目容器：顶部 stretch 将条目推到底部 ──
        self._entries_widget = QWidget()
        self._entries_widget.setStyleSheet("background: transparent;")
        self._entries_layout = QVBoxLayout(self._entries_widget)
        self._entries_layout.setContentsMargins(0, 0, 0, 0)
        self._entries_layout.setSpacing(ENTRY_SPACING)
        # 顶部 stretch：把条目推到底部堆叠
        self._entries_layout.addStretch()

        # ── 主布局 ──
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 4)
        layout.setSpacing(4)
        layout.addLayout(btn_bar)
        layout.addWidget(self._entries_widget)

        self._entries: list[ResultEntry] = []

        self.setMouseTracking(True)
        self._entries_widget.installEventFilter(self)
        self._apply_button_styles()

    # ─── 条目管理 ─────────────────────────────

    def add_entry(
        self,
        seq_id: int,
        source_text: str,
        translated: str | None = None,
    ) -> None:
        """添加新的翻译条目（Toast 气泡），从底部推入。"""
        entry = ResultEntry(
            seq_id=seq_id,
            source_text=source_text,
            fg_color=self._fg_color,
            bg_color=self._bg_color,
            opacity=self._opacity,
            font_size=self._font_size,
            show_source=self._show_source_text,
        )
        if translated is not None:
            entry.set_translation(translated)

        # 插入到 stretch 之前（底部）
        self._entries_layout.insertWidget(
            self._entries_layout.count() - 1, entry
        )
        self._entries.append(entry)

        # 超出限制：移除最老的（顶部）
        while len(self._entries) > self._max_visible_entries:
            old = self._entries.pop(0)
            old.deleteLater()

        self._adjust_height()

    def update_entry_translation(self, seq_id: int, text: str) -> None:
        """更新指定序号的条目译文。一个 seq_id 可能对应多个展示条目。"""
        for entry in self._entries:
            if entry.seq_id == seq_id:
                entry.set_translation(text)

    def clear_entries(self) -> None:
        """清空所有条目。"""
        for entry in self._entries:
            entry.deleteLater()
        self._entries.clear()

    def update_content(self, ocr_text: str, translation: str) -> None:
        """预览模式：清空并显示一条静态条目。兼容旧接口。"""
        self.clear_entries()
        entry = ResultEntry(
            seq_id=0,
            source_text=ocr_text,
            fg_color=self._fg_color,
            bg_color=self._bg_color,
            opacity=self._opacity,
            font_size=self._font_size,
            show_source=self._show_source_text,
        )
        entry.set_translation(translation)
        self._entries_layout.insertWidget(
            self._entries_layout.count() - 1, entry
        )
        self._entries.append(entry)
        self._adjust_height()

    def show_notification(self, text: str, duration_ms: int = 5000) -> None:
        """在标题栏显示临时通知，自动消失。"""
        self._notify_label.setText(text)
        self._notify_label.show()
        self._notify_timer.start(duration_ms)

    # ─── 外观设置 ─────────────────────────────

    def set_max_visible_entries(self, n: int) -> None:
        self._max_visible_entries = max(1, n)
        while len(self._entries) > self._max_visible_entries:
            old = self._entries.pop(0)
            old.deleteLater()
        self._adjust_height()

    def set_show_source(self, visible: bool) -> None:
        self._show_source_text = visible
        for entry in self._entries:
            entry.set_show_source(visible)

    def set_font_size(self, size: int) -> None:
        self._font_size = size
        for entry in self._entries:
            entry.set_font_size(size)

    def set_colors(self, fg: str, bg: str) -> None:
        self._fg_color = fg
        self._bg_color = bg
        for entry in self._entries:
            entry.set_colors(fg, bg, self._opacity)

    def set_opacity(self, opacity: float) -> None:
        self._opacity = opacity
        for entry in self._entries:
            entry.set_colors(self._fg_color, self._bg_color, opacity)

    def apply_settings(self, settings: dict) -> None:
        if settings.get("bg_color"):
            self._bg_color = settings["bg_color"]
        if settings.get("fg_color"):
            self._fg_color = settings["fg_color"]
        if settings.get("font_size"):
            self._font_size = settings["font_size"]
        if settings.get("opacity") is not None:
            self._opacity = settings["opacity"]
        if "show_source_text" in settings:
            self._show_source_text = settings["show_source_text"]
        self.set_show_source(self._show_source_text)
        self._apply_button_styles()
        # 更新已有条目
        for entry in self._entries:
            entry.set_colors(self._fg_color, self._bg_color, self._opacity)
        if settings.get("x") is not None:
            self.move(settings["x"], settings["y"])
        if settings.get("width"):
            self.resize(settings["width"], settings["height"])

    def get_state(self) -> dict:
        return {
            "x": self.x(), "y": self.y(),
            "width": self.width(), "height": self.height(),
            "font_size": self._font_size,
            "bg_color": self._bg_color,
            "fg_color": self._fg_color,
            "opacity": self._opacity,
        }

    # ─── 内部方法 ─────────────────────────────

    def _adjust_height(self) -> None:
        """根据条目数自动调整窗口高度，底边固定向上延伸。"""
        if not self._entries:
            return

        entry_heights = sum(e.sizeHint().height() for e in self._entries)
        spacing_total = ENTRY_SPACING * (len(self._entries) - 1) if len(self._entries) > 1 else 0
        # 条目总高 + 按钮栏(~26px) + 布局边距
        total = entry_heights + spacing_total + 30

        # 至少能显示一个条目
        total = max(MIN_ENTRY_HEIGHT + 30, total)
        total = min(total, MAX_WINDOW_HEIGHT)

        old_bottom = self.geometry().bottom()
        self.resize(self.width(), total)
        # 底边固定不动
        self.move(self.x(), old_bottom - total)

    def eventFilter(self, obj, event) -> bool:
        """将 _entries_widget 空白区域的鼠标事件转发给 ResultWindow。

        当事件落在 ResultEntry 子控件上时放行（由 ResultEntry 自行转发），
        落在 stretch 空白区域时转发给 ResultWindow 以支持拖拽和缩放。
        """
        if obj is self._entries_widget:
            etype = event.type()
            if etype in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                         QEvent.Type.MouseButtonRelease):
                pos = event.position().toPoint()
                child = obj.childAt(pos)
                if child:
                    # 点击在条目上 → 放行，让 ResultEntry 自行转发
                    return False
                # 空白区域 → 将坐标映射到 ResultWindow 再转发
                local = self.mapFromGlobal(event.globalPosition().toPoint())
                mapped = QMouseEvent(
                    etype, local, event.globalPosition(),
                    event.button(), event.buttons(), event.modifiers(),
                )
                if etype == QEvent.Type.MouseButtonPress:
                    self.mousePressEvent(mapped)
                elif etype == QEvent.Type.MouseMove:
                    self.mouseMoveEvent(mapped)
                elif etype == QEvent.Type.MouseButtonRelease:
                    self.mouseReleaseEvent(mapped)
                return True
        return super().eventFilter(obj, event)

    def _apply_button_styles(self) -> None:
        btn_style = f"""
            QPushButton {{ border: none; background: rgba(0,0,0,0.08); color: {self._fg_color};
                           font-size: 11px; border-radius: 4px; }}
            QPushButton:hover {{ background: rgba(0,0,0,0.18); }}
        """
        self._pin_btn.setStyleSheet(btn_style)
        self._close_btn.setStyleSheet(btn_style.replace(
            "QPushButton:hover { background: rgba(0,0,0,0.18); }",
            "QPushButton:hover { background: #e74c3c; color: white; }"
        ))

    # ─── 置顶切换 ─────────────────────────────

    def _on_pin_toggled(self) -> None:
        self._pinned = not self._pinned
        self._pin_btn.setText("\U0001f4cc" if self._pinned else "\U0001f4cd")
        flags = self.windowFlags()
        if self._pinned:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.show()

    # ─── 拖拽 / 缩放 ──────────────────────────

    def _detect_edge(self, pos: QPoint) -> str | None:
        x, y, w, h = pos.x(), pos.y(), self.width(), self.height()
        edges = []
        if x <= EDGE_MARGIN:
            edges.append("left")
        if x >= w - EDGE_MARGIN:
            edges.append("right")
        if y <= EDGE_MARGIN:
            edges.append("top")
        if y >= h - EDGE_MARGIN:
            edges.append("bottom")
        return "_".join(edges) if edges else None

    def _edge_cursor(self, edge: str | None) -> Qt.CursorShape:
        cursors = {
            "left": Qt.CursorShape.SizeHorCursor,
            "right": Qt.CursorShape.SizeHorCursor,
            "top": Qt.CursorShape.SizeVerCursor,
            "bottom": Qt.CursorShape.SizeVerCursor,
            "top_left": Qt.CursorShape.SizeFDiagCursor,
            "bottom_right": Qt.CursorShape.SizeFDiagCursor,
            "top_right": Qt.CursorShape.SizeBDiagCursor,
            "bottom_left": Qt.CursorShape.SizeBDiagCursor,
        }
        return cursors.get(edge or "", Qt.CursorShape.ArrowCursor)

    def _is_on_button(self, pos: QPoint) -> bool:
        return (self._pin_btn.geometry().contains(pos) or
                self._close_btn.geometry().contains(pos))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._is_on_button(pos):
                super().mousePressEvent(event)
                return
            edge = self._detect_edge(pos)
            if edge:
                self._resize_edge = edge
                self._drag_start = event.globalPosition().toPoint()
            else:
                self._resize_edge = None
                self._drag_start = event.globalPosition().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()
        if self._resize_edge and self._drag_start:
            delta = event.globalPosition().toPoint() - self._drag_start
            geo = self.geometry()
            if "right" in self._resize_edge:
                geo.setWidth(max(180, geo.width() + delta.x()))
            if "bottom" in self._resize_edge:
                geo.setHeight(max(60, geo.height() + delta.y()))
            if "left" in self._resize_edge:
                new_x = geo.x() + delta.x()
                new_w = geo.width() - delta.x()
                if new_w >= 180:
                    geo.setX(new_x)
                    geo.setWidth(new_w)
            if "top" in self._resize_edge:
                new_y = geo.y() + delta.y()
                new_h = geo.height() - delta.y()
                if new_h >= 60:
                    geo.setY(new_y)
                    geo.setHeight(new_h)
            self.setGeometry(geo)
            self._drag_start = event.globalPosition().toPoint()
        elif self._drag_start and not self._resize_edge:
            delta = event.globalPosition().toPoint() - self._drag_start
            self.move(self.pos() + delta)
            self._drag_start = event.globalPosition().toPoint()
        else:
            if not self._is_on_button(pos):
                self.setCursor(self._edge_cursor(self._detect_edge(pos)))
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        was_resizing = self._resize_edge is not None
        self._resize_edge = None
        self._drag_start = None
        if was_resizing:
            self.resized_by_user.emit(self.width(), self.height())
        super().mouseReleaseEvent(event)

    # ─── 右键菜单 ─────────────────────────────

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: white; color: #333; border: 1px solid #d0d0d0; }"
            "QMenu::item:selected { background: #e8f4fd; }"
        )
        larger = menu.addAction("增大字体")
        larger.triggered.connect(lambda: self._change_font(2))
        smaller = menu.addAction("减小字体")
        smaller.triggered.connect(lambda: self._change_font(-2))
        menu.addSeparator()
        reset_pos = menu.addAction("重置位置")
        reset_pos.triggered.connect(self._on_reset_position)
        menu.exec(event.globalPos())

    def _change_font(self, delta: int) -> None:
        self._font_size = max(8, self._font_size + delta)
        for entry in self._entries:
            entry.set_font_size(self._font_size)

    def _on_reset_position(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            center = screen.geometry().center()
            self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)

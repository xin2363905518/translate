from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTimer,
    Signal,
)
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
    FIXED_ENTRY_HEIGHT,
    MAX_VISIBLE_ENTRIES,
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
        # 固定窗口高度：最多展示 MAX_VISIBLE_ENTRIES 条，窗口本身不缩放
        # 条目内容在窗口内自然滚动，超出部分被窗口边界裁剪
        self.setMinimumSize(180, 60)
        # 固定窗口高度 = 5 条固定条目 + 间距 + 按钮栏 + 内外边距
        # 非条目区域 = top(2) + btn_bar(~22) + spacing(4) + bottom(4) = 32px
        fixed_h = (
            FIXED_ENTRY_HEIGHT * MAX_VISIBLE_ENTRIES
            + ENTRY_SPACING * (MAX_VISIBLE_ENTRIES - 1)
            + 32  # 按钮栏(~22px) + 布局边距 + 间距
        )
        self.resize(360, fixed_h)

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

        # ── 条目容器：条目从上到下排列，整体上滚动画 ──
        self._entries_widget = QWidget()
        self._entries_widget.setStyleSheet("background: transparent;")
        self._entries_layout = QVBoxLayout(self._entries_widget)
        self._entries_layout.setContentsMargins(0, 0, 0, 0)
        self._entries_layout.setSpacing(ENTRY_SPACING)
        # 无 stretch：条目自然从上到下排列，超出窗口部分被裁剪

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
        """添加新的翻译条目，新条目从底部推入，整列向上滚动。"""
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

        # 追加到列表末尾（底部）
        self._entries_layout.addWidget(entry)
        self._entries.append(entry)

        # 入场动画
        entry.fade_in(250)

        # 超出限制：整列向上滚动，最顶条目被窗口上边框裁剪吞没
        while len(self._entries) > self._max_visible_entries:
            self._animate_scroll_up()

        # 条目未满时垂直居中
        self._rebalance_entries()

    def update_entry_translation(self, seq_id: int, text: str) -> None:
        """更新指定序号的条目译文。一个 seq_id 可能对应多个展示条目。"""
        for entry in self._entries:
            if entry.seq_id == seq_id:
                entry.set_translation(text)

    def has_entry_for_seq(self, seq_id: int) -> bool:
        """检查是否已有指定 seq_id 的展示条目。"""
        return any(e.seq_id == seq_id for e in self._entries)

    def clear_entries(self) -> None:
        """清空所有条目，重置偏移。"""
        for entry in self._entries:
            self._entries_layout.removeWidget(entry)
            entry.hide()
            entry.deleteLater()
        self._entries.clear()
        # 重置滚动偏移
        m = self._entries_layout.contentsMargins()
        self._entries_layout.setContentsMargins(m.left(), 0, m.right(), m.bottom())
        # 清空后无需居中，但统一清理
        self._rebalance_entries()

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
        self._entries_layout.addWidget(entry)
        self._entries.append(entry)
        self._rebalance_entries()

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
        # 窗口固定，条目自动在布局中重排
        self._rebalance_entries()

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
            # 只恢复宽度，不覆盖高度 — 高度由 FIXED_ENTRY_HEIGHT 计算得出
            self.resize(settings["width"], self.height())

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

    def _rebalance_entries(self) -> None:
        """条目未满时垂直居中，避免顶部拥挤 + 底部大片空白。

        当条目数 < MAX_VISIBLE_ENTRIES 时，上边缘和下边缘等距留白；
        条目数达到 5 条时 topMargin=0，窗口完全填满无空隙。
        """
        n = len(self._entries)
        if n == 0:
            return
        entries_h = self._entries_widget.height()
        content_h = n * FIXED_ENTRY_HEIGHT + (n - 1) * ENTRY_SPACING
        extra = max(0, entries_h - content_h)
        top_margin = extra // 2
        bottom_margin = extra - top_margin
        m = self._entries_layout.contentsMargins()
        self._entries_layout.setContentsMargins(
            m.left(), top_margin, m.right(), bottom_margin
        )

    def _animate_scroll_up(self) -> None:
        """整体上滚动画 — 每个条目独立向上平移。

        1. 最旧条目从布局移除，向上滑出被窗口上边界裁剪
        2. 其余条目脱离布局转为自由浮动，各自独立向上平移一个条目高度
        3. 动画完成后重新放回布局，恢复布局管理
        """
        if not self._entries:
            return

        old = self._entries.pop(0)
        remaining = list(self._entries)
        scroll_h = FIXED_ENTRY_HEIGHT + ENTRY_SPACING

        # 仅剩一条 → 直接渐隐删除，无滚动
        if not remaining:
            old.fade_out(duration_ms=100, on_finished=old.deleteLater)
            return

        # 1. ★ 先记录所有条目的原始位置（布局尚未被破坏）
        old_start = old.pos()
        start_positions = {e: e.pos() for e in remaining}

        # 2. 再统一从布局移除 — 一次 reflow，无中间态
        self._entries_layout.removeWidget(old)
        for entry in remaining:
            self._entries_layout.removeWidget(entry)

        # 3. 恢复到原始位置（removeWidget 后位置应不变，冗余设置以防万一）
        old.move(old_start)
        for entry, pos in start_positions.items():
            entry.move(pos)

        # ── 构建并行动画组 ──
        group = QParallelAnimationGroup(self)

        # 4a. 剩余条目各自向上平移 scroll_h
        for entry in remaining:
            start_pos = start_positions[entry]
            end_pos = QPoint(start_pos.x(), start_pos.y() - scroll_h)
            anim = QPropertyAnimation(entry, b"pos", self)
            anim.setDuration(210)  # 减半 420→210
            anim.setStartValue(start_pos)
            anim.setEndValue(end_pos)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            group.addAnimation(anim)

        # 4b. 隐藏旧条目（避免 pos 动画将其移到窗口透明区域外时，
        #     不透明背景渲染为白色矩形闪烁）。剩余条目上滑即实现滚动效果。
        old.hide()

        # 5. 动画完成 → 清理旧条目 + 恢复布局管理
        def _on_scroll_finished() -> None:
            old.deleteLater()
            for entry in remaining:
                self._entries_layout.addWidget(entry)
            self._rebalance_entries()

        group.finished.connect(_on_scroll_finished)
        group.start()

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

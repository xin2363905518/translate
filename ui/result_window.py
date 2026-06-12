from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

EDGE_MARGIN = 5
CORNER_RADIUS = 8


class ResultWindow(QWidget):
    stop_requested = Signal()  # 关闭按钮 → 停止翻译

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(200, 80)
        self.resize(400, 220)

        self._drag_start: QPoint | None = None
        self._resize_edge: str | None = None
        self._pinned = True
        self._bg_color = "#c8dcf0"
        self._fg_color = "#1a1a1a"
        self._font_size = 16
        self._opacity = 0.85

        # 右上角浮动按钮
        self._pin_btn = QPushButton("📌")
        self._pin_btn.setFixedSize(24, 24)
        self._pin_btn.setFlat(True)
        self._pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_btn.setToolTip("置顶")
        self._pin_btn.clicked.connect(self._on_pin_toggled)
        self._pin_btn.setStyleSheet("""
            QPushButton { border: none; background: rgba(0,0,0,0.05); color: #666; font-size: 12px; border-radius: 4px; }
            QPushButton:hover { background: rgba(0,0,0,0.12); }
        """)

        self._close_btn = QPushButton("✕")
        self._close_btn.setFixedSize(24, 24)
        self._close_btn.setFlat(True)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setToolTip("停止翻译")
        self._close_btn.clicked.connect(self.stop_requested.emit)
        self._close_btn.setStyleSheet("""
            QPushButton { border: none; background: rgba(0,0,0,0.05); color: #666; font-size: 14px; border-radius: 4px; }
            QPushButton:hover { background: #e74c3c; color: white; }
        """)

        # 通知标签
        self._notify_label = QLabel()
        self._notify_label.setStyleSheet("color: #e67e22; font-size: 12px; padding: 2px 6px; background: transparent;")
        self._notify_label.hide()
        self._notify_timer = QTimer(self)
        self._notify_timer.setSingleShot(True)
        self._notify_timer.timeout.connect(self._notify_label.hide)

        # 按钮栏
        btn_bar = QHBoxLayout()
        btn_bar.setContentsMargins(0, 4, 4, 0)
        btn_bar.setSpacing(2)
        btn_bar.addWidget(self._notify_label)
        btn_bar.addStretch()
        btn_bar.addWidget(self._pin_btn)
        btn_bar.addWidget(self._close_btn)

        # 内容区
        self._ocr_label = QLabel()
        self._ocr_label.setWordWrap(True)
        self._ocr_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._ocr_label.hide()

        self._divider = QFrame()
        self._divider.setFrameShape(QFrame.Shape.HLine)
        self._divider.hide()

        self._translation_label = QLabel("等待翻译...")
        self._translation_label.setWordWrap(True)
        self._translation_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._translation_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )

        self._content_widget = QWidget()
        self._content_widget.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(self._content_widget)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(4)
        content_layout.addWidget(self._ocr_label)
        content_layout.addWidget(self._divider)
        content_layout.addWidget(self._translation_label)
        # 底部弹簧：内容少时不会撑满滚动区
        content_layout.addStretch()

        self._scroll_area = QScrollArea()
        self._scroll_area.setWidget(self._content_widget)
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll_area.setStyleSheet("""
            QScrollArea { background: transparent; border: none; }
            QScrollBar:vertical {
                background: rgba(0,0,0,0.05); width: 6px; border-radius: 3px;
            }
            QScrollBar::handle:vertical {
                background: rgba(0,0,0,0.25); border-radius: 3px; min-height: 30px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 10)
        layout.setSpacing(0)
        layout.addLayout(btn_bar)
        layout.addWidget(self._scroll_area)

        self.setMouseTracking(True)
        self._refresh_style()

    def _refresh_style(self) -> None:
        self._translation_label.setFont(QFont("Microsoft YaHei", self._font_size))
        self._translation_label.setStyleSheet(
            f"color: {self._fg_color}; font-size: {self._font_size}px; padding: 4px 8px; background: transparent;"
        )
        self._ocr_label.setStyleSheet(
            f"color: {self._fg_color}; font-size: 13px; padding: 4px 8px; background: transparent; opacity: 0.6;"
        )
        self._divider.setStyleSheet(f"color: {self._fg_color}; opacity: 0.3;")
        self._pin_btn.setStyleSheet(f"""
            QPushButton {{ border: none; background: rgba(0,0,0,0.05); color: {self._fg_color}; font-size: 12px; border-radius: 4px; opacity: 0.7; }}
            QPushButton:hover {{ background: rgba(0,0,0,0.12); opacity: 1; }}
        """)
        self._close_btn.setStyleSheet(f"""
            QPushButton {{ border: none; background: rgba(0,0,0,0.05); color: {self._fg_color}; font-size: 14px; border-radius: 4px; opacity: 0.7; }}
            QPushButton:hover {{ background: #e74c3c; color: white; opacity: 1; }}
        """)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(self._bg_color)
        bg.setAlphaF(self._opacity)
        border_color = QColor(self._bg_color)
        border_color.setAlpha(255)
        painter.setPen(QPen(border_color, 1))
        painter.setBrush(bg)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5),
                            CORNER_RADIUS, CORNER_RADIUS)
        painter.drawPath(path)

    # ─── 内容更新 ─────────────────────────────

    def update_content(self, ocr_text: str, translation: str) -> None:
        if ocr_text:
            self._ocr_label.setText(f"原文: {ocr_text}")
        self._translation_label.setText(translation)

    def update_ocr_text(self, text: str) -> None:
        self._ocr_label.setText(f"原文: {text}")

    def update_translation(self, text: str) -> None:
        self._translation_label.setText(text)

    # ─── 分块显示 ─────────────────────────────

    def show_ocr_blocks(self, blocks: list[dict]) -> None:
        """多文本块分行显示原文，按 Y 坐标从上到下排列。"""
        lines = [b["text"] for b in blocks]
        self._ocr_label.setText("原文:\n  • " + "\n  • ".join(lines))

    def update_translation_blocks(self, blocks: list[dict]) -> None:
        """多文本块分行显示译文，位置与原文一一对应。"""
        lines = [b.get("translated", "[...]") for b in blocks]
        self._translation_label.setText("译文:\n  • " + "\n  • ".join(lines))

    def set_show_source(self, visible: bool) -> None:
        self._ocr_label.setVisible(visible)
        self._divider.setVisible(visible)

    def show_notification(self, text: str, duration_ms: int = 5000) -> None:
        """在标题栏显示临时通知，自动消失。"""
        self._notify_label.setText(text)
        self._notify_label.show()
        self._notify_timer.start(duration_ms)

    # ─── 外观设置 ─────────────────────────────

    def apply_settings(self, settings: dict) -> None:
        if settings.get("bg_color"):
            self._bg_color = settings["bg_color"]
        if settings.get("fg_color"):
            self._fg_color = settings["fg_color"]
        if settings.get("font_size"):
            self._font_size = settings["font_size"]
        if settings.get("opacity") is not None:
            self._opacity = settings["opacity"]
        self._refresh_style()
        self.set_show_source(settings.get("show_source_text", False))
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

    # ─── 置顶切换 ─────────────────────────────

    def _on_pin_toggled(self) -> None:
        self._pinned = not self._pinned
        self._pin_btn.setText("📌" if self._pinned else "📍")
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
        if edge is None:
            return Qt.CursorShape.ArrowCursor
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
        return cursors.get(edge, Qt.CursorShape.ArrowCursor)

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
                geo.setWidth(max(200, geo.width() + delta.x()))
            if "bottom" in self._resize_edge:
                geo.setHeight(max(80, geo.height() + delta.y()))
            if "left" in self._resize_edge:
                new_x = geo.x() + delta.x()
                new_w = geo.width() - delta.x()
                if new_w >= 200:
                    geo.setX(new_x)
                    geo.setWidth(new_w)
            if "top" in self._resize_edge:
                new_y = geo.y() + delta.y()
                new_h = geo.height() - delta.y()
                if new_h >= 80:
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
                edge = self._detect_edge(pos)
                self.setCursor(self._edge_cursor(edge))
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._resize_edge = None
        self._drag_start = None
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
        self._refresh_style()

    def _on_reset_position(self) -> None:
        screen = QApplication.primaryScreen()
        if screen:
            center = screen.geometry().center()
            self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

EDGE_MARGIN = 6  # 边缘缩放检测宽度
MIN_SIZE = 20


class RegionOverlay(QWidget):
    """在选定区域绘制可交互边框。翻译运行时显示，支持拖拽移动和边缘缩放。"""

    region_changed = Signal(QRect)  # 用户拖拽调整后发出

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._color = QColor("#c8dcf0")
        self._opacity = 0.85
        self._border_width = 2

        # 拖拽状态
        self._drag_start: QPoint | None = None
        self._resize_edge: str | None = None
        self._is_moving = False

    def set_style(self, hex_color: str, opacity: float) -> None:
        self._color = QColor(hex_color)
        self._color.setAlpha(255)
        self._opacity = opacity
        self.update()

    # ─── 绘制 ──────────────────────────────────

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 内部极淡填充：捕获鼠标事件（WA_TranslucentBackground 下透明区不响应鼠标）
        interior = QColor(self._color.red(), self._color.green(), self._color.blue(), 3)
        painter.fillRect(self.rect(), interior)

        # 边框
        pen = QPen(self._color, self._border_width)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inset = self._border_width / 2
        painter.drawRect(QRectF(self.rect()).adjusted(inset, inset, -inset, -inset))

    # ─── 交互检测 ──────────────────────────────

    def _detect_interaction(self, pos: QPoint) -> tuple[str | None, str | None]:
        """检测鼠标位置对应的交互类型。

        Returns:
            (resize_edge | None, "move" | None)
            - resize_edge 非空: 正在边缘/手柄上，应缩放
            - "move": 在选区内部，应移动
            - (None, None): 不在可交互区域
        """
        # 边缘/角落检测（6px 容差，垂直在前以匹配光标映射 key）
        x, y, w, h = pos.x(), pos.y(), self.width(), self.height()
        edges = []
        if y <= EDGE_MARGIN:
            edges.append("top")
        if y >= h - EDGE_MARGIN:
            edges.append("bottom")
        if x <= EDGE_MARGIN:
            edges.append("left")
        if x >= w - EDGE_MARGIN:
            edges.append("right")
        if edges:
            return ("_".join(edges), None)

        # 内部 → 移动
        if self.rect().contains(pos):
            return (None, "move")

        return (None, None)

    @staticmethod
    def _cursor_for_edge(edge: str | None) -> Qt.CursorShape:
        """根据边缘名称返回对应光标形状。"""
        cursors = {
            "left":        Qt.CursorShape.SizeHorCursor,
            "right":       Qt.CursorShape.SizeHorCursor,
            "top":         Qt.CursorShape.SizeVerCursor,
            "bottom":      Qt.CursorShape.SizeVerCursor,
            "top_left":     Qt.CursorShape.SizeFDiagCursor,
            "bottom_right": Qt.CursorShape.SizeFDiagCursor,
            "top_right":    Qt.CursorShape.SizeBDiagCursor,
            "bottom_left":  Qt.CursorShape.SizeBDiagCursor,
        }
        return cursors.get(edge, Qt.CursorShape.ArrowCursor)

    # ─── 鼠标事件 ──────────────────────────────

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            edge, action = self._detect_interaction(pos)
            if edge:
                self._resize_edge = edge
                self._drag_start = event.globalPosition().toPoint()
                event.accept()
                return
            elif action == "move":
                self._is_moving = True
                self._drag_start = event.globalPosition().toPoint()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()

        if self._resize_edge and self._drag_start is not None:
            delta = event.globalPosition().toPoint() - self._drag_start
            geo = self.geometry()
            edge = self._resize_edge
            if "right" in edge:
                geo.setWidth(max(MIN_SIZE, geo.width() + delta.x()))
            if "bottom" in edge:
                geo.setHeight(max(MIN_SIZE, geo.height() + delta.y()))
            if "left" in edge:
                new_x = geo.x() + delta.x()
                new_w = geo.width() - delta.x()
                if new_w >= MIN_SIZE:
                    geo.setX(new_x)
                    geo.setWidth(new_w)
            if "top" in edge:
                new_y = geo.y() + delta.y()
                new_h = geo.height() - delta.y()
                if new_h >= MIN_SIZE:
                    geo.setY(new_y)
                    geo.setHeight(new_h)
            self.setGeometry(geo)
            self._drag_start = event.globalPosition().toPoint()
            event.accept()
            return

        elif self._is_moving and self._drag_start is not None:
            delta = event.globalPosition().toPoint() - self._drag_start
            self.move(self.pos() + delta)
            self._drag_start = event.globalPosition().toPoint()
            event.accept()
            return

        # 非拖拽状态：更新光标
        edge, action = self._detect_interaction(pos)
        if edge:
            self.setCursor(self._cursor_for_edge(edge))
        elif action == "move":
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._resize_edge is not None or self._is_moving:
                self.region_changed.emit(self.geometry())
        self._resize_edge = None
        self._is_moving = False
        self._drag_start = None
        super().mouseReleaseEvent(event)

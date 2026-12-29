from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QScreen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from utils.constants import MIN_REGION_SIZE

EDGE_MARGIN = 6  # 选区边缘/角落的命中容差（逻辑像素）
CLOSE_BTN_SIZE = 32  # 右上角关闭按钮热区（逻辑像素）
CLOSE_BTN_MARGIN = 16


class _ToolbarPopup(QWidget):
    """独立顶层工具栏，避免作为 WA_TranslucentBackground 窗口子 widget 的渲染冲突。"""

    confirmed = Signal()
    cancelled = Signal()
    reselect_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setObjectName("selectorToolbar")
        self.setStyleSheet("""
            QWidget#selectorToolbar {
                background: #2d2d2d;
                border: 1px solid #555;
                border-radius: 6px;
            }
            QWidget#selectorToolbar QPushButton {
                color: #fff;
                background: #444;
                border: none;
                border-radius: 4px;
                padding: 4px 12px;
                font-size: 13px;
            }
            QWidget#selectorToolbar QPushButton:hover {
                background: #555;
            }
            QWidget#selectorToolbar QPushButton#confirmBtn {
                background: #1a73e8;
            }
            QWidget#selectorToolbar QPushButton#confirmBtn:hover {
                background: #1558b0;
            }
            QWidget#selectorToolbar QLabel {
                color: #aaa;
                font-size: 12px;
            }
        """)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(8)

        self._info_label = QLabel()
        layout.addWidget(self._info_label)

        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.cancelled.emit)
        layout.addWidget(cancel_btn)

        reselect_btn = QPushButton("重新选择")
        reselect_btn.clicked.connect(self.reselect_requested.emit)
        layout.addWidget(reselect_btn)

        confirm_btn = QPushButton("确定")
        confirm_btn.setObjectName("confirmBtn")
        confirm_btn.clicked.connect(self.confirmed.emit)
        layout.addWidget(confirm_btn)

    def set_info_text(self, text: str) -> None:
        self._info_label.setText(text)
        self.adjustSize()


class RegionSelector(QWidget):
    region_selected = Signal(QRect)
    selection_cancelled = Signal()

    def __init__(self, screen: QScreen, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._screen = screen
        self._screen_geometry = screen.geometry()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

        self._mask_color = QColor(0, 0, 0, 120)
        self._border_color = QColor(255, 255, 255)
        self._origin: QPoint | None = None
        self._current_rect = QRect()
        self._mode: str | None = None  # None | creating | moving | resizing
        self._resize_edge: str | None = None
        self._drag_start_pos: QPoint | None = None
        self._drag_start_rect = QRect()
        self._confirmed = False
        self._finished = False
        self._toolbar: _ToolbarPopup | None = None

        # 每个显示器使用独立的全屏选择器，选区坐标统一用窗口局部坐标，
        # 避免跨屏窗口在负坐标/不同 DPI 下的坐标换算问题。
        self.setGeometry(self._screen_geometry)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self._mask_color)

        if not self._current_rect.isNull():
            # 用 alpha=1 的黑色填充选区：视觉上近乎全透明，但非零 alpha
            # 才能让选区内部接收鼠标事件（alpha=0 会被 Windows 分层窗口穿透）。
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(self._current_rect, QColor(0, 0, 0, 1))
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            pen = QPen(self._border_color, 2, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(self._current_rect)

            dim_text = f"{self._current_rect.width()} x {self._current_rect.height()}"
            painter.setPen(QColor(255, 255, 255))
            text_x = self._current_rect.left() + 6
            text_y = self._current_rect.top() + 18
            painter.drawText(text_x, text_y, dim_text)

            if self._mode is None and self._confirmed:
                r = self._current_rect
                hs = 8
                painter.setPen(QPen(QColor(255, 255, 255), 2))
                painter.setBrush(QColor(0, 120, 255))
                for c in [
                    QPoint(r.left(), r.top()),
                    QPoint(r.right(), r.top()),
                    QPoint(r.left(), r.bottom()),
                    QPoint(r.right(), r.bottom()),
                    ]:
                    painter.drawRect(c.x() - hs // 2, c.y() - hs // 2, hs, hs)

        # 右上角关闭叉号：白色、无边框、无背景
        close_rect = self._close_button_rect()
        pen = QPen(QColor(255, 255, 255), 2.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inset = 9
        x1 = close_rect.left() + inset
        y1 = close_rect.top() + inset
        x2 = close_rect.right() - inset
        y2 = close_rect.bottom() - inset
        painter.drawLine(QPoint(x1, y1), QPoint(x2, y2))
        painter.drawLine(QPoint(x2, y1), QPoint(x1, y2))

    def mousePressEvent(self, event) -> None:
        pos = self._clamp_to_screen(event.position().toPoint())
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._close_button_rect().contains(pos)
        ):
            self._cancel_selection()
            event.accept()
            return

        if event.button() == Qt.MouseButton.RightButton:
            if self._close_button_rect().contains(pos):
                return
            if (
                self._mode is None
                and self._confirmed
                and not self._current_rect.isNull()
            ):
                if not self._current_rect.contains(pos):
                    self._reset_for_reselect()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        if self._confirmed and not self._current_rect.isNull():
            hit = self._hit_test(pos)
            if hit == "move":
                self._begin_move(pos)
                event.accept()
                return
            if hit is not None:
                self._begin_resize(pos, hit)
                event.accept()
                return
            # 选区外左键：不改变当前选区（需点击“重新选择”或右键选区外）
            event.accept()
            return

        self._begin_create(pos)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        pos = self._clamp_to_screen(event.position().toPoint())
        if self._mode == "creating" and self._origin is not None:
            self._current_rect = QRect(self._origin, pos).normalized()
            self.update()
            return
        if self._mode == "moving" and self._drag_start_pos is not None:
            delta = pos - self._drag_start_pos
            self._current_rect = self._clamp_rect_to_screen(
                self._drag_start_rect.translated(delta)
            )
            self.update()
            return
        if (
            self._mode == "resizing"
            and self._drag_start_pos is not None
            and self._resize_edge is not None
        ):
            delta = pos - self._drag_start_pos
            self._current_rect = self._resize_rect(
                self._drag_start_rect, self._resize_edge, delta
            )
            self.update()
            return
        self._update_cursor(pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._mode is not None:
            mode = self._mode
            self._mode = None
            self._resize_edge = None
            self._origin = None
            self._drag_start_pos = None
            if mode == "creating":
                self._current_rect = self._current_rect.normalized()
                if (
                    self._current_rect.width() >= MIN_REGION_SIZE
                    and self._current_rect.height() >= MIN_REGION_SIZE
                ):
                    self._confirmed = True
                    self._show_toolbar()
                else:
                    self._current_rect = QRect()
                    self._confirmed = False
            else:
                self._confirmed = True
                self._show_toolbar()
            self._update_cursor(event.position().toPoint())
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancel_selection()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if (
                self._confirmed
                and self._mode is None
                and not self._current_rect.isNull()
            ):
                self._confirm_selection()

    def closeEvent(self, event) -> None:
        self._hide_toolbar()
        super().closeEvent(event)
        if not self._finished:
            self._finished = True
            self.selection_cancelled.emit()

    def _show_toolbar(self) -> None:
        self._hide_toolbar()
        self._toolbar = _ToolbarPopup()
        self._toolbar.set_info_text(
            f"{self._current_rect.width()}×{self._current_rect.height()}"
        )
        self._toolbar.confirmed.connect(self._on_toolbar_confirm)
        self._toolbar.reselect_requested.connect(self._on_toolbar_reselect)
        self._toolbar.cancelled.connect(self._on_toolbar_cancel)

        selection = self._global_rect()
        screen = self._screen_geometry
        bar_w = self._toolbar.width()
        bar_h = self._toolbar.height()
        bar_x = selection.right() - bar_w
        bar_y = selection.bottom() + 8
        if bar_y + bar_h > screen.bottom() + 1:
            bar_y = selection.top() - bar_h - 8
        # 限制在当前屏幕范围内；屏幕顶部可能是负坐标
        bar_x = max(screen.left() + 4, min(bar_x, screen.right() + 1 - bar_w - 4))
        bar_y = max(screen.top() + 4, min(bar_y, screen.bottom() + 1 - bar_h - 4))

        self._toolbar.move(bar_x, bar_y)
        self._toolbar.show()

    def _hide_toolbar(self) -> None:
        if self._toolbar:
            self._toolbar.close()
            self._toolbar.deleteLater()
            self._toolbar = None

    def _on_toolbar_confirm(self) -> None:
        self._confirm_selection()

    def _on_toolbar_cancel(self) -> None:
        self._cancel_selection()

    def _cancel_selection(self) -> None:
        if self._finished:
            return
        self._finished = True
        self._hide_toolbar()
        self.selection_cancelled.emit()
        self.close()

    def _confirm_selection(self) -> None:
        if self._finished:
            return
        self._finished = True
        self._hide_toolbar()
        self.region_selected.emit(self._global_rect())
        self.close()

    def _close_button_rect(self) -> QRect:
        return QRect(
            self.width() - CLOSE_BTN_MARGIN - CLOSE_BTN_SIZE,
            CLOSE_BTN_MARGIN,
            CLOSE_BTN_SIZE,
            CLOSE_BTN_SIZE,
        )

    def _on_toolbar_reselect(self) -> None:
        self._reset_for_reselect()

    def _reset_for_reselect(self) -> None:
        """清空当前选区并进入重新框选状态（选择器保持打开）。"""
        self._hide_toolbar()
        self._current_rect = QRect()
        self._confirmed = False
        self._mode = None
        self._resize_edge = None
        self._origin = None
        self._drag_start_pos = None
        self._drag_start_rect = QRect()
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def _begin_create(self, pos: QPoint) -> None:
        self._hide_toolbar()
        self._origin = pos
        self._mode = "creating"
        self._current_rect = QRect(pos, pos)
        self._confirmed = False
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def _begin_move(self, pos: QPoint) -> None:
        self._hide_toolbar()
        self._mode = "moving"
        self._drag_start_pos = pos
        self._drag_start_rect = QRect(self._current_rect)
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def _begin_resize(self, pos: QPoint, edge: str) -> None:
        self._hide_toolbar()
        self._mode = "resizing"
        self._resize_edge = edge
        self._drag_start_pos = pos
        self._drag_start_rect = QRect(self._current_rect)
        self.setCursor(self._cursor_for_hit(edge))

    def _hit_test(self, pos: QPoint) -> str | None:
        """判断鼠标位置：返回边缘/角名、move 或 None（选区外）。"""
        if not self._confirmed or self._current_rect.isNull():
            return None
        r = self._current_rect
        near = r.adjusted(-EDGE_MARGIN, -EDGE_MARGIN, EDGE_MARGIN, EDGE_MARGIN)
        if not near.contains(pos):
            return None
        left = pos.x() <= r.left() + EDGE_MARGIN
        right = pos.x() >= r.right() - EDGE_MARGIN
        top = pos.y() <= r.top() + EDGE_MARGIN
        bottom = pos.y() >= r.bottom() - EDGE_MARGIN
        if top and left:
            return "top_left"
        if top and right:
            return "top_right"
        if bottom and left:
            return "bottom_left"
        if bottom and right:
            return "bottom_right"
        if left:
            return "left"
        if right:
            return "right"
        if top:
            return "top"
        if bottom:
            return "bottom"
        if r.contains(pos):
            return "move"
        return None

    @staticmethod
    def _cursor_for_hit(hit: str | None) -> Qt.CursorShape:
        cursors = {
            "left": Qt.CursorShape.SizeHorCursor,
            "right": Qt.CursorShape.SizeHorCursor,
            "top": Qt.CursorShape.SizeVerCursor,
            "bottom": Qt.CursorShape.SizeVerCursor,
            "top_left": Qt.CursorShape.SizeFDiagCursor,
            "bottom_right": Qt.CursorShape.SizeFDiagCursor,
            "top_right": Qt.CursorShape.SizeBDiagCursor,
            "bottom_left": Qt.CursorShape.SizeBDiagCursor,
            "move": Qt.CursorShape.SizeAllCursor,
        }
        return cursors.get(hit or "", Qt.CursorShape.ArrowCursor)

    def _update_cursor(self, pos: QPoint) -> None:
        if self._close_button_rect().contains(pos):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            return
        if not self._confirmed or self._current_rect.isNull():
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        self.setCursor(self._cursor_for_hit(self._hit_test(pos)))

    def _clamp_to_screen(self, pos: QPoint) -> QPoint:
        """把鼠标位置限制在当前屏幕窗口内。"""
        x = min(max(pos.x(), 0), max(0, self.width() - 1))
        y = min(max(pos.y(), 0), max(0, self.height() - 1))
        return QPoint(x, y)

    def _clamp_rect_to_screen(self, rect: QRect) -> QRect:
        """整体平移矩形的左上角，使其不超出当前屏幕。"""
        max_x = max(0, self.width() - rect.width())
        max_y = max(0, self.height() - rect.height())
        x = min(max(rect.x(), 0), max_x)
        y = min(max(rect.y(), 0), max_y)
        return QRect(x, y, rect.width(), rect.height())

    def _resize_rect(self, base: QRect, edge: str, delta: QPoint) -> QRect:
        """按拖动的边/角计算新矩形，对边/对角固定，并限制最小尺寸与屏幕范围。"""
        left, top, right, bottom = base.left(), base.top(), base.right(), base.bottom()
        max_x = self.width() - 1
        max_y = self.height() - 1
        if "left" in edge:
            left = min(
                max(base.left() + delta.x(), 0),
                right - (MIN_REGION_SIZE - 1),
            )
        elif "right" in edge:
            right = max(
                min(base.right() + delta.x(), max_x),
                left + (MIN_REGION_SIZE - 1),
            )
        if "top" in edge:
            top = min(
                max(base.top() + delta.y(), 0),
                bottom - (MIN_REGION_SIZE - 1),
            )
        elif "bottom" in edge:
            bottom = max(
                min(base.bottom() + delta.y(), max_y),
                top + (MIN_REGION_SIZE - 1),
            )
        return QRect(QPoint(left, top), QPoint(right, bottom))

    def _global_rect(self) -> QRect:
        """当前选区（局部坐标）转为虚拟桌面全局坐标。"""
        return self._current_rect.translated(self._screen_geometry.topLeft())

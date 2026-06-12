from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget


class _ToolbarPopup(QWidget):
    """独立顶层工具栏，避免作为 WA_TranslucentBackground 窗口子 widget 的渲染冲突。"""

    confirmed = Signal()
    cancelled = Signal()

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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setCursor(Qt.CursorShape.CrossCursor)

        self._mask_color = QColor(0, 0, 0, 120)
        self._border_color = QColor(255, 255, 255)
        self._origin: QPoint | None = None
        self._current_rect = QRect()
        self._dragging = False
        self._confirmed = False
        self._toolbar: _ToolbarPopup | None = None

        screens = QApplication.screens()
        total_rect = QRect()
        for screen in screens:
            total_rect = total_rect.united(screen.geometry())
        self.setGeometry(total_rect)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self._mask_color)

        if not self._current_rect.isNull():
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(self._current_rect, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            pen = QPen(self._border_color, 2, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(self._current_rect)

            dim_text = f"{self._current_rect.width()} x {self._current_rect.height()}"
            painter.setPen(QColor(255, 255, 255))
            text_x = self._current_rect.left() + 6
            text_y = self._current_rect.top() + 18
            painter.drawText(text_x, text_y, dim_text)

            if not self._dragging and self._confirmed:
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

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.globalPosition().toPoint()
            self._current_rect = QRect(self._origin, self._origin)
            self._dragging = True
            self._confirmed = False
            self._hide_toolbar()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and self._origin is not None:
            self._current_rect = QRect(
                self._origin, event.globalPosition().toPoint()
            ).normalized()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self._current_rect = self._current_rect.normalized()
            if self._current_rect.width() >= 20 and self._current_rect.height() >= 20:
                self._confirmed = True
                self._show_toolbar()
            else:
                self._current_rect = QRect()
            self.update()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._hide_toolbar()
            self.selection_cancelled.emit()
            self.close()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._confirmed and not self._current_rect.isNull():
                self._hide_toolbar()
                self.region_selected.emit(self._current_rect)
                self.close()

    def closeEvent(self, event) -> None:
        self._hide_toolbar()
        super().closeEvent(event)

    def _show_toolbar(self) -> None:
        self._hide_toolbar()
        self._toolbar = _ToolbarPopup()
        self._toolbar.set_info_text(
            f"{self._current_rect.width()}×{self._current_rect.height()}"
        )
        self._toolbar.confirmed.connect(self._on_toolbar_confirm)
        self._toolbar.cancelled.connect(self._on_toolbar_cancel)

        bar_x = self._current_rect.right() - self._toolbar.width()
        bar_y = self._current_rect.bottom() + 8
        screen = self._screen_containing_point(QPoint(bar_x, bar_y))
        if screen and bar_y + self._toolbar.height() > screen.bottom():
            bar_y = self._current_rect.top() - self._toolbar.height() - 8
        if bar_y < 0:
            bar_y = self._current_rect.bottom() + 8

        self._toolbar.move(bar_x, bar_y)
        self._toolbar.show()

    def _hide_toolbar(self) -> None:
        if self._toolbar:
            self._toolbar.close()
            self._toolbar.deleteLater()
            self._toolbar = None

    def _on_toolbar_confirm(self) -> None:
        self._hide_toolbar()
        self.region_selected.emit(self._current_rect)
        self.close()

    def _on_toolbar_cancel(self) -> None:
        self._hide_toolbar()
        self.selection_cancelled.emit()
        self.close()

    def _screen_containing_point(self, point: QPoint) -> QRect | None:
        for screen in QApplication.screens():
            geom = screen.geometry()
            if geom.left() <= point.x() <= geom.right() and geom.top() <= point.y() <= geom.bottom():
                return geom
        return None

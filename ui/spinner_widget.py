"""12 根放射状短横杠旋转加载指示器。

QPainter 自绘，QTimer 驱动相位角旋转，形成顺时针光感波纹。
圆形裁剪（setMask）+ WA_TranslucentBackground 确保轮廓为正圆。
通常作为目标按钮的子 widget，通过绝对定位 overlay 在按钮内部右侧。
"""

import math

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QRegion
from PySide6.QtWidgets import QWidget


class SpinnerWidget(QWidget):
    """加载旋转指示器：12 根短横杠沿圆环等距排列，明暗顺时针循环。"""

    DASH_COUNT = 12                # 横杠数量
    DASH_LENGTH_RATIO = 0.30       # 横杠长度占半径比例
    DASH_WIDTH = 1.5               # 横杠线宽
    TIMER_INTERVAL_MS = 50         # 刷新间隔（毫秒）
    DEG_PER_TICK = 15              # 每帧相位增量（360° ÷ (1200ms ÷ 50ms) = 15°）

    def __init__(self, size: int = 18, color: QColor | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = color if color is not None else QColor("#555555")
        self._phase = 0.0          # 当前相位角（度）
        self._margin_right = 10    # 右侧边距，供 position_on_button 使用
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._apply_circular_mask()
        self.hide()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)

    def start(self) -> None:
        """启动动画。"""
        self._timer.start(self.TIMER_INTERVAL_MS)
        self.show()
        self.raise_()

    def stop(self) -> None:
        """停止动画并隐藏。"""
        self._timer.stop()
        self.hide()

    def _on_tick(self) -> None:
        self._phase = (self._phase + self.DEG_PER_TICK) % 360
        self.update()

    def _apply_circular_mask(self) -> None:
        """用圆形区域裁剪 widget，使轮廓为正圆。"""
        r = self.width() // 2
        region = QRegion(0, 0, self.width(), self.height(), QRegion.RegionType.Ellipse)
        self.setMask(region)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_circular_mask()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2
        cy = self.height() / 2
        r = min(cx, cy) - 1.5          # 留边距
        dash_len = r * self.DASH_LENGTH_RATIO
        base = self._color
        phase_rad = math.radians(self._phase)
        step_rad = math.radians(360 / self.DASH_COUNT)  # 30°

        for i in range(self.DASH_COUNT):
            angle = i * (360 / self.DASH_COUNT)
            # 正弦波：相邻横杠相位滞后 30°，映射到 [30, 230] 透明度
            sin_val = math.sin(phase_rad - i * step_rad)
            alpha = int(130 + 100 * sin_val)
            alpha = max(30, min(230, alpha))

            color = QColor(base.red(), base.green(), base.blue(), alpha)
            painter.setPen(QPen(color, self.DASH_WIDTH, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.FlatCap))

            rad = math.radians(angle)
            outer_x = cx + r * math.cos(rad)
            outer_y = cy - r * math.sin(rad)
            inner_x = cx + (r - dash_len) * math.cos(rad)
            inner_y = cy - (r - dash_len) * math.sin(rad)
            painter.drawLine(outer_x, outer_y, inner_x, inner_y)

        painter.end()

    def position_on_button(self, margin_right: int = 10) -> None:
        """将 spinner 定位在父按钮内部右侧居中，并监听父按钮 resize 自动更新位置。"""
        self._margin_right = margin_right
        parent = self.parentWidget()
        if parent is None:
            return
        # 安装事件过滤器，监听父按钮 resize
        parent.removeEventFilter(self)
        parent.installEventFilter(self)
        self._reposition()

    def _reposition(self) -> None:
        """根据父按钮当前尺寸重新定位 spinner。"""
        parent = self.parentWidget()
        if parent is None:
            return
        pw, ph = parent.width(), parent.height()
        sw, sh = self.width(), self.height()
        x = pw - sw - self._margin_right
        y = (ph - sh) // 2
        self.move(x, y)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.parentWidget() and event.type() == event.Type.Resize:
            self._reposition()
        return super().eventFilter(obj, event)

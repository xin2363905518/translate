from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from utils.constants import FIXED_ENTRY_HEIGHT, MIN_ENTRY_HEIGHT

_DOT_FRAMES = ["翻译中。", "翻译中。。", "翻译中。。。"]
_DOT_INTERVAL_MS = 400


class ResultEntry(QWidget):
    """单条翻译结果条目 — Toast 气泡样式。

    每个条目绘制独立的圆角半透明背景，视觉上如同独立的通知气泡。
    """

    def __init__(
        self,
        seq_id: int,
        source_text: str,
        fg_color: str = "#1a1a1a",
        bg_color: str = "#c8dcf0",
        opacity: float = 0.85,
        font_size: int = 16,
        show_source: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.seq_id = seq_id
        self.source_text = source_text
        self.translated: str | None = None

        self._fg_color = fg_color
        self._bg_color = bg_color
        self._opacity = opacity
        self._font_size = font_size
        self._show_source = show_source
        self._dot_phase = 0

        self.setMinimumHeight(MIN_ENTRY_HEIGHT)
        self.setFixedHeight(FIXED_ENTRY_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        # 透明背景，由 paintEvent 绘制气泡
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAutoFillBackground(False)

        # ── 子控件 ──
        self._source_label = QLabel(f"原文: {source_text}")
        self._source_label.setWordWrap(True)
        self._source_label.setVisible(show_source)
        self._source_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._translation_label = QLabel(_DOT_FRAMES[0])
        self._translation_label.setWordWrap(True)
        self._translation_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._translation_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )

        # ── 加载动画 ──
        self._loading_timer = QTimer(self)
        self._loading_timer.timeout.connect(self._on_loading_tick)
        self._loading_timer.start(_DOT_INTERVAL_MS)

        # ── 布局 ──
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(2)
        layout.addWidget(self._source_label)
        layout.addWidget(self._translation_label)

        self._apply_styles()

    # ─── 公开方法 ─────────────────────────────

    def set_translation(self, text: str) -> None:
        """更新译文，停止加载动画。"""
        self.translated = text
        self._loading_timer.stop()
        self._translation_label.setText(text)

    def set_show_source(self, visible: bool) -> None:
        self._show_source = visible
        self._source_label.setVisible(visible)

    def set_font_size(self, size: int) -> None:
        self._font_size = size
        self._apply_styles()

    def set_colors(self, fg: str, bg: str, opacity: float = 0.85) -> None:
        self._fg_color = fg
        self._bg_color = bg
        self._opacity = opacity
        self._apply_styles()
        self.update()

    def fade_in(self, duration_ms: int = 250) -> None:
        """入场动画：从透明淡入。"""
        effect = QGraphicsOpacityEffect(opacity=0.0)
        self.setGraphicsEffect(effect)
        self._fade_anim = QPropertyAnimation(effect, b"opacity", self)
        self._fade_anim.setDuration(duration_ms)
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.start()

    def fade_out(self, duration_ms: int = 200, on_finished: callable = None) -> None:
        """退场动画：淡出，完成后调 on_finished。"""
        effect = QGraphicsOpacityEffect(opacity=1.0)
        self.setGraphicsEffect(effect)
        self._fade_anim = QPropertyAnimation(effect, b"opacity", self)
        self._fade_anim.setDuration(duration_ms)
        self._fade_anim.setStartValue(1.0)
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.InCubic)
        if on_finished:
            self._fade_anim.finished.connect(on_finished)
        self._fade_anim.start()

    def is_translating(self) -> bool:
        return self._loading_timer.isActive()

    # ─── 绘制 ─────────────────────────────────

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        bg = QColor(self._bg_color)
        bg.setAlphaF(self._opacity)
        border = QColor(self._bg_color).darker(130)
        border.setAlphaF(min(1.0, self._opacity + 0.1))

        painter.setPen(QPen(border, 1))
        painter.setBrush(bg)
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8
        )
        painter.drawPath(path)

    # ─── 鼠标事件转发 ─────────────────────────
    # 将未被子控件处理的鼠标事件转发给顶层 ResultWindow，
    # 使得在条目上也能拖拽移动窗口和缩放边框。
    # 当光标在 QLabel（文字）上时，QLabel 先收到事件处理文字选择，
    # ResultEntry 不会收到 → 不影响文字选择。

    def _forward_mouse(self, event: QMouseEvent) -> None:
        win = self.window()
        if win is self:
            return
        local = win.mapFromGlobal(event.globalPosition().toPoint())
        forwarded = QMouseEvent(
            event.type(), local, event.globalPosition(),
            event.button(), event.buttons(), event.modifiers(),
        )
        etype = event.type()
        if etype == QEvent.Type.MouseButtonPress:
            win.mousePressEvent(forwarded)
        elif etype == QEvent.Type.MouseMove:
            win.mouseMoveEvent(forwarded)
        elif etype == QEvent.Type.MouseButtonRelease:
            win.mouseReleaseEvent(forwarded)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._forward_mouse(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._forward_mouse(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._forward_mouse(event)

    # ─── 内部方法 ─────────────────────────────

    def _on_loading_tick(self) -> None:
        self._dot_phase = (self._dot_phase + 1) % len(_DOT_FRAMES)
        self._translation_label.setText(_DOT_FRAMES[self._dot_phase])

    def _apply_styles(self) -> None:
        self._source_label.setFont(QFont("Microsoft YaHei", max(10, self._font_size - 3)))
        self._source_label.setStyleSheet(
            f"color: {self._fg_color}; font-size: {max(10, self._font_size - 3)}px;"
            f"padding: 0 2px; background: transparent; opacity: 0.55;"
        )
        self._translation_label.setFont(QFont("Microsoft YaHei", self._font_size))
        self._translation_label.setStyleSheet(
            f"color: {self._fg_color}; font-size: {self._font_size}px;"
            f"padding: 0 2px; background: transparent;"
        )

import logging

from PIL import Image
from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QScreen
from PySide6.QtWidgets import QApplication

from utils.constants import MIN_REGION_SIZE

logger = logging.getLogger(__name__)


class ScreenCapture:
    @staticmethod
    def _screen_for_rect(rect: QRect) -> QScreen | None:
        """返回与选区相交面积最大的屏幕。"""
        best: QScreen | None = None
        best_area = 0
        for screen in QApplication.screens():
            inter = rect.intersected(screen.geometry())
            area = inter.width() * inter.height()
            if area > best_area:
                best = screen
                best_area = area
        return best or QApplication.primaryScreen()

    def capture_region(self, rect: QRect) -> Image.Image | None:
        if rect is None or rect.isNull():
            return None
        if rect.width() < MIN_REGION_SIZE or rect.height() < MIN_REGION_SIZE:
            return None

        screen = self._screen_for_rect(rect)
        if screen is None:
            logger.warning("截图失败: 未找到可用屏幕")
            return None

        screen_geom = screen.geometry()
        local = rect.intersected(screen_geom).translated(-screen_geom.topLeft())
        if local.isNull() or local.width() < MIN_REGION_SIZE or local.height() < MIN_REGION_SIZE:
            logger.warning("截图失败: 选区不在可用屏幕范围内")
            return None

        try:
            # grabWindow 的坐标是屏幕局部逻辑坐标，返回的 pixmap 已按该屏幕 DPI 转成物理像素
            pixmap = screen.grabWindow(
                0, local.x(), local.y(), local.width(), local.height()
            )
            if pixmap.isNull():
                logger.warning("截图失败: QScreen.grabWindow 返回空图像")
                return None
            image = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
            raw = image.constBits().tobytes()
            return Image.frombuffer(
                "RGBA",
                (image.width(), image.height()),
                raw,
                "raw",
                "RGBA",
                image.bytesPerLine(),
                1,
            ).convert("RGB")
        except (RuntimeError, OSError, ValueError) as e:
            logger.warning("截图失败: %s", e)
            return None

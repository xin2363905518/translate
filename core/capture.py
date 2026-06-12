import logging

import mss
from PIL import Image
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from utils.constants import MIN_REGION_SIZE

logger = logging.getLogger(__name__)


class ScreenCapture:
    def __init__(self) -> None:
        self._sct = mss.mss()
        self._scale_cache: float | None = None

    def _scale_factor(self) -> float:
        if self._scale_cache is None:
            screen = QApplication.primaryScreen()
            self._scale_cache = screen.devicePixelRatio() if screen else 1.0
        return self._scale_cache

    def capture_region(self, rect: QRect) -> Image.Image | None:
        if rect is None or rect.isNull():
            return None
        if rect.width() < MIN_REGION_SIZE or rect.height() < MIN_REGION_SIZE:
            return None

        scale = self._scale_factor()
        monitor = {
            "left": int(rect.x() * scale),
            "top": int(rect.y() * scale),
            "width": int(rect.width() * scale),
            "height": int(rect.height() * scale),
        }

        try:
            screenshot = self._sct.grab(monitor)
            return Image.frombuffer("RGB", screenshot.size, screenshot.rgb, "raw", "RGB", 0, 1)
        except (OSError, ValueError) as e:
            logger.warning("截图失败: %s", e)
            return None

    def invalidate_scale_cache(self) -> None:
        self._scale_cache = None

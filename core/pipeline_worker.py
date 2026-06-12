import logging

from PySide6.QtCore import QThread, Signal

from core.ocr_engine import OcrEngine

logger = logging.getLogger(__name__)


class PipelineWorker(QThread):
    """后台执行 OCR，避免阻塞 UI 线程。"""

    ocr_done = Signal(str)  # 识别到的完整文字
    ocr_error = Signal(str)  # 错误信息

    def __init__(
        self,
        ocr_engine: OcrEngine,
        image,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._ocr_engine = ocr_engine
        self._image = image
        self._blocks: list[dict] = []  # 按位置分块的结果，供 app_controller 读取

    def run(self) -> None:
        try:
            text, blocks = self._ocr_engine.recognize_blocks(self._image)
            self._blocks = blocks
            self.ocr_done.emit(text)
        except Exception as e:
            logger.warning("OCR 工作线程异常: %s", e)
            self.ocr_error.emit(str(e))

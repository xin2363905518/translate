import logging

from PySide6.QtCore import QThread, Signal

from translators.translator import TranslationError, TranslationService

logger = logging.getLogger(__name__)


class TranslationWorker(QThread):
    translation_done = Signal(str, str)  # original_text, translated_text
    translation_error = Signal(str)  # error message

    def __init__(
        self,
        translator: TranslationService,
        text: str,
        source_lang: str,
        target_lang: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._translator = translator
        self._text = text
        self._source_lang = source_lang
        self._target_lang = target_lang

    def run(self) -> None:
        try:
            result = self._translator.translate(
                self._text, self._source_lang, self._target_lang
            )
            self.translation_done.emit(self._text, result)
        except TranslationError as e:
            logger.warning("翻译工作线程失败: %s", e)
            self.translation_error.emit(str(e))
        except Exception as e:
            logger.exception("翻译工作线程未预期异常: %s", e)
            self.translation_error.emit(str(e))

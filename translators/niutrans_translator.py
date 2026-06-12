import logging

import httpx

from utils.language_codes import get_service_code
from translators.translator import TranslationError, TranslationService

logger = logging.getLogger(__name__)


class NiutransTranslator(TranslationService):
    name = "niutrans"
    API_URL = "http://api.niutrans.com/NiuTransServer/translation"

    def __init__(self, channel_config: dict, global_config: dict) -> None:
        super().__init__(global_config)
        self.api_key = channel_config.get("api_key", "")

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        if len(text) > 5000:
            text = text[:5000]

        src_code, tgt_code = get_service_code("niutrans", source_lang, target_lang)

        params = {
            "from": src_code,
            "to": tgt_code,
            "apikey": self.api_key,
            "src_text": text,
        }

        try:
            response = httpx.post(
                self.API_URL,
                data=params,
                timeout=self.timeout,
            )
            response.raise_for_status()
            result = response.json()

            if "tgt_text" in result:
                translated = result["tgt_text"]
                if not translated:
                    raise TranslationError("小牛翻译返回空结果")
                return translated

            error_code = result.get("error_code", "")
            error_msg = result.get("error_msg", "未知错误")
            raise TranslationError(f"小牛翻译错误 (code={error_code}): {error_msg}")

        except (httpx.HTTPError, httpx.TimeoutException) as e:
            raise TranslationError(f"小牛翻译网络错误: {e}") from e

    def validate_credentials(self) -> bool:
        if not self.api_key:
            return False
        try:
            self.translate("test", "auto", "zh")
            return True
        except TranslationError:
            return False

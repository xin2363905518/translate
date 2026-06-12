import hashlib
import logging
import random
import time

import httpx

from utils.language_codes import get_service_code
from translators.translator import TranslationError, TranslationService

logger = logging.getLogger(__name__)


class BaiduTranslator(TranslationService):
    name = "baidu"
    API_URL = "https://fanyi-api.baidu.com/api/trans/vip/translate"

    def __init__(self, channel_config: dict, global_config: dict) -> None:
        super().__init__(global_config)
        self.app_id = channel_config.get("app_id", "")
        self.app_secret = channel_config.get("app_secret", "")

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        if len(text) > 2000:
            text = text[:2000]

        src_code, tgt_code = get_service_code("baidu", source_lang, target_lang)
        salt = str(random.randint(32768, 65536))
        sign_str = self.app_id + text + salt + self.app_secret
        sign = hashlib.md5(sign_str.encode("utf-8")).hexdigest()

        params = {
            "q": text,
            "from": src_code,
            "to": tgt_code,
            "appid": self.app_id,
            "salt": salt,
            "sign": sign,
        }

        try:
            response = httpx.post(self.API_URL, data=params, timeout=self.timeout)
            response.raise_for_status()
            result = response.json()
            if "error_code" in result:
                raise TranslationError(
                    f"百度翻译错误 (code={result['error_code']}, msg={result.get('error_msg', '')})"
                )
            trans_result = result.get("trans_result", [])
            if not trans_result:
                raise TranslationError("百度返回空翻译结果")
            return "\n".join(item["dst"] for item in trans_result)
        except (httpx.HTTPError, httpx.TimeoutException) as e:
            raise TranslationError(f"百度翻译网络错误: {e}") from e

    def validate_credentials(self) -> bool:
        if not self.app_id or not self.app_secret:
            return False
        try:
            self.translate("test", "auto", "zh")
            return True
        except TranslationError:
            return False

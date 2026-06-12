import hashlib
import logging
import time
import uuid

import httpx

from utils.language_codes import get_service_code
from translators.translator import TranslationError, TranslationService

logger = logging.getLogger(__name__)


class YoudaoTranslator(TranslationService):
    name = "youdao"
    API_URL = "https://openapi.youdao.com/api"

    def __init__(self, channel_config: dict, global_config: dict) -> None:
        super().__init__(global_config)
        self.app_key = channel_config.get("app_key", "")
        self.app_secret = channel_config.get("app_secret", "")

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        if len(text) > 5000:
            text = text[:5000]

        src_code, tgt_code = get_service_code("youdao", source_lang, target_lang)
        salt = str(uuid.uuid4())
        curtime = str(int(time.time()))
        sign_text = text if len(text) <= 20 else text[:10] + str(len(text)) + text[-10:]
        sign_str = self.app_key + sign_text + salt + curtime + self.app_secret
        sign = hashlib.sha256(sign_str.encode("utf-8")).hexdigest()

        data = {
            "q": text,
            "from": src_code,
            "to": tgt_code,
            "appKey": self.app_key,
            "salt": salt,
            "curtime": curtime,
            "sign": sign,
            "signType": "v3",
        }
        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        try:
            response = httpx.post(self.API_URL, data=data, headers=headers, timeout=self.timeout)
            response.raise_for_status()
            result = response.json()
            error_code = result.get("errorCode", "0")
            if error_code != "0":
                error_msg = result.get("errorMsg", result.get("msg", ""))
                raise TranslationError(
                    f"有道 API 错误 (code={error_code}): {error_msg}" if error_msg
                    else f"有道 API 错误 (code={error_code})"
                )
            translations = result.get("translation", [])
            if not translations:
                raise TranslationError("有道返回空翻译结果")
            return " ".join(translations)
        except (httpx.HTTPError, httpx.TimeoutException) as e:
            raise TranslationError(f"有道翻译网络错误: {e}") from e

    def validate_credentials(self) -> bool:
        if not self.app_key or not self.app_secret:
            return False
        try:
            self.translate("test", "auto", "zh")
            return True
        except TranslationError:
            return False

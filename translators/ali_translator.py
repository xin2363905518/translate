import base64
import hashlib
import hmac
import logging
import time
import urllib.parse
import uuid

import httpx

from utils.language_codes import get_service_code
from translators.translator import TranslationError, TranslationService

logger = logging.getLogger(__name__)


class AliTranslator(TranslationService):
    name = "ali"
    API_URL = "https://mt.aliyuncs.com"

    def __init__(self, channel_config: dict, global_config: dict) -> None:
        super().__init__(global_config)
        self.access_key_id = channel_config.get("access_key_id", "")
        self.access_key_secret = channel_config.get("access_key_secret", "")

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        if len(text) > 5000:
            text = text[:5000]

        src_code, tgt_code = get_service_code("ali", source_lang, target_lang)

        params = {
            "Format": "JSON",
            "Version": "2018-10-12",
            "AccessKeyId": self.access_key_id,
            "SignatureMethod": "HMAC-SHA1",
            "Timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "SignatureVersion": "1.0",
            "SignatureNonce": uuid.uuid4().hex,
            "Action": "TranslateGeneral",
            "FormatType": "text",
            "SourceLanguage": src_code,
            "TargetLanguage": tgt_code,
            "SourceText": text,
            "Scene": "general",
        }

        # 阿里云 RPC 签名 v1
        def _percent_encode(s: str) -> str:
            return urllib.parse.quote(s, safe="-_.~")

        sorted_keys = sorted(params.keys())
        canonical_qs = "&".join(
            f"{_percent_encode(k)}={_percent_encode(str(params[k]))}"
            for k in sorted_keys
        )
        string_to_sign = "POST" + "&" + _percent_encode("/") + "&" + _percent_encode(canonical_qs)
        key = self.access_key_secret + "&"
        signature = base64.b64encode(
            hmac.new(key.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha1).digest()
        ).decode("utf-8")
        params["Signature"] = signature

        try:
            response = httpx.post(self.API_URL, data=params, timeout=self.timeout)
            response.raise_for_status()
            result = response.json()
            code = result.get("Code")
            if code not in (200, "200"):
                msg = result.get("Message", "")
                raise TranslationError(f"阿里翻译错误 (code={code}): {msg}")
            data = result.get("Data", {})
            translated = data.get("Translated", "")
            if not translated:
                raise TranslationError("阿里返回空翻译结果")
            return translated
        except (httpx.HTTPError, httpx.TimeoutException) as e:
            raise TranslationError(f"阿里翻译网络错误: {e}") from e

    def validate_credentials(self) -> bool:
        if not self.access_key_id or not self.access_key_secret:
            return False
        try:
            self.translate("test", "auto", "zh")
            return True
        except TranslationError:
            return False

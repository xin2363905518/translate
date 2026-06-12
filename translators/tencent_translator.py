import hashlib
import hmac
import json
import logging
import time

import httpx

from utils.language_codes import get_service_code
from translators.translator import TranslationError, TranslationService

logger = logging.getLogger(__name__)


class TencentTranslator(TranslationService):
    name = "tencent"
    API_URL = "https://tmt.tencentcloudapi.com"
    SERVICE = "tmt"
    VERSION = "2018-03-21"

    def __init__(self, channel_config: dict, global_config: dict) -> None:
        super().__init__(global_config)
        self.secret_id = channel_config.get("secret_id", "")
        self.secret_key = channel_config.get("secret_key", "")

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        if len(text) > 6000:
            text = text[:6000]

        src_code, tgt_code = get_service_code("tencent", source_lang, target_lang)

        payload = json.dumps({
            "SourceText": text,
            "Source": src_code,
            "Target": tgt_code,
            "ProjectId": 0,
        })

        timestamp = int(time.time())
        date = time.strftime("%Y-%m-%d", time.gmtime(timestamp))

        # Step 1: Canonical Request
        http_method = "POST"
        canonical_uri = "/"
        canonical_querystring = ""
        ct = "application/json; charset=utf-8"
        host = "tmt.tencentcloudapi.com"
        canonical_headers = f"content-type:{ct}\nhost:{host}\n"
        signed_headers = "content-type;host"
        hashed_payload = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        canonical_request = (
            f"{http_method}\n{canonical_uri}\n{canonical_querystring}\n"
            f"{canonical_headers}\n{signed_headers}\n{hashed_payload}"
        )

        # Step 2: String to Sign
        algorithm = "TC3-HMAC-SHA256"
        credential_scope = f"{date}/{self.SERVICE}/tc3_request"
        hashed_canonical_request = hashlib.sha256(
            canonical_request.encode("utf-8")
        ).hexdigest()
        string_to_sign = (
            f"{algorithm}\n{timestamp}\n{credential_scope}\n{hashed_canonical_request}"
        )

        # Step 3: Signature
        def _hmac(key: bytes, msg: str) -> bytes:
            return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

        secret_date = _hmac(("TC3" + self.secret_key).encode("utf-8"), date)
        secret_service = hmac.new(secret_date, self.SERVICE.encode("utf-8"), hashlib.sha256).digest()
        secret_signing = hmac.new(secret_service, b"tc3_request", hashlib.sha256).digest()
        signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

        # Step 4: Authorization header
        authorization = (
            f"{algorithm} Credential={self.secret_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        headers = {
            "Authorization": authorization,
            "Content-Type": ct,
            "Host": host,
            "X-TC-Action": "TextTranslate",
            "X-TC-Version": self.VERSION,
            "X-TC-Timestamp": str(timestamp),
            "X-TC-Region": "ap-guangzhou",
        }

        try:
            response = httpx.post(
                self.API_URL, content=payload, headers=headers, timeout=self.timeout
            )
            response.raise_for_status()
            result = response.json()
            if "Response" not in result:
                raise TranslationError("腾讯翻译返回格式异常")
            resp = result["Response"]
            if "Error" in resp:
                err = resp["Error"]
                raise TranslationError(
                    f"腾讯翻译错误 (code={err.get('Code', '')}): {err.get('Message', '')}"
                )
            translated = resp.get("TargetText", "")
            if not translated:
                raise TranslationError("腾讯返回空翻译结果")
            return translated
        except (httpx.HTTPError, httpx.TimeoutException) as e:
            raise TranslationError(f"腾讯翻译网络错误: {e}") from e

    def validate_credentials(self) -> bool:
        if not self.secret_id or not self.secret_key:
            return False
        try:
            self.translate("test", "en", "zh")
            return True
        except TranslationError:
            return False

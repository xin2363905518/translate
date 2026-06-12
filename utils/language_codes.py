LANGUAGE_MAP = {
    "auto2zh": ("auto", "zh"),
    "auto2en": ("auto", "en"),
    "zh2en": ("zh", "en"),
    "en2zh": ("en", "zh"),
    "auto2ja": ("auto", "ja"),
    "ja2zh": ("ja", "zh"),
}

SERVICE_CODES = {
    "youdao": {
        "auto": "auto", "zh": "zh-CHS", "en": "en", "ja": "ja", "ko": "ko",
    },
    "baidu": {
        "auto": "auto", "zh": "zh", "en": "en", "ja": "jp", "ko": "kor",
    },
    "ali": {
        "auto": "auto", "zh": "zh", "en": "en", "ja": "ja", "ko": "ko",
    },
    "tencent": {
        "auto": "zh", "zh": "zh", "en": "en", "ja": "ja", "ko": "ko",
    },
    "niutrans": {
        "auto": "auto", "zh": "zh", "en": "en", "ja": "ja", "ko": "ko",
    },
}

def get_service_code(service: str, source: str, target: str) -> tuple[str, str]:
    direction_key = f"{source}2{target}"
    codes = LANGUAGE_MAP.get(direction_key, (source, target))
    src_code = codes[0]
    tgt_code = codes[1]
    service_map = SERVICE_CODES.get(service, {})
    return service_map.get(src_code, src_code), service_map.get(tgt_code, tgt_code)

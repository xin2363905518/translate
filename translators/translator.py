from abc import ABC, abstractmethod


class TranslationError(Exception):
    pass


class TranslationService(ABC):
    name: str = ""

    def __init__(self, config: dict) -> None:
        self.config = config
        self.timeout = config.get("request_timeout_sec", 5)

    @abstractmethod
    def translate(self, text: str, source_lang: str, target_lang: str) -> str: ...

    @abstractmethod
    def validate_credentials(self) -> bool: ...


def channel_has_credentials(cfg: dict) -> bool:
    """检查渠道是否已配置凭证（至少填写了一个非 enabled 字段）。"""
    return any(v for k, v in cfg.items() if k != "enabled" and v)


def create_translator(channel: str, config: dict) -> TranslationService:
    channels_config = config.get("channels", {})
    channel_config = channels_config.get(channel, {})

    if channel == "youdao":
        from translators.youdao_translator import YoudaoTranslator
        return YoudaoTranslator(channel_config, config)

    if channel == "baidu":
        from translators.baidu_translator import BaiduTranslator
        return BaiduTranslator(channel_config, config)

    if channel == "ali":
        from translators.ali_translator import AliTranslator
        return AliTranslator(channel_config, config)

    if channel == "tencent":
        from translators.tencent_translator import TencentTranslator
        return TencentTranslator(channel_config, config)

    if channel == "niutrans":
        from translators.niutrans_translator import NiutransTranslator
        return NiutransTranslator(channel_config, config)

    raise ValueError(f"不支持的翻译渠道: {channel}")
